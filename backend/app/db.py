"""Database engine/session setup. SQLite by default; any SQLAlchemy URL works."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    kwargs: dict = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    eng = create_engine(url, **kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            if ":memory:" not in url:
                cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return eng


engine = make_engine(get_settings().resolved_database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, class_=Session)


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db(bind: Engine | None = None) -> None:
    from . import models  # noqa: F401  (register tables)
    from .services.seed import seed_defaults

    eng = bind or engine
    Base.metadata.create_all(eng)
    factory = sessionmaker(bind=eng, expire_on_commit=False)
    with factory() as db:
        seed_defaults(db)
        _apply_window_override(db)
        db.commit()


def _apply_window_override(db: Session) -> None:
    """JOBPILOT_WINDOW_START / JOBPILOT_WINDOW_END from the environment win over the saved schedule."""
    from .models import AppSettings
    from .services.schedule import parse_hhmm

    cfg = get_settings()
    s = db.get(AppSettings, 1)
    if s is None:
        return
    for field in ("window_start", "window_end"):
        value = getattr(cfg, field).strip()
        if value:
            parse_hhmm(value)  # fail fast on a typo
            setattr(s, field, value)
