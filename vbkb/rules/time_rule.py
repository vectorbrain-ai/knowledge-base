"""Time rule: quiet window, rest days, holidays, legacy window, "active", cutoff date and
"sweep due".

Pure: time, settings and system events are passed in. `quiet_rest`, `legacy_from`, `wake_from` and
`cutoff_from` fill `Rest`, `Wake` and the cutoff date from a function that gives the value of a
setting.

The day of a daily share runs 24 hours from the start of the quiet window (`day_key`,
`next_day`); the quota calculators share these helpers and `next_window_start`.

The quiet window applies all day on a rest day or holiday, otherwise by the hours: if
the start is greater than the end, it goes over midnight; if it is smaller, it lies on the same day;
if both are equal, there is no nightly window. The sweep is due if, in the quiet window, the
last complete sweep in the system log is longer ago than `SWEEP_INTERVAL` (or there is none).

The legacy window (`legacy_rest`) says when the AI may prepare legacy cases. It is a `Rest` like
the quiet window and is asked with the same helpers. Without hours of its own it is the quiet
window.

Energy saving mode: all seven weekdays are rest days (`energy_saving`); otherwise continuous
operation. In energy saving mode the machine may sleep whenever nothing is to be done and is woken
at the planned wake times. `wake_times` gives them per weekday from three distances: working day
and free day in the wake window by day, and night in the hours of the legacy window; `next_wake`
gives the next one, `until_wake` the time until then, by which everything that waits for a sign of
life is extended. Whether the machine stays awake now (`stay_awake`): always in continuous
operation; in energy saving mode only in the first round after waking or while the afterglow after
an addon attempt runs. Where continuous operation does not hold the machine (Linux), the caller
asks with the rule of the energy saving mode. Work found is not part of the rule; the places that
work hold the machine awake themselves while they work.
"""

import dataclasses
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from typing import Any

from vbkb import domain

SWEEP_INTERVAL = timedelta(hours=20)
RUN_TYPE_SWEEP = "sweep"
# How far ahead the next start of the quiet window is searched
SEARCH_AT_MOST = timedelta(days=8)
_HOUR = timedelta(hours=1)
_WEEK = frozenset(range(7))
# The settings that decide the wake plan: whether there is one (`times.rest_days`), and those
# `wake_from` reads. After a change the setup has to run again.
WAKE_KEYS = frozenset(
    {
        "times.rest_days",
        "times.quiet_window_start",
        "times.quiet_window_end",
        "times.legacy_window_start",
        "times.legacy_window_end",
        "times.legacy_rest_days",
        "times.wake_every_h",
        "times.wake_free_day_every_h",
        "times.wake_night_every_h",
        "times.wake_window_start",
        "times.wake_window_end",
    }
)

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Rest:
    """The settings of a window that is open by the hours and all day on some days; weekdays with
    0 = Monday. Either the quiet window (`times.quiet_window_start`, `…_end`, `rest_days`,
    `holiday`) or the legacy window (`legacy_rest`)."""

    start: int
    end: int
    rest_days: frozenset[int]
    holiday: frozenset[date]


@_fixed
class Wake:
    """The settings of the wake plan in energy saving mode; a distance of 0 = never wake in this
    range.

    - `every_h`, `start`, `end`: the wake window by day (`times.wake_every_h`,
      `wake_window_start`, `wake_window_end`); `every_h` holds on working days.
    - `free_day_every_h`, `free_days`: the distance in the same window on free days
      (`times.wake_free_day_every_h`, `times.legacy_rest_days`). Take the free days from the
      setting, not from the result of `legacy_rest`: without hours of its own that has the rest
      days of the quiet window, in energy saving mode all seven.
    - `night_every_h`, `night_start`, `night_end`: the night on every day
      (`times.wake_night_every_h`; `start` and `end` of the result of `legacy_rest`).

    `wake_from` fills all of them from the settings.
    """

    every_h: int
    start: int
    end: int
    free_day_every_h: int
    free_days: frozenset[int]
    night_every_h: int
    night_start: int
    night_end: int


def is_rest_day(time: datetime, times: Rest) -> bool:
    """Rest day of the week or registered holiday."""
    return time.weekday() in times.rest_days or time.date() in times.holiday


def in_quiet_window(time: datetime, times: Rest) -> bool:
    """Whether `time` lies in the quiet window."""
    if is_rest_day(time, times):
        return True
    if times.start > times.end:
        return time.hour >= times.start or time.hour < times.end
    return times.start <= time.hour < times.end


