"""Deterministic text analysis: the evidence-based backbone that works with no model at all."""
from __future__ import annotations

import re
from collections import Counter
from datetime import date
from functools import lru_cache

from .lexicon import LEXICON

STOP = set(
    """a an and are as at be by for from has have in is it its of on or that the to was were will with you your we our
    they their this these those not but if can may must should would could about into over per via etc who what when
    where which while than then there here also more most other some such only own same so too very just all any both
    each few how why able across after before between during within without up out off us role team work working
    experience years year including include includes strong excellent good great ability skills skill knowledge
    understanding plus preferred required requirements responsibilities qualifications join looking company job
    position candidate candidates opportunity environment new help make using use used well least equivalent related
    etc e.g i.e like one two three high level based ensure provide support build develop""".split()
)
# Words that are real skills but too ambiguous to match case-insensitively in free text.
_CASE_SENSITIVE = {"r": "R", "go": "Go", "rest": "REST", "express": "Express", "spring": "Spring", "swift": "Swift",
                   "lean": "Lean", "excel": "Excel", "rust": "Rust", "dart": "Dart", "node": "Node", "pr": "PR",
                   "pos": "POS", "lambda": "Lambda", "sketch": "Sketch", "helm": "Helm", "perl": "Perl",
                   "lua": "Lua", "ml": "ML", "ts": "TS", "js": "JS", "py": "Py", "sap": "SAP", "cad": "CAD",
                   "sem": "SEM", "audit": "Audit", "qa": "QA", "sre": "SRE", "erp": "ERP", "crm": "CRM",
                   "etl": "ETL", "iam": "IAM", "sso": "SSO", "ios": "iOS", "plc": "PLC", "cdl": "CDL", "rag": "RAG",
                   "llm": "LLM", "nlp": "NLP", "cpr": "CPR", "bls": "BLS", "ehr": "EHR", "emr": "EMR",
                   "gaap": "GAAP", "ifrs": "IFRS", "osha": "OSHA", "hvac": "HVAC", "seo": "SEO", "ppc": "PPC",
                   "aws": "AWS", "gcp": "GCP", "sql": "SQL", "css": "CSS", "html": "HTML", "php": "PHP",
                   "git": "Git", "oop": "OOP", "tdd": "TDD", "hris": "HRIS", "siem": "SIEM", "gdpr": "GDPR"}
