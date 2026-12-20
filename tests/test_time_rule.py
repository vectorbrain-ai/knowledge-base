"""Tests for `rules.time_rule`: quiet window, rest days, holidays, "active" and "sweep due".

The rule is pure: time and settings are passed in.
"""

from datetime import date, datetime, timedelta

import pytest

from vbkb import domain
from vbkb.rules import time_rule

DEFAULT = time_rule.Rest(start=22, end=4, rest_days=frozenset({5, 6}), holiday=frozenset())


def around(day: int, hour: int, minute: int = 0) -> datetime:
    """December 2026: the 7th = Monday, 11th = Friday, 12th = Saturday, 13th = Sunday."""
    return datetime(2026, 12, day, hour, minute)


# --- Quiet window across midnight -------------------------------------------------------------


@pytest.mark.parametrize(
    ("time", "quiet"),
    [
        (around(8, 21, 59), False),
        (around(8, 22, 0), True),  # exact boundary: 20/22 o'clock rest
        (around(8, 23, 59), True),
        (around(9, 0, 0), True),
        (around(9, 3, 59), True),
        (around(9, 4, 0), False),  # exact boundary: 4/6 o'clock work
        (around(9, 10, 0), False),
    ],
)
def test_quiet_window_across_midnight(time, quiet):
    assert time_rule.in_quiet_window(time, DEFAULT) is quiet


def test_config_boundaries_apply_exactly():
    times = time_rule.Rest(start=20, end=6, rest_days=frozenset({5, 6}), holiday=frozenset())
    assert time_rule.in_quiet_window(around(8, 19, 59), times) is False
    assert time_rule.in_quiet_window(around(8, 20, 0), times) is True
    assert time_rule.in_quiet_window(around(9, 5, 59), times) is True
    assert time_rule.in_quiet_window(around(9, 6, 0), times) is False


def test_quiet_window_without_midnight_applies_same_day():
    times = time_rule.Rest(start=1, end=5, rest_days=frozenset(), holiday=frozenset())
    assert time_rule.in_quiet_window(around(8, 0, 59), times) is False
    assert time_rule.in_quiet_window(around(8, 1, 0), times) is True
    assert time_rule.in_quiet_window(around(8, 4, 59), times) is True
    assert time_rule.in_quiet_window(around(8, 5, 0), times) is False
    assert time_rule.in_quiet_window(around(8, 23, 0), times) is False


def test_start_equal_to_end_means_no_night_window_only_rest_days():
    times = time_rule.Rest(start=22, end=22, rest_days=frozenset({6}), holiday=frozenset())
    assert time_rule.in_quiet_window(around(8, 23, 0), times) is False
    assert time_rule.in_quiet_window(around(9, 2, 0), times) is False
    assert time_rule.in_quiet_window(around(13, 11, 0), times) is True  # Sunday all day


# --- Rest days and holidays -------------------------------------------------------------------


@pytest.mark.parametrize("day", [12, 13])
def test_weekend_is_quiet_window_all_day(day):
    for hour in (0, 4, 10, 13, 21):
        assert time_rule.in_quiet_window(around(day, hour), DEFAULT) is True
        assert time_rule.is_rest_day(around(day, hour), DEFAULT) is True


def test_weekday_daytime_is_no_quiet_window():
    assert time_rule.is_rest_day(around(8, 10), DEFAULT) is False
    assert time_rule.in_quiet_window(around(8, 10), DEFAULT) is False  # Tuesday 10:00


def test_rest_days_come_from_config():
    times = time_rule.Rest(start=22, end=4, rest_days=frozenset({0}), holiday=frozenset())
    assert time_rule.in_quiet_window(around(7, 13), times) is True  # Monday
    assert (
        time_rule.in_quiet_window(around(12, 13), times) is False
    )  # Saturday is a working day here


def test_holiday_counts_like_a_rest_day():
    times = time_rule.Rest(
        start=22, end=4, rest_days=frozenset({5, 6}), holiday=frozenset({date(2026, 12, 25)})
    )
    assert time_rule.is_rest_day(datetime(2026, 12, 25, 13, 0), times) is True
    assert time_rule.in_quiet_window(datetime(2026, 12, 25, 13, 0), times) is True
    assert time_rule.in_quiet_window(datetime(2026, 12, 24, 13, 0), times) is False
    assert time_rule.in_quiet_window(datetime(2026, 12, 26, 13, 0), times) is True  # Saturday


