"""Circuit breakers of the AI: open and close faults of the AI and the situation at the start of a
round.

**Circuit breaker 1** ("AI halted", `halted`): if a session ends at the AI (no answer, limit,
overload, login), `halted` opens the fault with the name of the dossier; as long as it is open,
its first text stays, even if several sessions fail at the same time. After that only one
"hello" goes out per round (`HELLO`, sent by `ai_session`), and none while the connector names
a refusal — then it says "waiting" instead of "not reachable". If the AI answers, `ai_answer`
closes the fault. "AI logged out" (`logout`) has a state of its own; it is opened as soon as
the connector can tell a login from other reasons (interface).

**Circuit breaker 2** ("AI switched off", `ai_from`): three different dossiers fail in a row
(error or timeout) at a dossier step (`DOSSIER_STEPS`). Several sessions may run at the same
time, so "in a row" goes by the end of the attempts; open ones do not count. The sequence begins
after the last `ok` of a dossier step and after the last circuit breaker (an attempt still
running then belongs to the next sequence); documents, parties, filter and calibration do not count
and do not reset, environment likewise. A request does not trigger it: an attempt belongs to a
request if the last `once_more` line of its dossier before it names a request and no dossier
session of the dossier has succeeded since. The failures of the sequence afterwards do not
count against the dossiers (`excused`). Lifting only by hand (`again_enabled`).

**Quota calculator faulty** (`quota`): `protected` puts a guard around `may_launch` of the
connector. If its calculation fails, a request starts anyway, maintenance and legacy wait
without a time with "AI quota calculator faulty (…)", and the fault `quota` is open; when it
calculates again for maintenance or legacy, it is over.

Whether a fault is open is computed by `fault_state` from the system log; writing goes through
`faults`. There is no state besides the ledger.
"""

import dataclasses
import enum
from collections.abc import Callable, Iterable
from datetime import datetime

from vbkb import domain
from vbkb.base import log
from vbkb.render import wording
from vbkb.rules import fault_state
from vbkb.storage import ledger
from vbkb.tasks import faults

DOSSIER_SESSION = frozenset(
    {
        domain.AiStep.INITIAL_FILL,
        domain.AiStep.UPDATE,
        domain.AiStep.REFILL,
    }
)
DOSSIER_STEPS = DOSSIER_SESSION | {domain.AiStep.KEY_FACTS}
SEQUENCE_LIMIT = 3
HELLO = domain.AiJob(task_type="hello", text="Hallo")
HELLO_KB = 1

_FAILED = frozenset({domain.Result.ERROR, domain.Result.TIMEOUT})

_log = log.logger(__name__)


class Condition(enum.StrEnum):
    """How things stand with the AI at the start of a round."""

    FREE = "free"
    NOT_REACHABLE = "not_reachable"
    WAIT = "wait"
    LOGOUT = "logout"
    DISABLED = "disabled"


@dataclasses.dataclass(frozen=True, kw_only=True)
class Situation:
    """The situation of the AI: `hello` means the round asks "hello" now; `until` is the waiting
    time that the connector names; `reason` the text of the fault or of the refusal."""

    condition: Condition
    hello: bool = False
    until: datetime | None = None
    reason: str | None = None


def situation(settings, book: ledger.Ledger, connector: domain.AiConnector | None) -> Situation:
    """The situation from the system log and — only with circuit breaker 1 open — the question to
    the connector whether a "hello" would be allowed now. Without a connector or with circuit
    breaker 2 open the AI is off."""
    if connector is None:
        return Situation(condition=Condition.DISABLED)
    open_ = fault_state.open_ones(ledger.fault_event(book))
    disabled = open_.get(domain.FaultTrigger.AI_FROM)
    if disabled is not None:
        return Situation(condition=Condition.DISABLED, reason=disabled.text)
    logout = open_.get(domain.FaultTrigger.LOGOUT)
    fault = logout or open_.get(domain.FaultTrigger.HALTED)
    if fault is None:
        return Situation(condition=Condition.FREE)
    release = protected(book, connector).may_launch(
        settings, domain.AiCategory.REQUEST, HELLO_KB, HELLO.task_type
    )
    if logout is not None:
        return Situation(
            condition=Condition.LOGOUT,
            hello=release.allowed,
            until=release.until,
            reason=fault.text,
        )
    if not release.allowed:
        return Situation(condition=Condition.WAIT, until=release.until, reason=release.reason)
    return Situation(condition=Condition.NOT_REACHABLE, hello=True, reason=fault.text)


