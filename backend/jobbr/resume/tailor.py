"""Adaptive résumé tailoring that cannot fabricate.

Tailoring may select, reorder, trim and re-word what is already in the master profile. Every re-worded line
passes `fact_check` against the master profile; anything that introduces a number, skill, employer or
credential the profile does not contain is rejected and the user's original wording is kept.
"""
from __future__ import annotations

import re

from ..ai import text as T
from ..ai.embeddings import cosine, embed
from ..ai.lexicon import LEXICON
from ..ai.llm import LLM
from ..security import wrap_untrusted

MAX_SKILLS = 18
_NUM = re.compile(r"\d[\d,.]*\s?(?:%|percent|k\b|m\b|bn\b|x\b|\+)?", re.I)
_DISPLAY = {"aws": "AWS", "gcp": "GCP", "sql": "SQL", "css": "CSS", "html": "HTML", "ci/cd": "CI/CD", "seo": "SEO", "crm": "CRM",
            "erp": "ERP", "qa": "QA", "etl": "ETL", "nlp": "NLP", "postgresql": "PostgreSQL", "mysql": "MySQL", "javascript": "JavaScript",
            "typescript": "TypeScript", "node.js": "Node.js", "next.js": "Next.js", "graphql": "GraphQL", "mongodb": "MongoDB",
            "power bi": "Power BI", "github actions": "GitHub Actions", "php": "PHP", "ios": "iOS", "sap": "SAP", "rest api": "REST APIs",
            "ux design": "UX design", "ui design": "UI design", "pytorch": "PyTorch", "fastapi": "FastAPI", "llm": "LLMs", "ppc": "PPC",
            "a/b testing": "A/B testing", "gaap": "GAAP", "hris": "HRIS", "ehr": "EHR", "osha": "OSHA", "hvac": "HVAC", "sem": "SEM"}


def display_skill(canonical: str, profile: dict | None = None) -> str:
    """Prefer the user's own spelling, then a known display form."""
    if profile:
        for s in profile.get("skills", []):
            if T.canonical_skill(s.get("name", "")) == canonical:
                return s["name"]
    if canonical in _DISPLAY:
        return _DISPLAY[canonical]
    return canonical if any(c.isupper() for c in canonical) else canonical.title() if len(canonical) > 3 else canonical.upper()


def _numbers(text: str) -> set[str]:
    return {re.sub(r"[,\s]", "", m.group(0).lower()).rstrip(".") for m in _NUM.finditer(text or "")}


def _proper_nouns(text: str) -> set[str]:
    out = set()
    for sent in re.split(r"(?<=[.!?;:])\s+|\n", text or ""):
        words = sent.split()
        for w in words[1:]:
            core = w.strip(".,;:()[]\"'’")
            if len(core) > 2 and core[0].isupper() and not core.isupper():
                out.add(core.lower())
    return out


def fact_check(candidate: str, source_text: str, evidence_skills: set[str], allowed_terms: set[str] | None = None) -> list[str]:
    """Violations found in `candidate` relative to the master profile. Empty list = safe."""
    problems = []
    src_nums = _numbers(source_text)
    for n in _numbers(candidate):
        bare = n.rstrip("%+kmx")
        if n not in src_nums and not any(s.rstrip("%+kmx") == bare for s in src_nums):
            problems.append(f"number “{n}” is not in your profile")
    for skill in T.find_skills(candidate, include_weak=False):
        if skill not in evidence_skills:
            problems.append(f"skill “{skill}” is not evidenced in your profile")
    src_lower = source_text.lower()
    allowed = {a.lower() for a in (allowed_terms or set())}
    for pn in _proper_nouns(candidate):
        if pn not in src_lower and pn not in allowed and pn not in LEXICON and T.canonical_skill(pn) not in evidence_skills:
            problems.append(f"name “{pn}” is not in your profile")
    for cred in re.findall(r"\b(certified|certification|licensed|ph\.?d|mba|master'?s|bachelor'?s|degree)\b", candidate, re.I):
        if cred.lower().rstrip("'s") not in src_lower and cred.lower() not in src_lower:
            problems.append(f"credential term “{cred}” is not in your profile")
    return problems


