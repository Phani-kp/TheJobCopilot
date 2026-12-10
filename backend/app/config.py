"""Process-level configuration loaded from environment variables / .env.

User-editable runtime settings (schedule, caps, dry run, sources...) live in the
database (see models.AppSettings) so they can be changed from the dashboard.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_prefix="JOBPILOT_",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = 8000
    data_dir: Path = BACKEND_DIR / "data"
    database_url: str = ""
    log_level: str = "INFO"
    user_agent: str = "JobPilot/1.0 (personal job application assistant)"
    enable_scheduler: bool = True
    # HTTP Basic auth for the whole app. Required when hosting anywhere but 127.0.0.1.
    auth_username: str = "jobpilot"
    auth_password: str = ""
    # Also search the built-in list of ~500 company boards (app/data/curated_boards.json).
    use_curated_boards: bool = True
    # Schedule applied on every start (HH:MM). Equal values = run 24 hours (the default).
    # This overrides what is saved in Settings. To manage the window from the dashboard instead,
    # set JOBPILOT_WINDOW_START and JOBPILOT_WINDOW_END to empty strings.
    window_start: str = "00:00"
    window_end: str = "00:00"

    @property
    def resolved_data_dir(self) -> Path:
        d = self.data_dir if self.data_dir.is_absolute() else ROOT_DIR / self.data_dir
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.resolved_data_dir / 'jobpilot.db').as_posix()}"

    @property
    def uploads_dir(self) -> Path:
        p = self.resolved_data_dir / "uploads"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def screenshots_dir(self) -> Path:
        p = self.resolved_data_dir / "screenshots"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def logs_dir(self) -> Path:
        p = self.resolved_data_dir / "logs"
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()
