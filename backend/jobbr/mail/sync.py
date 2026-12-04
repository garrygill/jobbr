"""Mailbox sync → classification → application updates, drafts and interview workspaces."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from .. import applications as A
from ..ai.llm import LLM
from ..models import Application, CalendarEvent, Email, EmailDraft, Integration, Job, Profile, now
from ..security import audit, wrap_untrusted
from . import classify as C
from . import providers as P


def ingest_email(db: Session, user_id: str, msg: dict, integration_id: str | None = None) -> Email | None:
    if db.query(Email).filter_by(user_id=user_id, message_id=msg["message_id"]).first():
        return None
    cls = C.classify_email(msg["subject"], msg["body"], msg["from"])
    app, mconf, why = (None, 0.0, "")
    if cls["category"] not in ("other", "job_alert"):
        app, mconf, why = C.match_application(db, user_id, msg["subject"], msg["body"], msg["from"])
    extracted = {"evidence": cls["evidence"], "match_confidence": round(mconf, 2), "match_reason": why, "content_flags": msg.get("flags", [])}
    if cls["category"] == "interview":
        extracted["interview"] = C.extract_interview(msg["body"], msg["received_at"])
    if cls["category"] == "job_alert":
        extracted["jobs"] = C.parse_job_alert(msg["body"])
    em = Email(user_id=user_id, integration_id=integration_id, message_id=msg["message_id"], thread_id=msg["thread_id"], from_addr=msg["from"],
               to_addr=msg["to"], subject=msg["subject"], body=msg["body"], received_at=msg["received_at"], category=cls["category"],
               confidence=cls["confidence"], application_id=app.id if app and mconf >= 0.5 else None, extracted=extracted)
    db.add(em)
    db.flush()
    if cls["category"] == "job_alert" and extracted["jobs"]:
        _ingest_alert_jobs(db, user_id, extracted["jobs"])
    if app and mconf >= 0.5:
        A.add_event(db, app, "email", f"Email: {msg['subject'][:120]}", actor="email",
                    detail={"email_id": em.id, "category": cls["category"], "confidence": cls["confidence"]})
        target = C.STAGE_FOR.get(cls["category"])
        strong = cls["confidence"] >= C.AUTO_UPDATE_CONFIDENCE and mconf >= 0.7 and not msg.get("flags")
        if target and strong and target in A.TRANSITIONS.get(app.stage, []):
            A.transition(db, app, target, actor="email", summary=f"Detected from email: “{cls['evidence'][:100]}”",
                         detail={"email_id": em.id, "confidence": cls["confidence"], "match_confidence": round(mconf, 2)})
            extracted["status_updated"] = target
        elif target:
            extracted["status_suggested"] = target
            extracted["not_applied_reason"] = ("evidence below the confidence threshold" if not strong else "not a valid next stage")
        em.extracted = extracted
        if cls["category"] == "interview":
            _on_interview(db, user_id, app, em)
        if cls["category"] in ("interview", "info_request", "assessment", "offer"):
            draft_reply(db, user_id, em, app)
    db.commit()
    return em


def _ingest_alert_jobs(db: Session, user_id: str, jobs: list[dict]):
    from ..discovery.engine import ingest
    from ..schemas import RawJob

    ingest(db, user_id, [RawJob(source=f"{j['site']}_alert", source_id=j["url"][:300], url=j["url"], apply_url=j["url"], company=j["company"], title=j["title"], location=j.get("location", ""),
                                description=f"Imported from a {j['site'].title()} job-alert email. Open the posting to see the full description.") for j in jobs])


def _on_interview(db: Session, user_id: str, app: Application, em: Email):
    from ..interview import generate_prep

    info = em.extracted.get("interview") or {}
    job = db.get(Job, app.job_id)
    if info.get("at"):
        start = datetime.fromisoformat(info["at"])
        app.interview = {**(app.interview or {}), "at": info["at"], "link": info.get("link", ""), "source_email": em.id}
        if not db.query(CalendarEvent).filter_by(user_id=user_id, application_id=app.id, starts_at=start).first():
            db.add(CalendarEvent(user_id=user_id, application_id=app.id, title=f"Interview: {job.title} at {job.company}", starts_at=start,
                                 ends_at=start + timedelta(hours=1), location=info.get("link", ""),
                                 notes=f"Detected from email “{em.subject[:120]}”. Verify the time before relying on it."))
    generate_prep(db, user_id, app, LLM.for_user(db, user_id))


def draft_reply(db: Session, user_id: str, em: Email, app: Application | None) -> EmailDraft:
    prof = db.get(Profile, user_id)
    name = ((prof.data or {}).get("contact", {}).get("name", "") if prof else "") or ""
    job = db.get(Job, app.job_id) if app else None
    llm = LLM.for_user(db, user_id)
    to = (re.search(r"<([^>]+)>", em.from_addr) or re.search(r"([\w.+-]+@[\w.-]+)", em.from_addr))
    role = f"the {job.title} position" if job else "the position"
    body = None
    if llm.available:
        body = llm.text(f"Draft a brief, professional reply (60–110 words) from the candidate {name} to the email below about {role}. Purpose: "
                        f"{ {'interview': 'thank them and confirm interest; say the candidate will confirm the proposed time', 'assessment': 'acknowledge and confirm the candidate will complete it', 'offer': 'thank them warmly and say the candidate will review the details and respond', 'info_request': 'acknowledge and say the candidate will send the requested information'}.get(em.category, 'acknowledge politely') }. "
                        f"Do not commit to specific times, salaries or facts not in the email. Sign off with the candidate's name.\n"
                        + wrap_untrusted("EMAIL", f"Subject: {em.subject}\n{em.body}", 2500), temperature=0.4, max_tokens=220)
    if not body:
        mid = {"interview": f"Thank you for the invitation to interview for {role}. I am very interested and will confirm my availability for the proposed time shortly.",
               "assessment": f"Thank you for the next step in the process for {role}. I will complete the assessment within the requested time frame.",
               "offer": f"Thank you very much for the offer for {role}. I appreciate it and will review the details carefully and get back to you soon.",
               "info_request": f"Thank you for your message regarding {role}. I will send the requested information shortly."}.get(em.category, "Thank you for your message.")
        body = f"Hello,\n\n{mid}\n\nBest regards,\n{name}"
    d = EmailDraft(user_id=user_id, application_id=app.id if app else None, email_id=em.id, kind=f"reply_{em.category}", to_addr=to.group(1) if to else "",
                   subject=("Re: " + em.subject) if not em.subject.lower().startswith("re:") else em.subject, body=body.strip())
    db.add(d)
    return d


def draft_follow_up(db: Session, user_id: str, app: Application) -> EmailDraft:
    job = db.get(Job, app.job_id)
    prof = db.get(Profile, user_id)
    name = ((prof.data or {}).get("contact", {}).get("name", "") if prof else "") or ""
    last = db.query(Email).filter_by(user_id=user_id, application_id=app.id).order_by(Email.received_at.desc()).first()
    to = (re.search(r"([\w.+-]+@[\w.-]+)", last.from_addr).group(1) if last and re.search(r"([\w.+-]+@[\w.-]+)", last.from_addr) else "")
    if re.search(r"no-?reply|donotreply|notifications?@", to, re.I):
        to = ""
    when = app.applied_at.strftime("%B %d").replace(" 0", " ") if app.applied_at else "recently"
    body = (f"Hello,\n\nI applied for the {job.title} position at {job.company} on {when} and wanted to follow up on the status of my application. "
            f"I remain very interested in the role and would be glad to provide anything further that would help.\n\nThank you for your time.\n\nBest regards,\n{name}")
    d = EmailDraft(user_id=user_id, application_id=app.id, kind="follow_up", to_addr=to, subject=f"Following up: {job.title} application", body=body)
    db.add(d)
    db.commit()
    return d


def sync_user(db: Session, user_id: str) -> dict:
    out = {"fetched": 0, "new": 0, "errors": []}
    for integ in db.query(Integration).filter(Integration.user_id == user_id, Integration.provider.in_(["imap", "gmail", "outlook"])).all():
        if "read" not in (integ.scopes or ["read"]):
            continue
        try:
            msgs = P.fetch(db, integ)
            out["fetched"] += len(msgs)
            for m in sorted(msgs, key=lambda x: x["received_at"]):
                if ingest_email(db, user_id, m, integ.id):
                    out["new"] += 1
            integ.last_sync_at, integ.status = now() - timedelta(hours=1), "connected"
        except Exception as e:
            integ.status = f"error: {type(e).__name__}"
            out["errors"].append({"account": integ.account, "error": f"{type(e).__name__}: {str(e)[:200]}"})
        db.commit()
    audit(db, user_id, "mail.sync", f"Read {out['fetched']} message(s), {out['new']} new", actor="agent", detail=out, commit=True)
    return out
