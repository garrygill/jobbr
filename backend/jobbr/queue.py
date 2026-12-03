"""Background jobs. Redis list when JOBBR_REDIS_URL is set (separate worker containers keep running with the
browser closed); otherwise an in-process queue so a laptop install needs nothing extra. Either way each task
is a durable `tasks` row."""
from __future__ import annotations

import logging
import queue as pyqueue
import threading
import time
import traceback

from sqlalchemy.orm import Session

from .config import get_settings
from .db import SessionLocal
from .models import AgentRun, Task, User, now

log = logging.getLogger("jobbr.worker")
KEY = "jobbr:tasks"
_local: pyqueue.Queue = pyqueue.Queue()
_redis = None
_threads: list[threading.Thread] = []
_stop = threading.Event()
SYNC = False  # tests set this to run tasks inline


def _r():
    global _redis
    url = get_settings().redis_url
    if not url:
        return None
    if _redis is None:
        import redis

        _redis = redis.Redis.from_url(url, decode_responses=True)
    return _redis


def enqueue(db: Session, kind: str, payload: dict, user_id: str | None = None) -> Task:
    t = Task(kind=kind, payload=payload, user_id=user_id)
    db.add(t)
    db.commit()
    if SYNC:
        run_task(t.id)
        db.expire_all()
        return t
    r = _r()
    if r is not None:
        r.lpush(KEY, t.id)
    else:
        _local.put(t.id)
    return t


def _handlers():
    from .agent import orchestrator as O
    from .discovery.engine import sync_sources
    from .matching import match_pending

    def discovery(db, t):
        res = sync_sources(db, t.user_id, t.payload.get("source_id"))
        res["scored"] = match_pending(db, t.user_id)
        return res

    def rematch(db, t):
        return {"scored": match_pending(db, t.user_id, force=True)}

    def pull_model(db, t):
        from .ai.llm import get_ollama

        last = {}
        for ev in get_ollama().pull(t.payload["model"]):
            if ev.get("error"):
                raise RuntimeError(ev["error"])
            pct = round(100 * ev["completed"] / ev["total"], 1) if ev.get("total") and ev.get("completed") else None
            cur = {"status": ev.get("status", ""), "percent": pct}
            if cur != last:
                t.progress = cur
                db.commit()
                last = cur
        return {"model": t.payload["model"]}

    def mail_sync(db, t):
        from .mail.sync import sync_user

        return sync_user(db, t.user_id)

    return {
        "discovery.sync": discovery,
        "match.all": rematch,
        "agent.cycle": lambda db, t: O.run_cycle(db, t.payload["run_id"]),
        "agent.application": lambda db, t: O.run_application(db, t.payload["run_id"]),
        "model.pull": pull_model,
        "mail.sync": mail_sync,
    }


def run_task(task_id: str):
    db = SessionLocal()
    try:
        t = db.get(Task, task_id)
        if not t or t.status != "queued":
            return
        t.status, t.started_at, t.attempts = "running", now(), t.attempts + 1
        db.commit()
        try:
            res = _handlers()[t.kind](db, t)
            t = db.get(Task, task_id)
            t.status, t.result = "done", res if isinstance(res, dict) else {}
        except Exception as e:
            db.rollback()
            t = db.get(Task, task_id)
            t.status, t.error = "failed", f"{type(e).__name__}: {e}"[:2000]
            log.error("task %s (%s) failed: %s\n%s", task_id, t.kind, e, traceback.format_exc())
        t.finished_at = now()
        db.commit()
    finally:
        db.close()


def recover():
    """After a crash/restart: tasks left 'running' are failed, their agent runs marked, queued ones re-queued."""
    db = SessionLocal()
    try:
        for t in db.query(Task).filter_by(status="running").all():
            t.status, t.error, t.finished_at = "failed", "Interrupted by a restart", now()
        for run in db.query(AgentRun).filter(AgentRun.status == "running").all():
            run.status, run.error, run.finished_at = "failed", "Interrupted by a restart", now()
        db.commit()
        if _r() is None:
            for t in db.query(Task).filter_by(status="queued").order_by(Task.created_at).all():
                _local.put(t.id)
    finally:
        db.close()


def worker_loop():
    r = _r()
    while not _stop.is_set():
        try:
            if r is not None:
                item = r.brpop(KEY, timeout=2)
                tid = item[1] if item else None
            else:
                try:
                    tid = _local.get(timeout=1)
                except pyqueue.Empty:
                    tid = None
            if tid:
                run_task(tid)
        except Exception:
            log.exception("worker loop error")
            time.sleep(2)


def scheduler_tick():
    """Start agent cycles for users whose autonomous schedule is open, and run housekeeping."""
    from .agent import orchestrator as O
    from .agent import rules as R
    from .models import AgentSettings, Integration

    db = SessionLocal()
    try:
        for s in db.query(AgentSettings).filter_by(paused=False, emergency_stop=False).all():
            sched = s.schedule or {}
            if not R.within_schedule(sched):
                continue
            every = max(15, int(sched.get("cycle_minutes", 120)))
            if s.last_cycle_at and (now() - s.last_cycle_at).total_seconds() < every * 60:
                continue
            if db.query(AgentRun).filter(AgentRun.user_id == s.user_id, AgentRun.kind == "cycle", AgentRun.status.in_(["queued", "running"])).count():
                continue
            s.last_cycle_at = now()
            run = O.start_run(db, s.user_id, "cycle", "Scheduled agent cycle")
            enqueue(db, "agent.cycle", {"run_id": run.id}, s.user_id)
            if R.perms_of(s).read_email and db.query(Integration).filter_by(user_id=s.user_id).count():
                enqueue(db, "mail.sync", {}, s.user_id)
        for u in db.query(User).all():
            days = int((u.settings or {}).get("retention_days") or 0)
            if days:
                from .privacy import apply_retention

                apply_retention(db, u.id, days)
    except Exception:
        log.exception("scheduler error")
    finally:
        db.close()


def scheduler_loop():
    while not _stop.wait(get_settings().scheduler_interval_s):
        scheduler_tick()


def start_background(workers: int = 1, scheduler: bool = True):
    _stop.clear()
    recover()
    for i in range(workers):
        th = threading.Thread(target=worker_loop, name=f"jobbr-worker-{i}", daemon=True)
        th.start()
        _threads.append(th)
    if scheduler:
        th = threading.Thread(target=scheduler_loop, name="jobbr-scheduler", daemon=True)
        th.start()
        _threads.append(th)


def stop_background():
    _stop.set()


def main():
    """`python -m jobbr.queue` — standalone worker process (Docker `worker` service)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    from .db import run_migrations

    if get_settings().run_migrations:
        run_migrations()
    log.info("worker started (queue: %s)", "redis" if _r() is not None else "in-process")
    start_background(workers=1, scheduler=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        stop_background()


if __name__ == "__main__":
    main()
