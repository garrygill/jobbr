"""Agent orchestration (LangGraph).

Application pipeline:  gate → documents → browser → finalize
Agent cycle:           discover → match → select (rules, daily limit, duplicates) → queue applications

Communication protocol: agents never talk to each other directly. Every step writes an `AgentStep`
(what happened and why, in plain language), human decisions travel through `Intervention` rows, and all
side effects go through the application state machine and the audit log. Pause and emergency stop are
checked before every step.
"""
from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from .. import applications as A
from .. import screening
from ..ai.llm import LLM
from ..config import get_settings
from ..matching import match_job, match_pending
from ..models import AgentRun, AgentStep, Answer, Application, CoverLetter, Intervention, Job, Profile, Resume, now
from ..resume import service as resume_service
from ..security import audit, host_of
from . import browser as B
from . import rules as R


class Recorder:
    def __init__(self, db: Session, run: AgentRun):
        self.db, self.run, self.seq = db, run, db.query(AgentStep).filter_by(run_id=run.id).count()

    def step(self, title: str, detail: dict | None = None, screenshot: str | None = None, kind: str = "action", progress: float | None = None):
        self.seq += 1
        self.run.current_step = title[:300]
        if progress is not None:
            self.run.progress = progress
        self.db.add(AgentStep(user_id=self.run.user_id, run_id=self.run.id, seq=self.seq, kind=kind, title=title[:500],
                              detail=detail or {}, screenshot=screenshot))
        self.db.commit()


def start_run(db: Session, user_id: str, kind: str, title: str, *, application_id: str | None = None, job_id: str | None = None) -> AgentRun:
    run = AgentRun(user_id=user_id, kind=kind, title=title[:300], application_id=application_id, job_id=job_id)
    db.add(run)
    db.commit()
    return run


def _finish(db: Session, run: AgentRun, status: str, result: dict | None = None, error: str = ""):
    run.status, run.finished_at, run.error = status, now(), error[:2000]
    if result:
        run.result = result
    if status == "completed":
        run.progress = 1.0
    db.commit()


def _add_interventions(db: Session, run: AgentRun, app: Application, needs: list[B.Need]):
    for old in db.query(Intervention).filter_by(application_id=app.id, status="pending").all():
        old.status = "dismissed"
    for n in needs:
        db.add(Intervention(user_id=app.user_id, run_id=run.id, application_id=app.id, kind=n.kind, title=n.title[:500], detail=n.detail))
    db.commit()


class AppState(TypedDict, total=False):
    run_id: str
    outcome: str  # blocked|ready_manual|waiting|submitted|failed
    note: str


