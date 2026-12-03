"""Auth, profile, résumé builder/enhancer, sources, jobs, résumés, ATS analyzer, cover letters, answers."""
from __future__ import annotations

import time
from collections import defaultdict
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import applications as A
from .. import screening
from ..agent import orchestrator as O
from ..ai import text as T
from ..ai.llm import LLM, get_ollama
from ..config import get_settings
from ..db import get_db
from ..discovery import engine as D
from ..discovery import sources as S
from ..matching import match_job, match_pending
from ..models import Answer, Application, CoverLetter, Job, Resume, SourceConfig, User
from ..privacy import delete_account, export_account
from ..queue import enqueue
from ..resume import enhance as E
from ..resume import parser as P
from ..resume import review as RV
from ..resume import service as RS
from ..resume import tailor as TL
from ..schemas import Preferences, ProfileData, RawJob, ResumeDoc
from ..security import audit, create_session, current_user, destroy_session, hash_password, sanitize_untrusted, verify_password
from .common import get_profile, iso, job_out, letter_out, owned, resume_out

router = APIRouter(prefix="/api")
_attempts: dict[str, list[float]] = defaultdict(list)


def _throttle(key: str, limit: int = 8, window: int = 300):
    t = time.time()
    _attempts[key] = [x for x in _attempts[key] if t - x < window]
    if len(_attempts[key]) >= limit:
        raise HTTPException(429, "Too many attempts. Try again in a few minutes.")
    _attempts[key].append(t)


def _set_cookie(resp: Response, token: str):
    s = get_settings()
    resp.set_cookie("jobbr_session", token, max_age=s.session_days * 86400, httponly=True, samesite="lax", secure=s.cookie_secure, path="/")


def _user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "onboarded": u.onboarded, "settings": u.settings or {}}


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)
    name: str = ""


@router.get("/status")
def status(db: Session = Depends(get_db)):
    st = get_ollama().status()
    s = get_settings()
    return {"version": "0.1.0", "has_users": db.query(User).count() > 0, "ollama": {"running": st["running"], "models": len(st["models"])},
            "mock_portal": s.enable_mock_portal, "queue": "redis" if s.redis_url else "in-process",
            "database": "postgresql" if s.db_url.startswith("postgresql") else "sqlite"}


@router.post("/auth/register")
def register(body: Credentials, request: Request, resp: Response, db: Session = Depends(get_db)):
    _throttle("reg:" + (request.client.host if request.client else ""))
    email = body.email.strip().lower()
    if db.query(User).filter_by(email=email).first():
        raise HTTPException(409, "An account with this email already exists.")
    u = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password), settings={"theme": "system"})
    db.add(u)
    db.commit()
    p = get_profile(db, u.id)
    p.data = {**p.data, "contact": {**p.data.get("contact", {}), "name": u.name, "email": u.email}}
    if get_settings().enable_mock_portal:
        db.add(SourceConfig(user_id=u.id, kind="mock", label="Simulated employer portal (testing)", config={}))
    audit(db, u.id, "auth.register", "Account created", commit=True)
    _set_cookie(resp, create_session(db, u))
    return _user_out(u)


@router.post("/auth/login")
def login(body: Credentials, request: Request, resp: Response, db: Session = Depends(get_db)):
    _throttle("login:" + body.email.lower())
    u = db.query(User).filter_by(email=body.email.strip().lower()).first()
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Incorrect email or password.")
    _set_cookie(resp, create_session(db, u))
    return _user_out(u)