def legacy_rest(quiet: Rest, *, start: int, end: int, rest_days: frozenset[int]) -> Rest:
    """The legacy window: when the AI may prepare legacy cases. Ongoing work keeps to `quiet`.

    `quiet` is the quiet window (`times.quiet_window_start`, `…_end`, `rest_days`, `holiday`); the
    others are `times.legacy_window_start`, `times.legacy_window_end` and `times.legacy_rest_days`.

    - `start` equal to `end`: no hours of its own, the result is `quiet` unchanged; `rest_days` is
      then ignored.
    - Otherwise: these hours, and all day on `rest_days` and on the holidays of `quiet`. The rest
      days of `quiet` do not count, not even all seven of the energy saving mode.

    Pass the result to `in_quiet_window` (open now?), `next_window_start` (when next?) and, with
    its `start`, to `day_key`, `day_begin` and `next_day`. Not to `energy_saving` or `sweep_due`:
    those ask about `quiet`. The free days of the legacy window are `rest_days` as passed in, not
    those of the result, which without own hours are the rest days of `quiet`.
    """
    if start == end:
        return quiet
    return Rest(start=start, end=end, rest_days=rest_days, holiday=quiet.holiday)


def day_key(now: datetime, quiet_window_start: int) -> date:
    """The day that runs 24 hours from the start of the quiet window, not from midnight: the date
    of now minus the start hour (`times.quiet_window_start`)."""
    return (now - timedelta(hours=quiet_window_start)).date()


def day_begin(now: datetime, quiet_window_start: int) -> datetime:
    """When the current such day began: the last start hour of the quiet window up to now."""
    current = day_key(now, quiet_window_start)
    return datetime.combine(current, datetime.min.time()) + timedelta(hours=quiet_window_start)


def next_day(now: datetime, quiet_window_start: int) -> datetime:
    """When the next such day begins: the following start hour of the quiet window."""
    return day_begin(now, quiet_window_start) + timedelta(days=1)


def next_window_start(now: datetime, times: Rest) -> datetime | None:
    """The first moment from now in the quiet window, searched per started hour, at most
    `SEARCH_AT_MOST` ahead; none if there is none."""
    moment = now
    while moment <= now + SEARCH_AT_MOST:
        if in_quiet_window(moment, times):
            return moment
        moment = moment.replace(minute=0, second=0, microsecond=0) + _HOUR
    return None


def is_active(newest_file: datetime | None, now: datetime, active_days: int) -> bool:
    """A case is active if its newest file is at most `active_days` days old."""
    if newest_file is None:
        return False
    return now - newest_file <= timedelta(days=active_days)


def before_cutoff(newest_file: datetime | None, cutoff: date | None) -> bool:
    """Whether the newest file of a case is from before the cutoff date (`cutoff_from`), whose own
    day counts as new. Never without a cutoff date or without a file.

    A resting case never prepared that lies before it gets its full text, but no dossier on its
    own; for running, prepared and requested cases do not ask."""
    if newest_file is None or cutoff is None:
        return False
    return newest_file.date() < cutoff


def sweep_due(now: datetime, times: Rest, last_sweep: datetime | None) -> bool:
    """Whether a sweep is due now in the quiet window; `last_sweep` stands in the system log."""
    if not in_quiet_window(now, times):
        return False
    return last_sweep is None or now - last_sweep >= SWEEP_INTERVAL


def last_sweep(events: Iterable[domain.SystemEvent]) -> datetime | None:
    """End of the last sweep that ended without a reason (i.e. completely)."""
    end = None
    for event in sorted(events, key=lambda e: e.id):
        if (
            event.event is domain.Event.RUN_FINISH
            and event.run_type == RUN_TYPE_SWEEP
            and event.text is None
        ):
            end = event.time
    return end


def energy_saving(times: Rest) -> bool:
    """Energy saving mode: all seven weekdays are rest days."""
    return _WEEK <= times.rest_days


def quiet_rest(value: Callable[[str], Any]) -> Rest:
    """The quiet window from the settings; `value` gives the value of a key, for example
    `Settings.value`."""
    return Rest(
        start=value("times.quiet_window_start"),
        end=value("times.quiet_window_end"),
        rest_days=frozenset(value("times.rest_days")),
        holiday=frozenset(date.fromisoformat(day) for day in value("times.holiday")),
    )


def cutoff_from(value: Callable[[str], Any]) -> date | None:
    """The cutoff date for `before_cutoff` from `ai.legacy_prepare_from`, none if that is empty;
    `value` as in `quiet_rest`."""
    day = value("ai.legacy_prepare_from")
    return date.fromisoformat(day) if day else None