def build_application_graph(db: Session):
    """The graph is rebuilt per run so nodes can close over the run's DB session."""

    def ctx(state):
        run = db.get(AgentRun, state["run_id"])
        app = db.get(Application, run.application_id)
        job = db.get(Job, app.job_id)
        prof = db.get(Profile, app.user_id)
        settings = R.get_settings_row(db, app.user_id)
        return run, app, job, prof, settings, Recorder(db, run)

    def gate(state: AppState) -> dict:
        run, app, job, prof, settings, rec = ctx(state)
        R.check_control(db, app.user_id)
        rules = R.rules_of(settings)
        if job.match_score is None:
            match_job(db, job, prof)
        verdict = R.evaluate_job(rules, job, prof.preferences or {})
        rec.step(f"Evaluated {job.title} at {job.company}: match {job.match_score or 0:.0f}/100",
                 {"verdict": (job.match or {}).get("verdict"), "blocks": verdict["blocks"], "approval_reasons": verdict["approval_reasons"]},
                 kind="explanation", progress=0.1)
        user_started = bool(app.decisions.get("__user_started__"))
        if not verdict["eligible"] and not user_started:
            rec.step("Skipped: " + "; ".join(verdict["blocks"]), kind="decision")
            return {"outcome": "blocked", "note": "; ".join(verdict["blocks"])}
        if app.stage in ("discovered", "shortlisted"):
            if app.stage == "discovered":
                A.transition(db, app, "shortlisted", actor="agent", summary="Meets your rules")
            A.transition(db, app, "preparing", actor="agent", summary="Preparing application documents")
        app.mode = settings.mode
        app.decisions = {**app.decisions, "__approval_reasons__": verdict["approval_reasons"]}
        db.commit()
        return {"outcome": "ok"}

    def documents(state: AppState) -> dict:
        run, app, job, prof, settings, rec = ctx(state)
        R.check_control(db, app.user_id)
        R.require(settings, "generate_documents")
        llm = LLM.for_user(db, app.user_id)
        rules = R.rules_of(settings)
        resume = db.get(Resume, app.resume_id) if app.resume_id else None
        if not resume:
            resume = resume_service.create_tailored(db, app.user_id, job, prof, llm, max_iterations=rules.max_review_iterations,
                                                    on_step=lambda t: rec.step(t, progress=0.25))
            app.resume_id = resume.id
            A.add_event(db, app, "document", f"Tailored résumé v{resume.version} created", actor="agent", detail={"resume_id": resume.id})
            rev = resume.review
            rec.step(f"Résumé ready: simulated review score {rev['master_baseline']['overall']:.0f} → {rev['after']['overall']:.0f} "
                     f"after {rev['iterations']} revision round(s)", {"resume_id": resume.id, "changes": resume.changes[:8], "disclaimer": rev["disclaimer"]},
                     kind="document", progress=0.4)
        if not app.cover_letter_id:
            research = screening.research_company(db, job, llm, allow_fetch=R.perms_of(settings).research_companies)
            cl = resume_service.create_cover_letter(db, app.user_id, job, prof, llm, research)
            app.cover_letter_id = cl.id
            A.add_event(db, app, "document", "Cover letter drafted", actor="agent", detail={"cover_letter_id": cl.id})
            rec.step("Cover letter drafted from your profile facts", {"cover_letter_id": cl.id, "engine": cl.generated_by}, kind="document", progress=0.5)
        db.commit()
        return {}

    def route_mode(state: AppState) -> str:
        if state.get("outcome") == "blocked":
            return "finalize"
        run, app, job, prof, settings, rec = ctx(state)
        perms = R.perms_of(settings)
        if settings.mode == "manual" or not perms.fill_forms:
            return "manual"
        return "browser"

    def manual(state: AppState) -> dict:
        run, app, job, prof, settings, rec = ctx(state)
        why = ("Manual mode: you submit applications yourself." if settings.mode == "manual"
               else "The agent does not have permission to fill forms.")
        rec.step("Documents are ready. " + why, kind="decision", progress=0.9)
        _add_interventions(db, run, app, [B.Need("manual_submit", f"Ready to submit: {job.title} at {job.company}",
                                                 {"apply_url": job.apply_url or job.url, "resume_id": app.resume_id, "cover_letter_id": app.cover_letter_id})])
        if app.stage == "preparing":
            A.transition(db, app, "awaiting_approval", actor="agent", summary="Documents ready for you to submit")
        db.commit()
        return {"outcome": "ready_manual"}

    def browse(state: AppState) -> dict:
        run, app, job, prof, settings, rec = ctx(state)
        R.check_control(db, app.user_id)
        R.require(settings, "fill_forms")
        llm = LLM.for_user(db, app.user_id)
        rules = R.rules_of(settings)
        target = job.apply_url or job.url
        resolved = B.resolve_listing_url(target)
        if resolved != target:
            rec.step("Followed the job board's Apply link to the employer's page", {"from": host_of(target), "to": host_of(resolved)}, kind="explanation")
            job.apply_url = resolved
            db.commit()
        adapter = B.adapter_for(job.apply_url or job.url)
        ok, why = R.may_submit(settings, adapter)
        reasons = list(app.decisions.get("__approval_reasons__", []))
        if ok and R.applications_today(db, app.user_id) >= rules.daily_application_limit:
            ok, why = False, f"daily limit of {rules.daily_application_limit} applications reached"
        if not ok:
            reasons.insert(0, why)
        resume = db.get(Resume, app.resume_id)
        cl = db.get(CoverLetter, app.cover_letter_id) if app.cover_letter_id else None
        files = dict(resume.files or resume_service.write_files(resume))
        if cl:
            files["cover_pdf"] = resume_service.cover_letter_pdf(cl, (prof.data or {}).get("contact", {}).get("name", ""))
        profile, prefs = prof.data or {}, prof.preferences or {}

        def answer_fn(question: str, options):
            return screening.answer_question(db, app.user_id, question, job=job, profile=profile, prefs=prefs, llm=llm, options=options)

        filler = B.FormFiller(profile=profile, prefs=prefs, files=files, cover_letter=cl.text if cl else "", decisions=app.decisions,
                              answer_fn=answer_fn, preapproved_declaration="legal_declaration" not in rules.require_approval and bool(settings.autonomous_authorized_at))
        if "new_answers" not in rules.require_approval:
            filler.decisions = {**filler.decisions, "__draft_answers__": True}
        run.site = host_of(job.apply_url or job.url)
        shots = get_settings().files_dir / app.user_id / "runs" / run.id
        base = 0.5

        def on_step(title, detail, screenshot):
            nonlocal base
            base = min(base + 0.04, 0.92)
            rec.step(title, detail, screenshot, progress=base)

        vision = (lambda b64, prompt: llm.describe_image(b64, prompt)) if llm.vision_available else None
        res = B.run_application(apply_url=job.apply_url or job.url, job_url=job.url or job.apply_url, filler=filler, may_submit=ok,
                                submit_block_reasons=reasons if not ok or reasons else [], shots_dir=Path(shots), on_step=on_step,
                                should_stop=lambda: R.check_control(db, app.user_id), vision=vision,
                                extra_hosts={host_of(get_settings().api_url)} if adapter == "mock" else None)
        if res.answers or filler.answers:
            app.answers = [{k: a.get(k) for k in ("question", "answer", "source", "sensitive", "key", "category")} for a in (res.answers or filler.answers)]
            screening.save_draft_answers(db, app.user_id, res.answers or filler.answers)
        run.result = {**(run.result or {}), "filled": res.filled, "adapter": res.adapter, "pages": res.pages}
        db.commit()
        if res.status == "submitted":
            resume.submitted = True
            if cl:
                cl.submitted = True
            app.confirmation = {**res.confirmation, "at": now().isoformat()}
            if app.stage == "preparing":
                A.transition(db, app, "awaiting_approval", actor="agent", summary="Form completed")
            A.transition(db, app, "applied", actor="agent" if not app.decisions.get("__submit__") else "user",
                         summary="Application submitted" + (f" (confirmation {res.confirmation.get('number')})" if res.confirmation.get("number") else ""),
                         detail={"confirmation": {k: v for k, v in res.confirmation.items() if k != "screenshot"}, "resume_id": resume.id, "answers": len(app.answers)})
            app.decisions = {k: v for k, v in app.decisions.items() if k not in ("__submit__",)}
            db.commit()
            return {"outcome": "submitted"}
        if res.status in ("needs_human", "ready_for_approval"):
            _add_interventions(db, run, app, res.needs)
            if app.stage == "preparing":
                A.transition(db, app, "awaiting_approval", actor="agent", summary=res.needs[0].title if res.needs else "Waiting for you")
            db.commit()
            return {"outcome": "waiting", "note": "; ".join(n.title for n in res.needs)}
        return {"outcome": "failed", "note": res.error}

    def finalize(state: AppState) -> dict:
        run, app, job, prof, settings, rec = ctx(state)
        outcome = state.get("outcome", "failed")
        status = {"submitted": "completed", "ready_manual": "waiting_human", "waiting": "waiting_human", "blocked": "completed"}.get(outcome, "failed")
        if outcome == "submitted":
            rec.step("Done. The application is tracked under “Applied”.", kind="explanation", progress=1.0)
        _finish(db, run, status, {**(run.result or {}), "outcome": outcome, "note": state.get("note", "")},
                error=state.get("note", "") if status == "failed" else "")
        audit(db, app.user_id, f"agent.application.{outcome}", f"{job.title} at {job.company}", actor="agent", target_type="application",
              target_id=app.id, detail={"note": state.get("note", ""), "run_id": run.id}, commit=True)
        return {}

    g = StateGraph(AppState)
    g.add_node("gate", gate)
    g.add_node("documents", documents)
    g.add_node("manual", manual)
    g.add_node("browser", browse)
    g.add_node("finalize", finalize)
    g.add_edge(START, "gate")
    g.add_conditional_edges("gate", lambda s: "finalize" if s.get("outcome") == "blocked" else "documents", {"finalize": "finalize", "documents": "documents"})
    g.add_conditional_edges("documents", route_mode, {"manual": "manual", "browser": "browser", "finalize": "finalize"})
    g.add_edge("manual", "finalize")
    g.add_edge("browser", "finalize")
    g.add_edge("finalize", END)
    return g.compile()


