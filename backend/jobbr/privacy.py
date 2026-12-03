"""User-controlled data: export, retention and deletion."""
from __future__ import annotations

import io
import json
import shutil
import zipfile
from datetime import timedelta

from sqlalchemy.orm import Session

from . import models as M
from .config import get_settings

_TABLES = [M.Profile, M.SourceConfig, M.Job, M.Resume, M.CoverLetter, M.Application, M.ApplicationEvent, M.Answer, M.AgentSettings,
           M.AgentRun, M.AgentStep, M.Intervention, M.AuditLog, M.Email, M.EmailDraft, M.CalendarEvent, M.InterviewPrep, M.MockInterview,
           M.AISettings]


def _row(obj) -> dict:
    out = {}
    for c in obj.__table__.columns:
        if c.name in ("embedding", "credentials_enc", "password_hash"):
            continue
        v = getattr(obj, c.name)
        out[c.name] = v.isoformat() if hasattr(v, "isoformat") else v
    return out


def export_account(db: Session, user: M.User) -> bytes:
    """Everything Jobbr holds about the user as a ZIP of JSON plus generated documents. Credentials are excluded."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("account.json", json.dumps({"id": user.id, "email": user.email, "name": user.name, "settings": user.settings,
                                               "created_at": user.created_at.isoformat()}, indent=2))
        for model in _TABLES:
            rows = [_row(r) for r in db.query(model).filter_by(user_id=user.id).all()]
            z.writestr(f"{model.__tablename__}.json", json.dumps(rows, indent=2, default=str))
        z.writestr("integrations.json", json.dumps([{"provider": i.provider, "account": i.account, "scopes": i.scopes}
                                                    for i in db.query(M.Integration).filter_by(user_id=user.id)], indent=2))
        root = get_settings().files_dir / user.id
        if root.exists():
            for p in root.rglob("*"):
                if p.is_file():
                    z.write(p, f"files/{p.relative_to(root)}")
    return buf.getvalue()


def delete_account(db: Session, user: M.User):
    uid = user.id
    for model in [M.Task, M.Integration, M.AuthSession] + _TABLES:
        db.query(model).filter_by(user_id=uid).delete()
    db.delete(user)
    db.commit()
    shutil.rmtree(get_settings().files_dir / uid, ignore_errors=True)


def apply_retention(db: Session, user_id: str, days: int) -> dict:
    """Remove data older than the user's chosen retention window. Submitted applications and their documents are kept."""
    cutoff = M.now() - timedelta(days=days)
    out = {}
    keep_jobs = {a.job_id for a in db.query(M.Application.job_id).filter_by(user_id=user_id)}
    old_jobs = [j for j in db.query(M.Job).filter(M.Job.user_id == user_id, M.Job.fetched_at < cutoff, M.Job.saved.is_(False))
                if j.id not in keep_jobs]
    for j in old_jobs:
        db.delete(j)
    out["jobs"] = len(old_jobs)
    out["emails"] = db.query(M.Email).filter(M.Email.user_id == user_id, M.Email.received_at < cutoff, M.Email.application_id.is_(None)).delete()
    old_runs = db.query(M.AgentRun).filter(M.AgentRun.user_id == user_id, M.AgentRun.created_at < cutoff).all()
    for r in old_runs:
        shutil.rmtree(get_settings().files_dir / user_id / "runs" / r.id, ignore_errors=True)
        db.query(M.AgentStep).filter_by(run_id=r.id).delete()
        db.delete(r)
    out["agent_runs"] = len(old_runs)
    db.commit()
    return out
