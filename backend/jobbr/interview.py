"""Interview preparation workspaces and the local mock-interview simulator."""
from __future__ import annotations

import random
import re

from sqlalchemy.orm import Session

from . import screening
from .ai import text as T
from .ai.llm import LLM
from .models import Application, InterviewPrep, Job, MockInterview, Profile
from .resume.tailor import display_skill
from .security import wrap_untrusted

BEHAVIORAL = [
    "Tell me about yourself and what brought you to this role.",
    "Describe a time you faced a difficult problem at work. What did you do?",
    "Tell me about a time you disagreed with a colleague or manager. How did you handle it?",
    "Give an example of a time you had to learn something quickly.",
    "Describe a situation where you had to manage competing priorities.",
    "Tell me about a mistake you made and what you learned from it.",
    "Describe a time you went beyond what was expected.",
    "Tell me about a time you received critical feedback.",
]
LEAD = ["Tell me about a time you led a team through a difficult change.", "How do you develop people who report to you?"]
ASK = [
    "What would success in this role look like in the first 90 days?",
    "What are the biggest challenges the team is facing right now?",
    "How is performance measured for this position?",
    "How does the team collaborate day to day?",
    "What are the next steps in the process, and what is your timeline?",
]
_TECH = {
    "technical": "Walk me through how you have used {s} in a real project. What trade-offs did you face?",
    "domain": "How have you applied {s} in your work? Give a concrete example.",
    "interpersonal": "This role needs strong {s}. Describe a situation that shows it.",
    "language": "How comfortable are you working in {s} professionally?",
}


def generate_prep(db: Session, user_id: str, app: Application | None, llm: LLM, job: Job | None = None) -> InterviewPrep:
    job = job or db.get(Job, app.job_id)
    existing = db.query(InterviewPrep).filter_by(user_id=user_id, job_id=job.id).first()
    if existing:
        return existing
    prof = db.get(Profile, user_id)
    profile, prefs = (prof.data or {}) if prof else {}, (prof.preferences or {}) if prof else {}
    a = job.analysis or T.analyze_job_text(job.title, job.description)
    ev = set(T.profile_evidence_skills(profile))
    req, pref = a.get("required_skills", []), a.get("preferred_skills", [])
    research = screening.research_company(db, job, llm, allow_fetch=True)
    technical = [{"question": _TECH.get(T.skill_category(s), _TECH["technical"]).format(s=display_skill(s, profile)), "skill": s, "you_have_it": s in ev}
                 for s in (req + pref)[:8]]
    gaps = [s for s in req if s not in ev]
    for s in gaps[:3]:
        technical.append({"question": f"Your résumé does not show {display_skill(s)}. How would you get up to speed?", "skill": s, "you_have_it": False})
    role_q = [f"How would you approach this responsibility: “{r[:140]}”?" for r in a.get("responsibilities", [])[:5]]
    if llm.available:
        out = llm.json("Write 5 interview questions a hiring manager would likely ask for this specific role, based on the posting. Questions only.\n"
                       + wrap_untrusted("JOB POSTING", f"{job.title}\n{job.description}", 3500),
                       {"type": "object", "properties": {"questions": {"type": "array", "items": {"type": "string"}, "maxItems": 6}}, "required": ["questions"]})
        if out:
            role_q = [str(q)[:300] for q in out["questions"] if len(str(q)) > 15][:6] + role_q[:2]
    behavioral = BEHAVIORAL[:6] + (LEAD if a.get("seniority") in ("lead", "executive", "senior") else [])
    star = []
    for q in behavioral[1:5]:
        ans, engine = screening.star_answer(profile, q, job, llm)
        if ans:
            star.append({"question": q, "draft": ans, "engine": engine})
    talking = []
    for e in profile.get("experience", [])[:3]:
        for b in e.get("bullets", []):
            hit = set(T.find_skills(b, include_weak=True)) & set(req + pref)
            if hit:
                talking.append({"point": b, "role": f"{e.get('title')} at {e.get('company')}", "relevant_to": [display_skill(s, profile) for s in hit]})
    talking.sort(key=lambda t: -(len(t["relevant_to"]) + (1 if re.search(r"\d", t["point"]) else 0)))
    lo, hi = T.annualize(job.salary_min, job.salary_period), T.annualize(job.salary_max, job.salary_period)
    from .career import salary_stats

    market = salary_stats(db, user_id, job.title)
    neg = {"listed": {"min": lo, "max": hi, "currency": job.salary_currency} if hi else None, "your_minimum": prefs.get("salary_min"),
           "market": market,
           "guidance": [
               "Let the employer name a number first where you can; if asked, give a range anchored on your research rather than your current pay.",
               ("The posting lists a range, so anchor in its upper half and justify it with the requirements you meet." if hi
                else "No salary is listed. Ask for the budgeted range before stating expectations."),
               "Consider the whole package: bonus, equity, benefits, leave, remote flexibility and start date.",
               "Never state a competing offer or current salary that is not true.",
           ]}
    content = {
        "company": {"name": job.company, "research": research, "source": "the job posting" + (" and the employer's public site" if len(research) > 600 else ""),
                    "note": "Gathered from public information and treated as unverified. Check the company's site and recent news before the interview."},
        "role_questions": role_q, "behavioral_questions": behavioral, "technical_questions": technical, "star_responses": star,
        "talking_points": talking[:8], "gaps_to_prepare": [display_skill(s) for s in gaps], "salary": neg,
        "questions_to_ask": ASK + ([f"I saw the role involves {display_skill(req[0])}. How is that used on the team today?"] if req else []),
        "engine": llm.engine_label(),
    }
    prep = InterviewPrep(user_id=user_id, application_id=app.id if app else None, job_id=job.id, title=f"{job.title} — {job.company}", content=content)
    db.add(prep)
    db.flush()
    return prep


