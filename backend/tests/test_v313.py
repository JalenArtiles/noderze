"""Residency and mostly-summer date ranges in internship postings, and the red "new" counts in the sidebar (v3.13)."""
import pytest
from fastapi.testclient import TestClient

from app.services.internships import InternInput, evaluate, residency_of, term_of

GUIDEPOINT = """GuidePoint Security is a cybersecurity solutions provider. This is a part-time, remote paid internship
($20/hr) that runs for 12 weeks from May 17 - August 4, with an optional in-person onboarding in either Reston, VA or
Tampa, FL during the first week.
Requirements:
Be located in New England, or be willing to relocate there for follow-on full-time hire
Be physically located within the United States for the entire internship
Work 29 hrs/wk during standard business hours supporting the Eastern Time Zone
This position is not available for candidates living in the following states: Alaska, California, Hawaii, New Mexico,
New York, Oregon, Washington and Wyoming."""


def test_guidepoint_new_england_summer_internship_is_filtered_out():
    r = evaluate(InternInput(title="Sales & Strategic Account Development Intern - GPSU/NE", description=GUIDEPOINT,
                             location_text="Remote", company_category="cybersecurity",
                             company_name="GuidePoint Security"))
    checks = {c["key"]: c for c in r["checks"]}
    assert r["status"] == "out"
    assert checks["term"]["state"] == "fail" and "May to Aug" in checks["term"]["detail"]
    assert checks["where"]["state"] == "fail" and "New England" in checks["where"]["detail"]
    assert "Be located in New England" in checks["where"]["evidence"]


@pytest.mark.parametrize("text,status", [
    ("Our office is located in Boston, MA.", "none"),
    ("Candidates must be located in the United States.", "none"),
    ("The team is based in New York.", "none"),
    ("Must reside in Arizona or California.", "ok"),
    ("This role is open to candidates located in Texas, Oklahoma or Colorado.", "outside"),
    ("Must be based in the Pacific Northwest or willing to relocate.", "outside"),
    ("This position is not available for candidates living in the following states: Arizona, California.", "excluded"),
    ("This position is not available for candidates living in the following states: Alaska, California.", "none"),
])
def test_residency(text, status):
    assert residency_of(text).status == status


def test_mostly_summer_range_fails_but_spring_range_passes():
    assert term_of("Intern", "Internship dates: May 26, 2027 - August 14, 2027.").status == "summer"
    assert term_of("Intern", "The internship runs from May 17 - August 4.").status == "summer"
    assert term_of("Intern", "The internship runs from January 12, 2027 through May 8, 2027.").status == "spring"


@pytest.fixture(scope="module")
def client():
    from app.db import Base, SessionLocal, engine
    Base.metadata.drop_all(engine)
    with engine.begin() as c:
        for t in ("prospects", "email_replies", "question_answers", "page_seen"):
            c.exec_driver_sql(f"DROP TABLE IF EXISTS {t}")
    Base.metadata.create_all(engine)
    import scripts.seed_db as seed_db
    db = SessionLocal()
    seed_db.seed(db)
    db.close()
    from app.main import app
    with TestClient(app) as c:
        c.headers["X-Agent-Token"] = "test-token"
        yield c


def _intern(db, company, title, desc, location="Remote"):
    from app.models import Job
    from app.services.intern_jobs import alert_new, evaluate_job
    job = Job(company_id=company.id, title=title, description_text=desc, location_text=location,
              url=f"https://example.com/{title}", source="manual", fingerprint=f"t313:{title}")
    db.add(job)
    db.flush()
    evaluate_job(db, job, prof_data={}, ledger=[])
    alert_new(db, job)
    db.commit()
    return job


def test_sidebar_counts_new_qualifying_internships_per_list_and_clear_on_open(client):
    from app.db import SessionLocal
    from app.models import Company
    db = SessionLocal()
    co = db.query(Company).first()
    co.category = "cybersecurity"
    ok = ("Paid internship, $22 per hour, 20 hours a week, remote. Runs spring 2027, January to May. "
          "Work with SIEM, threat detection, incident response and vulnerability scanning.")
    _intern(db, co, "Cybersecurity Intern", ok)
    _intern(db, co, "Sales Development Intern", ok.replace("SIEM, threat detection", "prospecting"))
    _intern(db, co, "Security Operations Intern", GUIDEPOINT)  # filtered out: never counted
    db.close()
    c = client.get("/api/updates").json()["new_by_page"]
    assert c["internships"] == 1 and c["sales-internships"] == 1
    after = client.post("/api/seen/internships", json={}).json()
    assert after["internships"] == 0 and after["sales-internships"] == 1
    assert client.post("/api/seen/nope", json={}).status_code == 404


def test_applications_count_a_closed_posting_and_clear_on_open(client):
    from app.db import SessionLocal
    from app.models import Application, Job
    client.post("/api/seen/applications", json={})
    db = SessionLocal()
    job = db.query(Job).filter(Job.is_active.is_(True)).first()
    db.add(Application(job_id=job.id, stage="applied"))
    db.commit()
    assert client.get("/api/updates").json()["new_by_page"]["applications"] == 0
    job.is_active = False  # a scan finds the posting gone
    db.commit()
    db.close()
    assert client.get("/api/updates").json()["new_by_page"]["applications"] == 1
    assert client.post("/api/seen/applications", json={}).json()["applications"] == 0
