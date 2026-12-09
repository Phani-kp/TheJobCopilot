"""Runs ONE application end-to-end in a real Chromium browser.

Order of safety checks:
  1. block list (again) + source enabled + robots.txt  -> before the browser opens anything
  2. CAPTCHA / login wall                              -> pause as "Manual Action Needed"
  3. every REQUIRED field answered from profile/Q&A    -> otherwise "Needs Review"
  4. block list (again, incl. company shown on page and final URL) -> right before submit
  5. dry run                                           -> stop before clicking submit
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Optional

from sqlalchemy.orm import Session

from ..adapters import JobAdapter, get_adapter
from ..config import get_settings
from ..db import session_scope
from ..models import AppSettings, Job, JobStatus, Profile, QAEntry
from ..services import robots
from ..services.actionlog import log_action
from ..services.blocklist import matcher_from_db
from ..services.field_matcher import QAItem, build_profile_values, match_form
from ..utils import utcnow
from .detection import detect_captcha, detect_login_wall
from .extract import extract_fields, load_combobox_options
from .filler import fill_answers

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Locator, Page

log = logging.getLogger("jobpilot.applier")
MAX_STEPS = 8
MAX_ATTEMPTS = 2  # first try + at most one retry


class Stop(Exception):
    """Raised to end the run with a final status."""

    def __init__(self, status: str, reason: str, retryable: bool = False):
        super().__init__(reason)
        self.status, self.reason, self.retryable = status, reason, retryable


@dataclass
class RunContext:
    db: Session
    job: Job
    adapter: JobAdapter
    settings: AppSettings
    submitted: bool = False
    filled: list = field(default_factory=list)


def _screenshot(ctx: RunContext, page: "Page", stage: str) -> Optional[str]:
    fname = f"job{ctx.job.id}_{stage}_{int(time.time())}.png"
    try:
        page.screenshot(path=str(get_settings().screenshots_dir / fname), full_page=True)
    except Exception as exc:  # noqa: BLE001
        log.warning("screenshot failed: %s", exc)
        return None
    ctx.job.screenshots = [*(ctx.job.screenshots or []), {"stage": stage, "file": fname, "at": utcnow().isoformat()}]
    log_action(ctx.db, "screenshot", stage, ctx.job.id, file=fname)
    ctx.db.commit()
    return fname


def _first_visible(page: "Page", selectors: tuple[str, ...]) -> Optional["Locator"]:
    scopes = [page.main_frame, *[f for f in page.frames if f is not page.main_frame]]
    for scope in scopes:
        for sel in selectors:
            try:
                loc = scope.locator(sel)
                for i in range(min(loc.count(), 5)):
                    if loc.nth(i).is_visible() and loc.nth(i).is_enabled():
                        return loc.nth(i)
            except Exception:  # noqa: BLE001
                continue
    return None


def _check_blocked(ctx: RunContext, stage: str, page: Optional["Page"] = None) -> None:
    job = ctx.job
    names, urls = [job.board] if job.board else [], [job.apply_url] if job.apply_url else []
    pc: Optional[str] = None
    if page is not None:
        urls.append(page.url)
        try:
            pc = ctx.adapter.company_from_page(page)
        except Exception:  # noqa: BLE001
            pc = None
        if pc:
            names.append(pc)
    verdict = matcher_from_db(ctx.db).check(job.company, job.url, extra_names=names, extra_urls=urls)
    log_action(ctx.db, "blocklist_check", "Blocked company" if verdict.blocked else "Not blocked", job.id,
               result="blocked" if verdict.blocked else "allowed", stage=stage, detail=verdict.reason,
               page_company=pc)
    ctx.db.commit()
    if verdict.blocked:
        raise Stop(JobStatus.BLOCKED, f"Blocked company: {verdict.reason}")


def _guard_page(ctx: RunContext, page: "Page") -> None:
    cap = detect_captcha(page)
    if cap:
        _screenshot(ctx, page, "captcha")
        raise Stop(JobStatus.MANUAL_ACTION, f"Manual Action Needed: {cap}. JobPilot does not bypass CAPTCHAs.")
    wall = detect_login_wall(page)
    if wall:
        _screenshot(ctx, page, "login_wall")
        raise Stop(JobStatus.MANUAL_ACTION, f"Manual Action Needed: {wall}. JobPilot does not log in for you.")


def _wait_for_confirmation(ctx: RunContext, page: "Page", timeout_s: int = 30) -> tuple[str, str]:
    start_url = page.url
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        page.wait_for_timeout(1000)
        cap = detect_captcha(page)
        if cap:
            return "captcha", cap
        try:
            body = page.locator("body").inner_text(timeout=3000).lower()
        except Exception:  # noqa: BLE001
            body = ""
        if any(t in body for t in ctx.adapter.confirmation_texts):
            return "confirmed", "confirmation text found"
        url = page.url.lower()
        if url != start_url.lower() and any(p in url for p in ctx.adapter.confirmation_url_patterns):
            return "confirmed", f"confirmation URL {page.url}"
    try:
        errs = page.locator("[role=alert]:visible, .error:visible, [class*='error' i]:visible, [aria-invalid=true]").all_inner_texts()
        errs = [e.strip() for e in errs if e.strip()][:10]
    except Exception:  # noqa: BLE001
        errs = []
    if errs:
        return "errors", "; ".join(errs)
    return "unknown", "no confirmation detected"


def _fill_steps(ctx: RunContext, page: "Page", profile: Profile, qa: list[QAItem]) -> "Locator":
    """Fill every step of the form. Returns the visible submit button (not clicked)."""
    job = ctx.job
    values = build_profile_values(profile, company=job.company, job_title=job.title)
    for step in range(1, MAX_STEPS + 1):
        frame = ctx.adapter.form_frame(page)
        fields, option_keys = extract_fields(frame)
        load_combobox_options(frame, fields)
        outcome = match_form(fields, values, qa)
        results = fill_answers(frame, fields, outcome.answers, option_keys)
        by_key = {f.key: f for f in fields}
        failed_required = [by_key[r.answer.field_key] for r in results if not r.ok and by_key[r.answer.field_key].required]
        for r in results:
            shown = "[file]" if by_key[r.answer.field_key].field_type == "file" else r.answer.value
            if isinstance(shown, str) and len(shown) > 200:
                shown = shown[:200] + "…"
            ctx.filled.append({"question": r.answer.question, "value": shown, "source": r.answer.source,
                               "confidence": r.answer.confidence, "ok": r.ok, "error": r.error, "step": step})
        job.filled_fields = list(ctx.filled)
        log_action(ctx.db, "fields_filled", f"step {step}: {sum(r.ok for r in results)} filled", job.id,
                   filled=[{"q": r.answer.question, "source": r.answer.source, "ok": r.ok} for r in results],
                   optional_skipped=[f.question for f in outcome.unresolved_optional])
        unresolved = outcome.unresolved_required + failed_required
        if unresolved:
            job.unanswered = [
                {"question": f.question, "field_type": f.field_type, "options": f.options, "required": True}
                for f in unresolved
            ]
            _screenshot(ctx, page, "needs_review")
            raise Stop(JobStatus.NEEDS_REVIEW,
                       f"{len(unresolved)} required question(s) could not be answered from your profile/Q&A bank")

        submit = _first_visible(page, ctx.adapter.submit_selectors)
        if submit is not None:
            return submit
        nxt = _first_visible(page, ctx.adapter.next_selectors)
        if nxt is None:
            raise Stop(JobStatus.FAILED, "Could not find a submit or next button", retryable=True)
        nxt.click()
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(2000)
        _guard_page(ctx, page)
    raise Stop(JobStatus.FAILED, f"Form has more than {MAX_STEPS} steps", retryable=False)


def _browser_flow(ctx: RunContext, profile: Profile, qa: list[QAItem]) -> tuple[str, str]:
    from playwright.sync_api import sync_playwright

    job = ctx.job
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=ctx.settings.headless)
        try:
            context = browser.new_context(viewport={"width": 1366, "height": 900}, locale="en-US")
            page = context.new_page()
            page.set_default_timeout(20_000)
            log_action(ctx.db, "open_application", job.apply_url or job.url, job.id)
            ctx.db.commit()
            ctx.adapter.open_application(page, job.apply_url or job.url)
            _guard_page(ctx, page)

            submit = _fill_steps(ctx, page, profile, qa)

            # Check #3: right before clicking submit (includes company name shown on the page).
            _check_blocked(ctx, "before_submit", page)
            _screenshot(ctx, page, "before_submit")

            ctx.db.refresh(ctx.settings)
            if ctx.settings.dry_run:
                return JobStatus.DRY_RUN, "Dry run: form filled, submit NOT clicked"
            if ctx.settings.worker_state == "stopped":
                return JobStatus.QUEUED, "Worker stopped before submit"

            log_action(ctx.db, "submit_click", "Clicking submit", job.id)
            ctx.db.commit()
            ctx.submitted = True
            submit.click()
            result, detail = _wait_for_confirmation(ctx, page)
            _screenshot(ctx, page, "after_submit" if result != "confirmed" else "confirmation")
            log_action(ctx.db, "submit_result", result, job.id, detail=detail)
            if result == "confirmed":
                return JobStatus.APPLIED, detail
            if result == "captcha":
                return JobStatus.MANUAL_ACTION, f"Manual Action Needed: {detail} appeared after submit"
            if result == "errors":
                raise Stop(JobStatus.FAILED, f"Form rejected submission: {detail}", retryable=True)
            # Submit was clicked but no confirmation recognised: never auto-retry (could double-apply).
            return JobStatus.MANUAL_ACTION, "Submitted, but no confirmation page was recognised - please verify"
        finally:
            browser.close()


def run_application(job_id: int) -> str:
    """Process one queued job. Returns the final status."""
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != JobStatus.QUEUED:
            return job.status if job else "missing"
        settings = db.get(AppSettings, 1)
        adapter = get_adapter(job.source)
        job.status = JobStatus.IN_PROGRESS
        job.attempts += 1
        job.last_error = ""
        db.commit()
        ctx = RunContext(db=db, job=job, adapter=adapter, settings=settings)  # type: ignore[arg-type]
        status, reason = JobStatus.FAILED, ""
        try:
            if adapter is None:
                raise Stop(JobStatus.SKIPPED, f"No adapter for source {job.source}")
            if not (settings.sources_enabled or {}).get(job.source):
                raise Stop(JobStatus.SKIPPED, f"Source {job.source} is disabled in settings")
            # Check #2: before opening the application.
            _check_blocked(ctx, "before_open")
            target = job.apply_url or job.url
            if settings.respect_robots_txt and not robots.is_allowed(target):
                raise Stop(JobStatus.SKIPPED, f"robots.txt disallows {target}")

            profile = db.get(Profile, 1)
            qa = [QAItem(q.id, q.pattern, q.answer, q.match_type) for q in db.query(QAEntry).all()]
            status, reason = _browser_flow(ctx, profile, qa)  # type: ignore[arg-type]
        except Stop as stop:
            status, reason = stop.status, stop.reason
            if stop.status == JobStatus.FAILED and stop.retryable and not ctx.submitted and job.attempts < MAX_ATTEMPTS:
                status, reason = JobStatus.QUEUED, f"Retrying once: {stop.reason}"
        except Exception as exc:  # noqa: BLE001
            log.exception("application crashed")
            reason = f"Error: {exc}"[:1000]
            job.last_error = reason
            if ctx.submitted:
                status, reason = JobStatus.MANUAL_ACTION, f"Crashed after submit, please verify: {exc}"[:1000]
            elif job.attempts < MAX_ATTEMPTS:
                status = JobStatus.QUEUED
                reason = f"Retrying once after error: {exc}"[:1000]

        job.status = status
        job.status_reason = reason
        if status != JobStatus.QUEUED:
            job.finished_at = utcnow()
        level = "WARNING" if status in (JobStatus.FAILED, JobStatus.MANUAL_ACTION) else "INFO"
        log_action(db, "application_result", f"{status}: {reason}", job.id, level=level, status=status,
                   attempts=job.attempts, dry_run=settings.dry_run)
        db.commit()
        return status
