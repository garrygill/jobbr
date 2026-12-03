"""Document parsing → master profile. Docling when installed, pypdf / python-docx otherwise."""
from __future__ import annotations

import io
import re
from pathlib import Path

from ..ai import text as T
from ..ai.llm import LLM
from ..schemas import ProfileData

_MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_DATE = r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?,?\s+)?(?:19|20)\d{2}|\d{1,2}/(?:19|20)\d{2}"
_RANGE = re.compile(rf"({_DATE})\s*(?:-|–|—|to|until)\s*({_DATE}|present|current|now|ongoing|today)", re.I)
_HEADINGS = {
    "summary": r"(professional )?summary|profile|objective|about( me)?",
    "experience": r"(work |professional |relevant |employment )?(experience|history)|employment|career history|work",
    "education": r"education( (and|&) training)?|academic (background|qualifications)|qualifications",
    "skills": r"(technical |core |key |relevant )?skills( (and|&) (tools|technologies|competencies))?|core competencies|technologies|expertise",
    "projects": r"(selected |personal |key )?projects",
    "certifications": r"certifications?( (and|&) licen[sc]es)?|licen[sc]es( (and|&) certifications)?|credentials",
    "achievements": r"(key )?(achievements|accomplishments|awards|honou?rs)( (and|&) awards)?",
}


def extract_text(data: bytes, filename: str) -> tuple[str, str]:
    """Returns (text, engine)."""
    ext = Path(filename).suffix.lower()
    if ext in (".pdf", ".docx", ".pptx", ".html"):
        try:  # optional, heavier, better layout handling
            from docling.document_converter import DocumentConverter, DocumentStream  # type: ignore

            res = DocumentConverter().convert(DocumentStream(name=filename, stream=io.BytesIO(data)))
            md = res.document.export_to_markdown()
            if md.strip():
                return re.sub(r"^#+\s*", "", md, flags=re.M).replace("**", ""), "docling"
        except ImportError:
            pass
        except Exception:
            pass
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in reader.pages), "pypdf"
    if ext == ".docx":
        import docx

        d = docx.Document(io.BytesIO(data))
        lines = [p.text for p in d.paragraphs]
        for t in d.tables:
            for row in t.rows:
                lines.append(" | ".join(c.text for c in row.cells))
        return "\n".join(lines), "python-docx"
    if ext in (".txt", ".md", ""):
        return data.decode("utf-8", "replace"), "text"
    raise ValueError(f"Unsupported file type: {ext}. Upload a PDF, DOCX or TXT file.")


def _to_ym(s: str) -> str:
    s = s.strip().lower()
    if re.match(r"present|current|now|ongoing|today", s):
        return ""
    m = re.match(r"(\d{1,2})/(\d{4})", s)
    if m:
        return f"{m.group(2)}-{int(m.group(1)):02d}"
    y = re.search(r"(19|20)\d{2}", s)
    mo = re.match(r"([a-z]{3})", s)
    if y and mo and mo.group(1) in _MONTHS:
        return f"{y.group(0)}-{_MONTHS[mo.group(1)]:02d}"
    return y.group(0) + "-01" if y else ""


def split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"header": []}
    cur = "header"
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        head = re.sub(r"[^a-z& ]", "", line.lower()).strip()
        matched = None
        if len(line) < 45:
            for name, pat in _HEADINGS.items():
                if re.fullmatch(pat, head):
                    matched = name
                    break
        if matched:
            cur = matched
            sections.setdefault(cur, [])
        else:
            sections.setdefault(cur, []).append(line)
    return sections


def _is_bullet(line: str) -> bool:
    return bool(re.match(r"^\s*(?:[-•*·▪●◦‣–]|\d+[.)])\s+", line))


def _clean_bullet(line: str) -> str:
    return re.sub(r"^\s*(?:[-•*·▪●◦‣–]|\d+[.)])\s+", "", line).strip()


