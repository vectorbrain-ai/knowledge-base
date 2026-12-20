"""Time rule: quiet window, rest days, holidays, "active" and "sweep due".

Pure: time, settings and system events are passed in.

The day of a daily share runs 24 hours from the start of the quiet window (`day_key`,
`next_day`); the quota calculators share these helpers and `next_window_start`.

The quiet window applies all day on a rest day or holiday, otherwise by the hours: if
the start is greater than the end, it goes over midnight; if it is smaller, it lies on the same day;
if both are equal, there is no nightly window. The sweep is due if, in the quiet window, the
last complete sweep in the system log is longer ago than `SWEEP_INTERVAL` (or there is none).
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

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Rest:
    """The settings of the quiet window (`times.quiet_window_start`, `…_end`, `rest_days`,
    `holiday`); weekdays with 0 = Monday."""

    start: int
    end: int
    rest_days: frozenset[int]
    holiday: frozenset[date]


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


def next_day(now: datetime, quiet_window_start: int) -> datetime:
    """When the next such day begins: the following start hour of the quiet window."""
    following = day_key(now, quiet_window_start) + timedelta(days=1)
    return datetime.combine(following, datetime.min.time()) + timedelta(hours=quiet_window_start)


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
