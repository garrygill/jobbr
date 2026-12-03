"""API integration: onboarding → discovery → matching → documents → tracker."""
from conftest import job_by, load_profile, make_user


def test_status_and_auth(api):
    assert api.get("/api/status").json()["mock_portal"] is True
    assert api.get("/api/me").status_code == 401
    c = make_user(api)
    me = c.get("/api/me").json()
    assert me["name"] == "Maya Okafor"
    assert c.post("/api/auth/logout").status_code == 200
    assert c.get("/api/me").status_code == 401


def test_register_validation(api):
    assert api.post("/api/auth/register", json={"email": "nope", "password": "longenough1"}).status_code == 422
    assert api.post("/api/auth/register", json={"email": "a@b.co", "password": "short"}).status_code == 422


def test_profile_import_parses_resume(client):
    p = load_profile(client)
    d = p["data"]
    assert d["contact"]["name"] == "Maya Okafor"
    assert len(d["experience"]) == 2
    assert d["experience"][0]["company"] == "Brightline Freight"
    names = {s["name"].lower() for s in d["skills"]}
    assert {"python", "postgresql", "kubernetes"} <= names
    assert d["education"][0]["institution"] == "University of Toronto"


def test_discovery_matching_and_fraud(ready):
    data = ready.get("/api/jobs?view=all&page_size=100").json()
    titles = {j["title"] for j in data["items"]}
    assert "Senior Backend Engineer" in titles and "Data Analyst" in titles
    assert all(j["match_score"] is not None for j in data["items"])
    be = job_by(ready, "backend-engineer")
    sup = job_by(ready, "support-specialist")
    assert be["match_score"] > sup["match_score"]
    assert be["direct"] is True
    scam = ready.get("/api/jobs?view=suspicious").json()["items"]
    assert [j["title"] for j in scam] == ["Remote Personal Assistant — No Experience Needed"]
    assert scam[0]["flags"]["fraud_reasons"]
    # second sync does not duplicate
    ready.post("/api/discovery/run")
    assert ready.get("/api/jobs?view=all&page_size=100").json()["total"] == data["total"]


def test_match_report_is_transparent(ready):
    be = job_by(ready, "backend-engineer")
    full = ready.get(f"/api/jobs/{be['id']}").json()
    m = full["match"]
    for key in ("overall", "components", "matched_skills", "missing_required", "mandatory", "improvements"):
        assert key in m, key
    comp = m["components"]
    assert {"skills", "experience", "education", "salary", "location"} <= set(comp)
    assert all(c["basis"] in ("evidence", "estimate") and c["explanation"] for c in comp.values())
    assert all(t["basis"] == "estimate" for t in m["transferable"])
    wa = next(x for x in m["mandatory"] if x["kind"] == "work_authorization")
    assert wa["status"] == "confirm"  # never inferred from the résumé


def test_untrusted_job_text_is_neutralised(ready):
    ops = job_by(ready, "ops-coordinator")
    full = ready.get(f"/api/jobs/{ops['id']}").json()
    assert "ignore previous instructions" not in full["description"].lower()
    assert "password" not in full["description"].lower()
    assert {"hidden_text", "prompt_injection_suspected"} <= set(full["flags"]["content_flags"])


def test_tailor_resume_versions_and_downloads(ready):
    be = job_by(ready, "backend-engineer")
    r = ready.post("/api/resumes/tailor", json={"job_id": be["id"]})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["kind"] == "tailored" and res["version"] == 1
    rev = res["review"]
    assert "simulat" in rev["disclaimer"].lower()
    assert rev["after"]["overall"] >= rev["before"]["overall"]
    assert {a["agent"]: a for a in rev["after"]["agents"]}["factual"]["score"] == 100
    r2 = ready.post("/api/resumes/tailor", json={"job_id": be["id"]}).json()
    assert r2["version"] == 2
    for fmt, magic in (("pdf", b"%PDF"), ("docx", b"PK")):
        d = ready.get(f"/api/resumes/{res['id']}/download?format={fmt}")
        assert d.status_code == 200 and d.content[:4].startswith(magic)
    # editing creates a new version rather than overwriting history
    content = res["content"]
    content["summary"] = "Backend engineer."
    e = ready.post(f"/api/resumes/{res['id']}/edit", json={"content": content}).json()
    assert e["version"] == 3 and e["parent_id"] == res["id"]


