"""Background worker driven by APScheduler.

- `apply_tick` runs every 30 s. It starts at most ONE application at a time and only when
  can_start_application() allows it (running, inside the schedule window, under daily cap,
  human-paced delay elapsed). An application that started at 20:59 runs to completion; the
  next tick at 21:00 sees the window closed and the worker sleeps until 09:00.
- `discovery_tick` runs every 5 min and refreshes job sources every
  `discovery_interval_minutes`, also only inside the window and only while running.
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler

from ..db import session_scope
from ..models import AppSettings, Job, JobStatus
from ..utils import utcnow
from .actionlog import log_action
from .schedule import can_start_application, is_within_window, local_day_bounds_utc, next_window_start, random_delay_seconds

log = logging.getLogger("jobpilot.worker")


def count_today(db, tz: str, now: Optional[datetime] = None) -> dict[str, int]:
    start, end = local_day_bounds_utc(now or utcnow(), tz)
    rows = (
        db.query(Job.status)
        .filter(Job.finished_at >= start, Job.finished_at < end)
        .all()
    )
    out: dict[str, int] = {}
    for (st,) in rows:
        out[st] = out.get(st, 0) + 1
    return out


def applications_today(db, tz: str) -> int:
    c = count_today(db, tz)
    return sum(c.get(s, 0) for s in JobStatus.COUNTS_TOWARD_CAP)


class Worker:
    def __init__(self) -> None:
        self.scheduler = BackgroundScheduler(timezone="UTC")
        self._busy = threading.Lock()
        self.next_allowed_at: Optional[datetime] = None
        self.current_job_id: Optional[int] = None
        self.last_gate_reason: str = ""
        self.discovery_running = False

    # ---- lifecycle --------------------------------------------------------------------------
    def start(self) -> None:
        with session_scope() as db:
            # Crash recovery: anything left mid-flight goes back to the queue.
            n = db.query(Job).filter(Job.status == JobStatus.IN_PROGRESS).update({Job.status: JobStatus.QUEUED})
            if n:
                log_action(db, "recovery", f"Re-queued {n} job(s) interrupted by a restart")
        self.scheduler.add_job(self.apply_tick, "interval", seconds=30, id="apply_tick", max_instances=1,
                               coalesce=True, next_run_time=utcnow() + timedelta(seconds=5))
        self.scheduler.add_job(self.discovery_tick, "interval", minutes=5, id="discovery_tick", max_instances=1,
                               coalesce=True)
        self.scheduler.start()
        log.info("scheduler started")

    def shutdown(self) -> None:
        # wait=True lets an in-progress application finish cleanly.
        if self.scheduler.running:
            self.scheduler.shutdown(wait=True)

    # ---- state ------------------------------------------------------------------------------
    def set_state(self, state: str) -> None:
        with session_scope() as db:
            s = db.get(AppSettings, 1)
            prev = s.worker_state
            s.worker_state = state
            log_action(db, "worker_state", f"{prev} -> {state}")
        self.last_gate_reason = ""  # don't show a reason from the previous state
        if state == "running" and prev != "running":
            self.next_allowed_at = None
            # Check right away instead of waiting up to 30s (and discover if nothing is queued).
            if self.scheduler.running:
                now = utcnow()
                self.scheduler.modify_job("apply_tick", next_run_time=now + timedelta(seconds=1))
                self.scheduler.modify_job("discovery_tick", next_run_time=now + timedelta(seconds=2))

    def status(self) -> dict:
        with session_scope() as db:
            s = db.get(AppSettings, 1)
            now = utcnow()
            in_window = is_within_window(now, s.window_start, s.window_end, s.timezone)
            nws = next_window_start(now, s.window_start, s.window_end, s.timezone)
            applied = applications_today(db, s.timezone)
            queued = db.query(Job).filter(Job.status == JobStatus.QUEUED).count()
            current = db.get(Job, self.current_job_id) if self.current_job_id else None
            return {
                "state": s.worker_state,
                "dry_run": s.dry_run,
                "in_window": in_window,
                "window": f"{s.window_start}-{s.window_end}",
                "timezone": s.timezone,
                "next_window_start": nws.isoformat() if nws and not in_window else None,
                "next_application_at": self.next_allowed_at.isoformat() + "Z" if self.next_allowed_at else None,
                "busy": self._busy.locked(),
                "current_job": {"id": current.id, "company": current.company, "title": current.title} if current else None,
                "applications_today": applied,
                "daily_cap": s.daily_cap,
                "queued": queued,
                "last_gate_reason": self.last_gate_reason if self.scheduler.running else (
                    "background scheduler is not running (check JOBPILOT_ENABLE_SCHEDULER and the server logs)"),
                "discovery_running": self.discovery_running,
                "last_discovery_at": s.last_discovery_at.isoformat() + "Z" if s.last_discovery_at else None,
            }

    # ---- ticks ------------------------------------------------------------------------------
    def apply_tick(self) -> None:
        if not self._busy.acquire(blocking=False):
            return
        try:
            with session_scope() as db:
                s = db.get(AppSettings, 1)
                gate = can_start_application(
                    utcnow(),
                    worker_state=s.worker_state,
                    window_start=s.window_start,
                    window_end=s.window_end,
                    tz=s.timezone,
                    applied_today=applications_today(db, s.timezone),
                    daily_cap=s.daily_cap,
                    next_allowed_at=self.next_allowed_at,
                )
                self.last_gate_reason = gate.reason
                if not gate.allowed:
                    return
                job = (
                    db.query(Job)
                    .filter(Job.status == JobStatus.QUEUED)
                    # Newest postings first: early applicants get seen first. Undated postings go last.
                    .order_by(Job.priority.desc(), Job.posted_at.is_(None), Job.posted_at.desc(), Job.discovered_at.asc())
                    .first()
                )
                if job is None:
                    self.last_gate_reason = "queue empty"
                    return
                job_id, min_d, max_d = job.id, s.min_delay_seconds, s.max_delay_seconds
            self._process(job_id, min_d, max_d)
        except Exception:  # noqa: BLE001
            log.exception("apply_tick failed")
        finally:
            self._busy.release()

    def _process(self, job_id: int, min_d: int, max_d: int) -> None:
        from ..automation.applier import run_application

        self.current_job_id = job_id
        try:
            status = run_application(job_id)
        finally:
            self.current_job_id = None
        # Blocked/skipped jobs never opened a browser, so no human-paced pause is needed.
        if status not in (JobStatus.BLOCKED, JobStatus.SKIPPED):
            delay = random_delay_seconds(min_d, max_d)
            self.next_allowed_at = utcnow() + timedelta(seconds=delay)
            log.info("next application not before %s (+%.0fs)", self.next_allowed_at, delay)

    def run_now(self, job_id: int) -> tuple[bool, str]:
        """One-click re-submit from the Needs Review queue. Still honours the schedule window,
        the daily cap and the one-at-a-time rule (the job stays queued with top priority otherwise)."""
        with session_scope() as db:
            s = db.get(AppSettings, 1)
            if not is_within_window(utcnow(), s.window_start, s.window_end, s.timezone):
                return False, f"Outside the {s.window_start}-{s.window_end} window; queued with top priority"
            if applications_today(db, s.timezone) >= s.daily_cap:
                return False, "Daily cap reached; queued with top priority"
            min_d, max_d = s.min_delay_seconds, s.max_delay_seconds
        if not self._busy.acquire(blocking=False):
            return False, "Another application is running; queued with top priority"

        def _run() -> None:
            try:
                self._process(job_id, min_d, max_d)
            except Exception:  # noqa: BLE001
                log.exception("run_now failed")
            finally:
                self._busy.release()

        threading.Thread(target=_run, name=f"jobpilot-run-{job_id}", daemon=True).start()
        return True, "Started"

    def discovery_tick(self, force: bool = False) -> Optional[dict]:
        from .discovery import run_discovery

        if self.discovery_running:
            return None
        with session_scope() as db:
            s = db.get(AppSettings, 1)
            if not force:
                if s.worker_state != "running":
                    return None
                if not is_within_window(utcnow(), s.window_start, s.window_end, s.timezone):
                    return None
                if s.last_discovery_at and utcnow() - s.last_discovery_at < timedelta(minutes=s.discovery_interval_minutes):
                    return None
        self.discovery_running = True
        try:
            with session_scope() as db:
                return run_discovery(db)
        except Exception as exc:  # noqa: BLE001
            log.exception("discovery failed")
            return {"error": str(exc)}
        finally:
            self.discovery_running = False


worker = Worker()
