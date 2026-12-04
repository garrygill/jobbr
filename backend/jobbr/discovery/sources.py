"""Job source adapters.

Only official APIs and public job feeds that employers/boards publish for syndication are used here.
LinkedIn, Indeed, Glassdoor and ZipRecruiter do not offer public job-search APIs and prohibit scraping, so
they are supported through (a) importing a posting the user opens themselves (`import_url`) and (b) parsing
the job-alert emails those sites send the user (see mail/classify.py). iCIMS and Taleo career sites are
supported through `import_url`, which reads schema.org JobPosting metadata published for search engines.
"""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Callable
from urllib.parse import urlparse

import httpx

from ..config import get_settings
from ..schemas import RawJob

_transport: httpx.BaseTransport | None = None  # tests inject a MockTransport
_last_hit: dict[str, float] = {}
_lock = threading.Lock()


def set_transport(t: httpx.BaseTransport | None):
    global _transport
    _transport = t


def http(method: str, url: str, **kw) -> httpx.Response:
    """Polite HTTP: identifies itself, spaces requests per host, retries once on 429/5xx honouring Retry-After."""
    s = get_settings()
    host = urlparse(url).hostname or ""
    headers = {"User-Agent": s.http_user_agent, "Accept": "application/json, text/html;q=0.8", **kw.pop("headers", {})}
    for attempt in range(2):
        with _lock:
            wait = s.source_min_interval_s - (time.time() - _last_hit.get(host, 0))
            _last_hit[host] = time.time() + max(wait, 0)
        if wait > 0 and _transport is None:
            time.sleep(wait)
        with httpx.Client(timeout=30, follow_redirects=True, transport=_transport) as c:
            r = c.request(method, url, headers=headers, **kw)
        if r.status_code in (429, 502, 503) and attempt == 0:
            delay = min(float(r.headers.get("Retry-After", "5") or 5), 30)
            if _transport is None:
                time.sleep(delay)
            continue
        break
    r.raise_for_status()
    return r


def _get(url: str, **kw):
    return http("GET", url, **kw).json()


class SourceError(RuntimeError):
    pass


# ---------------------------------------------------------------- employer ATS boards (direct applications)


def greenhouse(cfg: dict, q: dict) -> list[RawJob]:
    token = cfg["token"]
    data = _get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", params={"content": "true"})
    company = cfg.get("company") or token.replace("-", " ").title()
    return [
        RawJob(source="greenhouse", source_id=f"{token}:{j['id']}", url=j.get("absolute_url", ""),
               apply_url=j.get("absolute_url", ""), direct=True, company=company, title=j.get("title", ""),
               location=(j.get("location") or {}).get("name", ""), description=j.get("content", ""),
               posted_at=j.get("first_published") or j.get("updated_at"))
        for j in data.get("jobs", [])
    ]


def lever(cfg: dict, q: dict) -> list[RawJob]:
    token = cfg["token"]
    data = _get(f"https://api.lever.co/v0/postings/{token}", params={"mode": "json"})
    company = cfg.get("company") or token.replace("-", " ").title()
    out = []
    for j in data:
        cat = j.get("categories") or {}
        body = [j.get("descriptionPlain") or j.get("description", "")]
        for lst in j.get("lists", []):
            body.append(f"\n{lst.get('text', '')}\n{lst.get('content', '')}")
        body.append(j.get("additionalPlain") or j.get("additional", ""))
        sal = j.get("salaryRange") or {}
        out.append(RawJob(
            source="lever", source_id=f"{token}:{j['id']}", url=j.get("hostedUrl", ""),
            apply_url=j.get("applyUrl") or j.get("hostedUrl", ""), direct=True, company=company,
            title=j.get("text", ""), location=cat.get("location", ""),
            work_mode={"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}.get(
                (j.get("workplaceType") or "").lower(), "unknown"),
            employment_type=cat.get("commitment", ""), description="\n".join(b for b in body if b),
            salary_min=sal.get("min"), salary_max=sal.get("max"), salary_currency=sal.get("currency", ""),
            salary_period={"per-year-salary": "year", "per-hour-wage": "hour", "per-month-salary": "month"}.get(
                sal.get("interval", ""), ""),
            posted_at=_ms(j.get("createdAt"))))
    return out


