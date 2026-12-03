"""Source adapters against recorded-shape fixtures (no network), cross-source dedupe, and restricted-site policy."""
import json

import httpx
import pytest

from conftest import load_profile, make_user
from jobbr.discovery import sources as S

GH = {"jobs": [{"id": 4011, "title": "Senior Backend Engineer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/4011",
                "location": {"name": "Toronto, ON"}, "updated_at": "2026-11-28T10:00:00-05:00",
                "content": "&lt;p&gt;Build APIs in Python and PostgreSQL.&lt;/p&gt;&lt;h3&gt;Requirements&lt;/h3&gt;&lt;ul&gt;&lt;li&gt;5+ years Python&lt;/li&gt;&lt;/ul&gt;"}]}
LEVER = [{"id": "ab-1", "text": "Data Analyst", "hostedUrl": "https://jobs.lever.co/acme/ab-1", "applyUrl": "https://jobs.lever.co/acme/ab-1/apply",
          "categories": {"location": "Remote", "commitment": "Full-time", "team": "Analytics"}, "workplaceType": "remote",
          "descriptionPlain": "Analyse shipment data with SQL and Tableau.", "lists": [{"text": "Requirements", "content": "<li>2+ years SQL</li>"}],
          "createdAt": 1795000000000}]
ASHBY = {"jobs": [{"id": "x1", "title": "Product Designer", "location": "Vancouver", "isRemote": False, "employmentType": "FullTime",
                   "jobUrl": "https://jobs.ashbyhq.com/acme/x1", "applyUrl": "https://jobs.ashbyhq.com/acme/x1/application",
                   "descriptionHtml": "<p>Design with Figma.</p>", "publishedAt": "2026-11-20T00:00:00Z",
                   "compensation": {"compensationTierSummary": "$110K – $140K"}}]}
REMOTIVE = {"jobs": [{"id": 77, "url": "https://remotive.com/remote-jobs/77", "title": "Senior Backend Engineer", "company_name": "Acme",
                      "candidate_required_location": "Toronto, ON", "job_type": "full_time", "salary": "$130k - $160k",
                      "publication_date": "2026-11-29T00:00:00", "description": "<p>Build APIs in Python and PostgreSQL. 5+ years Python.</p>"}]}


def handler(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    if host == "boards-api.greenhouse.io":
        return httpx.Response(200, json=GH)
    if host == "api.lever.co":
        return httpx.Response(200, json=LEVER)
    if host == "api.ashbyhq.com":
        return httpx.Response(200, json=ASHBY)
    if host == "remotive.com":
        return httpx.Response(200, json=REMOTIVE)
    if host == "careers.example.org":
        ld = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Operations Lead", "description": "<p>Run daily operations.</p>",
              "hiringOrganization": {"@type": "Organization", "name": "Example Org"}, "datePosted": "2026-11-30",
              "jobLocation": {"@type": "Place", "address": {"addressLocality": "Halifax", "addressRegion": "NS"}},
              "baseSalary": {"@type": "MonetaryAmount", "currency": "CAD", "value": {"@type": "QuantitativeValue", "minValue": 70000, "maxValue": 85000, "unitText": "YEAR"}}}
        return httpx.Response(200, html=f"<html><head><script type='application/ld+json'>{json.dumps(ld)}</script></head><body>x</body></html>")
    return httpx.Response(404)


@pytest.fixture()
def net(monkeypatch):
    S.set_transport(httpx.MockTransport(handler))
    monkeypatch.setattr("jobbr.security.is_public_http_url", lambda u: True)
    yield
    S.set_transport(None)


def test_greenhouse_lever_ashby_remotive(net):
    g = S.greenhouse({"token": "acme"}, {})[0]
    assert (g.title, g.company, g.location, g.direct) == ("Senior Backend Engineer", "Acme", "Toronto, ON", True)
    le = S.lever({"token": "acme"}, {})[0]
    assert le.apply_url.endswith("/apply") and le.work_mode == "remote" and "Requirements" in le.description
    a = S.ashby({"token": "acme"}, {})[0]
    assert a.title == "Product Designer" and a.direct
    r = S.remotive({}, {"titles": ["backend"]})[0]
    assert r.direct is False and r.company == "Acme"


def test_url_import_reads_jsonld(net):
    j = S.import_url("https://careers.example.org/jobs/ops-lead")
    assert (j.title, j.company) == ("Operations Lead", "Example Org")
    assert j.salary_max == 85000 and "Halifax" in j.location


def test_detect_ats():
    assert S.detect_ats("https://boards.greenhouse.io/acme")["kind"] == "greenhouse"
    assert S.detect_ats("https://jobs.lever.co/acme/123")["config"]["token"] == "acme"
    w = S.detect_ats("https://acme.wd5.myworkdayjobs.com/en-US/External")
    assert w["kind"] == "workday" and w["config"]["tenant"] == "acme"
    assert S.detect_ats("https://example.com/about") is None


def test_restricted_sites_are_never_scraped(api):
    assert {"linkedin", "indeed", "glassdoor", "ziprecruiter", "icims", "taleo"} <= set(S.RESTRICTED)
    assert not set(S.RESTRICTED) & set(S.SOURCES)
    c = make_user(api)
    assert c.post("/api/sources", json={"kind": "linkedin", "config": {}}).status_code in (400, 422)


def test_direct_employer_posting_wins_over_aggregator(api, net):
    c = make_user(api)
    load_profile(c)
    for s in c.get("/api/sources").json()["configured"]:
        c.delete(f"/api/sources/{s['id']}")
    assert c.post("/api/sources", json={"kind": "remotive", "config": {}}).status_code == 200
    c.post("/api/discovery/run")
    assert c.get("/api/jobs?view=all").json()["total"] == 1
    assert c.post("/api/sources", json={"kind": "greenhouse", "config": {"token": "acme"}}).status_code == 200
    c.post("/api/discovery/run")
    active = c.get("/api/jobs?view=all").json()["items"]
    dup = c.get("/api/jobs?view=duplicate").json()["items"]
    assert [j["source"] for j in active] == ["greenhouse"] and active[0]["direct"] is True
    assert [j["source"] for j in dup] == ["remotive"]
    assert active[0]["flags"]["also_on"][0]["source"] == "remotive"