# --- Circuit breaker 1 -------------------------------------------------------------------------


def halted(
    book: ledger.Ledger, *, dossier: str | None, reason: str | None
) -> domain.SystemEvent | None:
    """Opens "AI halted" with the reason of the connector and the name of the dossier (never its
    dossier ID); an open fault stays as it is, with its first text."""
    if fault_state.open_fault(ledger.fault_event(book), domain.FaultTrigger.HALTED) is not None:
        return None
    reason = reason or wording.text("incident.without_reason")
    text = (
        reason
        if dossier is None
        else wording.text("circuit_breaker.halted", dossier=dossier, reason=reason)
    )
    return _notify(book, domain.FaultTrigger.HALTED, text)


def ai_answer(book: ledger.Ledger) -> None:
    """The AI has answered: `halted` and `logout` are over, `ai_from` is not."""
    for trigger in sorted(fault_state.HELLO_TRIGGERS):
        _close(book, trigger)


# --- Circuit breaker 2 -------------------------------------------------------------------------


def sequence_check(book: ledger.Ledger, *, names: Callable[[str], str]) -> tuple[str, ...] | None:
    """Switches the AI off when `SEQUENCE_LIMIT` different dossiers have failed in a row since the
    last `ok` of a dossier step; then returns their dossier IDs (in the order in which their
    first failures ended), otherwise `None`. `names` supplies the name for the text of the fault
    from the dossier ID. If the AI is already switched off, nothing happens."""
    events = ledger.fault_event(book)
    if fault_state.open_fault(events, domain.FaultTrigger.AI_FROM) is not None:
        return None
    attempts = ledger.attempts(book, types=[domain.AttemptType.AI])
    once_more = ledger.once_more_lines(book)
    starting_at = max(_disabled(events), key=lambda e: e.id, default=None)
    dossiers = _various(_sequence(attempts, once_more, starting_at=starting_at, until=None))
    if len(dossiers) < SEQUENCE_LIMIT:
        return None
    text = wording.text("circuit_breaker.ai_from", dossiers=", ".join(names(a) for a in dossiers))
    _notify(book, domain.FaultTrigger.AI_FROM, text)
    _log.warning(
        "AI disabled after %d failed dossiers in a row: %s",
        len(dossiers),
        ", ".join(str(d) for d in dossiers),
    )
    return tuple(dossiers)


def excused(
    attempts: Iterable[domain.Attempt],
    once_more: Iterable[domain.OnceMore],
    events: Iterable[domain.SystemEvent],
) -> frozenset[int]:
    """The attempts that triggered a circuit breaker 2: they do not count against their dossiers.

    Pure: attempts (all AI attempts, not only of one dossier), `once_more` lines and system events
    are passed in as `ledger` reads them."""
    attempts = [v for v in attempts if v.type is domain.AttemptType.AI]
    once_more = list(once_more)
    ids: set[int] = set()
    starting_at = None
    for disabled in sorted(_disabled(events), key=lambda e: e.id):
        ids.update(
            v.id for v in _sequence(attempts, once_more, starting_at=starting_at, until=disabled)
        )
        starting_at = disabled
    return frozenset(ids)


def again_enabled(book: ledger.Ledger) -> str | None:
    """Lifts "AI switched off" by hand and returns the text of the fault (the dossiers);
    `None` if it was not open."""
    trigger = domain.FaultTrigger.AI_FROM
    fault = fault_state.open_fault(ledger.fault_event(book), trigger)
    if fault is None:
        return None
    faults.ai_close(book, process=domain.Process.HAND, trigger=trigger)
    return fault.text


def _disabled(events: Iterable[domain.SystemEvent]) -> list[domain.SystemEvent]:
    return [
        e
        for e in events
        if e.trigger is domain.FaultTrigger.AI_FROM and e.event is domain.Event.FAULT_DETECT
    ]


