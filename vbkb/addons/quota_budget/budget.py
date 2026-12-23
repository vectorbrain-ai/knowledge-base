"""The budget: whether a session may start, from what the sessions cost (`AiAnswer.cost`) against
a daily and a monthly budget in US dollars.

Pure except for reading and writing the state file (`read`, `record`) and reading the settings
of the round (`budget`, `rest`, `own_window`; `rest` is the legacy window of
`time_rule.legacy_rest`). The
state is one JSON file `quota_budget.json` in the working folder: the running day (`day`) with
what was spent on it (`day_usd`), the running month (`month`, `YYYY-MM`) with what was spent in
it (`month_usd`), and `silent`: whether the last successful session reported no cost above 0. It
is always overwritten whole and atomically, read-modify-write under a short lock; missing counts
as nothing spent, unreadable too, with a warning — the next `record` writes it anew; a file
without `silent` counts as not silent.

- **Day**: 24 hours from the start of the legacy window (`time_rule.day_key`), like the brake;
  **month**: the calendar month.
- **Recording** (`record`): the cost of a session goes to the running day and month (a new day
  or month starts at 0). A successful session sets `silent` anew, of whatever category, and
  always writes the file; a failed one leaves `silent`, and without a cost the file too.
- **Release** (`decide`), the first matching rule decides; a budget of -1 has no limit:
  1. a budget is 0 → no for every category without a time: nothing is to be spent;
  2. month used up (≥ 100 %) → no for every category until the first of the next month;
  3. day used up → no for every category until the next day;
  4. request and maintenance → yes;
  5. halt (`halted`): the last successful session was silent and not both budgets are -1 → no
     without a time, since nothing would hold legacy back (`quota_budget.check` reports it as a
     fault);
  6. legacy outside the legacy window → no until its next start;
  7. legacy: day ≥ `legacy_share_day` % of the daily budget → no until the next day;
  8. legacy: month ≥ `legacy_month_limit` % of the monthly budget → no until the next month;
  9. yes.
- **Display** (`display`): today and this month, spent of budget, and whether legacy runs now
  or why not (the reason of `decide`).
"""

import dataclasses
from datetime import date, datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.quota_budget import defaults, wording
from vbkb.base import files, locks, log
from vbkb.rules import time_rule

FILE_NAME = f"{defaults.ADDON}.json"
LOCK_NAME = f"{defaults.ADDON}.lock"
FULL = 100.0
# Sums are rounded to this many decimal places, so that many small costs add up exactly
DIGITS = 6
WEEKDAY = tuple(f"{defaults.ADDON}.weekday.{number}" for number in range(7))

_log = log.logger(__name__)


@dataclasses.dataclass(frozen=True)
class State:
    """The content of the state file: the running day and month (its first day), what was spent
    on each, in US dollars, and whether the last successful session reported no cost above 0."""

    day: date | None = None
    day_usd: float = 0.0
    month: date | None = None
    month_usd: float = 0.0
    silent: bool = False


@dataclasses.dataclass(frozen=True)
class Budget:
    """The budgets in US dollars (-1 = no limit, 0 = spend nothing) and the two shares of legacy
    in percent."""

    day_usd: float
    month_usd: float
    legacy_share_day: float
    legacy_month_limit: float


# --- Settings -------------------------------------------------------------------------------


