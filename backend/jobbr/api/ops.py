"""Applications, agent workspace, inbox & calendar, integrations, interviews, career, analytics, models, tasks."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import analytics as AN
from .. import applications as A
from .. import interview as IV
from ..agent import orchestrator as O
from ..agent import rules as R
from ..ai import catalog as CAT
from ..ai.llm import DEFAULT_MODELS, LLM, get_ollama
from ..career import career_intel
from ..config import get_settings
from ..db import get_db
from ..mail import providers as MP
from ..mail import sync as MS
from ..models import (AgentRun, AgentStep, AISettings, Application, ApplicationEvent, AuditLog, CalendarEvent, CoverLetter, Email,
                      EmailDraft, Integration, InterviewPrep, Intervention, Job, MockInterview, Resume, Task, User, now)
from ..queue import enqueue
from ..schemas import AgentPermissions, AgentRules, AgentSchedule
from ..security import audit, current_user, encrypt_json
from .common import app_out, get_profile, iso, job_out, letter_out, owned, resume_out

router = APIRouter(prefix="/api")

# ------------------------------------------------------------------ applications


@router.get("/applications")
def applications_list(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = (db.query(Application, Job).join(Job, Job.id == Application.job_id).filter(Application.user_id == user.id)
            .order_by(Application.updated_at.desc()).all())
    pending = {}
    for iv in db.query(Intervention).filter_by(user_id=user.id, status="pending"):
        pending[iv.application_id] = pending.get(iv.application_id, 0) + 1
    return {"items": [{**app_out(a, j), "pending": pending.get(a.id, 0)} for a, j in rows],
            "stages": [{"key": s, "label": A.LABELS[s]} for s in A.STAGES], "transitions": A.TRANSITIONS}


def _iv_out(iv: Intervention) -> dict:
    return {"id": iv.id, "kind": iv.kind, "title": iv.title, "detail": {k: v for k, v in (iv.detail or {}).items() if k != "screenshot"},
            "has_screenshot": bool((iv.detail or {}).get("screenshot")), "status": iv.status, "application_id": iv.application_id, "run_id": iv.run_id,
            "created_at": iso(iv.created_at), "resolution": iv.resolution}


def _run_out(r: AgentRun) -> dict:
    return {"id": r.id, "kind": r.kind, "status": r.status, "title": r.title, "current_step": r.current_step, "progress": r.progress, "site": r.site,
            "application_id": r.application_id, "job_id": r.job_id, "result": r.result, "error": r.error, "created_at": iso(r.created_at),
            "started_at": iso(r.started_at), "finished_at": iso(r.finished_at)}


@router.get("/applications/{aid}")
def application_get(aid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = owned(db, Application, aid, user.id)
    j = db.get(Job, a.job_id)
    out = app_out(a, j)
    out["job"] = job_out(j, full=True)
    out["answers"] = a.answers
    out["allowed_stages"] = A.TRANSITIONS[a.stage]
    out["events"] = [{"id": e.id, "at": iso(e.at), "type": e.type, "actor": e.actor, "summary": e.summary, "from": e.from_stage, "to": e.to_stage, "detail": e.detail}
                     for e in db.query(ApplicationEvent).filter_by(application_id=a.id).order_by(ApplicationEvent.at.desc())]
    r = db.get(Resume, a.resume_id) if a.resume_id else None
    out["resume"] = resume_out(r, full=False) if r else None
    c = db.get(CoverLetter, a.cover_letter_id) if a.cover_letter_id else None
    out["cover_letter"] = letter_out(c) if c else None
    out["emails"] = [{"id": e.id, "subject": e.subject, "from": e.from_addr, "received_at": iso(e.received_at), "category": e.category}
                     for e in db.query(Email).filter_by(user_id=user.id, application_id=a.id).order_by(Email.received_at.desc())]
    out["interventions"] = [_iv_out(i) for i in db.query(Intervention).filter_by(application_id=a.id).order_by(Intervention.created_at.desc())]
    out["runs"] = [_run_out(x) for x in db.query(AgentRun).filter_by(application_id=a.id).order_by(AgentRun.created_at.desc())]
    prep = db.query(InterviewPrep).filter_by(user_id=user.id, job_id=j.id).first()
    out["interview_prep_id"] = prep.id if prep else None
    out["has_confirmation_screenshot"] = bool((a.confirmation or {}).get("screenshot"))
    return out


class AppPatch(BaseModel):
    stage: str | None = None
    notes: str | None = None
    follow_up_at: str | None = None
    interview: dict | None = None
    override: bool = False


@router.patch("/applications/{aid}")
def application_patch(aid: str, body: AppPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = owned(db, Application, aid, user.id)
    if body.stage and body.stage != a.stage:
        try:
            A.transition(db, a, body.stage, actor="user", override=body.override)
        except A.InvalidTransition as e:
            raise HTTPException(409, str(e))
        if body.stage in ("interview_scheduled",):
            IV.generate_prep(db, user.id, a, LLM.for_user(db, user.id))
    if body.notes is not None:
        a.notes = body.notes
    if body.follow_up_at is not None:
        a.follow_up_at = datetime.fromisoformat(body.follow_up_at.replace("Z", "")) if body.follow_up_at else None
    if body.interview is not None:
        a.interview = {k: v for k, v in body.interview.items() if k in ("at", "location", "interviewer", "notes", "link")}
    db.commit()
    return app_out(a, db.get(Job, a.job_id))


class NoteBody(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/applications/{aid}/notes")
def application_note(aid: str, body: NoteBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = owned(db, Application, aid, user.id)
    A.add_event(db, a, "note", body.text[:500], detail={"text": body.text})
    db.commit()
    return {"ok": True}


@router.delete("/applications/{aid}")
def application_delete(aid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = owned(db, Application, aid, user.id)
    if a.stage in A.SUBMITTED:
        raise HTTPException(409, "Submitted applications are kept for your records. Mark it withdrawn instead.")
    db.query(Intervention).filter_by(application_id=a.id).delete()
    db.delete(a)
    db.commit()
    return {"ok": True}


@router.post("/applications/{aid}/follow-up")
def application_follow_up(aid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = owned(db, Application, aid, user.id)
    d = MS.draft_follow_up(db, user.id, a)
    return _draft_out(d)


@router.get("/applications/{aid}/confirmation.png")
def application_confirmation(aid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = owned(db, Application, aid, user.id)
    return _png((a.confirmation or {}).get("screenshot"), user.id)


def _png(path: str | None, user_id: str) -> FileResponse:
    root = (get_settings().files_dir / user_id).resolve()
    if not path or not Path(path).exists() or root not in Path(path).resolve().parents:
        raise HTTPException(404, "No screenshot")
    return FileResponse(path, media_type="image/png")


# ------------------------------------------------------------------ agent


def _agent_out(db: Session, s) -> dict:
    return {"mode": s.mode, "paused": s.paused, "emergency_stop": s.emergency_stop, "rules": R.rules_of(s).model_dump(),
            "permissions": R.perms_of(s).model_dump(), "schedule": AgentSchedule.model_validate(s.schedule or {}).model_dump(),
            "autonomous_authorized_at": iso(s.autonomous_authorized_at), "authorization_phrase": R.AUTHORIZATION_PHRASE,
            "last_cycle_at": iso(s.last_cycle_at), "applications_today": R.applications_today(db, s.user_id),
            "within_schedule": R.within_schedule(s.schedule), "state": "stopped" if s.emergency_stop else "paused" if s.paused else "active"}


@router.get("/agent")
def agent_get(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _agent_out(db, R.get_settings_row(db, user.id))


class AgentPut(BaseModel):
    mode: str | None = None
    rules: AgentRules | None = None
    permissions: AgentPermissions | None = None
    schedule: AgentSchedule | None = None


@router.put("/agent/settings")
def agent_put(body: AgentPut, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = R.get_settings_row(db, user.id)
    if body.mode:
        if body.mode not in R.MODES:
            raise HTTPException(400, "Unknown mode")
        if body.mode == "autonomous" and not s.autonomous_authorized_at:
            raise HTTPException(409, "Autonomous mode needs your explicit authorization first.")
        s.mode = body.mode
    if body.rules:
        if not 1 <= body.rules.daily_application_limit <= 50:
            raise HTTPException(422, "Daily application limit must be between 1 and 50.")
        s.rules = body.rules.model_dump()
    if body.permissions:
        s.permissions = body.permissions.model_dump()
    if body.schedule:
        s.schedule = body.schedule.model_dump()
    audit(db, user.id, "agent.settings", f"Agent settings updated (mode: {s.mode})", detail=body.model_dump(exclude_none=True))
    db.commit()
    return _agent_out(db, s)


class AuthorizeBody(BaseModel):
    phrase: str


@router.post("/agent/authorize")
def agent_authorize(body: AuthorizeBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Explicit, typed authorization for autonomous submission. Recorded in the audit log; revocable at any time."""
    if body.phrase.strip().lower().rstrip(".") != R.AUTHORIZATION_PHRASE.lower():
        raise HTTPException(422, "The phrase does not match.")
    s = R.get_settings_row(db, user.id)
    s.autonomous_authorized_at = now()
    s.permissions = {**R.perms_of(s).model_dump(), "fill_forms": True, "submit_applications": True}
    audit(db, user.id, "agent.authorize", "Autonomous submission authorized", detail={"phrase": body.phrase})
    db.commit()
    return _agent_out(db, s)


