"""Replies: emails from companies you applied to (see services/replies.py for how they arrive)."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import STAGES, Application, ApplicationEvent, EmailReply
from ..services import followups as FU
from ..services import prep
from ..services import replies as RP
from ..util import today

router = APIRouter(prefix="/api")


@router.get("/replies")
def list_replies(include_dismissed: bool = False, db: Session = Depends(get_db)):
    q = select(EmailReply).order_by(EmailReply.received_at.desc(), EmailReply.id.desc())
    if not include_dismissed:
        q = q.where(EmailReply.dismissed.is_(False))
    rows = list(db.scalars(q))
    watch = RP.watch_list(db)
    accounts = sorted({r.account for r in rows if r.account})
    items = [RP.reply_dict(db, r) | {"needs_you": RP.needs_you(db, r)} for r in rows]
    # Interviews, assessments and offers always show with the replies, tracked or not.
    return {"items": [x for x in items if not x["untracked"] or x["needs_you"]],
            "untracked": [x for x in items if x["untracked"] and not x["needs_you"]],
            "unseen": len(RP.unseen(db)), "last_check": RP.last_check(), "accounts": accounts,
            "watching": len(watch), "watching_applied": sum(1 for w in watch if w["applied"]),
            "follow_ups": FU.items(db)}


@router.get("/follow-ups")
def list_follow_ups(db: Session = Depends(get_db)):
    return FU.items(db)


@router.post("/follow-ups/{key}/{action}")
def follow_up_action(key: str, action: str, body: dict | None = None, db: Session = Depends(get_db)):
    """done: you sent it (comes back in a week if there's still no answer); later: remind you in a week;
    stop: no more follow-ups for this one; send: send the email from your Gmail now ({to, subject, body})."""
    body = body or {}
    fn = {"done": lambda: FU.mark_done(db, key, body.get("how")), "later": lambda: FU.remind_later(db, key),
          "stop": lambda: FU.stop(db, key),
          "send": lambda: FU.send(db, key, body.get("to"), body.get("subject"), body.get("body"))}.get(action)
    if fn is None:
        raise HTTPException(404)
    try:
        fn()
    except ValueError as e:
        raise HTTPException(404, str(e))
    except PermissionError as e:  # not sent: a plain reason to show on the card
        raise HTTPException(400, str(e))
    db.commit()
    return FU.items(db)


@router.patch("/replies/{rid}")
def patch_reply(rid: int, body: dict, db: Session = Depends(get_db)):
    r = db.get(EmailReply, rid)
    if r is None:
        raise HTTPException(404)
    for k in ("seen", "dismissed"):
        if k in body:
            setattr(r, k, bool(body[k]))
    if body.get("not_job"):
        # "Not about a job": this sender's mail never shows here again.
        n = RP.block_sender(db, r)
        db.commit()
        return RP.reply_dict(db, r) | {"hidden_from_sender": n}
    db.commit()
    return RP.reply_dict(db, r)


@router.post("/replies/seen")
def mark_all_seen(db: Session = Depends(get_db)):
    n = 0
    for r in db.scalars(select(EmailReply).where(EmailReply.seen.is_(False))):
        r.seen = True
        n += 1
    db.commit()
    return {"seen": n}


@router.post("/replies/{rid}/apply")
def apply_suggestion(rid: int, db: Session = Depends(get_db)):
    """Make the stage change the email suggests (Mark as applied, Move to Interviewing, ...)."""
    r = db.get(EmailReply, rid)
    if r is None:
        raise HTTPException(404)
    a = db.get(Application, r.application_id) if r.application_id else None
    sug = RP.reply_dict(db, r)["suggest"]
    if not a or not sug or sug["stage"] not in STAGES:
        raise HTTPException(400, "Nothing to change for this email.")
    if sug["stage"] == "applied":
        a.date_applied = a.date_applied or (r.received_at.date() if r.received_at else today())
        a.follow_up_date = a.follow_up_date or a.date_applied + timedelta(days=prep.FOLLOW_UP_DAYS[0])
    db.add(ApplicationEvent(application_id=a.id, kind="stage", from_stage=a.stage, to_stage=sug["stage"],
                            note=f"From an email: {r.subject[:200]}"))
    a.stage = sug["stage"]
    a.readiness = prep.readiness(db, a)
    r.seen = True
    db.commit()
    return RP.reply_dict(db, r)


@router.post("/replies/{rid}/track")
def track_application(rid: int, body: dict | None = None, db: Session = Depends(get_db)):
    """An application you made outside Noderze: add it to Applications (as Applied) so its replies are watched."""
    r = db.get(EmailReply, rid)
    if r is None:
        raise HTTPException(404)
    body = body or {}
    try:
        a = RP.track(db, r, body.get("company"), body.get("title"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    a.readiness = prep.readiness(db, a)
    db.commit()
    return RP.reply_dict(db, r)
