"""Agent permissions, eligibility rules and schedules. All checks are deterministic and auditable."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from ..ai import text as T
from ..applications import SUBMITTED
from ..discovery.engine import norm_company
from ..models import AgentSettings, Application, Job, now
from ..schemas import AgentPermissions, AgentRules, AgentSchedule

MODES = ("manual", "assisted", "autonomous")
AUTHORIZATION_PHRASE = "I authorize Jobbr to submit applications on my behalf"


class AgentStopped(RuntimeError):
    pass


class PermissionDenied(RuntimeError):
    pass


def get_settings_row(db: Session, user_id: str) -> AgentSettings:
    s = db.get(AgentSettings, user_id)
    if not s:
        s = AgentSettings(user_id=user_id, rules=AgentRules().model_dump(), permissions=AgentPermissions().model_dump(),
                          schedule=AgentSchedule().model_dump())
        db.add(s)
        db.commit()
    return s


def rules_of(s: AgentSettings) -> AgentRules:
    return AgentRules.model_validate(s.rules or {})


def perms_of(s: AgentSettings) -> AgentPermissions:
    return AgentPermissions.model_validate(s.permissions or {})


def require(s: AgentSettings, permission: str):
    if not getattr(perms_of(s), permission, False):
        raise PermissionDenied(f"The agent does not have the “{permission}” permission. Enable it in Settings → Permissions.")


def check_control(db: Session, user_id: str):
    """Called between every agent step so pause / emergency stop take effect immediately."""
    db.expire_all()
    s = get_settings_row(db, user_id)
    if s.emergency_stop:
        raise AgentStopped("Emergency stop is active")
    if s.paused:
        raise AgentStopped("The agent is paused")


def may_submit(s: AgentSettings, adapter: str) -> tuple[bool, str]:
    if s.mode != "autonomous":
        return False, f"{s.mode} mode never submits without your approval"
    if not s.autonomous_authorized_at:
        return False, "autonomous submission has not been explicitly authorized"
    p = perms_of(s)
    if not (p.fill_forms and p.submit_applications):
        return False, "form-filling and submission permissions are not both enabled"
    if adapter not in rules_of(s).allowed_portals:
        return False, f"autonomous submission is not enabled for “{adapter}” portals"
    return True, ""


def within_schedule(schedule: dict, at: datetime | None = None) -> bool:
    sc = AgentSchedule.model_validate(schedule or {})
    if not sc.enabled:
        return False
    try:
        tz = ZoneInfo(sc.timezone)
    except Exception:
        tz = ZoneInfo("UTC")
    local = (at or datetime.now(tz)).astimezone(tz) if (at is None or at.tzinfo) else at
    if local.weekday() not in sc.days:
        return False
    if sc.start_hour <= sc.end_hour:
        return sc.start_hour <= local.hour < sc.end_hour
    return local.hour >= sc.start_hour or local.hour < sc.end_hour


def applications_today(db: Session, user_id: str) -> int:
    since = now() - timedelta(hours=24)
    return db.query(Application).filter(Application.user_id == user_id, Application.applied_at >= since,
                                        Application.stage.in_(SUBMITTED)).count()


def evaluate_job(rules: AgentRules, job: Job, prefs: dict) -> dict:
    """Does this job meet the user's rules? Returns hard `blocks` and softer `approval_reasons`."""
    blocks, approvals = [], []
    excluded = {norm_company(c) for c in rules.excluded_companies + prefs.get("excluded_companies", [])}
    if norm_company(job.company) in excluded:
        blocks.append("employer is on your excluded list")
    if job.status == "expired":
        blocks.append("posting has expired")
    if job.status == "duplicate":
        blocks.append("duplicate of another posting")
    if job.match_score is None:
        blocks.append("not yet scored")
    elif job.match_score < rules.min_match_score:
        blocks.append(f"match score {job.match_score:.0f} is below your minimum of {rules.min_match_score:.0f}")
    types = [t.lower() for t in rules.employment_types]
    if types and job.employment_type and not any(t in job.employment_type for t in types):
        blocks.append(f"employment type “{job.employment_type}” is not one you selected")
    if rules.remote_only and job.work_mode != "remote":
        blocks.append("not a remote role")
    inds = [T.norm(i) for i in rules.industries]
    if inds and job.industry and not any(i in T.norm(job.industry) or T.norm(job.industry) in i for i in inds):
        blocks.append(f"industry “{job.industry}” is not one you selected")
    annual_max = T.annualize(job.salary_max, job.salary_period)
    if rules.min_salary:
        if annual_max is None:
            if "unknown_salary" in rules.require_approval:
                approvals.append("salary is not stated")
        elif annual_max < rules.min_salary:
            blocks.append(f"listed salary tops out at {annual_max:,.0f}, below your minimum of {rules.min_salary:,.0f}")
    loc = (job.match or {}).get("components", {}).get("location", {})
    if rules.max_commute_km and job.work_mode in ("onsite", "hybrid") and (loc.get("score") or 100) < 50:
        blocks.append("outside your preferred locations (commute limit)")
    flags = job.flags or {}
    if job.status == "suspicious" or flags.get("fraud_score", 0) >= 40:
        (approvals if "suspicious" in rules.require_approval else blocks).append("posting shows scam warning signs: " + ", ".join(flags.get("fraud_reasons", [])[:3]))
        blocks.append("suspicious postings are never applied to automatically")
    if flags.get("content_flags"):
        approvals.append("posting contains text that looks like instructions aimed at AI tools")
    if (job.match or {}).get("blockers") and "unmet_mandatory" in rules.require_approval:
        approvals.append("a mandatory requirement appears unmet")
    return {"eligible": not blocks, "blocks": blocks, "approval_reasons": approvals}
