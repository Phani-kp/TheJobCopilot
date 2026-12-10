"""Greenhouse: public Job Board API (boards-api.greenhouse.io) + hosted application form."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional
from urllib.parse import parse_qs, urlparse

import httpx

from .base import JobAdapter, JobPosting, infer_workplace, strip_html

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Page

API = "https://boards-api.greenhouse.io/v1/boards"


def parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


class GreenhouseAdapter(JobAdapter):
    name = "greenhouse"
    display_name = "Greenhouse"
    board_help = "Board token from boards.greenhouse.io/<token> (e.g. 'stripe')"
    submit_selectors = (
        "#submit_app",
        "button[type=submit]:has-text('Submit')",
        "button:has-text('Submit application')",
        "input[type=submit]",
    )

    _HOST_RE = re.compile(r"(^|\.)greenhouse\.io$")

    def matches_url(self, url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        return bool(self._HOST_RE.search(host)) or "gh_jid=" in url

    @staticmethod
    def job_id_from_url(url: str) -> Optional[str]:
        m = re.search(r"/jobs/(\d+)", url)
        if m:
            return m.group(1)
        qs = parse_qs(urlparse(url).query)
        for key in ("gh_jid", "token"):
            if qs.get(key):
                return qs[key][0]
        return None

    def _board_name(self, board: str, client: httpx.Client) -> str:
        try:
            r = client.get(f"{API}/{board}")
            if r.status_code == 200:
                return r.json().get("name") or board
        except httpx.HTTPError:
            pass
        return board

    def _to_posting(self, board: str, company: str, j: dict) -> JobPosting:
        jid = str(j.get("id"))
        loc = (j.get("location") or {}).get("name", "") or ""
        content = strip_html(j.get("content") or "")
        return JobPosting(
            source=self.name,
            url=f"https://job-boards.greenhouse.io/{board}/jobs/{jid}",
            apply_url=f"https://job-boards.greenhouse.io/{board}/jobs/{jid}",
            title=(j.get("title") or "").strip(),
            company=j.get("company_name") or company,
            location=loc,
            workplace_type=infer_workplace(loc),
            posted_at=parse_iso(j.get("first_published") or j.get("updated_at")),
            external_id=jid,
            board=board,
            description=content,
            extra={"absolute_url": j.get("absolute_url")},
        )

    def discover(self, board: str, client: httpx.Client, search_text: str = "",
                 with_description: bool = True) -> list[JobPosting]:
        company = self._board_name(board, client)
        # Full descriptions make large boards several MB; only fetch them when a keyword filter needs them.
        r = client.get(f"{API}/{board}/jobs", params={"content": "true"} if with_description else {})
        r.raise_for_status()
        return [self._to_posting(board, company, j) for j in r.json().get("jobs", [])]

    def fetch_posting(self, url: str, client: httpx.Client) -> Optional[JobPosting]:
        board, jid = self.board_from_url(url), self.job_id_from_url(url)
        if not board or board == "embed" or not jid:
            return None
        r = client.get(f"{API}/{board}/jobs/{jid}")
        if r.status_code != 200:
            return None
        return self._to_posting(board, self._board_name(board, client), r.json())

    # ---- browser hooks -----------------------------------------------------------------------
    def form_visible(self, page: "Page") -> bool:
        return page.locator("#application-form, #application_form, form#application").count() > 0 or super().form_visible(page)

    def company_from_page(self, page: "Page") -> Optional[str]:
        title = page.title() or ""
        m = re.search(r"\bat\s+(.+?)\s*$", title)
        if m:
            return m.group(1).strip()
        return super().company_from_page(page)
