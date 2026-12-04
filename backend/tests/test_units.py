"""Unit tests for the deterministic core: text analysis, matching, dedupe/fraud, state machine, fact checks, email."""
from datetime import datetime
from types import SimpleNamespace

import pytest

from jobbr import analytics, applications as A
from jobbr.agent import browser as B
from jobbr.agent import rules as R
from jobbr.ai import catalog, text as T
from jobbr.discovery import engine as E
from jobbr.mail import classify as MC
from jobbr.resume import review as RV
from jobbr.resume.tailor import fact_check
from jobbr.schemas import AgentRules
from jobbr.screening import classify_question

JD = """About the role
We build payments software.
Requirements
- 5+ years of experience with Python and PostgreSQL
- Bachelor's degree in Computer Science
- Must be legally authorized to work in the United States
Nice to have
- Kafka, Terraform
Salary: $120,000 - $150,000 per year. This is a remote position."""


def test_job_text_analysis_separates_required_from_preferred():
    a = T.analyze_job_text("Senior Backend Engineer", JD)
    assert {"python", "postgresql"} <= set(a["required_skills"])
    assert {"kafka", "terraform"} <= set(a["preferred_skills"])
    assert not set(a["required_skills"]) & {"kafka", "terraform"}
    assert a["years_required"] == 5
    assert any(m["kind"] == "work_authorization" for m in a["mandatory"])


def test_salary_and_work_mode():
    s = T.parse_salary("Salary: $120,000 - $150,000 per year")
    assert (s["min"], s["max"], s["period"]) == (120000, 150000, "year")
    assert T.parse_salary("$45/hour")["period"] == "hour"
    assert T.annualize(45, "hour") == pytest.approx(45 * 2080)
    assert T.parse_salary("80k-100k USD")["max"] == 100000
    assert T.detect_work_mode("This is a remote position") == "remote"


def test_skill_aliases_are_canonical():
    found = T.find_skills("Built k8s clusters, wrote JS and Postgres queries")
    assert {"kubernetes", "javascript", "postgresql"} <= set(found)
    assert "go" not in T.find_skills("We go to market quickly")  # weak single words need context


def test_fingerprint_dedupes_formatting_noise():
    a = E.fingerprint("Acme, Inc.", "Sr. Software Engineer (Remote)", "Toronto, ON, Canada")
    b = E.fingerprint("ACME Inc", "Senior Software Engineer", "Toronto, ON")
    assert a == b
    assert a != E.fingerprint("Acme Inc", "Senior Data Engineer", "Toronto, ON")
    assert E.similarity("design and run python services on aws for payments", "design and run python services on aws for payments!") > 0.8


def test_fraud_assessment():
    scam = SimpleNamespace(company="", title="Easy money", url="http://x.example", apply_url="", salary_max=900, salary_period="day", source="import", direct=False)
    f = E.fraud_assessment(scam, "Earn $900 a day! Pay a refundable deposit for your starter kit. Contact us on Telegram. Send your bank account details.")
    assert f["fraud_score"] >= 40 and f["fraud_reasons"]
    ok = SimpleNamespace(company="Acme", title="Engineer", url="https://boards.greenhouse.io/acme/1", apply_url="", salary_max=150000, salary_period="year",
                         source="greenhouse", direct=True)
    assert E.fraud_assessment(ok, JD * 3)["fraud_score"] < 40


def test_state_machine_has_14_stages_and_guards():
    assert len(A.STAGES) == 14
    assert "applied" in A.TRANSITIONS["awaiting_approval"]
    assert "offer" not in A.TRANSITIONS["discovered"]
    assert all(set(v) <= set(A.STAGES) for v in A.TRANSITIONS.values())
    assert "withdrawn" not in A.SUBMITTED and "applied" in A.SUBMITTED


def test_fact_check_rejects_invented_content():
    source = "Built ETL pipelines with Python and PostgreSQL for 30 analysts at Lakeshore Analytics"
    ev = {"python", "postgresql", "etl"}
    assert fact_check("Built ETL pipelines with Python for 30 analysts", source, ev) == []
    assert fact_check("Built ETL pipelines with Python for 300 analysts, saving $2M", source, ev)  # new numbers
    assert fact_check("Built ETL pipelines with Python and Kubernetes", source, ev)  # new skill
    assert fact_check("Built ETL pipelines at Google", source, ev)  # new employer