def ashby(cfg: dict, q: dict) -> list[RawJob]:
    token = cfg["token"]
    data = _get(f"https://api.ashbyhq.com/posting-api/job-board/{token}", params={"includeCompensation": "true"})
    company = cfg.get("company") or token.replace("-", " ").title()
    out = []
    for j in data.get("jobs", []):
        comp = (j.get("compensation") or {}).get("compensationTierSummary") or ""
        desc = j.get("descriptionHtml") or j.get("descriptionPlain", "")
        out.append(RawJob(
            source="ashby", source_id=f"{token}:{j['id']}", url=j.get("jobUrl", ""), apply_url=j.get("applyUrl") or j.get("jobUrl", ""),
            direct=True, company=company, title=j.get("title", ""), location=j.get("location", ""),
            work_mode="remote" if j.get("isRemote") else (j.get("workplaceType") or "unknown").lower().replace("-", ""),
            employment_type=_camel(j.get("employmentType", "")), description=desc + (f"\nCompensation: {comp}" if comp else ""),
            posted_at=j.get("publishedAt")))
    return out


def smartrecruiters(cfg: dict, q: dict) -> list[RawJob]:
    token = cfg["token"]
    data = _get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings", params={"limit": 100})
    out = []
    for j in data.get("content", [])[: int(cfg.get("max", 60))]:
        loc = j.get("location") or {}
        desc = ""
        try:
            detail = _get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings/{j['id']}")
            secs = (detail.get("jobAd") or {}).get("sections") or {}
            desc = "\n".join(f"<h3>{v.get('title', '')}</h3>{v.get('text', '')}" for v in secs.values() if isinstance(v, dict))
        except httpx.HTTPError:
            pass
        out.append(RawJob(
            source="smartrecruiters", source_id=f"{token}:{j['id']}", url=f"https://jobs.smartrecruiters.com/{token}/{j['id']}",
            apply_url=f"https://jobs.smartrecruiters.com/{token}/{j['id']}", direct=True,
            company=(j.get("company") or {}).get("name") or cfg.get("company") or token, title=j.get("name", ""),
            location=", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country", "").upper()) if x),
            work_mode="remote" if loc.get("remote") else "unknown",
            employment_type=(j.get("typeOfEmployment") or {}).get("label", ""), description=desc,
            industry=(j.get("industry") or {}).get("label", ""), posted_at=j.get("releasedDate")))
    return out


def workable(cfg: dict, q: dict) -> list[RawJob]:
    token = cfg["token"]
    data = _get(f"https://apply.workable.com/api/v1/widget/accounts/{token}", params={"details": "true"})
    company = data.get("name") or cfg.get("company") or token
    return [
        RawJob(source="workable", source_id=f"{token}:{j.get('shortcode')}", url=j.get("url", ""),
               apply_url=j.get("application_url") or j.get("url", ""), direct=True, company=company, title=j.get("title", ""),
               location=", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x),
               work_mode="remote" if j.get("telecommuting") else "unknown", employment_type=j.get("employment_type") or "",
               description=j.get("description") or "", industry=j.get("industry", "") or "", posted_at=j.get("published_on"))
        for j in data.get("jobs", [])
    ]


def recruitee(cfg: dict, q: dict) -> list[RawJob]:
    token = cfg["token"]
    data = _get(f"https://{token}.recruitee.com/api/offers/")
    return [
        RawJob(source="recruitee", source_id=f"{token}:{j['id']}", url=j.get("careers_url", ""),
               apply_url=j.get("careers_apply_url") or j.get("careers_url", ""), direct=True,
               company=j.get("company_name") or cfg.get("company") or token, title=j.get("title", ""),
               location=j.get("location", ""), work_mode="remote" if j.get("remote") else "unknown",
               employment_type=(j.get("employment_type_code") or "").replace("_", "-"),
               description=(j.get("description") or "") + "<h3>Requirements</h3>" + (j.get("requirements") or ""),
               posted_at=j.get("published_at") or j.get("created_at"))
        for j in data.get("offers", [])
    ]


def bamboohr(cfg: dict, q: dict) -> list[RawJob]:
    token = cfg["token"]
    base = f"https://{token}.bamboohr.com/careers"
    data = _get(f"{base}/list")
    out = []
    for j in data.get("result", [])[: int(cfg.get("max", 40))]:
        loc = j.get("location") or {}
        desc = ""
        try:
            d = _get(f"{base}/{j['id']}/detail")
            desc = ((d.get("result") or {}).get("jobOpening") or {}).get("description", "")
        except httpx.HTTPError:
            pass
        out.append(RawJob(
            source="bamboohr", source_id=f"{token}:{j['id']}", url=f"{base}/{j['id']}", apply_url=f"{base}/{j['id']}",
            direct=True, company=cfg.get("company") or token.title(), title=j.get("jobOpeningName", ""),
            location=", ".join(x for x in (loc.get("city"), loc.get("state")) if x),
            work_mode="remote" if str(j.get("isRemote") or "") in ("1", "True", "true") else "unknown",
            employment_type=j.get("employmentStatusLabel", ""), description=desc))
    return out


