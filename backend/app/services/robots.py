"""robots.txt checks (cached per host for an hour)."""
from __future__ import annotations

import threading
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from ..config import get_settings

_cache: dict[str, tuple[float, RobotFileParser | None]] = {}
_lock = threading.Lock()
TTL = 3600


def _parser_for(origin: str) -> RobotFileParser | None:
    now = time.time()
    with _lock:
        hit = _cache.get(origin)
        if hit and now - hit[0] < TTL:
            return hit[1]
    rp: RobotFileParser | None = RobotFileParser()
    try:
        r = httpx.get(f"{origin}/robots.txt", timeout=10, follow_redirects=True,
                      headers={"User-Agent": get_settings().user_agent})
        if r.status_code >= 400:
            rp = None  # no robots.txt (or not accessible) -> allowed
        else:
            rp.parse(r.text.splitlines())  # type: ignore[union-attr]
    except httpx.HTTPError:
        rp = None
    with _lock:
        _cache[origin] = (now, rp)
    return rp


def is_allowed(url: str) -> bool:
    p = urlparse(url)
    if not p.scheme or not p.hostname:
        return True
    rp = _parser_for(f"{p.scheme}://{p.netloc}")
    if rp is None:
        return True
    return rp.can_fetch(get_settings().user_agent, url)
