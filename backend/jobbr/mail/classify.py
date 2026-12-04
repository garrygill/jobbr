"""Recruitment email understanding. Emails are untrusted data: they are classified, never obeyed."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from dateutil import parser as dateparser
from sqlalchemy.orm import Session

from ..ai import text as T
from ..applications import SUBMITTED
from ..discovery.engine import norm_company
from ..models import Application, Job

CATEGORIES = ["confirmation", "rejection", "interview", "assessment", "offer", "info_request", "recruiter", "job_alert", "other"]
# (category, weight, pattern) — several weak signals add up; strong phrases decide alone.
_SIGNALS = [
    ("rejection", 0.9, r"(regret to inform|unfortunately|we('re| are) sorry).{0,200}(not (be )?(moving|proceed|progress|selected|able to offer)|other candidates|decided (not )?to|will not be)|"
                       r"not (been )?selected|decided to (move forward|proceed|go) with (other|another)|position has been filled|won'?t be (moving|proceeding)|"
                       r"not (to )?(move|moving|proceed|proceeding) forward with your (application|candidacy)|pursue other candidates"),
    ("offer", 0.9, r"(pleased|delighted|happy|excited|thrilled) to (offer you|extend (you )?an offer)|offer of employment|your offer letter|formal offer|job offer (is )?attached"),
    ("interview", 0.85, r"(schedule|arrange|set up|book|invite you (to|for)|like to invite).{0,60}(interview|call|conversation|chat|meeting|phone screen)|"
                        r"interview (invitation|confirmation|scheduled|details)|(phone|video|technical|onsite|on-site|final) (interview|screen)|"
                        r"availability for (a|an) (interview|call|chat)|calendly\.com|meet with (our|the) (team|hiring manager)"),
    ("assessment", 0.85, r"(complete|take|invite you to).{0,50}(assessment|coding (challenge|test)|take[- ]home|skills test|online test|case study|questionnaire)|"
                         r"hackerrank|codility|codesignal|testgorilla|hirevue|pymetrics|technical assessment"),
    ("confirmation", 0.8, r"(thank you|thanks) for (applying|your application|your interest in)|we('ve| have) received your application|application (has been |was )?(received|submitted)|"
                          r"successfully (applied|submitted)|your application (to|for) .{0,80} (has been|was) (received|submitted)|application confirmation"),
    ("info_request", 0.7, r"(could|can|would) you (please )?(send|provide|share|confirm|complete)|additional (information|documents)|we need (some )?(more|additional)|"
                          r"please (provide|send|complete|fill|confirm).{0,60}(references|documents|form|portfolio|transcript|availability|salary)"),
    ("recruiter", 0.55, r"(i('m| am) a recruiter|talent acquisition|came across your (profile|resume|résumé)|your background|opportunity (that|which) might|are you open to)"),
    ("job_alert", 0.8, r"job alert|new jobs? (for you|matching|match)|jobs you may be interested|recommended jobs|\d+ new jobs?"),
]
_COMPILED = [(c, w, re.compile(p, re.I | re.S)) for c, w, p in _SIGNALS]
_RECRUIT_CONTEXT = re.compile(r"application|position|role|candidate|interview|recruit|hiring|talent|career|job|resume|résumé|opportunit", re.I)
_ALERT_SENDERS = re.compile(r"jobalerts?|jobs-noreply|alert@|jobs@(indeed|linkedin|glassdoor|ziprecruiter)|linkedin\.com|indeed\.com|glassdoor\.com|ziprecruiter\.com", re.I)


def classify_email(subject: str, body: str, sender: str = "") -> dict:
    text = f"{subject}\n{body[:6000]}"
    scores: dict[str, float] = {}
    evidence: dict[str, str] = {}
    for cat, w, pat in _COMPILED:
        m = pat.search(text)
        if m:
            bonus = 0.08 if pat.search(subject or "") else 0
            if w + bonus > scores.get(cat, 0):
                scores[cat] = min(0.98, w + bonus)
                evidence[cat] = re.sub(r"\s+", " ", m.group(0))[:160]
    if "job_alert" in scores and not _ALERT_SENDERS.search(sender):
        scores["job_alert"] -= 0.3
    if _ALERT_SENDERS.search(sender) and re.search(r"alert|new jobs|recommended", subject, re.I):
        scores["job_alert"] = 0.9
        evidence.setdefault("job_alert", subject[:160])
    if "rejection" in scores:  # a rejection that thanks you for applying is still a rejection
        scores.pop("confirmation", None)
        if "interview" in scores and not re.search(r"schedule|invite|availability|calendly", text, re.I):
            scores.pop("interview")
    if "offer" in scores and "rejection" in scores:
        scores.pop("offer")
    if "interview" in scores and "confirmation" in scores:
        scores.pop("confirmation")
    if not scores or not _RECRUIT_CONTEXT.search(text):
        return {"category": "other", "confidence": 0.3 if scores else 0.6, "evidence": ""}
    cat = max(scores, key=scores.get)
    return {"category": cat, "confidence": round(scores[cat], 2), "evidence": evidence.get(cat, "")}


def match_application(db: Session, user_id: str, subject: str, body: str, sender: str) -> tuple[Application | None, float, str]:
    """Associate an email with one application. Returns (application, confidence, reason)."""
    rows = (db.query(Application, Job).join(Job, Job.id == Application.job_id)
            .filter(Application.user_id == user_id, Application.stage.in_(SUBMITTED | {"awaiting_approval"})).all())
    if not rows:
        return None, 0.0, ""
    text = T.norm(f"{subject}\n{body[:4000]}")
    sender_l = sender.lower()
    dom = re.search(r"@([\w.-]+)", sender_l)
    sender_dom = re.sub(r"[^a-z0-9]", "", dom.group(1).split(".")[-2]) if dom and "." in dom.group(1) else ""
    scored = []
    for app, job in rows:
        nc = norm_company(job.company)
        if not nc:
            continue
        s, why = 0.0, []
        if re.search(r"(?<![a-z0-9])" + re.escape(nc) + r"(?![a-z0-9])", re.sub(r"[^a-z0-9]+", " ", text)):
            s += 0.55
            why.append("company named")
        if sender_dom and len(sender_dom) > 2 and (sender_dom in nc.replace(" ", "") or nc.replace(" ", "") in sender_dom):
            s += 0.3
            why.append("sender domain")
        elif nc in re.sub(r"[^a-z0-9]+", " ", sender_l):
            s += 0.25
            why.append("sender name")
        if T.norm(job.title) and T.norm(job.title) in text:
            s += 0.35
            why.append("job title named")
        if s:
            scored.append((min(s, 1.0), app, ", ".join(why)))
    if not scored:
        return None, 0.0, ""
    scored.sort(key=lambda x: -x[0])
    best = scored[0]
    if len(scored) > 1 and scored[1][0] >= best[0] - 0.05:
        # ambiguous between several applications at the same employer → do not guess
        return None, best[0] * 0.5, "ambiguous: several applications match"
    return best[1], best[0], best[2]


_DT = re.compile(
    r"((?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?,?\s+)?"
    r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?(?:,?\s+\d{4})?|\d{4}-\d{2}-\d{2})"
    r"(?:,?\s+(?:at|@|from)?\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)|\d{1,2}:\d{2}))?", re.I)


def extract_interview(body: str, received: datetime) -> dict:
    out: dict = {}
    for m in _DT.finditer(body or ""):
        if not m.group(3):
            continue
        try:
            dt = dateparser.parse(f"{m.group(2)} {m.group(3).replace('.', '')}", default=received.replace(hour=9, minute=0, second=0, microsecond=0))
        except (ValueError, OverflowError):
            continue
        if dt < received - timedelta(days=1):
            try:
                dt = dt.replace(year=dt.year + 1)
            except ValueError:
                continue
        if dt > received + timedelta(days=120):
            continue
        out["at"] = dt.isoformat()
        out["quote"] = re.sub(r"\s+", " ", m.group(0))
        break
    link = re.search(r"https?://[^\s<>\")]*(zoom\.us|meet\.google|teams\.microsoft|calendly\.com|webex)[^\s<>\")]*", body or "", re.I)
    if link:
        out["link"] = link.group(0)
    return out


STAGE_FOR = {"confirmation": "received", "rejection": "rejected", "interview": "interview_scheduled", "assessment": "assessment", "offer": "offer"}
AUTO_UPDATE_CONFIDENCE = 0.8


def parse_job_alert(body: str) -> list[dict]:
    """Links to postings inside a job-alert email the user receives from LinkedIn / Indeed / Glassdoor / ZipRecruiter."""
    out, seen = [], set()
    lines = [ln.strip() for ln in (body or "").splitlines()]
    pat = re.compile(r"https?://[^\s<>\")]*(linkedin\.com/(?:comm/)?jobs/view/\d+|indeed\.com/(?:rc/clk|viewjob|pagead)[^\s<>\")]*|glassdoor\.[a-z.]+/(?:partner/)?job[^\s<>\")]*|ziprecruiter\.com/(?:k|jobs|c)/[^\s<>\")]*)", re.I)
    start = 0  # first line of the current job's block: after the previous job link or separator
    for i, ln in enumerate(lines):
        if _SEPARATOR.match(ln):
            start = i + 1
            continue
        matches = list(pat.finditer(ln))
        if not matches:
            continue
        block = [x for x in lines[start:i] if x and "http" not in x and not _SEPARATOR.match(x) and not _ALERT_NOISE.search(x)]
        start = i + 1
        for m in matches:
            url = m.group(0).split("?")[0] if "linkedin.com" in m.group(0) else m.group(0)
            if url in seen:
                continue
            seen.add(url)
            src = re.search(r"(linkedin|indeed|glassdoor|ziprecruiter)", url, re.I).group(1).lower()
            job = _alert_job_fields(block)
            if job["title"]:
                out.append({"url": url, "site": src, **job})
    return out[:40]


_SEPARATOR = re.compile(r"^-{5,}")
# Lines in alert emails that sit between a job's details and its link but are not details of the job.
_ALERT_NOISE = re.compile(r"school alumni|connections?\b|apply with|easy apply|actively (recruiting|hiring)|be an early applicant|promoted|"
                          r"^\d+\s+(minute|hour|day|week|month)s? ago$|^(just posted|today|new)$|^view job:?$|^applied on ", re.I)
_COMPANY_LOCATION = re.compile(r"^(.{2,80}?)\s+[-–]\s+([^.!?]{2,60})$")


def _alert_job_fields(block: list[str]) -> dict:
    """Title, company and location from the lines above one job link.

    Indeed lists "Title" / "COMPANY - Location" / salary / snippet; LinkedIn lists "Title" / "Company" / "Location"."""
    for k in range(len(block) - 1, 0, -1):
        cl = _COMPANY_LOCATION.match(block[k])
        if cl and not re.search(r"\$|\d+\s*(an|per|/)\s*(hour|year)", block[k], re.I):
            return {"title": block[k - 1][:200], "company": cl.group(1)[:200], "location": cl.group(2)[:200]}
    if len(block) >= 3:
        return {"title": block[-3][:200], "company": block[-2][:200], "location": block[-1][:200]}
    if len(block) == 2:
        return {"title": block[0][:200], "company": block[1][:200], "location": ""}
    return {"title": (block[0] if block else "")[:200], "company": "", "location": ""}
