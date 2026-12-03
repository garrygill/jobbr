"""AI résumé builder and enhancer.

Builder: turns rough notes about a role into clean résumé bullets, and assembles a master résumé.
Enhancer: reviews the master profile line by line and proposes improvements the user accepts or rejects.

Neither invents facts. Model rewrites are fact-checked against the user's own words; where a line would be
stronger with a number or outcome, the enhancer *asks the user* for it instead of making one up.
"""
from __future__ import annotations

import re

from ..ai import text as T
from ..ai.llm import LLM
from .review import ACTION_VERBS
from .tailor import fact_check

_WEAK_OPENERS = [
    (r"^(i\s+)?(was |am )?responsible for\s+", "Say what you did, not what you were responsible for."),
    (r"^(my )?(duties|responsibilities|tasks) (included|include|were|are)\s*:?\s*", "Lead with the action rather than “duties included”."),
    (r"^(i\s+)?(helped|assisted)( to| with| in)?\s+", "“Helped” hides your contribution. Name what you did."),
    (r"^(i\s+)?worked (on|with)\s+", "“Worked on” is vague. Use a specific verb."),
    (r"^(i\s+)?(was |am )?(involved|participated) in\s+", "“Involved in” is vague. Use a specific verb."),
    (r"^(i\s+)?(was )?tasked with\s+", "Lead with the action."),
]
_GERUND_TO_PAST = {"managing": "Managed", "leading": "Led", "developing": "Developed", "building": "Built", "designing": "Designed",
                   "creating": "Created", "maintaining": "Maintained", "supporting": "Supported", "handling": "Handled", "training": "Trained",
                   "coordinating": "Coordinated", "analyzing": "Analyzed", "analysing": "Analysed", "writing": "Wrote", "testing": "Tested",
                   "implementing": "Implemented", "planning": "Planned", "organizing": "Organized", "organising": "Organised",
                   "preparing": "Prepared", "processing": "Processed", "monitoring": "Monitored", "running": "Ran", "serving": "Served",
                   "selling": "Sold", "teaching": "Taught", "delivering": "Delivered", "reviewing": "Reviewed", "resolving": "Resolved",
                   "answering": "Answered", "scheduling": "Scheduled", "tracking": "Tracked", "overseeing": "Oversaw", "ensuring": "Ensured",
                   "providing": "Provided", "conducting": "Conducted", "performing": "Performed", "operating": "Operated",
                   "supervising": "Supervised", "negotiating": "Negotiated", "researching": "Researched", "presenting": "Presented"}
_FILLER = re.compile(r"\b(various|several different|a variety of|etc\.?|and so on|in order to|successfully|effectively|really|very)\b", re.I)


def _rule_rewrite(bullet: str) -> tuple[str, list[str]]:
    """Safe, deterministic clean-ups that cannot change meaning or add facts."""
    out, reasons = bullet.strip(), []
    for pat, why in _WEAK_OPENERS:
        m = re.match(pat, out, re.I)
        if m:
            rest = out[m.end():]
            first = rest.split()[0].lower().strip(",") if rest.split() else ""
            if first in _GERUND_TO_PAST:
                out = _GERUND_TO_PAST[first] + rest[len(first):]
                reasons.append(why)
            elif first in ACTION_VERBS:
                out = rest[0].upper() + rest[1:]
                reasons.append(why)
            elif re.match(r"(was|were|am|is)?\s*responsible for\b", m.group(0).strip(), re.I) and rest:
                out = "Owned " + rest  # same claim, active voice; no new facts
                reasons.append(why)
            break
    first = out.split()[0].lower().strip(",") if out.split() else ""
    if first in _GERUND_TO_PAST:
        out = _GERUND_TO_PAST[first] + out[len(out.split()[0]):]
        reasons.append("Past-tense action verbs read stronger than “-ing” forms.")
    if re.match(r"^i\s+", out, re.I):
        out = re.sub(r"^i\s+", "", out, flags=re.I)
        out = out[0].upper() + out[1:]
        reasons.append("Résumé bullets drop the pronoun “I”.")
    cleaned = re.sub(r"\s{2,}", " ", _FILLER.sub("", out)).replace(" ,", ",").replace(" .", ".").strip()
    if cleaned != out and len(cleaned) > 15:
        out = cleaned
        reasons.append("Removed filler words.")
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out, reasons


