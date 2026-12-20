"""Tally rule: how often a unit was tried without success according to the ledger and what
follows.

Counting is redone each time from the lines of the ledger; there is no remembered
counter. The
unit of a line is:

- `read`, `depth`: the content, i.e. the checksum — across paths and cases;
- `case`, `depth_case`: dossier, folder name and state;
- `ai`: dossier, step and inputs;
- an add-on type (`domain.AddonType`, passed in instead of a core type): all its fields,
  plus the dossier if the type has `with_dossier`.

Unsuccessful are `error` and `timeout` as well as an attempt left open from another run
(crash). A crash does not count if a fault was detected after it before another run
tried the
unit again (abort by the environment). For cases an open attempt never counts: the
crash is
carried by the open attempt of the file. `environment` never counts.

Counting is per run (two files of equal content in one run are one attempt) and only
after the
last `once_more` line of the dossier. At `LIMIT` unsuccessful attempts the unit is
given up.

Pure: attempts, `once_more` lines and system events are passed in, as `ledger` reads
them.
"""

import dataclasses
import enum
from collections.abc import Iterable
from datetime import datetime

from vbkb import domain

LIMIT = 2

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)

_FILE_TYPES = frozenset({domain.AttemptType.READ, domain.AttemptType.DEPTH})
_CASE_TYPES = frozenset({domain.AttemptType.CASE, domain.AttemptType.DEPTH_CASE})
Unit = domain.AttemptFile | domain.AttemptCase | domain.AttemptAi | domain.AttemptAddon
_UNIT = {
    domain.AttemptType.READ: domain.AttemptFile,
    domain.AttemptType.DEPTH: domain.AttemptFile,
    domain.AttemptType.CASE: domain.AttemptCase,
    domain.AttemptType.DEPTH_CASE: domain.AttemptCase,
    domain.AttemptType.AI: domain.AttemptAi,
}


class FailType(enum.StrEnum):
    """How an attempt was unsuccessful."""

    ERROR = "error"
    TIMEOUT = "timeout"
    CRASHED = "crashed"


_UNSUCCESSFUL = {
    domain.Result.ERROR: FailType.ERROR,
    domain.Result.TIMEOUT: FailType.TIMEOUT,
}


@_fixed
class Failure:
    """An unsuccessful attempt of a run: the last counting attempt of this run at the
    unit. `time` is the end, for a crash the start."""

    attempt_id: int
    run: str
    type: FailType
    time: datetime
    reason: str | None = None


@_fixed
class Tally:
    """The unsuccessful attempts of a unit after the last `once_more` line, oldest first.

    `suspicion` means: a crash stands at the unit, also before "once more" — it is
    read singly so that another crash does not drag another one along.
    """

    failures: tuple[Failure, ...] = ()
    suspicion: bool = False

    @property
    def unsuccessful(self) -> int:
        return len(self.failures)

    @property
    def abandon(self) -> bool:
        return self.unsuccessful >= LIMIT


@_fixed
class Failed:
    """A case that was unsuccessful `LIMIT` times at one state and has not been read since.
    `since` is the end of the failure that gave it up; `reason` that of the last."""

    dossier_id: str
    folder_name: str
    since: datetime
    reason: str | None = None


@_fixed
class Fix:
    """A failed case that was read afterwards: from `begin` (failed since) to
    `end` (end of the successful attempt)."""

    dossier_id: str
    folder_name: str
    begin: datetime
    end: datetime
    reason: str | None = None


# --- Count ----------------------------------------------------------------------------------


def tally(
    *,
    kind: domain.AttemptType | domain.AddonType | str,
    dossier_id: str | None,
    unit: Unit,
    attempts: Iterable[domain.Attempt],
    once_more: Iterable[domain.OnceMore] = (),
    events: Iterable[domain.SystemEvent] = (),
    run: str | None = None,
) -> Tally:
    """Counts the unsuccessful attempts of the unit from the lines passed in.

    `attempts` may contain anything; only the unit is counted. For files the attempts
    of all dossiers belong to it. `run` is the own run: its open attempts are still running.
    The unit must fit the type, `dossier_id` is empty exactly for add-on types without
    `with_dossier`
    (`ValueError`).
    """
    key = _key(*_check(kind, dossier_id, unit))
    own = _attempts_of_free_folder(attempts, key)
    detect = _fault_detect(events)
    starting_at = _last_once_more(once_more, dossier_id)
    per_run: dict[str, Failure] = {}
    suspicion = False
    for attempt in own:
        failure = _failure(attempt, own, detect, run)
        if failure is None:
            continue
        if failure.type is FailType.CRASHED:
            suspicion = True
        if attempt.id > starting_at:
            per_run[attempt.run] = failure
    failures = sorted(per_run.values(), key=lambda f: f.attempt_id)
    return Tally(failures=tuple(failures), suspicion=suspicion)


