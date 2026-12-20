"""Tests for `base.clock`: clock, pause and the time statement."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from tests.environment.fake_clock import FakeClock
from vbkb.base import clock


def test_time_fact_is_local_iso_without_zone_to_the_second():
    assert clock.time_fact(datetime(2026, 12, 7, 8, 15, 3, 999999)) == "2026-12-07T08:15:03"


def test_time_fact_with_zone_becomes_local_time():
    with_zone = datetime(2026, 12, 7, 7, 15, 3, tzinfo=UTC)
    expected = with_zone.astimezone().replace(tzinfo=None)
    assert clock.time_fact(with_zone) == expected.strftime("%Y-%m-%dT%H:%M:%S")
    plus_two = datetime(2026, 12, 7, 9, 15, 3, tzinfo=timezone(timedelta(hours=2)))
    assert clock.time_fact(plus_two) == clock.time_fact(with_zone)


def test_time_fact_read():
    assert clock.time_fact_read("2026-12-07T08:15:03") == datetime(2026, 12, 7, 8, 15, 3)


@pytest.mark.parametrize(
    "text",
    [
        "2026-12-07 08:15:03",
        "2026-12-07T08:15",
        "2026-12-07T08:15:03.5",
        "2026-12-07T08:15:03+01:00",
        "2026-12-7T8:15:03",
        "07.12.2026 08:15",
        "",
    ],
)
def test_time_fact_read_is_strict(text):
    with pytest.raises(ValueError):
        clock.time_fact_read(text)


def test_real_clock():
    beforehand = datetime.now()
    now = clock.now()
    assert now.tzinfo is None
    assert beforehand <= now <= datetime.now()
    first = clock.monotonic()
    clock.sleep(0.01)
    assert clock.monotonic() - first >= 0.005


def test_set_clock_fits(monkeypatch):
    fake_clock = FakeClock(datetime(2026, 12, 7, 8, 15, 3))
    fake_clock.insert(monkeypatch, clock)
    clock.sleep(30)
    assert clock.time_fact(clock.now()) == "2026-12-07T08:15:33"
    assert clock.monotonic() == 30.0
    assert fake_clock.pauses == [30]
