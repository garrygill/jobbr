"""Career intelligence, computed from the user's own discovered-jobs corpus (plus a small curated catalogue
of genuinely free learning resources). Sample sizes are always shown."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from sqlalchemy.orm import Session

from .ai import text as T
from .ai.llm import LLM
from .analytics import _title_bucket
from .models import Job, Profile, now
from .resume.tailor import display_skill

# Free (no-payment-required) learning resources from well-known providers.
COURSES = {
    "python": [("Scientific Computing with Python", "freeCodeCamp", "https://www.freecodecamp.org/learn/scientific-computing-with-python/"),
               ("CS50's Introduction to Programming with Python", "Harvard / edX (free audit)", "https://cs50.harvard.edu/python/")],
    "sql": [("Relational Database", "freeCodeCamp", "https://www.freecodecamp.org/learn/relational-database/"), ("Intro to SQL", "Kaggle Learn", "https://www.kaggle.com/learn/intro-to-sql")],
    "javascript": [("JavaScript Algorithms and Data Structures", "freeCodeCamp", "https://www.freecodecamp.org/learn/javascript-algorithms-and-data-structures-v8/"),
                   ("The Odin Project", "The Odin Project", "https://www.theodinproject.com/")],
    "react": [("React documentation: Learn", "react.dev", "https://react.dev/learn")],
    "machine learning": [("Machine Learning Crash Course", "Google", "https://developers.google.com/machine-learning/crash-course"),
                         ("Intro to Machine Learning", "Kaggle Learn", "https://www.kaggle.com/learn/intro-to-machine-learning")],
    "data analysis": [("Data Analysis with Python", "freeCodeCamp", "https://www.freecodecamp.org/learn/data-analysis-with-python/"), ("Pandas", "Kaggle Learn", "https://www.kaggle.com/learn/pandas")],
    "data visualization": [("Data Visualization", "Kaggle Learn", "https://www.kaggle.com/learn/data-visualization")],
    "aws": [("AWS Skill Builder (free digital training)", "Amazon", "https://skillbuilder.aws/")],
    "azure": [("Microsoft Learn: Azure fundamentals", "Microsoft", "https://learn.microsoft.com/training/azure/")],
    "gcp": [("Google Cloud Skills Boost (free tier labs)", "Google", "https://www.cloudskillsboost.google/")],
    "docker": [("Docker Get Started", "Docker docs", "https://docs.docker.com/get-started/")],
    "kubernetes": [("Kubernetes Basics", "kubernetes.io", "https://kubernetes.io/docs/tutorials/kubernetes-basics/")],
    "git": [("Pro Git (free book)", "git-scm.com", "https://git-scm.com/book")],
    "excel": [("Excel video training", "Microsoft Support", "https://support.microsoft.com/excel")],
    "project management": [("Project management fundamentals", "OpenLearn (Open University)", "https://www.open.edu/openlearn/money-business/project-management-the-start-the-project-journey/content-section-0")],
    "digital marketing": [("Fundamentals of digital marketing", "Google Skillshop / Digital Garage", "https://skillshop.withgoogle.com/")],
    "seo": [("SEO Starter Guide", "Google Search Central", "https://developers.google.com/search/docs/fundamentals/seo-starter-guide")],
    "google analytics": [("Google Analytics courses", "Google Skillshop", "https://skillshop.withgoogle.com/")],
    "cybersecurity": [("Introduction to Cybersecurity", "Cisco Networking Academy", "https://www.netacad.com/courses/introduction-to-cybersecurity")],
    "ux design": [("Learn UX design basics", "freeCodeCamp / Figma resources", "https://www.figma.com/resource-library/design-basics/")],
    "accessibility": [("Learn Accessibility", "web.dev", "https://web.dev/learn/accessibility")],
    "statistics": [("Statistics and probability", "Khan Academy", "https://www.khanacademy.org/math/statistics-probability")],
    "accounting": [("Accounting and financial statements", "Khan Academy", "https://www.khanacademy.org/economics-finance-domain/core-finance/accounting-and-financial-stateme")],
    "communication": [("Effective communication in the workplace", "OpenLearn (Open University)", "https://www.open.edu/openlearn/")],
    "typescript": [("The TypeScript Handbook", "typescriptlang.org", "https://www.typescriptlang.org/docs/handbook/intro.html")],
    "linux": [("Introduction to Linux", "Linux Foundation (free audit)", "https://training.linuxfoundation.org/training/introduction-to-linux/")],
}
CERTS = {
    "aws": ("AWS Certified Cloud Practitioner", "paid exam"), "azure": ("Microsoft Azure Fundamentals (AZ-900)", "paid exam"),
    "gcp": ("Google Cloud Digital Leader", "paid exam"), "project management": ("CAPM / PMP (PMI)", "paid exam"), "scrum": ("Professional Scrum Master I", "paid exam"),
    "cybersecurity": ("CompTIA Security+", "paid exam"), "kubernetes": ("CKA (Linux Foundation)", "paid exam"), "google analytics": ("Google Analytics Certification", "free"),
    "digital marketing": ("Google Digital Marketing & E-commerce", "free to audit"), "salesforce": ("Salesforce Administrator", "paid exam; Trailhead prep is free"),
    "accounting": ("Bookkeeping / QuickBooks Certified User", "paid exam"), "data analysis": ("Google Data Analytics Certificate", "free to audit"),
}


def salary_stats(db: Session, user_id: str, title: str | None = None) -> dict:
    q = db.query(Job).filter(Job.user_id == user_id, Job.salary_max.isnot(None), Job.status.in_(["active", "expired", "duplicate"]))
    by_cur = defaultdict(list)
    bucket = _title_bucket(title) if title else None
    for j in q.all():
        if bucket and _title_bucket(j.title) != bucket:
            continue
        lo, hi = T.annualize(j.salary_min, j.salary_period), T.annualize(j.salary_max, j.salary_period)
        if hi and 10000 <= hi <= 1500000:
            by_cur[j.salary_currency or "?"].append(((lo or hi) + hi) / 2)
    if not by_cur:
        return {"n": 0, "note": "No salary data in your discovered jobs for this title yet."}
    cur, vals = max(by_cur.items(), key=lambda kv: len(kv[1]))
    vals.sort()
    pick = lambda p: round(vals[min(len(vals) - 1, int(p * len(vals)))])  # noqa: E731
    return {"n": len(vals), "currency": cur, "p25": pick(.25), "median": pick(.5), "p75": pick(.75), "enough_data": len(vals) >= 8,
            "note": f"From {len(vals)} posting(s) in your discovered jobs that state a salary" + ("" if len(vals) >= 8 else "; too few to be reliable") + "."}


def career_intel(db: Session, user_id: str, llm: LLM | None = None) -> dict:
    prof = db.get(Profile, user_id)
    profile, prefs = (prof.data or {}) if prof else {}, (prof.preferences or {}) if prof else {}
    ev = set(T.profile_evidence_skills(profile))
    jobs = db.query(Job).filter(Job.user_id == user_id, Job.status.in_(["active", "expired"])).all()
    targets = {_title_bucket(t) for t in prefs.get("desired_titles", [])}
    scored = [j for j in jobs if j.match_score is not None]
    relevant = [j for j in scored if j.match_score >= 55 or _title_bucket(j.title) in targets] or scored
    n = len(relevant)
    demand, recent, older = Counter(), Counter(), Counter()
    cutoff = now() - timedelta(days=21)
    n_recent = n_older = 0
    for j in relevant:
        a = j.analysis or {}
        skills = set(a.get("required_skills", []) + a.get("preferred_skills", []))
        demand.update(skills)
        if (j.posted_at or j.fetched_at) >= cutoff:
            recent.update(skills)
            n_recent += 1
        else:
            older.update(skills)
            n_older += 1
    in_demand = [{"skill": display_skill(s, profile), "key": s, "postings": c, "share": round(c / n, 2), "you_have_it": s in ev} for s, c in demand.most_common(20)] if n else []
    gaps = [d for d in in_demand if not d["you_have_it"] and d["postings"] >= max(2, n * 0.1)][:8]
    emerging = []
    if n_recent >= 8 and n_older >= 8:
        for s, c in recent.items():
            r, o = c / n_recent, older.get(s, 0) / n_older
            if c >= 3 and r >= o * 1.5 and r - o >= 0.08:
                emerging.append({"skill": display_skill(s, profile), "recent_share": round(r, 2), "earlier_share": round(o, 2), "you_have_it": s in ev})
        emerging.sort(key=lambda e: -(e["recent_share"] - e["earlier_share"]))
    titles = defaultdict(list)
    for j in scored:
        titles[_title_bucket(j.title)].append(j)
    past = {_title_bucket(e.get("title", "")) for e in profile.get("experience", [])}
    alternatives = []
    for b, js in titles.items():
        avg = sum(j.match_score for j in js) / len(js)
        if b not in targets and b not in past and avg >= 55 and b != "other":
            alternatives.append({"title": max(Counter(j.title for j in js).items(), key=lambda x: x[1])[0], "postings": len(js), "average_match": round(avg),
                                 "salary": salary_stats(db, user_id, js[0].title)})
    alternatives.sort(key=lambda a: (-a["average_match"], -a["postings"]))
    transferable = Counter()
    for j in scored:
        for t in (j.match or {}).get("transferable", []):
            transferable[(t["your_skill"], t["job_skill"], t["family"])] += 1
    courses = []
    for g in gaps:
        for title, provider, url in COURSES.get(g["key"], [])[:2]:
            courses.append({"skill": g["skill"], "title": title, "provider": provider, "url": url, "cost": "free"})
    certs = [{"skill": display_skill(k, profile), "name": v[0], "cost": v[1], "relevant_because": "appears in postings you match" if k in demand else "common in this field"}
             for k, v in CERTS.items() if k in demand and demand[k] >= max(2, n * 0.08)][:6]
    pathways = _pathways(profile, alternatives, gaps, llm)
    return {
        "sample": {"jobs_analysed": n, "enough_data": n >= 15,
                   "note": (f"Based on {n} posting(s) discovered for you." + ("" if n >= 15 else " This is a small sample; treat everything below as tentative."))},
        "in_demand_skills": in_demand, "qualification_gaps": gaps,
        "emerging_skills": emerging[:8], "emerging_note": ("Compares the last 3 weeks of postings with earlier ones." if emerging else
                                                           "Not enough postings over time to detect trends yet (needs 8+ recent and 8+ earlier)."),
        "alternative_titles": alternatives[:8],
        "transferable_skills": [{"your_skill": display_skill(a, profile), "applies_to": display_skill(b), "family": fam, "postings": c}
                                for (a, b, fam), c in transferable.most_common(10)],
        "courses": courses[:12], "certifications": certs,
        "salary": {"target_titles": [{"title": t, **salary_stats(db, user_id, t)} for t in prefs.get("desired_titles", [])[:5]], "overall": salary_stats(db, user_id)},
        "pathways": pathways,
    }


def _pathways(profile: dict, alternatives: list[dict], gaps: list[dict], llm: LLM | None) -> list[dict]:
    latest = (profile.get("experience") or [{}])[0]
    cur = latest.get("title", "")
    if not cur:
        return []
    out = []
    level = T.seniority(cur)
    ladder = {"intern": "junior", "junior": "mid", "mid": "senior", "senior": "lead", "lead": "executive"}
    nxt = ladder.get(level)
    base = " ".join(w for w in cur.split() if w.lower().strip(".") not in ("senior", "sr", "junior", "jr", "lead", "staff", "principal", "associate"))
    if nxt:
        label = {"mid": base, "senior": f"Senior {base}", "lead": f"Lead {base} / {base} Manager", "executive": f"Head of {base.split()[-1] if base else 'department'}", "junior": f"Junior {base}"}[nxt]
        out.append({"type": "progression", "from": cur, "to": label, "basis": f"Next seniority step from your current {level}-level title.",
                    "close_gaps": [g["skill"] for g in gaps[:3]]})
    for a in alternatives[:3]:
        out.append({"type": "adjacent", "from": cur, "to": a["title"], "basis": f"{a['postings']} discovered posting(s) with an average match of {a['average_match']}/100.",
                    "close_gaps": [g["skill"] for g in gaps[:2]]})
    if llm and llm.available and out:
        note = llm.text("In 2–3 sentences, give realistic, encouraging career-progression advice for someone currently working as “" + cur + "” considering these moves: "
                        + "; ".join(p["to"] for p in out) + ". Skill gaps observed in postings: " + ", ".join(g["skill"] for g in gaps[:5])
                        + ". Do not promise outcomes or salaries.", temperature=0.4, max_tokens=140)
        if note:
            out[0]["advice"] = note
    return out