def run_application(db: Session, run_id: str):
    run = db.get(AgentRun, run_id)
    if not run or run.status not in ("queued",):
        return
    run.status, run.started_at = "running", now()
    db.commit()
    try:
        build_application_graph(db).invoke({"run_id": run_id})
    except R.AgentStopped as e:
        db.rollback()
        Recorder(db, run).step(f"Stopped: {e}", kind="decision")
        _finish(db, run, "stopped", error=str(e))
    except R.PermissionDenied as e:
        db.rollback()
        Recorder(db, run).step(str(e), kind="error")
        _finish(db, run, "failed", error=str(e))
    except Exception as e:
        db.rollback()
        Recorder(db, run).step(f"Unexpected error: {type(e).__name__}", {"error": str(e)[:500]}, kind="error")
        _finish(db, run, "failed", error=f"{type(e).__name__}: {e}")
        raise


def queue_application(db: Session, user_id: str, job: Job, *, user_started: bool = False, actor: str = "agent") -> tuple[AgentRun | None, Application, str]:
    """Create (or reuse) the application for a job and queue the pipeline. Refuses duplicates."""
    from ..queue import enqueue

    app, created = A.ensure_application(db, user_id, job, actor=actor)
    if app.stage in A.SUBMITTED:
        return None, app, "already applied"
    active = db.query(AgentRun).filter(AgentRun.application_id == app.id, AgentRun.status.in_(["queued", "running"])).first()
    if active:
        return active, app, "already in progress"
    if user_started:
        app.decisions = {**app.decisions, "__user_started__": True}
    run = start_run(db, user_id, "application", f"Apply: {job.title} at {job.company}", application_id=app.id, job_id=job.id)
    enqueue(db, "agent.application", {"run_id": run.id}, user_id)
    return run, app, "queued"


