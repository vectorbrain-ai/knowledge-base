"""The brake: whether a session may start, from three thresholds and the limits the connector
reported (`domain.AiLimit`).

Pure except for reading and writing the state file (`read`, `record`) and reading the settings
of the round (`thresholds`, `rest`, `own_window`; `rest` is the legacy window of
`time_rule.legacy_rest`).
The state is one JSON file `quota_brake.json` in the working folder: under `limits`, per
reported limit by its name the last state (`used` in percent, `measured`, `reset`, `rejected`,
`length` in seconds), plus the day of the daily share (`day`), how much percent of the longest
limit legacy used on that day (`legacy_used`), under `series` the last reported states of the
longest limit (its `name` and `length`, `marks` with `used`, `measured`, `reset`; at most 20,
the oldest drop out), and `silent`: whether the last successful session reported no limit with
a level. It is always overwritten whole and atomically, read-modify-write under a short lock;
missing or unreadable (a broken series too) counts as "no known state", a file without series
as an empty series, one without `silent` as not silent.

The brake knows no names of a provider: the shortest stored limit (by `length`) stands for the
"5-hour window", the longest for the "week"; with only one limit both are the same.

- **Expired limit**: its reset lies in the past — without a reset, the measurement plus its
  length. It counts as empty and not rejected.
- **Day of the daily share**: 24 hours from the start of the legacy window, not from midnight;
  the key is the date of now minus its start hour (`time_rule.day_key`, shared
  with the other calculators like `next_day` and `next_window_start`); what legacy
  used on the running day comes from one helper (`day_used`) for release and display.
- **Release** (`decide`), the first matching rule decides: 1. a limit rejects → no for every
  category until its reset; 1b. a limit is full (≥ 100 %) → no for every category until its
  reset (with extra usage switched on, a provider may go on with paid credit instead of
  refusing, so the brake stops itself); 2. request and maintenance → yes; 2b. the last
  successful session was silent → no without a time, since nothing would hold legacy back
  (`quota_brake.check` reports it as a fault); 3. legacy outside the legacy window → no until
  the next window start; 4. no known state (no limit stored) → yes only if no AI session runs,
  otherwise no without a time; 5. longest ≥ week limit → no until its reset; 6. shortest ≥
  share → no until its reset; 7. daily share used up → no until the next day; 8. yes. No
  estimate, no buffer: only the reported state is compared with the threshold.
- **Recording** (`record`): the reported limits overwrite the stored ones of the same name and
  a reported longest limit extends its series; a limit reported without a level keeps the
  stored level and its measurement while the same window runs (same reset, not expired);
  after a legacy session the growth of the longest limit since the last mark before the
  session began is added to the daily share of the running day, which starts at 0 on a new
  day. Not reported → nothing. A successful session sets `silent` anew, of whatever category; a
  failed one leaves it.
- **Display** (`display`): every stored limit with its reset, the three thresholds, the daily
  share used and allowed, and whether legacy runs now or why not (the reason of `decide`).
"""

import dataclasses
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.quota_brake import defaults, wording
from vbkb.base import clock, files, locks, log
from vbkb.rules import time_rule

FILE_NAME = f"{defaults.ADDON}.json"
LOCK_NAME = f"{defaults.ADDON}.lock"
FULL = 100.0
SEPARATOR = " · "
# How many reported states of the longest limit the state file keeps
SERIES_AT_MOST = 20
WEEKDAY = tuple(f"{defaults.ADDON}.weekday.{number}" for number in range(7))

_log = log.logger(__name__)


@dataclasses.dataclass(frozen=True)
class LimitState:
    """A limit as last reported: used in percent (or none), when it was measured, its reset,
    whether the provider rejects, and the length of its window."""

    used: float | None
    measured: datetime | None
    reset: datetime | None
    rejected: bool
    length: timedelta


@dataclasses.dataclass(frozen=True)
class Mark:
    """One reported state of the longest limit: used in percent (or none), when, its reset."""

    used: float | None
    measured: datetime
    reset: datetime | None


@dataclasses.dataclass(frozen=True)
class Series:
    """The last reported states of the longest limit, named by its name and length, oldest
    first, at most `SERIES_AT_MOST`."""

    name: str
    length: timedelta
    marks: tuple[Mark, ...] = ()


