"""Mailbox and calendar providers. Credentials are stored Fernet-encrypted; OAuth uses the self-hoster's own
(free) Google / Microsoft app registration, with PKCE and a state token."""
from __future__ import annotations

import base64
import email as emaillib
import email.utils
import hashlib
import imaplib
import smtplib
import time
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx

from ..config import get_settings, new_token
from ..models import Integration
from ..security import decrypt_json, encrypt_json, sanitize_untrusted

OAUTH = {
    "gmail": {
        "auth": "https://accounts.google.com/o/oauth2/v2/auth", "token": "https://oauth2.googleapis.com/token",
        "scopes": {"read": "https://www.googleapis.com/auth/gmail.readonly", "send": "https://www.googleapis.com/auth/gmail.send",
                   "calendar": "https://www.googleapis.com/auth/calendar.events"},
        "extra": {"access_type": "offline", "prompt": "consent"}, "id": "google_client_id", "secret": "google_client_secret"},
    "outlook": {
        "auth": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize", "token": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "scopes": {"read": "Mail.Read", "send": "Mail.Send", "calendar": "Calendars.ReadWrite", "base": "offline_access User.Read"},
        "extra": {}, "id": "microsoft_client_id", "secret": "microsoft_client_secret"},
}
_pending: dict[str, dict] = {}  # state → {user_id, provider, verifier, scopes, created}
_transport: httpx.BaseTransport | None = None


def set_transport(t):
    global _transport
    _transport = t


def _http() -> httpx.Client:
    return httpx.Client(timeout=30, transport=_transport)


def oauth_configured(provider: str) -> bool:
    s = get_settings()
    return bool(getattr(s, OAUTH[provider]["id"]) and getattr(s, OAUTH[provider]["secret"]))


def redirect_uri(provider: str) -> str:
    return f"{get_settings().public_url.rstrip('/')}/api/integrations/oauth/{provider}/callback"


def oauth_start(provider: str, user_id: str, want: list[str]) -> str:
    cfg, s = OAUTH[provider], get_settings()
    if not oauth_configured(provider):
        raise ValueError(f"{provider} OAuth is not configured on this server. See docs/installation.md.")
    scopes = [cfg["scopes"][w] for w in want if w in cfg["scopes"]]
    if cfg["scopes"].get("base"):
        scopes.append(cfg["scopes"]["base"])
    state, verifier = new_token(24), new_token(48)
    for k in [k for k, v in _pending.items() if time.time() - v["created"] > 900]:
        _pending.pop(k, None)
    _pending[state] = {"user_id": user_id, "provider": provider, "verifier": verifier, "want": want, "created": time.time()}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    q = {"client_id": getattr(s, cfg["id"]), "redirect_uri": redirect_uri(provider), "response_type": "code", "scope": " ".join(scopes),
         "state": state, "code_challenge": challenge, "code_challenge_method": "S256", **cfg["extra"]}
    return cfg["auth"] + "?" + urlencode(q)


def oauth_finish(provider: str, state: str, code: str) -> dict:
    p = _pending.pop(state, None)
    if not p or p["provider"] != provider or time.time() - p["created"] > 900:
        raise ValueError("Invalid or expired sign-in attempt. Start again from Integrations.")
    cfg, s = OAUTH[provider], get_settings()
    with _http() as c:
        r = c.post(cfg["token"], data={"client_id": getattr(s, cfg["id"]), "client_secret": getattr(s, cfg["secret"]), "code": code,
                                       "grant_type": "authorization_code", "redirect_uri": redirect_uri(provider), "code_verifier": p["verifier"]})
        r.raise_for_status()
        tok = r.json()
        tok["expires_at"] = time.time() + tok.get("expires_in", 3600) - 60
        if provider == "gmail":
            me = c.get("https://gmail.googleapis.com/gmail/v1/users/me/profile", headers={"Authorization": f"Bearer {tok['access_token']}"})
            account = me.json().get("emailAddress", "") if me.status_code == 200 else ""
        else:
            me = c.get("https://graph.microsoft.com/v1.0/me", headers={"Authorization": f"Bearer {tok['access_token']}"})
            account = (me.json().get("mail") or me.json().get("userPrincipalName", "")) if me.status_code == 200 else ""
    return {"user_id": p["user_id"], "account": account, "tokens": tok, "want": p["want"]}


def access_token(db, integ: Integration) -> str:
    creds = decrypt_json(integ.credentials_enc)
    if creds.get("expires_at", 0) > time.time():
        return creds["access_token"]
    cfg, s = OAUTH[integ.provider], get_settings()
    with _http() as c:
        r = c.post(cfg["token"], data={"client_id": getattr(s, cfg["id"]), "client_secret": getattr(s, cfg["secret"]),
                                       "grant_type": "refresh_token", "refresh_token": creds.get("refresh_token", "")})
    if r.status_code != 200:
        integ.status = "reconnect required"
        db.commit()
        raise RuntimeError("The mailbox connection expired. Reconnect it in Integrations.")
    tok = r.json()
    creds.update(access_token=tok["access_token"], expires_at=time.time() + tok.get("expires_in", 3600) - 60)
    if tok.get("refresh_token"):
        creds["refresh_token"] = tok["refresh_token"]
    integ.credentials_enc = encrypt_json(creds)
    db.commit()
    return creds["access_token"]


