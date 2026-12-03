"""Simulated ATS / AI-recruiter review loop (LangGraph).

IMPORTANT: these are *simulations* built from publicly documented, generic behaviours of applicant tracking
systems. Jobbr has no access to any vendor's proprietary algorithm and the scores do not predict a specific
employer's decision. The UI repeats this wherever scores are shown.

Six agents: ATS parsing → AI screening → recruiter → hiring manager → factual accuracy, then an optimisation
agent revises the résumé from their feedback. The loop repeats until improvement stalls or the limit is hit.
Optimisation never uses hidden text, keyword stuffing or instructions aimed at employer AI systems.
"""
from __future__ import annotations

import copy
import operator
import re
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from ..ai import text as T
from ..ai.embeddings import cosine, embed
from ..ai.llm import LLM
from . import parser as P
from . import render as R
from .tailor import display_skill, doc_to_text, fact_check, profile_source

# Weights per simulated screening profile. Inspired by publicly documented product capabilities only.
PROFILES = {
    "generic": {"label": "Generic ATS", "basis": "Balanced default.",
                "weights": {"parsing": .2, "screening": .3, "recruiter": .2, "hiring_manager": .2, "factual": .1}},
    "workday": {"label": "Workday-style", "basis": "Structured-field parsing of work history and education; knockout questions handled outside the résumé.",
                "weights": {"parsing": .3, "screening": .25, "recruiter": .15, "hiring_manager": .2, "factual": .1}, "strict_dates": True},
    "greenhouse": {"label": "Greenhouse-style", "basis": "Human-centred review with structured scorecards; the résumé is mainly read by people.",
                   "weights": {"parsing": .15, "screening": .15, "recruiter": .3, "hiring_manager": .3, "factual": .1}},
    "lever": {"label": "Lever-style", "basis": "Recruiter search and human review of parsed résumés.",
              "weights": {"parsing": .15, "screening": .2, "recruiter": .3, "hiring_manager": .25, "factual": .1}},
    "icims": {"label": "iCIMS-style", "basis": "Keyword and required-qualification search across parsed résumés.",
              "weights": {"parsing": .25, "screening": .35, "recruiter": .15, "hiring_manager": .15, "factual": .1}},
    "taleo": {"label": "Taleo-style", "basis": "Older parsers that are sensitive to layout; keyword and prescreening match ranking.",
              "weights": {"parsing": .35, "screening": .35, "recruiter": .1, "hiring_manager": .1, "factual": .1}, "strict_dates": True,
              "literal_keywords": True},
    "smartrecruiters": {"label": "SmartRecruiters-style", "basis": "Automatic match scoring of skills and experience alongside recruiter review.",
                        "weights": {"parsing": .2, "screening": .3, "recruiter": .2, "hiring_manager": .2, "factual": .1}},
    "eightfold": {"label": "Eightfold-style", "basis": "Skills-inference and semantic matching rather than literal keywords.",
                  "weights": {"parsing": .1, "screening": .4, "recruiter": .15, "hiring_manager": .25, "factual": .1}, "semantic_heavy": True},
}
DISCLAIMER = ("Simulated assessment. Jobbr does not have access to any employer's or vendor's screening algorithm; "
              "these scores estimate general résumé quality and relevance, not an actual screening outcome.")
ACTION_VERBS = set("""led managed built designed developed implemented delivered launched created improved increased reduced automated
analyzed analysed coordinated negotiated trained mentored resolved streamlined optimized optimised migrated architected drove owned
established executed generated grew maintained organized organised planned presented produced researched supervised supported tested
wrote achieved administered advised collaborated conducted configured deployed directed facilitated handled identified initiated
integrated monitored operated oversaw performed prepared processed provided spearheaded taught tracked served sold shipped scaled
refactored reviewed secured simplified standardized translated won cut saved boosted closed partnered introduced""".split())


class ReviewState(TypedDict, total=False):
    doc: dict
    best_doc: dict
    best_score: float
    job: dict  # {title, company, description, analysis}
    profile: dict
    profile_key: str
    max_iterations: int
    iteration: int
    feedback: Annotated[list, operator.add]  # per-agent results for the current round (reset by `collect`)
    rounds: list
    changes: list
    stop_reason: str
    _llm: LLM


def _score(parts: list[tuple[float, float]]) -> float:
    w = sum(x[1] for x in parts)
    return round(sum(s * wt for s, wt in parts) / w, 1) if w else 0.0