def test_sensitive_question_classification():
    for q in ("Are you legally authorized to work in Canada?", "Will you now or in the future require visa sponsorship?",
              "Have you ever been convicted of a felony?", "Do you have a disability?", "What is your gender?", "Are you a protected veteran?",
              "I certify that the information provided is true and complete"):
        assert classify_question(q)["sensitive"], q
    for q in ("Why do you want to work here?", "How many years of Python experience do you have?"):
        assert not classify_question(q)["sensitive"], q


def test_form_field_classification_and_adapters():
    assert B.classify_field({"label": "First name", "type": "text", "name": "fn"}) == "first_name"
    assert B.classify_field({"label": "Résumé / CV", "type": "file", "name": "resume"}) == "resume"
    assert B.classify_field({"label": "Create password", "type": "password", "name": "pw"}) == "password"
    assert B.adapter_for("https://boards.greenhouse.io/acme/jobs/1") == "greenhouse"
    assert B.adapter_for("https://acme.wd5.myworkdayjobs.com/en-US/careers/job/1") == "workday"
    assert B.adapter_for("https://jobs.lever.co/acme/1/apply") == "lever"
    assert B.adapter_for("https://careers.example.org/apply") == "generic"
    assert B.adapter_for("https://www.linkedin.com/comm/jobs/view/4469464525") == "linkedin"
    assert B.adapter_for("https://ca.indeed.com/rc/clk/dl?jk=abc") == "indeed"
    assert B.adapter_for("https://www.adzuna.ca/details/5947843721?utm_medium=api") == "adzuna"
    assert B.resolve_listing_url("https://boards.greenhouse.io/acme/jobs/1") == "https://boards.greenhouse.io/acme/jobs/1"


def _settings(**kw):
    base = dict(mode="autonomous", autonomous_authorized_at=datetime(2026, 1, 1), permissions={"fill_forms": True, "submit_applications": True},
                rules={}, paused=False, emergency_stop=False)
    return SimpleNamespace(**{**base, **kw})


def test_may_submit_requires_every_gate():
    assert R.may_submit(_settings(), "mock") == (True, "")
    assert not R.may_submit(_settings(mode="assisted"), "mock")[0]
    assert not R.may_submit(_settings(autonomous_authorized_at=None), "mock")[0]
    assert not R.may_submit(_settings(permissions={"fill_forms": True}), "mock")[0]
    assert not R.may_submit(_settings(), "workday")[0]  # real portals are opt-in per adapter
    assert R.may_submit(_settings(rules={"allowed_portals": ["mock", "greenhouse"]}), "greenhouse")[0]


def _job(**kw):
    base = dict(company="Acme", status="active", match_score=85.0, employment_type="full-time", work_mode="remote", industry="Software",
                salary_max=150000.0, salary_period="year", match={}, flags={})
    return SimpleNamespace(**{**base, **kw})


def test_rule_evaluation():
    rules = AgentRules(min_match_score=70, min_salary=100000, excluded_companies=["Globex Corp."], remote_only=True, employment_types=["full-time"])
    assert R.evaluate_job(rules, _job(), {})["eligible"]
    assert not R.evaluate_job(rules, _job(match_score=60.0), {})["eligible"]
    assert not R.evaluate_job(rules, _job(company="GLOBEX corp"), {})["eligible"]
    assert not R.evaluate_job(rules, _job(work_mode="onsite"), {})["eligible"]
    assert not R.evaluate_job(rules, _job(salary_max=80000.0), {})["eligible"]
    assert not R.evaluate_job(rules, _job(employment_type="contract"), {})["eligible"]
    unknown = R.evaluate_job(rules, _job(salary_max=None), {})
    assert unknown["eligible"] and "salary is not stated" in unknown["approval_reasons"]
    scam = R.evaluate_job(rules, _job(status="suspicious", flags={"fraud_score": 80, "fraud_reasons": ["asks_for_payment"]}), {})
    assert not scam["eligible"]
    inj = R.evaluate_job(rules, _job(flags={"content_flags": ["prompt_injection_suspected"]}), {})
    assert inj["approval_reasons"]


