"""Persistence around tailoring, review and rendering. Every version is kept; submitted versions are frozen."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from ..ai import text as T
from ..ai.llm import LLM
from ..config import get_settings
from ..models import CoverLetter, Job, Profile, Resume
from ..security import audit
from . import render, review, tailor


def user_dir(user_id: str, *parts: str) -> Path:
    p = get_settings().files_dir / user_id
    for part in parts:
        p = p / part
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_files(resume: Resume) -> dict:
    d = user_dir(resume.user_id, "resumes")
    pdf, docx = d / f"{resume.id}.pdf", d / f"{resume.id}.docx"
    pdf.write_bytes(render.render_pdf(resume.content))
    docx.write_bytes(render.render_docx(resume.content))
    resume.files = {"pdf": str(pdf), "docx": str(docx)}
    return resume.files


def job_ctx(job: Job, profile: dict) -> dict:
    return {"title": job.title, "company": job.company, "description": job.description,
            "analysis": job.analysis or T.analyze_job_text(job.title, job.description, T.profile_skill_names(profile))}


def _next_version(db: Session, user_id: str, job_id: str | None, kind: str) -> tuple[int, str | None]:
    last = db.query(Resume).filter_by(user_id=user_id, job_id=job_id, kind=kind).order_by(Resume.version.desc()).first()
    return (last.version + 1, last.id) if last else (1, None)


def save_master(db: Session, user_id: str, profile: dict, note: str = "Profile updated") -> Resume:
    v, parent = _next_version(db, user_id, None, "master")
    doc = tailor.build_base_doc(profile)
    r = Resume(user_id=user_id, kind="master", version=v, parent_id=parent, title=f"Master résumé v{v}", content=doc,
               text=tailor.doc_to_text(doc), changes=[note])
    db.add(r)
    db.flush()
    write_files(r)
    return r


def create_tailored(db: Session, user_id: str, job: Job, prof: Profile, llm: LLM, *, ats_profile: str = "generic", max_iterations: int = 3,
                    optimize: bool = True, on_step=None) -> Resume:
    profile = prof.data or {}
    ctx = job_ctx(job, profile)
    if on_step:
        on_step("Tailoring your résumé to the posting")
    doc, changes = tailor.tailor_resume(profile, job.title, job.company, job.description, ctx["analysis"], llm)
    if on_step:
        on_step("Running the simulated ATS and reviewer panel")
    rev = review.run_review(doc, profile, ctx, llm, ats_profile, max_iterations, optimize)
    baseline = review.run_review(tailor.build_base_doc(profile), profile, ctx, llm, ats_profile, 0, False)
    rev["master_baseline"] = {"overall": baseline["before"]["overall"],
                              "agents": [{k: a[k] for k in ("agent", "label", "score")} for a in baseline["before"]["agents"]]}
    v, parent = _next_version(db, user_id, job.id, "tailored")
    final = rev.pop("final_doc")
    r = Resume(user_id=user_id, kind="tailored", job_id=job.id, version=v, parent_id=parent, title=f"{job.title} — {job.company} (v{v})",
               content=final, text=tailor.doc_to_text(final), changes=changes + rev["changes"], review=rev)
    db.add(r)
    db.flush()
    write_files(r)
    audit(db, user_id, "resume.tailored", r.title, actor="agent", target_type="resume", target_id=r.id,
          detail={"score_master": rev["master_baseline"]["overall"], "score_final": rev["after"]["overall"], "iterations": rev["iterations"]})
    return r


def create_cover_letter(db: Session, user_id: str, job: Job, prof: Profile, llm: LLM, research: str = "") -> CoverLetter:
    profile = prof.data or {}
    text, engine = tailor.cover_letter(profile, job.title, job.company, job.description, job_ctx(job, profile)["analysis"], llm, research)
    last = db.query(CoverLetter).filter_by(user_id=user_id, job_id=job.id).order_by(CoverLetter.version.desc()).first()
    cl = CoverLetter(user_id=user_id, job_id=job.id, version=(last.version + 1) if last else 1, title=f"{job.title} — {job.company}",
                     text=text, generated_by=engine)
    db.add(cl)
    db.flush()
    return cl


def cover_letter_pdf(cl: CoverLetter, name: str = "") -> str:
    p = user_dir(cl.user_id, "letters") / f"{cl.id}.pdf"
    p.write_bytes(render.render_letter_pdf(cl.text, name))
    return str(p)