def _bullets(doc: dict) -> list[str]:
    return [b for e in doc.get("experience", []) for b in e.get("bullets", [])]


# ------------------------------------------------------------------ agents


def ats_parsing_agent(state: ReviewState) -> dict:
    """Renders the real PDF and DOCX, re-extracts their text and checks what a parser would recover."""
    doc, prof = state["doc"], PROFILES[state["profile_key"]]
    issues, checks = [], {}
    pdf_text, _ = P.extract_text(R.render_pdf(doc), "resume.pdf")
    docx_text, _ = P.extract_text(R.render_docx(doc), "resume.docx")
    parsed = P.parse_resume_text(pdf_text)
    c = doc.get("contact", {})
    checks["contact"] = 100.0 * sum(bool(parsed["contact"].get(k)) for k in ("name", "email", "phone") if c.get(k)) / max(1, sum(bool(c.get(k)) for k in ("name", "email", "phone")))
    for k in ("name", "email", "phone"):
        if not c.get(k):
            issues.append(f"Contact {k} is missing from the résumé.")
    secs = P.split_sections(pdf_text)
    expected = [s for s in ("summary", "skills", "experience", "education") if doc.get(s)]
    found = [s for s in expected if s in secs]
    checks["sections"] = 100.0 * len(found) / max(1, len(expected))
    for s in ("experience", "education", "skills"):
        if not doc.get(s):
            issues.append(f"No {s} section. Most parsers expect one.")
    n_exp = len(doc.get("experience", []))
    rec = min(len(parsed["experience"]), n_exp)
    checks["work_history"] = 100.0 * rec / n_exp if n_exp else 0.0
    if n_exp and rec < n_exp:
        issues.append(f"Only {rec} of {n_exp} roles were recovered when the PDF was re-parsed.")
    dated = [e for e in doc.get("experience", []) if re.match(r"\d{4}-\d{2}", e.get("start", ""))]
    chron = 100.0 * len(dated) / n_exp if n_exp else 0.0
    starts = [e["start"] for e in dated]
    if starts != sorted(starts, reverse=True):
        chron -= 25
        issues.append("Roles are not in reverse-chronological order.")
    if len(dated) < n_exp:
        issues.append(f"{n_exp - len(dated)} role(s) lack a month-and-year start date; structured ATS fields need one.")
    gaps = _gaps(dated)
    if gaps:
        issues.append("Gap(s) of more than 6 months between roles: " + ", ".join(gaps[:2]) + ". Not an error; be ready to explain.")
    checks["chronology"] = max(chron, 0.0)
    body = doc_to_text(doc)
    survive = 100.0 * sum(1 for b in _bullets(doc) if T.norm(b)[:40] in T.norm(pdf_text) and T.norm(b)[:40] in T.norm(docx_text)) / max(1, len(_bullets(doc)))
    checks["text_fidelity"] = survive
    fmt = 100.0
    if re.search(r"[^\x00-\x7F–—’“”•é]", body):
        odd = sorted(set(re.findall(r"[^\x00-\x7F–—’“”•éèáíóúñüç]", body)))[:5]
        if odd:
            fmt -= 10
            issues.append("Unusual characters may not parse cleanly: " + " ".join(odd))
    words = len(body.split())
    if words > 1100:
        fmt -= 10
        issues.append(f"Long résumé ({words} words). Some systems truncate or time out on parsing.")
    checks["formatting"] = fmt
    wts = [("contact", 1), ("sections", 1.5), ("work_history", 2), ("chronology", 2 if prof.get("strict_dates") else 1), ("text_fidelity", 1.5), ("formatting", 1)]
    return {"feedback": [{"agent": "parsing", "label": "ATS Parsing Agent", "score": _score([(checks[k], w) for k, w in wts]),
                          "checks": checks, "issues": issues, "basis": "evidence",
                          "method": "Rendered the PDF and DOCX, re-extracted the text and re-parsed it."}]}


def _gaps(dated: list[dict]) -> list[str]:
    out = []
    roles = sorted(dated, key=lambda e: e["start"])
    for a, b in zip(roles, roles[1:]):
        if a.get("end") and re.match(r"\d{4}-\d{2}", a["end"]):
            ay, am = map(int, a["end"].split("-")[:2])
            by, bm = map(int, b["start"].split("-")[:2])
            if (by - ay) * 12 + (bm - am) > 6:
                out.append(f"{a['end']} → {b['start']}")
    return out