def _parse_experience(lines: list[str]) -> list[dict]:
    entries: list[dict] = []
    head: list[str] = []
    cur: dict | None = None
    for line in lines:
        m = _RANGE.search(line)
        if m and not _is_bullet(line):
            rest = (line[:m.start()] + " " + line[m.end():]).strip(" |,–—-\t()")
            heads = [h for h in head[-2:] if h] + ([rest] if rest else [])
            cur = {"start": _to_ym(m.group(1)), "end": _to_ym(m.group(2)), "current": not _to_ym(m.group(2)), "bullets": [],
                   "_head": heads}
            entries.append(cur)
            head = []
        elif _is_bullet(line) and cur is not None:
            cur["bullets"].append(_clean_bullet(line))
        elif cur is not None and cur["bullets"] and len(line) > 60 and not line[0].isupper():
            cur["bullets"][-1] += " " + line  # wrapped bullet continuation
        elif cur is not None and not cur["bullets"] and len(cur["_head"]) < 2:
            cur["_head"].append(line)
        else:
            head.append(line)
            if cur is not None and cur["bullets"]:
                head = head[-2:]
    out = []
    for e in entries:
        parts = []
        for h in e.pop("_head"):
            parts += [p.strip() for p in re.split(r"\s+[|•·]\s+|\s+[–—]\s+|\s+-\s+|\s+at\s+|\t+| {3,}", h) if p.strip()]
        title, company, location = "", "", ""
        role_words = re.compile(r"engineer|developer|manager|analyst|designer|director|lead|specialist|coordinator|assistant|"
                                r"consultant|officer|associate|intern|administrator|representative|technician|nurse|teacher|"
                                r"scientist|architect|supervisor|clerk|agent|advisor|executive|head|founder|owner|writer|editor|"
                                r"accountant|cashier|driver|operator|server|barista|recruiter|strategist|producer|researcher", re.I)
        expanded = []
        for p in parts:  # "Senior Engineer, Acme Corp" → title + company (but keep "Toronto, ON" whole)
            left, sep, right = p.partition(", ")
            if sep and role_words.search(left) and not role_words.search(right) and not re.fullmatch(r"[A-Z]{2,3}", right.strip()):
                expanded += [left.strip(), right.strip()]
            else:
                expanded.append(p)
        parts = expanded
        for p in parts:
            if not title and role_words.search(p):
                title = p
            elif not location and (re.fullmatch(r"[A-Z][\w .'-]+,\s*[A-Z]{2,3}|remote", p, re.I)
                                   or (re.fullmatch(r"[A-Z][\w .'-]+,\s*[A-Z][\w .]+", p) and (company or len(parts) > 2))):
                location = p
            elif not company:
                company = p
        if not title and parts:
            title = parts[0]
            company = parts[1] if len(parts) > 1 else company if company != title else ""
        e.update(title=title[:150], company=company[:150], location=location[:100], skills=[])
        out.append(e)
    return out


