"""Follow-ups: applications and outreach emails that haven't had a real answer, and when to nudge each one.

An application is due two weeks after you applied, once five days have passed since your last touch (the
application itself, a LinkedIn note, an outreach email or a follow-up you marked as sent). An email you sent from
Outreach is due a week after it went out. "Application received" emails and automatic replies ("Automatic reply:",
"Out of office") don't count as an answer. Interviews, assessments, rejections, offers and real replies do, and
take the item off the list.

Each item comes with a short follow-up email and a LinkedIn version, written from your profile and the note you
already sent, so you only have to pick the person and send it. Noderze never sends them.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Application, ApplicationEvent, Company, EmailReply, Job, Prospect
from ..util import now, today
from .outreach import FOLLOW_UP_BATCH

APPLIED_WAIT = 14  # days after applying before the first follow-up
TOUCH_GAP = 5  # days after your last touch (note, email, follow-up) before the next one
OUTREACH_WAIT = 7  # days after an outreach email with no answer
LATER_DAYS = 7  # "Remind me later" and "I followed up" both bring it back after this long
MAX_FOLLOW_UPS = 2  # after two follow-ups with no answer, it stops asking
DONE_NOTE = "Followed up"
STOP_NOTE = "No more follow-ups"
ANSWERS = ("interview", "assessment", "offer", "rejection", "outreach", "linkedin")
AUTO_REPLY = re.compile(r"^\s*(?:automatic reply|auto(?:matic)?[- ]?(?:reply|response)|out of (?:the )?office|"
                        r"autoreply|away from (?:the )?office)\b", re.I)
NOTE_LIMIT = 300  # a LinkedIn message to someone you're connected with; connection notes are cut to 200


def is_auto_reply(subject: str | None) -> bool:
    return bool(AUTO_REPLY.search(subject or ""))


def real_answer(r: EmailReply) -> bool:
    return r.kind in ANSWERS and not is_auto_reply(r.subject)


def _d(v: date | datetime | None) -> date | None:
    return v.date() if isinstance(v, datetime) else v


def _when(d: date) -> str:
    return f"{d.strftime('%B')} {d.day}"


def _short_title(title: str) -> str:
    """'Spring 2027 FOX Technology Internship Program - Tempe, AZ' -> 'Spring 2027 FOX Technology Internship Program'."""
    t = re.sub(r"\s+[-|]\s+[^-|]*,\s*[A-Z]{2}\s*$", "", (title or "").strip())
    return re.sub(r"\s*\((?:remote|hybrid|onsite)\)\s*$", "", t, flags=re.I) or title


def _about(prof: dict, p: Prospect | None) -> str:
    """One or two sentences about you: the ones your outreach note already used, so the story stays the same."""
    for text in (p.followup if p else None, p.email_body if p else None):
        m = re.search(r"A little about me:\s*(.+?)(?:\n\s*\n|$)", text or "", re.S)
        if m:
            s = " ".join(m.group(1).split())
            return s[0].upper() + s[1:]
    degree = prof.get("degree_short") or "Applied Computing"
    grad = prof.get("expected_graduation") or ""
    when = ""
    if re.match(r"^\d{4}-\d{2}$", grad):
        when = f", graduating in {date(int(grad[:4]), int(grad[5:]), 1).strftime('%B %Y')}"
    return f"I'm a senior at Arizona State University studying {degree}{when}."


def _signature(prof: dict) -> str:
    return prof.get("name") or ""


def _first_name(prof: dict) -> str:
    return (prof.get("name") or "").split(" ")[0]


def draft_for_application(prof: dict, company: str, title: str, applied: date, closed: bool,
                          p: Prospect | None, round_no: int, to_name: str | None = None) -> dict:
    short = _short_title(title)
    if round_no == 0:
        opener = (f"I applied to the {short} at {company} on {_when(applied)} and wanted to follow up. "
                  + ("I noticed the posting has come down, so I wanted to ask where things stand."
                     if closed else "I'm still very interested and wanted to ask where things stand."))
    else:
        opener = (f"I wanted to check in once more on my application for the {short} at {company} "
                  f"(applied {_when(applied)}). I'm still very interested.")
    ask = "Is there a timeline for spring decisions, or anything I could send that would help?"
    # One paragraph between the greeting and the sign-off, signed with just your name.
    hi = f"Hi {to_name.split()[0]}," if to_name else "Hi there,"
    body = f"{hi}\n\n{opener} {_about(prof, p)} {ask}\n\nThank you,\n{_signature(prof)}"
    li = (f"Hi! I applied to the {short} at {company} on {_when(applied)} and wanted to follow up. "
          f"I'm still very interested. Is there a timeline for spring decisions? Thanks, {_first_name(prof)}")
    if len(li) > NOTE_LIMIT:
        li = (f"Hi! I applied to {company}'s spring internship on {_when(applied)} and wanted to follow up. "
              f"Is there a timeline for decisions? Thanks, {_first_name(prof)}")
    return {"subject": f"Following up on my {short} application", "body": body, "linkedin": li}


def draft_for_outreach(prof: dict, p: Prospect, sent: date) -> dict:
    subject = p.subject or "Spring internship question"
    body = (f"Hi{(' ' + p.name.split(' ')[0]) if p.name else ' there'},\n\n"
            f"I wanted to follow up on my email from {_when(sent)} about a spring internship. "
            f"I'm still very interested, and I'm happy to send anything that would help.\n\n"
            f"Thank you,\n{_signature(prof)}")
    return {"subject": subject if subject.lower().startswith("re:") else f"Re: {subject}", "body": body,
            "linkedin": None}


def _events(db: Session, app_id: int) -> list[ApplicationEvent]:
    return list(db.scalars(select(ApplicationEvent).where(ApplicationEvent.application_id == app_id,
                                                          ApplicationEvent.kind == "note")
                           .order_by(ApplicationEvent.at)))


def _posting_closed(j: Job) -> bool:
    return not j.is_active


def _outreach_status(p: Prospect | None) -> str | None:
    if not p:
        return None
    if p.status == "connected":
        return "accepted"
    if p.status == "sent":
        return "pending" if p.channel == "linkedin" else "emailed"
    return p.status


def _how(p: Prospect | None, company: str, contact: Prospect | None = None) -> str:
    st = _outreach_status(p)
    if contact and contact.status != "sent":
        who = contact.name or "the recruiting team"
        role = f", {contact.title}," if contact.name and contact.title else ""
        return f"Noderze found an address for {who}{role} at {company}. Check the email and press Send."
    if st == "accepted":
        return "They accepted your LinkedIn invitation: send the LinkedIn message to them."
    if st == "pending" and p and p.sent_at:
        return (f"Your LinkedIn note from {_when(p.sent_at.date())} hasn't been accepted. Try a second person "
                f"(a campus recruiter, or someone on the team you'd join), or email {company}'s recruiting team.")
    return f"Send it to a recruiter at {company}: a campus recruiter is best, then anyone in talent acquisition."


def _application_item(db: Session, a: Application, prof: dict, prospects: list[Prospect], replies: list[EmailReply]):
    j: Job | None = db.get(Job, a.job_id)
    if j is None or j.company is None:
        return None
    c: Company = j.company
    applied = a.date_applied or _d(a.updated_at)
    if not applied:
        return None
    mine = [p for p in prospects if p.application_id == a.id] or \
           [p for p in prospects if p.company_id == c.id and p.kind == "applied"]
    answers = [r for r in replies if (r.application_id == a.id or (r.application_id is None and r.company_id == c.id))
               and real_answer(r) and (_d(r.received_at) or applied) >= applied]
    answers += [r for p in mine if p.status == "replied" and p.reply_id
                for r in [db.get(EmailReply, p.reply_id)] if r and not is_auto_reply(r.subject)]
    if answers:
        return None
    if mine and all(p.status == "skipped" for p in mine):
        return None  # you chose not to reach out about this one on the Outreach page
    events = _events(db, a.id)
    if any((e.note or "").startswith(STOP_NOTE) for e in events):
        return None
    done = [e for e in events if (e.note or "").startswith(DONE_NOTE)]
    if len(done) >= MAX_FOLLOW_UPS:
        return None
    touches = [("Applied", applied)]
    touches += [(("LinkedIn note" if p.channel == "linkedin" else "Outreach email") + " sent", _d(p.sent_at))
                for p in mine if p.sent_at and p.batch != FOLLOW_UP_BATCH]  # those are logged as follow-ups
    touches += [("Followed up" + (e.note[len(DONE_NOTE):] if e.note else ""), _d(e.at)) for e in done]
    touches.sort(key=lambda t: t[1])
    last = touches[-1][1]
    due_on = max(applied + timedelta(days=APPLIED_WAIT), last + timedelta(days=TOUCH_GAP))
    if a.follow_up_date and a.follow_up_date > due_on:
        due_on = a.follow_up_date
    linkedin = [x for x in mine if x.channel == "linkedin"]
    p = next((x for x in linkedin if x.status in ("sent", "connected")), linkedin[0] if linkedin else None)
    contact = next((x for x in mine if x.channel == "email" and x.email and x.status != "bounced"), None)
    from .logos import site
    from .outreach import recruiter_searches
    closed = _posting_closed(j)
    return {
        "key": f"a{a.id}", "type": "application", "application_id": a.id, "company": c.name,
        "company_website": site(c), "title": j.title, "posting_url": j.url, "posting_closed": closed,
        "applied": applied.isoformat(), "days_waiting": (today() - applied).days,
        "last_touch": last.isoformat(), "due_on": due_on.isoformat(), "due": due_on <= today(),
        "touches": [{"what": w, "on": d.isoformat()} for w, d in touches],
        "follow_ups_sent": len(done), "outreach": _outreach_status(p),
        "email": (c.data or {}).get("follow_up_email") or (contact.email if contact else None),
        "how": _how(p, c.name, contact),
        "contact": {"name": contact.name, "title": contact.title, "email": contact.email,
                    "source_url": contact.source_url, "why": contact.why} if contact else None,
        "linkedin_profile": p.linkedin_url if p and p.linkedin_url and "/in/" in p.linkedin_url else None,
        "searches": recruiter_searches(c.name),
        "draft": draft_for_application(prof, c.name, j.title, applied, closed, p, len(done),
                                       contact.name if contact and contact.status == "found" else None),
    }


def _outreach_state(c: Company | None, p: Prospect) -> dict:
    return ((c.data or {}).get("follow_ups") or {}).get(str(p.id), {}) if c else {}


def _only_auto_reply(db: Session, p: Prospect) -> EmailReply | None:
    """For an outreach email marked answered: the automatic reply, when that's all that came back."""
    rows = [db.get(EmailReply, p.reply_id)] if p.reply_id else list(db.scalars(select(EmailReply).where(
        EmailReply.company_id == p.company_id, EmailReply.kind.in_(ANSWERS))))
    rows = [r for r in rows if r is not None and (not p.sent_at or not r.received_at or r.received_at >= p.sent_at - timedelta(hours=1))]
    if rows and all(is_auto_reply(r.subject) for r in rows):
        return rows[0]
    return None


