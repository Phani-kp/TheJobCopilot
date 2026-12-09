from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone


def utcnow() -> datetime:
    """Naive UTC timestamp (the storage convention for every DateTime column)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_aware_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


_PUNCT_RE = re.compile(r"[^\w\s]")
_WS_RE = re.compile(r"\s+")


def normalize_text(value: str | None) -> str:
    """Lowercase, strip accents and punctuation, collapse whitespace."""
    if not value:
        return ""
    v = unicodedata.normalize("NFKD", value)
    v = "".join(c for c in v if not unicodedata.combining(c))
    v = v.lower().replace("&", " and ").replace("_", " ")
    v = _PUNCT_RE.sub(" ", v)
    return _WS_RE.sub(" ", v).strip()