def _questions(bullet: str) -> list[str]:
    """What the user could add — asked, never assumed."""
    qs = []
    if not re.search(r"\d", bullet):
        qs.append("Is there a real number you can add (how many, how often, how much, team size, time saved)?")
    if not re.search(r"\b(result|increas|reduc|improv|sav|grew|cut|achiev|deliver|led to|enabl|so that|which)\w*", bullet, re.I):
        qs.append("What was the outcome or benefit of this work?")
    if len(bullet.split()) < 7:
        qs.append("This is very short. What tools, scope or context would make it concrete?")
    return qs


def enhance_profile(profile: dict, llm: LLM, target_title: str = "") -> dict:
    """Returns {"suggestions": [...], "summary": {...}, "skills": [...], "structure": [...], "engine"}.
    Each suggestion: {id, path, role, original, suggestion, reasons, questions, source}."""
    suggestions = []
    ev = set(T.profile_evidence_skills(profile))
    for i, e in enumerate(profile.get("experience", [])):
        bullets = e.get("bullets", [])
        llm_out: list[str] = []
        if llm.available and bullets:
            schema = {"type": "object", "properties": {"bullets": {"type": "array", "items": {"type": "string"}, "minItems": len(bullets), "maxItems": len(bullets)}},
                      "required": ["bullets"]}
            res = llm.json(
                "Improve each résumé bullet: start with a strong past-tense action verb, be specific and concise (max 28 words), keep every "
                "fact, number and tool exactly, and add NOTHING that is not already stated (no new numbers, tools, outcomes or scope). If a "
                "bullet is already good, return it unchanged. Same count and order."
                + (f" The candidate is targeting roles like “{target_title}”." if target_title else "")
                + f"\n\nROLE: {e.get('title', '')} at {e.get('company', '')}\nBULLETS:\n" + "\n".join(f"{k + 1}. {b}" for k, b in enumerate(bullets)),
                schema, temperature=0.3)
            if res and len(res.get("bullets", [])) == len(bullets):
                llm_out = [re.sub(r"^\d+[.)]\s*", "", str(x)).strip() for x in res["bullets"]]
        for j, b in enumerate(bullets):
            rule, reasons = _rule_rewrite(b)
            sug, source = rule, "rules"
            if llm_out and llm_out[j] and llm_out[j] != b and not fact_check(llm_out[j], b, set(T.find_skills(b, include_weak=True))) and len(llm_out[j].split()) <= 36:
                sug, source = llm_out[j], llm.models["reason"]
                reasons = reasons or ["Tightened wording and led with a stronger verb; all facts unchanged."]
            qs = _questions(sug)
            if sug == b and not qs:
                continue
            suggestions.append({"id": f"e{i}b{j}", "path": {"experience": i, "bullet": j}, "role": f"{e.get('title', '')} — {e.get('company', '')}",
                                "original": b, "suggestion": sug if sug != b else "", "reasons": reasons, "questions": qs, "source": source})
    # --- summary
    summary = {"original": profile.get("summary", ""), "suggestion": "", "reasons": [], "source": "rules"}
    latest = (profile.get("experience") or [{}])[0]
    years = T.profile_years(profile)
    top = [s["name"] for s in profile.get("skills", [])[:5]]
    if llm.available and (latest.get("title") or top):
        facts = (f"Title: {profile.get('headline') or latest.get('title', '')}\nYears: {int(years)}+\nSkills: {', '.join(s['name'] for s in profile.get('skills', [])[:10])}\n"
                 f"Recent achievements: " + " | ".join((latest.get('bullets') or [])[:3]) + f"\nCurrent summary: {profile.get('summary', '')}")
        out = llm.text("Write a 2–3 sentence professional résumé summary (max 55 words, no pronouns, no clichés) using ONLY these facts. Add nothing.\n\n" + facts,
                       temperature=0.4, max_tokens=150)
        from .tailor import profile_source

        if out and not fact_check(out.strip(), profile_source(profile), ev):
            summary.update(suggestion=out.strip().strip('"'), source=llm.models["reason"], reasons=["Concise summary built only from your profile facts."])
    if not summary["suggestion"] and not profile.get("summary") and (latest.get("title") or top):
        lead = (profile.get("headline") or latest.get("title") or "Professional") + (f" with {int(years)}+ years of experience" if years >= 1 else "")
        summary.update(suggestion=lead + (" in " + ", ".join(top) if top else "") + ".", reasons=["You have no summary; this one states only facts from your profile. Edit it to add your focus."])
    elif profile.get("summary") and len(profile["summary"].split()) > 80:
        summary["reasons"].append("Your summary is over 80 words; two or three sentences is easier to skim.")
    # --- skills evidenced in bullets but not listed
    listed = {T.canonical_skill(s.get("name", "")) for s in profile.get("skills", [])}
    from .tailor import display_skill

    body = T.find_skills(" ".join(b for e in profile.get("experience", []) + profile.get("projects", []) for b in e.get("bullets", [])))
    skills = [{"name": display_skill(s), "category": T.skill_category(s), "mentions": n, "reason": "Mentioned in your experience but missing from your skills list."}
              for s, n in body.most_common() if s not in listed][:15]
    # --- structure
    structure = []
    c = profile.get("contact", {})
    for k, label in (("name", "name"), ("email", "email address"), ("phone", "phone number"), ("location", "location")):
        if not c.get(k):
            structure.append(f"Add your {label}.")
    for e in profile.get("experience", []):
        if not re.match(r"\d{4}-\d{2}", e.get("start", "")):
            structure.append(f"Add a start month and year for {e.get('title', 'a role')} at {e.get('company', '')}.")
        if len(e.get("bullets", [])) < 2:
            structure.append(f"{e.get('title', 'A role')} at {e.get('company', '')} has fewer than two bullets.")
    if not profile.get("education"):
        structure.append("No education listed. Add it, even if brief; many ATS forms require it.")
    if len(profile.get("skills", [])) < 6:
        structure.append("Fewer than six skills listed. Add the tools and strengths you genuinely use.")
    bullets_all = [b for e in profile.get("experience", []) for b in e.get("bullets", [])]
    quant = sum(1 for b in bullets_all if re.search(r"\d", b))
    stats = {"bullets": len(bullets_all), "with_numbers": quant, "weak_openers": sum(1 for s in suggestions if s["reasons"]),
             "years": years, "words": len(T.profile_text(profile).split())}
    return {"suggestions": suggestions, "summary": summary, "skills": skills, "structure": structure, "stats": stats, "engine": llm.engine_label()}


