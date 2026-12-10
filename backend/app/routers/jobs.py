from __future__ import annotations

import csv
import io
from datetime import date, datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import ActionLog, AppSettings, Job, JobStatus, QAEntry
from ..schemas import AnswersIn, JobOut, ManualUrlsIn
from ..services.actionlog import log_action
from ..services.discovery import queue_manual_urls
from ..services.worker import count_today, worker
from ..utils import utcnow

router = APIRouter(prefix="/api", tags=["jobs"])


def _local_date_to_utc(d: date, tz: str) -> datetime:
    return datetime.combine(d, time(0, 0), tzinfo=ZoneInfo(tz)).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def _filtered(db: Session, status: Optional[str], date_from: Optional[date], date_to: Optional[date],
              q: Optional[str]):
    tz = db.get(AppSettings, 1).timezone
    when = func.coalesce(Job.finished_at, Job.discovered_at)
    query = db.query(Job)
    if status:
        query = query.filter(Job.status.in_(status.split(",")))
    if date_from:
        query = query.filter(when >= _local_date_to_utc(date_from, tz))
    if date_to:
        query = query.filter(when < _local_date_to_utc(date_to + timedelta(days=1), tz))
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(Job.company.ilike(like), Job.title.ilike(like), Job.location.ilike(like)))
    return query.order_by(when.desc())


@router.get("/jobs")
def list_jobs(
    status: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    q: Optional[str] = None,
    limit: int = Query(100, le=1000),
    offset: int = 0,
    db: Session = Depends(get_db),
):
    query = _filtered(db, status, date_from, date_to, q)
    total = query.count()
    items = [JobOut.model_validate(j).model_dump() for j in query.offset(offset).limit(limit).all()]
    return {"total": total, "items": items}


@router.get("/jobs/export.csv")
def export_csv(
    status: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    q: Optional[str] = None,
    db: Session = Depends(get_db),
):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "company", "title", "location", "workplace", "source", "status", "reason", "posted_at_utc",
                "discovered_at_utc",
                "finished_at_utc", "url"])
    for j in _filtered(db, status, date_from, date_to, q).all():
        w.writerow([j.id, j.company, j.title, j.location, j.workplace_type, j.source, j.status, j.status_reason,
                    j.posted_at.isoformat() if j.posted_at else "",
                    j.discovered_at.isoformat() if j.discovered_at else "",
                    j.finished_at.isoformat() if j.finished_at else "", j.url])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=jobpilot_applications.csv"})


@router.get("/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db)):
    j = db.get(Job, job_id)
    if not j:
        raise HTTPException(404)
    logs = db.query(ActionLog).filter(ActionLog.job_id == job_id).order_by(ActionLog.ts.asc()).all()
    return {
        **JobOut.model_validate(j).model_dump(),
        "logs": [{"ts": l.ts, "level": l.level, "action": l.action, "message": l.message, "details": l.details}
                 for l in logs],
    }


@router.post("/jobs/manual")
def add_manual(body: ManualUrlsIn, db: Session = Depends(get_db)):
    return {"results": queue_manual_urls(db, body.urls)}


@router.post("/jobs/{job_id}/answers")
def answer_questions(job_id: int, body: AnswersIn, db: Session = Depends(get_db)):
    """Save answers to the Q&A bank (reused for every future application) and re-queue the job."""
    j = db.get(Job, job_id)
    if not j:
        raise HTTPException(404)
    saved = 0
    for a in body.answers:
        if not a.answer.strip():
            continue
        existing = db.query(QAEntry).filter(QAEntry.pattern == a.question, QAEntry.match_type == "exact").first()
        if existing:
            existing.answer = a.answer.strip()
        else:
            db.add(QAEntry(pattern=a.question, answer=a.answer.strip(), match_type="exact", source="needs_review"))
        saved += 1
    log_action(db, "qa_saved", f"{saved} answer(s) added to Q&A bank", j.id)
    started, msg = False, "Saved"
    if body.resubmit and j.status in (JobStatus.NEEDS_REVIEW, JobStatus.FAILED, JobStatus.MANUAL_ACTION):
        j.status, j.status_reason, j.unanswered = JobStatus.QUEUED, "Re-queued after review", []
        j.attempts, j.priority, j.finished_at = 0, 100, None
        db.commit()
        started, msg = worker.run_now(j.id)
    db.commit()
    return {"saved": saved, "started": started, "message": msg}


@router.post("/jobs/{job_id}/requeue")
def requeue(job_id: int, db: Session = Depends(get_db)):
    j = db.get(Job, job_id)
    if not j:
        raise HTTPException(404)
    if j.status in (JobStatus.APPLIED, JobStatus.BLOCKED, JobStatus.IN_PROGRESS):
        raise HTTPException(400, f"Cannot re-queue a job with status {j.status}")
    j.status, j.status_reason, j.attempts, j.finished_at, j.priority = JobStatus.QUEUED, "Re-queued manually", 0, None, 50
    log_action(db, "requeued", "Re-queued manually", j.id)
    db.commit()
    return {"ok": True}


@router.post("/jobs/{job_id}/mark")
def mark(job_id: int, status: str, db: Session = Depends(get_db)):
    """Mark a job handled by hand (e.g. finished a Manual Action yourself, or skip it)."""
    if status not in (JobStatus.APPLIED, JobStatus.SKIPPED):
        raise HTTPException(400, "status must be applied or skipped")
    j = db.get(Job, job_id)
    if not j:
        raise HTTPException(404)
    j.status, j.status_reason = status, f"Marked {status} manually"
    j.finished_at = utcnow()
    log_action(db, "marked", j.status_reason, j.id)
    db.commit()
    return {"ok": True}


@router.delete("/jobs/{job_id}")
def delete_job(job_id: int, db: Session = Depends(get_db)):
    j = db.get(Job, job_id)
    if j and j.status != JobStatus.IN_PROGRESS:
        db.delete(j)
        db.commit()
    return {"ok": True}


@router.get("/stats/today")
def stats_today(db: Session = Depends(get_db)):
    s = db.get(AppSettings, 1)
    c = count_today(db, s.timezone)
    done = sum(c.get(x, 0) for x in JobStatus.COUNTS_TOWARD_CAP)
    outstanding = lambda st: db.query(Job).filter(Job.status == st).count()  # noqa: E731
    return {
        "applied": c.get(JobStatus.APPLIED, 0),
        "dry_run": c.get(JobStatus.DRY_RUN, 0),
        "skipped_blocked": c.get(JobStatus.BLOCKED, 0),
        "failed": c.get(JobStatus.FAILED, 0),
        "needs_review": outstanding(JobStatus.NEEDS_REVIEW),
        "manual_action": outstanding(JobStatus.MANUAL_ACTION),
        "queued": outstanding(JobStatus.QUEUED),
        "daily_cap": s.daily_cap,
        "remaining_quota": max(0, s.daily_cap - done),
    }


@router.get("/logs")
def logs(job_id: Optional[int] = None, limit: int = Query(200, le=2000), db: Session = Depends(get_db)):
    q = db.query(ActionLog)
    if job_id:
        q = q.filter(ActionLog.job_id == job_id)
    rows = q.order_by(ActionLog.id.desc()).limit(limit).all()
    return [{"id": l.id, "ts": l.ts, "job_id": l.job_id, "level": l.level, "action": l.action, "message": l.message,
             "details": l.details} for l in rows]
