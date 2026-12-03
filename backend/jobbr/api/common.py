from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import Application, CoverLetter, Job, Profile, Resume
from ..schemas import Preferences, ProfileData


def iso(d):
    return d.isoformat() + "Z" if d else None


def owned(db: Session, model, id_: str, user_id: str):
    obj = db.get(model, id_)
    if not obj or getattr(obj, "user_id", None) != user_id:
        raise HTTPException(404, "Not found")
    return obj


def get_profile(db: Session, user_id: str) -> Profile:
    p = db.get(Profile, user_id)
    if not p:
        p = Profile(user_id=user_id, data=ProfileData().model_dump(), preferences=Preferences().model_dump())
        db.add(p)
        db.commit()
    return p


def job_out(j: Job, full: bool = False, application: Application | None = None) -> dict:
    m = j.match or {}
    out = {
        "id": j.id, "source": j.source, "url": j.url, "apply_url": j.apply_url, "direct": j.direct, "company": j.company, "title": j.title,
        "location": j.location, "work_mode": j.work_mode, "employment_type": j.employment_type, "industry": j.industry,
        "salary": {"min": j.salary_min, "max": j.salary_max, "currency": j.salary_currency, "period": j.salary_period} if j.salary_max else None,
        "posted_at": iso(j.posted_at), "closes_at": iso(j.closes_at), "fetched_at": iso(j.fetched_at), "status": j.status,
        "match_score": j.match_score, "verdict": m.get("verdict"), "saved": j.saved, "dismissed": j.dismissed,
        "flags": {k: v for k, v in (j.flags or {}).items() if k != "research"},
        "matched_skills": m.get("matched_skills", [])[:8], "missing_required": m.get("missing_required", [])[:6],
        "application": {"id": application.id, "stage": application.stage} if application else None,
    }
    if full:
        out.update(description=j.description, analysis=j.analysis, match=m, canonical_id=j.canonical_id)
    return out


def resume_out(r: Resume, full: bool = True) -> dict:
    rev = r.review or {}
    out = {"id": r.id, "kind": r.kind, "job_id": r.job_id, "version": r.version, "parent_id": r.parent_id, "title": r.title, "submitted": r.submitted,
           "created_at": iso(r.created_at), "score": (rev.get("after") or {}).get("overall"), "score_before": (rev.get("master_baseline") or {}).get("overall"),
           "changes": r.changes}
    if full:
        out.update(content=r.content, text=r.text, review=rev)
    return out


def letter_out(c: CoverLetter) -> dict:
    return {"id": c.id, "job_id": c.job_id, "version": c.version, "title": c.title, "text": c.text, "generated_by": c.generated_by,
            "submitted": c.submitted, "created_at": iso(c.created_at)}


def app_out(a: Application, j: Job | None) -> dict:
    return {"id": a.id, "stage": a.stage, "mode": a.mode, "job_id": a.job_id, "resume_id": a.resume_id, "cover_letter_id": a.cover_letter_id,
            "applied_at": iso(a.applied_at), "created_at": iso(a.created_at), "updated_at": iso(a.updated_at), "follow_up_at": iso(a.follow_up_at),
            "notes": a.notes, "interview": a.interview, "confirmation": {k: v for k, v in (a.confirmation or {}).items() if k != "screenshot"},
            "job": job_out(j) if j else None}