@dataclasses.dataclass(frozen=True)
class State:
    """The content of the state file: per reported limit (by name) its last state, the day of
    the daily share, the percent of the longest limit legacy used on that day, the series of
    the longest limit and whether the last successful session reported no limit with a level."""

    limits: Mapping[str, LimitState] = dataclasses.field(default_factory=dict)
    day: date | None = None
    legacy_used: float = 0.0
    series: Series | None = None
    silent: bool = False


@dataclasses.dataclass(frozen=True)
class Thresholds:
    """The three thresholds in percent: share of the shortest limit, daily share of the
    longest, limit of the longest."""

    share_5h: float
    share_day: float
    week_limit: float


# --- Settings -------------------------------------------------------------------------------


def thresholds(settings) -> Thresholds:
    """The three thresholds from the settings of the round."""
    return Thresholds(
        share_5h=float(settings.value(defaults.LEGACY_SHARE_5H)),
        share_day=float(settings.value(defaults.LEGACY_SHARE_DAY)),
        week_limit=float(settings.value(defaults.LEGACY_WEEK_LIMIT)),
    )


def rest(settings) -> time_rule.Rest:
    """The legacy window (`times.*`) from the settings of the round."""
    quiet = time_rule.Rest(
        start=settings.value("times.quiet_window_start"),
        end=settings.value("times.quiet_window_end"),
        rest_days=frozenset(settings.value("times.rest_days")),
        holiday=frozenset(date.fromisoformat(day) for day in settings.value("times.holiday")),
    )
    return time_rule.legacy_rest(
        quiet,
        start=settings.value("times.legacy_window_start"),
        end=settings.value("times.legacy_window_end"),
        rest_days=frozenset(settings.value("times.legacy_rest_days")),
    )


def own_window(settings) -> bool:
    """Whether legacy cases have hours of their own, the same test as in `time_rule.legacy_rest`:
    then `times.legacy_rest_days` apply instead of the rest days."""
    return settings.value("times.legacy_window_start") != settings.value("times.legacy_window_end")


# --- State file -----------------------------------------------------------------------------


def path(work_dir: Path) -> Path:
    """The state file in the working folder."""
    return Path(work_dir) / FILE_NAME


def read(work_dir: Path) -> State:
    """The state from the file; missing is empty, unreadable is empty with a warning."""
    file = path(work_dir)
    try:
        value = files.read_json(file)
        if value is None:
            return State()
        return _from_json(value)
    except (files.Unreadable, ValueError, TypeError, KeyError, AttributeError) as error:
        _log.warning("%s unreadable, counts as empty: %s", FILE_NAME, log.error_text(error))
        return State()


def _from_json(value: Any) -> State:
    if not isinstance(value, dict):
        raise TypeError("not an object")
    stored = value.get("limits", {})
    if not isinstance(stored, dict):
        raise TypeError("limits is not an object")
    day = value.get("day")
    used = _number(value.get("legacy_used", 0.0), "legacy_used")
    series = value.get("series")
    silent = value.get("silent", False)
    if not isinstance(silent, bool):
        raise TypeError("silent is not true or false")
    return State(
        limits={str(name): _limit_from_json(entry) for name, entry in stored.items()},
        day=None if day is None else date.fromisoformat(day),
        legacy_used=0.0 if used is None else used,
        series=None if series is None else _series_from_json(series),
        silent=silent,
    )


def _series_from_json(value: Any) -> Series:
    if not isinstance(value, dict):
        raise TypeError("series is not an object")
    name = value["name"]
    if not isinstance(name, str):
        raise TypeError("series name is not text")
    length = _number(value["length"], "length")
    if length is None or length <= 0:
        raise ValueError("length is not positive")
    marks = value["marks"]
    if not isinstance(marks, list):
        raise TypeError("marks is not a list")
    return Series(
        name=name,
        length=timedelta(seconds=length),
        marks=tuple(_mark_from_json(mark) for mark in marks)[-SERIES_AT_MOST:],
    )


def _mark_from_json(value: Any) -> Mark:
    if not isinstance(value, dict):
        raise TypeError("mark is not an object")
    measured = _moment(value["measured"])
    if measured is None:
        raise ValueError("mark without measured")
    return Mark(
        used=_number(value.get("used"), "used"),
        measured=measured,
        reset=_moment(value.get("reset")),
    )