def test_forgotten_holiday_is_a_working_day():
    assert time_rule.in_quiet_window(datetime(2026, 12, 25, 13, 0), DEFAULT) is False


# --- "active" ---------------------------------------------------------------------------------


def test_active_from_newest_file():
    now = around(8, 10)
    assert time_rule.is_active(now - timedelta(days=1), now, 75) is True
    assert time_rule.is_active(now - timedelta(days=200), now, 75) is False


def test_active_boundary_is_the_span_from_config():
    now = around(8, 10)
    assert time_rule.is_active(now - timedelta(days=75), now, 75) is True
    assert time_rule.is_active(now - timedelta(days=75, seconds=1), now, 75) is False
    assert time_rule.is_active(now - timedelta(days=75, seconds=1), now, 100) is True


def test_active_without_file_is_not_active():
    assert time_rule.is_active(None, around(8, 10), 75) is False


# --- Sweep due (system log) -------------------------------------------------------------------


def test_sweep_never_during_the_day():
    assert time_rule.sweep_due(around(8, 10), DEFAULT, None) is False


def test_sweep_in_first_night_round_without_earlier_one():
    assert time_rule.sweep_due(around(8, 22, 0), DEFAULT, None) is True


def test_sweep_once_per_night():
    sweep = around(8, 22, 5)
    assert time_rule.sweep_due(around(8, 22, 10), DEFAULT, sweep) is False
    assert time_rule.sweep_due(around(9, 2, 0), DEFAULT, sweep) is False  # night round after that
    assert time_rule.sweep_due(around(9, 22, 5), DEFAULT, sweep) is True  # next evening


def test_sweep_per_day_on_weekend():
    free_day = around(11, 22, 5)
    assert time_rule.sweep_due(around(12, 3, 0), DEFAULT, free_day) is False
    assert time_rule.sweep_due(around(12, 12, 0), DEFAULT, free_day) is False  # only after ~20 h
    assert time_rule.sweep_due(around(12, 18, 6), DEFAULT, free_day) is True  # Saturday evening
    assert time_rule.sweep_due(around(13, 13, 0), DEFAULT, around(12, 18, 6)) is False
    assert time_rule.sweep_due(around(13, 18, 6), DEFAULT, around(12, 18, 6)) is True


def test_sweep_interval_exact():
    last = around(12, 9, 0)
    interval = time_rule.SWEEP_INTERVAL
    assert time_rule.sweep_due(last + interval - timedelta(seconds=1), DEFAULT, last) is False
    assert time_rule.sweep_due(last + interval, DEFAULT, last) is True


def test_sweep_skipped_after_the_quiet_window():
    # Machine was off at 22:00 and returns only at 4:00: no sweep this night.
    assert time_rule.sweep_due(around(9, 4, 0), DEFAULT, around(7, 22, 5)) is False


def test_last_sweep_from_system_log():
    events = [
        _event(1, around(7, 22, 0), domain.Event.RUN_BEGIN, "sweep", "sweep-1"),
        _event(2, around(7, 23, 0), domain.Event.RUN_FINISH, "sweep", "sweep-1"),
        _event(3, around(8, 10, 0), domain.Event.RUN_FINISH, "poll", "poll-1"),
        _event(4, around(8, 22, 0), domain.Event.RUN_BEGIN, "sweep", "sweep-2"),
        _event(5, around(8, 22, 30), domain.Event.RUN_FINISH, "sweep", "sweep-2", "Fehler"),
    ]
    # A sweep that ended with an error (reason in the text) or did not end at all does not count.
    assert time_rule.last_sweep(events) == around(7, 23, 0)
    assert time_rule.last_sweep(events[2:]) is None
    assert time_rule.last_sweep([]) is None


def _event(number, time, event, run_type, run, text=None):
    return domain.SystemEvent(
        id=number,
        time=time,
        process=domain.Process.SERVICE,
        event=event,
        run=run,
        run_type=run_type,
        text=text,
    )