def align_terminology(text: str, job_text: str, evidence: set[str]) -> str:
    """Where the user and the employer name the same skill differently (k8s ↔ Kubernetes), use the employer's term."""
    out = text
    for canon in T.find_skills(text):
        if canon not in LEXICON or canon not in evidence:
            continue
        aliases = LEXICON[canon]["aliases"]
        job_alias = next((m.group(0) for a in aliases for m in [re.search(r"(?<![\w+#])" + re.escape(a) + r"(?![\w+#])", job_text, re.I)] if m), None)
        if not job_alias:
            continue
        for a in aliases:
            if a.lower() == job_alias.lower():
                continue
            out = re.sub(r"(?<![\w+#])" + re.escape(a) + r"(?![\w+#])", job_alias, out, flags=re.I)
    return out


def _bullet_scores(bullets: list[str], job_terms: set[str], job_vec, llm: LLM) -> list[float]:
    if not bullets:
        return []
    vecs, _ = embed(bullets, llm)
    scores = []
    for b, v in zip(bullets, vecs):
        found = set(T.find_skills(b, list(job_terms)))
        kw = len(found & job_terms)
        scores.append(kw * 1.0 + 2.0 * cosine(v, job_vec) + (0.3 if re.search(r"\d", b) else 0))
    return scores


def profile_source(profile: dict) -> str:
    """Everything a generated line may draw on: the profile text plus derived facts (total years)."""
    y = T.profile_years(profile)
    return T.profile_text(profile) + f"\n{y:g} years\n{int(y)}+ years\n{int(y)} years"


def build_base_doc(profile: dict) -> dict:
    """Master profile → résumé document with nothing changed."""
    return {
        "contact": profile.get("contact", {}), "headline": profile.get("headline", ""), "summary": profile.get("summary", ""),
        "skills": [s["name"] for s in profile.get("skills", [])],
        "experience": [{k: e.get(k, "") for k in ("company", "title", "location", "start", "end")} | {"bullets": list(e.get("bullets", []))}
                       for e in profile.get("experience", [])],
        "education": profile.get("education", []), "certifications": profile.get("certifications", []),
        "projects": profile.get("projects", []),
    }