def ai_screening_agent(state: ReviewState) -> dict:
    doc, job, prof, llm = state["doc"], state["job"], PROFILES[state["profile_key"]], state["_llm"]
    a = job["analysis"]
    text = doc_to_text(doc)
    user_skills = doc.get("skills", [])
    found = set(T.find_skills(text, user_skills, include_weak=True))
    req, pref = a.get("required_skills", []), a.get("preferred_skills", [])
    req_hit = [s for s in req if s in found]
    pref_hit = [s for s in pref if s in found]
    checks = {"required_qualifications": 100.0 * len(req_hit) / len(req) if req else 100.0,
              "preferred_qualifications": 100.0 * len(pref_hit) / len(pref) if pref else 100.0}
    kws = [k for k in a.get("keywords", [])[:20] if len(k) > 3]
    low = T.norm(text)
    kw_hit = [k for k in kws if k in low]
    checks["keyword_alignment"] = 100.0 * len(kw_hit) / len(kws) if kws else 100.0
    vecs, engine = embed([text, f"{job['title']}\n{job['description']}"], llm)
    sim = cosine(vecs[0], vecs[1])
    lo, hi = (0.05, 0.45) if engine.startswith("hash") else (0.35, 0.8)
    checks["semantic_relevance"] = round(100.0 * max(0.0, min(1.0, (sim - lo) / (hi - lo))), 1)
    section_skills = {T.canonical_skill(s) for s in user_skills}
    in_section = [s for s in req_hit + pref_hit if s in section_skills]
    checks["skills_extraction"] = 100.0 * len(in_section) / max(1, len(req_hit + pref_hit))
    yrs_need = a.get("years_required")
    issues = []
    miss = [s for s in req if s not in found]
    if miss:
        issues.append("Required qualifications not found in the résumé: " + ", ".join(miss[:8]) + ".")
    not_listed = [s for s in req_hit + pref_hit if s not in section_skills]
    if not_listed:
        issues.append("Mentioned in experience but absent from the skills section: " + ", ".join(not_listed[:8]) + ".")
    lost = [k for k in kws if k not in low][:8]
    if lost and prof.get("literal_keywords"):
        issues.append("Employer terms not present verbatim: " + ", ".join(lost) + ".")
    if yrs_need:
        have = T.profile_years({"experience": doc.get("experience", [])})
        checks["experience_years"] = 100.0 if have >= yrs_need else round(100.0 * have / yrs_need, 1)
        if have < yrs_need:
            issues.append(f"Posting asks for {yrs_need}+ years; the résumé's dated roles total {have:g}.")
    sem_w = 3 if prof.get("semantic_heavy") else 1.5
    kw_w = 2.5 if prof.get("literal_keywords") else 1
    parts = [(checks["required_qualifications"], 3), (checks["preferred_qualifications"], .7), (checks["keyword_alignment"], kw_w),
             (checks["semantic_relevance"], sem_w), (checks["skills_extraction"], 1)]
    if "experience_years" in checks:
        parts.append((checks["experience_years"], 1.5))
    return {"feedback": [{"agent": "screening", "label": "AI Recruitment Screening Agent", "score": _score(parts), "checks": checks,
                          "issues": issues, "basis": "estimate", "method": f"Skill/keyword coverage (evidence) and embedding similarity via {engine} (estimate).",
                          "data": {"unlisted_skills": not_listed, "missing_required": miss, "missing_keywords": lost}}]}


