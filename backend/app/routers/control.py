"""Settings + worker control (Start / Pause / Resume / Stop / Discover now)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from ..adapters import ADAPTERS
from ..db import get_db
from ..models import AppSettings
from ..schemas import SettingsIn, SettingsOut
from ..services.actionlog import log_action
from ..services.worker import worker

router = APIRouter(prefix="/api", tags=["control"])


@router.get("/settings", response_model=SettingsOut)
def get_app_settings(db: Session = Depends(get_db)):
    return db.get(AppSettings, 1)


@router.put("/settings", response_model=SettingsOut)
def put_app_settings(body: SettingsIn, db: Session = Depends(get_db)):
    if body.min_delay_seconds > body.max_delay_seconds:
        raise HTTPException(400, "Minimum delay must be <= maximum delay")
    s = db.get(AppSettings, 1)
    changes = {}
    for k, v in body.model_dump().items():
        if k == "source_boards":
            v = {name: [b.strip() for b in boards if b.strip()] for name, boards in v.items() if name in ADAPTERS}
        if k == "sources_enabled":
            v = {name: bool(v.get(name, False)) for name in ADAPTERS}
        if getattr(s, k) != v:
            changes[k] = v if k not in ("source_boards", "search") else "updated"
        setattr(s, k, v)
    if "dry_run" in changes:
        log_action(db, "mode_changed", "DRY RUN enabled" if s.dry_run else "LIVE MODE enabled - submit will be clicked",
                   level="WARNING" if not s.dry_run else "INFO")
    log_action(db, "settings_updated", "Settings saved", changes=changes)
    db.commit()
    return s


@router.get("/sources")
def sources():
    return [{"name": a.name, "display_name": a.display_name, "board_help": a.board_help} for a in ADAPTERS.values()]


@router.get("/worker/status")
def worker_status():
    return worker.status()


@router.post("/worker/{action}")
def worker_action(action: str):
    mapping = {"start": "running", "resume": "running", "pause": "paused", "stop": "stopped"}
    if action not in mapping:
        raise HTTPException(404)
    worker.set_state(mapping[action])
    return worker.status()


@router.post("/discovery/run")
async def discovery_now():
    if worker.discovery_running:
        raise HTTPException(409, "Discovery already running")
    result = await run_in_threadpool(worker.discovery_tick, True)
    return result or {}