def legacy_from(value: Callable[[str], Any]) -> Rest:
    """The legacy window (`legacy_rest`) from the settings; `value` as in `quiet_rest`."""
    return legacy_rest(
        quiet_rest(value),
        start=value("times.legacy_window_start"),
        end=value("times.legacy_window_end"),
        rest_days=frozenset(value("times.legacy_rest_days")),
    )


def wake_from(value: Callable[[str], Any]) -> Wake:
    """The settings of the wake plan, the only place that fills `Wake` from them; `value` as in
    `quiet_rest`. The night is the legacy window, without hours of its own the quiet window.
    Does not ask whether energy saving mode is on: `energy_saving(quiet_rest(value))`."""
    night = legacy_from(value)
    return Wake(
        every_h=value("times.wake_every_h"),
        start=value("times.wake_window_start"),
        end=value("times.wake_window_end"),
        free_day_every_h=value("times.wake_free_day_every_h"),
        free_days=frozenset(value("times.legacy_rest_days")),
        night_every_h=value("times.wake_night_every_h"),
        night_start=night.start,
        night_end=night.end,
    )


def _hours_from(start: int, length: int, every_h: int) -> range:
    """The start hour plus multiples of `every_h`, as long as within `length` hours; hours from 24
    on lie on the following day. Nothing if `every_h` is 0."""
    return range(start, start + length, every_h) if every_h > 0 else range(0)


def wake_times(wake: Wake) -> tuple[tuple[int, ...], ...]:
    """The wake plan of a week: for each weekday (index, 0 = Monday) its full hours (0 to 23),
    sorted, each once; empty = the machine is not woken on this day.

    The only calculation of the wake times. Every range counts from its start in steps of its
    distance, as long as before its end:

    - wake window by day: `(end - start) mod 24` hours, 24 hours if both are equal; distance
      `free_day_every_h` on `free_days`, otherwise `every_h`. If it goes over midnight, the hours
      after midnight belong to the window of the day before and keep its distance.
    - night: `(night_end - night_start) mod 24` hours on every day; none if both are equal.

    Holidays are not known here. Whether the machine is woken at all is asked before, with
    `energy_saving`: in continuous operation there is no wake plan.
    """
    window = (wake.end - wake.start) % 24 or 24
    night = (wake.night_end - wake.night_start) % 24
    week: list[set[int]] = [set() for _ in range(7)]
    for day in range(7):
        every_h = wake.free_day_every_h if day in wake.free_days else wake.every_h
        for hour in (
            *_hours_from(wake.start, window, every_h),
            *_hours_from(wake.night_start, night, wake.night_every_h),
        ):
            week[(day + hour // 24) % 7].add(hour % 24)
    return tuple(tuple(sorted(hours)) for hours in week)


def next_wake(now: datetime, wake: Wake) -> datetime | None:
    """The next planned wake time (`wake_times`) strictly after `now`, searched up to
    `SEARCH_AT_MOST` ahead, so that a plan with a single weekday is found too; none if the plan is
    empty."""
    week = wake_times(wake)
    for days in range(SEARCH_AT_MOST.days + 1):
        day = datetime.combine(now.date() + timedelta(days=days), datetime.min.time())
        for hour in week[day.weekday()]:
            moment = day + timedelta(hours=hour)
            if moment > now:
                return moment
    return None


def until_wake(now: datetime, value: Callable[[str], Any], *, wake_set_up: bool) -> timedelta:
    """How long the machine may sleep from `now` (local time) as planned: in energy saving mode the
    time to the next wake time; zero in continuous operation, without a planned wake time and
    where nothing wakes the machine (`wake_set_up`, from `processes.wake_set_up`). `value` as in
    `quiet_rest`.

    It is the real time: a change of summer time in between counts. Whoever adds it to a time of
    day must do that with a zone."""
    if not wake_set_up or not energy_saving(quiet_rest(value)):
        return timedelta(0)
    following = next_wake(now, wake_from(value))
    if following is None:
        return timedelta(0)
    return timedelta(seconds=following.timestamp() - now.timestamp())


def stay_awake(
    *,
    saving: bool,
    now: datetime,
    last_addon_end: datetime | None,
    afterglow: timedelta,
    woke: bool,
) -> bool:
    """Whether the machine stays awake now: always in continuous operation; in energy saving mode
    in the first round after waking (`woke`) or while the afterglow after the end of the last
    addon attempt runs."""
    if not saving:
        return True
    if woke:
        return True
    return last_addon_end is not None and now - last_addon_end < afterglow