def _outreach_item(db: Session, p: Prospect, prof: dict):
    """An email you sent from Outreach (not about an application) that got no answer, or only an automatic reply."""
    if p.channel != "email" or not p.sent_at or p.application_id:
        return None
    auto_r = None
    if p.status == "replied":
        auto_r = _only_auto_reply(db, p)
        if auto_r is None:
            return None
    elif p.status != "sent":
        return None
    c = db.get(Company, p.company_id) if p.company_id else None
    st = _outreach_state(c, p)
    if st.get("stopped") or st.get("count", 0) >= MAX_FOLLOW_UPS:
        return None
    sent = p.sent_at.date()
    touches = [("Outreach email sent", sent)] + [("Followed up", date.fromisoformat(d)) for d in st.get("done", [])]
    last = touches[-1][1]
    due_on = last + timedelta(days=OUTREACH_WAIT)
    if st.get("later") and date.fromisoformat(st["later"]) > due_on:
        due_on = date.fromisoformat(st["later"])
    from .logos import site
    auto = auto_r is not None
    return {
        "key": f"p{p.id}", "type": "outreach", "prospect_id": p.id, "company": p.company_name,
        "company_website": site(c) if c else None, "title": p.subject, "posting_url": None, "posting_closed": False,
        "applied": None, "days_waiting": (today() - sent).days, "last_touch": last.isoformat(),
        "due_on": due_on.isoformat(), "due": due_on <= today(),
        "touches": [{"what": w, "on": d.isoformat()} for w, d in touches]
        + ([{"what": "Automatic reply only", "on": (_d(auto_r.received_at) or sent).isoformat()}] if auto else []),
        "follow_ups_sent": len(st.get("done", [])), "outreach": "auto_reply" if auto else "emailed",
        "how": f"Reply in the same Gmail thread to {p.email}, so they see your first email under it.",
        "email": p.email, "draft_url": p.draft_url, "linkedin_profile": None, "searches": [],
        "draft": draft_for_outreach(prof, p, sent),
    }


