"""Pure schedule-window logic (no DB, no clock reads) so it can be unit tested."""
from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo


def parse_hhmm(value: str) -> time:
    try:
        hh, mm = value.strip().split(":")
        return time(int(hh), int(mm))
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Invalid time {value!r}; expected HH:MM") from exc


def validate_timezone(tz: str) -> str:
    try:
        ZoneInfo(tz)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Unknown timezone {tz!r}") from exc
    return tz


def _aware(now: datetime) -> datetime:
    return now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now


def is_within_window(now: datetime, start: str | time, end: str | time, tz: str) -> bool:
    """True if `now` (naive = UTC) falls in [start, end) in the given timezone.

    The end is exclusive: at exactly 21:00 no new application may START. An application that
    is already running keeps going until it finishes cleanly (the worker only checks the
    window before starting each application).
    Overnight windows (e.g. 22:00-06:00) are supported. start == end (e.g. 09:00-09:00) means a
    full 24-hour window, i.e. always open.
    """
    s = parse_hhmm(start) if isinstance(start, str) else start
    e = parse_hhmm(end) if isinstance(end, str) else end
    t = _aware(now).astimezone(ZoneInfo(tz)).time()
    if s == e:
        return True
    if s < e:
        return s <= t < e
    return t >= s or t < e


def next_window_start(now: datetime, start: str | time, end: str | time, tz: str) -> Optional[datetime]:
    """Next moment (aware, in tz) the window opens. Returns `now` (localised) if already inside."""
    s = parse_hhmm(start) if isinstance(start, str) else start
    e = parse_hhmm(end) if isinstance(end, str) else end
    zone = ZoneInfo(tz)
    local = _aware(now).astimezone(zone)
    if is_within_window(now, s, e, tz):
        return local
    candidate = datetime.combine(local.date(), s, tzinfo=zone)
    if candidate <= local:
        candidate = datetime.combine(local.date() + timedelta(days=1), s, tzinfo=zone)
    return candidate


def local_day_bounds_utc(now: datetime, tz: str) -> tuple[datetime, datetime]:
    """[start, end) of the user's local calendar day containing `now`, as naive UTC."""
    zone = ZoneInfo(tz)
    local = _aware(now).astimezone(zone)
    start_local = datetime.combine(local.date(), time(0, 0), tzinfo=zone)
    end_local = datetime.combine(local.date() + timedelta(days=1), time(0, 0), tzinfo=zone)
    to_utc = lambda d: d.astimezone(timezone.utc).replace(tzinfo=None)  # noqa: E731
    return to_utc(start_local), to_utc(end_local)


def random_delay_seconds(min_s: int, max_s: int, rng: random.Random | None = None) -> float:
    lo, hi = sorted((max(0, int(min_s)), max(0, int(max_s))))
    return (rng or random).uniform(lo, hi)


@dataclass
class GateDecision:
    allowed: bool
    reason: str = ""


def can_start_application(
    now: datetime,
    *,
    worker_state: str,
    window_start: str,
    window_end: str,
    tz: str,
    applied_today: int,
    daily_cap: int,
    next_allowed_at: Optional[datetime] = None,
) -> GateDecision:
    """Everything that must be true before the worker may START a new application."""
    if worker_state != "running":
        return GateDecision(False, f"worker is {worker_state}")
    if not is_within_window(now, window_start, window_end, tz):
        return GateDecision(False, f"outside schedule window {window_start}-{window_end} {tz}")
    if applied_today >= daily_cap:
        return GateDecision(False, f"daily cap reached ({applied_today}/{daily_cap})")
    if next_allowed_at is not None and _aware(now) < _aware(next_allowed_at):
        return GateDecision(False, "waiting for human-paced delay")
    return GateDecision(True, "ok")
