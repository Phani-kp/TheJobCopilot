from __future__ import annotations

from typing import Optional

from .ashby import AshbyAdapter
from .base import JobAdapter, JobPosting
from .greenhouse import GreenhouseAdapter
from .lever import LeverAdapter
from .smartrecruiters import SmartRecruitersAdapter
from .workday import WorkdayAdapter

ADAPTERS: dict[str, JobAdapter] = {
    a.name: a
    for a in (GreenhouseAdapter(), LeverAdapter(), AshbyAdapter(), SmartRecruitersAdapter(), WorkdayAdapter())
}


def get_adapter(name: str) -> Optional[JobAdapter]:
    return ADAPTERS.get(name)


def adapter_for_url(url: str) -> Optional[JobAdapter]:
    for a in ADAPTERS.values():
        if a.matches_url(url):
            return a
    return None


__all__ = ["ADAPTERS", "JobAdapter", "JobPosting", "adapter_for_url", "get_adapter"]