def items(db: Session) -> dict:
    """{"due": [...], "upcoming": [...]}: due first by how long you've waited, upcoming by when they come due."""
    from .profile import get_profile
    prof = get_profile(db).data or {}
    prospects = list(db.scalars(select(Prospect)))
    replies = list(db.scalars(select(EmailReply).where(EmailReply.dismissed.is_(False))))
    out = []
    for a in db.scalars(select(Application).where(Application.stage == "applied")):
        it = _application_item(db, a, prof, prospects, replies)
        if it:
            out.append(it)
    for p in prospects:
        it = _outreach_item(db, p, prof)
        if it:
            out.append(it)
    due = sorted([x for x in out if x["due"]], key=lambda x: -x["days_waiting"])
    upcoming = sorted([x for x in out if not x["due"]], key=lambda x: x["due_on"])
    from ..config import settings
    from .mailer import configured
    return {"due": due, "upcoming": upcoming, "can_send": configured(),
            "send_from": settings.gmail_address if configured() else None}


def _target(db: Session, key: str):
    m = re.fullmatch(r"([ap])(\d+)", key or "")
    if not m:
        raise ValueError("Unknown follow-up.")
    num = m.group(2)
    if m.group(1) == "a":
        a = db.get(Application, int(num))
        if a is None:
            raise ValueError("That application is gone.")
        return a
    p = db.get(Prospect, int(num))
    if p is None:
        raise ValueError("That outreach contact is gone.")
    return p