def recruiter_agent(state: ReviewState) -> dict:
    """A 6–10 second skim: is the relevant material obvious, concise and concrete?"""
    doc, job, llm = state["doc"], state["job"], state["_llm"]
    a = job["analysis"]
    bullets = _bullets(doc)
    issues, checks = [], {}
    words = len(doc_to_text(doc).split())
    checks["length"] = 100.0 if 250 <= words <= 800 else 80.0 if words <= 1000 else 55.0 if words > 1000 else 60.0
    if words < 250:
        issues.append(f"Thin résumé ({words} words); add detail from real experience to your profile.")
    if words > 800:
        issues.append(f"{words} words; a recruiter skim favours one to two pages.")
    long_b = [b for b in bullets if len(b.split()) > 32]
    checks["bullet_concision"] = 100.0 * (1 - len(long_b) / len(bullets)) if bullets else 50.0
    if long_b:
        issues.append(f"{len(long_b)} bullet(s) exceed 32 words.")
    verbs = [b for b in bullets if b.split() and b.split()[0].lower().strip(",.") in ACTION_VERBS]
    checks["action_verbs"] = 100.0 * len(verbs) / len(bullets) if bullets else 0.0
    if bullets and len(verbs) / len(bullets) < 0.6:
        issues.append("Fewer than 60% of bullets open with a clear action verb.")
    quant = [b for b in bullets if re.search(r"\d", b)]
    checks["measurable_results"] = min(100.0, 100.0 * (len(quant) / len(bullets)) / 0.4) if bullets else 0.0
    if bullets and len(quant) / len(bullets) < 0.25:
        issues.append("Few bullets include measurable results. Only add figures that are true; edit them in your profile.")
    top = T.norm(" ".join([doc.get("headline", ""), doc.get("summary", ""), ", ".join(doc.get("skills", [])[:8])] + (doc.get("experience") or [{}])[0].get("bullets", [])[:2]))
    key = (a.get("required_skills", []) + a.get("preferred_skills", []))[:8]
    top_found = set(T.find_skills(top, doc.get("skills", []), include_weak=True))
    checks["top_third_relevance"] = 100.0 * len([s for s in key if s in top_found]) / len(key) if key else 80.0
    if not doc.get("summary"):
        issues.append("No summary. A two-line summary helps a skim reader place you quickly.")
    notes = None
    if llm.available:
        notes = llm.text("You are an experienced recruiter skimming a résumé for 10 seconds for the role “" + job["title"] + "”. In at most 3 short "
                         "bullet points, say what stands out and what is unclear. Do not invent facts.\n\nRÉSUMÉ:\n" + doc_to_text(doc)[:5000],
                         temperature=0.3, max_tokens=180)
    parts = [(checks["length"], 1), (checks["bullet_concision"], 1), (checks["action_verbs"], 1), (checks["measurable_results"], 1.5), (checks["top_third_relevance"], 2)]
    return {"feedback": [{"agent": "recruiter", "label": "Human Recruiter Simulation Agent", "score": _score(parts), "checks": checks, "issues": issues,
                          "basis": "estimate", "method": "Readability heuristics for a quick skim" + (f" plus notes from {llm.models['reason']}." if notes else "."),
                          "notes": notes, "data": {"long_bullets": long_b}}]}


def hiring_manager_agent(state: ReviewState) -> dict:
    doc, job, llm = state["doc"], state["job"], state["_llm"]
    a = job["analysis"]
    terms = set(a.get("required_skills", []) + a.get("preferred_skills", []) + a.get("mentioned_skills", []))
    issues, checks = [], {}
    exp = doc.get("experience", [])
    recent = [b for e in exp[:2] for b in e.get("bullets", [])]
    rel = [b for b in recent if set(T.find_skills(b, doc.get("skills", []), include_weak=True)) & terms]
    checks["recent_role_relevance"] = min(100.0, 100.0 * (len(rel) / len(recent)) / 0.6) if recent else 0.0
    if recent and len(rel) / len(recent) < 0.4:
        issues.append("Under 40% of bullets in your two most recent roles touch the skills this role needs.")
    resp = a.get("responsibilities", [])[:8]
    if resp and recent:
        vecs, _ = embed(resp + _bullets(doc)[:24], llm)
        rv, bv = vecs[:len(resp)], vecs[len(resp):]
        thr = 0.12 if len(vecs[0]) == 384 and not llm.ollama.status()["running"] else 0.5
        covered = sum(1 for r in rv if max((cosine(r, b) for b in bv), default=0) >= thr)
        checks["responsibility_coverage"] = 100.0 * covered / len(resp)
        if covered < len(resp) / 2:
            issues.append(f"Your bullets speak to about {covered} of the {len(resp)} listed responsibilities.")
    want, have = a.get("seniority", "mid"), T.seniority((exp[0].get("title", "") if exp else ""))
    order = ["intern", "junior", "mid", "senior", "lead", "executive"]
    gap = order.index(want) - order.index(have)
    checks["seniority_alignment"] = 100.0 if gap <= 0 else 75.0 if gap == 1 else 45.0
    if gap >= 2:
        issues.append(f"The role reads as {want}-level; your latest title reads as {have}-level.")
    depth = [b for b in _bullets(doc) if len(b.split()) >= 9]
    checks["depth"] = 100.0 * len(depth) / max(1, len(_bullets(doc)))
    notes = None
    if llm.available:
        notes = llm.text("You are the hiring manager for “" + job["title"] + "”. In at most 3 short bullet points, say which evidence in this résumé is "
                         "most convincing for the role and what you would probe in an interview. Do not invent facts.\n\nRÉSUMÉ:\n" + doc_to_text(doc)[:5000]
                         + "\n\nKEY REQUIREMENTS: " + ", ".join(list(terms)[:15]), temperature=0.3, max_tokens=180)
    parts = [(checks["recent_role_relevance"], 2.5), (checks.get("responsibility_coverage", checks["recent_role_relevance"]), 1.5),
             (checks["seniority_alignment"], 1), (checks["depth"], 0.7)]
    return {"feedback": [{"agent": "hiring_manager", "label": "Hiring Manager Simulation Agent", "score": _score(parts), "checks": checks,
                          "issues": issues, "basis": "estimate", "method": "Relevance of recent work to the role's skills and responsibilities.", "notes": notes}]}


