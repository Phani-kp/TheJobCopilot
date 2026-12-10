"""Lever: public Postings API (api.lever.co/v0/postings) + hosted /apply form."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional
from urllib.parse import urlparse

import httpx

from .base import JobAdapter, JobPosting, infer_workplace

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Page

API = "https://api.lever.co/v0/postings"


class LeverAdapter(JobAdapter):
    name = "lever"
    display_name = "Lever"
    board_help = "Company slug from jobs.lever.co/<slug> (e.g. 'netflix')"
    submit_selectors = ("#btn-submit", "button[type=submit]:has-text('Submit')", "button:has-text('Submit application')")
    confirmation_url_patterns = ("/thanks", "confirmation", "thank")

    def matches_url(self, url: str) -> bool:
        return (urlparse(url).hostname or "").lower() in ("jobs.lever.co", "jobs.eu.lever.co")

    def _to_posting(self, board: str, j: dict) -> JobPosting:
        cats = j.get("categories") or {}
        loc = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        wp = (j.get("workplaceType") or "").lower()
        wp = {"on-site": "onsite", "onsite": "onsite", "remote": "remote", "hybrid": "hybrid"}.get(wp, "")
        created = j.get("createdAt")
        posted = (
            datetime.fromtimestamp(created / 1000, tz=timezone.utc).replace(tzinfo=None) if created else None
        )
        hosted = j.get("hostedUrl") or f"https://jobs.lever.co/{board}/{j.get('id')}"
        return JobPosting(
            source=self.name,
            url=hosted,
            apply_url=j.get("applyUrl") or hosted.rstrip("/") + "/apply",
            title=(j.get("text") or "").strip(),
            company=board.replace("-", " ").title(),  # refined from the page title before submit
            location=loc or "",
            workplace_type=wp or infer_workplace(loc or "", cats.get("commitment") or ""),
            posted_at=posted,
            external_id=str(j.get("id")),
            board=board,
            description=(j.get("descriptionPlain") or "")[:4000],
        )

    def discover(self, board: str, client: httpx.Client, search_text: str = "",
                 with_description: bool = True) -> list[JobPosting]:
        r = client.get(f"{API}/{board}", params={"mode": "json"})
        r.raise_for_status()
        return [self._to_posting(board, j) for j in r.json()]

    def fetch_posting(self, url: str, client: httpx.Client) -> Optional[JobPosting]:
        m = re.search(r"lever\.co/([^/]+)/([0-9a-f-]{36})", url)
        if not m:
            return None
        r = client.get(f"{API}/{m.group(1)}/{m.group(2)}")
        return self._to_posting(m.group(1), r.json()) if r.status_code == 200 else None

    def application_url(self, job_url: str) -> str:
        u = job_url.split("?")[0].rstrip("/")
        return u if u.endswith("/apply") else u + "/apply"

    def company_from_page(self, page: "Page") -> Optional[str]:
        # Lever page titles look like "Company - Job Title"
        title = page.title() or ""
        if " - " in title:
            return title.split(" - ")[0].strip()
        return super().company_from_page(page)
