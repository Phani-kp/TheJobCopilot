from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .services.schedule import parse_hhmm, validate_timezone

YesNo = Literal["", "yes", "no"]


class ProfileIn(BaseModel):
    full_name: str = ""
    email: str = ""
    phone: str = ""
    street: str = ""
    city: str = ""
    state: str = ""
    zip_code: str = ""
    country: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    cover_letter_template: str = ""
    authorized_to_work_us: YesNo = ""
    requires_sponsorship: YesNo = ""
    years_experience: str = ""
    current_title: str = ""
    current_employer: str = ""
    degree: str = ""
    school: str = ""
    major: str = ""
    graduation_year: str = ""
    desired_salary: str = ""
    willing_to_relocate: YesNo = ""
    earliest_start_date: str = ""
    notice_period: str = ""
    eeo_gender: str = "I prefer not to answer"
    eeo_race: str = "I prefer not to answer"
    eeo_veteran: str = "I prefer not to answer"
    eeo_disability: str = "I prefer not to answer"

    @field_validator("earliest_start_date")
    @classmethod
    def _iso_date(cls, v: str) -> str:
        if v:
            datetime.strptime(v, "%Y-%m-%d")
        return v


class ProfileOut(ProfileIn):
    model_config = ConfigDict(from_attributes=True)
    resume_path: str = ""
    cover_letter_path: str = ""
    updated_at: Optional[datetime] = None


class QAIn(BaseModel):
    pattern: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    match_type: Literal["contains", "exact", "regex"] = "contains"


class QAOut(QAIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source: str
    created_at: datetime


class BlockIn(BaseModel):
    name: str = Field(min_length=1)
    aliases: list[str] = []
    domains: list[str] = []
    match_mode: Literal["exact", "word"] = "word"
    enabled: bool = True
    notes: str = ""


class BlockOut(BlockIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class BlockTestIn(BaseModel):
    company: str = ""
    url: str = ""


class SettingsIn(BaseModel):
    timezone: str
    window_start: str
    window_end: str
    daily_cap: int = Field(ge=0, le=500)
    min_delay_seconds: int = Field(ge=0, le=86400)
    max_delay_seconds: int = Field(ge=0, le=86400)
    dry_run: bool
    headless: bool
    respect_robots_txt: bool
    discovery_interval_minutes: int = Field(ge=15, le=10080)
    sources_enabled: dict[str, bool]
    source_boards: dict[str, list[str]]
    search: dict[str, Any]

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        return validate_timezone(v)

    @field_validator("window_start", "window_end")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        t = parse_hhmm(v)
        return f"{t.hour:02d}:{t.minute:02d}"


class SettingsOut(SettingsIn):
    model_config = ConfigDict(from_attributes=True)
    worker_state: str
    last_discovery_at: Optional[datetime] = None


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    source: str
    url: str
    apply_url: str
    company: str
    title: str
    location: str
    workplace_type: str
    posted_at: Optional[datetime]
    status: str
    status_reason: str
    attempts: int
    unanswered: list
    filled_fields: list
    screenshots: list
    discovered_at: datetime
    finished_at: Optional[datetime]


class ManualUrlsIn(BaseModel):
    urls: list[str]


class AnswerItem(BaseModel):
    question: str
    answer: str


class AnswersIn(BaseModel):
    answers: list[AnswerItem]
    resubmit: bool = True