def test_schedule_window():
    sched = {"enabled": True, "days": [0, 1, 2, 3, 4], "start_hour": 9, "end_hour": 17, "timezone": "UTC"}
    assert R.within_schedule(sched, datetime(2026, 12, 2, 10, 0))  # Wednesday
    assert not R.within_schedule(sched, datetime(2026, 12, 2, 20, 0))
    assert not R.within_schedule(sched, datetime(2026, 12, 5, 10, 0))  # Saturday
    assert not R.within_schedule({**sched, "enabled": False}, datetime(2026, 12, 2, 10, 0))


def test_email_classification():
    c = MC.classify_email("Thank you for applying to Acme", "We have received your application for the Data Analyst position.", "no-reply@acme.com")
    assert c["category"] == "confirmation"
    c = MC.classify_email("Update on your application", "Unfortunately, we have decided to move forward with other candidates.", "talent@acme.com")
    assert c["category"] == "rejection"
    c = MC.classify_email("Interview invitation", "We would like to schedule an interview with you on December 10, 2026 at 2:00 PM.", "hr@acme.com")
    assert c["category"] == "interview"
    iv = MC.extract_interview("We would like to schedule an interview on December 10, 2026 at 2:00 PM via Zoom.", datetime(2026, 12, 3))
    assert iv["at"].startswith("2026-12-10T14:00")
    assert MC.classify_email("50% off pizza tonight", "Order now", "deals@pizza.example")["category"] == "other"


def test_parse_job_alert_layouts():
    indeed = """Indeed Job Alert
New jobs at Acme
Jobs 1-2 of 2 new jobs
See matching results on Indeed: https://ca.indeed.com/jobs?q=billing
Billing Analyst
ACME LOGISTICS INC. - Mississauga, ON
$55,000–$65,000 a year
Prepare invoices, reconcile accounts - and resolve billing disputes with customers.
4 days ago
https://ca.indeed.com/rc/clk/dl?jk=aaa111&from=ja
Accounts Receivable Clerk
Northwind - Toronto, ON
2 days ago
https://ca.indeed.com/rc/clk/dl?jk=bbb222&from=ja
Manage job alerts: https://subscriptions.indeed.com?token=x"""
    jobs = MC.parse_job_alert(indeed)
    assert [(j["title"], j["company"], j["location"]) for j in jobs] == [
        ("Billing Analyst", "ACME LOGISTICS INC.", "Mississauga, ON"), ("Accounts Receivable Clerk", "Northwind", "Toronto, ON")]
    linkedin = """View similar jobs you may be interested in
Billing Coordinator (Remote)
Contoso Waste
London, ON
6 school alumni
View job: https://www.linkedin.com/comm/jobs/view/4469464525/?trackingId=abc
---------------------------------------------------------
Procurement AP Administrator
Fabrikam
Mississauga, ON
Apply with resume & profile
View job: https://www.linkedin.com/comm/jobs/view/4482785929/?trackingId=def
---------------------------------------------------------"""
    jobs = MC.parse_job_alert(linkedin)
    assert [(j["title"], j["company"], j["location"], j["site"]) for j in jobs] == [
        ("Billing Coordinator (Remote)", "Contoso Waste", "London, ON", "linkedin"),
        ("Procurement AP Administrator", "Fabrikam", "Mississauga, ON", "linkedin")]
    assert jobs[0]["url"] == "https://www.linkedin.com/comm/jobs/view/4469464525"


def test_wilson_interval_and_small_sample_guard():
    lo, hi = analytics.wilson(1, 2)
    assert lo < 0.2 and hi > 0.8  # two applications say almost nothing
    assert analytics.MIN_SAMPLE >= 8
    seg = analytics._seg("x", 3, 2, 1)
    assert seg["enough_data"] is False


def test_model_catalog_is_permissive_and_sized():
    assert all(m["license"] in ("Apache-2.0", "MIT") for m in catalog.CATALOG)
    small = catalog.recommend(8, False)
    big = catalog.recommend(64, True)
    assert small["reason"] != big["reason"]
    by = {m["name"]: m for m in catalog.CATALOG}
    assert by[small["reason"]]["min_ram_gb"] <= 8