def factual_agent(state: ReviewState) -> dict:
    """Compares every line with the master profile. Anything unverifiable is reported and later reverted."""
    doc, profile = state["doc"], state["profile"]
    src = profile_source(profile)
    ev = set(T.profile_evidence_skills(profile))
    violations = []
    for i, e in enumerate(doc.get("experience", [])):
        orig = next((x for x in profile.get("experience", []) if x.get("company") == e.get("company") and x.get("title") == e.get("title")
                     and x.get("start", "") == e.get("start", "")), None)
        if orig is None:
            violations.append({"where": f"experience[{i}]", "text": f"{e.get('title')} at {e.get('company')}", "problems": ["role, employer or dates differ from your profile"]})
            continue
        if (e.get("end") or "") != (orig.get("end") or ""):
            violations.append({"where": f"experience[{i}].end", "text": e.get("end", ""), "problems": ["end date differs from your profile"]})
        for j, b in enumerate(e.get("bullets", [])):
            p = fact_check(b, src, ev)
            if p:
                violations.append({"where": f"experience[{i}].bullets[{j}]", "text": b, "problems": p})
    if doc.get("summary"):
        p = fact_check(doc["summary"], src, ev, {state["job"]["title"], state["job"].get("company", "")})
        if p:
            violations.append({"where": "summary", "text": doc["summary"], "problems": p})
    bad_sk = [s for s in doc.get("skills", []) if T.canonical_skill(s) not in ev]
    if bad_sk:
        violations.append({"where": "skills", "text": ", ".join(bad_sk), "problems": ["not evidenced in your profile"]})
    for k in ("education", "certifications"):
        if doc.get(k, []) != [x for x in profile.get(k, []) if x in doc.get(k, [])] or any(x not in profile.get(k, []) for x in doc.get(k, [])):
            violations.append({"where": k, "text": "", "problems": [f"{k} entries differ from your profile"]})
    hidden = bool(re.search(r"[​-‏⁠﻿]", doc_to_text(doc)))
    if hidden:
        violations.append({"where": "document", "text": "", "problems": ["invisible characters present"]})
    return {"feedback": [{"agent": "factual", "label": "Factual Accuracy Agent", "score": max(0.0, 100.0 - 25.0 * len(violations)),
                          "checks": {"unverified_statements": len(violations)},
                          "issues": [f"{v['where']}: " + "; ".join(v["problems"]) for v in violations], "basis": "evidence",
                          "method": "Line-by-line comparison with your master profile (numbers, skills, names, credentials, dates).",
                          "data": {"violations": violations}}]}


# ------------------------------------------------------------------ loop control


def collect(state: ReviewState) -> dict:
    fb = {f["agent"]: f for f in state["feedback"][-5:]}
    w = PROFILES[state["profile_key"]]["weights"]
    overall = round(sum(fb[k]["score"] * w[k] for k in w if k in fb) / sum(w[k] for k in w if k in fb), 1)
    it = state.get("iteration", 0)
    rnd = {"iteration": it, "overall": overall, "agents": [fb[k] for k in ("parsing", "screening", "recruiter", "hiring_manager", "factual") if k in fb],
           "doc": copy.deepcopy(state["doc"])}
    rounds = state.get("rounds", []) + [rnd]
    out: dict = {"rounds": rounds}
    clean = fb["factual"]["score"] >= 100
    if clean and overall > state.get("best_score", -1):
        out.update(best_score=overall, best_doc=copy.deepcopy(state["doc"]))
    prev = rounds[-2]["overall"] if len(rounds) > 1 else None
    if it >= state["max_iterations"]:
        out["stop_reason"] = "iteration limit reached"
    elif prev is not None and overall - prev < 1.0 and clean:
        out["stop_reason"] = "no further meaningful improvement"
    return out


