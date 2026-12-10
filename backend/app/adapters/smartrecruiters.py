"""SmartRecruiters: public Posting API (api.smartrecruiters.com/v1/companies/<id>/postings)."""
from __future__ import annotations

import re
from typing import TYPE_CHECKING, Optional
from urllib.parse import urlparse

import httpx

from .base import JobAdapter, JobPosting, infer_workplace
from .greenhouse import parse_iso

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Page

API = "https://api.smartrecruiters.com/v1/companies"


class SmartRecruitersAdapter(JobAdapter):
    name = "smartrecruiters"
    display_name = "SmartRecruiters"
    board_help = "Company identifier from jobs.smartrecruiters.com/<Identifier> (e.g. 'Visa')"
    apply_button_texts = ("I'm interested", "Apply Now", "Apply now", "Apply")
    submit_selectors = (
        "button:has-text('Submit')",
        "button[type=submit]",
        "oc-button:has-text('Submit')",
    )

    def matches_url(self, url: str) -> bool:
        return (urlparse(url).hostname or "").lower().endswith("smartrecruiters.com")

    def _to_posting(self, board: str, j: dict) -> JobPosting:
        loc = j.get("location") or {}
        loc_text = loc.get("fullLocation") or ", ".join(
            x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x
        )
        wp = "remote" if loc.get("remote") else "hybrid" if loc.get("hybrid") else ""
        company = (j.get("company") or {}).get("name") or board
        ident = (j.get("company") or {}).get("identifier") or board
        jid = str(j.get("id"))
        url = f"https://jobs.smartrecruiters.com/{ident}/{jid}"
        return JobPosting(
            source=self.name,
            url=url,
            apply_url=url,
            title=(j.get("name") or "").strip(),
            company=company,
            location=loc_text,
            workplace_type=wp or infer_workplace(loc_text),
            posted_at=parse_iso(j.get("releasedDate")),
            external_id=jid,
            board=ident,
            extra={"experience_level": (j.get("experienceLevel") or {}).get("label", "")},
        )

    def discover(self, board: str, client: httpx.Client, search_text: str = "",
                 with_description: bool = True) -> list[JobPosting]:
        out: list[JobPosting] = []
        offset = 0
        while True:
            params = {"limit": 100, "offset": offset}
            if search_text:
                params["q"] = search_text
            r = client.get(f"{API}/{board}/postings", params=params)
            r.raise_for_status()
            data = r.json()
            content = data.get("content", [])
            out += [self._to_posting(board, j) for j in content]
            offset += len(content)
            if not content or offset >= data.get("totalFound", 0) or offset >= 1000:
                return out

    def fetch_posting(self, url: str, client: httpx.Client) -> Optional[JobPosting]:
        m = re.search(r"smartrecruiters\.com/([^/]+)/(\d+)", url)
        if not m:
            return None
        r = client.get(f"{API}/{m.group(1)}/postings/{m.group(2)}")
        return self._to_posting(m.group(1), r.json()) if r.status_code == 200 else None

    def company_from_page(self, page: "Page") -> Optional[str]:
        meta = page.locator("meta[itemprop='hiringOrganization'], [itemprop='hiringOrganization'] [itemprop='name']")
        if meta.count():
            v = meta.first.get_attribute("content") or meta.first.inner_text()
            if v:
                return v.strip()
        return super().company_from_page(page)
