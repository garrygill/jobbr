"""Transparent job ↔ profile compatibility reports.

Every component says whether it is `evidence` (derived from literal facts in the posting and the profile),
an `estimate` (semantic similarity / model judgement) or `unknown` (not enough information — excluded from
the overall score rather than guessed).
"""
from __future__ import annotations

import math
import re

from sqlalchemy.orm import Session

from .ai import text as T
from .ai.embeddings import cosine, embed
from .ai.llm import LLM
from .models import Job, Profile

WEIGHTS = {"skills": 0.40, "experience": 0.25, "education": 0.10, "salary": 0.10, "location": 0.15}

# Skills that transfer to one another. Used for partial, clearly-labelled credit.
_FAMILIES = [
    ("relational databases", ["postgresql", "mysql", "sql server", "oracle database", "sqlite", "sql"]),
    ("cloud platforms", ["aws", "azure", "gcp"]),
    ("frontend frameworks", ["react", "vue", "angular", "svelte", "next.js"]),
    ("backend frameworks", ["django", "flask", "fastapi", "express", "spring", "rails", "laravel", ".net", "node.js"]),
    ("general-purpose programming", ["python", "java", "c#", "go", "ruby", "typescript", "javascript", "kotlin", "php", "scala"]),
    ("BI tools", ["tableau", "power bi", "looker", "data visualization"]),
    ("CRM systems", ["salesforce", "hubspot", "crm"]),
    ("work-tracking tools", ["jira", "asana", "trello", "confluence"]),
    ("customer-facing work", ["customer service", "client relations", "customer success", "account management", "sales", "retail", "hospitality"]),
    ("delivery management", ["project management", "program management", "agile", "scrum", "kanban", "operations management"]),
    ("developing people", ["teaching", "training", "mentoring", "coaching", "facilitation", "training and development", "team leadership", "leadership"]),
    ("container orchestration", ["docker", "kubernetes", "helm"]),
    ("CI/CD tooling", ["jenkins", "github actions", "gitlab ci", "ci/cd"]),
    ("infrastructure automation", ["terraform", "ansible", "cloudformation", "infrastructure as code"]),
    ("ML frameworks", ["pytorch", "tensorflow", "scikit-learn", "machine learning", "deep learning"]),
    ("data processing", ["spark", "hadoop", "airflow", "dbt", "etl", "data pipelines", "pandas"]),
    ("design tools", ["figma", "sketch", "adobe xd", "photoshop", "illustrator"]),
    ("UX practice", ["ux design", "ui design", "user research", "wireframing", "prototyping", "usability testing", "interaction design"]),
    ("accounting systems", ["quickbooks", "sap", "netsuite", "erp", "oracle erp"]),
    ("finance operations", ["accounting", "bookkeeping", "accounts payable", "accounts receivable", "reconciliation", "financial reporting", "payroll"]),
    ("analysis", ["data analysis", "financial analysis", "business analysis", "statistical analysis", "excel", "market research", "research"]),
    ("writing", ["technical writing", "copywriting", "documentation", "report writing", "editing", "content marketing", "grant writing"]),
    ("digital marketing channels", ["seo", "sem", "ppc", "google ads", "meta ads", "email marketing", "social media marketing", "digital marketing"]),
    ("test automation", ["selenium", "playwright", "cypress", "test automation", "jest", "pytest", "qa"]),
    ("message queues", ["kafka", "rabbitmq"]),
    ("monitoring", ["prometheus", "grafana", "datadog", "splunk", "observability"]),
    ("administration", ["office administration", "scheduling", "calendar management", "data entry", "records management", "microsoft office"]),
    ("stakeholder work", ["stakeholder management", "communication", "negotiation", "presentation skills", "cross-functional collaboration", "vendor management"]),
    ("patient-facing care", ["patient care", "nursing", "care coordination", "case management"]),
]
_FAMILY_OF = {s: (name, members) for name, members in _FAMILIES for s in members}


def _item(score, basis, explanation, **details) -> dict:
    return {"score": None if score is None else round(max(0.0, min(100.0, score)), 1), "basis": basis,
            "explanation": explanation, "details": details}


def _title_relevance(job_title: str, titles: list[str]) -> float:
    jt = set(T.tokens(job_title)) - T.STOP - {"senior", "junior", "lead", "staff", "principal", "sr", "jr", "ii", "iii"}
    if not jt:
        return 0.0
    best = 0.0
    for t in titles:
        tt = set(T.tokens(t)) - T.STOP
        if tt:
            best = max(best, len(jt & tt) / len(jt | tt))
    return best