def workday(cfg: dict, q: dict) -> list[RawJob]:
    """Workday career sites expose the same JSON their own job-search page uses.
    cfg: {"host": "acme.wd5.myworkdayjobs.com", "tenant": "acme", "site": "External"}"""
    host, tenant, site = cfg["host"], cfg["tenant"], cfg["site"]
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    search = " ".join(q.get("titles", [])[:1])
    data = http("POST", f"{base}/jobs", json={"limit": 20, "offset": 0, "searchText": search, "appliedFacets": {}}).json()
    out = []
    for j in data.get("jobPostings", [])[: int(cfg.get("max", 20))]:
        path = j.get("externalPath", "")
        info = {}
        try:
            info = _get(f"{base}{path}").get("jobPostingInfo", {})
        except httpx.HTTPError:
            pass
        url = info.get("externalUrl") or f"https://{host}/{site}{path}"
        out.append(RawJob(
            source="workday", source_id=f"{tenant}:{path}", url=url, apply_url=url, direct=True,
            company=cfg.get("company") or tenant.title(), title=j.get("title", ""),
            location=j.get("locationsText", "") or info.get("location", ""),
            employment_type=info.get("timeType", ""), description=info.get("jobDescription", ""),
            posted_at=info.get("startDate")))
    return out


# ---------------------------------------------------------------- public feeds and government boards


def remotive(cfg: dict, q: dict) -> list[RawJob]:
    params = {"limit": 80}
    if q.get("titles"):
        params["search"] = q["titles"][0]
    data = _get("https://remotive.com/api/remote-jobs", params=params)
    return [
        RawJob(source="remotive", source_id=str(j["id"]), url=j.get("url", ""), apply_url=j.get("url", ""),
               company=j.get("company_name", ""), title=j.get("title", ""),
               location=j.get("candidate_required_location", "") or "Remote", work_mode="remote",
               employment_type=(j.get("job_type") or "").replace("_", "-"),
               description=j.get("description", "") + (f"\nSalary: {j['salary']}" if j.get("salary") else ""),
               industry=j.get("category", ""), posted_at=j.get("publication_date"))
        for j in data.get("jobs", [])
    ]


def remoteok(cfg: dict, q: dict) -> list[RawJob]:
    data = _get("https://remoteok.com/api")
    out = []
    for j in data:
        if not isinstance(j, dict) or not j.get("position"):
            continue
        out.append(RawJob(
            source="remoteok", source_id=str(j.get("id")), url=j.get("url", ""), apply_url=j.get("apply_url") or j.get("url", ""),
            company=j.get("company", ""), title=j.get("position", ""), location=j.get("location") or "Remote",
            work_mode="remote", description=j.get("description", ""), salary_min=j.get("salary_min") or None,
            salary_max=j.get("salary_max") or None, salary_currency="USD" if j.get("salary_min") else "",
            salary_period="year" if j.get("salary_min") else "", posted_at=j.get("date")))
    return out


def arbeitnow(cfg: dict, q: dict) -> list[RawJob]:
    data = _get("https://www.arbeitnow.com/api/job-board-api")
    return [
        RawJob(source="arbeitnow", source_id=j.get("slug", ""), url=j.get("url", ""), apply_url=j.get("url", ""),
               company=j.get("company_name", ""), title=j.get("title", ""), location=j.get("location", ""),
               work_mode="remote" if j.get("remote") else "unknown", employment_type=", ".join(j.get("job_types") or []),
               description=j.get("description", ""), posted_at=_epoch(j.get("created_at")))
        for j in data.get("data", [])
    ]


