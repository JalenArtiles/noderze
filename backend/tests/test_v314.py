"""Follow up: applications and outreach emails with no real answer, with a note ready to send."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    import app.models  # noqa: F401
    from app.db import Base, SessionLocal, engine
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    import scripts.seed_db as seed_db
    db = SessionLocal()
    seed_db.seed(db)
    db.close()
    from app.main import app
    with TestClient(app) as c:
        c.headers["X-Agent-Token"] = "test-token"
        yield c


def _app(db, company: str, title: str, days_ago: int, active: bool = True):
    from app.models import Application, Company, Job
    from app.util import slugify, today
    c = Company(name=company, slug=slugify(company))
    db.add(c)
    db.flush()
    j = Job(company_id=c.id, title=title, fingerprint=f"fu-{slugify(company)}-{days_ago}", is_active=active,
            url=f"https://example.com/{slugify(company)}")
    db.add(j)
    db.flush()
    a = Application(job_id=j.id, stage="applied", date_applied=today() - timedelta(days=days_ago),
                    follow_up_date=today() - timedelta(days=days_ago - 5))
    db.add(a)
    db.flush()
    return c, j, a


def test_auto_reply():
    from app.services.followups import is_auto_reply
    assert is_auto_reply("Automatic reply: Spring IT intern question")
    assert is_auto_reply("Out of Office: back Monday")
    assert is_auto_reply("Auto-Reply: thanks")
    assert not is_auto_reply("Re: Spring IT intern question")


def test_short_title():
    from app.services.followups import _short_title
    assert _short_title("Spring 2027 FOX Technology Internship Program - Tempe, AZ") == \
        "Spring 2027 FOX Technology Internship Program"
    assert _short_title("Data Engineering Intern (Remote)") == "Data Engineering Intern"


def test_follow_ups(client):
    from app.db import SessionLocal
    from app.models import EmailReply, Prospect
    from app.util import now
    db = SessionLocal()
    c1, _, a1 = _app(db, "Foxtrot Media", "Spring Technology Internship - Tempe, AZ", 30)
    db.add(Prospect(company_id=c1.id, company_name=c1.name, channel="linkedin", status="sent", kind="applied",
                    application_id=a1.id, sent_at=now() - timedelta(days=6),
                    followup="Thanks for connecting!\n\nA little about me: I'm a senior at ASU in Applied Computing.\n\nThanks"))
    c2, _, a2 = _app(db, "Guidepost Labs", "Cyber Internship", 48, active=False)
    c3, _, a3 = _app(db, "Recent Co", "Data Intern", 5)  # too soon
    c4, _, a4 = _app(db, "Answered Co", "IT Intern", 30)  # they wrote back
    db.add(EmailReply(message_id="fu-int", company_id=c4.id, application_id=a4.id, kind="interview",
                      subject="Interview availability", received_at=now() - timedelta(days=2)))
    c5, _, a5 = _app(db, "Received Co", "Ops Intern", 30)  # only "we got your application"
    db.add(EmailReply(message_id="fu-conf", company_id=c5.id, application_id=a5.id, kind="confirmation",
                      subject="Thank you for applying", received_at=now() - timedelta(days=29)))
    c6, _, a6 = _app(db, "Skipped Co", "Sales Intern", 30)  # you skipped outreach for it
    db.add(Prospect(company_id=c6.id, company_name=c6.name, channel="linkedin", status="skipped", kind="applied",
                    application_id=a6.id))
    # A cold outreach email that only got an automatic reply.
    from app.models import Company
    court = Company(name="Example Court", slug="example-court")
    db.add(court)
    db.flush()
    auto = EmailReply(message_id="fu-auto", company_id=court.id, kind="outreach",
                      subject="Automatic reply: Spring IT intern question", received_at=now() - timedelta(days=9))
    db.add(auto)
    db.flush()
    db.add(Prospect(company_id=court.id, company_name=court.name, channel="email", status="replied",
                    email="jobs@court.example.gov", subject="Spring IT intern question",
                    sent_at=now() - timedelta(days=9), reply_id=auto.id))
    db.commit()
    db.close()

    data = client.get("/api/replies").json()["follow_ups"]
    due = {f["company"]: f for f in data["due"]}
    upcoming = {f["company"] for f in data["upcoming"]}
    assert {"Foxtrot Media", "Guidepost Labs", "Received Co", "Example Court"} <= set(due)
    assert "Recent Co" in upcoming
    assert "Answered Co" not in due and "Answered Co" not in upcoming
    assert "Skipped Co" not in due

    fox = due["Foxtrot Media"]
    assert fox["outreach"] == "pending" and "hasn't been accepted" in fox["how"]
    assert "Spring Technology Internship at Foxtrot Media" in fox["draft"]["body"]
    assert "I'm a senior at ASU in Applied Computing." in fox["draft"]["body"]
    assert "Tempe, AZ" not in fox["draft"]["subject"]
    assert len(fox["draft"]["linkedin"]) <= 300
    assert "—" not in fox["draft"]["body"]  # no em dashes
    assert "posting has come down" in due["Guidepost Labs"]["draft"]["body"]
    court_item = due["Example Court"]
    assert court_item["outreach"] == "auto_reply" and court_item["draft"]["subject"] == "Re: Spring IT intern question"

    # "I sent it": logged on the application, and back in a week if there's still no answer.
    r = client.post(f"/api/follow-ups/{fox['key']}/done", json={"how": "email"}).json()
    assert "Foxtrot Media" not in {f["company"] for f in r["due"]}
    later = next(f for f in r["upcoming"] if f["company"] == "Foxtrot Media")
    assert later["follow_ups_sent"] == 1 and later["touches"][-1]["what"] == "Followed up by email"

    r = client.post(f"/api/follow-ups/{court_item['key']}/later", json={}).json()
    assert "Example Court" in {f["company"] for f in r["upcoming"]}
    r = client.post(f"/api/follow-ups/{due['Guidepost Labs']['key']}/stop", json={}).json()
    assert "Guidepost Labs" not in {f["company"] for f in r["due"] + r["upcoming"]}
    assert client.post("/api/follow-ups/x9/done", json={}).status_code == 404


def test_auto_reply_does_not_mark_outreach_answered(client):
    from app.db import SessionLocal
    from app.models import Company, Prospect
    from app.services import replies as RP
    from app.util import now
    db = SessionLocal()
    c = Company(name="Auto Reply Agency", slug="auto-reply-agency")
    db.add(c)
    db.flush()
    p = Prospect(company_id=c.id, company_name=c.name, channel="email", status="sent", email="hr@agency.example.gov",
                 subject="Internship question", sent_at=now() - timedelta(days=1))
    db.add(p)
    db.commit()
    RP.import_items(db, [{"id": "auto-1", "from": "HR <hr@agency.example.gov>",
                          "subject": "Automatic reply: Internship question", "snippet": "I'm out of the office",
                          "date": datetime.now(timezone.utc).isoformat()}])
    db.commit()
    db.refresh(p)
    assert p.status == "sent"
    RP.import_items(db, [{"id": "real-1", "from": "HR <hr@agency.example.gov>",
                          "subject": "Re: Internship question", "snippet": "Thanks for reaching out, we do have",
                          "date": datetime.now(timezone.utc).isoformat()}])
    db.commit()
    db.refresh(p)
    assert p.status == "replied"
    db.close()


def test_draft_is_one_paragraph_signed_with_name():
    from datetime import date
    from app.services.followups import draft_for_application
    prof = {"name": "Test Person", "education": [{"degree": "B.S. Applied Computing", "school": "Arizona State University"}],
            "degree_short": "Applied Computing"}
    d = draft_for_application(prof, "Acme", "Spring Intern - Tempe, AZ", date(2026, 11, 3), False, None, 0)
    greeting, para, signoff = d["body"].split("\n\n")
    assert greeting == "Hi there," and "\n" not in para and signoff == "Thank you,\nTest Person"
    assert "B.S." not in d["body"]


def test_send(client, monkeypatch):
    import smtplib
    from app.config import settings
    from app.db import SessionLocal
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, *a): pass
        def send_message(self, m): sent.append(m)

    db = SessionLocal()
    _, _, a = _app(db, "Sendable Co", "Network Intern", 30)
    db.commit()
    key = f"a{a.id}"
    db.close()
    monkeypatch.setattr(settings, "gmail_address", "")
    r = client.post(f"/api/follow-ups/{key}/send", json={"to": "rec@sendable.example.com", "subject": "S", "body": "B"})
    assert r.status_code == 400 and "app password" in r.json()["detail"]
    monkeypatch.setattr(settings, "gmail_address", "me@example.com")
    monkeypatch.setattr(settings, "gmail_app_password", "abcd")
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    assert client.post(f"/api/follow-ups/{key}/send", json={"to": "not an email", "subject": "S", "body": "B"}).status_code == 400
    r = client.post(f"/api/follow-ups/{key}/send", json={"to": "rec@sendable.example.com", "subject": "Following up",
                                                         "body": "Hi there,\n\nHello.\n\nThank you,\nMe"})
    assert r.status_code == 200 and len(sent) == 1
    assert sent[0]["To"] == "rec@sendable.example.com" and sent[0]["Subject"] == "Following up"
    item = next(f for f in r.json()["upcoming"] if f["company"] == "Sendable Co")
    assert item["email"] == "rec@sendable.example.com"  # remembered for the next follow-up
    assert item["touches"][-1]["what"] == "Followed up by email to rec@sendable.example.com"


def test_found_contact_fills_the_card_and_is_marked_sent(client, monkeypatch):
    import smtplib
    from app.config import settings
    from app.db import SessionLocal
    from app.models import Prospect
    from app.services import outreach

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, *a): pass
        def send_message(self, m): pass

    db = SessionLocal()
    c, _, a = _app(db, "Found Contact Co", "Spring Tech Intern", 30)
    db.commit()
    assert any(x["application_id"] == a.id for x in outreach.follow_ups_need_email(db))
    outreach.import_items(db, [{"company": "Found Contact Co", "name": "Pat Doe", "title": "Campus Recruiter",
                                "email": "Pat.Doe@found.example.com", "application_id": a.id, "kind": "applied",
                                "follow_up_contact": True, "source_url": "https://found.example.com/careers",
                                "why": "Runs campus recruiting"}], batch="2026-12-03")
    db.commit()
    p = db.scalar(__import__("sqlalchemy").select(Prospect).where(Prospect.application_id == a.id))
    assert p.status == "found" and p.batch == outreach.FOLLOW_UP_BATCH
    assert not any(x["application_id"] == a.id for x in outreach.follow_ups_need_email(db))
    db.close()

    item = next(f for f in client.get("/api/follow-ups").json()["due"] if f["company"] == "Found Contact Co")
    assert item["email"] == "pat.doe@found.example.com" and item["contact"]["name"] == "Pat Doe"
    assert item["draft"]["body"].startswith("Hi Pat,")
    assert "found an address for Pat Doe" in item["how"]
    assert [t["what"] for t in item["touches"]] == ["Applied"]
    assert "found" not in {p["status"] for p in client.get("/api/prospects").json().get("items", [])
                           if p.get("company_name") == "Found Contact Co" and p["status"] in ("ready", "drafted")}

    monkeypatch.setattr(settings, "gmail_address", "me@example.com")
    monkeypatch.setattr(settings, "gmail_app_password", "abcd")
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    r = client.post(f"/api/follow-ups/{item['key']}/send",
                    json={"to": item["email"], "subject": "Following up", "body": "Hi there,\n\nHello.\n\nThank you,\nMe"})
    assert r.status_code == 200
    after = next(f for f in r.json()["upcoming"] if f["company"] == "Found Contact Co")
    assert [t["what"] for t in after["touches"]] == ["Applied", "Followed up by email to pat.doe@found.example.com"]
    db = SessionLocal()
    p = db.scalar(__import__("sqlalchemy").select(Prospect).where(Prospect.application_id == a.id))
    assert p.status == "sent" and p.sent_at is not None
    db.close()