# Words that say how senior or what kind of seat a job is, not what the work is about.
_GENERIC_TITLE = {"analyst", "specialist", "coordinator", "assistant", "associate", "manager", "representative", "rep",
                  "administrator", "officer", "clerk", "lead", "senior", "junior", "sr", "jr", "staff", "principal", "head",
                  "director", "vp", "vice", "president", "intern", "trainee", "team", "leader", "supervisor", "executive",
                  "contract", "month", "months", "year", "temporary", "temp", "term", "part", "full", "time", "remote",
                  "hybrid", "canada", "i", "ii", "iii", "iv", "level", "entry", "global", "partner", "escalations"}
# Titles in the same family describe the same line of work.
_ROLE_FAMILIES = [
    {"billing", "invoicing", "invoice", "receivable", "receivables", "collections", "collection", "credit", "ar", "accounts",
     "revenue", "cash", "payable", "payables", "ap", "accounting", "accountant", "bookkeeper", "bookkeeping", "payment",
     "payments", "reconciliation", "finance", "financial", "order", "fp&a", "payroll", "treasury"},
    {"logistics", "dispatch", "dispatcher", "transportation", "freight", "shipping", "supply", "chain", "fleet", "warehouse"},
    {"administrative", "admin", "office", "receptionist", "reception"},
    {"software", "developer", "engineer", "engineering", "programmer", "frontend", "backend", "devops"},
    {"data", "analytics", "bi", "scientist"},
    {"sales", "business", "development", "account"},
    {"marketing", "brand", "content", "seo"},
    {"recruiter", "recruiting", "talent", "hr", "people"},
    {"project", "program", "pmo"},
    {"nurse", "nursing", "therapist", "therapy", "clinical", "physician", "massage", "pharmacist"},
]
# Below this, a job whose title is in none of the user's lines of work is held under the apply threshold.
OFF_TARGET_CAP = 40.0


def _role_words(title: str) -> set[str]:
    return {t for t in T.tokens(title) if t not in T.STOP and t not in _GENERIC_TITLE and not t.isdigit()}


def role_fit(job_title: str, targets: list[str]) -> tuple[bool, str]:
    """Is this job in the same line of work as one of the target titles? Decided on the words that name the work."""
    jw = _role_words(job_title)
    for t in targets:
        tw = _role_words(t)
        if jw & tw:
            return True, f"shares “{', '.join(sorted(jw & tw))}” with “{t}”"
        for fam in _ROLE_FAMILIES:
            if jw & fam and tw & fam:
                return True, f"same line of work as “{t}”"
    return False, ""


def _haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def score_skills(analysis: dict, evidence: dict[str, str]) -> tuple[dict, dict]:
    required = analysis.get("required_skills", [])
    preferred = analysis.get("preferred_skills", [])
    have = set(evidence)
    matched_req = [s for s in required if s in have]
    matched_pref = [s for s in preferred if s in have]
    missing_req = [s for s in required if s not in have]
    missing_pref = [s for s in preferred if s not in have]
    transferable = []
    for s in missing_req + missing_pref:
        fam = _FAMILY_OF.get(s)
        if fam:
            yours = [m for m in fam[1] if m in have and m != s]
            if yours:
                transferable.append({"job_skill": s, "your_skill": yours[0], "family": fam[0],
                                     "required": s in missing_req, "basis": "estimate"})
    extras = {"matched_required": matched_req, "matched_preferred": matched_pref, "missing_required": missing_req,
              "missing_preferred": missing_pref, "transferable": transferable}
    if not required and not preferred:
        return _item(None, "unknown", "No specific skills could be identified in this posting.", **extras), extras
    transfer_req = {t["job_skill"] for t in transferable if t["required"]}
    if required:
        covered = len(matched_req) + 0.5 * len(transfer_req)
        base = covered / len(required)
        pref_cov = (len(matched_pref) / len(preferred)) if preferred else base
        # Preferred skills can only add to the score; lacking them never pulls a candidate below the required-skill coverage.
        score = 100 * (0.85 * base + 0.15 * max(pref_cov, base if not preferred else 0))
        score = max(score, 100 * base * 0.85)
        expl = f"You show {len(matched_req)} of {len(required)} required skills"
        if transfer_req:
            expl += f", with transferable experience for {len(transfer_req)} more (half credit, estimated)"
        if preferred:
            expl += f"; {len(matched_pref)} of {len(preferred)} preferred skills (bonus only)"
        if not analysis.get("structured", True):
            expl += ". The posting has no clear requirements section, so every skill it mentions was treated as required"
        return _item(score, "evidence", expl + ".", **extras), extras
    score = 60 + 40 * (len(matched_pref) / len(preferred))
    return _item(score, "evidence", f"The posting lists no hard skill requirements; you show {len(matched_pref)} of "
                                    f"{len(preferred)} preferred skills.", **extras), extras


