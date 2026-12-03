"""Test harness: isolated data dir, inline task queue, and a real HTTP server for browser tests."""
import os
import shutil
import socket
import tempfile
import threading
import time

_TMP = tempfile.mkdtemp(prefix="jobbr-test-")


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


PORT = _free_port()
os.environ.update({
    "JOBBR_DATA_DIR": _TMP, "JOBBR_DATABASE_URL": "", "JOBBR_REDIS_URL": "", "JOBBR_INLINE_WORKER": "false",
    "JOBBR_API_URL": f"http://127.0.0.1:{PORT}", "JOBBR_OLLAMA_URL": "http://127.0.0.1:9", "JOBBR_SOURCE_MIN_INTERVAL_S": "0",
})
if os.path.isdir("/opt/pw-browsers"):
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/opt/pw-browsers")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from jobbr import queue  # noqa: E402
from jobbr.main import app  # noqa: E402

queue.SYNC = True

RESUME = """Maya Okafor
Toronto, ON | maya.okafor@example.com | (416) 555-0188 | linkedin.com/in/mayaokafor

SUMMARY
Backend engineer with 8 years of experience building data-heavy services in Python.

EXPERIENCE
Senior Software Engineer, Brightline Freight
Toronto, ON
Jan 2020 - Present
- Designed REST APIs in Python and FastAPI serving 4 million requests per day
- Migrated services to Kubernetes on AWS, cutting deployment time by 60%
- Mentored 5 engineers and led design reviews
- Built SQL dashboards in Tableau for the operations team

Software Engineer, Lakeshore Analytics
Toronto, ON
Jun 2016 - Dec 2019
- Built ETL pipelines with Python, PostgreSQL and Airflow
- Wrote SQL reports and Excel models used by 30 analysts

EDUCATION
Bachelor of Science in Computer Science, University of Toronto, 2016

SKILLS
Python, PostgreSQL, SQL, Kubernetes, AWS, Docker, FastAPI, Tableau, Excel, Airflow, Git
"""


@pytest.fixture(scope="session", autouse=True)
def _cleanup():
    yield
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def api():
    with TestClient(app) as c:  # runs migrations via lifespan
        yield c


_n = 0


def make_user(api_client) -> TestClient:
    """A fresh signed-in client with its own account."""
    global _n
    _n += 1
    from jobbr.api import core

    core._attempts.clear()
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": f"user{_n}-{time.time_ns()}@example.com", "password": "correct horse battery", "name": "Maya Okafor"})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture()
def client(api):
    return make_user(api)


def load_profile(c: TestClient) -> dict:
    r = c.post("/api/profile/import", files={"file": ("resume.txt", RESUME.encode(), "text/plain")})
    assert r.status_code == 200, r.text
    parsed = r.json()["parsed"]
    r = c.put("/api/profile", json={"data": parsed, "preferences": {"desired_titles": ["Backend Engineer", "Data Analyst"], "locations": ["Toronto, ON"],
                                                                     "work_modes": ["remote", "hybrid"], "salary_min": 70000, "salary_currency": "CAD"}})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def ready(client):
    """Signed-in user with a profile and discovered (mock portal) jobs."""
    load_profile(client)
    r = client.post("/api/discovery/run")
    assert r.status_code == 200, r.text
    return client


@pytest.fixture(scope="session")
def live_server(api):
    """The same app over real HTTP so Chromium can reach the simulated employer portal."""
    import uvicorn

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning", lifespan="off"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield f"http://127.0.0.1:{PORT}"
    server.should_exit = True
    th.join(timeout=5)


def job_by(c: TestClient, external: str, view: str = "all") -> dict:
    items = c.get(f"/api/jobs?view={view}&page_size=100").json()["items"]
    for j in items:
        if external in (j.get("url") or "") or external in (j.get("apply_url") or ""):
            return j
    raise AssertionError(f"job {external} not in {[j['title'] for j in items]}")
