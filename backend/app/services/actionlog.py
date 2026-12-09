"""Every action goes to the rotating log file AND the action_logs table."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..config import get_settings

logger = logging.getLogger("jobpilot")


def setup_logging() -> None:
    s = get_settings()
    root = logging.getLogger()
    if any(getattr(h, "_jobpilot", False) for h in root.handlers):
        return
    root.setLevel(s.log_level.upper())
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(s.logs_dir / "jobpilot.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    fh._jobpilot = True  # type: ignore[attr-defined]
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    sh._jobpilot = True  # type: ignore[attr-defined]
    root.addHandler(fh)
    root.addHandler(sh)


def log_action(
    db: Session,
    action: str,
    message: str = "",
    job_id: Optional[int] = None,
    level: str = "INFO",
    **details: Any,
) -> None:
    from ..models import ActionLog

    logger.log(getattr(logging, level.upper(), logging.INFO), "[job %s] %s: %s %s", job_id or "-", action, message,
               details or "")
    db.add(ActionLog(job_id=job_id, level=level.upper(), action=action, message=message, details=details or {}))
    db.flush()