def route(state: ReviewState) -> str:
    return "done" if state.get("stop_reason") else "optimize"


def optimization_agent(state: ReviewState) -> dict:
    """Applies the reviewers' feedback using only material from the master profile."""
    doc, profile, job, llm = copy.deepcopy(state["doc"]), state["profile"], state["job"], state["_llm"]
    fb = {f["agent"]: f for f in state["feedback"][-5:]}
    changes: list[str] = []
    ev = T.profile_evidence_skills(profile)
    src = T.profile_text(profile)

    # 1. factual violations are reverted first, unconditionally
    for v in fb["factual"].get("data", {}).get("violations", []):
        m = re.match(r"experience\[(\d+)\]\.bullets\[(\d+)\]", v["where"])
        if m:
            i, j = int(m.group(1)), int(m.group(2))
            orig = _orig_bullet(profile, doc["experience"][i], v["text"])
            if orig:
                doc["experience"][i]["bullets"][j] = orig
                changes.append(f"Reverted a bullet to your original wording ({v['problems'][0]}).")
            else:
                doc["experience"][i]["bullets"].pop(j)
                changes.append(f"Removed an unverifiable bullet ({v['problems'][0]}).")
        elif v["where"] == "summary":
            doc["summary"] = profile.get("summary", "")
            changes.append("Reverted the summary to your profile's wording (unverifiable claim).")
        elif v["where"] == "skills":
            doc["skills"] = [s for s in doc["skills"] if T.canonical_skill(s) in ev]
            changes.append("Removed skills that are not evidenced in your profile.")
        elif v["where"] in ("education", "certifications"):
            doc[v["where"]] = copy.deepcopy(profile.get(v["where"], []))
            changes.append(f"Restored {v['where']} from your profile.")

    # 2. surface real skills the screeners could not find in the skills section
    scr = fb["screening"].get("data", {})
    add = [s for s in scr.get("unlisted_skills", []) if s in ev and T.canonical_skill(s) not in {T.canonical_skill(x) for x in doc["skills"]}]
    if add:
        doc["skills"] = [display_skill(s, profile) for s in add] + doc["skills"]
        changes.append("Listed skills that your experience already demonstrates: " + ", ".join(display_skill(s, profile) for s in add) + ".")

    # 3. bring back relevant bullets that tailoring trimmed, if required skills are evidenced only there
    for s in scr.get("missing_required", []):
        if s not in ev:
            continue
        for role, orig in zip(doc["experience"], _matching_roles(profile, doc)):
            if not orig:
                continue
            cand = next((b for b in orig.get("bullets", []) if s in T.find_skills(b, [s], include_weak=True) and b not in role["bullets"]), None)
            if cand:
                role["bullets"].append(cand)
                changes.append(f"Restored a bullet that evidences “{display_skill(s, profile)}”.")
                break

    # 4. the employer's exact wording in the summary — only for skills the user really has
    a = job["analysis"]
    top = [s for s in a.get("required_skills", []) if s in ev][:4]
    low_sum = T.norm(doc.get("summary", ""))
    missing_top = [s for s in top if s not in T.find_skills(low_sum, [s], include_weak=True)]
    if missing_top and fb["recruiter"]["checks"].get("top_third_relevance", 100) < 75 and doc.get("summary"):
        addition = " Core strengths: " + ", ".join(display_skill(s, profile) for s in missing_top) + "."
        if "Core strengths:" not in doc["summary"]:
            doc["summary"] = doc["summary"].rstrip() + addition
            changes.append("Named your most relevant verified skills in the summary so they are visible in a quick skim.")

    # 5. tighten over-long bullets (model, fact-checked) — otherwise leave the user's wording alone
    long_b = fb["recruiter"].get("data", {}).get("long_bullets", [])
    if long_b and llm.available:
        fixed = 0
        for role in doc["experience"]:
            for j, b in enumerate(role["bullets"]):
                if b in long_b:
                    out = llm.text("Shorten this résumé bullet to at most 28 words. Keep every number, tool and outcome; add nothing.\n\n" + b,
                                   temperature=0.2, max_tokens=90)
                    if out and len(out.split()) < len(b.split()) and not fact_check(out, b, set(T.find_skills(b, include_weak=True))):
                        role["bullets"][j] = out.strip().lstrip("-• ").strip()
                        fixed += 1
        if fixed:
            changes.append(f"Shortened {fixed} long bullet(s) without changing their facts.")

    # 6. keep the most relevant bullets first within each role
    terms = set(a.get("required_skills", []) + a.get("preferred_skills", []))
    for role in doc["experience"]:
        ranked = sorted(role["bullets"], key=lambda b: -(len(set(T.find_skills(b, doc["skills"], include_weak=True)) & terms) + (0.5 if re.search(r"\d", b) else 0)))
        if ranked != role["bullets"]:
            role["bullets"] = ranked
    _ = src
    if not changes:
        return {"doc": doc, "iteration": state.get("iteration", 0) + 1, "stop_reason": "no further meaningful improvement",
                "changes": state.get("changes", [])}
    return {"doc": doc, "iteration": state.get("iteration", 0) + 1, "changes": state.get("changes", []) + changes}