def resolve_intervention(db: Session, iv: Intervention, resolution: dict) -> dict:
    """Apply the human's decision and, where it unblocks the agent, resume the application."""
    app = db.get(Application, iv.application_id) if iv.application_id else None
    action = resolution.get("action", "approve")
    iv.status, iv.resolution, iv.resolved_at = ("dismissed" if action == "dismiss" else "resolved"), resolution, now()
    resume = False
    if app and action != "dismiss":
        d = dict(app.decisions)
        if iv.kind == "approval":
            d["__submit__"] = {"approved": True, "at": now().isoformat()}
            d["__draft_answers__"] = True
            resume = True
        elif iv.kind == "legal_declaration":
            d[iv.detail.get("sig", "")] = {"approved": True, "at": now().isoformat()}
            resume = True
        elif iv.kind in ("sensitive_question", "unknown_answer") and "value" in resolution and iv.detail.get("sig"):
            d[iv.detail["sig"]] = {"value": resolution["value"]}
            if resolution.get("remember"):
                key = iv.detail.get("key", "") or screening.classify_question(iv.detail.get("field", ""))["key"]
                cls = screening.classify_question(iv.detail.get("field", ""))
                existing = db.query(Answer).filter_by(user_id=iv.user_id, key=key).first() if key else None
                if existing:
                    existing.answer, existing.approved = str(resolution["value"]), True
                else:
                    db.add(Answer(user_id=iv.user_id, question=iv.detail.get("field", ""), key=key, answer=str(resolution["value"]),
                                  category=cls["category"], sensitive=cls["sensitive"], approved=True, source="user"))
            resume = True
        elif iv.kind in ("manual_submit", "captcha", "mfa", "identity_verification", "account_required", "off_site", "unknown_answer") and action == "mark_applied":
            if app.stage == "preparing":
                A.transition(db, app, "awaiting_approval", actor="user")
            A.transition(db, app, "applied", actor="user", summary="You submitted this application yourself", override=True)
            for model, id_ in ((Resume, app.resume_id), (CoverLetter, app.cover_letter_id)):
                row = db.get(model, id_) if id_ else None
                if row:
                    row.submitted = True
        app.decisions = d
    audit(db, iv.user_id, "intervention." + iv.status, iv.title, target_type="intervention", target_id=iv.id,
          detail={"kind": iv.kind, "action": action})
    db.commit()
    out = {"resumed": False}
    if resume and app and not db.query(Intervention).filter_by(application_id=app.id, status="pending").count():
        job = db.get(Job, app.job_id)
        run, _, status = queue_application(db, iv.user_id, job, user_started=True, actor="user")
        out = {"resumed": bool(run), "run_id": run.id if run else None, "status": status}
    return out