def _parse_education(lines: list[str]) -> list[dict]:
    out, cur = [], None
    for line in lines:
        if _is_bullet(line):
            if cur:
                cur["details"] = (cur["details"] + " " + _clean_bullet(line)).strip()
            continue
        has_degree = T.degree_level(line) != "none"
        has_school = re.search(r"university|college|institute|school|academy|polytechnic", line, re.I)
        if cur is None or (has_school and cur["institution"]) or (has_degree and cur["degree"]):
            cur = {"institution": "", "degree": "", "field": "", "start": "", "end": "", "details": ""}
            out.append(cur)
        m = _RANGE.search(line)
        years = re.findall(r"(?:19|20)\d{2}", line)
        if m:
            cur["start"], cur["end"] = _to_ym(m.group(1))[:4], _to_ym(m.group(2))[:4]
            line = (line[:m.start()] + line[m.end():]).strip(" |,–—-()")
        elif years:
            cur["end"] = years[-1]
            line = re.sub(rf"\(?{_DATE}\)?", "", line, flags=re.I).strip(" |,–—-()")
        pieces = [p.strip() for p in re.split(r"\s+[|•·–—]\s+|\s+-\s+|\t+| {3,}", line) if p.strip()]
        if len(pieces) == 1 and has_school and has_degree and "," in line:  # "BSc in X, University of Y"
            segs = [x.strip() for x in line.split(",") if x.strip()]
            i = next((k for k, x in enumerate(segs) if re.search(r"university|college|institute|school|academy|polytechnic", x, re.I)), None)
            if i:
                pieces = [", ".join(segs[:i]), segs[i]] + segs[i + 1:]
        for part in pieces:
            if re.search(r"university|college|institute|school|academy|polytechnic", part, re.I) and not cur["institution"]:
                cur["institution"] = part[:150]
            elif T.degree_level(part) != "none" and not cur["degree"]:
                fm = re.split(r"\s+in\s+|,\s*", part, maxsplit=1)
                cur["degree"] = fm[0][:100]
                cur["field"] = fm[1][:100] if len(fm) > 1 else ""
            elif not cur["institution"] and not has_school:
                cur["institution"] = part[:150]
    return [e for e in out if e["institution"] or e["degree"]]


def parse_resume_text(text: str) -> dict:
    text = text.replace("\r", "").replace(" ", " ")
    sec = split_sections(text)
    header = sec.get("header", [])
    blob = "\n".join(header[:8]) + "\n" + text[:1500]
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", blob)
    phone = re.search(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)|\d{2,4})[\s.-]?\d{3,4}[\s.-]?\d{3,4}", blob)
    linkedin = re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w%-]+/?", text, re.I)
    github = re.search(r"(?:https?://)?(?:www\.)?github\.com/[\w-]+", text, re.I)
    name = ""
    for line in header[:3]:
        if not re.search(r"@|\d{3}|http|linkedin|resume|curriculum", line, re.I) and 1 < len(line.split()) <= 5:
            name = line.strip()
            break
    headline = ""
    for line in header[1:4]:
        if line != name and not re.search(r"@|\d{3}|http|linkedin", line, re.I) and len(line) < 90:
            headline = line
            break
    loc = re.search(r"\b([A-Z][a-zA-Z .'-]+,\s*(?:[A-Z]{2}|[A-Z][a-z]+))\b(?!\s*\d{4})", "\n".join(header[:6]))
    skills_blob = "\n".join(sec.get("skills", []))
    skill_names: list[str] = []
    for chunk in re.split(r"[,;•|·\n\t]| {3,}", skills_blob):
        c = re.sub(r"^[^:]{0,30}:\s*", "", chunk).strip(" -–.")
        if 1 < len(c) <= 40 and len(c.split()) <= 4:
            skill_names.append(c)
    seen, skills = set(), []
    for s in skill_names:
        k = T.canonical_skill(s)
        if k not in seen:
            seen.add(k)
            skills.append({"name": s, "category": T.skill_category(s)})
    experience = _parse_experience(sec.get("experience", []))
    all_skill_names = [s["name"] for s in skills]
    for e in experience:
        e["skills"] = [s for s in T.find_skills(" ".join(e["bullets"]), all_skill_names)][:12]
    projects = []
    cur = None
    for line in sec.get("projects", []):
        if _is_bullet(line) and cur:
            cur["bullets"].append(_clean_bullet(line))
        else:
            cur = {"name": line[:150], "description": "", "bullets": [], "skills": [], "url": ""}
            projects.append(cur)
    certs = [{"name": re.sub(rf"[\s,–—(-]*{_DATE}\)?$", "", _clean_bullet(c), flags=re.I)[:200], "issuer": "",
              "date": (re.search(r"(?:19|20)\d{2}", c) or [""])[0] if re.search(r"(?:19|20)\d{2}", c) else ""}
             for c in sec.get("certifications", []) if len(c) > 3]
    data = {
        "contact": {"name": name, "email": email.group(0) if email else "", "phone": phone.group(0).strip() if phone else "",
                    "location": loc.group(1) if loc else "", "linkedin": linkedin.group(0) if linkedin else "",
                    "github": github.group(0) if github else "", "website": ""},
        "headline": headline, "summary": " ".join(_clean_bullet(x) for x in sec.get("summary", []))[:1500],
        "experience": experience, "education": _parse_education(sec.get("education", [])),
        "certifications": certs, "projects": projects, "skills": skills,
        "achievements": [_clean_bullet(a) for a in sec.get("achievements", [])],
    }
    return ProfileData.model_validate(data).model_dump()