def test_review_profiles_are_labelled_simulated():
    assert {"generic", "workday", "greenhouse", "lever", "icims", "taleo"} <= set(RV.PROFILES)
    assert "simulat" in RV.DISCLAIMER.lower() and "does not have access" in RV.DISCLAIMER


def test_role_fit_keeps_off_target_jobs_under_threshold():
    from jobbr import matching as M
    targets = ["Billing Analyst"]
    for title in ["Accounts Receivable Escalations Analyst", "Revenue Enablement Coordinator", "Billing Specialist (1 year contract)",
                  "Senior Financial Analyst, FP&A", "Collections Specialist"]:
        assert M.role_fit(title, targets)[0], title
    for title in ["Recreation Therapy Assistant", "Registered Massage Therapist", "Senior Cybersecurity Specialist, Incident Response",
                  "Executive Assistant", "Senior Account Executive", "Fraud Analyst"]:
        assert not M.role_fit(title, targets)[0], title

    profile = {"experience": [{"title": "Billing Coordinator", "bullets": ["Prepared invoices in Excel"]}],
               "skills": [{"name": "communication"}, {"name": "excel"}]}
    prefs = {"desired_titles": targets, "locations": ["Toronto"], "work_modes": ["hybrid"]}
    def job(title):
        return SimpleNamespace(title=title, description="Strong communication and Excel skills.", location="Toronto, ON",
                               work_mode="onsite", salary_min=None, salary_max=None, salary_period="", salary_currency="",
                               analysis=None)
    off = M.build_report(job("Recreation Therapy Assistant"), profile, prefs)
    assert off["overall"]["score"] <= M.OFF_TARGET_CAP and not off["role_fit"]["fits"]
    on = M.build_report(job("Accounts Receivable Specialist"), profile, prefs)
    assert on["role_fit"]["fits"]
    # Semantic similarity does not separate lines of work well enough to override the title (sales postings read as close).
    capped = M.build_report(job("Senior Account Executive"), profile, prefs, semantic=0.66, engine="ollama:bge-m3")
    assert not capped["role_fit"]["fits"] and capped["overall"]["score"] <= M.OFF_TARGET_CAP


def test_remote_roles_restricted_to_another_country():
    from jobbr import matching as M
    prefs = {"locations": ["Mississauga"], "work_modes": ["remote", "hybrid"], "salary_currency": "CAD"}
    def loc(where):
        return M.score_location(SimpleNamespace(location=where, work_mode="remote"), prefs)["score"]
    for where in ["UK - Remote", "Remote, USA", "France | Remote", "Costa Rica - Remote", "Texas - Remote"]:
        assert loc(where) <= 20, where
    for where in ["Remote", "Remote (Canada)", "Remote (United States | Canada)", "Remote or Mississauga", "Worldwide",
                  "Toronto, Canada (Remote); United States (Remote)", ""]:
        assert loc(where) == 100, where


def test_embed_batches_requests(monkeypatch):
    from jobbr.ai import embeddings as EM
    calls = []
    class FakeOllama:
        def status(self): return {"running": True}
        def has(self, m): return True
        def embed(self, model, texts):
            calls.append(len(texts)); return [[1.0, 0.0] for _ in texts]
    llm = SimpleNamespace(models={"embed": "bge-m3"}, ollama=FakeOllama())
    vecs, engine = EM.embed([f"t{i}" for i in range(40)], llm)
    assert engine == "ollama:bge-m3" and len(vecs) == 40 and max(calls) <= EM.EMBED_BATCH


def test_country_locked_remote_role_held_under_threshold():
    from jobbr import matching as M
    profile = {"experience": [{"title": "Billing Coordinator", "bullets": ["Prepared invoices"]}], "skills": [{"name": "excel"}]}
    prefs = {"desired_titles": ["Billing Analyst"], "locations": ["Mississauga"], "work_modes": ["remote"], "salary_currency": "CAD"}
    job = SimpleNamespace(title="Billing Analyst", description="Excel.", location="Remote, USA", work_mode="remote",
                          salary_min=None, salary_max=None, salary_period="", salary_currency="", analysis=None)
    assert M.build_report(job, profile, prefs)["overall"]["score"] <= M.OFF_TARGET_CAP
    job.location = "Remote (Canada)"
    assert M.build_report(job, profile, prefs)["overall"]["score"] > M.OFF_TARGET_CAP
