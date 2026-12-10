"""Common interface every job-source adapter implements.

To add a source: subclass JobAdapter, implement `matches_url`, `discover` and (optionally)
override the browser hooks, then register it in adapters/__init__.py.
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Optional

import httpx

if TYPE_CHECKING:  # pragma: no cover
    from playwright.sync_api import Frame, Page


@dataclass
class JobPosting:
    source: str
    url: str
    title: str
    company: str
    location: str = ""
    workplace_type: str = ""  # remote | hybrid | onsite | ""
    posted_at: Optional[datetime] = None  # naive UTC
    external_id: str = ""
    apply_url: str = ""
    board: str = ""
    description: str = ""
    extra: dict = field(default_factory=dict)


def infer_workplace(*texts: str) -> str:
    t = " ".join(x for x in texts if x).lower()
    if "hybrid" in t:
        return "hybrid"
    if "remote" in t or "anywhere" in t:
        return "remote"
    if t.strip():
        return "onsite"
    return ""


def strip_html(html: str, limit: int = 4000) -> str:
    text = re.sub(r"<[^>]+>", " ", html or "")
    text = re.sub(r"&nbsp;|&#160;", " ", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


class JobAdapter(ABC):
    name: str = "base"
    display_name: str = "Base"
    # Text on the button/link that opens the application form from the job page.
    apply_button_texts: tuple[str, ...] = ("Apply for this job", "Apply now", "Apply")
    submit_selectors: tuple[str, ...] = (
        "button[type=submit]:has-text('Submit')",
        "input[type=submit]",
        "button:has-text('Submit application')",
        "button:has-text('Submit')",
    )
    next_selectors: tuple[str, ...] = (
        "button:has-text('Next')",
        "button:has-text('Continue')",
        "button:has-text('Save and Continue')",
    )
    confirmation_texts: tuple[str, ...] = (
        "thank you for applying",
        "thanks for applying",
        "application has been submitted",
        "application was submitted",
        "application submitted",
        "we have received your application",
        "we've received your application",
        "received your application",
        "application received",
    )
    confirmation_url_patterns: tuple[str, ...] = ("confirmation", "thank", "submitted", "success")
    board_help: str = "Company board identifier"

    # ---- discovery -------------------------------------------------------------------------
    @abstractmethod
    def matches_url(self, url: str) -> bool: ...

    @abstractmethod
    def discover(self, board: str, client: httpx.Client, search_text: str = "",
                 with_description: bool = True) -> list[JobPosting]:
        """Return all open postings on a company board (filtering happens in services.discovery)."""

    def fetch_posting(self, url: str, client: httpx.Client) -> Optional[JobPosting]:
        """Metadata for a single job URL (used for manually pasted URLs). Best effort."""
        return None

    def board_from_url(self, url: str) -> str:
        from ..services.blocklist import extract_url_parts

        return extract_url_parts(url)[1] or ""

    # ---- browser hooks ---------------------------------------------------------------------
    def application_url(self, job_url: str) -> str:
        return job_url

    def open_application(self, page: "Page", job_url: str) -> None:
        page.goto(self.application_url(job_url), wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_timeout(1500)
        self.click_apply_if_needed(page)

    def click_apply_if_needed(self, page: "Page") -> None:
        if self.form_visible(page):
            return
        for text in self.apply_button_texts:
            loc = page.get_by_role("link", name=text, exact=False).or_(
                page.get_by_role("button", name=text, exact=False)
            )
            if loc.count() and loc.first.is_visible():
                loc.first.click()
                page.wait_for_load_state("domcontentloaded")
                page.wait_for_timeout(1500)
                return

    def form_visible(self, page: "Page") -> bool:
        loc = page.locator("form input:visible, form textarea:visible")
        return loc.count() >= 2

    def form_frame(self, page: "Page") -> "Frame":
        """Frame containing the form (override when the form is inside an iframe)."""
        return page.main_frame

    def company_from_page(self, page: "Page") -> Optional[str]:
        """Company name as shown on the page, for the final block-list re-check."""
        meta = page.locator("meta[property='og:site_name']")
        if meta.count():
            v = meta.first.get_attribute("content")
            if v:
                return v.strip()
        return None