def start_mock(db: Session, prep: InterviewPrep, n: int = 6, seed: int | None = None) -> MockInterview:
    c = prep.content
    rnd = random.Random(seed)
    pool = ([{"question": c["behavioral_questions"][0], "kind": "opening"}]
            + [{"question": q, "kind": "role"} for q in rnd.sample(c["role_questions"], min(2, len(c["role_questions"])))]
            + [{"question": q, "kind": "behavioral"} for q in rnd.sample(c["behavioral_questions"][1:], min(2, len(c["behavioral_questions"]) - 1))]
            + [{"question": t["question"], "kind": "technical"} for t in rnd.sample(c["technical_questions"], min(2, len(c["technical_questions"])))])
    m = MockInterview(user_id=prep.user_id, prep_id=prep.id, turns=[{**q, "answer": "", "feedback": None} for q in pool[:n]])
    db.add(m)
    db.commit()
    return m


_FILLERS = re.compile(r"\b(um+|uh+|like|you know|sort of|kind of|basically|actually|literally|i guess|i think maybe)\b", re.I)
_STAR = {
    "situation": r"\b(when|while|at|during|in my (role|time|last)|we (had|were|faced)|there was|the (team|company|client|project) (was|had|needed))\b",
    "task": r"\b(i (was|needed|had) to|my (job|task|goal|responsibility|role) was|responsible for|asked to|the goal was|needed to)\b",
    "action": r"\b(i (built|created|led|designed|wrote|spoke|called|organized|organised|analy[sz]ed|proposed|implemented|decided|set up|worked|trained|fixed|"
              r"negotiated|introduced|developed|started|met|listened|explained|prioriti[sz]ed|escalated|coordinated|reviewed|changed|ran|made))\b",
    "result": r"\b(as a result|result(ed|ing)?|which (led|meant|reduced|increased|improved|saved)|so that|ultimately|in the end|outcome|"
              r"(increased|reduced|improved|saved|cut|grew) .{0,30}\d|we (shipped|delivered|won|achieved|launched)|i learned)\b",
}