def apply_suggestion(profile: dict, path: dict, text: str) -> dict:
    """Write an accepted (possibly user-edited) line back into the master profile."""
    i, j = path["experience"], path["bullet"]
    profile["experience"][i]["bullets"][j] = text.strip()
    return profile


def bullets_from_notes(notes: str, title: str, company: str, llm: LLM) -> tuple[list[str], str]:
    """Builder: rough notes about a job → résumé bullets, restricted to what the notes say."""
    notes = (notes or "").strip()
    if not notes:
        return [], "none"
    if llm.available:
        schema = {"type": "object", "properties": {"bullets": {"type": "array", "items": {"type": "string"}, "maxItems": 8}}, "required": ["bullets"]}
        res = llm.json(
            "Turn the candidate's rough notes about a job into 3–6 résumé bullets. Each starts with a strong past-tense verb, max 28 words. Use "
            "ONLY what the notes say: do not add numbers, tools, results or responsibilities that are not in the notes.\n\n"
            f"ROLE: {title} at {company}\nNOTES:\n{notes[:3000]}", schema, temperature=0.3)
        if res:
            ev = set(T.find_skills(notes, include_weak=True))
            good = [re.sub(r"^[-•\d.)\s]+", "", str(b)).strip() for b in res.get("bullets", [])]
            good = [b for b in good if len(b) > 12 and not fact_check(b, notes, ev)]
            if good:
                return good, llm.models["reason"]
    parts = [p.strip(" -•\t") for p in re.split(r"[\n;]+|(?<=[.!?])\s+", notes) if len(p.strip(" -•\t")) > 12]
    return [_rule_rewrite(p.rstrip("."))[0] for p in parts][:8], "rules"
