"""Never apply to the same job twice: dedupe by canonical URL + company + title."""
from __future__ import annotations

import hashlib
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..utils import normalize_text
from .blocklist import normalize_company

# Query params that identify a job (everything else - utm_*, source, gh_src... - is dropped).
_KEEP_PARAMS = {"gh_jid", "jobid", "job_id", "jid", "id", "for", "token"}
# Trailing path segments that point at the application form rather than the posting.
_APPLY_SUFFIXES = ("/apply", "/application", "/applynow")


def canonicalize_url(url: str) -> str:
    if not url:
        return ""
    p = urlparse(url.strip() if "://" in url else f"https://{url.strip()}")
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = p.path.rstrip("/")
    lowered = path.lower()
    for suf in _APPLY_SUFFIXES:
        if lowered.endswith(suf):
            path = path[: -len(suf)]
            break
    params = sorted((k.lower(), v) for k, v in parse_qsl(p.query) if k.lower() in _KEEP_PARAMS)
    return urlunparse(("https", host, path, "", urlencode(params), ""))


def make_dedupe_key(url: str, company: str, title: str) -> str:
    raw = f"{canonicalize_url(url)}|{normalize_company(company)}|{normalize_text(title)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def find_duplicate(db: Session, url: str, company: str, title: str, exclude_id: Optional[int] = None):
    """A job is a duplicate if it has the same canonical URL, the same dedupe key, or the same
    normalized company + title (the same role reposted under a different URL)."""
    from ..models import Job

    canon = canonicalize_url(url)
    cnorm, tnorm = normalize_company(company), normalize_text(title)
    conds = [Job.canonical_url == canon, Job.dedupe_key == make_dedupe_key(url, company, title)]
    if cnorm and tnorm:
        conds.append((Job.company_norm == cnorm) & (Job.title_norm == tnorm))
    q = db.query(Job).filter(or_(*conds))
    if exclude_id is not None:
        q = q.filter(Job.id != exclude_id)
    return q.first()