def assess_answer(question: str, kind: str, answer: str, prep: InterviewPrep, llm: LLM) -> dict:
    """Structured feedback. The rubric is transparent; a local model adds qualitative notes when available."""
    words = len(answer.split())
    fb: dict = {"words": words, "strengths": [], "improvements": [], "rubric": {}}
    if words < 5:
        return {**fb, "score": 0, "improvements": ["No answer recorded. Try answering out loud, then write down the key points."]}
    length = 100 if 60 <= words <= 260 else 70 if 35 <= words < 60 or 260 < words <= 350 else 40
    fb["rubric"]["length"] = length
    (fb["strengths"] if length == 100 else fb["improvements"]).append(
        "Good length (about one to two minutes spoken)." if length == 100 else
        f"{words} words is short; aim for 60–260 with a concrete example." if words < 60 else f"{words} words runs long; tighten to under two minutes.")
    specific = 100 if re.search(r"\d", answer) else 55
    fb["rubric"]["specificity"] = specific
    (fb["strengths"] if specific == 100 else fb["improvements"]).append(
        "Includes concrete figures." if specific == 100 else "Add a concrete detail or number that is true (scale, time frame, result).")
    fillers = len(_FILLERS.findall(answer))
    fb["rubric"]["clarity"] = max(40, 100 - int(600 * fillers / max(words, 1)))
    if fillers > max(2, words // 40):
        fb["improvements"].append(f"{fillers} filler words; pause instead.")
    if kind in ("behavioral", "opening"):
        found = {k: bool(re.search(p, answer, re.I)) for k, p in _STAR.items()}
        fb["star"] = found
        fb["rubric"]["structure"] = int(100 * sum(found.values()) / 4)
        missing = [k for k, v in found.items() if not v]
        if missing and kind == "behavioral":
            fb["improvements"].append("STAR structure: could not hear the " + ", ".join(missing) + ". End with what happened and what you learned.")
        elif kind == "behavioral":
            fb["strengths"].append("Clear STAR structure: situation, task, action and result are all present.")
    else:
        terms = set(T.find_skills(question, include_weak=True))
        hit = terms & set(T.find_skills(answer, include_weak=True))
        fb["rubric"]["relevance"] = 100 if (not terms or hit) else 50
        if terms and not hit:
            fb["improvements"].append("The answer never names " + ", ".join(sorted(terms)) + ", which the question asked about.")
        if re.search(r"\b(for example|for instance|in my (last|previous|current) (role|job|project)|at [A-Z])", answer):
            fb["strengths"].append("Grounded in a real example.")
        else:
            fb["improvements"].append("Anchor the answer in one real example from your experience.")
    fb["score"] = round(sum(fb["rubric"].values()) / len(fb["rubric"]))
    if llm.available:
        note = llm.text(f"You are an interview coach. Give 2–3 sentences of specific, kind, practical feedback on this answer for the role “{prep.title}”. "
                        f"Do not rewrite the answer and do not invent facts about the candidate.\n\nQUESTION: {question}\n\nANSWER: {answer[:2500]}",
                        temperature=0.4, max_tokens=160)
        if note:
            fb["coach"] = note
            fb["coach_engine"] = llm.models["reason"]
    return fb


def summarize_mock(m: MockInterview) -> dict:
    done = [t for t in m.turns if t.get("feedback")]
    if not done:
        return {}
    scores = [t["feedback"]["score"] for t in done]
    imp: dict[str, int] = {}
    for t in done:
        for i in t["feedback"].get("improvements", []):
            k = i.split(":")[0].split(";")[0][:60]
            imp[k] = imp.get(k, 0) + 1
    return {"answered": len(done), "average": round(sum(scores) / len(scores)), "by_kind": {k: round(sum(t["feedback"]["score"] for t in done if t["kind"] == k)
                                                                                                    / max(1, len([t for t in done if t["kind"] == k]))) for k in {t["kind"] for t in done}},
            "focus_areas": [k for k, _ in sorted(imp.items(), key=lambda x: -x[1])[:3]],
            "note": "Scores come from a transparent rubric (length, specificity, clarity, structure/relevance). They are practice feedback, not a prediction."}