def score_experience(job: Job, analysis: dict, profile: dict, prefs: dict) -> dict:
    years = T.profile_years(profile)
    need = analysis.get("years_required")
    past_titles = [e.get("title", "") for e in profile.get("experience", [])]
    rel = max(_title_relevance(job.title, past_titles), 0.8 * _title_relevance(job.title, prefs.get("desired_titles", [])))
    rel_score = 40 + 60 * min(rel / 0.5, 1.0)
    if need:
        years_score = 100 if years >= need else 100 * years / need
        score = 0.6 * years_score + 0.4 * rel_score
        expl = (f"The posting asks for {need}+ years; your profile shows {years:g} years of experience. "
                f"Title similarity to your background is {'high' if rel >= 0.5 else 'moderate' if rel >= 0.2 else 'low'} (estimated).")
        return _item(score, "evidence", expl, years_required=need, years_have=years, title_relevance=round(rel, 2))
    if not profile.get("experience"):
        return _item(None, "unknown", "Add your work history to assess experience fit.", years_have=0)
    return _item(rel_score, "estimate",
                 f"No years-of-experience requirement stated. Based on title similarity to your {years:g} years of history.",
                 years_required=None, years_have=years, title_relevance=round(rel, 2))


def score_education(analysis: dict, profile: dict) -> dict:
    deg = analysis.get("degree") or {}
    need = deg.get("level", "none")
    have = "none"
    for ed in profile.get("education", []):
        lvl = T.degree_level(f"{ed.get('degree', '')} degree" if ed.get("degree") else "")
        if T.DEGREE_LEVELS[lvl] > T.DEGREE_LEVELS[have]:
            have = lvl
    if need == "none":
        return _item(None, "unknown", "The posting states no education requirement.", required_level=None, your_level=have)
    ok = T.DEGREE_LEVELS[have] >= T.DEGREE_LEVELS[need]
    if ok:
        return _item(100, "evidence", f"Requires a {need} degree; your profile lists a {have} degree.", required_level=need, your_level=have)
    if deg.get("flexible"):
        return _item(75, "evidence", f"Asks for a {need} degree but accepts equivalent experience.", required_level=need, your_level=have)
    if not deg.get("required"):
        return _item(80, "evidence", f"A {need} degree is preferred, not required.", required_level=need, your_level=have)
    return _item(30, "evidence", f"Requires a {need} degree; your profile lists {'no degree' if have == 'none' else 'a ' + have + ' degree'}.",
                 required_level=need, your_level=have)


def score_salary(job: Job, prefs: dict, rule_min: float | None = None) -> dict:
    want = rule_min or prefs.get("salary_min")
    lo, hi = T.annualize(job.salary_min, job.salary_period), T.annualize(job.salary_max, job.salary_period)
    if not hi:
        return _item(None, "unknown", "The posting does not state a salary.", listed=None, desired=want)
    listed = {"min": lo, "max": hi, "currency": job.salary_currency, "period": job.salary_period}
    if not want:
        return _item(None, "unknown", "Set a desired salary to assess compatibility.", listed=listed, desired=None)
    cur = prefs.get("salary_currency") or "USD"
    if job.salary_currency and job.salary_currency != cur:
        return _item(None, "unknown", f"Listed in {job.salary_currency}; your target is in {cur}, so no comparison was made.",
                     listed=listed, desired=want)
    if hi >= want:
        return _item(100 if (lo or hi) >= want else 85, "evidence",
                     f"Listed range reaches {hi:,.0f} against your minimum of {want:,.0f}.", listed=listed, desired=want)
    return _item(max(0, 100 * hi / want - 15), "evidence",
                 f"Listed maximum {hi:,.0f} is below your minimum of {want:,.0f}.", listed=listed, desired=want)