def _limit_from_json(value: Any) -> LimitState:
    if not isinstance(value, dict):
        raise TypeError("limit is not an object")
    rejected = value.get("rejected", False)
    if not isinstance(rejected, bool):
        raise TypeError("rejected is not true or false")
    length = _number(value["length"], "length")
    if length is None or length <= 0:
        raise ValueError("length is not positive")
    return LimitState(
        used=_number(value.get("used"), "used"),
        measured=_moment(value.get("measured")),
        reset=_moment(value.get("reset")),
        rejected=rejected,
        length=timedelta(seconds=length),
    )


def _number(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} is not a number")
    return float(value)


def _moment(text: Any) -> datetime | None:
    if text is None:
        return None
    if not isinstance(text, str):
        raise TypeError("time is not text")
    return clock.time_fact_read(text)


def _time_text(value: datetime | None) -> str | None:
    return None if value is None else clock.time_fact(value)


def _to_json(state: State) -> dict[str, Any]:
    return {
        "limits": {
            name: {
                "used": limit.used,
                "measured": _time_text(limit.measured),
                "reset": _time_text(limit.reset),
                "rejected": limit.rejected,
                "length": limit.length.total_seconds(),
            }
            for name, limit in state.limits.items()
        },
        "day": None if state.day is None else state.day.isoformat(),
        "legacy_used": state.legacy_used,
        "series": None if state.series is None else _series_to_json(state.series),
        "silent": state.silent,
    }


def _series_to_json(series: Series) -> dict[str, Any]:
    return {
        "name": series.name,
        "length": series.length.total_seconds(),
        "marks": [
            {
                "used": mark.used,
                "measured": _time_text(mark.measured),
                "reset": _time_text(mark.reset),
            }
            for mark in series.marks
        ],
    }


def write(work_dir: Path, state: State) -> None:
    """Writes the state file whole and atomically (without the lock: `record` holds it)."""
    files.write_json(path(work_dir), _to_json(state))


def record(
    work_dir: Path,
    after: Iterable[domain.AiLimit],
    category: domain.AiCategory | None,
    now: datetime,
    day_start: int,
    begin: datetime,
    *,
    succeeded: bool = True,
) -> None:
    """Records the limits reported by a session (`after`) that began at `begin`; `day_start` is
    the start hour of the legacy window. Only reported limits are overwritten; reported without
    a level, the known level of the same window stays (`_known`). If the session
    reported the longest limit, its state is added to the series of that limit (a series of
    another name or length starts anew). After a legacy session the growth of the longest limit
    — after minus the last mark measured at or before `begin` — goes to the daily share of the
    running day; so sessions running at the same time that recorded in between count too.
    Longest limit not reported, or no mark before → nothing. If the session `succeeded`, it is
    noted whether it was silent: no limit reported with a level, a kept level does not count."""
    reported = {limit.name: limit for limit in after}
    folder = Path(work_dir)
    folder.mkdir(parents=True, exist_ok=True)
    with locks.short(folder / LOCK_NAME):
        present = read(folder)
        limits = dict(present.limits)
        for name, limit in reported.items():
            kept = _known(present.limits.get(name), limit, now)
            limits[name] = LimitState(
                used=limit.used if kept is None else kept.used,
                measured=now if kept is None else kept.measured,
                reset=limit.reset,
                rejected=limit.rejected,
                length=limit.length,
            )
        today = time_rule.day_key(now, day_start)
        used = present.legacy_used if present.day == today else 0.0
        series = present.series
        name = longest(State(limits=limits))
        if name is not None and name in reported:
            latest = reported[name]
            marks = ()
            if series is not None and (series.name, series.length) == (name, latest.length):
                marks = series.marks
            if category is not None and domain.AiCategory(category) is domain.AiCategory.LEGACY:
                earlier = [mark for mark in marks if mark.measured <= begin]
                before = None
                if earlier:
                    mark = earlier[-1]
                    before = LimitState(mark.used, mark.measured, mark.reset, False, latest.length)
                growth = _growth(before, latest.used, now)
                if growth is not None:
                    used += growth
            mark = Mark(used=limits[name].used, measured=now, reset=latest.reset)
            series = Series(name, latest.length, (*marks, mark)[-SERIES_AT_MOST:])
        silent = present.silent
        if succeeded:
            silent = all(limit.used is None for limit in reported.values())
        write(
            folder,
            State(limits=limits, day=today, legacy_used=used, series=series, silent=silent),
        )