def _dossier_step(attempt: domain.Attempt) -> bool:
    return attempt.unit.step in DOSSIER_STEPS


def _behind(attempt: domain.Attempt, disabled: domain.SystemEvent) -> bool:
    """Does the finished attempt lie behind this switch-off? It does if it began or ended after it;
    the `id` decides where both have the same time."""
    return attempt.id > disabled.id or attempt.end > disabled.time


def _sequence(
    attempts: list[domain.Attempt],
    once_more: list[domain.OnceMore],
    *,
    starting_at: domain.SystemEvent | None,
    until: domain.SystemEvent | None,
) -> list[domain.Attempt]:
    """The failed dossier steps (without requests) between the switch-offs `starting_at` and
    `until`, after the last `ok` of a dossier step in this range; in the order of their end.

    Unlike the rule of `ledger` ("after" means higher `id`), this goes by the clock: the `id` is
    given at the beginning, and with several sessions the one that began first may end last. The
    ledger has no number for the end. If the clock jumps back (end of daylight saving time),
    attempts from before the jump lie behind later ones until the old time is reached again: a
    switch-off may then be missed, or too few of its attempts are excused; the latter stays."""
    area = sorted(
        (
            v
            for v in attempts
            if v.end is not None
            and _dossier_step(v)
            and (starting_at is None or _behind(v, starting_at))
            and (until is None or not _behind(v, until))
        ),
        key=lambda v: (v.end, v.id),
    )
    ok = [place for place, v in enumerate(area) if v.result is domain.Result.OK]
    return [
        v
        for v in area[max(ok, default=-1) + 1 :]
        if v.result in _FAILED and not _requested(v, attempts, once_more)
    ]


def _requested(
    attempt: domain.Attempt,
    attempts: list[domain.Attempt],
    once_more: list[domain.OnceMore],
) -> bool:
    """Does the attempt belong to a request? The last `once_more` line of the dossier before it
    names one, and since then no dossier session of the dossier has succeeded."""
    beforehand = [n for n in once_more if n.dossier_id == attempt.dossier_id and n.id < attempt.id]
    if not beforehand:
        return False
    last = max(beforehand, key=lambda n: n.id)
    if last.request is None:
        return False
    return not any(
        v.dossier_id == attempt.dossier_id
        and last.id < v.id < attempt.id
        and v.result is domain.Result.OK
        and v.unit.step in DOSSIER_SESSION
        for v in attempts
    )


def _various(sequence: list[domain.Attempt]) -> list[str]:
    dossiers: list[str] = []
    for attempt in sequence:
        if attempt.dossier_id not in dossiers:
            dossiers.append(attempt.dossier_id)
    return dossiers


# --- Quota calculator faulty -------------------------------------------------------------------


def protected(
    book: ledger.Ledger, connector: domain.AiConnector | None
) -> domain.AiConnector | None:
    """The connector with a guard around `may_launch` (quota calculator faulty); without a connector
    `None`."""
    if connector is None:
        return None

    def may_launch(
        settings, category: domain.AiCategory, size: int, task_type: str | None
    ) -> domain.AiRelease:
        category = domain.AiCategory(category)
        try:
            release = connector.may_launch(settings, category, size, task_type)
        except Exception as error:
            text = f"{type(error).__name__}: {error}"
            _log.error("AI quota calculator failed (%s): %s", category, text)
            _notify(book, domain.FaultTrigger.QUOTA, text)
            if category is domain.AiCategory.REQUEST:
                return domain.AiRelease(allowed=True)
            reason = wording.text("ai.quota_faulty", error=text)
            return domain.AiRelease(allowed=False, reason=reason)
        if category is not domain.AiCategory.REQUEST:
            _close(book, domain.FaultTrigger.QUOTA)
        return release

    return dataclasses.replace(connector, may_launch=may_launch)


def _notify(
    book: ledger.Ledger, trigger: domain.FaultTrigger, text: str
) -> domain.SystemEvent | None:
    return faults.ai_notify(book, process=domain.Process.AI, trigger=trigger, text=text)


def _close(book: ledger.Ledger, trigger: domain.FaultTrigger) -> None:
    faults.ai_close(book, process=domain.Process.AI, trigger=trigger)