# Too generic to count as a job requirement unless the user lists them.
_WEAK = {"organization", "initiative", "independence", "training", "research", "sales", "marketing", "retail",
         "electrical", "driving", "scheduling", "editing", "teaching", "documentation", "statistics", "networking",
         "compliance", "manufacturing", "hospitality", "typing", "encryption", "accounting", "empathy", "creativity"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z][a-zA-Z0-9+#./-]*[a-zA-Z0-9+#]|[a-zA-Z]", (text or "").lower())


def _alias_pattern(alias: str) -> str:
    return r"(?<![\w+#])" + re.escape(alias).replace(r"\ ", r"[\s-]+") + r"(?![\w+#])"


@lru_cache(maxsize=1)
def _lexicon_matchers():
    ci, cs = [], []
    for name, entry in LEXICON.items():
        for alias in entry["aliases"]:
            if alias in _CASE_SENSITIVE:
                cs.append((re.compile(_alias_pattern(_CASE_SENSITIVE[alias])), name))
            else:
                ci.append((alias, name))
    ci.sort(key=lambda x: -len(x[0]))
    alias_to_name = {a: n for a, n in ci}
    big = re.compile("|".join(_alias_pattern(a) for a, _ in ci), re.I)
    return big, alias_to_name, cs


def find_skills(text: str, extra: list[str] | None = None, include_weak: bool = False) -> Counter:
    """Skills literally present in `text`. Returns canonical name → mention count."""
    text = text or ""
    big, alias_to_name, cs = _lexicon_matchers()
    found: Counter = Counter()
    for m in big.finditer(text):
        key = re.sub(r"[\s-]+", " ", m.group(0).lower())
        name = alias_to_name.get(key) or alias_to_name.get(key.replace(" ", "-")) or alias_to_name.get(m.group(0).lower())
        if name:
            found[name] += 1
    for pat, name in cs:
        n = len(pat.findall(text))
        if n:
            found[name] += n
    if not include_weak:
        for w in _WEAK:
            found.pop(w, None)
    for skill in extra or []:
        s = norm(skill)
        if not s or s in found:
            continue
        canonical = canonical_skill(s)
        if canonical in found:
            continue
        pat = re.compile(_alias_pattern(s), re.I if len(s) > 2 else 0)
        n = len(pat.findall(text))
        if n:
            found[canonical] += n
    return found


@lru_cache(maxsize=4096)
def canonical_skill(name: str) -> str:
    s = norm(name)
    for canon, entry in LEXICON.items():
        if s == canon or s in entry["aliases"]:
            return canon
    return s


def skill_category(name: str) -> str:
    return LEXICON.get(canonical_skill(name), {}).get("category", "technical")


# ---------------------------------------------------------------- requirement structure

_REQ_HEAD = re.compile(
    r"^\W*(minimum |basic |required |key |essential )?(requirements?|qualifications?|what you('ll| will)? (need|bring)|"
    r"must[- ]haves?|who you are|you have|about you|skills( and experience| required)?|what we('re| are) looking for|"
    r"your (background|profile|experience)|essential (criteria|skills)|experience)\W*$", re.I)
_PREF_HEAD = re.compile(
    r"^\W*(preferred|desired|bonus|nice[- ]to[- ]haves?|pluses|extra credit|desirable|additional)( qualifications?| skills?|"
    r" points?| experience| criteria)?\W*$|^\W*(it('s| is) a plus if|bonus points if|even better if).*$", re.I)
_RESP_HEAD = re.compile(
    r"^\W*(responsibilities|what you('ll| will) do|the role|duties|your (role|impact|responsibilities)|"
    r"key responsibilities|about the (role|job|position)|in this role.*|day[- ]to[- ]day)\W*$", re.I)
_OTHER_HEAD = re.compile(
    r"^\W*(benefits|perks|what we offer|compensation|about (us|the company|the team)|why (join|work).*|"
    r"equal opportunity.*|our (values|mission|story)|how to apply|salary|pay( range)?|location)\W*$", re.I)
_PREF_CUE = re.compile(r"\b(preferred|a plus|nice to have|bonus|ideally|desirable|advantage(ous)?|is a plus|"
                       r"would be (great|nice|a plus)|not required|optional|familiarity with)\b", re.I)
_REQ_CUE = re.compile(r"\b(must|required|minimum|essential|mandatory|need to have|you have|proven|at least)\b", re.I)


def split_sections(description: str) -> dict[str, list[str]]:
    """Classify each line of a job description as required / preferred / responsibility / other."""
    out = {"required": [], "preferred": [], "responsibilities": [], "other": []}
    current = "other"
    for raw in (description or "").splitlines():
        line = raw.strip().lstrip("-•*·–— \t").strip()
        if not line:
            continue
        head = line.rstrip(":").strip()
        if len(head) < 70:
            if _PREF_HEAD.match(head):
                current = "preferred"
                continue
            if _REQ_HEAD.match(head):
                current = "required"
                continue
            if _RESP_HEAD.match(head):
                current = "responsibilities"
                continue
            if _OTHER_HEAD.match(head):
                current = "other"
                continue
        bucket = current
        if _PREF_CUE.search(line):
            bucket = "preferred"
        elif current == "other" and _REQ_CUE.search(line):
            bucket = "required"
        out[bucket].append(line)
    return out


_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*)?\+?\s*(?:years?|yrs?)", re.I)


def extract_years(lines: list[str]) -> int | None:
    vals = [int(m.group(1)) for ln in lines for m in _YEARS.finditer(ln) if int(m.group(1)) <= 25]
    return max(vals) if vals else None


DEGREE_LEVELS = {"none": 0, "associate": 1, "bachelor": 2, "master": 3, "doctorate": 4}
_DEGREE_PATTERNS = [
    ("doctorate", r"\b(ph\.?d|doctorate|doctoral|m\.?d\.|j\.?d\.)\b"),
    ("master", r"\b(master'?s?|m\.?s\.?c?|m\.?a\.|mba|m\.?eng|postgraduate|graduate degree)\b"),
    ("bachelor", r"\b(bachelor'?s?|b\.?s\.?c?|b\.?a\.|b\.?eng|b\.?tech|undergraduate degree|university degree|"
                 r"college degree|4[- ]year degree|degree in)\b"),
    ("associate", r"\b(associate'?s? degree|diploma|a\.?a\.?s?\.)\b"),
]