# Where a remote posting must name for a candidate living in the country of the user's salary currency to qualify.
_HOME_REGION = {"CAD": r"canada|north america|americas|\bca\b", "USD": r"united states|\busa?\b|north america|americas",
                "GBP": r"united kingdom|\buk\b|britain|england|scotland|wales|europe|emea", "AUD": r"australia|apac",
                "INR": r"india|apac", "EUR": r"europe|emea|\beu\b"}


def score_location(job: Job, prefs: dict) -> dict:
    modes = set(prefs.get("work_modes") or [])
    locs = [T.norm(x) for x in prefs.get("locations") or [] if x]
    jl = T.norm(job.location)
    loc_hit = any(x and (x in jl or jl in x or x.split(",")[0].strip() in jl) for x in locs) if jl else False
    if job.work_mode == "remote":
        if not modes or "remote" in modes:
            places = re.sub(r"\b(remote|anywhere|hybrid|or|and|only|based|first|friendly|fully|100%?)\b|[^a-z ]", " ", jl).split()
            if not places or loc_hit or re.search(r"worldwide|global|anywhere", jl):
                return _item(100, "evidence", "Remote role, which matches your preferences.", mode="remote")
            home = _HOME_REGION.get((prefs.get("salary_currency") or "").upper(), "")
            if home and re.search(home, jl):
                return _item(100, "evidence", "Remote role open to candidates in your country.", mode="remote")
            if home:
                return _item(20, "evidence", f"Remote only for candidates in “{job.location}”, which does not include where you are.", mode="remote", eligible=False)
            if locs:
                return _item(70, "estimate", f"Remote, but candidates may need to be in “{job.location}”. Check eligibility.", mode="remote")
            return _item(100, "evidence", "Remote role, which matches your preferences.", mode="remote")
        return _item(60, "evidence", "Remote role; you did not list remote among your preferred arrangements.", mode="remote")
    if not locs and not modes:
        return _item(None, "unknown", "Set preferred locations to assess this.", mode=job.work_mode)
    if loc_hit:
        if modes and job.work_mode in ("hybrid", "onsite") and job.work_mode not in modes:
            return _item(65, "evidence", f"In a preferred location, but the role is {job.work_mode} and you prefer {', '.join(sorted(modes))}.", mode=job.work_mode)
        return _item(100, "evidence", f"“{job.location}” matches one of your preferred locations.", mode=job.work_mode)
    if not jl:
        return _item(None, "unknown", "The posting does not state a location.", mode=job.work_mode)
    if modes == {"remote"}:
        return _item(10, "evidence", f"Not advertised as remote (location: {job.location}); you only want remote work.", mode=job.work_mode)
    return _item(25, "evidence", f"“{job.location}” is not among your preferred locations. Commute distance is not estimated "
                                 f"without coordinates.", mode=job.work_mode)


def assess_mandatory(analysis: dict, profile: dict, prefs: dict, education: dict) -> list[dict]:
    out = []
    certs = T.norm(" ".join(c.get("name", "") for c in profile.get("certifications", [])))
    langs = {T.canonical_skill(s.get("name", "")) for s in profile.get("skills", [])}
    for m in analysis.get("mandatory", []):
        kind, status, note = m["kind"], "confirm", "Only you can confirm this."
        if kind == "work_authorization":
            stated = prefs.get("work_authorization")
            note = (f"Your stated status: “{stated}”. Jobbr never answers this for you without an approved answer."
                    if stated else "Add your work authorization to your profile; Jobbr will not guess.")
        elif kind == "license":
            words = [w for w in re.findall(r"[a-z]{3,}", m["text"].lower()) if w not in T.STOP and w not in ("valid", "license", "licence", "current", "active")]
            if certs and any(w in certs for w in words):
                status, note = "likely_met", "A matching licence/certification appears on your profile."
        elif kind == "language":
            lm = re.search(r"in ([A-Za-z]+)", m["text"])
            if lm and lm.group(1).lower() in langs | {"english"}:
                status, note = "likely_met", "Listed on your profile." if lm.group(1).lower() in langs else "Assumed from your profile language."
        out.append({**m, "status": status, "note": note})
    deg = analysis.get("degree") or {}
    if deg.get("required") and education.get("score") is not None and education["score"] < 50:
        out.append({"kind": "education", "text": deg.get("text", ""), "status": "not_met",
                    "note": "The posting marks this degree as required and your profile does not list it."})
    return out


