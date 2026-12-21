"""Time rule: quiet window, rest days, holidays, "active" and "sweep due".

Pure: time, settings and system events are passed in.

The day of a daily share runs 24 hours from the start of the quiet window (`day_key`,
`next_day`); the quota calculators share these helpers and `next_window_start`.

The quiet window applies all day on a rest day or holiday, otherwise by the hours: if
the start is greater than the end, it goes over midnight; if it is smaller, it lies on the same day;
if both are equal, there is no nightly window. The sweep is due if, in the quiet window, the
last complete sweep in the system log is longer ago than `SWEEP_INTERVAL` (or there is none).

Energy saving mode: all seven weekdays are rest days (`energy_saving`); otherwise continuous
operation. In energy saving mode the machine may sleep whenever nothing is to be done and is woken
at the planned wake times (`next_wake`): from the start of the wake window every `every_h` hours,
as long as before its end; the window goes over midnight like the quiet window, and if start and
end are equal it runs around the clock. The same calculation stands in the setup (task
`vbkb-wake`). Whether the machine stays awake now (`stay_awake`): always in continuous operation;
in energy saving mode only in the first round after waking or while the afterglow after an addon
attempt runs. Work found is not part of the rule; the places that work hold the machine awake
themselves while they work.
"""

import dataclasses
from collections.abc import Iterable
from datetime import date, datetime, timedelta

from vbkb import domain

SWEEP_INTERVAL = timedelta(hours=20)
RUN_TYPE_SWEEP = "sweep"
# How far ahead the next start of the quiet window is searched
SEARCH_AT_MOST = timedelta(days=8)
_HOUR = timedelta(hours=1)
_WEEK = frozenset(range(7))

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Rest:
    """The settings of the quiet window (`times.quiet_window_start`, `…_end`, `rest_days`,
    `holiday`); weekdays with 0 = Monday."""

    start: int
    end: int
    rest_days: frozenset[int]
    holiday: frozenset[date]


@_fixed
class Wake:
    """The wake plan of the energy saving mode (`times.wake_every_h`, `wake_window_start`,
    `wake_window_end`); `every_h` 0 = never wake."""

    every_h: int
    start: int
    end: int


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


def next_wake(now: datetime, wake: Wake) -> datetime | None:
    """The next planned wake time strictly after `now`; none if `every_h` is 0.

    Wake times are the start of the window plus a multiple of `every_h` hours, as long as before
    its end; the window lasts `(end - start) mod 24` hours, 24 hours if both are equal. The
    window of the day before is included, because it can reach over midnight.
    """
    if wake.every_h <= 0:
        return None
    length = (wake.end - wake.start) % 24 or 24
    following = None
    for days in (-1, 0, 1):
        day = datetime.combine(now.date() + timedelta(days=days), datetime.min.time())
        for hours in range(0, length, wake.every_h):
            moment = day + timedelta(hours=wake.start + hours)
            if moment > now and (following is None or moment < following):
                following = moment
    return following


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