def degree_level(text: str) -> str:
    t = text or ""
    for level, pat in _DEGREE_PATTERNS:
        if re.search(pat, t, re.I):
            return level
    return "none"


def extract_degree(sections: dict[str, list[str]]) -> dict:
    for bucket, required in (("required", True), ("preferred", False), ("other", False)):
        for line in sections[bucket]:
            lvl = degree_level(line)
            if lvl != "none":
                # "Bachelor's or Master's" → the lowest acceptable level is the requirement
                lows = [lv for lv, pat in _DEGREE_PATTERNS if re.search(pat, line, re.I)]
                lvl = min(lows, key=lambda x: DEGREE_LEVELS[x])
                flexible = bool(re.search(r"equivalent|or (relevant |related )?(work |practical )?experience", line, re.I))
                return {"level": lvl, "required": required and not flexible, "flexible": flexible, "text": line[:300]}
    return {"level": "none", "required": False, "flexible": False, "text": ""}


_MANDATORY = [
    ("work_authorization", r"(authori[sz]ed|eligible|legally (able|permitted)|right) to work|work (permit|authori[sz]ation|visa)|"
                           r"sponsor(ship)?|citizen(ship)?|permanent resident|green card"),
    ("security_clearance", r"security clearance|secret clearance|top secret|ts/sci|public trust"),
    ("license", r"(valid |active |current )?(driver'?s?|driving|nursing|rn|cpa|professional|medical|real estate|"
                r"engineering|teaching|bar) licen[sc]e|licensure|registered nurse|\bcdl\b|bar admission"),
    ("background_check", r"background (check|screening|investigation)|drug (test|screen)|criminal record check|"
                         r"vulnerable sector"),
    ("physical", r"(lift|carry) (up to )?\d+ ?(lbs?|pounds|kg)|stand(ing)? for (long|extended)|physical(ly)? (demand|requirement)"),
    ("age", r"(at least|minimum age of?|must be) (18|19|21)( years| or older|\+)"),
    ("availability", r"(nights?|weekends?|evenings?|holidays?|shift work|on[- ]call|rotating shifts?)"
                     r".{0,40}(required|availability|must)|must be available"),
    ("travel", r"(travel (up to )?\d+ ?%|willing(ness)? to travel|travel (is )?required)"),
    ("language", r"(fluent|fluency|proficien(t|cy)|bilingual) in (english|french|spanish|german|mandarin|[A-Z][a-z]+)"),
    ("location", r"must (reside|live|be (based|located))|relocat(e|ion) (is )?required|on[- ]site (is )?required"),
]


def extract_mandatory(description: str) -> list[dict]:
    out, seen = [], set()
    for line in (description or "").splitlines():
        line = line.strip().lstrip("-•* ").strip()
        if not line or len(line) > 500:
            continue
        for kind, pat in _MANDATORY:
            if kind in seen:
                continue
            if re.search(pat, line, re.I):
                if kind in ("license", "language", "travel", "availability") and _PREF_CUE.search(line):
                    continue
                seen.add(kind)
                out.append({"kind": kind, "text": line[:300]})
    return out


_CUR = {"$": "USD", "£": "GBP", "€": "EUR", "₹": "INR", "c$": "CAD", "ca$": "CAD", "a$": "AUD", "us$": "USD"}
_SALARY = re.compile(
    r"(?P<cur>US\$|CA\$|C\$|A\$|\$|£|€|₹|USD|CAD|GBP|EUR|AUD|INR)\s?(?P<a>\d{1,3}(?:[,.]\d{3})+|\d+(?:\.\d+)?)\s?(?P<ak>k)?"
    r"(?:\s?(?:-|–|—|to)\s?(?:US\$|CA\$|C\$|A\$|\$|£|€|₹|USD|CAD|GBP|EUR|AUD|INR)?\s?(?P<b>\d{1,3}(?:[,.]\d{3})+|\d+(?:\.\d+)?)\s?(?P<bk>k)?)?"
    r"(?:\s?(?:(?:USD|CAD|GBP|EUR|AUD)\s?)?(?:/|per|an?|p\.?)\s?(?P<per>hour|hr|h|year|yr|annum|annually|month|mo|week|day|a))?",
    re.I,
)
_AMT = r"(?:\d{1,3}(?:[,.]\d{3})+|\d+(?:\.\d+)?)\s?k?"
_SUFFIX_CUR = re.compile(rf"(?<![$£€₹\w])(?P<amt>{_AMT}(?:\s?(?:-|–|—|to)\s?{_AMT})?)\s?(?P<cur>USD|CAD|GBP|EUR|AUD|INR)\b", re.I)


