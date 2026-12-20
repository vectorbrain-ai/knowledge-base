"""Fault state: which faults are open and which are over, read from the system log.

A fault is open if, after the last `fault_past` of its trigger, a `fault_detect` stands.
Its beginning ("since") is the first detection after that past, its text that of the last
detection or the last change. Detecting without a past in between is the same fault; a new
expiry date of the login, for example, closes the old one and opens a new one.

Pure: the system events are passed in, as `ledger` reads them; per trigger at most one fault
is open.
"""

import dataclasses
from collections.abc import Iterable
from datetime import datetime

from vbkb import domain

AI_TRIGGERS = frozenset(
    {
        domain.FaultTrigger.LOGOUT,
        domain.FaultTrigger.HALTED,
        domain.FaultTrigger.AI_FROM,
    }
)
HELLO_TRIGGERS = frozenset({domain.FaultTrigger.LOGOUT, domain.FaultTrigger.HALTED})

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Finish:
    """A fault from `begin` (first detection) to `end` (past), with its last text."""

    trigger: domain.FaultTrigger
    begin: datetime
    end: datetime
    text: str


def open_ones(
    events: Iterable[domain.SystemEvent],
) -> dict[domain.FaultTrigger, domain.Fault]:
    """The open faults per trigger, the one with the oldest beginning first."""
    return _history(events)[0]


def open_fault(
    events: Iterable[domain.SystemEvent], trigger: domain.FaultTrigger
) -> domain.Fault | None:
    """The open fault of this trigger or nothing."""
    return open_ones(events).get(trigger)


def finish(events: Iterable[domain.SystemEvent], since: datetime) -> list[Finish]:
    """The faults that are over with end from `since` on, the most recent ending first."""
    items = [b for b in _history(events)[1] if b.end >= since]
    return sorted(items, key=lambda b: b.end, reverse=True)


def ai_shut_down(events: Iterable[domain.SystemEvent]) -> bool:
    """Whether a fault is open that shuts the AI down (logged out, halted, switched off)."""
    return not AI_TRIGGERS.isdisjoint(open_ones(events))


def hello_allowed(events: Iterable[domain.SystemEvent]) -> bool:
    """Whether the AI is checked with a short "hello": only with an open fault "logged out"
    or "halted", never with "switched off" (only a human lifts that)."""
    open_now = open_ones(events)
    return domain.FaultTrigger.AI_FROM not in open_now and not HELLO_TRIGGERS.isdisjoint(open_now)


def _history(
    events: Iterable[domain.SystemEvent],
) -> tuple[dict[domain.FaultTrigger, domain.Fault], list[Finish]]:
    open_per_trigger: dict[domain.FaultTrigger, domain.Fault] = {}
    finish: list[Finish] = []
    for line in sorted(events, key=lambda e: e.id):
        trigger = line.trigger
        if trigger is None:
            continue
        if line.event in (
            domain.Event.FAULT_DETECT,
            domain.Event.FAULT_CHANGE,
        ):
            so_far = open_per_trigger.get(trigger)
            if so_far is None and line.event is domain.Event.FAULT_CHANGE:
                continue  # a fault becomes open only through "detect"
            open_per_trigger[trigger] = domain.Fault(
                trigger=trigger,
                since=line.time if so_far is None else so_far.since,
                text=line.text or "",
            )
        elif line.event is domain.Event.FAULT_PAST:
            so_far = open_per_trigger.pop(trigger, None)
            if so_far is not None:
                finish.append(
                    Finish(trigger=trigger, begin=so_far.since, end=line.time, text=so_far.text)
                )
    sort = sorted(open_per_trigger.values(), key=lambda s: s.since)
    return {s.trigger: s for s in sort}, finish
