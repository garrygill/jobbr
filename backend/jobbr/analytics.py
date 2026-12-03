"""Outcome analytics and the feedback loop. Small samples are reported as such, never over-interpreted."""
from __future__ import annotations

import math
from collections import Counter, defaultdict

from sqlalchemy.orm import Session

from . import applications as A
from .discovery.engine import norm_title
from .models import Application, ApplicationEvent, Job, Resume

MIN_SAMPLE = 8  # below this a segment is "not enough data"


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = successes / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def _seg(name: str, n: int, responded: int, interviewed: int) -> dict:
    lo, hi = wilson(interviewed, n)
    return {"name": name, "applications": n, "responses": responded, "interviews": interviewed,
            "response_rate": round(responded / n, 3) if n else None, "interview_rate": round(interviewed / n, 3) if n else None,
            "interval": [round(lo, 3), round(hi, 3)], "enough_data": n >= MIN_SAMPLE}


def _title_bucket(title: str) -> str:
    t = norm_title(title)
    for w in ("senior", "junior", "lead", "staff", "principal", "ii", "iii", "i"):
        t = (" " + t + " ").replace(f" {w} ", " ").strip()
    return " ".join(t.split()[:3]) or "other"


def _rows(db: Session, user_id: str):
    rows = (db.query(Application, Job).join(Job, Job.id == Application.job_id)
            .filter(Application.user_id == user_id, Application.applied_at.isnot(None)).all())
    reached: dict[str, set] = defaultdict(set)
    first_response: dict[str, float] = {}
    for ev in db.query(ApplicationEvent).filter(ApplicationEvent.user_id == user_id, ApplicationEvent.type == "stage_change").order_by(ApplicationEvent.at):
        if ev.to_stage:
            reached[ev.application_id].add(ev.to_stage)
    for app, _ in rows:
        reached[app.id].add(app.stage)
    for ev in db.query(ApplicationEvent).filter(ApplicationEvent.user_id == user_id, ApplicationEvent.type == "stage_change").order_by(ApplicationEvent.at):
        if ev.to_stage in A.RESPONDED and ev.application_id not in first_response:
            first_response[ev.application_id] = ev.at.timestamp()
    return rows, reached, first_response


