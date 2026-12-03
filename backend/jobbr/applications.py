"""Application state machine and tracking."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from .models import Application, ApplicationEvent, Job, now
from .security import audit

STAGES = ["discovered", "shortlisted", "preparing", "awaiting_approval", "applied", "received", "under_review", "assessment",
          "interview_scheduled", "interview_completed", "offer", "rejected", "withdrawn", "no_response"]
LABELS = {"discovered": "Discovered", "shortlisted": "Shortlisted", "preparing": "Preparing application",
          "awaiting_approval": "Awaiting approval", "applied": "Applied", "received": "Application received",
          "under_review": "Under review", "assessment": "Assessment requested", "interview_scheduled": "Interview scheduled",
          "interview_completed": "Interview completed", "offer": "Offer received", "rejected": "Rejected", "withdrawn": "Withdrawn",
          "no_response": "No response"}
_POST = ["received", "under_review", "assessment", "interview_scheduled", "offer", "rejected", "withdrawn", "no_response"]
TRANSITIONS: dict[str, list[str]] = {
    "discovered": ["shortlisted", "preparing", "applied", "withdrawn"],
    "shortlisted": ["preparing", "applied", "withdrawn", "discovered"],
    "preparing": ["awaiting_approval", "applied", "shortlisted", "withdrawn"],
    "awaiting_approval": ["applied", "preparing", "shortlisted", "withdrawn"],
    "applied": _POST,
    "received": [s for s in _POST if s != "received"],
    "under_review": ["assessment", "interview_scheduled", "offer", "rejected", "withdrawn", "no_response"],
    "assessment": ["under_review", "interview_scheduled", "offer", "rejected", "withdrawn", "no_response"],
    "interview_scheduled": ["interview_completed", "interview_scheduled", "offer", "rejected", "withdrawn"],
    "interview_completed": ["interview_scheduled", "assessment", "offer", "rejected", "withdrawn", "no_response"],
    "offer": ["withdrawn", "rejected"],
    "rejected": [],
    "withdrawn": ["shortlisted"],
    "no_response": ["under_review", "assessment", "interview_scheduled", "offer", "rejected", "withdrawn"],
}
SUBMITTED = set(STAGES[STAGES.index("applied"):]) - {"withdrawn"}
RESPONDED = {"under_review", "assessment", "interview_scheduled", "interview_completed", "offer", "rejected"}
INTERVIEWED = {"interview_scheduled", "interview_completed", "offer"}


class InvalidTransition(ValueError):
    pass


def add_event(db: Session, app: Application, type_: str, summary: str, *, actor: str = "user", detail: dict | None = None,
              from_stage: str | None = None, to_stage: str | None = None):
    db.add(ApplicationEvent(user_id=app.user_id, application_id=app.id, type=type_, actor=actor, summary=summary[:500],
                            detail=detail or {}, from_stage=from_stage, to_stage=to_stage))


def transition(db: Session, app: Application, to: str, *, actor: str = "user", summary: str = "", detail: dict | None = None,
               override: bool = False) -> Application:
    """Move an application to another stage. Agents, email and the system must follow TRANSITIONS; only an
    explicit user override may bypass it, and that is logged as a manual correction."""
    if to not in STAGES:
        raise InvalidTransition(f"Unknown stage “{to}”")
    frm = app.stage
    if frm == to and to != "interview_scheduled":
        return app
    if to not in TRANSITIONS[frm]:
        if not (override and actor == "user"):
            raise InvalidTransition(f"Cannot move from “{LABELS[frm]}” to “{LABELS[to]}”")
        detail = {**(detail or {}), "manual_correction": True}
    app.stage = to
    if to == "applied" and not app.applied_at:
        app.applied_at = now()
        app.follow_up_at = now() + timedelta(days=7)
    if to in RESPONDED or to in ("withdrawn", "no_response"):
        app.follow_up_at = None
    app.updated_at = now()
    add_event(db, app, "stage_change", summary or f"{LABELS[frm]} → {LABELS[to]}", actor=actor, detail=detail, from_stage=frm, to_stage=to)
    audit(db, app.user_id, "application.stage", f"{LABELS[frm]} → {LABELS[to]}", actor=actor, target_type="application", target_id=app.id,
          detail=detail)
    return app


def ensure_application(db: Session, user_id: str, job: Job, *, actor: str = "user", mode: str = "manual") -> tuple[Application, bool]:
    """One application per job (and per canonical opportunity) — the guard against duplicate submissions."""
    canonical = job.canonical_id or job.id
    ids = [canonical] + [j.id for j in db.query(Job.id).filter(Job.user_id == user_id, Job.canonical_id == canonical)]
    existing = db.query(Application).filter(Application.user_id == user_id, Application.job_id.in_(ids)).first()
    if existing:
        return existing, False
    # Same employer + same title already applied to under a different posting id (re-posted role).
    from .discovery.engine import norm_company, norm_title

    for other, ojob in (db.query(Application, Job).join(Job, Job.id == Application.job_id)
                        .filter(Application.user_id == user_id, Application.stage.in_(SUBMITTED), Job.fingerprint == job.fingerprint)):
        if norm_company(ojob.company) == norm_company(job.company) and norm_title(ojob.title) == norm_title(job.title):
            return other, False
    app = Application(user_id=user_id, job_id=job.id, mode=mode)
    db.add(app)
    db.flush()
    add_event(db, app, "created", f"Tracking {job.title} at {job.company}", actor=actor)
    return app, True


def mark_stale(db: Session, user_id: str, days: int = 30) -> int:
    """Applications with no employer response after `days` move to “No response” (system actor)."""
    cutoff = now() - timedelta(days=days)
    n = 0
    for app in db.query(Application).filter(Application.user_id == user_id, Application.stage.in_(["applied", "received"]),
                                            Application.applied_at < cutoff).all():
        transition(db, app, "no_response", actor="system", summary=f"No response after {days} days")
        n += 1
    return n