# ---------------------------------------------------------------- the autonomous cycle


def run_cycle(db: Session, run_id: str):
    from ..analytics import rank_adjustments
    from ..discovery.engine import sync_sources

    run = db.get(AgentRun, run_id)
    if not run or run.status != "queued":
        return
    user_id = run.user_id
    run.status, run.started_at = "running", now()
    db.commit()
    rec = Recorder(db, run)
    settings = R.get_settings_row(db, user_id)
    try:
        R.check_control(db, user_id)
        perms, rules = R.perms_of(settings), R.rules_of(settings)
        prof = db.get(Profile, user_id)
        if not prof or not (prof.data or {}).get("experience") and not (prof.data or {}).get("skills"):
            rec.step("Your professional profile is empty. Add it so jobs can be matched.", kind="decision")
            _finish(db, run, "completed", {"queued": 0, "reason": "no profile"})
            return
        found = {"new": 0}
        if perms.discover_jobs:
            rec.step("Finding new opportunities", progress=0.05)
            found = sync_sources(db, user_id, progress=lambda t: rec.step(t))
            rec.step(f"Discovery finished: {found['new']} new, {found['duplicates']} duplicates merged, {found['suspicious']} flagged suspicious, "
                     f"{found['expired']} expired", {"errors": found["errors"]}, kind="explanation", progress=0.35)
        R.check_control(db, user_id)
        rec.step("Matching and analysing", progress=0.4)
        n = match_pending(db, user_id)
        A.mark_stale(db, user_id)
        db.commit()
        rec.step(f"Scored {n} job(s) against your profile", kind="explanation", progress=0.6)
        applied_job_ids = {a.job_id for a in db.query(Application).filter(Application.user_id == user_id,
                                                                          Application.stage.notin_(["discovered", "shortlisted"]))}
        adj = rank_adjustments(db, user_id)
        cands = []
        for job in (db.query(Job).filter(Job.user_id == user_id, Job.status == "active", Job.dismissed.is_(False), Job.match_score.isnot(None),
                                         Job.match_score >= rules.min_match_score).order_by(Job.match_score.desc()).limit(200)):
            if job.id in applied_job_ids:
                continue
            v = R.evaluate_job(rules, job, prof.preferences or {})
            if v["eligible"]:
                boost = adj["source"].get(job.source, 0) + (2 if job.direct else 0)
                cands.append((job.match_score + boost, job))
        cands.sort(key=lambda x: -x[0])
        remaining = max(0, rules.daily_application_limit - R.applications_today(db, user_id)
                        - db.query(AgentRun).filter(AgentRun.user_id == user_id, AgentRun.kind == "application",
                                                    AgentRun.status.in_(["queued", "running"])).count())
        picked = [j for _, j in cands[:remaining]]
        rec.step(f"{len(cands)} job(s) meet your rules; preparing {len(picked)} (daily limit {rules.daily_application_limit})",
                 {"selected": [{"title": j.title, "company": j.company, "score": j.match_score} for j in picked]}, kind="decision", progress=0.75)
        queued = 0
        for job in picked:
            R.check_control(db, user_id)
            r, _, status = queue_application(db, user_id, job)
            queued += 1 if status == "queued" else 0
        settings.last_cycle_at = now()
        _finish(db, run, "completed", {"new_jobs": found.get("new", 0), "scored": n, "eligible": len(cands), "queued": queued})
        rec.step(f"Cycle complete: {queued} application(s) queued in {settings.mode} mode", kind="explanation", progress=1.0)
    except R.AgentStopped as e:
        db.rollback()
        rec.step(f"Stopped: {e}", kind="decision")
        _finish(db, run, "stopped", error=str(e))
    except Exception as e:
        db.rollback()
        rec.step(f"Unexpected error: {type(e).__name__}", {"error": str(e)[:500]}, kind="error")
        _finish(db, run, "failed", error=f"{type(e).__name__}: {e}")
        raise