def _known(stored: LimitState | None, limit: domain.AiLimit, now: datetime) -> LimitState | None:
    """The stored state whose level stays: the limit is reported without a level, and the
    stored one has a level, the same reset and has not expired (the same window still runs).
    Otherwise none — the reported state counts."""
    if limit.used is not None or stored is None or stored.used is None:
        return None
    if stored.reset != limit.reset or expired(stored, now):
        return None
    return stored


def _growth(before: LimitState | None, after: float | None, now: datetime) -> float | None:
    """What a session used of a limit: nothing reported afterwards → none; the state before
    has expired (reset in between) → after, even without a value before; no state before or no
    value in it → none; fallen → after; otherwise after minus before."""
    if after is None:
        return None
    end = None if before is None else limit_end(before)
    if end is not None and end <= now:
        return after
    if before is None or before.used is None:
        return None
    if after < before.used:
        return after
    return after - before.used


# --- Limits and time ------------------------------------------------------------------------


def shortest(state: State) -> str | None:
    """The name of the stored limit with the shortest length (the "5-hour window")."""
    if not state.limits:
        return None
    return min(state.limits, key=lambda name: (state.limits[name].length, name))


def longest(state: State) -> str | None:
    """The name of the stored limit with the longest length (the "week")."""
    if not state.limits:
        return None
    return max(state.limits, key=lambda name: (state.limits[name].length, name))


def day_used(state: State, now: datetime, day_start: int) -> float:
    """What legacy used on the running day, in percent of the longest limit (0 on a new day)."""
    return state.legacy_used if state.day == time_rule.day_key(now, day_start) else 0.0


def limit_end(limit: LimitState) -> datetime | None:
    """When the limit is reset: its reset, otherwise the measurement plus its length."""
    if limit.reset is not None:
        return limit.reset
    if limit.measured is not None:
        return limit.measured + limit.length
    return None


def expired(limit: LimitState, now: datetime) -> bool:
    """Whether the limit has been reset since its state (without any time: yes)."""
    end = limit_end(limit)
    return end is None or end <= now


def percent(value: float) -> str:
    """Percent to two decimal places, without superfluous zeros."""
    return f"{round(value, 2) + 0.0:g} %"


def time_fact(moment: datetime, now: datetime) -> str:
    """Today only the time of day, on another day with weekday (and in German the date)."""
    if moment.date() == now.date():
        return f"{moment:%H:%M}"
    return wording.text(
        f"{defaults.ADDON}.time_other_day",
        weekday=wording.text(WEEKDAY[moment.weekday()]),
        moment=moment,
    )


def _title(name: str) -> str:
    return wording.text(f"{defaults.ADDON}.limit", name=name)


def _rejecting(state: State, now: datetime) -> tuple[datetime, str] | None:
    """The limit the provider rejects longest, with its end; an expired one no longer counts."""
    found = [
        (limit_end(limit), name)
        for name, limit in state.limits.items()
        if limit.rejected and not expired(limit, now)
    ]
    return max(found, default=None)


def refusal(state: State, now: datetime) -> str:
    """The sentence that the provider declines and until when (as in `display`), or empty."""
    rejecting = _rejecting(state, now)
    if rejecting is None:
        return ""
    return wording.text("quota_brake.display.rejects", time=time_fact(rejecting[0], now))


# --- Release --------------------------------------------------------------------------------