def tailor_resume(profile: dict, job_title: str, job_company: str, job_description: str, analysis: dict, llm: LLM) -> tuple[dict, list[str]]:
    changes: list[str] = []
    source_text = profile_source(profile)
    evidence = T.profile_evidence_skills(profile)
    ev_set = set(evidence)
    required, preferred = analysis.get("required_skills", []), analysis.get("preferred_skills", [])
    mentioned = analysis.get("mentioned_skills", [])
    job_terms = set(required) | set(preferred) | set(mentioned)
    job_vec = embed([f"{job_title}\n{job_description}"], llm)[0][0]
    doc = build_base_doc(profile)

    # --- skills: the user's real skills only, most relevant first
    listed = [T.canonical_skill(s["name"]) for s in profile.get("skills", [])]
    order = ([s for s in required if s in ev_set] + [s for s in preferred if s in ev_set] + [s for s in mentioned if s in ev_set])
    surfaced = [s for s in order if s not in listed]
    rest = [s for s in listed if s not in order]
    final = list(dict.fromkeys(order + rest))[:MAX_SKILLS]
    doc["skills"] = [display_skill(s, profile) for s in final]
    if order:
        changes.append(f"Moved {len([s for s in order if s in listed])} skills the posting asks for to the front of the skills section.")
    if surfaced:
        changes.append("Added skills already evidenced in your experience bullets to the skills section: "
                       + ", ".join(display_skill(s) for s in surfaced[:8]) + ".")
    dropped = [s for s in list(dict.fromkeys(order + rest))[MAX_SKILLS:]]
    if dropped:
        changes.append(f"Left out {len(dropped)} skills that are not relevant to this role.")

    # --- experience: reorder bullets by relevance, trim older/less relevant detail, align terminology
    rewritten = 0
    for idx, (role, src) in enumerate(zip(doc["experience"], profile.get("experience", []))):
        bullets = list(src.get("bullets", []))
        scores = _bullet_scores(bullets, job_terms, job_vec, llm)
        ranked = [b for _, b in sorted(zip(scores, bullets), key=lambda x: -x[0])]
        keep = 6 if idx == 0 else 5 if idx == 1 else 3
        if len(ranked) > keep:
            changes.append(f"{src.get('title', 'Role')} at {src.get('company', '')}: kept the {keep} most relevant of {len(ranked)} bullets.")
        elif ranked != bullets:
            changes.append(f"{src.get('title', 'Role')} at {src.get('company', '')}: reordered bullets so the most relevant come first.")
        ranked = ranked[:keep]
        aligned = []
        for b in ranked:
            nb = align_terminology(b, job_description, ev_set)
            if nb != b and not fact_check(nb, source_text + "\n" + b, ev_set):
                aligned.append(nb)
                rewritten += 1
            else:
                aligned.append(b)
        role["bullets"] = aligned
    if rewritten:
        changes.append(f"Aligned terminology with the posting in {rewritten} bullet(s) (same skills, the employer's wording).")

    # --- optional model rewrite, fact-checked line by line
    if llm.available:
        n = _llm_rewrite(doc, profile, job_title, job_description, analysis, source_text, ev_set, llm)
        if n:
            changes.append(f"Re-worded {n} bullet(s) with {llm.models['reason']} to emphasise relevant work; each passed the factual check.")

    # --- summary
    summary = _summary(profile, doc, job_title, job_company, analysis, source_text, ev_set, llm)
    if summary and summary != doc["summary"]:
        doc["summary"] = summary
        changes.append("Rewrote the summary around this role using only facts from your profile.")

    # --- projects: keep relevant ones
    projs = profile.get("projects", [])
    if projs:
        scored = sorted(projs, key=lambda p: -len(set(T.find_skills(p.get("name", "") + " " + p.get("description", "") + " ".join(p.get("bullets", [])),
                                                                    p.get("skills", []))) & job_terms))
        doc["projects"] = scored[:3]
        if len(projs) > 3:
            changes.append(f"Kept the 3 most relevant of {len(projs)} projects.")
    return doc, changes


def _llm_rewrite(doc, profile, job_title, job_description, analysis, source_text, ev_set, llm: LLM) -> int:
    count = 0
    terms = ", ".join((analysis.get("required_skills", []) + analysis.get("preferred_skills", []))[:15])
    for role in doc["experience"][:3]:
        if not role["bullets"]:
            continue
        schema = {"type": "object", "properties": {"bullets": {"type": "array", "items": {"type": "string"},
                                                               "minItems": len(role["bullets"]), "maxItems": len(role["bullets"])}},
                  "required": ["bullets"]}
        prompt = (
            f"Rewrite each résumé bullet below for an application to the role “{job_title}”. Rules: keep every fact, number, tool and "
            f"outcome exactly; do not add any tool, number, employer or achievement that is not in the bullet; start with a strong past-tense "
            f"verb; at most 30 words; use the employer's terminology only where it describes the same thing. Return the same number of "
            f"bullets in the same order. Employer's key terms: {terms}.\n\nBULLETS:\n" + "\n".join(f"{i + 1}. {b}" for i, b in enumerate(role["bullets"]))
            + "\n\n" + wrap_untrusted("JOB POSTING", job_description, 2500))
        out = llm.json(prompt, schema, temperature=0.3)
        if not out or len(out.get("bullets", [])) != len(role["bullets"]):
            continue
        for i, (old, new) in enumerate(zip(role["bullets"], out["bullets"])):
            new = re.sub(r"^\d+[.)]\s*", "", str(new)).strip()
            if not new or new == old or len(new.split()) > 40 or len(new) < 15:
                continue
            # A rewritten bullet is checked against the bullet it came from, not the whole profile, so facts cannot migrate between roles.
            if fact_check(new, old, set(T.find_skills(old, include_weak=True)) | (ev_set & set(T.find_skills(old, list(ev_set))))):
                continue
            role["bullets"][i] = new
            count += 1
    return count