def themuse(cfg: dict, q: dict) -> list[RawJob]:
    out = []
    for page in range(int(cfg.get("pages", 2))):
        params = [("page", page)] + [("category", c) for c in cfg.get("categories", [])] + [("location", loc) for loc in q.get("locations", [])[:3]]
        data = _get("https://www.themuse.com/api/public/jobs", params=params)
        for j in data.get("results", []):
            out.append(RawJob(
                source="themuse", source_id=str(j["id"]), url=(j.get("refs") or {}).get("landing_page", ""),
                apply_url=(j.get("refs") or {}).get("landing_page", ""), company=(j.get("company") or {}).get("name", ""),
                title=j.get("name", ""), location="; ".join(x.get("name", "") for x in j.get("locations", [])),
                description=j.get("contents", ""), posted_at=j.get("publication_date")))
    return out


def usajobs(cfg: dict, q: dict) -> list[RawJob]:
    s = get_settings()
    email, key = cfg.get("email") or s.usajobs_email, cfg.get("key") or s.usajobs_key
    if not email or not key:
        raise SourceError("USAJOBS needs a free API key (developer.usajobs.gov). Add it in Integrations.")
    params = {"ResultsPerPage": 50}
    if q.get("titles"):
        params["Keyword"] = q["titles"][0]
    if q.get("locations"):
        params["LocationName"] = q["locations"][0]
    data = _get("https://data.usajobs.gov/api/search", params=params,
                headers={"Host": "data.usajobs.gov", "User-Agent": email, "Authorization-Key": key})
    out = []
    for item in (data.get("SearchResult") or {}).get("SearchResultItems", []):
        d = item.get("MatchedObjectDescriptor", {})
        det = (d.get("UserArea") or {}).get("Details") or {}
        pay = (d.get("PositionRemuneration") or [{}])[0]
        period = {"PA": "year", "PH": "hour", "Per Year": "year", "Per Hour": "hour"}.get(
            pay.get("RateIntervalCode") or pay.get("Description", ""), "year")
        body = "\n".join(x for x in (
            det.get("JobSummary", ""), "Responsibilities\n" + "\n".join(f"- {m}" for m in det.get("MajorDuties", []) or []),
            "Requirements\n" + (d.get("QualificationSummary") or ""), det.get("Education", "") or "") if x)
        out.append(RawJob(
            source="usajobs", source_id=str(d.get("PositionID") or item.get("MatchedObjectId")), url=d.get("PositionURI", ""),
            apply_url=(d.get("ApplyURI") or [d.get("PositionURI", "")])[0], direct=True,
            company=d.get("OrganizationName") or d.get("DepartmentName", ""), title=d.get("PositionTitle", ""),
            location=d.get("PositionLocationDisplay", ""), description=body, industry="Government",
            employment_type=((d.get("PositionSchedule") or [{}])[0]).get("Name", ""),
            salary_min=_f(pay.get("MinimumRange")), salary_max=_f(pay.get("MaximumRange")), salary_currency="USD",
            salary_period=period, posted_at=d.get("PublicationStartDate"), closes_at=d.get("ApplicationCloseDate")))
    return out


def adzuna(cfg: dict, q: dict) -> list[RawJob]:
    s = get_settings()
    app_id, app_key = cfg.get("app_id") or s.adzuna_app_id, cfg.get("app_key") or s.adzuna_app_key
    if not app_id or not app_key:
        raise SourceError("Adzuna needs a free API key (developer.adzuna.com). Add it in Integrations.")
    country = cfg.get("country", "us")
    params = {"app_id": app_id, "app_key": app_key, "results_per_page": 50, "content-type": "application/json"}
    if q.get("titles"):
        params["what"] = q["titles"][0]
    if q.get("locations"):
        params["where"] = q["locations"][0]
        # Adzuna's default radius around "where" is only a few km; allow a wider one (e.g. {"distance": "50"}).
        if str(cfg.get("distance", "")).isdigit():
            params["distance"] = int(cfg["distance"])
    data = _get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", params=params)
    cur = {"us": "USD", "gb": "GBP", "ca": "CAD", "au": "AUD", "in": "INR", "de": "EUR", "fr": "EUR"}.get(country, "")
    return [
        RawJob(source="adzuna", source_id=str(j["id"]), url=j.get("redirect_url", ""), apply_url=j.get("redirect_url", ""),
               company=(j.get("company") or {}).get("display_name", ""), title=re.sub(r"</?strong>", "", j.get("title", "")),
               location=(j.get("location") or {}).get("display_name", ""), description=j.get("description", ""),
               employment_type=(j.get("contract_time") or "").replace("_", "-"), industry=(j.get("category") or {}).get("label", ""),
               salary_min=None if str(j.get("salary_is_predicted")) == "1" else j.get("salary_min"),
               salary_max=None if str(j.get("salary_is_predicted")) == "1" else j.get("salary_max"),
               salary_currency=cur, salary_period="year" if j.get("salary_min") else "", posted_at=j.get("created"))
        for j in data.get("results", [])
    ]