def environment_retry(
    *,
    kind: domain.AttemptType | domain.AddonType | str,
    dossier_id: str | None,
    unit: Unit,
    attempts: Iterable[domain.Attempt],
    once_more: Iterable[domain.OnceMore] = (),
    events: Iterable[domain.SystemEvent] = (),
) -> bool:
    """Did the unit already end at the environment after the last `once_more` line, and is
    the last fault afterwards over? Then a renewed environment problem lies with the unit
    itself."""
    key = _key(*_check(kind, dossier_id, unit))
    starting_at = _last_once_more(once_more, dossier_id)
    environment = [
        attempt.id
        for attempt in _attempts_of_free_folder(attempts, key)
        if attempt.id > starting_at and attempt.result is domain.Result.ENVIRONMENT
    ]
    if not environment:
        return False
    afterwards = [
        event
        for event in events
        if event.id > max(environment)
        and event.event in (domain.Event.FAULT_DETECT, domain.Event.FAULT_PAST)
    ]
    if not afterwards:
        return False
    last = max(afterwards, key=lambda event: event.id)
    return last.event is domain.Event.FAULT_PAST


def first_one_fail(
    *,
    kind: domain.AttemptType | domain.AddonType | str,
    dossier_id: str | None,
    unit: Unit,
    attempts: Iterable[domain.Attempt],
    run: str | None = None,
) -> datetime | None:
    """Start of the first failed attempt of the unit since its last successful one; for
    a deadline that runs from the first failure, instead of a counter. `None`: none.

    Failed here is every result except `ok` — also `environment`, which never counts when
    counting:
    a deadline should run precisely when the environment is missing. Likewise an open
    attempt of a
    run other than `run` (crash); the open ones of the own run are still running.
    """
    key = _key(*_check(kind, dossier_id, unit))
    begin: datetime | None = None
    for attempt in _attempts_of_free_folder(attempts, key):
        if attempt.result is domain.Result.OK:
            begin = None
        elif begin is None and (attempt.result is not None or attempt.run != run):
            begin = attempt.beginning
    return begin


# --- Failed and fixed -----------------------------------------------------------------------


def failures(
    *,
    kind: domain.AttemptType | str = domain.AttemptType.CASE,
    attempts: Iterable[domain.Attempt],
    once_more: Iterable[domain.OnceMore] = (),
) -> list[Failed]:
    """The cases that have now failed, the most recent first."""
    open_, _ = _history(kind, attempts, once_more)
    return sorted(open_, key=lambda g: (g.since, g.dossier_id), reverse=True)


def fix(
    *,
    kind: domain.AttemptType | str = domain.AttemptType.CASE,
    attempts: Iterable[domain.Attempt],
    once_more: Iterable[domain.OnceMore] = (),
    since: datetime,
) -> list[Fix]:
    """The cases that had failed and were read with end from `since` on, the most recent
    end first."""
    _, fix = _history(kind, attempts, once_more)
    return sorted(
        (b for b in fix if b.end >= since),
        key=lambda b: (b.end, b.dossier_id),
        reverse=True,
    )


def _history(
    kind: domain.AttemptType | str,
    attempts: Iterable[domain.Attempt],
    once_more: Iterable[domain.OnceMore],
) -> tuple[list[Failed], list[Fix]]:
    """Goes through the lines in the order of the sequence: `LIMIT` unsuccessful runs at one
    state make a case failed, "once more" counts anew, only an `ok` fixes it."""
    kind = domain.AttemptType(kind)
    if kind not in _CASE_TYPES:
        raise ValueError(f'"failed" exists only for cases, not for {kind}')
    lines: list[domain.Attempt | domain.OnceMore] = [v for v in attempts if v.type is kind]
    lines += list(once_more)
    runs: dict[str, dict[domain.AttemptCase, set[str]]] = {}
    open_: dict[str, Failed] = {}
    fix: list[Fix] = []
    for line in sorted(lines, key=lambda z: z.id):
        if isinstance(line, domain.OnceMore):
            runs.pop(line.dossier_id, None)
            continue
        dossier = line.dossier_id
        if line.result is domain.Result.OK:
            was = open_.pop(dossier, None)
            if was is not None:
                fix.append(
                    Fix(
                        dossier_id=dossier,
                        folder_name=line.unit.folder_name,
                        begin=was.since,
                        end=line.end,
                        reason=was.reason,
                    )
                )
        elif line.result in _UNSUCCESSFUL:
            tally = runs.setdefault(dossier, {}).setdefault(line.unit, set())
            tally.add(line.run)
            if dossier in open_:
                open_[dossier] = dataclasses.replace(
                    open_[dossier], folder_name=line.unit.folder_name, reason=line.reason
                )
            elif len(tally) >= LIMIT:
                open_[dossier] = Failed(
                    dossier_id=dossier,
                    folder_name=line.unit.folder_name,
                    since=line.end,
                    reason=line.reason,
                )
    return list(open_.values()), fix


