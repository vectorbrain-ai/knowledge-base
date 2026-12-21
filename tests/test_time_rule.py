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


# --- Energy saving mode, wake plan, "stay awake?" ---------------------------------------------

ALL_DAYS = frozenset(range(7))
DAYTIME = time_rule.Wake(every_h=2, start=8, end=20)


@pytest.mark.parametrize(
    ("rest_days", "saving"),
    [
        (ALL_DAYS, True),
        (frozenset({5, 6}), False),
        (frozenset({0, 1, 2, 3, 4, 5}), False),
        (frozenset(), False),
    ],
)
def test_energy_saving_only_with_all_seven_rest_days(rest_days, saving):
    times = time_rule.Rest(start=22, end=4, rest_days=rest_days, holiday=frozenset())
    assert time_rule.energy_saving(times) is saving


@pytest.mark.parametrize(
    ("now", "wake"),
    [
        (around(8, 3, 0), around(8, 8, 0)),  # before the window: its start
        (around(8, 8, 30), around(8, 10, 0)),
        (around(8, 17, 59), around(8, 18, 0)),
        (around(8, 18, 0), around(9, 8, 0)),  # exactly on the last wake time: next day
        (around(8, 19, 0), around(9, 8, 0)),
        (around(8, 23, 0), around(9, 8, 0)),
    ],
)
def test_next_wake_in_a_window_by_day(now, wake):
    assert time_rule.next_wake(now, DAYTIME) == wake


def test_next_wake_exactly_on_a_wake_time_is_the_following_one():
    assert time_rule.next_wake(around(8, 10, 0), DAYTIME) == around(8, 12, 0)
    assert time_rule.next_wake(around(8, 8, 0), DAYTIME) == around(8, 10, 0)


@pytest.mark.parametrize(
    ("now", "wake"),
    [
        (around(8, 21, 0), around(8, 22, 0)),
        (around(8, 22, 0), around(9, 1, 0)),
        (around(8, 23, 30), around(9, 1, 0)),
        (around(9, 1, 0), around(9, 4, 0)),  # 4 o'clock lies before the end (5 o'clock)
        (around(9, 4, 0), around(9, 22, 0)),
        (around(9, 12, 0), around(9, 22, 0)),
    ],
)
def test_next_wake_in_a_window_across_midnight(now, wake):
    night = time_rule.Wake(every_h=3, start=22, end=5)
    assert time_rule.next_wake(now, night) == wake


def test_next_wake_with_equal_start_and_end_runs_around_the_clock():
    day_and_night = time_rule.Wake(every_h=5, start=6, end=6)
    # 6, 11, 16, 21, 2 (next day) — then 6 again; the gap before 6 is shorter
    assert time_rule.next_wake(around(8, 21, 0), day_and_night) == around(9, 2, 0)
    assert time_rule.next_wake(around(9, 2, 0), day_and_night) == around(9, 6, 0)
    assert time_rule.next_wake(around(9, 5, 0), day_and_night) == around(9, 6, 0)
    hourly = time_rule.Wake(every_h=1, start=0, end=0)
    assert time_rule.next_wake(around(8, 23, 10), hourly) == around(9, 0, 0)


def test_next_wake_with_every_larger_than_the_window_only_at_the_start():
    once = time_rule.Wake(every_h=24, start=8, end=20)
    assert time_rule.next_wake(around(8, 8, 0), once) == around(9, 8, 0)
    assert time_rule.next_wake(around(8, 7, 0), once) == around(8, 8, 0)


def test_next_wake_never_with_every_0():
    assert time_rule.next_wake(around(8, 7, 0), time_rule.Wake(every_h=0, start=8, end=20)) is None


AFTERGLOW = timedelta(minutes=15)


def test_stay_awake_always_in_continuous_operation():
    for woke in (True, False):
        for last in (None, around(1, 0, 0), around(8, 9, 59)):
            assert (
                time_rule.stay_awake(
                    saving=False,
                    now=around(8, 10, 0),
                    last_addon_end=last,
                    afterglow=AFTERGLOW,
                    woke=woke,
                )
                is True
            )


def test_stay_awake_when_energy_saving_in_the_first_round_after_waking():
    assert (
        time_rule.stay_awake(
            saving=True, now=around(8, 10, 0), last_addon_end=None, afterglow=AFTERGLOW, woke=True
        )
        is True
    )


@pytest.mark.parametrize(
    ("last_addon_end", "awake"),
    [
        (None, False),
        (around(8, 10, 0), True),
        (around(8, 9, 45) + timedelta(seconds=1), True),
        (around(8, 9, 45), False),  # exactly the afterglow ago: over
        (around(8, 9, 0), False),
    ],
)
def test_stay_awake_when_energy_saving_while_the_afterglow_runs(last_addon_end, awake):
    assert (
        time_rule.stay_awake(
            saving=True,
            now=around(8, 10, 0),
            last_addon_end=last_addon_end,
            afterglow=AFTERGLOW,
            woke=False,
        )
        is awake
    )


def test_stay_awake_without_afterglow_only_after_waking():
    assert (
        time_rule.stay_awake(
            saving=True,
            now=around(8, 10, 0),
            last_addon_end=around(8, 10, 0),
            afterglow=timedelta(0),
            woke=False,
        )
        is False
    )


@pytest.mark.parametrize(
    ("now", "begin"),
    [
        (datetime(2030, 6, 5, 10, 30), datetime(2030, 6, 4, 22, 0)),
        (datetime(2030, 6, 5, 21, 59), datetime(2030, 6, 4, 22, 0)),
        (datetime(2030, 6, 5, 22, 0), datetime(2030, 6, 5, 22, 0)),
        (datetime(2030, 6, 5, 23, 15), datetime(2030, 6, 5, 22, 0)),
    ],
)
def test_day_begin_is_the_last_start_of_the_quiet_window(now, begin):
    """The day runs from the start hour of the quiet window (22); the next one 24 hours later."""
    assert time_rule.day_begin(now, 22) == begin
    assert time_rule.next_day(now, 22) == begin + timedelta(days=1)