def improvements(analysis: dict, profile: dict, evidence: dict[str, str], extras: dict) -> list[str]:
    tips = []
    listed = {T.canonical_skill(s.get("name", "")) for s in profile.get("skills", [])}
    buried = [s for s in extras["matched_required"] + extras["matched_preferred"] if evidence.get(s) == "experience" and s not in listed]
    if buried:
        tips.append("Your experience mentions " + ", ".join(buried[:6]) + " but your skills section does not. List them so parsers pick them up.")
    body = T.norm(T.profile_text(profile))
    absent = [k for k in analysis.get("keywords", [])[:15] if k not in body and len(k) > 3]
    if absent:
        tips.append("The employer's wording includes: " + ", ".join(absent[:8]) + ". Where these describe work you have actually done, "
                    "the tailored résumé will use the same terms.")
    if not profile.get("summary"):
        tips.append("Add a short professional summary; it is the first thing reviewers read.")
    weak = [e for e in profile.get("experience", []) if e.get("bullets") and not any(re.search(r"\d", b) for b in e["bullets"])]
    if weak:
        tips.append(f"{len(weak)} role(s) have no measurable results. If you have real figures (volumes, time saved, team size), add them to your profile.")
    if extras["missing_required"]:
        tips.append("Not on your profile: " + ", ".join(extras["missing_required"][:8]) + ". Add any you genuinely have; Jobbr will not add them for you.")
    return tips


def build_report(job: Job, profile: dict, prefs: dict, *, semantic: float | None = None, engine: str = "",
                 rule_min_salary: float | None = None) -> dict:
    analysis = job.analysis or T.analyze_job_text(job.title, job.description, T.profile_skill_names(profile))
    evidence = T.profile_evidence_skills(profile)
    skills, extras = score_skills(analysis, evidence)
    comps = {
        "skills": skills,
        "experience": score_experience(job, analysis, profile, prefs),
        "education": score_education(analysis, profile),
        "salary": score_salary(job, prefs, rule_min_salary),
        "location": score_location(job, prefs),
    }
    if comps["skills"]["score"] is None and semantic is not None:
        comps["skills"] = _item(30 + 70 * max(0.0, min(1.0, semantic / 0.7)), "estimate",
                                "No explicit skills found in the posting; estimated from overall semantic similarity to your profile.", **extras)
    avail = {k: v for k, v in comps.items() if v["score"] is not None}
    wsum = sum(WEIGHTS[k] for k in avail)
    overall = sum(WEIGHTS[k] * v["score"] for k, v in avail.items()) / wsum if wsum else None
    sem_note = ""
    if overall is not None and semantic is not None and not engine.startswith("hash"):
        # Model-based semantic similarity nudges the score by at most ±5 points and is labelled as an estimate.
        nudge = max(-5.0, min(5.0, (semantic - 0.55) * 25))
        overall += nudge
        sem_note = f" Semantic similarity ({engine}) adjusted the score by {nudge:+.1f} (estimate)."
    targets = [t for t in prefs.get("desired_titles") or [] if t] or [e.get("title", "") for e in profile.get("experience", [])]
    fits, why_fit = role_fit(job.title, targets) if targets else (True, "")
    if overall is not None and comps["location"]["details"].get("eligible") is False and overall > OFF_TARGET_CAP:
        overall = OFF_TARGET_CAP
        sem_note += f" Held at {OFF_TARGET_CAP:g}: the role is only open to candidates in “{job.location}”."
    if overall is not None and not fits and overall > OFF_TARGET_CAP:
        overall = OFF_TARGET_CAP
        sem_note += (f" Held at {OFF_TARGET_CAP:g}: “{job.title}” is not in the line of work of your target roles "
                     f"({', '.join(targets[:3])}).")
    mandatory = assess_mandatory(analysis, profile, prefs, comps["education"])
    blockers = [m for m in mandatory if m["status"] == "not_met"]
    unknown = [k for k, v in comps.items() if v["score"] is None]
    verdict = "unknown" if overall is None else "strong" if overall >= 80 else "good" if overall >= 65 else "stretch" if overall >= 45 else "weak"
    expl = "Weighted average of " + ", ".join(f"{k} ({WEIGHTS[k] / wsum:.0%})" for k in avail) + "." if avail else "Not enough information to score."
    if unknown:
        expl += " Not scored (no information): " + ", ".join(unknown) + "."
    expl += sem_note
    return {
        "overall": _item(overall, "evidence" if all(v["basis"] == "evidence" for v in avail.values()) and not sem_note else "estimate", expl),
        "verdict": verdict,
        "components": comps,
        "matched_skills": extras["matched_required"] + extras["matched_preferred"],
        "missing_required": extras["missing_required"],
        "missing_preferred": extras["missing_preferred"],
        "transferable": extras["transferable"],
        "mandatory": mandatory,
        "blockers": blockers,
        "improvements": improvements(analysis, profile, evidence, extras),
        "semantic": {"similarity": None if semantic is None else round(semantic, 3), "engine": engine},
        "analysis_method": analysis.get("method", "rules"),
        "role_fit": {"fits": fits, "reason": why_fit, "targets": targets[:5]},
    }