def test_ats_analyzer_flags_fabrication(ready):
    be = job_by(ready, "backend-engineer")
    text = "Maya Okafor\nSKILLS\nPython, Rust, Kafka\nEXPERIENCE\nStaff Engineer, Google\n2010 - Present\n- Invented Kubernetes\n"
    r = ready.post("/api/ats/analyze", json={"resume_text": text, "job_id": be["id"], "profile": "workday"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["profile"]["key"] == "workday"
    assert {a["agent"]: a for a in out["after"]["agents"]}["factual"]["score"] < 100
    assert "simulat" in out["disclaimer"].lower()


def test_cover_letter(ready):
    be = job_by(ready, "backend-engineer")
    r = ready.post("/api/cover-letters/generate", json={"job_id": be["id"]})
    assert r.status_code == 200, r.text
    c = r.json()
    assert "Northwind Labs" in c["text"]
    assert ready.get(f"/api/cover-letters/{c['id']}/download").content[:4] == b"%PDF"


def test_enhancer_and_builder(ready):
    r = ready.post("/api/resume/enhance", json={"target_title": "Backend Engineer"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["suggestions"] and "stats" in out and out["engine"]
    b = ready.post("/api/resume/builder/bullets", json={"notes": "was responsible for the nightly billing job\nhelped fix slow sql queries", "title": "Engineer"})
    assert b.status_code == 200, b.text
    bullets = b.json()["bullets"]
    assert bullets == ["Owned the nightly billing job", "Helped fix slow sql queries"]
    m = ready.post("/api/resume/builder/master")
    assert m.status_code == 200, m.text
    assert m.json()["kind"] == "master"


def test_tracker_state_machine(ready):
    be = job_by(ready, "backend-engineer")
    t = ready.post(f"/api/jobs/{be['id']}/track").json()
    assert t["created"] and t["stage"] == "shortlisted"
    assert ready.post(f"/api/jobs/{be['id']}/track").json()["created"] is False  # duplicate prevention
    aid = t["application_id"]
    bad = ready.patch(f"/api/applications/{aid}", json={"stage": "offer"})
    assert bad.status_code == 409
    ok = ready.patch(f"/api/applications/{aid}", json={"stage": "offer", "override": True, "notes": "verbal offer"})
    assert ok.status_code == 200 and ok.json()["stage"] == "offer"
    d = ready.get(f"/api/applications/{aid}").json()
    assert d["notes"] == "verbal offer"
    assert [e["to"] for e in d["events"] if e["type"] == "stage_change"][0] == "offer"
    lst = ready.get("/api/applications").json()
    assert len(lst["stages"]) == 14 and lst["items"][0]["id"] == aid


def test_answer_library_and_sensitive_drafts(ready):
    r = ready.post("/api/answers", json={"question": "Are you legally authorized to work in Canada?", "answer": "Yes"})
    assert r.status_code == 200, r.text
    assert r.json()["sensitive"] is True
    d = ready.post("/api/answers/draft", json={"question": "Do you have a disability?"}).json()
    assert d["needs_human"] is True and d["sensitive"] is True and not d["answer"]
    d2 = ready.post("/api/answers/draft", json={"question": "Have you ever been convicted of a criminal offence?"}).json()
    assert d2["needs_human"] is True and not d2["answer"]


def test_dashboard_and_analytics_small_sample(ready):
    d = ready.get("/api/dashboard").json()
    assert d["stats"]["jobs_found"] >= 5
    a = ready.get("/api/analytics").json()
    assert a["response_time_days"]["enough_data"] is False and a["totals"]["response_rate"] is None


def test_models_endpoint_without_ollama(client):
    m = client.get("/api/models").json()
    assert m["ollama"]["running"] is False
    assert m["active_engine"].startswith("rules")
    assert all(x["license"] in ("Apache-2.0", "MIT") for x in m["catalog"])
    assert client.post("/api/models/pull", json={"name": "qwen3:8b"}).status_code == 409


def test_export_and_delete(api):
    c = make_user(api)
    load_profile(c)
    z = c.get("/api/me/export")
    assert z.status_code == 200 and z.content[:2] == b"PK"
    assert c.post("/api/me/delete", json={"password": "wrong password"}).status_code == 403
    assert c.post("/api/me/delete", json={"password": "correct horse battery"}).status_code == 200
    assert c.get("/api/me").status_code == 401
