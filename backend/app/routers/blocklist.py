from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import BlockedCompany, Job, JobStatus
from ..schemas import BlockIn, BlockOut, BlockTestIn
from ..services.actionlog import log_action
from ..services.blocklist import matcher_from_db
from ..utils import utcnow

router = APIRouter(prefix="/api/blocklist", tags=["blocklist"])


def _clean(xs: list[str]) -> list[str]:
    seen, out = set(), []
    for x in xs:
        x = x.strip()
        if x and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out


def _reapply(db: Session) -> int:
    """After the list changes, block any QUEUED job that now matches."""
    matcher = matcher_from_db(db)
    n = 0
    for job in db.query(Job).filter(Job.status == JobStatus.QUEUED).all():
        v = matcher.check(job.company, job.url, extra_names=[job.board] if job.board else [],
                          extra_urls=[job.apply_url] if job.apply_url else [])
        if v.blocked:
            job.status, job.status_reason, job.finished_at = JobStatus.BLOCKED, f"Blocked company: {v.reason}", utcnow()
            log_action(db, "blocklist_check", "Blocked company", job.id, result="blocked", stage="list_updated",
                       detail=v.reason)
            n += 1
    return n


@router.get("", response_model=list[BlockOut])
def list_blocked(db: Session = Depends(get_db)):
    return db.query(BlockedCompany).order_by(BlockedCompany.name).all()


@router.post("", response_model=BlockOut)
def create_blocked(body: BlockIn, db: Session = Depends(get_db)):
    data = body.model_dump()
    data["aliases"], data["domains"] = _clean(body.aliases), _clean(body.domains)
    b = BlockedCompany(**data)
    db.add(b)
    db.flush()
    log_action(db, "blocklist_changed", f"Added {b.name}")
    _reapply(db)
    db.commit()
    return b


@router.put("/{bid}", response_model=BlockOut)
def update_blocked(bid: int, body: BlockIn, db: Session = Depends(get_db)):
    b = db.get(BlockedCompany, bid)
    if not b:
        raise HTTPException(404)
    data = body.model_dump()
    data["aliases"], data["domains"] = _clean(body.aliases), _clean(body.domains)
    for k, v in data.items():
        setattr(b, k, v)
    db.flush()
    log_action(db, "blocklist_changed", f"Updated {b.name}")
    _reapply(db)
    db.commit()
    return b


@router.delete("/{bid}")
def delete_blocked(bid: int, db: Session = Depends(get_db)):
    b = db.get(BlockedCompany, bid)
    if b:
        log_action(db, "blocklist_changed", f"Removed {b.name}", level="WARNING")
        db.delete(b)
        db.commit()
    return {"ok": True}


@router.post("/test")
def test_blocked(body: BlockTestIn, db: Session = Depends(get_db)):
    v = matcher_from_db(db).check(body.company or None, body.url or None)
    return {"blocked": v.blocked, "company": v.company, "reason": v.reason}
