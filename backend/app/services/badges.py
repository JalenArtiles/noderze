"""The red counts in the sidebar: what Noderze found or changed on its own since you last opened each page.

- Applied Computing Spring Internships / Spring Sales Internships: new internships that pass the rules
  (anything filtered out is never counted).
- Applications: your tracked applications that changed without you: a company emailed about one, or its posting
  closed.
Opening a page clears its count.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session, object_session

from ..models import Alert, Application, ApplicationEvent, EmailReply, InternDetail, Job, PageSeen
from ..util import now

PAGES = ("internships", "sales-internships", "applications")
AUTO = "auto"  # ApplicationEvent.kind for changes Noderze made on its own
EPOCH = datetime(2000, 1, 1)


def seen_at(db: Session, page: str) -> datetime:
    row = db.get(PageSeen, page)
    return row.seen_at if row else EPOCH


def mark_seen(db: Session, page: str) -> None:
    if page in ("internships", "sales-internships"):
        want_sales = page == "sales-internships"
        rows = db.execute(select(Alert, InternDetail.track).join(Job, Job.id == Alert.job_id)
                          .outerjoin(InternDetail, InternDetail.job_id == Job.id)
                          .where(Alert.seen.is_(False), Job.family == "internship")).all()
        for alert, track in rows:
            if (track == "sales") == want_sales:
                alert.seen = True
    row = db.get(PageSeen, page)
    if row is None:
        db.add(PageSeen(page=page, seen_at=now()))
    else:
        row.seen_at = now()
    db.commit()


def _new_interns(db: Session, sales: bool) -> int:
    q = (select(func.count(func.distinct(Job.id))).select_from(Alert).join(Job, Job.id == Alert.job_id)
         .join(InternDetail, InternDetail.job_id == Job.id)
         .where(Alert.seen.is_(False), Job.family == "internship", Job.hidden.is_(False), Job.is_active.is_(True),
                InternDetail.status.in_(("qualifies", "check"))))
    q = q.where(InternDetail.track == "sales") if sales else q.where(InternDetail.track != "sales")
    return db.scalar(q) or 0


def _app_updates(db: Session) -> int:
    since = seen_at(db, "applications")
    ids = set(db.scalars(select(ApplicationEvent.application_id).where(ApplicationEvent.kind == AUTO,
                                                                       ApplicationEvent.at > since)))
    ids |= set(db.scalars(select(EmailReply.application_id).where(
        EmailReply.application_id.is_not(None), EmailReply.dismissed.is_(False), EmailReply.created_at > since,
        EmailReply.kind.in_(("interview", "assessment", "offer", "rejection", "confirmation")))))
    return len(ids)


def counts(db: Session) -> dict:
    return {"internships": _new_interns(db, False), "sales-internships": _new_interns(db, True),
            "applications": _app_updates(db)}


# A tracked application's posting closing is news: noted the moment any scan sets is_active to False.
@event.listens_for(Job.is_active, "set")
def _posting_closed(job: Job, value, old, _initiator) -> None:
    if value is not False or old is not True or job.id is None:
        return
    db = object_session(job)
    if db is None:
        return
    app_id = db.scalar(select(Application.id).where(Application.job_id == job.id))
    stage = db.scalar(select(Application.stage).where(Application.id == app_id)) if app_id else None
    if app_id and stage not in ("rejected", "withdrawn"):
        db.add(ApplicationEvent(application_id=app_id, kind=AUTO, note="The posting closed or was taken down."))