def decide(
    category: domain.AiCategory,
    state: State,
    now: datetime,
    thresholds: Thresholds,
    rest: time_rule.Rest,
    running: int,
    *,
    own_window: bool = False,
) -> domain.AiRelease:
    """Yes, or no with time and reason, for a session of the category (rules 1–8 above);
    `running` is the number of AI sessions running now. `own_window` (`own_window(settings)`) only
    chooses the words of the reason for rule 3: which free days `rest` has."""
    category = domain.AiCategory(category)
    live = {name: limit for name, limit in state.limits.items() if not expired(limit, now)}

    rejecting = _rejecting(state, now)
    if rejecting is not None:
        until, name = rejecting
        return _no(until, wording.text("quota_brake.rejects", title=_title(name)))

    full = [
        (limit_end(limit), name, limit.used)
        for name, limit in live.items()
        if limit.used is not None and limit.used >= FULL
    ]
    if full:
        until, name, value = max(full)
        reason = wording.text(
            "quota_brake.full", title=_title(name), state=percent(value), limit=percent(FULL)
        )
        return _no(until, reason)

    if category is not domain.AiCategory.LEGACY:
        return _YES

    if state.silent:
        return _no(None, wording.text("quota_brake.silent"))

    if not time_rule.in_quiet_window(now, rest):
        key = "quota_brake.outside_window_own" if own_window else "quota_brake.outside_window"
        reason = wording.text(key, start=rest.start, end=rest.end)
        return _no(time_rule.next_window_start(now, rest), reason)

    if not state.limits and running > 0:
        return _no(None, wording.text("quota_brake.unknown_running", running=running))
    if not state.limits:
        return _YES

    def level(name: str | None) -> tuple[float, datetime | None]:
        limit = live.get(name) if name is not None else None
        if limit is None or limit.used is None:
            return 0.0, None
        return limit.used, limit_end(limit)

    week_name = longest(state)
    week, week_end = level(week_name)
    if week >= thresholds.week_limit:
        reason = wording.text(
            "quota_brake.week_limit",
            title=_title(week_name),
            state=percent(week),
            limit=percent(thresholds.week_limit),
        )
        return _no(week_end, reason)

    short_name = shortest(state)
    short, short_end = level(short_name)
    if short >= thresholds.share_5h:
        reason = wording.text(
            "quota_brake.share_5h",
            title=_title(short_name),
            state=percent(short),
            limit=percent(thresholds.share_5h),
        )
        return _no(short_end, reason)

    used = day_used(state, now, rest.start)
    if used >= thresholds.share_day:
        reason = wording.text(
            "quota_brake.share_day", used=percent(used), limit=percent(thresholds.share_day)
        )
        return _no(time_rule.next_day(now, rest.start), reason)

    return _YES


_YES = domain.AiRelease(allowed=True)


def _no(until: datetime | None, reason: str) -> domain.AiRelease:
    return domain.AiRelease(allowed=False, until=until, reason=reason)


# --- Display --------------------------------------------------------------------------------


def display(
    state: State,
    now: datetime,
    thresholds: Thresholds,
    rest: time_rule.Rest,
    running: int,
    *,
    own_window: bool = False,
) -> str:
    """The display of the brake, lines separated by line breaks: every stored limit (shortest
    first) with its reset, the three thresholds, the daily share used and allowed, and whether
    legacy runs now or why not (the same reason as `decide` for legacy)."""
    lines = [wording.text("quota_brake.display.title")]
    if not state.limits:
        lines.append(wording.text("quota_brake.display.no_limits"))
    else:
        lines.append(wording.text("quota_brake.display.limits"))
        for name in sorted(state.limits, key=lambda n: (state.limits[n].length, n)):
            lines.append(_limit_line(state.limits[name], name, now))
    lines.append(
        wording.text(
            "quota_brake.display.thresholds",
            share_5h=percent(thresholds.share_5h),
            share_day=percent(thresholds.share_day),
            week_limit=percent(thresholds.week_limit),
        )
    )
    lines.append(
        wording.text(
            "quota_brake.display.day_share",
            used=percent(day_used(state, now, rest.start)),
            limit=percent(thresholds.share_day),
        )
    )
    release = decide(
        domain.AiCategory.LEGACY, state, now, thresholds, rest, running, own_window=own_window
    )
    if release.allowed:
        lines.append(wording.text("quota_brake.display.legacy_runs"))
    elif release.until is None:
        lines.append(wording.text("quota_brake.display.legacy_stops", reason=release.reason))
    else:
        lines.append(
            wording.text(
                "quota_brake.display.legacy_stops_until",
                time=time_fact(release.until, now),
                reason=release.reason,
            )
        )
    return "\n".join(lines)


def _limit_line(limit: LimitState, name: str, now: datetime) -> str:
    known = limit.used is not None or limit.rejected
    end = limit_end(limit) if known else None
    if end is None:
        return wording.text("quota_brake.display.without_measure", title=_title(name))
    if end <= now:
        return wording.text(
            "quota_brake.display.expired", title=_title(name), time=time_fact(end, now)
        )
    # A rejected limit without a reported state counts as full.
    occupied = FULL if limit.used is None else limit.used
    parts = [
        wording.text("quota_brake.display.used", title=_title(name), percent=percent(occupied)),
        wording.text("quota_brake.display.reset", time=time_fact(end, now)),
    ]
    if limit.rejected:
        parts.append(wording.text("quota_brake.display.rejects", time=time_fact(end, now)))
    return "- " + SEPARATOR.join(parts)