def mock(cfg: dict, q: dict) -> list[RawJob]:
    """The bundled simulated employer portal (served by the API at /mock-portal)."""
    base = cfg.get("base") or get_settings().api_url.rstrip("/") + "/mock-portal"
    if not cfg.get("base"):  # bundled with this install: read the catalogue directly, no HTTP round-trip
        from ..mockportal import JOBS

        data = {"jobs": JOBS}
    else:
        data = _get(f"{base}/api/jobs")
    return [
        RawJob(source="mock", source_id=j["id"], url=f"{base}/jobs/{j['id']}", apply_url=f"{base}/jobs/{j['id']}/apply",
               direct=True, company=j["company"], title=j["title"], location=j["location"], work_mode=j.get("work_mode", "unknown"),
               employment_type=j.get("employment_type", ""), description=j["description_html"], salary_min=j.get("salary_min"),
               salary_max=j.get("salary_max"), salary_currency=j.get("currency", "USD"), salary_period="year" if j.get("salary_min") else "",
               industry=j.get("industry", ""), posted_at=j.get("posted_at"))
        for j in data["jobs"]
    ]


# ---------------------------------------------------------------- single-posting import (any site the user opens)


def parse_jsonld_jobposting(html_text: str, url: str) -> RawJob | None:
    for m in re.finditer(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", html_text, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            if "@graph" in node:
                stack.extend(node["@graph"])
            t = node.get("@type")
            if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
                return _from_jsonld(node, url)
    return None


def _from_jsonld(n: dict, url: str) -> RawJob:
    org = n.get("hiringOrganization") or {}
    loc = n.get("jobLocation") or {}
    if isinstance(loc, list):
        loc = loc[0] if loc else {}
    addr = loc.get("address") or {}
    if isinstance(addr, str):
        location = addr
    else:
        country = addr.get("addressCountry")
        if isinstance(country, dict):
            country = country.get("name")
        location = ", ".join(str(x) for x in (addr.get("addressLocality"), addr.get("addressRegion"), country) if x)
    sal = n.get("baseSalary") or {}
    val = sal.get("value") or {}
    if not isinstance(val, dict):
        val = {"value": val}
    period = {"YEAR": "year", "HOUR": "hour", "MONTH": "month", "WEEK": "week", "DAY": "day"}.get(str(val.get("unitText", "")).upper(), "")
    et = n.get("employmentType") or ""
    if isinstance(et, list):
        et = ", ".join(et)
    host = urlparse(url).hostname or ""
    return RawJob(
        source="import", source_id=url, url=url, apply_url=url,
        direct=not re.search(r"linkedin|indeed|glassdoor|ziprecruiter|monster|simplyhired", host),
        company=org.get("name", "") if isinstance(org, dict) else str(org), title=n.get("title", ""), location=location,
        work_mode="remote" if str(n.get("jobLocationType", "")).upper() == "TELECOMMUTE" else "unknown",
        employment_type=et.replace("_", "-").lower(), description=n.get("description", ""),
        salary_min=_f(val.get("minValue") or val.get("value")), salary_max=_f(val.get("maxValue") or val.get("value")),
        salary_currency=sal.get("currency", "") if isinstance(sal, dict) else "", salary_period=period,
        posted_at=n.get("datePosted"), closes_at=n.get("validThrough"), industry=str(n.get("industry") or ""))


def import_url(url: str) -> RawJob:
    """Fetch one posting the user pointed at. Honours robots-style refusals by failing loudly, never by evading."""
    from ..security import is_public_http_url

    local = url.startswith(get_settings().api_url.rstrip("/") + "/mock-portal")
    if not local and not is_public_http_url(url):
        raise SourceError("That URL is not a public web address.")
    try:
        r = http("GET", url, headers={"Accept": "text/html"})
    except httpx.HTTPStatusError as e:
        raise SourceError(
            f"The site refused automated access (HTTP {e.response.status_code}). Paste the job description instead."
        ) from e
    except httpx.HTTPError as e:
        raise SourceError(f"Could not reach that page: {type(e).__name__}") from e
    job = parse_jsonld_jobposting(r.text, str(r.url))
    if not job:
        raise SourceError("No structured job posting found on that page. Paste the job description instead.")
    return job


ATS_PATTERNS = [
    ("greenhouse", r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([\w-]+)"),
    ("lever", r"jobs\.(?:eu\.)?lever\.co/([\w-]+)"),
    ("ashby", r"jobs\.ashbyhq\.com/([\w.-]+)"),
    ("smartrecruiters", r"(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)"),
    ("workable", r"apply\.workable\.com/([\w-]+)"),
    ("recruitee", r"([\w-]+)\.recruitee\.com"),
    ("bamboohr", r"([\w-]+)\.bamboohr\.com"),
]
_WORKDAY = re.compile(r"(([\w-]+)\.wd\d+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([\w-]+)")


def detect_ats(text: str) -> dict | None:
    """Identify an employer's ATS board from a careers URL or page HTML."""
    m = _WORKDAY.search(text)
    if m:
        return {"kind": "workday", "config": {"host": m.group(1), "tenant": m.group(2), "site": m.group(3)}}
    for kind, pat in ATS_PATTERNS:
        m = re.search(pat, text)
        if m and m.group(1) not in ("www", "api", "app", "embed"):
            return {"kind": kind, "config": {"token": m.group(1)}}
    if re.search(r"icims\.com", text):
        return {"kind": "icims", "config": {}}
    if re.search(r"taleo\.net|oraclecloud\.com/hcmUI", text):
        return {"kind": "taleo", "config": {}}
    return None


def _ms(v) -> str | None:
    return _epoch(v / 1000) if isinstance(v, (int, float)) else None


def _epoch(v) -> str | None:
    if not isinstance(v, (int, float)):
        return None
    from datetime import datetime, timezone

    return datetime.fromtimestamp(v, timezone.utc).isoformat()


def _f(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _camel(s: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "-", s or "").lower()


SOURCES: dict[str, dict] = {
    "greenhouse": {"fn": greenhouse, "label": "Greenhouse board", "needs": ["token"], "type": "employer"},
    "lever": {"fn": lever, "label": "Lever board", "needs": ["token"], "type": "employer"},
    "ashby": {"fn": ashby, "label": "Ashby board", "needs": ["token"], "type": "employer"},
    "smartrecruiters": {"fn": smartrecruiters, "label": "SmartRecruiters company", "needs": ["token"], "type": "employer"},
    "workable": {"fn": workable, "label": "Workable account", "needs": ["token"], "type": "employer"},
    "recruitee": {"fn": recruitee, "label": "Recruitee company", "needs": ["token"], "type": "employer"},
    "bamboohr": {"fn": bamboohr, "label": "BambooHR careers", "needs": ["token"], "type": "employer"},
    "workday": {"fn": workday, "label": "Workday career site", "needs": ["host", "tenant", "site"], "type": "employer"},
    "usajobs": {"fn": usajobs, "label": "USAJOBS (US federal government)", "needs": [], "type": "government", "key": True},
    "remotive": {"fn": remotive, "label": "Remotive (remote jobs feed)", "needs": [], "type": "feed"},
    "remoteok": {"fn": remoteok, "label": "Remote OK (remote jobs feed)", "needs": [], "type": "feed"},
    "arbeitnow": {"fn": arbeitnow, "label": "Arbeitnow (Europe job feed)", "needs": [], "type": "feed"},
    "themuse": {"fn": themuse, "label": "The Muse (public jobs API)", "needs": [], "type": "feed"},
    "adzuna": {"fn": adzuna, "label": "Adzuna (aggregator API)", "needs": [], "type": "feed", "key": True},
    "mock": {"fn": mock, "label": "Simulated employer portal (testing)", "needs": [], "type": "test"},
}
# Sites with no public API and terms that forbid scraping: supported by URL import and job-alert emails only.
RESTRICTED = {
    "linkedin": "No public job API; terms prohibit scraping. Import a posting by URL/paste, or connect email to read LinkedIn job alerts.",
    "indeed": "No public job-search API; terms prohibit scraping. Import by URL/paste or use Indeed job-alert emails.",
    "glassdoor": "No public API. Import by URL/paste or use job-alert emails.",
    "ziprecruiter": "No public job-search API. Import by URL/paste or use job-alert emails.",
    "icims": "No public feed. Import a posting by URL (reads the page's schema.org JobPosting metadata).",
    "taleo": "No public feed. Import a posting by URL (reads the page's schema.org JobPosting metadata).",
}

Fetcher = Callable[[dict, dict], list[RawJob]]