@router.post("/agent/revoke")
def agent_revoke(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = R.get_settings_row(db, user.id)
    s.autonomous_authorized_at = None
    s.permissions = {**R.perms_of(s).model_dump(), "submit_applications": False}
    if s.mode == "autonomous":
        s.mode = "assisted"
    audit(db, user.id, "agent.revoke", "Autonomous authorization revoked")
    db.commit()
    return _agent_out(db, s)


@router.post("/agent/{action}")
def agent_control(action: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = R.get_settings_row(db, user.id)
    if action == "pause":
        s.paused = True
    elif action == "resume":
        if s.emergency_stop:
            raise HTTPException(409, "Emergency stop is active. Clear it first.")
        s.paused = False
    elif action == "stop":
        s.emergency_stop, s.paused = True, True
        for run in db.query(AgentRun).filter(AgentRun.user_id == user.id, AgentRun.status == "queued").all():
            run.status, run.error, run.finished_at = "stopped", "Emergency stop", now()
        db.query(Task).filter(Task.user_id == user.id, Task.status == "queued", Task.kind.like("agent.%")).update({Task.status: "failed", Task.error: "Emergency stop"}, synchronize_session=False)
    elif action == "clear-stop":
        s.emergency_stop = False
    elif action == "run":
        if s.emergency_stop:
            raise HTTPException(409, "Emergency stop is active. Clear it first.")
        if db.query(AgentRun).filter(AgentRun.user_id == user.id, AgentRun.kind == "cycle", AgentRun.status.in_(["queued", "running"])).count():
            raise HTTPException(409, "A cycle is already running.")
        s.paused = False
        db.commit()
        run = O.start_run(db, user.id, "cycle", "Agent cycle (started by you)")
        enqueue(db, "agent.cycle", {"run_id": run.id}, user.id)
        audit(db, user.id, "agent.run", "Agent cycle started", commit=True)
        return {**_agent_out(db, s), "run_id": run.id}
    else:
        raise HTTPException(404, "Unknown action")
    audit(db, user.id, f"agent.{action}", {"pause": "Agent paused", "resume": "Agent resumed", "stop": "EMERGENCY STOP", "clear-stop": "Emergency stop cleared"}[action])
    db.commit()
    return _agent_out(db, s)


def _step_out(s: AgentStep) -> dict:
    return {"id": s.id, "seq": s.seq, "at": iso(s.at), "kind": s.kind, "title": s.title, "detail": s.detail, "has_screenshot": bool(s.screenshot)}


@router.get("/agent/runs")
def agent_runs(limit: int = 40, kind: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(AgentRun).filter_by(user_id=user.id)
    if kind:
        q = q.filter_by(kind=kind)
    return [_run_out(r) for r in q.order_by(AgentRun.created_at.desc()).limit(min(limit, 200))]


@router.get("/agent/runs/{rid}")
def agent_run(rid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = owned(db, AgentRun, rid, user.id)
    steps = db.query(AgentStep).filter_by(run_id=r.id).order_by(AgentStep.seq).all()
    return {**_run_out(r), "steps": [_step_out(s) for s in steps]}


@router.get("/agent/steps/{sid}/screenshot")
def agent_screenshot(sid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _png(owned(db, AgentStep, sid, user.id).screenshot, user.id)


@router.get("/agent/live")
def agent_live(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Everything the live workspace shows, in one poll."""
    s = R.get_settings_row(db, user.id)
    run = (db.query(AgentRun).filter(AgentRun.user_id == user.id, AgentRun.status.in_(["running", "queued"])).order_by(AgentRun.started_at.is_(None), AgentRun.created_at.desc()).first()
           or db.query(AgentRun).filter_by(user_id=user.id).order_by(AgentRun.created_at.desc()).first())
    steps, shot, docs = [], None, []
    if run:
        rows = db.query(AgentStep).filter_by(run_id=run.id).order_by(AgentStep.seq.desc()).limit(40).all()
        steps = [_step_out(x) for x in reversed(rows)]
        last = next((x for x in rows if x.screenshot), None)
        shot = last.id if last else None
        if run.application_id:
            a = db.get(Application, run.application_id)
            if a and a.resume_id:
                docs.append({"type": "resume", "id": a.resume_id, "title": "Tailored résumé"})
            if a and a.cover_letter_id:
                docs.append({"type": "cover_letter", "id": a.cover_letter_id, "title": "Cover letter"})
    queued = db.query(AgentRun).filter(AgentRun.user_id == user.id, AgentRun.status == "queued").count()
    return {"agent": _agent_out(db, s), "run": _run_out(run) if run else None, "steps": steps, "screenshot_step_id": shot, "documents": docs,
            "queued": queued, "interventions": [_iv_out(i) for i in db.query(Intervention).filter_by(user_id=user.id, status="pending").order_by(Intervention.created_at.desc())]}


@router.get("/agent/interventions")
def interventions_list(status: str = "pending", user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Intervention).filter_by(user_id=user.id, status=status).order_by(Intervention.created_at.desc()).limit(200).all()
    apps = {a.id: (a, j) for a, j in db.query(Application, Job).join(Job, Job.id == Application.job_id).filter(Application.id.in_([i.application_id for i in rows] or [""]))}
    return [{**_iv_out(i), "job": {"title": apps[i.application_id][1].title, "company": apps[i.application_id][1].company,
                                   "apply_url": apps[i.application_id][1].apply_url} if i.application_id in apps else None} for i in rows]


@router.get("/agent/interventions/{iid}/screenshot")
def intervention_screenshot(iid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    iv = owned(db, Intervention, iid, user.id)
    path = (iv.detail or {}).get("screenshot")
    if not path and iv.run_id:
        last = db.query(AgentStep).filter(AgentStep.run_id == iv.run_id, AgentStep.screenshot.isnot(None)).order_by(AgentStep.seq.desc()).first()
        path = last.screenshot if last else None
    return _png(path, user.id)


class ResolveBody(BaseModel):
    action: str = "approve"  # approve|answer|mark_applied|dismiss
    value: str | None = None
    remember: bool = False


@router.post("/agent/interventions/{iid}/resolve")
def intervention_resolve(iid: str, body: ResolveBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    iv = owned(db, Intervention, iid, user.id)
    if iv.status != "pending":
        raise HTTPException(409, "This item was already handled.")
    if iv.kind in ("sensitive_question", "unknown_answer") and body.action != "dismiss" and iv.detail.get("sig") and not (body.value or "").strip():
        raise HTTPException(422, "Enter your answer.")
    res = {"action": body.action, "remember": body.remember}
    if body.value is not None:
        res["value"] = body.value
    return {**O.resolve_intervention(db, iv, res), "intervention": _iv_out(iv)}


@router.get("/audit")
def audit_list(limit: int = 100, before: str = "", action: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(AuditLog).filter_by(user_id=user.id)
    if action:
        q = q.filter(AuditLog.action.like(f"{action}%"))
    if before:
        q = q.filter(AuditLog.at < datetime.fromisoformat(before.replace("Z", "")))
    return [{"id": a.id, "at": iso(a.at), "actor": a.actor, "action": a.action, "summary": a.summary, "target_type": a.target_type, "target_id": a.target_id,
             "detail": a.detail} for a in q.order_by(AuditLog.at.desc()).limit(min(limit, 500))]


# ------------------------------------------------------------------ inbox, drafts, calendar


def _email_out(e: Email, full: bool = False) -> dict:
    out = {"id": e.id, "from": e.from_addr, "subject": e.subject, "received_at": iso(e.received_at), "category": e.category, "confidence": e.confidence,
           "application_id": e.application_id, "read": e.read, "snippet": e.body[:180], "extracted": e.extracted}
    if full:
        out["body"] = e.body
        out["to"] = e.to_addr
    return out


@router.get("/emails")
def emails_list(category: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(Email).filter_by(user_id=user.id)
    if category:
        q = q.filter_by(category=category)
    else:
        q = q.filter(Email.category != "other")
    rows = q.order_by(Email.received_at.desc()).limit(200).all()
    counts = {c: db.query(Email).filter_by(user_id=user.id, category=c).count() for c in MS.C.CATEGORIES}
    return {"items": [_email_out(e) for e in rows], "counts": counts, "connected": db.query(Integration).filter_by(user_id=user.id).count() > 0}


@router.get("/emails/{eid}")
def email_get(eid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    e = owned(db, Email, eid, user.id)
    e.read = True
    db.commit()
    out = _email_out(e, full=True)
    out["drafts"] = [_draft_out(d) for d in db.query(EmailDraft).filter_by(user_id=user.id, email_id=e.id)]
    if e.application_id:
        a = db.get(Application, e.application_id)
        j = db.get(Job, a.job_id) if a else None
        out["application"] = {"id": a.id, "stage": a.stage, "title": j.title, "company": j.company} if a and j else None
    return out


class EmailPatch(BaseModel):
    application_id: str | None = None
    apply_suggested_stage: bool = False


@router.patch("/emails/{eid}")
def email_patch(eid: str, body: EmailPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    e = owned(db, Email, eid, user.id)
    if body.application_id is not None:
        e.application_id = owned(db, Application, body.application_id, user.id).id if body.application_id else None
    if body.apply_suggested_stage and e.application_id:
        a = db.get(Application, e.application_id)
        target = (e.extracted or {}).get("status_suggested") or MS.C.STAGE_FOR.get(e.category)
        if target:
            try:
                A.transition(db, a, target, actor="user", summary=f"Confirmed from email “{e.subject[:80]}”", override=True)
            except A.InvalidTransition as err:
                raise HTTPException(409, str(err))
            e.extracted = {**(e.extracted or {}), "status_updated": target, "status_suggested": None}
    db.commit()
    return _email_out(e, full=True)


class EmailImport(BaseModel):
    raw: str = ""
    subject: str = ""
    sender: str = ""
    body: str = ""


@router.post("/emails/import")
def email_import(body: EmailImport, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Paste an email (or its raw source) to have it classified without connecting a mailbox."""
    if body.raw.strip():
        msg = MP.parse_rfc822(body.raw.encode())
    elif body.body.strip():
        import hashlib

        msg = MP._msg("pasted:" + hashlib.sha1((body.subject + body.body).encode()).hexdigest(), "", body.sender, "", body.subject, body.body, now())
    else:
        raise HTTPException(422, "Paste the email text.")
    em = MS.ingest_email(db, user.id, msg)
    if not em:
        raise HTTPException(409, "This email was already imported.")
    return _email_out(em, full=True)


@router.post("/emails/sync")
def emails_sync(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.query(Integration).filter_by(user_id=user.id).count():
        raise HTTPException(409, "Connect a mailbox in Integrations first.")
    return {"task_id": enqueue(db, "mail.sync", {}, user.id).id}


def _draft_out(d: EmailDraft) -> dict:
    return {"id": d.id, "application_id": d.application_id, "email_id": d.email_id, "kind": d.kind, "to": d.to_addr, "subject": d.subject, "body": d.body,
            "status": d.status, "created_at": iso(d.created_at), "sent_at": iso(d.sent_at)}


@router.get("/drafts")
def drafts_list(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [_draft_out(d) for d in db.query(EmailDraft).filter_by(user_id=user.id).filter(EmailDraft.status != "discarded").order_by(EmailDraft.created_at.desc()).limit(100)]


class DraftPatch(BaseModel):
    to: str | None = None
    subject: str | None = None
    body: str | None = None
    status: str | None = None


@router.patch("/drafts/{did}")
def draft_patch(did: str, body: DraftPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned(db, EmailDraft, did, user.id)
    if d.status == "sent":
        raise HTTPException(409, "Already sent.")
    for field, attr in (("to", "to_addr"), ("subject", "subject"), ("body", "body")):
        if getattr(body, field) is not None:
            setattr(d, attr, getattr(body, field))
    if body.status == "discarded":
        d.status = "discarded"
    db.commit()
    return _draft_out(d)


@router.post("/drafts/{did}/send")
def draft_send(did: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Sending is always an explicit, per-message user action and also requires the send_email permission."""
    d = owned(db, EmailDraft, did, user.id)
    if d.status != "draft":
        raise HTTPException(409, "This draft is not sendable.")
    if not R.perms_of(R.get_settings_row(db, user.id)).send_email:
        raise HTTPException(403, "Sending email is not enabled. Turn it on in Settings → Permissions, or copy the draft into your mail app.")
    if not d.to_addr or "@" not in d.to_addr:
        raise HTTPException(422, "Add a recipient address.")
    integ = next((i for i in db.query(Integration).filter_by(user_id=user.id) if "send" in (i.scopes or [])), None)
    if not integ:
        raise HTTPException(409, "No connected mailbox has send access.")
    reply_to = db.get(Email, d.email_id).message_id if d.email_id and db.get(Email, d.email_id) else ""
    try:
        MP.send(db, integ, d.to_addr, d.subject, d.body, reply_to if reply_to.startswith("<") else "")
    except Exception as e:
        raise HTTPException(502, f"The mail provider rejected the message: {type(e).__name__}")
    d.status, d.sent_at = "sent", now()
    if d.application_id:
        A.add_event(db, db.get(Application, d.application_id), "email", f"You sent: {d.subject[:120]}", detail={"draft_id": d.id})
    audit(db, user.id, "mail.send", d.subject[:200], target_type="draft", target_id=d.id, detail={"to": d.to_addr})
    db.commit()
    return _draft_out(d)


def _cal_out(c: CalendarEvent) -> dict:
    return {"id": c.id, "application_id": c.application_id, "title": c.title, "starts_at": iso(c.starts_at), "ends_at": iso(c.ends_at), "location": c.location,
            "notes": c.notes, "status": c.status, "provider": c.provider}


@router.get("/calendar")
def calendar_list(user: User = Depends(current_user), db: Session = Depends(get_db)):
    events = [_cal_out(c) for c in db.query(CalendarEvent).filter_by(user_id=user.id).order_by(CalendarEvent.starts_at.desc()).limit(100)]
    reminders = [{"application_id": a.id, "title": j.title, "company": j.company, "follow_up_at": iso(a.follow_up_at), "due": a.follow_up_at <= now()}
                 for a, j in db.query(Application, Job).join(Job, Job.id == Application.job_id)
                 .filter(Application.user_id == user.id, Application.follow_up_at.isnot(None)).order_by(Application.follow_up_at)]
    return {"events": events, "reminders": reminders}


class CalBody(BaseModel):
    application_id: str | None = None
    title: str
    starts_at: str
    minutes: int = 60
    location: str = ""
    notes: str = ""


@router.post("/calendar")
def calendar_add(body: CalBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    start = datetime.fromisoformat(body.starts_at.replace("Z", ""))
    c = CalendarEvent(user_id=user.id, application_id=body.application_id, title=body.title, starts_at=start, ends_at=start + timedelta(minutes=body.minutes),
                      location=body.location, notes=body.notes)
    db.add(c)
    db.commit()
    return _cal_out(c)


@router.post("/calendar/{cid}/create")
def calendar_create(cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Create the event in the user's Google/Outlook calendar — explicit action plus the calendar permission."""
    c = owned(db, CalendarEvent, cid, user.id)
    if not R.perms_of(R.get_settings_row(db, user.id)).create_calendar_events:
        raise HTTPException(403, "Creating calendar events is not enabled. Turn it on in Settings → Permissions, or download the .ics file.")
    integ = next((i for i in db.query(Integration).filter_by(user_id=user.id) if "calendar" in (i.scopes or [])), None)
    if not integ:
        raise HTTPException(409, "No connected account has calendar access. Download the .ics file instead.")
    try:
        c.external_id = MP.create_calendar_event(db, integ, c.title, c.starts_at, c.ends_at, c.location, c.notes)
    except Exception as e:
        raise HTTPException(502, f"The calendar provider rejected the event: {type(e).__name__}")
    c.status, c.provider = "created", integ.provider
    audit(db, user.id, "calendar.create", c.title, target_type="calendar_event", target_id=c.id)
    db.commit()
    return _cal_out(c)


@router.get("/calendar/{cid}/ics")
def calendar_ics(cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = owned(db, CalendarEvent, cid, user.id)
    return Response(MP.ics(c.title, c.starts_at, c.ends_at, c.location, c.notes, c.id), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="interview.ics"'})


@router.delete("/calendar/{cid}")
def calendar_delete(cid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.delete(owned(db, CalendarEvent, cid, user.id))
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ integrations


def _integ_out(i: Integration) -> dict:
    return {"id": i.id, "provider": i.provider, "account": i.account, "scopes": i.scopes, "status": i.status, "last_sync_at": iso(i.last_sync_at)}


@router.get("/integrations")
def integrations_list(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = get_settings()
    return {"connected": [_integ_out(i) for i in db.query(Integration).filter_by(user_id=user.id)],
            "providers": [
                {"key": "gmail", "label": "Gmail + Google Calendar", "type": "oauth", "configured": MP.oauth_configured("gmail"),
                 "setup": "Create a free Google Cloud OAuth client and set JOBBR_GOOGLE_CLIENT_ID / JOBBR_GOOGLE_CLIENT_SECRET.", "redirect_uri": MP.redirect_uri("gmail")},
                {"key": "outlook", "label": "Outlook + Outlook Calendar", "type": "oauth", "configured": MP.oauth_configured("outlook"),
                 "setup": "Register a free Microsoft Entra app and set JOBBR_MICROSOFT_CLIENT_ID / JOBBR_MICROSOFT_CLIENT_SECRET.", "redirect_uri": MP.redirect_uri("outlook")},
                {"key": "imap", "label": "Any mailbox (IMAP)", "type": "password", "configured": True,
                 "setup": "Use an app-specific password from your mail provider. Read-only; stored encrypted on this server."}],
            "job_api_keys": {"usajobs": bool(s.usajobs_key), "adzuna": bool(s.adzuna_app_key)}}


class ImapBody(BaseModel):
    host: str
    port: int = 993
    username: str
    password: str
    smtp_host: str = ""
    smtp_port: int = 465
    allow_send: bool = False


@router.post("/integrations/imap")
def integrations_imap(body: ImapBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    import imaplib

    try:
        box = imaplib.IMAP4_SSL(body.host, body.port)
        box.login(body.username, body.password)
        box.logout()
    except Exception as e:
        raise HTTPException(422, f"Could not sign in to that mailbox ({type(e).__name__}). Check the server and app password.")
    i = Integration(user_id=user.id, provider="imap", account=body.username, credentials_enc=encrypt_json(body.model_dump()),
                    scopes=["read"] + (["send"] if body.allow_send and body.smtp_host else []))
    db.add(i)
    audit(db, user.id, "integration.connect", f"IMAP mailbox {body.username}", detail={"host": body.host})
    db.commit()
    return _integ_out(i)


@router.get("/integrations/oauth/{provider}/start")
def oauth_start(provider: str, scopes: str = "read", user: User = Depends(current_user)):
    if provider not in MP.OAUTH:
        raise HTTPException(404, "Unknown provider")
    try:
        return {"url": MP.oauth_start(provider, user.id, [s for s in scopes.split(",") if s in ("read", "send", "calendar")] or ["read"])}
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.get("/integrations/oauth/{provider}/callback")
def oauth_callback(provider: str, state: str = "", code: str = "", error: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    base = get_settings().public_url.rstrip("/") + "/integrations"
    if error or not code:
        return RedirectResponse(f"{base}?error=cancelled")
    try:
        res = MP.oauth_finish(provider, state, code)
    except Exception:
        return RedirectResponse(f"{base}?error=failed")
    if res["user_id"] != user.id:
        return RedirectResponse(f"{base}?error=session")
    i = Integration(user_id=user.id, provider=provider, account=res["account"], credentials_enc=encrypt_json(res["tokens"]), scopes=res["want"])
    db.add(i)
    audit(db, user.id, "integration.connect", f"{provider} {res['account']}", detail={"scopes": res["want"]})
    db.commit()
    return RedirectResponse(f"{base}?connected={provider}")


@router.delete("/integrations/{iid}")
def integrations_delete(iid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    i = owned(db, Integration, iid, user.id)
    audit(db, user.id, "integration.disconnect", f"{i.provider} {i.account}")
    db.delete(i)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ interviews


def _prep_out(p: InterviewPrep, full: bool = True) -> dict:
    out = {"id": p.id, "title": p.title, "application_id": p.application_id, "job_id": p.job_id, "created_at": iso(p.created_at)}
    if full:
        out["content"] = p.content
    return out


@router.get("/interviews")
def interviews_list(user: User = Depends(current_user), db: Session = Depends(get_db)):
    preps = db.query(InterviewPrep).filter_by(user_id=user.id).order_by(InterviewPrep.created_at.desc()).all()
    apps = {a.id: a for a in db.query(Application).filter(Application.id.in_([p.application_id for p in preps if p.application_id] or [""]))}
    return [{**_prep_out(p, False), "interview": apps[p.application_id].interview if p.application_id in apps else {},
             "stage": apps[p.application_id].stage if p.application_id in apps else None,
             "mock_sessions": db.query(MockInterview).filter_by(prep_id=p.id).count()} for p in preps]


class PrepBody(BaseModel):
    application_id: str = ""
    job_id: str = ""


@router.post("/interviews")
def interviews_create(body: PrepBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    llm = LLM.for_user(db, user.id)
    if body.application_id:
        prep = IV.generate_prep(db, user.id, owned(db, Application, body.application_id, user.id), llm)
    elif body.job_id:
        prep = IV.generate_prep(db, user.id, None, llm, job=owned(db, Job, body.job_id, user.id))
    else:
        raise HTTPException(422, "Choose an application or job.")
    db.commit()
    return _prep_out(prep)


def _mock_out(m: MockInterview) -> dict:
    return {"id": m.id, "prep_id": m.prep_id, "turns": m.turns, "summary": m.summary, "status": m.status, "created_at": iso(m.created_at)}


@router.get("/interviews/{pid}")
def interviews_get(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = owned(db, InterviewPrep, pid, user.id)
    out = _prep_out(p)
    out["mocks"] = [_mock_out(m) for m in db.query(MockInterview).filter_by(prep_id=p.id).order_by(MockInterview.created_at.desc())]
    return out


@router.delete("/interviews/{pid}")
def interviews_delete(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = owned(db, InterviewPrep, pid, user.id)
    db.query(MockInterview).filter_by(prep_id=p.id).delete()
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.post("/interviews/{pid}/mock")
def mock_start(pid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _mock_out(IV.start_mock(db, owned(db, InterviewPrep, pid, user.id)))


class MockAnswer(BaseModel):
    index: int
    answer: str = Field(max_length=8000)


@router.post("/mock/{mid}/answer")
def mock_answer(mid: str, body: MockAnswer, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = owned(db, MockInterview, mid, user.id)
    if not 0 <= body.index < len(m.turns):
        raise HTTPException(400, "No such question")
    prep = db.get(InterviewPrep, m.prep_id)
    turns = [dict(t) for t in m.turns]
    t = turns[body.index]
    t["answer"] = body.answer
    t["feedback"] = IV.assess_answer(t["question"], t["kind"], body.answer, prep, LLM.for_user(db, user.id))
    m.turns = turns
    m.summary = IV.summarize_mock(m)
    if all(x.get("feedback") for x in turns):
        m.status = "complete"
    db.commit()
    return _mock_out(m)


# ------------------------------------------------------------------ career, analytics, dashboard


@router.get("/career")
def career(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return career_intel(db, user.id, LLM.for_user(db, user.id))


@router.get("/analytics")
def analytics(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return AN.insights(db, user.id)


@router.get("/dashboard")
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = AN.dashboard(db, user.id)
    d["agent"] = _agent_out(db, R.get_settings_row(db, user.id))
    p = get_profile(db, user.id)
    d["profile_complete"] = bool((p.data or {}).get("experience") or (p.data or {}).get("skills"))
    d["ai"] = {"engine": LLM.for_user(db, user.id).engine_label()}
    return d


# ------------------------------------------------------------------ AI model management


@router.get("/models")
def models_get(user: User = Depends(current_user), db: Session = Depends(get_db)):
    st = get_ollama().status(ttl=3)
    hw = CAT.hardware()
    s = db.get(AISettings, user.id)
    selected = {**DEFAULT_MODELS, **((s.models if s else {}) or {})}
    installed = {m["name"] for m in st["models"]} | {m["name"].removesuffix(":latest") for m in st["models"]}
    pulls = [{"id": t.id, "model": t.payload.get("model"), "status": t.status, "progress": t.progress, "error": t.error}
             for t in db.query(Task).filter(Task.kind == "model.pull", Task.user_id == user.id).order_by(Task.created_at.desc()).limit(8)]
    return {"ollama": st, "hardware": hw, "recommended": CAT.recommend(hw["ram_gb"], hw["gpu"]), "selected": selected,
            "active_engine": LLM.for_user(db, user.id).engine_label(),
            "catalog": [{**m, "installed": m["name"] in installed, "fits": m["min_ram_gb"] <= hw["ram_gb"] or hw["ram_gb"] == 0} for m in CAT.CATALOG],
            "pulls": pulls,
            "fallback_note": "Without a running model Jobbr uses its built-in rule-based engine: matching, tailoring, ATS review and tracking all work; "
                             "free-text writing (summaries, cover letters, answers) is plainer."}


class ModelName(BaseModel):
    name: str = Field(pattern=r"^[\w.\-/]+(:[\w.\-]+)?$", max_length=120)


@router.post("/models/pull")
def models_pull(body: ModelName, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not get_ollama().status(ttl=0)["running"]:
        raise HTTPException(409, "Ollama is not running. Start it (or the Docker `ollama` service) and try again.")
    return {"task_id": enqueue(db, "model.pull", {"model": body.name}, user.id).id}


@router.delete("/models/{name:path}")
def models_delete(name: str, user: User = Depends(current_user)):
    try:
        get_ollama().delete(name)
    except Exception as e:
        raise HTTPException(502, f"Ollama could not delete the model: {type(e).__name__}")
    return {"ok": True}


class SelectBody(BaseModel):
    reason: str | None = None
    embed: str | None = None
    vision: str | None = None


@router.put("/models/select")
def models_select(body: SelectBody, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.get(AISettings, user.id)
    if not s:
        s = AISettings(user_id=user.id, models={}, options={})
        db.add(s)
    old_embed = (s.models or {}).get("embed")
    s.models = {**(s.models or {}), **body.model_dump(exclude_none=True)}
    audit(db, user.id, "models.select", "AI model selection changed", detail=s.models)
    db.commit()
    if body.embed is not None and body.embed != old_embed:
        enqueue(db, "match.all", {}, user.id)  # embeddings from different models are not comparable → re-embed
    return {"selected": {**DEFAULT_MODELS, **s.models}}


@router.get("/tasks/{tid}")
def task_get(tid: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = owned(db, Task, tid, user.id)
    return {"id": t.id, "kind": t.kind, "status": t.status, "progress": t.progress, "result": t.result, "error": t.error}
