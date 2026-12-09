import random
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.services.schedule import (
    can_start_application,
    is_within_window,
    local_day_bounds_utc,
    next_window_start,
    parse_hhmm,
    random_delay_seconds,
    validate_timezone,
)

NY = "America/New_York"


def ny(y, m, d, hh, mm=0, ss=0):
    """A New York wall-clock time as an aware datetime."""
    return datetime(y, m, d, hh, mm, ss, tzinfo=ZoneInfo(NY))


@pytest.mark.parametrize(
    "when,expected",
    [
        (ny(2026, 12, 9, 8, 59, 59), False),
        (ny(2026, 12, 9, 9, 0, 0), True),  # start is inclusive
        (ny(2026, 12, 9, 13, 30), True),
        (ny(2026, 12, 9, 20, 59, 59), True),
        (ny(2026, 12, 9, 21, 0, 0), False),  # end is exclusive: no NEW application at 21:00
        (ny(2026, 12, 9, 23, 0), False),
        (ny(2026, 12, 10, 3, 0), False),
    ],
)
def test_window_9_to_9_new_york(when, expected):
    assert is_within_window(when, "09:00", "21:00", NY) is expected


def test_naive_datetimes_are_treated_as_utc():
    # 14:00 UTC == 09:00 EST (December)
    assert is_within_window(datetime(2026, 12, 9, 14, 0), "09:00", "21:00", NY)
    assert not is_within_window(datetime(2026, 12, 9, 13, 59), "09:00", "21:00", NY)
    # 02:00 UTC next day == 21:00 EST -> closed
    assert not is_within_window(datetime(2026, 12, 10, 2, 0), "09:00", "21:00", NY)


def test_dst_is_respected():
    # July: New York is UTC-4, so 09:00 local == 13:00 UTC.
    assert is_within_window(datetime(2026, 7, 1, 13, 0), "09:00", "21:00", NY)
    assert not is_within_window(datetime(2026, 7, 1, 12, 59), "09:00", "21:00", NY)


def test_other_timezone():
    when = datetime(2026, 12, 9, 9, 30, tzinfo=ZoneInfo("Asia/Kolkata"))
    assert is_within_window(when, "09:00", "21:00", "Asia/Kolkata")
    assert not is_within_window(when, "09:00", "21:00", NY)  # 23:00 previous day in NY


def test_overnight_and_empty_windows():
    assert is_within_window(ny(2026, 12, 9, 23), "22:00", "06:00", NY)
    assert is_within_window(ny(2026, 12, 9, 5), "22:00", "06:00", NY)
    assert not is_within_window(ny(2026, 12, 9, 12), "22:00", "06:00", NY)

def test_same_start_and_end_means_24_hours():
    for hour in (0, 3, 8, 9, 12, 20, 21, 23):
        assert is_within_window(ny(2026, 12, 9, hour, 30), "09:00", "09:00", NY)
    now = ny(2026, 12, 9, 2, 0)
    assert next_window_start(now, "09:00", "09:00", NY) == now
    assert can_start_application(now, worker_state="running", window_start="09:00", window_end="09:00", tz=NY,
                                 applied_today=0, daily_cap=25).allowed


def test_next_window_start():
    nxt = next_window_start(ny(2026, 12, 9, 22, 0), "09:00", "21:00", NY)
    assert nxt == ny(2026, 12, 10, 9, 0)
    nxt = next_window_start(ny(2026, 12, 9, 7, 0), "09:00", "21:00", NY)
    assert nxt == ny(2026, 12, 9, 9, 0)
    inside = ny(2026, 12, 9, 10, 0)
    assert next_window_start(inside, "09:00", "21:00", NY) == inside


def test_local_day_bounds():
    start, end = local_day_bounds_utc(ny(2026, 12, 9, 23, 30), NY)
    assert start == datetime(2026, 12, 9, 5, 0)  # midnight EST == 05:00 UTC
    assert end - start == timedelta(hours=24)


def test_parse_and_validate():
    assert parse_hhmm("09:05").minute == 5
    with pytest.raises(ValueError):
        parse_hhmm("9am")
    with pytest.raises(ValueError):
        validate_timezone("Mars/Base")
    assert validate_timezone(NY) == NY


def test_random_delay_bounds():
    rng = random.Random(42)
    vals = [random_delay_seconds(120, 360, rng) for _ in range(500)]
    assert all(120 <= v <= 360 for v in vals)
    assert max(vals) - min(vals) > 100  # actually random, not constant
    assert 120 <= random_delay_seconds(360, 120, rng) <= 360  # swapped bounds tolerated


BASE = dict(window_start="09:00", window_end="21:00", tz=NY, daily_cap=25)


def test_gate_allows_when_everything_ok():
    d = can_start_application(ny(2026, 12, 9, 10).astimezone(timezone.utc), worker_state="running", applied_today=0, **BASE)
    assert d.allowed


@pytest.mark.parametrize("state", ["paused", "stopped"])
def test_gate_blocks_when_not_running(state):
    assert not can_start_application(ny(2026, 12, 9, 10), worker_state=state, applied_today=0, **BASE).allowed


def test_gate_blocks_outside_window():
    d = can_start_application(ny(2026, 12, 9, 21, 0), worker_state="running", applied_today=0, **BASE)
    assert not d.allowed and "outside" in d.reason


def test_gate_blocks_at_daily_cap():
    d = can_start_application(ny(2026, 12, 9, 10), worker_state="running", applied_today=25, **BASE)
    assert not d.allowed and "cap" in d.reason
    assert can_start_application(ny(2026, 12, 9, 10), worker_state="running", applied_today=24, **BASE).allowed


def test_gate_waits_for_delay():
    now = ny(2026, 12, 9, 10)
    later = now + timedelta(minutes=3)
    assert not can_start_application(now, worker_state="running", applied_today=0, next_allowed_at=later, **BASE).allowed
    assert can_start_application(later, worker_state="running", applied_today=0, next_allowed_at=later, **BASE).allowed
    # naive next_allowed_at is UTC
    naive = later.astimezone(timezone.utc).replace(tzinfo=None)
    assert can_start_application(later, worker_state="running", applied_today=0, next_allowed_at=naive, **BASE).allowed