def _num(s: str, k: str | None) -> float:
    if re.fullmatch(r"\d{1,3}(?:[,.]\d{3})+", s):
        v = float(re.sub(r"[,.]", "", s))
    else:
        v = float(s)
    return v * 1000 if k else v


def parse_salary(text: str) -> dict:
    """Best plausible salary mention in free text. Returns {} when nothing credible is found."""
    best: dict = {}
    # "80k-100k USD" / "90,000 to 110,000 CAD": move a trailing currency code in front so one pattern covers both forms
    text = _SUFFIX_CUR.sub(lambda m: f"{m.group('cur')} {m.group('amt')}", text or "")
    for m in _SALARY.finditer(text or ""):
        try:
            a = _num(m.group("a"), m.group("ak") or (m.group("bk") if m.group("b") else None))
            b = _num(m.group("b"), m.group("bk")) if m.group("b") else None
        except ValueError:
            continue
        per = (m.group("per") or "").lower()
        period = {"hour": "hour", "hr": "hour", "h": "hour", "month": "month", "mo": "month", "week": "week",
                  "day": "day"}.get(per, "year" if per else "")
        if not period:
            period = "hour" if a < 300 else "year" if a >= 10000 else ""
        if not period or (period == "year" and a < 10000) or (period == "hour" and not 5 <= a <= 500):
            continue
        if b is not None and (b < a or b > a * 4):
            b = None
        cur = m.group("cur").lower()
        cand = {"min": a, "max": b or a, "currency": _CUR.get(cur, cur.upper()), "period": period}
        if not best or (m.group("b") and best["min"] == best["max"]):
            best = cand
    return best


def annualize(amount: float | None, period: str) -> float | None:
    if amount is None:
        return None
    return amount * {"hour": 2080, "day": 260, "week": 52, "month": 12}.get(period, 1)


def detect_work_mode(text: str, location: str = "") -> str:
    blob = f"{location}\n{(text or '')[:3000]}".lower()
    if re.search(r"\bhybrid\b", blob):
        return "hybrid"
    if re.search(r"\b(fully |100% )?remote\b|work from (home|anywhere)|\bwfh\b|telecommut", blob):
        if re.search(r"(not|no|non)[- ]remote|remote (is )?not|on[- ]site only", blob):
            return "onsite"
        return "remote"
    if re.search(r"\bon[- ]?site\b|in[- ]office|in[- ]person", blob):
        return "onsite"
    return "unknown"


def detect_employment_type(text: str) -> str:
    t = (text or "").lower()
    for label, pat in (("internship", r"\bintern(ship)?\b"), ("contract", r"\bcontract(or)?\b|\bfreelance\b|\btemporary\b|\btemp\b"),
                       ("part-time", r"\bpart[- ]?time\b"), ("full-time", r"\bfull[- ]?time\b|\bpermanent\b")):
        if re.search(pat, t):
            return label
    return ""


def seniority(title: str) -> str:
    t = (title or "").lower()
    if re.search(r"\b(intern|trainee|apprentice)\b", t):
        return "intern"
    if re.search(r"\b(junior|jr\.?|entry|associate|assistant|graduate)\b", t):
        return "junior"
    if re.search(r"\b(chief|vp|vice president|head of|director)\b", t):
        return "executive"
    if re.search(r"\b(principal|staff|lead|manager|architect)\b", t):
        return "lead"
    if re.search(r"\b(senior|sr\.?|iii)\b", t):
        return "senior"
    return "mid"


def keywords(text: str, top_n: int = 25) -> list[str]:
    """Frequent meaningful terms and bigrams — the employer's own terminology."""
    toks = [t for t in tokens(text) if len(t) > 2]
    uni = Counter(t for t in toks if t not in STOP)
    bi = Counter(f"{a} {b}" for a, b in zip(toks, toks[1:]) if a not in STOP and b not in STOP)
    scored: Counter = Counter()
    for term, c in bi.items():
        if c >= 2:
            scored[term] = c * 2.5
    for term, c in uni.items():
        if c >= 2:
            scored[term] = max(scored.get(term, 0), c)
    picked = []
    for term, _ in scored.most_common(top_n * 2):
        if any(term in p.split() for p in picked if " " in p):
            continue
        picked.append(term)
        if len(picked) >= top_n:
            break
    return picked


