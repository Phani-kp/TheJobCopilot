"""Company block list matching. This is a HARD rule: when in doubt the caller must not apply.

Matching rules (applied to every candidate company name):

1. Normalize: lowercase, strip accents/punctuation, drop ".com", drop legal suffixes
   (Inc, LLC, Corp, Ltd, Corporation, ...). "Amazon.com Services, LLC" -> "amazon services".
2. Exact: the normalized company equals the entry's normalized name or ANY alias
   (also compared with spaces removed, so "WholeFoods" == "Whole Foods").
3. Word mode (per entry, default for the seeded list): the entry's PRIMARY name appears inside
   the company as whole words ("Google Cloud", "Amazon Logistics") - never as a partial word,
   so "Amazonas Consulting" is not blocked. Aliases are always exact-only because several are
   common words (Ring, Meta, Twitch...). Set an entry to "exact" to disable word matching.
4. URL: the job URL host equals or is a subdomain of any blocked domain, OR the ATS board
   slug in the URL (boards.greenhouse.io/<slug>, jobs.lever.co/<slug>, <slug>.myworkdayjobs.com,
   ...) matches a blocked name/alias exactly.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence
from urllib.parse import parse_qs, urlparse

from ..utils import normalize_text

LEGAL_SUFFIXES = {
    "inc", "incorporated", "llc", "l l c", "corp", "corporation", "ltd", "limited", "co",
    "company", "plc", "gmbh", "ag", "sa", "lp", "llp", "pllc", "pbc",
}
_DOTCOM_RE = re.compile(r"\.com\b", re.IGNORECASE)


def normalize_company(name: str | None) -> str:
    if not name:
        return ""
    n = normalize_text(_DOTCOM_RE.sub("", name))
    tokens = n.split()
    if tokens and tokens[0] == "the" and len(tokens) > 1:
        tokens = tokens[1:]
    # Strip trailing legal suffixes repeatedly ("Foo Holdings Co Ltd" -> "foo holdings").
    changed = True
    while changed and len(tokens) > 1:
        changed = False
        for suf in LEGAL_SUFFIXES:
            parts = suf.split()
            if len(tokens) > len(parts) and tokens[-len(parts):] == parts:
                tokens = tokens[: -len(parts)]
                changed = True
                break
    return " ".join(tokens)


def _compact(n: str) -> str:
    return n.replace(" ", "")


def _contains_words(haystack: str, needle: str) -> bool:
    if not haystack or not needle:
        return False
    h, nd = haystack.split(), needle.split()
    return any(h[i : i + len(nd)] == nd for i in range(len(h) - len(nd) + 1))


ATS_SLUG_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^(?:boards|job-boards|boards-api)\.(?:eu\.)?greenhouse\.io$"), "path0"),
    (re.compile(r"^jobs\.(?:eu\.)?lever\.co$"), "path0"),
    (re.compile(r"^jobs\.ashbyhq\.com$"), "path0"),
    (re.compile(r"^(?:jobs|careers)\.smartrecruiters\.com$"), "path0"),
    (re.compile(r"^([a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com$"), "sub0"),
    (re.compile(r"^([a-z0-9-]+)\.myworkdayjobs\.com$"), "sub0"),
]


def extract_url_parts(url: str | None) -> tuple[str, Optional[str]]:
    """Return (host, ats_board_slug)."""
    if not url:
        return "", None
    try:
        p = urlparse(url if "://" in url else f"https://{url}")
    except ValueError:
        return "", None
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path_parts = [x for x in p.path.split("/") if x]
    for pattern, kind in ATS_SLUG_PATTERNS:
        m = pattern.match(host)
        if not m:
            continue
        if kind == "sub0":
            return host, m.group(1)
        if path_parts:
            first = path_parts[0]
            # boards.greenhouse.io/embed/job_app?for=<slug>
            if first == "embed":
                qs = parse_qs(p.query)
                return host, (qs.get("for") or [None])[0]
            # boards-api.greenhouse.io/v1/boards/<slug>/...
            if first == "v1" and len(path_parts) >= 3 and path_parts[1] == "boards":
                return host, path_parts[2]
            # SmartRecruiters oneclick-ui/company/<slug>/...
            if first == "oneclick-ui" and len(path_parts) >= 3:
                return host, path_parts[2]
            # Workday-style locale prefix never appears on these hosts, so first segment is the slug.
            return host, first
        return host, None
    return host, None


@dataclass
class BlockEntry:
    name: str
    aliases: Sequence[str] = field(default_factory=list)
    domains: Sequence[str] = field(default_factory=list)
    match_mode: str = "word"  # exact | word
    enabled: bool = True

    def __post_init__(self) -> None:
        self._primary = normalize_company(self.name)
        self._names = {normalize_company(x) for x in [self.name, *self.aliases]} - {""}
        self._compact = {_compact(x) for x in self._names}
        self._domains = {d.lower().strip().lstrip(".").removeprefix("www.") for d in self.domains if d.strip()}

    def match_name(self, candidate: str) -> Optional[str]:
        n = normalize_company(candidate)
        if not n:
            return None
        if n in self._names or _compact(n) in self._compact:
            return f'company "{candidate}" matches {self.name} (name/alias)'
        if self.match_mode == "word" and _contains_words(n, self._primary):
            return f'company "{candidate}" contains "{self.name}" as whole word(s)'
        return None

    def match_host(self, host: str) -> Optional[str]:
        for d in self._domains:
            if host == d or host.endswith("." + d):
                return f'job URL domain "{host}" belongs to {self.name} ({d})'
        return None

    def match_slug(self, slug: str) -> Optional[str]:
        n = normalize_company(slug.replace("-", " ").replace("_", " "))
        if n and (n in self._names or _compact(n) in self._compact):
            return f'job board "{slug}" belongs to {self.name}'
        return None


@dataclass
class BlockResult:
    blocked: bool
    company: Optional[str] = None  # which blocked entry matched
    reason: str = ""

    def __bool__(self) -> bool:  # allows `if matcher.check(...)`
        return self.blocked


class BlockListMatcher:
    def __init__(self, entries: Iterable[BlockEntry]):
        self.entries = [e for e in entries if e.enabled]

    def check(
        self,
        company: str | None = None,
        url: str | None = None,
        extra_names: Iterable[str] = (),
        extra_urls: Iterable[str] = (),
    ) -> BlockResult:
        names = [x for x in [company, *extra_names] if x and x.strip()]
        urls = [x for x in [url, *extra_urls] if x and x.strip()]
        for entry in self.entries:
            for nm in names:
                why = entry.match_name(nm)
                if why:
                    return BlockResult(True, entry.name, why)
            for u in urls:
                host, slug = extract_url_parts(u)
                if host:
                    why = entry.match_host(host)
                    if why:
                        return BlockResult(True, entry.name, why)
                if slug:
                    why = entry.match_slug(slug)
                    if why:
                        return BlockResult(True, entry.name, why)
        return BlockResult(False)


def matcher_from_db(db) -> BlockListMatcher:
    from ..models import BlockedCompany

    rows = db.query(BlockedCompany).filter(BlockedCompany.enabled.is_(True)).all()
    return BlockListMatcher(
        BlockEntry(r.name, r.aliases or [], r.domains or [], r.match_mode or "word", r.enabled) for r in rows
    )