def route_after_opt(state: ReviewState) -> str:
    return "done" if state.get("stop_reason") else "review"


def _matching_roles(profile: dict, doc: dict) -> list[dict | None]:
    return [next((x for x in profile.get("experience", []) if x.get("company") == e.get("company") and x.get("title") == e.get("title")), None)
            for e in doc["experience"]]


def _orig_bullet(profile: dict, role: dict, text: str) -> str | None:
    orig = next((x for x in profile.get("experience", []) if x.get("company") == role.get("company") and x.get("title") == role.get("title")), None)
    if not orig:
        return None
    toks = set(T.tokens(text))
    best = max(orig.get("bullets", []), key=lambda b: len(toks & set(T.tokens(b))), default=None)
    return best if best and best not in role.get("bullets", []) else None


def _fanout(state: ReviewState) -> dict:
    return {}


def build_graph():
    g = StateGraph(ReviewState)
    g.add_node("review", _fanout)
    agents = {"parsing": ats_parsing_agent, "screening": ai_screening_agent, "recruiter": recruiter_agent,
              "hiring_manager": hiring_manager_agent, "factual": factual_agent}
    for name, fn in agents.items():
        g.add_node(name, fn)
        g.add_edge("review", name)
    g.add_node("collect", collect)
    g.add_edge(list(agents), "collect")
    g.add_node("optimize", optimization_agent)
    g.add_edge(START, "review")
    g.add_conditional_edges("collect", route, {"optimize": "optimize", "done": END})
    g.add_conditional_edges("optimize", route_after_opt, {"review": "review", "done": END})
    return g.compile()


_graph = None


def run_review(doc: dict, profile: dict, job: dict, llm: LLM, profile_key: str = "generic", max_iterations: int = 3, optimize: bool = True) -> dict:
    """Returns {"final_doc", "before", "after", "rounds", "changes", "stop_reason", "profile", "disclaimer"}."""
    global _graph
    if _graph is None:
        _graph = build_graph()
    if profile_key not in PROFILES:
        profile_key = "generic"
    state: ReviewState = {"doc": copy.deepcopy(doc), "job": job, "profile": profile, "profile_key": profile_key,
                          "max_iterations": max_iterations if optimize else 0, "iteration": 0, "feedback": [], "rounds": [], "changes": [],
                          "best_score": -1.0, "_llm": llm}
    out = _graph.invoke(state, {"recursion_limit": 60})
    rounds = out["rounds"]
    best = out.get("best_doc") or rounds[0]["doc"]
    best_round = max((r for r in rounds if r["agents"][-1]["score"] >= 100), key=lambda r: r["overall"], default=rounds[0])
    slim = [{k: v for k, v in r.items() if k != "doc"} for r in rounds]
    return {"final_doc": best, "before": slim[0], "after": {k: v for k, v in best_round.items() if k != "doc"}, "rounds": slim,
            "iterations": len(rounds) - 1, "changes": out.get("changes", []), "stop_reason": out.get("stop_reason", ""),
            "profile": {"key": profile_key, **{k: PROFILES[profile_key][k] for k in ("label", "basis")}}, "disclaimer": DISCLAIMER,
            "engine": llm.engine_label()}
