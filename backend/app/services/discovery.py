"""Job discovery: query enabled sources, filter, block-list check, dedupe, queue."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

import httpx
from sqlalchemy.orm import Session

from ..adapters import ADAPTERS, JobPosting, adapter_for_url
from ..config import get_settings
from ..models import AppSettings, Job, JobStatus
from ..utils import normalize_text, utcnow
from .actionlog import log_action
from .blocklist import BlockListMatcher, matcher_from_db, normalize_company
from .dedupe import canonicalize_url, find_duplicate, make_dedupe_key

EXPERIENCE_KEYWORDS: dict[str, list[str]] = {
    "intern": ["intern", "internship", "co op", "coop"],
    "entry": ["entry", "junior", "jr", "new grad", "graduate", "associate", " i "],
    "senior": ["senior", "sr", " iii "],
    "staff": ["staff", "principal", "distinguished", "architect"],
    "manager": ["manager", "director", "head of", "lead", "vp"],
}


@dataclass
class SearchFilters:
    keywords: list[str] = field(default_factory=list)
    titles: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    workplace_types: list[str] = field(default_factory=list)
    experience_levels: list[str] = field(default_factory=list)
    posted_within_days: Optional[int] = None
    exclude_keywords: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict | None) -> "SearchFilters":
        d = d or {}
        clean = lambda xs: [x.strip() for x in (xs or []) if isinstance(x, str) and x.strip()]  # noqa: E731
        pwd = d.get("posted_within_days")
        return cls(
            keywords=clean(d.get("keywords")),
            titles=clean(d.get("titles")),
            locations=clean(d.get("locations")),
            workplace_types=[x.lower() for x in clean(d.get("workplace_types"))],
            experience_levels=[x.lower() for x in clean(d.get("experience_levels"))],
            posted_within_days=int(pwd) if pwd not in (None, "", 0) else None,
            exclude_keywords=clean(d.get("exclude_keywords")),
        )


def _level_of(title: str) -> str:
    t = f" {normalize_text(title)} "
    for level in ("intern", "staff", "manager", "senior", "entry"):
        if any(f" {normalize_text(k)} " in t for k in EXPERIENCE_KEYWORDS[level]):
            return level
    return "mid"


def matches_filters(p: JobPosting, f: SearchFilters, now: Optional[datetime] = None) -> tuple[bool, str]:
    now = now or utcnow()
    title_n = normalize_text(p.title)
    blob = f"{title_n} {normalize_text(p.description)}"
    if f.titles and not any(normalize_text(t) in title_n for t in f.titles):
        return False, "title does not match"
    if f.keywords and not any(normalize_text(k) in blob for k in f.keywords):
        return False, "no keyword match"
    if f.exclude_keywords and any(re.search(rf"\b{re.escape(normalize_text(k))}\b", title_n) for k in f.exclude_keywords):
        return False, "excluded keyword in title"
    if f.workplace_types and p.workplace_type and p.workplace_type not in f.workplace_types:
        return False, f"workplace type {p.workplace_type}"
    if f.locations:
        loc_n = normalize_text(p.location)
        remote_ok = "remote" in [normalize_text(x) for x in f.locations] and p.workplace_type == "remote"
        if not remote_ok and not any(normalize_text(l) in loc_n for l in f.locations):
            return False, "location does not match"
    if f.experience_levels and _level_of(p.title) not in f.experience_levels:
        return False, f"experience level {_level_of(p.title)}"
    if f.posted_within_days and p.posted_at and p.posted_at < now - timedelta(days=f.posted_within_days):
        return False, "posted too long ago"
    return True, ""


def http_client() -> httpx.Client:
    return httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": get_settings().user_agent})


def ingest_posting(
    db: Session, p: JobPosting, matcher: BlockListMatcher, priority: int = 0, origin: str = "discovery"
) -> tuple[str, Optional[Job]]:
    """Insert a posting. Returns (outcome, job) where outcome is queued|blocked|duplicate.

    Block-list check #1 happens here, before anything is ever opened.
    """
    dup = find_duplicate(db, p.url, p.company, p.title)
    if dup is not None:
        return "duplicate", dup

    job = Job(
        source=p.source,
        external_id=p.external_id,
        url=p.url,
        apply_url=p.apply_url or p.url,
        canonical_url=canonicalize_url(p.url),
        board=p.board,
        company=p.company,
        title=p.title,
        company_norm=normalize_company(p.company),
        title_norm=normalize_text(p.title),
        dedupe_key=make_dedupe_key(p.url, p.company, p.title),
        location=p.location,
        workplace_type=p.workplace_type,
        posted_at=p.posted_at,
        priority=priority,
    )
    verdict = matcher.check(p.company, p.url, extra_urls=[p.apply_url] if p.apply_url else [],
                            extra_names=[p.board] if p.board else [])
    if verdict.blocked:
        job.status = JobStatus.BLOCKED
        job.status_reason = f"Blocked company: {verdict.reason}"
        job.finished_at = utcnow()
    db.add(job)
    db.flush()
    log_action(db, "job_found", f"{p.company} - {p.title}", job.id, origin=origin, url=p.url, source=p.source)
    if verdict.blocked:
        log_action(db, "blocklist_check", "Blocked company", job.id, result="blocked", matched=verdict.company,
                   detail=verdict.reason, stage="discovery")
        return "blocked", job
    log_action(db, "blocklist_check", "Not blocked", job.id, result="allowed", stage="discovery")
    return "queued", job


def run_discovery(db: Session) -> dict:
    s = db.get(AppSettings, 1)
    filters = SearchFilters.from_dict(s.search)
    matcher = matcher_from_db(db)
    stats = {"found": 0, "matched": 0, "queued": 0, "blocked": 0, "duplicate": 0, "errors": []}
    search_text = " ".join(filters.keywords[:1] or filters.titles[:1])
    enabled = {n for n, on in (s.sources_enabled or {}).items() if on}
    if not any(str(b).strip() for n in enabled for b in ((s.source_boards or {}).get(n) or [])):
        log_action(db, "discovery_error",
                   "No company boards configured for any enabled source; add boards on Search & Queue",
                   level="WARNING")
    with http_client() as client:
        for name, adapter in ADAPTERS.items():
            if not (s.sources_enabled or {}).get(name):
                continue
            for board in (s.source_boards or {}).get(name, []) or []:
                board = board.strip()
                if not board:
                    continue
                try:
                    postings = adapter.discover(board, client, search_text=search_text)
                except Exception as exc:  # noqa: BLE001
                    msg = f"{name}/{board}: {exc}"
                    stats["errors"].append(msg)
                    log_action(db, "discovery_error", msg, level="WARNING")
                    continue
                stats["found"] += len(postings)
                for p in postings:
                    ok, _ = matches_filters(p, filters)
                    if not ok:
                        continue
                    stats["matched"] += 1
                    outcome, _ = ingest_posting(db, p, matcher)
                    stats[outcome] += 1
                db.commit()
    s.last_discovery_at = utcnow()
    log_action(db, "discovery_complete", "Discovery finished", **{k: v for k, v in stats.items() if k != "errors"},
               errors=len(stats["errors"]))
    db.commit()
    return stats


def queue_manual_urls(db: Session, urls: list[str]) -> list[dict]:
    """Manually pasted URLs. Filters are NOT applied (you chose these), the block list IS."""
    s = db.get(AppSettings, 1)
    matcher = matcher_from_db(db)
    results = []
    with http_client() as client:
        for raw in urls:
            url = raw.strip()
            if not url:
                continue
            if not url.startswith("http"):
                url = "https://" + url
            adapter = adapter_for_url(url)
            if adapter is None:
                results.append({"url": url, "outcome": "unsupported", "detail": "No adapter for this site"})
                continue
            if not (s.sources_enabled or {}).get(adapter.name):
                results.append({"url": url, "outcome": "source_disabled", "detail": f"{adapter.display_name} is disabled"})
                continue
            # Check the URL itself before making any request for it.
            pre = matcher.check(None, url)
            posting: Optional[JobPosting] = None
            if not pre.blocked:
                try:
                    posting = adapter.fetch_posting(url, client)
                except Exception:  # noqa: BLE001
                    posting = None
            if posting is None:
                board = adapter.board_from_url(url)
                posting = JobPosting(source=adapter.name, url=url, apply_url=url, title="",
                                     company=board.replace("-", " ").title() if board else "", board=board)
            outcome, job = ingest_posting(db, posting, matcher, priority=10, origin="manual")
            results.append({"url": url, "outcome": outcome, "job_id": job.id if job else None,
                            "detail": job.status_reason if job else ""})
    db.commit()
    return results