def _clean(subject: str, body: str) -> tuple[str, str, list[str]]:
    b, flags = sanitize_untrusted(body, 20000)
    s, _ = sanitize_untrusted(subject, 900)
    return s, b, flags


def _msg(mid, thread, frm, to, subject, body, date) -> dict:
    s, b, flags = _clean(subject, body)
    return {"message_id": mid[:500], "thread_id": (thread or "")[:500], "from": frm[:500], "to": to[:500], "subject": s, "body": b,
            "received_at": date, "flags": flags}


def _body_of(msg) -> str:
    if msg.is_multipart():
        plain = html = ""
        for part in msg.walk():
            if part.get_content_disposition() == "attachment":
                continue
            ct = part.get_content_type()
            try:
                payload = part.get_payload(decode=True)
                text = payload.decode(part.get_content_charset() or "utf-8", "replace") if payload else ""
            except Exception:
                continue
            if ct == "text/plain" and not plain:
                plain = text
            elif ct == "text/html" and not html:
                html = text
        return plain or html
    payload = msg.get_payload(decode=True)
    return payload.decode(msg.get_content_charset() or "utf-8", "replace") if payload else str(msg.get_payload())


def parse_rfc822(raw: bytes) -> dict:
    msg = emaillib.message_from_bytes(raw)
    hdr = lambda k: str(make_header(decode_header(msg.get(k, ""))))  # noqa: E731
    try:
        d = email.utils.parsedate_to_datetime(msg.get("Date"))
        d = d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d
    except Exception:
        d = datetime.utcnow()
    mid = msg.get("Message-ID") or hashlib.sha1(raw[:4000]).hexdigest()
    return _msg(mid.strip(), msg.get("References", "").split()[0] if msg.get("References") else mid.strip(), hdr("From"), hdr("To"), hdr("Subject"), _body_of(msg), d)


def fetch_imap(creds: dict, since: datetime | None, limit: int = 100) -> list[dict]:
    since = since or datetime.utcnow() - timedelta(days=30)
    box = imaplib.IMAP4_SSL(creds["host"], int(creds.get("port", 993)))
    try:
        box.login(creds["username"], creds["password"])
        box.select(creds.get("folder", "INBOX"), readonly=True)  # read-only: Jobbr never alters or deletes mail
        _, data = box.search(None, f'(SINCE "{since.strftime("%d-%b-%Y")}")')
        ids = data[0].split()[-limit:]
        out = []
        for i in ids:
            _, md = box.fetch(i, "(BODY.PEEK[])")
            if md and md[0] and isinstance(md[0], tuple):
                out.append(parse_rfc822(md[0][1]))
        return out
    finally:
        try:
            box.logout()
        except Exception:
            pass


JOB_ALERT_SENDERS = ["jobalerts-noreply@linkedin.com", "jobs-noreply@linkedin.com", "jobs-listings@linkedin.com",
                     "indeed.com", "noreply@glassdoor.com", "alerts@ziprecruiter.com"]


def fetch_gmail(token: str, since: datetime | None, limit: int = 60) -> list[dict]:
    since = since or datetime.utcnow() - timedelta(days=30)
    h = {"Authorization": f"Bearer {token}"}
    after = f"after:{int(since.replace(tzinfo=timezone.utc).timestamp())}"
    q = f"{after} -category:promotions -category:social"
    # Job-alert emails are fetched on their own: in a busy inbox they fall outside the newest `limit` messages,
    # and Gmail often files them under Promotions or Social.
    alerts_q = f"{after} from:({' OR '.join(JOB_ALERT_SENDERS)})"
    out = []
    with _http() as c:
        ids: list[str] = []
        for query, n in ((alerts_q, 100), (q, limit)):
            r = c.get("https://gmail.googleapis.com/gmail/v1/users/me/messages", headers=h, params={"q": query, "maxResults": n})
            r.raise_for_status()
            ids += [m["id"] for m in r.json().get("messages", []) if m["id"] not in ids]
        for m in ({"id": i} for i in ids):
            d = c.get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{m['id']}", headers=h, params={"format": "raw"})
            if d.status_code != 200:
                continue
            j = d.json()
            parsed = parse_rfc822(base64.urlsafe_b64decode(j["raw"] + "=" * (-len(j["raw"]) % 4)))
            parsed["thread_id"] = j.get("threadId", parsed["thread_id"])
            out.append(parsed)
    return out