def refine_analysis_with_llm(job: Job, llm: LLM, user_skills: list[str]) -> bool:
    """Let a local model add requirements the rules missed. Every model-proposed item must literally occur in
    the posting, otherwise it is discarded — the model can classify, it cannot invent."""
    from .security import wrap_untrusted

    if (job.analysis or {}).get("method") != "rules" or not llm.available:
        return False
    schema = {"type": "object", "properties": {
        "required_skills": {"type": "array", "items": {"type": "string"}},
        "preferred_skills": {"type": "array", "items": {"type": "string"}},
        "years_required": {"type": ["integer", "null"]}}, "required": ["required_skills", "preferred_skills"]}
    out = llm.json(
        "From the job posting below, list the skills/qualifications that are REQUIRED and those that are only PREFERRED "
        "(nice-to-have). Use short phrases copied from the posting.\n" + wrap_untrusted("JOB POSTING", f"{job.title}\n{job.description}"),
        schema)
    if not out:
        return False
    body = T.norm(job.description)
    a = dict(job.analysis)

    def keep(items):
        res = []
        for s in items or []:
            s = T.norm(str(s))[:60]
            if 1 < len(s) and s in body:
                res.append(T.canonical_skill(s))
        return res

    req, pref = keep(out.get("required_skills")), keep(out.get("preferred_skills"))
    a["required_skills"] = list(dict.fromkeys(a["required_skills"] + [s for s in req if s not in a["preferred_skills"]]))[:30]
    a["preferred_skills"] = list(dict.fromkeys(a["preferred_skills"] + [s for s in pref if s not in a["required_skills"]]))[:30]
    a["method"] = f"rules+{llm.models['reason']}"
    job.analysis = a
    return True


def match_job(db: Session, job: Job, profile_row: Profile, llm: LLM | None = None, rule_min_salary: float | None = None,
              use_llm: bool = False) -> dict:
    llm = llm or LLM.for_user(db, job.user_id)
    profile, prefs = profile_row.data or {}, profile_row.preferences or {}
    if use_llm:
        refine_analysis_with_llm(job, llm, T.profile_skill_names(profile))
    vecs, engine = embed([T.profile_text(profile), f"{job.title}\n{job.description}"], llm)
    profile_row.embedding = vecs[0]
    job.embedding = vecs[1]
    report = build_report(job, profile, prefs, semantic=cosine(vecs[0], vecs[1]), engine=engine, rule_min_salary=rule_min_salary)
    job.match = report
    job.match_score = report["overall"]["score"]
    return report


def match_pending(db: Session, user_id: str, limit: int = 500, force: bool = False) -> int:
    prof = db.get(Profile, user_id)
    if not prof or not prof.data:
        return 0
    llm = LLM.for_user(db, user_id)
    q = db.query(Job).filter(Job.user_id == user_id, Job.status.in_(["active", "suspicious"]))
    if not force:
        q = q.filter(Job.match_score.is_(None))
    jobs = q.limit(limit).all()
    if not jobs:
        return 0
    profile, prefs = prof.data, prof.preferences or {}
    vecs, engine = embed([T.profile_text(profile)] + [f"{j.title}\n{j.description}" for j in jobs], llm)
    prof.embedding = vecs[0]
    for j, v in zip(jobs, vecs[1:]):
        if force or not j.analysis:
            j.analysis = T.analyze_job_text(j.title, j.description, T.profile_skill_names(profile))
        j.embedding = v
        j.match = build_report(j, profile, prefs, semantic=cosine(vecs[0], v), engine=engine)
        j.match_score = j.match["overall"]["score"]
    db.commit()
    return len(jobs)