def _summary(profile, doc, job_title, job_company, analysis, source_text, ev_set, llm: LLM) -> str:
    years = T.profile_years(profile)
    latest = (profile.get("experience") or [{}])[0]
    top = [display_skill(T.canonical_skill(s), profile) for s in doc["skills"][:5]]
    base_title = profile.get("headline") or latest.get("title") or ""
    if llm.available:
        facts = (f"Current/most recent title: {latest.get('title', '')} at {latest.get('company', '')}\nYears of experience: {int(years)}+\n"
                 f"Relevant skills (verified): {', '.join(doc['skills'][:10])}\nExisting summary: {profile.get('summary', '')}\n"
                 f"Top achievements: " + " | ".join((latest.get("bullets") or [])[:3]))
        out = llm.text(
            f"Write a 2–3 sentence professional summary (max 60 words, first person implied, no pronouns) for an application to "
            f"“{job_title}”. Use ONLY the facts below. Do not claim the target job title, do not mention the employer, do not add "
            f"skills, numbers or credentials not listed.\n\nFACTS:\n{facts}", temperature=0.4, max_tokens=160)
        if out:
            out = out.strip().strip('"')
            if not fact_check(out, source_text, ev_set, {job_title}) and len(out.split()) <= 80:
                return out
    if not base_title and not top:
        return profile.get("summary", "")
    parts = []
    if base_title:
        parts.append(f"{base_title} with {int(years)}+ years of experience" if years >= 1 else base_title)
    if top:
        parts.append(("experienced in " if not parts else "in ") + ", ".join(top[:-1]) + (" and " + top[-1] if len(top) > 1 else top[0]))
    lead = " ".join(parts).strip() + "."
    existing = (profile.get("summary") or "").strip()
    first = re.split(r"(?<=[.!?])\s+", existing)[0] if existing else ""
    return (lead + (" " + existing if existing and len(existing.split()) <= 45 else " " + first if first else "")).strip()


def doc_to_text(doc: dict) -> str:
    c = doc.get("contact", {})
    lines = [c.get("name", ""), " | ".join(x for x in (c.get("email"), c.get("phone"), c.get("location"), c.get("linkedin"), c.get("website"), c.get("github")) if x)]
    if doc.get("headline"):
        lines.append(doc["headline"])
    if doc.get("summary"):
        lines += ["", "SUMMARY", doc["summary"]]
    if doc.get("skills"):
        lines += ["", "SKILLS", ", ".join(doc["skills"])]
    if doc.get("experience"):
        lines += ["", "EXPERIENCE"]
        for e in doc["experience"]:
            lines.append(f"{e.get('title', '')} — {e.get('company', '')}" + (f", {e['location']}" if e.get("location") else ""))
            lines.append(f"{fmt_date(e.get('start', ''))} – {fmt_date(e.get('end', '')) or 'Present'}")
            lines += [f"- {b}" for b in e.get("bullets", [])]
    if doc.get("projects"):
        lines += ["", "PROJECTS"]
        for p in doc["projects"]:
            lines.append(p.get("name", ""))
            if p.get("description"):
                lines.append(p["description"])
            lines += [f"- {b}" for b in p.get("bullets", [])]
    if doc.get("education"):
        lines += ["", "EDUCATION"]
        for ed in doc["education"]:
            deg = ", ".join(x for x in (ed.get("degree"), ed.get("field")) if x)
            lines.append(" — ".join(x for x in (deg, ed.get("institution")) if x) + (f" ({ed['end']})" if ed.get("end") else ""))
    if doc.get("certifications"):
        lines += ["", "CERTIFICATIONS"]
        lines += [", ".join(x for x in (c.get("name"), c.get("issuer"), c.get("date")) if x) for c in doc["certifications"]]
    return "\n".join(lines).strip()


