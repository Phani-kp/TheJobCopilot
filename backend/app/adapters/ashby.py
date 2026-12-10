"""Ashby: public Posting API (api.ashbyhq.com/posting-api) + jobs.ashbyhq.com application form."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Optional
from urllib.parse import urlparse

import httpx

from .base import JobAdapter, JobPosting, infer_workplace
from .greenhouse import parse_iso

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Page

API = "https://api.ashbyhq.com/posting-api/job-board"


class AshbyAdapter(JobAdapter):
    name = "ashby"
    display_name = "Ashby"
    board_help = "Board name from jobs.ashbyhq.com/<name> (e.g. 'ramp')"
    submit_selectors = (
        "button:has-text('Submit Application')",
        "button[type=submit]:has-text('Submit')",
    )
    confirmation_texts = JobAdapter.confirmation_texts + ("successfully submitted",)

    def matches_url(self, url: str) -> bool:
        return (urlparse(url).hostname or "").lower() == "jobs.ashbyhq.com"

    def _to_posting(self, board: str, company: str, j: dict) -> JobPosting:
        jid = str(j.get("id"))
        loc = j.get("location") or ""
        wp = (j.get("workplaceType") or "").lower().replace("-", "")
        wp = {"onsite": "onsite", "remote": "remote", "hybrid": "hybrid"}.get(wp, "")
        if not wp and j.get("isRemote"):
            wp = "remote"
        job_url = j.get("jobUrl") or f"https://jobs.ashbyhq.com/{board}/{jid}"
        return JobPosting(
            source=self.name,
            url=job_url,
            apply_url=j.get("applyUrl") or job_url.rstrip("/") + "/application",
            title=(j.get("title") or "").strip(),
            company=company,
            location=loc,
            workplace_type=wp or infer_workplace(loc),
            posted_at=parse_iso(j.get("publishedAt")),
            external_id=jid,
            board=board,
            description=(j.get("descriptionPlain") or "")[:4000],
        )

    def discover(self, board: str, client: httpx.Client, search_text: str = "",
                 with_description: bool = True) -> list[JobPosting]:
        r = client.get(f"{API}/{board}", params={"includeCompensation": "false"})
        r.raise_for_status()
        data = r.json()
        company = (data.get("organizationName") or data.get("name") or board.replace("-", " ").title())
        return [self._to_posting(board, company, j) for j in data.get("jobs", []) if j.get("isListed", True)]

    def fetch_posting(self, url: str, client: httpx.Client) -> Optional[JobPosting]:
        m = re.search(r"jobs\.ashbyhq\.com/([^/]+)/([0-9a-f-]{36})", url)
        if not m:
            return None
        for p in self.discover(m.group(1), client):
            if p.external_id == m.group(2):
                return p
        return None

    def application_url(self, job_url: str) -> str:
        u = job_url.split("?")[0].rstrip("/")
        return u if u.endswith("/application") else u + "/application"

    def company_from_page(self, page: "Page") -> Optional[str]:
        title = page.title() or ""
        # "Job Title @ Company" or "Company - Job Title"
        if " @ " in title:
            return title.rsplit(" @ ", 1)[1].strip()
        return super().company_from_page(page)