def fetch_outlook(token: str, since: datetime | None, limit: int = 60) -> list[dict]:
    since = since or datetime.utcnow() - timedelta(days=30)
    h = {"Authorization": f"Bearer {token}", "Prefer": 'outlook.body-content-type="text"'}
    with _http() as c:
        r = c.get("https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages", headers=h,
                  params={"$filter": f"receivedDateTime ge {since.strftime('%Y-%m-%dT%H:%M:%SZ')}", "$top": limit, "$orderby": "receivedDateTime desc",
                          "$select": "id,conversationId,internetMessageId,subject,from,toRecipients,receivedDateTime,body"})
        r.raise_for_status()
        out = []
        for m in r.json().get("value", []):
            frm = (m.get("from") or {}).get("emailAddress") or {}
            out.append(_msg(m.get("internetMessageId") or m["id"], m.get("conversationId", ""), f"{frm.get('name', '')} <{frm.get('address', '')}>",
                            ", ".join((t.get("emailAddress") or {}).get("address", "") for t in m.get("toRecipients", [])), m.get("subject", ""),
                            (m.get("body") or {}).get("content", ""), datetime.fromisoformat(m["receivedDateTime"].replace("Z", "+00:00")).replace(tzinfo=None)))
        return out


def fetch(db, integ: Integration) -> list[dict]:
    if integ.provider == "imap":
        return fetch_imap(decrypt_json(integ.credentials_enc), integ.last_sync_at)
    tok = access_token(db, integ)
    return fetch_gmail(tok, integ.last_sync_at) if integ.provider == "gmail" else fetch_outlook(tok, integ.last_sync_at)


def send(db, integ: Integration, to: str, subject: str, body: str, in_reply_to: str = ""):
    """Only called after the user explicitly approves a specific draft."""
    if integ.provider == "imap":
        c = decrypt_json(integ.credentials_enc)
        if not c.get("smtp_host"):
            raise RuntimeError("No SMTP server is configured for this mailbox.")
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = integ.account, to, subject
        if in_reply_to:
            msg["In-Reply-To"] = msg["References"] = in_reply_to
        msg.set_content(body)
        with smtplib.SMTP_SSL(c["smtp_host"], int(c.get("smtp_port", 465))) as s:
            s.login(c["username"], c["password"])
            s.send_message(msg)
        return
    tok = access_token(db, integ)
    with _http() as c:
        if integ.provider == "gmail":
            msg = EmailMessage()
            msg["To"], msg["Subject"] = to, subject
            if in_reply_to:
                msg["In-Reply-To"] = msg["References"] = in_reply_to
            msg.set_content(body)
            r = c.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send", headers={"Authorization": f"Bearer {tok}"},
                       json={"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()})
        else:
            r = c.post("https://graph.microsoft.com/v1.0/me/sendMail", headers={"Authorization": f"Bearer {tok}"},
                       json={"message": {"subject": subject, "body": {"contentType": "Text", "content": body},
                                         "toRecipients": [{"emailAddress": {"address": to}}]}})
        r.raise_for_status()


def create_calendar_event(db, integ: Integration, title: str, start: datetime, end: datetime, location: str, notes: str) -> str:
    tok = access_token(db, integ)
    with _http() as c:
        if integ.provider == "gmail":
            r = c.post("https://www.googleapis.com/calendar/v3/calendars/primary/events", headers={"Authorization": f"Bearer {tok}"},
                       json={"summary": title, "location": location, "description": notes, "start": {"dateTime": start.isoformat() + "Z"},
                             "end": {"dateTime": end.isoformat() + "Z"}, "reminders": {"useDefault": True}})
        else:
            r = c.post("https://graph.microsoft.com/v1.0/me/events", headers={"Authorization": f"Bearer {tok}"},
                       json={"subject": title, "body": {"contentType": "Text", "content": notes}, "location": {"displayName": location},
                             "start": {"dateTime": start.isoformat(), "timeZone": "UTC"}, "end": {"dateTime": end.isoformat(), "timeZone": "UTC"}})
        r.raise_for_status()
        return r.json().get("id", "")


def ics(title: str, start: datetime, end: datetime, location: str, notes: str, uid: str) -> str:
    f = lambda d: d.strftime("%Y%m%dT%H%M%SZ")  # noqa: E731
    esc = lambda s: (s or "").replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")  # noqa: E731
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Jobbr//EN\r\nBEGIN:VEVENT\r\n"
            f"UID:{uid}@jobbr\r\nDTSTAMP:{f(datetime.now(timezone.utc).replace(tzinfo=None))}\r\nDTSTART:{f(start)}\r\nDTEND:{f(end)}\r\nSUMMARY:{esc(title)}\r\n"
            f"LOCATION:{esc(location)}\r\nDESCRIPTION:{esc(notes)}\r\nBEGIN:VALARM\r\nTRIGGER:-PT30M\r\nACTION:DISPLAY\r\nDESCRIPTION:Interview\r\nEND:VALARM\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n")
