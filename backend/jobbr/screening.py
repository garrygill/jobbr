"""Screening-question engine with a persistent, user-approved answer library.

Sensitive eligibility questions (work authorization, sponsorship, criminal history, disability, veteran
status, demographics, legal declarations) are NEVER answered by generation or inference. They are answered
only from an answer the user has explicitly approved for that exact topic; otherwise the agent pauses.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from .ai import text as T
from .ai.embeddings import cosine, embed
from .ai.llm import LLM
from .models import Answer, Job
from .security import wrap_untrusted

# (key, category, sensitive, pattern)
_KEYS = [
    ("sponsorship", "eligibility", True, r"sponsor"),
    ("work_authorization", "eligibility", True, r"(authori[sz]ed|eligible|legally|entitled|right|permit(ted)?) to work|work (authori[sz]ation|permit|visa|status)|citizen|visa status|immigration"),
    ("criminal_history", "eligibility", True, r"criminal|convict|felony|misdemeanou?r|arrest|background check"),
    ("disability", "eeo", True, r"disabilit|accommodation"),
    ("veteran", "eeo", True, r"veteran|military service"),
    ("gender", "eeo", True, r"\bgender\b|\bsex\b|pronoun"),
    ("race_ethnicity", "eeo", True, r"\brace\b|ethnic|hispanic|latino|indigenous|visible minority"),
    ("age", "eeo", True, r"date of birth|\bdob\b|how old|\byour age\b|over (the age of )?(18|21)|at least (18|21)"),
    ("sexual_orientation", "eeo", True, r"sexual orientation|lgbt"),
    ("religion", "eeo", True, r"religio"),
    ("health", "eligibility", True, r"medical condition|drug test|vaccinat|health condition|pregnan"),
    ("security_clearance", "eligibility", True, r"security clearance|clearance level"),
    ("legal_declaration", "legal", True, r"\b(certify|declare|attest|affirm|acknowledge)\b|true and (complete|accurate|correct)|terms (and|&) conditions|privacy (policy|notice)|consent to|i agree|non[- ]?compete|restrictive covenant"),
    ("references_contact", "legal", True, r"(may|can) we contact your (current )?(employer|references)"),
    ("relatives", "legal", True, r"(relative|family member|related to)s? .{0,30}(work|employ)|conflict of interest|previously (worked|been employed|applied)"),
    ("salary_expectation", "compensation", False, r"salary|compensation|pay (expectation|requirement|range)|desired (pay|rate|wage)|expected (pay|rate|ctc)|hourly rate"),
    ("notice_period", "logistics", False, r"notice period|when can you start|start date|available to start|availability to start|earliest start"),
    ("relocation", "logistics", False, r"relocat"),
    ("remote_onsite", "logistics", False, r"(willing|able|comfortable) to (work|commute|come)|work (on[- ]?site|in[- ]office|hybrid)|commut"),
    ("travel", "logistics", False, r"willing(ness)? to travel|travel (up to|required)"),
    ("years_experience", "experience", False, r"(how many )?years of .{0,40}experience|years.{0,20}experience"),
    ("why_company", "motivation", False, r"why .{0,40}(interested|want|like|apply|join|work (at|for|with|here))|what (interests|attracts|excites) you|interest in (this|the|our) (company|role|position|job)"),
    ("why_leaving", "motivation", False, r"why .{0,20}(leav|left|looking for a new|changing)|reason for leaving"),
    ("why_suitable", "motivation", False, r"(why|what makes you) .{0,30}(suitable|good fit|right (person|candidate)|hire you|qualified|stand out)|what can you bring|relevant experience|tell us about yourself|describe your (relevant |professional )?(experience|background)"),
    ("behavioral", "behavioral", False, r"(describe|tell (us|me) about|give (us |me )?an example of|share) (a|an|the) (time|situation|challeng|difficult|conflict|example|project|instance)|challenging .{0,30}situation|difficult (customer|client|colleague|situation)"),
    ("strengths", "motivation", False, r"greatest strength|your strengths"),
    ("weaknesses", "motivation", False, r"weakness|area(s)? for (improvement|development)"),
    ("how_heard", "logistics", False, r"how did you (hear|find|learn)|referred by|referral"),
    ("linkedin", "contact", False, r"linkedin"),
    ("portfolio", "contact", False, r"portfolio|personal (website|site)|github|website"),
    ("languages", "experience", False, r"(what |which )?languages? (do you|are you|spoken)"),
]
_COMPILED = [(k, c, s, re.compile(p, re.I)) for k, c, s, p in _KEYS]
SENSITIVE_KEYS = {k for k, _, s, _ in _KEYS if s}
STANDARD_QUESTIONS = [
    ("work_authorization", "Are you legally authorized to work in the country where the job is located?"),
    ("sponsorship", "Will you now or in the future require visa sponsorship?"),
    ("salary_expectation", "What are your salary expectations?"),
    ("notice_period", "When can you start / what is your notice period?"),
    ("relocation", "Are you willing to relocate?"),
    ("why_leaving", "Why are you leaving your current position?"),
    ("how_heard", "How did you hear about this position?"),
    ("gender", "Gender (voluntary self-identification)"),
    ("race_ethnicity", "Race / ethnicity (voluntary self-identification)"),
    ("veteran", "Veteran status (voluntary self-identification)"),
    ("disability", "Disability status (voluntary self-identification)"),
    ("criminal_history", "Have you ever been convicted of a criminal offence?"),
]


def classify_question(question: str) -> dict:
    q = question or ""
    for key, cat, sens, pat in _COMPILED:
        if pat.search(q):
            return {"key": key, "category": cat, "sensitive": sens}
    return {"key": "", "category": "general", "sensitive": False}


def _match_option(answer: str, options: list[str]) -> str | None:
    if not options:
        return answer
    a = T.norm(answer)
    opts = {T.norm(o): o for o in options if o and not re.match(r"^(select|choose|please select|--)", o.strip(), re.I)}
    if a in opts:
        return opts[a]
    yn = "yes" if re.match(r"^(yes|y|true|i am|i do|i have)\b", a) else "no" if re.match(r"^(no|n|false|i am not|i do not|i don't)\b", a) else None
    if yn:
        for k, o in opts.items():
            if k == yn or k.startswith(yn + " ") or k.startswith(yn + ","):
                return o
    for k, o in opts.items():
        if a and (a in k or k in a) and len(k) > 2:
            return o
    return None


def find_library_answer(db: Session, user_id: str, question: str, key: str, llm: LLM, sensitive: bool) -> Answer | None:
    q = db.query(Answer).filter_by(user_id=user_id, approved=True)
    if key:
        hit = q.filter_by(key=key).order_by(Answer.updated_at.desc()).first()
        if hit and hit.answer.strip():
            return hit
    if sensitive:
        return None  # sensitive topics match by exact topic key only, never by fuzzy similarity
    cands = [a for a in q.filter_by(sensitive=False).all() if a.answer.strip()]
    if not cands:
        return None
    nq = T.norm(question)
    for a in cands:
        if T.norm(a.question) == nq:
            return a
    vecs, engine = embed([question] + [a.question for a in cands], llm)
    thr = 0.55 if engine.startswith("hash") else 0.86
    best = max(zip(cands, vecs[1:]), key=lambda x: cosine(vecs[0], x[1]))
    return best[0] if cosine(vecs[0], best[1]) >= thr else None


def star_answer(profile: dict, question: str, job: Job | None, llm: LLM) -> tuple[str, str]:
    """Behavioural answer built from a real achievement in the profile."""
    terms = set((job.analysis or {}).get("required_skills", [])) if job else set()
    qskills = set(T.find_skills(question, include_weak=True))
    cands = [(e, b) for e in profile.get("experience", []) for b in e.get("bullets", [])]
    if not cands:
        return "", "none"
    qt = set(T.tokens(question)) - T.STOP
    e, b = max(cands, key=lambda x: (len(set(T.tokens(x[1])) & qt) * 2 + len(set(T.find_skills(x[1], include_weak=True)) & (terms | qskills))
                                     + (1 if re.search(r"\d", x[1]) else 0)))
    if llm.available:
        out = llm.text(
            f"Answer this application question in the first person using the STAR method (Situation, Task, Action, Result) in 90–140 words. "
            f"Base it ONLY on the achievement below; do not add numbers, tools, people or outcomes that are not stated. If the achievement does "
            f"not include a result, describe the result qualitatively without figures.\n\nQUESTION: {question}\n\nROLE: {e.get('title')} at "
            f"{e.get('company')}\nACHIEVEMENT: {b}", temperature=0.4, max_tokens=260)
        if out:
            from .resume.tailor import fact_check, profile_source

            if not [p for p in fact_check(out, profile_source(profile), set(T.profile_evidence_skills(profile)), {"Situation", "Task", "Action", "Result"})
                    if p.startswith(("number", "skill", "credential"))]:
                return out.strip(), llm.models["reason"]
    verb = b.split()[0] if b.split() else ""
    action = b[0].lower() + b[1:] if verb.lower().rstrip(",") in __import__("jobbr.resume.review", fromlist=["ACTION_VERBS"]).ACTION_VERBS else b
    return (f"Situation: In my role as {e.get('title', 'a team member')} at {e.get('company', 'my employer')}, I faced a situation directly relevant to this question. "
            f"Task: I was responsible for the outcome. Action and result: I {action.rstrip('.')}. "
            f"[Draft from your profile — add the specific context and what you learned before submitting.]"), "template"


def research_company(db: Session, job: Job, llm: LLM, allow_fetch: bool = True) -> str:
    """Public information about the employer, gathered from the posting itself and (if permitted) its public
    careers page. Treated as untrusted data."""
    cached = (job.flags or {}).get("research")
    if cached:
        return cached
    about = []
    for para in job.description.split("\n"):
        if re.search(r"\b(we are|we're|we build|our mission|our team|about us|founded|customers|we help|our product|we make|is a |builds? )", para, re.I) and 40 < len(para) < 600:
            about.append(para.strip())
        if len(about) >= 3:
            break
    notes = " ".join(about)
    if allow_fetch and job.url and job.source != "mock":
        from urllib.parse import urlparse

        from .discovery.sources import http
        from .security import is_public_http_url, sanitize_untrusted

        root = f"{urlparse(job.url).scheme}://{urlparse(job.url).netloc}"
        if job.direct and is_public_http_url(root) and not re.search(r"greenhouse|lever\.co|ashbyhq|smartrecruiters|workable|myworkdayjobs|bamboohr|recruitee", root):
            try:
                txt, _ = sanitize_untrusted(http("GET", root, headers={"Accept": "text/html"}).text, 4000)
                notes += "\n" + txt[:1500]
            except Exception:
                pass
    job.flags = {**(job.flags or {}), "research": notes[:3000]}
    return notes[:3000]


def answer_question(db: Session, user_id: str, question: str, *, job: Job | None, profile: dict, prefs: dict, llm: LLM,
                    options: list[str] | None = None, allow_generate: bool = True) -> dict:
    """Returns {question, key, category, sensitive, answer, source, needs_human, reason}."""
    cls = classify_question(question)
    base = {"question": question.strip()[:1000], **cls, "answer": "", "source": "none", "needs_human": False, "reason": ""}
    lib = find_library_answer(db, user_id, question, cls["key"], llm, cls["sensitive"])
    if lib:
        val = _match_option(lib.answer, options or [])
        if val is not None:
            return {**base, "answer": val, "source": "library"}
        return {**base, "needs_human": True, "reason": "Your approved answer does not match any of the offered choices."}
    if cls["sensitive"]:
        return {**base, "needs_human": True,
                "reason": "Sensitive eligibility or legal question. Jobbr only uses an answer you have approved for this topic."}
    key, answer, source = cls["key"], "", "none"
    contact = profile.get("contact", {})
    latest = (profile.get("experience") or [{}])[0]
    if key == "years_experience":
        answer, source = str(int(T.profile_years(profile))), "profile"
    elif key == "salary_expectation" and prefs.get("salary_min"):
        answer, source = f"{int(prefs['salary_min'])}", "profile"
    elif key == "linkedin" and contact.get("linkedin"):
        answer, source = contact["linkedin"], "profile"
    elif key == "portfolio" and (contact.get("website") or contact.get("github")):
        answer, source = contact.get("website") or contact.get("github"), "profile"
    elif key == "languages":
        langs = [s["name"] for s in profile.get("skills", []) if s.get("category") == "language"]
        if langs:
            answer, source = ", ".join(langs), "profile"
    elif key == "behavioral" and allow_generate:
        answer, source = star_answer(profile, question, job, llm)
    elif key in ("why_company", "why_suitable", "strengths", "") and allow_generate and job is not None and not options:
        answer, source = _motivation(db, key, question, job, profile, llm)
    if not answer:
        return {**base, "needs_human": True, "reason": "No approved answer in your library and nothing on your profile answers this accurately."}
    val = _match_option(answer, options or [])
    if val is None:
        return {**base, "needs_human": True, "reason": "Could not map your information onto the offered choices."}
    _ = latest
    return {**base, "answer": val, "source": source if source in ("profile", "library") else "generated", "engine": source}


def _motivation(db, key, question, job: Job, profile, llm: LLM) -> tuple[str, str]:
    research = research_company(db, job, llm, allow_fetch=False)
    ev = set(T.profile_evidence_skills(profile))
    a = job.analysis or {}
    matched = [s for s in a.get("required_skills", []) + a.get("preferred_skills", []) if s in ev][:4]
    latest = (profile.get("experience") or [{}])[0]
    if llm.available:
        from .resume.tailor import fact_check, profile_source

        out = llm.text(
            f"Answer this job-application question for the candidate in the first person, 60–110 words, specific and sincere, no clichés. Use "
            f"ONLY the candidate facts and the employer information provided. Never invent experience, numbers or credentials.\n\nQUESTION: "
            f"{question}\n\nROLE: {job.title} at {job.company}\nCANDIDATE FACTS: most recent role {latest.get('title', '')} at "
            f"{latest.get('company', '')}; {int(T.profile_years(profile))}+ years of experience; relevant skills: {', '.join(matched)}; achievements: "
            + " | ".join((latest.get("bullets") or [])[:3]) + "\n" + wrap_untrusted("EMPLOYER INFORMATION", research or job.description[:1200], 1500),
            temperature=0.5, max_tokens=220)
        if out and not [p for p in fact_check(out, profile_source(profile) + "\n" + job.description + "\n" + research, ev, {job.company, job.title})
                        if p.startswith(("number", "skill", "credential"))]:
            return out.strip(), llm.models["reason"]
    from .resume.tailor import display_skill

    skills = ", ".join(display_skill(s, profile) for s in matched)
    hook = re.split(r"(?<=[.!?])\s+", research)[0] if research else ""
    if key == "why_company" or (not key and re.search(r"why|interest", question, re.I)):
        txt = f"I am interested in the {job.title} role at {job.company}"
        txt += f" because the work described matches what I do well: {skills}." if skills else " because the responsibilities described match my background."
        if hook and len(hook) < 240:
            txt += f" The posting notes that {hook[0].lower() + hook[1:].rstrip('.')}, which is the kind of work I want to contribute to."
        if latest.get("title"):
            txt += f" My experience as {latest['title']}" + (f" at {latest['company']}" if latest.get("company") else "") + " has prepared me for it."
        return txt, "template"
    if key in ("why_suitable", "strengths"):
        best = next((b for b in latest.get("bullets", []) if re.search(r"\d", b)), (latest.get("bullets") or [""])[0])
        txt = f"I bring {int(T.profile_years(profile))}+ years of experience" if T.profile_years(profile) >= 1 else "I bring hands-on experience"
        txt += f", most recently as {latest.get('title', '')}" + (f" at {latest['company']}" if latest.get("company") else "") + "." if latest.get("title") else "."
        if skills:
            txt += f" The role asks for {skills}, which I have used directly."
        if best:
            txt += f" For example, I {best[0].lower() + best[1:].rstrip('.')}."
        return txt, "template"
    return "", "none"


def save_draft_answers(db: Session, user_id: str, answers: list[dict]):
    """Generated answers enter the library as unapproved drafts for the user to review."""
    for a in answers:
        if a.get("source") != "generated" or not a.get("answer"):
            continue
        if a.get("category") in ("motivation", "behavioral"):
            continue  # company-specific; kept on the application rather than reused
        if not db.query(Answer).filter_by(user_id=user_id, question=a["question"]).first():
            db.add(Answer(user_id=user_id, question=a["question"], key=a.get("key", ""), answer=a["answer"], category=a.get("category", "general"),
                          sensitive=False, approved=False, source="ai_draft"))