def insights(db: Session, user_id: str) -> dict:
    rows, reached, first_response = _rows(db, user_id)
    total = len(rows)
    by = {k: defaultdict(lambda: [0, 0, 0]) for k in ("source", "industry", "title", "work_mode", "resume_score", "match_band")}
    resp_days, skills_ok, skills_all = [], Counter(), Counter()
    responded = interviewed = offers = rejected = 0
    for app, job in rows:
        r = bool(reached[app.id] & A.RESPONDED)
        i = bool(reached[app.id] & A.INTERVIEWED)
        responded += r
        interviewed += i
        offers += "offer" in reached[app.id]
        rejected += "rejected" in reached[app.id]
        res = db.get(Resume, app.resume_id) if app.resume_id else None
        score = (res.review or {}).get("after", {}).get("overall") if res else None
        keys = {"source": job.source, "industry": job.industry or "unspecified", "title": _title_bucket(job.title), "work_mode": job.work_mode,
                "resume_score": "no tailored résumé" if score is None else "review score 85+" if score >= 85 else "review score 70–84" if score >= 70 else "review score <70",
                "match_band": "unscored" if job.match_score is None else "match 80+" if job.match_score >= 80 else "match 65–79" if job.match_score >= 65 else "match <65"}
        for k, v in keys.items():
            b = by[k][v]
            b[0] += 1
            b[1] += r
            b[2] += i
        if app.id in first_response and app.applied_at:
            resp_days.append((first_response[app.id] - app.applied_at.timestamp()) / 86400)
        for s in (job.match or {}).get("matched_skills", []):
            skills_all[s] += 1
            if i:
                skills_ok[s] += 1
    segs = {k: sorted((_seg(n, *v) for n, v in d.items()), key=lambda s: -s["applications"]) for k, d in by.items()}
    findings = []
    if total < MIN_SAMPLE:
        findings.append({"level": "info", "text": f"Only {total} submitted application(s) so far. Patterns become meaningful from about {MIN_SAMPLE} per segment; "
                                                  f"nothing below is used to change recommendations yet."})
    for k, label in (("source", "source"), ("title", "job title"), ("industry", "industry"), ("resume_score", "résumé review band")):
        solid = [s for s in segs[k] if s["enough_data"]]
        if len(solid) >= 2:
            best, worst = max(solid, key=lambda s: s["interview_rate"]), min(solid, key=lambda s: s["interview_rate"])
            if best["interval"][0] > worst["interval"][1]:
                findings.append({"level": "signal", "text": f"By {label}, “{best['name']}” leads to interviews more often than “{worst['name']}” "
                                                             f"({best['interview_rate']:.0%} vs {worst['interview_rate']:.0%}; intervals do not overlap)."})
            elif best["name"] != worst["name"]:
                findings.append({"level": "weak", "text": f"By {label}, “{best['name']}” looks better than “{worst['name']}” "
                                                           f"({best['interview_rate']:.0%} vs {worst['interview_rate']:.0%}) but the difference is within the margin of error."})
    resp_days.sort()
    return {
        "totals": {"applications": total, "responses": responded, "interviews": interviewed, "offers": offers, "rejections": rejected,
                   "response_rate": round(responded / total, 3) if total else None, "interview_rate": round(interviewed / total, 3) if total else None},
        "response_time_days": {"n": len(resp_days), "median": round(resp_days[len(resp_days) // 2], 1) if resp_days else None,
                               "average": round(sum(resp_days) / len(resp_days), 1) if resp_days else None, "enough_data": len(resp_days) >= 5},
        "segments": segs,
        "skills_in_interviews": [{"skill": s, "interviews": n, "applications": skills_all[s]} for s, n in skills_ok.most_common(12)] if interviewed >= 3 else [],
        "findings": findings, "min_sample": MIN_SAMPLE,
    }


def rank_adjustments(db: Session, user_id: str) -> dict:
    """Small ranking nudges (±4 points) learned from the user's own outcomes — only from segments with enough data."""
    rows, reached, _ = _rows(db, user_id)
    out = {"source": {}}
    if len(rows) < MIN_SAMPLE * 2:
        return out
    overall = sum(1 for app, _ in rows if reached[app.id] & A.INTERVIEWED) / len(rows)
    by = defaultdict(lambda: [0, 0])
    for app, job in rows:
        by[job.source][0] += 1
        by[job.source][1] += bool(reached[app.id] & A.INTERVIEWED)
    for src, (n, i) in by.items():
        if n >= MIN_SAMPLE:
            lo, hi = wilson(i, n)
            if lo > overall:
                out["source"][src] = 4
            elif hi < overall:
                out["source"][src] = -4
    return out


def dashboard(db: Session, user_id: str) -> dict:
    from .models import AgentRun, AuditLog, Intervention

    stage_counts = Counter(s for (s,) in db.query(Application.stage).filter_by(user_id=user_id))
    apps = sum(n for s, n in stage_counts.items() if s in A.SUBMITTED)
    responded = sum(n for s, n in stage_counts.items() if s in A.RESPONDED)
    jobs = db.query(Job).filter(Job.user_id == user_id, Job.status == "active").count()
    pipeline = [{"key": "applied", "label": "Applied", "count": stage_counts["applied"] + stage_counts["received"]},
                {"key": "under_review", "label": "Under review", "count": stage_counts["under_review"] + stage_counts["assessment"]},
                {"key": "interview", "label": "Interview", "count": stage_counts["interview_scheduled"] + stage_counts["interview_completed"]},
                {"key": "offer", "label": "Offer", "count": stage_counts["offer"]},
                {"key": "rejected", "label": "Rejected", "count": stage_counts["rejected"]},
                {"key": "no_response", "label": "No response", "count": stage_counts["no_response"]}]
    recent = [{"id": a.id, "at": a.at.isoformat(), "actor": a.actor, "action": a.action, "summary": a.summary, "target_type": a.target_type,
               "target_id": a.target_id}
              for a in db.query(AuditLog).filter(AuditLog.user_id == user_id, AuditLog.action.notlike("auth.%")).order_by(AuditLog.at.desc()).limit(8)]
    run = db.query(AgentRun).filter(AgentRun.user_id == user_id, AgentRun.status.in_(["running", "queued"])).order_by(AgentRun.created_at.desc()).first()
    return {"stats": {"jobs_found": jobs, "applications": apps, "interviews": stage_counts["interview_scheduled"] + stage_counts["interview_completed"],
                      "response_rate": round(responded / apps, 3) if apps else None,
                      "in_preparation": stage_counts["preparing"] + stage_counts["awaiting_approval"]},
            "pipeline": pipeline, "pipeline_total": apps, "recent": recent,
            "pending_interventions": db.query(Intervention).filter_by(user_id=user_id, status="pending").count(),
            "active_run": {"id": run.id, "title": run.title, "current_step": run.current_step, "progress": run.progress, "kind": run.kind} if run else None}