def analyze_job_text(title: str, description: str, user_skills: list[str] | None = None) -> dict:
    sections = split_sections(description)
    req_text = "\n".join(sections["required"])
    pref_text = "\n".join(sections["preferred"])
    rest_text = "\n".join(sections["responsibilities"] + sections["other"])
    req = find_skills(req_text, user_skills)
    pref = find_skills(pref_text, user_skills)
    rest = find_skills(title + "\n" + rest_text, user_skills)
    structured = bool(sections["required"])
    if not structured:
        # No recognisable requirements section: treat skills in the body as required, but say so.
        req, rest = rest, Counter()
    required = [s for s, _ in req.most_common()]
    preferred = [s for s, _ in pref.most_common() if s not in req]
    mentioned = [s for s, _ in rest.most_common() if s not in req and s not in pref]
    return {
        "required_skills": required,
        "preferred_skills": preferred,
        "mentioned_skills": mentioned,
        "structured": structured,
        "years_required": extract_years(sections["required"]) or extract_years(sections["other"]),
        "years_preferred": extract_years(sections["preferred"]),
        "degree": extract_degree(sections),
        "mandatory": extract_mandatory(description),
        "keywords": keywords(title + "\n" + description),
        "seniority": seniority(title),
        "responsibilities": sections["responsibilities"][:12],
        "method": "rules",
    }


# ---------------------------------------------------------------- profile helpers


def _ym(s: str) -> tuple[int, int] | None:
    m = re.match(r"(\d{4})(?:-(\d{1,2}))?", s or "")
    return (int(m.group(1)), int(m.group(2) or 1)) if m else None


def months_between(start: str, end: str, current: bool = False) -> int:
    a = _ym(start)
    if not a:
        return 0
    today = date.today()
    b = (today.year, today.month) if (current or not end) else (_ym(end) or (today.year, today.month))
    return max(0, (b[0] - a[0]) * 12 + (b[1] - a[1]) + 1)


def profile_years(profile: dict) -> float:
    """Total professional experience in years, merging overlapping roles."""
    spans = []
    today = date.today()
    for e in profile.get("experience", []):
        a = _ym(e.get("start", ""))
        if not a:
            continue
        b = _ym(e.get("end", "")) if (e.get("end") and not e.get("current")) else (today.year, today.month)
        spans.append((a[0] * 12 + a[1], (b or (today.year, today.month))[0] * 12 + (b or (0, today.month))[1]))
    spans.sort()
    total, cur_s, cur_e = 0, None, None
    for s, e in spans:
        if cur_s is None:
            cur_s, cur_e = s, e
        elif s <= cur_e + 1:
            cur_e = max(cur_e, e)
        else:
            total += cur_e - cur_s + 1
            cur_s, cur_e = s, e
    if cur_s is not None:
        total += cur_e - cur_s + 1
    return round(total / 12, 1)


def profile_skill_names(profile: dict) -> list[str]:
    names = [s.get("name", "") for s in profile.get("skills", [])]
    for e in profile.get("experience", []) + profile.get("projects", []):
        names += e.get("skills", [])
    seen, out = set(), []
    for n in names:
        c = canonical_skill(n)
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def profile_text(profile: dict) -> str:
    parts = [profile.get("headline", ""), profile.get("summary", "")]
    for e in profile.get("experience", []):
        parts.append(f"{e.get('title', '')} at {e.get('company', '')}")
        parts += e.get("bullets", [])
    for p in profile.get("projects", []):
        parts.append(p.get("name", "") + ". " + p.get("description", ""))
        parts += p.get("bullets", [])
    for ed in profile.get("education", []):
        parts.append(f"{ed.get('degree', '')} {ed.get('field', '')} {ed.get('institution', '')}")
    parts += [c.get("name", "") for c in profile.get("certifications", [])]
    parts += profile.get("achievements", [])
    parts.append("Skills: " + ", ".join(s.get("name", "") for s in profile.get("skills", [])))
    return "\n".join(p for p in parts if p and p.strip())


def profile_evidence_skills(profile: dict) -> dict[str, str]:
    """canonical skill → where it is evidenced ('listed' or 'experience')."""
    listed = set(profile_skill_names(profile))
    body = find_skills(profile_text(profile), list(listed), include_weak=True)
    out = {s: "listed" for s in listed}
    for s in body:
        out.setdefault(s, "experience")
    return out