_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"}, "summary": {"type": "string"},
        "experience": {"type": "array", "items": {"type": "object", "properties": {
            "company": {"type": "string"}, "title": {"type": "string"}, "location": {"type": "string"},
            "start": {"type": "string", "description": "YYYY-MM"}, "end": {"type": "string", "description": "YYYY-MM or empty if current"},
            "current": {"type": "boolean"}, "bullets": {"type": "array", "items": {"type": "string"}}},
            "required": ["company", "title", "start", "bullets"]}},
        "education": {"type": "array", "items": {"type": "object", "properties": {
            "institution": {"type": "string"}, "degree": {"type": "string"}, "field": {"type": "string"}, "end": {"type": "string"}},
            "required": ["institution"]}},
        "skills": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["experience", "education", "skills"],
}


def parse_resume(text: str, llm: LLM | None = None) -> tuple[dict, str]:
    """Rule-based parse, optionally improved by a local model. Model output is accepted only where the
    extracted strings actually appear in the document."""
    base = parse_resume_text(text)
    if not llm or not llm.available:
        return base, "rules"
    from ..security import wrap_untrusted

    out = llm.json("Extract the structured contents of this résumé exactly as written. Do not add, infer or embellish anything.\n"
                   + wrap_untrusted("RESUME", text, 12000), _SCHEMA)
    if not out:
        return base, "rules"
    body = T.norm(text)

    def present(s: str) -> bool:
        s = T.norm(s)
        return bool(s) and (s in body or all(w in body for w in s.split()[:6]))

    exp = []
    for e in out.get("experience", []):
        if not (present(e.get("company", "")) and present(e.get("title", ""))):
            continue
        exp.append({"company": e["company"], "title": e["title"], "location": e.get("location", "") if present(e.get("location", "")) else "",
                    "start": e.get("start", "")[:7], "end": "" if e.get("current") else e.get("end", "")[:7], "current": bool(e.get("current")) or not e.get("end"),
                    "bullets": [b for b in e.get("bullets", []) if present(b[:60])], "skills": []})
    if len(exp) >= len(base["experience"]) and exp:
        names = [s["name"] for s in base["skills"]]
        for e in exp:
            e["skills"] = [s for s in T.find_skills(" ".join(e["bullets"]), names)][:12]
        base["experience"] = exp
    edu = [{"institution": e.get("institution", ""), "degree": e.get("degree", ""), "field": e.get("field", ""), "start": "",
            "end": e.get("end", "")[:4], "details": ""} for e in out.get("education", []) if present(e.get("institution", ""))]
    if len(edu) >= len(base["education"]) and edu:
        base["education"] = edu
    have = {T.canonical_skill(s["name"]) for s in base["skills"]}
    for s in out.get("skills", []):
        if present(s) and T.canonical_skill(s) not in have and len(s) <= 40:
            have.add(T.canonical_skill(s))
            base["skills"].append({"name": s, "category": T.skill_category(s), "years": None})
    for k in ("headline", "summary"):
        if not base[k] and present((out.get(k) or "")[:50]):
            base[k] = out[k]
    return ProfileData.model_validate(base).model_dump(), f"rules+{llm.models['reason']}"
