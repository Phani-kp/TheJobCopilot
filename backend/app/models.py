"""SQLAlchemy models.

All datetimes are stored as naive UTC (see utils.utcnow).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base
from .utils import utcnow

PREFER_NOT = "I prefer not to answer"


class JobStatus:
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    APPLIED = "applied"
    DRY_RUN = "dry_run_complete"
    BLOCKED = "skipped_blocked"
    SKIPPED = "skipped"
    NEEDS_REVIEW = "needs_review"
    MANUAL_ACTION = "manual_action_needed"
    FAILED = "failed"

    ALL = [QUEUED, IN_PROGRESS, APPLIED, DRY_RUN, BLOCKED, SKIPPED, NEEDS_REVIEW, MANUAL_ACTION, FAILED]
    # Statuses that count against the daily application cap.
    COUNTS_TOWARD_CAP = [APPLIED, DRY_RUN]


class Profile(Base):
    """The single candidate profile used as the ONLY source of auto-fill answers.

    Yes/no fields are stored as "yes" / "no" / "" (empty = unknown, never assumed).
    """

    __tablename__ = "profile"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    full_name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    phone: Mapped[str] = mapped_column(String(50), default="")
    street: Mapped[str] = mapped_column(String(200), default="")
    city: Mapped[str] = mapped_column(String(100), default="")
    state: Mapped[str] = mapped_column(String(100), default="")
    zip_code: Mapped[str] = mapped_column(String(20), default="")
    country: Mapped[str] = mapped_column(String(100), default="")

    linkedin_url: Mapped[str] = mapped_column(String(300), default="")
    github_url: Mapped[str] = mapped_column(String(300), default="")
    portfolio_url: Mapped[str] = mapped_column(String(300), default="")

    resume_path: Mapped[str] = mapped_column(String(500), default="")
    cover_letter_path: Mapped[str] = mapped_column(String(500), default="")
    cover_letter_template: Mapped[str] = mapped_column(Text, default="")

    authorized_to_work_us: Mapped[str] = mapped_column(String(5), default="")
    requires_sponsorship: Mapped[str] = mapped_column(String(5), default="")

    years_experience: Mapped[str] = mapped_column(String(10), default="")
    current_title: Mapped[str] = mapped_column(String(200), default="")
    current_employer: Mapped[str] = mapped_column(String(200), default="")

    degree: Mapped[str] = mapped_column(String(200), default="")
    school: Mapped[str] = mapped_column(String(200), default="")
    major: Mapped[str] = mapped_column(String(200), default="")
    graduation_year: Mapped[str] = mapped_column(String(10), default="")

    desired_salary: Mapped[str] = mapped_column(String(100), default="")
    willing_to_relocate: Mapped[str] = mapped_column(String(5), default="")
    earliest_start_date: Mapped[str] = mapped_column(String(20), default="")  # ISO yyyy-mm-dd
    notice_period: Mapped[str] = mapped_column(String(100), default="")

    eeo_gender: Mapped[str] = mapped_column(String(100), default=PREFER_NOT)
    eeo_race: Mapped[str] = mapped_column(String(100), default=PREFER_NOT)
    eeo_veteran: Mapped[str] = mapped_column(String(100), default=PREFER_NOT)
    eeo_disability: Mapped[str] = mapped_column(String(100), default=PREFER_NOT)

    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class QAEntry(Base):
    """Custom Q&A bank: question pattern -> my answer."""

    __tablename__ = "qa_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pattern: Mapped[str] = mapped_column(String(500))
    answer: Mapped[str] = mapped_column(Text)
    # contains: pattern phrase appears in the question; exact: whole question equals pattern;
    # regex: pattern is a Python regular expression (case-insensitive).
    match_type: Mapped[str] = mapped_column(String(10), default="contains")
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | needs_review | seed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class BlockedCompany(Base):
    __tablename__ = "blocked_companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    domains: Mapped[list] = mapped_column(JSON, default=list)
    # exact: company must equal the name or an alias (after normalization).
    # word:  additionally block any company whose name CONTAINS the primary name as whole words
    #        (e.g. "Google Cloud" for "Google"), but never partial words ("Amazonas").
    match_mode: Mapped[str] = mapped_column(String(10), default="word")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(30), index=True)
    external_id: Mapped[str] = mapped_column(String(200), default="")
    url: Mapped[str] = mapped_column(String(1000))
    apply_url: Mapped[str] = mapped_column(String(1000), default="")
    canonical_url: Mapped[str] = mapped_column(String(1000), index=True)
    board: Mapped[str] = mapped_column(String(200), default="")

    company: Mapped[str] = mapped_column(String(200), default="")
    title: Mapped[str] = mapped_column(String(300), default="")
    company_norm: Mapped[str] = mapped_column(String(200), default="", index=True)
    title_norm: Mapped[str] = mapped_column(String(300), default="", index=True)
    dedupe_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)

    location: Mapped[str] = mapped_column(String(300), default="")
    workplace_type: Mapped[str] = mapped_column(String(20), default="")  # remote|hybrid|onsite|""
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    status: Mapped[str] = mapped_column(String(30), default=JobStatus.QUEUED, index=True)
    status_reason: Mapped[str] = mapped_column(Text, default="")
    priority: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")

    unanswered: Mapped[list] = mapped_column(JSON, default=list)  # [{question, field_type, options, required}]
    filled_fields: Mapped[list] = mapped_column(JSON, default=list)  # [{question, value, source}]
    screenshots: Mapped[list] = mapped_column(JSON, default=list)  # [{stage, file, at}]

    discovered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)


class ActionLog(Base):
    __tablename__ = "action_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    job_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    level: Mapped[str] = mapped_column(String(10), default="INFO")
    action: Mapped[str] = mapped_column(String(50))
    message: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[Any] = mapped_column(JSON, default=dict)


DEFAULT_SOURCES = {
    "greenhouse": True,
    "lever": True,
    "ashby": True,
    "smartrecruiters": True,
    "workday": False,  # Workday nearly always requires an account login -> manual action.
}


def default_search() -> dict:
    return {
        "keywords": [],
        "titles": [],
        "locations": [],
        "workplace_types": [],  # remote | hybrid | onsite
        "experience_levels": [],  # intern | entry | mid | senior | staff | manager
        "posted_within_days": 14,
        "exclude_keywords": [],
    }


class AppSettings(Base):
    """Single-row table with dashboard-editable settings and worker state."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    timezone: Mapped[str] = mapped_column(String(64), default="America/New_York")
    window_start: Mapped[str] = mapped_column(String(5), default="00:00")
    window_end: Mapped[str] = mapped_column(String(5), default="00:00")
    daily_cap: Mapped[int] = mapped_column(Integer, default=25)
    min_delay_seconds: Mapped[int] = mapped_column(Integer, default=120)
    max_delay_seconds: Mapped[int] = mapped_column(Integer, default=360)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=True)
    headless: Mapped[bool] = mapped_column(Boolean, default=True)
    respect_robots_txt: Mapped[bool] = mapped_column(Boolean, default=True)
    discovery_interval_minutes: Mapped[int] = mapped_column(Integer, default=180)
    sources_enabled: Mapped[dict] = mapped_column(JSON, default=lambda: dict(DEFAULT_SOURCES))
    # Per-source list of company boards to search, e.g. {"greenhouse": ["stripe"], "lever": ["netflix"]}
    source_boards: Mapped[dict] = mapped_column(JSON, default=lambda: {k: [] for k in DEFAULT_SOURCES})
    search: Mapped[dict] = mapped_column(JSON, default=default_search)

    worker_state: Mapped[str] = mapped_column(String(10), default="stopped")  # stopped|running|paused
    last_discovery_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
