"""Workday: discovery via the public CXS job search endpoint used by *.myworkdayjobs.com sites.

Workday applications almost always require creating an account / signing in. JobPilot does
NOT create accounts or log in on your behalf, so these jobs normally end as
"Manual Action Needed" with a link for you to finish by hand. Disabled by default.
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import TYPE_CHECKING, Optional
from urllib.parse import urlparse

import httpx

from ..utils import utcnow
from .base import JobAdapter, JobPosting, infer_workplace

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Page


def parse_posted_on(text: str) -> Optional[object]:
    t = (text or "").lower()
    now = utcnow()
    if "today" in t:
        return now
    if "yesterday" in t:
        return now - timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*days?", t)
    if m:
        return now - timedelta(days=int(m.group(1)))
    return None


class WorkdayAdapter(JobAdapter):
    name = "workday"
    display_name = "Workday"
    board_help = "Host and site, e.g. 'acme.wd5.myworkdayjobs.com/External'"
    apply_button_texts = ("Apply", "Apply Manually")
    submit_selectors = ("button:has-text('Submit')",)

    def matches_url(self, url: str) -> bool:
        return (urlparse(url).hostname or "").lower().endswith("myworkdayjobs.com")

    @staticmethod
    def split_board(board: str) -> tuple[str, str, str]:
        """'acme.wd5.myworkdayjobs.com/External' -> (host, tenant, site)."""
        b = board.replace("https://", "").replace("http://", "").strip("/")
        host, _, rest = b.partition("/")
        parts = [p for p in rest.split("/") if p and not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", p)]
        if not parts:
            raise ValueError("Workday board must look like '<tenant>.wd5.myworkdayjobs.com/<Site>'")
        return host, host.split(".")[0], parts[0]

    def discover(self, board: str, client: httpx.Client, search_text: str = "",
                 with_description: bool = True) -> list[JobPosting]:
        host, tenant, site = self.split_board(board)
        out: list[JobPosting] = []
        offset = 0
        while offset < 400:
            r = client.post(
                f"https://{host}/wday/cxs/{tenant}/{site}/jobs",
                json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": search_text},
            )
            r.raise_for_status()
            data = r.json()
            postings = data.get("jobPostings", [])
            for j in postings:
                path = j.get("externalPath") or ""
                url = f"https://{host}/en-US/{site}{path}"
                loc = j.get("locationsText") or ""
                out.append(
                    JobPosting(
                        source=self.name,
                        url=url,
                        apply_url=url,
                        title=(j.get("title") or "").strip(),
                        company=tenant.replace("-", " ").title(),
                        location=loc,
                        workplace_type=infer_workplace(loc, j.get("remoteType") or ""),
                        posted_at=parse_posted_on(j.get("postedOn") or ""),  # type: ignore[arg-type]
                        external_id=path.rsplit("_", 1)[-1] if "_" in path else path,
                        board=board,
                    )
                )
            offset += len(postings)
            if not postings or offset >= data.get("total", 0):
                break
        return out

    def company_from_page(self, page: "Page") -> Optional[str]:
        host = (urlparse(page.url).hostname or "").split(".")[0]
        return host.replace("-", " ") or super().company_from_page(page)