# --- Helpers --------------------------------------------------------------------------------


def _check(
    kind: domain.AttemptType | domain.AddonType | str,
    dossier_id: str | None,
    unit: Unit,
) -> tuple[domain.AttemptType | str, str | None, object]:
    """Type (for an add-on type its name), dossier and unit, checked as when writing."""
    if isinstance(kind, domain.AddonType):
        if not isinstance(unit, domain.AttemptAddon):
            raise ValueError(f"unit {unit.__class__.__name__} does not match type {kind.name}")
        fields = [field for field, _ in unit.values]
        if sorted(fields) != sorted(kind.fields) or len(set(fields)) != len(fields):
            raise ValueError(
                f"unit does not match fields {kind.fields!r} of add-on type {kind.name!r}"
            )
        with_dossier, name = kind.with_dossier, kind.name
    else:
        kind = domain.AttemptType(kind)
        if not isinstance(unit, _UNIT[kind]):
            raise ValueError(f"unit {unit.__class__.__name__} does not match type {kind}")
        with_dossier, name = True, kind
    if not with_dossier:
        if dossier_id is not None:
            raise ValueError(f"attempt of type {name} has no dossier, not {dossier_id!r}")
    elif not dossier_id:
        raise ValueError(f"attempt of type {name} without dossier ID")
    return name, dossier_id, unit


def _key(kind: domain.AttemptType | str, dossier_id: str | None, unit) -> tuple:
    """By what two attempts are recognized as attempts of the same unit."""
    if isinstance(unit, domain.AttemptAddon):
        return (str(kind), dossier_id, frozenset(unit.values))
    if kind in _FILE_TYPES:
        return (kind, unit.checksum)
    if kind in _CASE_TYPES:
        return (kind, dossier_id, unit.folder_name, unit.state)
    return (kind, dossier_id, domain.AiStep(unit.step), unit.inputs)


def _attempts_of_free_folder(
    attempts: Iterable[domain.Attempt], key: tuple
) -> list[domain.Attempt]:
    return sorted(
        (v for v in attempts if _key(v.type, v.dossier_id, v.unit) == key),
        key=lambda v: v.id,
    )


def _fault_detect(events: Iterable[domain.SystemEvent]) -> list[int]:
    return [e.id for e in events if e.event is domain.Event.FAULT_DETECT]


def _last_once_more(once_more: Iterable[domain.OnceMore], dossier_id: str | None) -> int:
    if dossier_id is None:
        return 0
    return max((line.id for line in once_more if line.dossier_id == dossier_id), default=0)


def _failure(
    attempt: domain.Attempt,
    own: list[domain.Attempt],
    detect: list[int],
    run: str | None,
) -> Failure | None:
    """The attempt as a failure, or nothing if it does not count."""
    if attempt.result in _UNSUCCESSFUL:
        kind, moment = _UNSUCCESSFUL[attempt.result], attempt.end
    elif attempt.result is None and _crashed(attempt, own, detect, run):
        kind, moment = FailType.CRASHED, attempt.beginning
    else:
        return None
    return Failure(
        attempt_id=attempt.id, run=attempt.run, type=kind, time=moment, reason=attempt.reason
    )


def _crashed(
    attempt: domain.Attempt,
    own: list[domain.Attempt],
    detect: list[int],
    run: str | None,
) -> bool:
    """An open attempt of another run, without a recognized fault between it and the
    next attempt at the unit in another run."""
    if attempt.run == run or attempt.type in _CASE_TYPES:
        return False
    next_one = next((v.id for v in own if v.id > attempt.id and v.run != attempt.run), None)
    return not any(
        attempt.id < fault and (next_one is None or fault < next_one) for fault in detect
    )