def _set_state(db: Session, p: Prospect, **changes) -> None:
    c = db.get(Company, p.company_id) if p.company_id else None
    if c is None:
        return
    data = dict(c.data or {})
    all_ = dict(data.get("follow_ups") or {})
    st = dict(all_.get(str(p.id)) or {})
    for k, v in changes.items():
        if k == "done":
            st["done"] = list(st.get("done", [])) + [v]
            st["count"] = len(st["done"])
            st.pop("later", None)
        else:
            st[k] = v
    all_[str(p.id)] = st
    data["follow_ups"] = all_
    c.data = data


def mark_done(db: Session, key: str, how: str | None = None) -> None:
    t = _target(db, key)
    if isinstance(t, Application):
        note = DONE_NOTE + (f" by {how.strip()[:80]}" if how and how.strip() else "")
        db.add(ApplicationEvent(application_id=t.id, kind="note", note=note))
        t.follow_up_date = today() + timedelta(days=LATER_DAYS)
        t.next_action = "Wait for an answer to your follow-up"
    else:
        _set_state(db, t, done=today().isoformat())


def remind_later(db: Session, key: str) -> None:
    t = _target(db, key)
    if isinstance(t, Application):
        t.follow_up_date = today() + timedelta(days=LATER_DAYS)
    else:
        _set_state(db, t, later=(today() + timedelta(days=LATER_DAYS)).isoformat())


def stop(db: Session, key: str) -> None:
    t = _target(db, key)
    if isinstance(t, Application):
        db.add(ApplicationEvent(application_id=t.id, kind="note", note=STOP_NOTE))
    else:
        _set_state(db, t, stopped=True)


EMAIL = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[a-z]{2,}$", re.I)


def send(db: Session, key: str, to: str, subject: str, body: str) -> str:
    """Send the follow-up from your Gmail now (you pressed Send after reading it), log it, and remember the address
    for this company. An answer to an outreach email goes out in the same thread. Returns the address it went to."""
    import smtplib
    import ssl
    from email.message import EmailMessage
    from email.utils import formataddr, make_msgid

    from ..config import settings
    from . import mailer
    if not mailer.configured():
        raise PermissionError("Noderze can't send email yet. Add your Gmail app password in Settings, or copy the "
                              "email and send it from Gmail.")
    to, subject, body = (to or "").strip(), (subject or "").strip(), (body or "").strip()
    if not EMAIL.match(to):
        raise PermissionError("That doesn't look like an email address.")
    if not subject or not body:
        raise PermissionError("The email needs a subject and a message.")
    t = _target(db, key)
    m = EmailMessage()
    m["From"] = formataddr((mailer.SENDER_NAME, settings.gmail_address))
    m["To"] = to
    m["Subject"] = subject
    m["Message-ID"] = make_msgid(domain=settings.gmail_address.split("@")[-1])
    if isinstance(t, Prospect) and t.message_id:
        m["In-Reply-To"] = t.message_id
        m["References"] = t.message_id
    m.set_content(body)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as s:
            s.login(settings.gmail_address, settings.gmail_app_password)
            s.send_message(m)
    except smtplib.SMTPRecipientsRefused:
        raise PermissionError(f"Gmail refused {to}. Check the address.")
    except smtplib.SMTPAuthenticationError:
        raise PermissionError("Gmail didn't accept your app password. Enter it again in Settings.")
    except (OSError, smtplib.SMTPException) as e:
        raise PermissionError(f"Couldn't reach Gmail ({e.__class__.__name__}). Nothing was sent; try again.")
    company = db.get(Job, t.job_id).company if isinstance(t, Application) else (
        db.get(Company, t.company_id) if t.company_id else None)
    if company is not None:
        company.data = dict(company.data or {}) | {"follow_up_email": to}
    if isinstance(t, Application):  # the address Noderze found for this follow-up: now sent
        for p in db.scalars(select(Prospect).where(Prospect.application_id == t.id, Prospect.channel == "email",
                                                   Prospect.email == to.lower())):
            p.status, p.sent_at, p.message_id = "sent", now(), m["Message-ID"]
    mark_done(db, key, f"email to {to}")
    return to