@router.post("/auth/logout")
def logout(request: Request, resp: Response, db: Session = Depends(get_db)):
    tok = request.cookies.get("jobbr_session")
    if tok:
        destroy_session(db, tok)
    resp.delete_cookie("jobbr_session", path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return _user_out(user)


class MePatch(BaseModel):
    name: str | None = None
    onboarded: bool | None = None
    settings: dict | None = None


@router.patch("/me")
def patch_me(body: MePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.name is not None:
        user.name = body.name[:200]
    if body.onboarded is not None:
        user.onboarded = body.onboarded
    if body.settings is not None:
        allowed = {k: v for k, v in body.settings.items() if k in ("theme", "retention_days", "ats_profile")}
        user.settings = {**(user.settings or {}), **allowed}
    db.commit()
    return _user_out(user)


@router.get("/me/export")
def export_me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    data = export_account(db, user)
    audit(db, user.id, "privacy.export", "Account data exported", commit=True)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="jobbr-export.zip"'})


class DeleteBody(BaseModel):
    password: str


@router.post("/me/delete")
def delete_me(body: DeleteBody, resp: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Password is incorrect.")
    delete_account(db, user)
    resp.delete_cookie("jobbr_session", path="/")
    return {"ok": True}


# ------------------------------------------------------------------ profile, builder, enhancer


def _profile_out(p) -> dict:
    return {"data": ProfileData.model_validate(p.data or {}).model_dump(), "preferences": Preferences.model_validate(p.preferences or {}).model_dump(),
            "years_experience": T.profile_years(p.data or {}), "updated_at": iso(p.updated_at),
            "complete": bool((p.data or {}).get("experience") or (p.data or {}).get("skills"))}


@router.get("/profile")
def profile_get(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _profile_out(get_profile(db, user.id))


class ProfilePut(BaseModel):
    data: ProfileData | None = None
    preferences: Preferences | None = None


@router.put("/profile")
def profile_put(body: ProfilePut, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_profile(db, user.id)
    changed = False
    if body.data is not None:
        new = body.data.model_dump()
        for e in new["experience"]:
            e["bullets"] = [b.strip() for b in e["bullets"] if b.strip()]
            if e["current"]:
                e["end"] = ""
        new["experience"].sort(key=lambda e: (not e["current"], e["start"] or ""), reverse=False)
        new["experience"].sort(key=lambda e: e["start"] or "", reverse=True)
        changed = new != p.data
        p.data = new
    if body.preferences is not None:
        changed = changed or body.preferences.model_dump() != p.preferences
        p.preferences = body.preferences.model_dump()
    if changed:
        if body.data is not None:
            RS.save_master(db, user.id, p.data)
        # Scores depend on the profile: clear them so they are recomputed.
        db.query(Job).filter(Job.user_id == user.id, Job.status.in_(["active", "suspicious"])).update({Job.match_score: None, Job.match: {}}, synchronize_session=False)
        audit(db, user.id, "profile.update", "Professional profile updated")
        db.commit()
        enqueue(db, "match.all", {}, user.id)
    return _profile_out(p)


@router.post("/profile/import")
async def profile_import(file: UploadFile = File(...), user: User = Depends(current_user), db: Session = Depends(get_db)):
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "File is larger than 10 MB.")
    try:
        text, engine = P.extract_text(data, file.filename or "resume.txt")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "This file could not be read. Try exporting it as PDF or DOCX again.")
    text, _ = sanitize_untrusted(text, 60000)
    if len(text.strip()) < 80:
        raise HTTPException(422, "Very little text was found. If this is a scanned image, upload a text-based PDF or DOCX.")
    parsed, method = P.parse_resume(text, LLM.for_user(db, user.id))
    d = RS.user_dir(user.id, "uploads")
    safe = "".join(c for c in (file.filename or "resume") if c.isalnum() or c in "._- ")[:80] or "resume"
    (d / safe).write_bytes(data)
    get_profile(db, user.id).source_file = str(d / safe)
    audit(db, user.id, "profile.import", f"Parsed {safe}", detail={"engine": engine, "method": method}, commit=True)
    return {"parsed": parsed, "engine": engine, "method": method, "characters": len(text),
            "note": "Review every field before saving. Parsing is automatic and can misread layout."}


class EnhanceBody(BaseModel):
    target_title: str = ""


@router.post("/resume/enhance")
def resume_enhance(body: EnhanceBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_profile(db, user.id)
    return E.enhance_profile(p.data or {}, LLM.for_user(db, user.id), body.target_title)


class ApplyEnhance(BaseModel):
    bullets: list[dict] = Field(default_factory=list)  # [{path:{experience,bullet}, text}]
    summary: str | None = None
    add_skills: list[str] = Field(default_factory=list)


@router.post("/resume/enhance/apply")
def resume_enhance_apply(body: ApplyEnhance, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_profile(db, user.id)
    data = ProfileData.model_validate(p.data or {}).model_dump()
    n = 0
    for b in body.bullets:
        try:
            E.apply_suggestion(data, b["path"], str(b["text"]))
            n += 1
        except (KeyError, IndexError, TypeError):
            raise HTTPException(400, "A suggestion no longer matches your profile. Refresh and try again.")
    if body.summary is not None:
        data["summary"] = body.summary.strip()
    have = {T.canonical_skill(s["name"]) for s in data["skills"]}
    evidence = set(T.profile_evidence_skills(data))
    for s in body.add_skills:
        c = T.canonical_skill(s)
        if c in have:
            continue
        if c not in evidence:
            raise HTTPException(400, f"“{s}” is not evidenced in your experience. Add it in your profile if you have it.")
        data["skills"].append({"name": s, "category": T.skill_category(s), "years": None})
        have.add(c)
    p.data = data
    r = RS.save_master(db, user.id, data, f"Enhancer: {n} bullet(s) updated" + (", summary updated" if body.summary is not None else "")
                       + (f", {len(body.add_skills)} skill(s) added" if body.add_skills else ""))
    audit(db, user.id, "resume.enhance", "Accepted résumé improvements", detail={"bullets": n})
    db.commit()
    return {"profile": _profile_out(p), "master_resume_id": r.id}


class NotesBody(BaseModel):
    notes: str
    title: str = ""
    company: str = ""


@router.post("/resume/builder/bullets")
def builder_bullets(body: NotesBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    bullets, engine = E.bullets_from_notes(body.notes, body.title, body.company, LLM.for_user(db, user.id))
    return {"bullets": bullets, "engine": engine, "note": "Built only from your notes. Add real numbers yourself where you have them."}


@router.post("/resume/builder/master")
def builder_master(user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_profile(db, user.id)
    if not (p.data or {}).get("experience") and not (p.data or {}).get("skills"):
        raise HTTPException(422, "Add some experience or skills first.")
    r = RS.save_master(db, user.id, p.data, "Built from profile")
    db.commit()
    return resume_out(r)


# ------------------------------------------------------------------ sources & discovery


def _source_out(s: SourceConfig) -> dict:
    cfg = {k: ("••••" if k in ("key", "app_key") else v) for k, v in (s.config or {}).items()}
    return {"id": s.id, "kind": s.kind, "label": s.label, "config": cfg, "enabled": s.enabled, "last_sync_at": iso(s.last_sync_at),
            "last_status": s.last_status, "last_count": s.last_count}


@router.get("/sources")
def sources_list(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"configured": [_source_out(s) for s in db.query(SourceConfig).filter_by(user_id=user.id).all()],
            "catalog": [{"kind": k, "label": v["label"], "needs": v["needs"], "type": v["type"], "needs_key": v.get("key", False)}
                        for k, v in S.SOURCES.items() if k != "mock" or get_settings().enable_mock_portal],
            "restricted": [{"site": k, "how": v} for k, v in S.RESTRICTED.items()]}


class SourceBody(BaseModel):
    kind: str
    label: str = ""
    config: dict = Field(default_factory=dict)
    enabled: bool = True


@router.post("/sources")
def sources_add(body: SourceBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    spec = S.SOURCES.get(body.kind)
    if not spec:
        raise HTTPException(400, "Unknown source type.")
    cfg = {k: str(v).strip() for k, v in body.config.items() if isinstance(v, (str, int, float)) and str(v).strip()}
    missing = [n for n in spec["needs"] if not cfg.get(n)]
    if missing:
        raise HTTPException(422, "Missing: " + ", ".join(missing))
    if "token" in cfg and not all(c.isalnum() or c in "-_." for c in cfg["token"]):
        raise HTTPException(422, "The board token should be the short company identifier from the careers URL.")
    s = SourceConfig(user_id=user.id, kind=body.kind, label=body.label or f"{cfg.get('company') or cfg.get('token') or spec['label']}", config=cfg, enabled=body.enabled)
    db.add(s)
    audit(db, user.id, "source.add", s.label, target_type="source")
    db.commit()
    return _source_out(s)


class SourcePatch(BaseModel):
    enabled: bool | None = None
    label: str | None = None


@router.patch("/sources/{sid}")
def sources_patch(sid: str, body: SourcePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = owned(db, SourceConfig, sid, user.id)
    if body.enabled is not None:
        s.enabled = body.enabled
    if body.label is not None:
        s.label = body.label[:200]
    db.commit()
    return _source_out(s)


@router.delete("/sources/{sid}")
def sources_delete(sid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(owned(db, SourceConfig, sid, user.id))
    db.commit()
    return {"ok": True}


class DetectBody(BaseModel):
    url: str


@router.post("/sources/detect")
def sources_detect(body: DetectBody, user: User = Depends(current_user)):
    """Recognise which ATS an employer's careers page uses, from the URL (and the page, if the URL alone is not enough)."""
    from ..security import is_public_http_url

    hit = S.detect_ats(body.url)
    if not hit and is_public_http_url(body.url):
        try:
            hit = S.detect_ats(S.http("GET", body.url, headers={"Accept": "text/html"}).text[:400000])
        except Exception:
            hit = None
    if not hit:
        return {"detected": None, "message": "No supported ATS recognised. You can still import individual postings by URL."}
    msg = S.RESTRICTED.get(hit["kind"], "")
    return {"detected": hit, "supported": hit["kind"] in S.SOURCES, "message": msg}


@router.post("/discovery/run")
def discovery_run(user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = enqueue(db, "discovery.sync", {}, user.id)
    return {"task_id": t.id}


# ------------------------------------------------------------------ jobs


@router.get("/jobs")
def jobs_list(view: str = "all", q: str = "", work_mode: str = "", source: str = "", min_score: float = 0, sort: str = "score", page: int = 1,
              page_size: int = 30, user: User = Depends(current_user), db: Session = Depends(get_db)):
    query = db.query(Job).filter(Job.user_id == user.id)
    if view == "saved":
        query = query.filter(Job.saved.is_(True), Job.status != "duplicate")
    elif view == "recommended":
        from ..agent.rules import get_settings_row, rules_of

        floor = rules_of(get_settings_row(db, user.id)).min_match_score
        query = query.filter(Job.status == "active", Job.dismissed.is_(False), Job.match_score >= floor)
    elif view in ("suspicious", "expired", "duplicate"):
        query = query.filter(Job.status == view)
    elif view == "dismissed":
        query = query.filter(Job.dismissed.is_(True))
    else:
        query = query.filter(Job.status == "active", Job.dismissed.is_(False))
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(Job.title.ilike(like), Job.company.ilike(like), Job.location.ilike(like)))
    if work_mode:
        query = query.filter(Job.work_mode == work_mode)
    if source:
        query = query.filter(Job.source == source)
    if min_score:
        query = query.filter(Job.match_score >= min_score)
    total = query.count()
    order = {"score": [Job.match_score.is_(None), Job.match_score.desc(), Job.direct.desc()], "newest": [Job.posted_at.is_(None), Job.posted_at.desc()],
             "added": [Job.fetched_at.desc()]}.get(sort, [Job.match_score.desc()])
    page_size = max(1, min(page_size, 100))
    rows = query.order_by(*order).offset((max(page, 1) - 1) * page_size).limit(page_size).all()
    apps = {a.job_id: a for a in db.query(Application).filter(Application.user_id == user.id, Application.job_id.in_([j.id for j in rows] or [""]))}
    counts = {v: db.query(Job).filter(Job.user_id == user.id, Job.status == v).count() for v in ("active", "suspicious", "expired", "duplicate")}
    counts["saved"] = db.query(Job).filter(Job.user_id == user.id, Job.saved.is_(True)).count()
    return {"items": [job_out(j, application=apps.get(j.id)) for j in rows], "total": total, "page": page, "page_size": page_size, "counts": counts,
            "sources": [s for (s,) in db.query(Job.source).filter(Job.user_id == user.id).distinct()]}


@router.get("/jobs/{jid}")
def job_get(jid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = owned(db, Job, jid, user.id)
    if j.match_score is None and j.status != "duplicate":
        p = get_profile(db, user.id)
        if (p.data or {}).get("experience") or (p.data or {}).get("skills"):
            match_job(db, j, p)
            db.commit()
    app = db.query(Application).filter_by(user_id=user.id, job_id=j.id).first()
    out = job_out(j, full=True, application=app)
    out["resumes"] = [resume_out(r, full=False) for r in db.query(Resume).filter_by(user_id=user.id, job_id=j.id).order_by(Resume.version.desc())]
    from ..agent.rules import evaluate_job, get_settings_row, rules_of

    out["rules"] = evaluate_job(rules_of(get_settings_row(db, user.id)), j, get_profile(db, user.id).preferences or {})
    return out


class JobPatch(BaseModel):
    saved: bool | None = None
    dismissed: bool | None = None
    status: str | None = None


@router.patch("/jobs/{jid}")
def job_patch(jid: str, body: JobPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = owned(db, Job, jid, user.id)
    if body.saved is not None:
        j.saved = body.saved
    if body.dismissed is not None:
        j.dismissed = body.dismissed
    if body.status in ("active", "suspicious", "expired"):
        j.status = body.status  # the user can overrule the automatic fraud/expiry assessment
        j.flags = {**(j.flags or {}), "status_set_by_user": True}
    db.commit()
    return job_out(j)


class ImportBody(BaseModel):
    url: str = ""
    title: str = ""
    company: str = ""
    location: str = ""
    description: str = ""


@router.post("/jobs/import")
def job_import(body: ImportBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Add one posting: by URL (reads the page's public JobPosting metadata) or by pasting the description."""
    if body.description.strip() and body.title.strip():
        raw = RawJob(source="manual", source_id=body.url or f"manual:{hash((body.title, body.company, body.description[:200])) & 0xffffffff:x}",
                     url=body.url, apply_url=body.url, company=body.company, title=body.title, location=body.location, description=body.description)
    elif body.url.strip():
        try:
            raw = S.import_url(body.url.strip())
        except S.SourceError as e:
            raise HTTPException(422, str(e))
    else:
        raise HTTPException(422, "Provide a URL, or a title and description.")
    p = get_profile(db, user.id)
    D.ingest(db, user.id, [raw], T.profile_skill_names(p.data or {}))
    j = db.query(Job).filter_by(user_id=user.id, source=raw.source, source_id=raw.source_id[:300]).first()
    if j.canonical_id:
        j = db.get(Job, j.canonical_id)
    match_pending(db, user.id)
    audit(db, user.id, "job.import", f"{j.title} at {j.company}", target_type="job", target_id=j.id, commit=True)
    return job_out(j, full=True)


class MatchBody(BaseModel):
    use_llm: bool = False


@router.post("/jobs/{jid}/match")
def job_match(jid: str, body: MatchBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = owned(db, Job, jid, user.id)
    p = get_profile(db, user.id)
    j.analysis = T.analyze_job_text(j.title, j.description, T.profile_skill_names(p.data or {}))
    match_job(db, j, p, use_llm=body.use_llm)
    db.commit()
    return job_out(j, full=True)


@router.post("/jobs/{jid}/track")
def job_track(jid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = owned(db, Job, jid, user.id)
    app, created = A.ensure_application(db, user.id, j)
    if created:
        A.transition(db, app, "shortlisted", summary="Shortlisted by you")
    db.commit()
    return {"application_id": app.id, "created": created, "stage": app.stage}


@router.post("/jobs/{jid}/apply")
def job_apply(jid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Start the application pipeline for this job in the current agent mode."""
    j = owned(db, Job, jid, user.id)
    if j.status == "expired":
        raise HTTPException(409, "This posting has expired.")
    from ..agent.rules import get_settings_row

    s = get_settings_row(db, user.id)
    if s.emergency_stop:
        raise HTTPException(409, "Emergency stop is active. Clear it in the agent workspace first.")
    if s.paused:
        s.paused = False  # an explicit user request to prepare this application resumes the agent
        db.commit()
    run, app, status = O.queue_application(db, user.id, j, user_started=True, actor="user")
    if status == "already applied":
        raise HTTPException(409, "You have already applied to this role.")
    return {"run_id": run.id if run else None, "application_id": app.id, "status": status}


# ------------------------------------------------------------------ résumés, ATS analyzer, cover letters


@router.get("/resumes")
def resumes_list(job_id: str = "", kind: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(Resume).filter_by(user_id=user.id)
    if job_id:
        q = q.filter_by(job_id=job_id)
    if kind:
        q = q.filter_by(kind=kind)
    rows = q.order_by(Resume.created_at.desc()).limit(200).all()
    jobs = {j.id: j for j in db.query(Job).filter(Job.id.in_([r.job_id for r in rows if r.job_id] or [""]))}
    return [{**resume_out(r, full=False), "job": {"title": jobs[r.job_id].title, "company": jobs[r.job_id].company} if r.job_id in jobs else None} for r in rows]


@router.get("/resumes/{rid}")
def resume_get(rid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = owned(db, Resume, rid, user.id)
    out = resume_out(r)
    if r.parent_id:
        parent = db.get(Resume, r.parent_id)
        out["parent"] = {"id": parent.id, "version": parent.version, "text": parent.text} if parent else None
    p = get_profile(db, user.id)
    out["master_text"] = TL.doc_to_text(TL.build_base_doc(p.data or {}))
    return out


class TailorBody(BaseModel):
    job_id: str
    ats_profile: str = "generic"
    max_iterations: int = Field(default=3, ge=0, le=6)


@router.post("/resumes/tailor")
def resume_tailor(body: TailorBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = owned(db, Job, body.job_id, user.id)
    p = get_profile(db, user.id)
    if not (p.data or {}).get("experience") and not (p.data or {}).get("skills"):
        raise HTTPException(422, "Complete your professional profile first: a résumé can only be built from your real experience.")
    r = RS.create_tailored(db, user.id, j, p, LLM.for_user(db, user.id), ats_profile=body.ats_profile, max_iterations=body.max_iterations)
    db.commit()
    return resume_out(r)


class ResumeEdit(BaseModel):
    content: ResumeDoc
    note: str = "Edited by you"


@router.post("/resumes/{rid}/edit")
def resume_edit(rid: str, body: ResumeEdit, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Edits always create a new version, so the version submitted to an employer can never change."""
    old = owned(db, Resume, rid, user.id)
    last = db.query(Resume).filter_by(user_id=user.id, job_id=old.job_id, kind=old.kind).order_by(Resume.version.desc()).first()
    doc = body.content.model_dump()
    r = Resume(user_id=user.id, kind=old.kind, job_id=old.job_id, version=last.version + 1, parent_id=old.id, content=doc, text=TL.doc_to_text(doc),
               title=old.title.rsplit(" (v", 1)[0] + f" (v{last.version + 1})", changes=[body.note[:300]])
    db.add(r)
    db.flush()
    RS.write_files(r)
    if old.job_id:
        j = db.get(Job, old.job_id)
        p = get_profile(db, user.id)
        rev = RV.run_review(doc, p.data or {}, RS.job_ctx(j, p.data or {}), LLM.for_user(db, user.id), (old.review or {}).get("profile", {}).get("key", "generic"), 0, False)
        rev.pop("final_doc")
        rev["master_baseline"] = (old.review or {}).get("master_baseline", {"overall": rev["before"]["overall"]})
        r.review = rev
    db.commit()
    return resume_out(r)


@router.get("/resumes/{rid}/download")
def resume_download(rid: str, format: str = "pdf", user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = owned(db, Resume, rid, user.id)
    if format not in ("pdf", "docx"):
        raise HTTPException(400, "format must be pdf or docx")
    path = (r.files or {}).get(format)
    if not path or not Path(path).exists():
        path = RS.write_files(r)[format]
        db.commit()
    name = ((r.content.get("contact") or {}).get("name") or "resume").replace(" ", "_")
    return FileResponse(path, filename=f"{name}_resume_v{r.version}.{format}")


@router.get("/ats/profiles")
def ats_profiles():
    return {"profiles": [{"key": k, "label": v["label"], "basis": v["basis"], "weights": v["weights"]} for k, v in RV.PROFILES.items()], "disclaimer": RV.DISCLAIMER}


class AtsBody(BaseModel):
    resume_id: str = ""
    resume_text: str = ""
    job_id: str = ""
    job_title: str = ""
    job_text: str = ""
    profile: str = "generic"
    optimize: bool = False
    max_iterations: int = Field(default=3, ge=0, le=6)


@router.post("/ats/analyze")
def ats_analyze(body: AtsBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Run the simulated reviewer panel on any résumé against any job. Optionally optimise (never fabricating)."""
    p = get_profile(db, user.id)
    profile = p.data or {}
    if body.resume_id:
        doc = owned(db, Resume, body.resume_id, user.id).content
    elif body.resume_text.strip():
        clean, _ = sanitize_untrusted(body.resume_text, 60000)
        parsed = P.parse_resume_text(clean)
        doc = TL.build_base_doc(parsed)
        if not (profile.get("experience") or profile.get("skills")):
            profile = parsed  # no master profile yet: nothing to verify against, so the text is checked against itself
    else:
        doc = TL.build_base_doc(profile)
    if body.job_id:
        j = owned(db, Job, body.job_id, user.id)
        ctx = RS.job_ctx(j, profile)
    elif body.job_text.strip():
        jt, _ = sanitize_untrusted(body.job_text, 30000)
        ctx = {"title": body.job_title or "Target role", "company": "", "description": jt,
               "analysis": T.analyze_job_text(body.job_title, jt, T.profile_skill_names(profile))}
    else:
        raise HTTPException(422, "Choose a job or paste a job description.")
    if not doc.get("experience") and not doc.get("skills"):
        raise HTTPException(422, "There is no résumé content to analyse yet.")
    res = RV.run_review(doc, profile, ctx, LLM.for_user(db, user.id), body.profile, body.max_iterations, body.optimize)
    final = res.pop("final_doc")
    res["before_text"], res["after_text"] = TL.doc_to_text(doc), TL.doc_to_text(final)
    res["requirements"] = {k: ctx["analysis"].get(k) for k in ("required_skills", "preferred_skills", "keywords", "years_required")}
    saved = None
    if body.optimize and body.job_id and res["after_text"] != res["before_text"] and not body.resume_text:
        v, parent = RS._next_version(db, user.id, body.job_id, "tailored")
        master = RV.run_review(TL.build_base_doc(profile), profile, ctx, LLM.for_user(db, user.id), body.profile, 0, False)
        r = Resume(user_id=user.id, kind="tailored", job_id=body.job_id, version=v, parent_id=body.resume_id or parent, content=final,
                   text=res["after_text"], title=f"{ctx['title']} — {ctx['company']} (v{v})", changes=res["changes"],
                   review={**{k: v2 for k, v2 in res.items() if k not in ("before_text", "after_text")}, "master_baseline": {"overall": master["before"]["overall"]}})
        db.add(r)
        db.flush()
        RS.write_files(r)
        db.commit()
        saved = r.id
    return {**res, "saved_resume_id": saved}


@router.get("/cover-letters")
def letters_list(job_id: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(CoverLetter).filter_by(user_id=user.id)
    if job_id:
        q = q.filter_by(job_id=job_id)
    return [letter_out(c) for c in q.order_by(CoverLetter.created_at.desc()).limit(200)]


class LetterBody(BaseModel):
    job_id: str


@router.post("/cover-letters/generate")
def letter_generate(body: LetterBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    j = owned(db, Job, body.job_id, user.id)
    p = get_profile(db, user.id)
    if not (p.data or {}).get("experience"):
        raise HTTPException(422, "Add your work experience first: the letter is written only from your real background.")
    llm = LLM.for_user(db, user.id)
    cl = RS.create_cover_letter(db, user.id, j, p, llm, screening.research_company(db, j, llm, allow_fetch=False))
    db.commit()
    return letter_out(cl)


class LetterEdit(BaseModel):
    text: str


@router.post("/cover-letters/{cid}/edit")
def letter_edit(cid: str, body: LetterEdit, user: User = Depends(current_user), db: Session = Depends(get_db)):
    old = owned(db, CoverLetter, cid, user.id)
    if not old.submitted:
        old.text, old.generated_by = body.text, old.generated_by + "+edited" if "+edited" not in old.generated_by else old.generated_by
        db.commit()
        return letter_out(old)
    last = db.query(CoverLetter).filter_by(user_id=user.id, job_id=old.job_id).order_by(CoverLetter.version.desc()).first()
    cl = CoverLetter(user_id=user.id, job_id=old.job_id, version=last.version + 1, title=old.title, text=body.text, generated_by="edited")
    db.add(cl)
    db.commit()
    return letter_out(cl)


@router.get("/cover-letters/{cid}/download")
def letter_download(cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cl = owned(db, CoverLetter, cid, user.id)
    name = (get_profile(db, user.id).data or {}).get("contact", {}).get("name", "")
    return FileResponse(RS.cover_letter_pdf(cl, name), filename=f"cover_letter_v{cl.version}.pdf")


# ------------------------------------------------------------------ answer library


def _answer_out(a: Answer) -> dict:
    return {"id": a.id, "question": a.question, "key": a.key, "answer": a.answer, "category": a.category, "sensitive": a.sensitive,
            "approved": a.approved, "source": a.source, "updated_at": iso(a.updated_at)}


@router.get("/answers")
def answers_list(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Answer).filter_by(user_id=user.id).order_by(Answer.sensitive.desc(), Answer.updated_at.desc()).all()
    have = {a.key for a in rows if a.key}
    return {"answers": [_answer_out(a) for a in rows],
            "suggested": [{"key": k, "question": q, **{x: screening.classify_question(q)[x] for x in ("category", "sensitive")}}
                          for k, q in screening.STANDARD_QUESTIONS if k not in have]}


class AnswerBody(BaseModel):
    question: str
    answer: str
    key: str = ""
    approved: bool = True


@router.post("/answers")
def answers_add(body: AnswerBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cls = screening.classify_question(body.question)
    a = Answer(user_id=user.id, question=body.question.strip()[:1000], key=body.key or cls["key"], answer=body.answer.strip(), category=cls["category"],
               sensitive=cls["sensitive"], approved=body.approved, source="user")
    db.add(a)
    audit(db, user.id, "answer.save", body.question[:120], target_type="answer", detail={"sensitive": cls["sensitive"]})
    db.commit()
    return _answer_out(a)


class AnswerPatch(BaseModel):
    answer: str | None = None
    approved: bool | None = None


@router.patch("/answers/{aid}")
def answers_patch(aid: str, body: AnswerPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = owned(db, Answer, aid, user.id)
    if body.answer is not None:
        a.answer, a.source = body.answer.strip(), "user"
    if body.approved is not None:
        a.approved = body.approved
    db.commit()
    return _answer_out(a)


@router.delete("/answers/{aid}")
def answers_delete(aid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(owned(db, Answer, aid, user.id))
    db.commit()
    return {"ok": True}


class DraftAnswerBody(BaseModel):
    question: str
    job_id: str = ""


@router.post("/answers/draft")
def answers_draft(body: DraftAnswerBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = get_profile(db, user.id)
    job = owned(db, Job, body.job_id, user.id) if body.job_id else None
    return screening.answer_question(db, user.id, body.question, job=job, profile=p.data or {}, prefs=p.preferences or {}, llm=LLM.for_user(db, user.id))