_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fmt_date(ym: str) -> str:
    m = re.match(r"(\d{4})-(\d{1,2})", ym or "")
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{_MON[int(m.group(2)) - 1]} {m.group(1)}"
    return (ym or "")[:4]


def cover_letter(profile: dict, job_title: str, company: str, job_description: str, analysis: dict, llm: LLM, research: str = "") -> tuple[str, str]:
    """Returns (text, engine). The fallback is an honest, fact-only letter the user can edit."""
    source_text = profile_source(profile)
    evidence = set(T.profile_evidence_skills(profile))
    matched = [s for s in analysis.get("required_skills", []) + analysis.get("preferred_skills", []) if s in evidence][:5]
    latest = (profile.get("experience") or [{}])[0]
    name = profile.get("contact", {}).get("name", "")
    years = T.profile_years(profile)
    best = sorted((b for e in profile.get("experience", [])[:3] for b in e.get("bullets", [])),
                  key=lambda b: -(len(set(T.find_skills(b)) & set(matched)) + (1 if re.search(r"\d", b) else 0)))[:2]
    if llm.available:
        facts = (f"Candidate: {name}\nMost recent role: {latest.get('title', '')} at {latest.get('company', '')}\nYears of experience: {int(years)}+\n"
                 f"Relevant verified skills: {', '.join(display_skill(s, profile) for s in matched)}\nRelevant achievements:\n- " + "\n- ".join(best))
        out = llm.text(
            f"Write a concise cover letter (180–250 words, 3 short paragraphs, plain professional tone, no clichés) from the candidate "
            f"to {company} for the role “{job_title}”. Use ONLY the candidate facts provided; never invent experience, numbers or "
            f"credentials. Reference one or two concrete things about the role from the posting. Start with “Dear Hiring Team,” and end "
            f"with “Sincerely,” and the candidate's name.\n\nCANDIDATE FACTS:\n{facts}\n\n"
            + wrap_untrusted("JOB POSTING", job_description, 3000) + ("\n" + wrap_untrusted("COMPANY RESEARCH", research, 1200) if research else ""),
            temperature=0.5, max_tokens=500)
        if out:
            problems = fact_check(out, source_text + f"\n{years:g}\n" + job_description + "\n" + research, evidence, {company, job_title, "Dear", "Hiring", "Team", "Sincerely"})
            problems = [p for p in problems if p.startswith(("number", "skill", "credential"))]
            if not problems:
                return out.strip(), llm.models["reason"]
    paras = ["Dear Hiring Team,",
             f"I am writing to apply for the {job_title} position at {company}."
             + (f" I am currently {_a(latest.get('title', ''))} at {latest['company']}" if latest.get("current") and latest.get("company") else
                f" Most recently I worked as {_a(latest.get('title', ''))} at {latest['company']}" if latest.get("company") else "")
             + (f", and bring {int(years)}+ years of professional experience." if years >= 1 and latest.get("company") else "." if latest.get("company") else "")]
    if matched:
        paras.append("The role calls for " + ", ".join(display_skill(s, profile) for s in matched[:-1]) + (" and " if len(matched) > 1 else "")
                     + display_skill(matched[-1], profile) + ", which I have used directly in my work."
                     + (" For example: " + " ".join(b.rstrip(".") + "." for b in best) if best else ""))
    paras.append(f"I would welcome the chance to discuss how my background fits what {company} needs. Thank you for your time and consideration.")
    paras.append(f"Sincerely,\n{name}")
    return "\n\n".join(paras), "template"


def _a(title: str) -> str:
    return (("an " if title[:1].lower() in "aeiou" else "a ") + title) if title else "a professional"
