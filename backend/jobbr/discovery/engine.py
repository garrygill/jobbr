"""Normalise, de-duplicate and vet discovered jobs, then persist them."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta

from dateutil import parser as dateparser
from sqlalchemy.orm import Session

from ..ai import text as T
from ..models import Job, Profile, SourceConfig, now
from ..schemas import RawJob
from ..security import audit, sanitize_untrusted
from . import sources as S

STALE_DAYS = 60
_SUFFIX = re.compile(r"\b(inc|llc|ltd|limited|corp|corporation|co|company|gmbh|plc|group|holdings|technologies|technology)\b\.?", re.I)


def norm_company(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _SUFFIX.sub("", (name or "").lower())).strip()


def norm_title(title: str) -> str:
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", (title or "").lower())
    t = re.sub(r"\b(remote|hybrid|onsite|on-site|m/f/d|f/m/d|m/w/d|h/f|urgent|hiring|new)\b", " ", t)
    t = re.sub(r"\bsr\b\.?", "senior", t)
    t = re.sub(r"\bjr\b\.?", "junior", t)
    return re.sub(r"[^a-z0-9+#]+", " ", t).strip()


def norm_location(loc: str) -> str:
    first = re.split(r"[;|/]| or ", (loc or "").lower())[0]
    return re.sub(r"[^a-z]+", " ", first.split(",")[0]).strip()


def fingerprint(company: str, title: str, location: str) -> str:
    key = f"{norm_company(company)}|{norm_title(title)}|{norm_location(location)}"
    return hashlib.sha1(key.encode()).hexdigest()


def _shingles(text: str) -> set[str]:
    toks = T.tokens(text)[:400]
    return {" ".join(toks[i:i + 3]) for i in range(0, max(len(toks) - 2, 0), 2)}


def similarity(a: str, b: str) -> float:
    sa, sb = _shingles(a), _shingles(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def parse_dt(v) -> datetime | None:
    if not v:
        return None
    try:
        d = dateparser.parse(str(v))
        return d.replace(tzinfo=None) - (d.utcoffset() or timedelta(0)) if d.tzinfo else d
    except (ValueError, OverflowError, TypeError):
        return None


# ---------------------------------------------------------------- fraud heuristics

_FRAUD = [
    (35, "asks_for_payment", r"(registration|training|processing|starter kit|equipment|application|onboarding) fee|pay (a |an )?(deposit|fee)|"
                             r"purchase (your own )?(equipment|starter|kit)|send (us )?money|refundable deposit"),
    (30, "requests_financial_identity_data", r"(bank (account )?(details|number|login)|credit card (number|details)|social security number|\bssn\b|"
                                             r"copy of (your )?(passport|id card|driver'?s licen[cs]e)).{0,60}(apply|application|before|upfront|to proceed|send)|"
                                             r"(send|provide|submit).{0,40}(bank (account )?(details|number)|credit card|social security number|\bssn\b)"),
    (25, "off_platform_contact", r"(contact|message|text|reach|add|chat with) (us|me|the (hiring )?manager|hr).{0,30}(telegram|whatsapp|signal|wechat|icq)|"
                                 r"(telegram|whatsapp)\s*[:@+]"),
    (20, "cheque_or_crypto_scheme", r"(cash(ier'?s)?|deposit) (a |the )?che(ck|que)|money order|wire transfer|western union|gift cards?|"
                                    r"(paid|payment|salary) in (bitcoin|crypto|usdt)|reship(ping)?|package forward"),
    (20, "unrealistic_earnings", r"(earn|make) (up to )?\$?\d{3,5}\+? ?(/| per | a )(day|week) (from|working from) home|no experience (needed|required|necessary).{0,60}"
                                 r"\$\d{3,}|guaranteed (income|job|earnings)|get rich|unlimited earning"),
    (15, "pressure_tactics", r"(immediate|instant) (hire|hiring|start)\b.{0,40}no interview|no interview (needed|required)|act now|limited (spots|slots)|"
                             r"hired on the spot|apply (now )?before it'?s too late"),
    (10, "personal_email_contact", r"[\w.+-]+@(gmail|yahoo|hotmail|outlook|aol|proton|protonmail|mail|yandex)\.(com|ru|me)"),
    (10, "url_shortener", r"\b(bit\.ly|tinyurl\.com|t\.co|goo\.gl|rb\.gy|cutt\.ly|is\.gd)/"),
]


def fraud_assessment(job: RawJob | Job, description: str) -> dict:
    """Heuristic risk score 0-100 with the reasons shown to the user. Not proof of fraud."""
    score, reasons = 0, []
    for pts, name, pat in _FRAUD:
        if re.search(pat, description, re.I):
            score += pts
            reasons.append(name)
    if len(description) < 200:
        score += 10
        reasons.append("very_short_description")
    if not (job.company or "").strip():
        score += 15
        reasons.append("no_company_name")
    annual_max = T.annualize(job.salary_max, job.salary_period or "year")
    if annual_max and annual_max > 400000 and T.seniority(job.title) in ("intern", "junior", "mid") and (job.salary_currency or "USD") in ("USD", "CAD", "GBP", "EUR", "AUD"):
        score += 20
        reasons.append("implausible_salary_for_level")
    if job.direct and score:
        score = int(score * 0.7)  # posted on the employer's own ATS: somewhat lower risk
    return {"fraud_score": min(score, 100), "fraud_reasons": reasons}


# ---------------------------------------------------------------- ingest


def ingest(db: Session, user_id: str, raws: list[RawJob], user_skills: list[str] | None = None) -> dict:
    stats = {"new": 0, "updated": 0, "duplicates": 0, "suspicious": 0, "expired": 0}
    for raw in raws:
        if not raw.title or not raw.source_id:
            continue
        existing = db.query(Job).filter_by(user_id=user_id, source=raw.source, source_id=raw.source_id).first()
        desc, inj_flags = sanitize_untrusted(raw.description)
        title, _ = sanitize_untrusted(raw.title, 400)
        company, _ = sanitize_untrusted(raw.company, 250)
        location, _ = sanitize_untrusted(raw.location, 400)
        if existing:
            existing.last_seen_at = now()
            if existing.status == "expired" and not _is_expired(existing):
                existing.status = "active"
            if desc and desc != existing.description:
                existing.description = desc
                existing.analysis, existing.match, existing.match_score, existing.embedding = {}, {}, None, None
            stats["updated"] += 1
            continue
        sal = {"min": raw.salary_min, "max": raw.salary_max, "currency": raw.salary_currency, "period": raw.salary_period}
        if not sal["min"]:
            parsed = T.parse_salary(desc)
            if parsed:
                sal = parsed
        job = Job(
            user_id=user_id, source=raw.source, source_id=raw.source_id[:300], url=raw.url[:2000], apply_url=(raw.apply_url or raw.url)[:2000],
            direct=raw.direct, company=company, title=title, location=location,
            work_mode=raw.work_mode if raw.work_mode in ("remote", "hybrid", "onsite") else T.detect_work_mode(desc, location + " " + title),
            employment_type=(raw.employment_type or T.detect_employment_type(title + "\n" + desc[:1500])).lower()[:40],
            industry=raw.industry[:100], salary_min=sal.get("min"), salary_max=sal.get("max") or sal.get("min"),
            salary_currency=(sal.get("currency") or "")[:8], salary_period=sal.get("period") or "",
            description=desc, posted_at=parse_dt(raw.posted_at), closes_at=parse_dt(raw.closes_at),
            fingerprint=fingerprint(company, title, location),
        )
        flags = fraud_assessment(job, desc)
        if inj_flags:
            flags["content_flags"] = inj_flags
        job.flags = flags
        job.analysis = T.analyze_job_text(title, desc, user_skills)
        if _is_expired(job):
            job.status = "expired"
            stats["expired"] += 1
        elif flags["fraud_score"] >= 40:
            job.status = "suspicious"
            stats["suspicious"] += 1
        db.add(job)
        db.flush()
        if job.status in ("active", "suspicious") and _link_duplicate(db, job):
            stats["duplicates"] += 1
        else:
            stats["new"] += 1
    db.commit()
    return stats


def _is_expired(job: Job) -> bool:
    if job.closes_at and job.closes_at < now():
        return True
    return bool(job.posted_at and job.posted_at < now() - timedelta(days=STALE_DAYS))


def _link_duplicate(db: Session, job: Job) -> bool:
    """Same employer + title + city → one opportunity. The direct employer posting becomes canonical."""
    peers = (db.query(Job).filter(Job.user_id == job.user_id, Job.id != job.id, Job.canonical_id.is_(None),
                                  Job.fingerprint == job.fingerprint, Job.status != "duplicate").all())
    if not peers:
        # Fuzzy: same company, near-identical description under a slightly different title/location string.
        nc = norm_company(job.company)
        if nc:
            cands = (db.query(Job).filter(Job.user_id == job.user_id, Job.id != job.id, Job.canonical_id.is_(None),
                                          Job.status != "duplicate", Job.company.ilike(f"%{job.company[:40]}%")).limit(50).all())
            peers = [c for c in cands if norm_company(c.company) == nc and norm_title(c.title) == norm_title(job.title)
                     and similarity(c.description, job.description) > 0.8]
    if not peers:
        return False
    canon = peers[0]
    if job.direct and not canon.direct:
        # Prefer applying on the employer's own site: promote the new row, demote the old one.
        job.flags = {**job.flags, "also_on": [{"source": canon.source, "url": canon.url}] + canon.flags.get("also_on", [])}
        job.saved, job.dismissed = canon.saved, canon.dismissed
        from ..models import Application

        if db.query(Application).filter_by(job_id=canon.id).first():
            # An application already exists against the older row; keep it canonical to avoid a duplicate application.
            job.status, job.canonical_id = "duplicate", canon.id
            return True
        canon.status, canon.canonical_id = "duplicate", job.id
        return True
    canon.flags = {**canon.flags, "also_on": canon.flags.get("also_on", []) + [{"source": job.source, "url": job.url}]}
    job.status, job.canonical_id = "duplicate", canon.id
    return True


def search_query(prefs: dict) -> dict:
    return {"titles": prefs.get("desired_titles", []) + prefs.get("keywords", []), "locations": prefs.get("locations", [])}


def sync_sources(db: Session, user_id: str, only: str | None = None, progress=None) -> dict:
    """Pull every enabled source for a user. Failures are isolated per source and reported."""
    profile = db.get(Profile, user_id)
    prefs = (profile.preferences if profile else {}) or {}
    skills = T.profile_skill_names(profile.data) if profile and profile.data else []
    q = db.query(SourceConfig).filter_by(user_id=user_id, enabled=True)
    if only:
        q = q.filter_by(id=only)
    totals = {"new": 0, "updated": 0, "duplicates": 0, "suspicious": 0, "expired": 0, "sources": 0, "errors": []}
    for cfg in q.all():
        spec = S.SOURCES.get(cfg.kind)
        if not spec:
            continue
        if progress:
            progress(f"Checking {cfg.label or cfg.kind}")
        started = now()
        try:
            raws = spec["fn"](cfg.config or {}, search_query(prefs))
            stats = ingest(db, user_id, raws, skills)
            cfg.last_status, cfg.last_count = "ok", len(raws)
            for k in ("new", "updated", "duplicates", "suspicious", "expired"):
                totals[k] += stats[k]
            if spec["type"] == "employer" or cfg.kind == "mock":
                # Board no longer lists a posting → it has closed.
                gone = (db.query(Job).filter(Job.user_id == user_id, Job.source == cfg.kind, Job.status == "active",
                                             Job.last_seen_at < started, Job.source_id.like(f"{_prefix(cfg)}%")).all())
                for j in gone:
                    j.status = "expired"
                    j.flags = {**j.flags, "expired_reason": "no longer listed by employer"}
                    totals["expired"] += 1
        except S.SourceError as e:
            cfg.last_status = str(e)[:500]
            totals["errors"].append({"source": cfg.label or cfg.kind, "error": str(e)})
        except Exception as e:  # network errors, schema drift
            cfg.last_status = f"error: {type(e).__name__}: {e}"[:500]
            totals["errors"].append({"source": cfg.label or cfg.kind, "error": cfg.last_status})
        cfg.last_sync_at = now()
        totals["sources"] += 1
        db.commit()
    for j in db.query(Job).filter(Job.user_id == user_id, Job.status == "active").all():
        if _is_expired(j):
            j.status = "expired"
            totals["expired"] += 1
    audit(db, user_id, "discovery.sync", f"Checked {totals['sources']} sources: {totals['new']} new jobs", actor="agent", detail=totals)
    db.commit()
    return totals


def _prefix(cfg: SourceConfig) -> str:
    c = cfg.config or {}
    return f"{c['token']}:" if c.get("token") else f"{c['tenant']}:" if c.get("tenant") else ""