def budget(settings) -> Budget:
    """The budgets and shares from the settings of the round."""
    return Budget(
        day_usd=float(settings.value(defaults.DAY_USD)),
        month_usd=float(settings.value(defaults.MONTH_USD)),
        legacy_share_day=float(settings.value(defaults.LEGACY_SHARE_DAY)),
        legacy_month_limit=float(settings.value(defaults.LEGACY_MONTH_LIMIT)),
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
    try:
        value = files.read_json(path(work_dir))
        if value is None:
            return State()
        return _from_json(value)
    except (files.Unreadable, ValueError, TypeError, KeyError, AttributeError) as error:
        _log.warning("%s unreadable, counts as empty: %s", FILE_NAME, log.error_text(error))
        return State()


def _from_json(value: Any) -> State:
    if not isinstance(value, dict):
        raise TypeError("not an object")
    day = value.get("day")
    month = value.get("month")
    silent = value.get("silent", False)
    if not isinstance(silent, bool):
        raise TypeError("silent is not true or false")
    return State(
        day=None if day is None else date.fromisoformat(day),
        day_usd=_amount(value.get("day_usd", 0.0), "day_usd"),
        month=None if month is None else date.fromisoformat(f"{month}-01"),
        month_usd=_amount(value.get("month_usd", 0.0), "month_usd"),
        silent=silent,
    )


def _amount(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        raise ValueError(f"{name} is not an amount")
    return float(value)


def _to_json(state: State) -> dict[str, Any]:
    return {
        "day": None if state.day is None else state.day.isoformat(),
        "day_usd": state.day_usd,
        "month": None if state.month is None else f"{state.month:%Y-%m}",
        "month_usd": state.month_usd,
        "silent": state.silent,
    }


def write(work_dir: Path, state: State) -> None:
    """Writes the state file whole and atomically (without the lock: `record` holds it)."""
    files.write_json(path(work_dir), _to_json(state))


def record(
    work_dir: Path,
    cost: float | None,
    now: datetime,
    day_start: int,
    *,
    succeeded: bool = True,
) -> None:
    """Adds the cost of a session to the running day and month; `day_start` is the start hour of
    the legacy window. If the session `succeeded`, it is noted whether it was silent: cost
    unknown or 0. Failed and cost unknown → nothing."""
    if cost is None and not succeeded:
        return
    spent = 0.0 if cost is None else cost
    folder = Path(work_dir)
    folder.mkdir(parents=True, exist_ok=True)
    with locks.short(folder / LOCK_NAME):
        present = read(folder)
        today = time_rule.day_key(now, day_start)
        month = month_key(now)
        write(
            folder,
            State(
                day=today,
                day_usd=round(spent_day(present, now, day_start) + spent, DIGITS),
                month=month,
                month_usd=round(spent_month(present, now) + spent, DIGITS),
                silent=spent <= 0 if succeeded else present.silent,
            ),
        )


# --- Day and month --------------------------------------------------------------------------


def month_key(now: datetime) -> date:
    """The calendar month of now, as its first day."""
    return now.date().replace(day=1)


def next_month(now: datetime) -> datetime:
    """Midnight of the first day of the next calendar month."""
    first = month_key(now)
    if first.month == 12:
        following = date(first.year + 1, 1, 1)
    else:
        following = date(first.year, first.month + 1, 1)
    return datetime.combine(following, datetime.min.time())


def spent_day(state: State, now: datetime, day_start: int) -> float:
    """What was spent on the running day (0 on a new day)."""
    return state.day_usd if state.day == time_rule.day_key(now, day_start) else 0.0


def spent_month(state: State, now: datetime) -> float:
    """What was spent in the running month (0 in a new month)."""
    return state.month_usd if state.month == month_key(now) else 0.0


def dollars(amount: float) -> str:
    """An amount in US dollars with two decimal places, in the set language."""
    return wording.text(f"{defaults.ADDON}.usd", amount=amount)


def percent(value: float) -> str:
    """Percent without superfluous zeros."""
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


def _reached(spent: float, budget_usd: float, share: float = FULL) -> bool:
    """Whether `spent` reached `share` percent of a budget; one without limit (-1) never."""
    return budget_usd != defaults.UNLIMITED and spent >= round(budget_usd * share / FULL, DIGITS)


# --- Release --------------------------------------------------------------------------------


def halted(state: State, limits: Budget) -> bool:
    """Whether legacy is halted because the last successful session was silent. Without any limit
    (both -1) there is nothing to hold back; with a budget of 0 nothing runs anyway."""
    amounts = (limits.day_usd, limits.month_usd)
    if 0 in amounts or all(amount == defaults.UNLIMITED for amount in amounts):
        return False
    return state.silent


def decide(
    category: domain.AiCategory,
    state: State,
    now: datetime,
    limits: Budget,
    rest: time_rule.Rest,
    *,
    own_window: bool = False,
) -> domain.AiRelease:
    """Yes, or no with time and reason, for a session of the category (rules 1–9 above).
    `own_window` (`own_window(settings)`) only chooses the words of the reason for rule 6: which
    free days `rest` has."""
    category = domain.AiCategory(category)
    day = spent_day(state, now, rest.start)
    month = spent_month(state, now)

    if 0 in (limits.day_usd, limits.month_usd):
        return _no(None, wording.text("quota_budget.zero"))
    if _reached(month, limits.month_usd):
        reason = wording.text(
            "quota_budget.month_full", spent=dollars(month), budget=dollars(limits.month_usd)
        )
        return _no(next_month(now), reason)
    if _reached(day, limits.day_usd):
        reason = wording.text(
            "quota_budget.day_full", spent=dollars(day), budget=dollars(limits.day_usd)
        )
        return _no(time_rule.next_day(now, rest.start), reason)

    if category is not domain.AiCategory.LEGACY:
        return _YES

    if halted(state, limits):
        return _no(None, wording.text("quota_budget.silent"))

    if not time_rule.in_quiet_window(now, rest):
        key = "quota_budget.outside_window_own" if own_window else "quota_budget.outside_window"
        reason = wording.text(key, start=rest.start, end=rest.end)
        return _no(time_rule.next_window_start(now, rest), reason)
    if _reached(day, limits.day_usd, limits.legacy_share_day):
        reason = wording.text(
            "quota_budget.legacy_day",
            share=percent(limits.legacy_share_day),
            spent=dollars(day),
            budget=dollars(limits.day_usd),
        )
        return _no(time_rule.next_day(now, rest.start), reason)
    if _reached(month, limits.month_usd, limits.legacy_month_limit):
        reason = wording.text(
            "quota_budget.legacy_month",
            share=percent(limits.legacy_month_limit),
            spent=dollars(month),
            budget=dollars(limits.month_usd),
        )
        return _no(next_month(now), reason)
    return _YES


_YES = domain.AiRelease(allowed=True)


def _no(until: datetime | None, reason: str) -> domain.AiRelease:
    return domain.AiRelease(allowed=False, until=until, reason=reason)


# --- Display --------------------------------------------------------------------------------


def display(
    state: State,
    now: datetime,
    limits: Budget,
    rest: time_rule.Rest,
    *,
    own_window: bool = False,
) -> str:
    """The display of the budget, lines separated by line breaks: today and this month, spent
    of budget (-1: no limit), and whether legacy runs now or why not (the reason of `decide`)."""
    lines = [
        wording.text("quota_budget.display.title"),
        _spent_line("today", spent_day(state, now, rest.start), limits.day_usd),
        _spent_line("month", spent_month(state, now), limits.month_usd),
    ]
    release = decide(domain.AiCategory.LEGACY, state, now, limits, rest, own_window=own_window)
    if release.allowed:
        lines.append(wording.text("quota_budget.display.legacy_runs"))
    elif release.until is None:
        lines.append(wording.text("quota_budget.display.legacy_waits", reason=release.reason))
    else:
        lines.append(
            wording.text(
                "quota_budget.display.legacy_waits_until",
                time=time_fact(release.until, now),
                reason=release.reason,
            )
        )
    return "\n".join(lines)


def _spent_line(period: str, spent: float, budget_usd: float) -> str:
    if budget_usd == defaults.UNLIMITED:
        return wording.text(f"quota_budget.display.{period}_unlimited", spent=dollars(spent))
    return wording.text(
        f"quota_budget.display.{period}", spent=dollars(spent), budget=dollars(budget_usd)
    )
