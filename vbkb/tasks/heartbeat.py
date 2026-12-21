"""Heartbeat: `_pulse.json` in the inbox and `_state.js` in the web folder, derived from the
ledger.

One writer (the tick of the service) recomputes everything each time from ledger, config and
time of day; there is no remembered state. `_pulse.json` is for the skills at the workstation
(last runs per trace, quiet window, alarm threshold, notices, open faults, failed cases, what
has been running since when), `_state.js` for the start page (time, alarm threshold, incidents,
what has been running since when). Both say the same, only in their own form.

The state of the AI (`ai_condition`) is there only if the caller passes the AI part (`Ai`: the
connector that `ai.connector` names, and the lock file of the AI process). It consists of the
core part in the fixed format — state with precedence "aus" before "abgemeldet" before
"angehalten" before "läuft nicht", running sessions, declines per category — and the connector
part: name and `display()` of the connector, passed through unread (fill level, registration and
the like are known only to it).

If the ledger cannot be read, `_pulse.json` stays unchanged (never "ok" or empty from a failed
read); `_state.js` is written anyway and names this as the first incident. If writing itself
fails, the `OSError` goes to the caller; neither file creates its folder.

In energy saving mode on a system where keeping awake works, the alarm threshold reaches to the
next planned wake time plus six ticks, so that a sleeping computer does not turn the start page
red.
"""

import dataclasses
import math
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, settings
from vbkb.render import web_pages, wording
from vbkb.rules import fault_state, tally_rule, time_rule
from vbkb.storage import ai_ledger, ledger, manifest, pulse, web_folder
from vbkb.tasks import feedback

ALARM_TICKS = 6
BASE_SCAN = "base_scan"
DEEP_SCAN = "deep_scan"

# Which runs belong to which trace and by what "processed" is counted.
_TRACES = {
    BASE_SCAN: (frozenset({"case", "sweep", "poll"}), domain.AttemptType.CASE),
    DEEP_SCAN: (frozenset({"deep_scan"}), domain.AttemptType.DEPTH_CASE),
}
_WEEKDAY = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_PREFIX_NOT_READABLE = "Ledger unreadable: "
# Size in KB with which the heartbeat asks the connector per category whether it could start.
QUERY_KB = 1
# Faults that stand only on the start page, not in the heartbeat for the skills
# (fault sheet 8: "Mail geht nicht raus" concerns only the administrator).
NOT_IN_PULSE = frozenset({domain.FaultTrigger.MAIL})

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Ai:
    """The AI part, passed by the caller: the connector that `ai.connector` names (`None`: AI
    switched off), and the lock file of the AI process (is it running?). The settings of the round
    must know the keys of this connector."""

    connector: domain.AiConnector | None
    lock: Path


@_fixed
class AiSituation:
    """The core part of the state of the AI and the display of its connector."""

    condition: web_pages.AiCondition
    since: datetime | None = None
    reason: str | None = None
    run_end: tuple[web_pages.AiSession, ...] = ()
    wait: tuple[web_pages.AiWait, ...] = ()
    connector: str | None = None
    display: str = ""


def alarm_min(round_: settings.Settings, now: datetime | None = None) -> int:
    """The alarm threshold in minutes: six ticks (rounded up so that the alarm never comes too
    early). In energy saving mode, if a wake time is planned and keeping awake works on this
    system (`processes.awake_effective`), it is the time from `now` (default: `clock.now()`) to
    the next wake time plus six ticks, rounded up; the computer sleeps in between."""
    ticks = ALARM_TICKS * round_.value("times.tick_s")
    rest = time_rule.Rest(
        start=round_.value("times.quiet_window_start"),
        end=round_.value("times.quiet_window_end"),
        rest_days=frozenset(round_.value("times.rest_days")),
        holiday=frozenset(),
    )
    if time_rule.energy_saving(rest) and processes.awake_effective():
        moment = clock.now() if now is None else now
        wake = time_rule.Wake(
            every_h=round_.value("times.wake_every_h"),
            start=round_.value("times.wake_window_start"),
            end=round_.value("times.wake_window_end"),
        )
        following = time_rule.next_wake(moment, wake)
        if following is not None:
            # By `timestamp` (local time): a change of summer time in between counts
            ticks += following.timestamp() - moment.timestamp()
    return math.ceil(ticks / 60)


# --- _pulse.json ------------------------------------------------------------------------------


def pulse_write(round_: settings.Settings, *, ai: Ai | None = None) -> bool:
    """Replaces `_pulse.json` in the inbox entirely; `False` if the ledger is not readable (the
    file then stays as it was, and a missing one stays missing). It does not create the inbox.
    With `ai` the state of the AI is in it."""
    try:
        content = pulse_content(ledger.open_ledger(round_.start.log_folder), round_, ai=ai)
    except ledger.NotReadable as error:
        _log.warning("Heartbeat not written to the inbox: %s", error)
        return False
    pulse.write(locations.compose(round_).inbox, content)
    return True


def pulse_content(
    book: ledger.Ledger, round_: settings.Settings, *, ai: Ai | None = None
) -> dict[str, Any]:
    """The content of `_pulse.json`; `ledger.NotReadable` if reading
    fails."""
    events = ledger.fault_event(book)
    content: dict[str, Any] = dict(_traces(book))
    content["window"] = _window(round_)
    content["alarm_min"] = alarm_min(round_)
    content["notices"] = _notices(round_)
    content["faults"] = {
        trigger.value: {"since": clock.time_fact(fault.since), "text": fault.text}
        for trigger, fault in fault_state.open_ones(events).items()
        if trigger not in NOT_IN_PULSE
    }
    content["failed"] = [
        {
            "folder": case.folder_name,
            "since": clock.time_fact(case.since),
            "reason": case.reason or "",
        }
        for case in _failures(book)
    ]
    running = _running(book)
    if running is not None:
        content["running"] = running
    if ai is not None:
        content["ai_condition"] = ai_condition(ai_situation(round_, book, ai))
    return content


# --- State of the AI ----------------------------------------------------------------------------

_CONDITION_PER_TRIGGER = (
    (domain.FaultTrigger.AI_FROM, web_pages.AiCondition.DISABLED),
    (domain.FaultTrigger.LOGOUT, web_pages.AiCondition.LOGOUT),
    (domain.FaultTrigger.HALTED, web_pages.AiCondition.HALTED),
)


def ai_situation(round_: settings.Settings, book: ledger.Ledger, ai: Ai) -> AiSituation:
    """The core part from system log, lock of the AI process and running sessions, plus per
    category the question to the connector whether it could start now (read-only; legacy always,
    it carries initial fills too), and its display. Without a connector the AI is off. The lock is
    only checked, never taken."""
    open_ = fault_state.open_ones(ledger.fault_event(book))
    run_end = _run_end_sessions(round_, book)
    connector = ai.connector
    if connector is None:
        return AiSituation(condition=web_pages.AiCondition.DISABLED, run_end=run_end)
    situation = AiSituation(
        condition=web_pages.AiCondition.OK,
        run_end=run_end,
        wait=ai_decline(round_, connector),
        connector=connector.name,
        display=connector.display(round_),
    )
    for trigger, condition in _CONDITION_PER_TRIGGER:
        fault = open_.get(trigger)
        if fault is not None:
            return dataclasses.replace(
                situation, condition=condition, since=fault.since, reason=fault.text
            )
    if not locks.occupied(ai.lock):
        return dataclasses.replace(situation, condition=web_pages.AiCondition.RUNNING_NOT)
    return situation


def ai_decline(
    round_: settings.Settings,
    connector: domain.AiConnector,
    size_kb: int = QUERY_KB,
) -> tuple[web_pages.AiWait, ...]:
    """Per category the decline of the connector for a job of this size, if it says no.
    Legacy is always asked: initial fills of active cases run in it even without
    "Altbestand aufbereiten"."""
    categories = (
        domain.AiCategory.REQUEST,
        domain.AiCategory.MAINTENANCE,
        domain.AiCategory.LEGACY,
    )
    decline = []
    for category in categories:
        release = connector.may_launch(round_, category, size_kb)
        if not release.allowed:
            decline.append(
                web_pages.AiWait(category=category, until=release.until, reason=release.reason)
            )
    return tuple(decline)


def _run_end_sessions(
    round_: settings.Settings, book: ledger.Ledger
) -> tuple[web_pages.AiSession, ...]:
    """The registered AI sessions with the name of their dossier (never the dossier ID if the
    name exists) and their step: that of the most recent open AI attempt of this dossier in
    the ledger."""
    sessions = ai_ledger.run_end(round_.start.work_dir)
    if not sessions:
        return ()
    open_ones = {
        v.dossier_id: v.unit.step
        for v in ledger.attempts(book, types=[domain.AttemptType.AI])
        if v.end is None and v.dossier_id is not None
    }
    stock = manifest.stock(round_.start.work_dir)
    result = []
    for session in sessions:
        dossier = ""
        if session.dossier_id is not None:
            entry = stock.get(session.dossier_id)
            header = entry.header if entry is not None else None
            dossier = (
                (header.dossier or header.folder_name) if header is not None else session.dossier_id
            )
        result.append(
            web_pages.AiSession(
                dossier=dossier,
                category=session.category,
                step=open_ones.get(session.dossier_id),
                since=session.since,
            )
        )
    return tuple(result)


def ai_condition(situation: AiSituation) -> dict[str, Any]:
    """The block `ai_condition` of the heartbeat: core part in the fixed format, plus `connector`
    with name and display (`null` without a connector). `since` and `reason` only for a fault,
    `wait` only if a category waits."""
    block: dict[str, Any] = {"condition": situation.condition.value}
    if situation.since is not None:
        block["since"] = clock.time_fact(situation.since)
        block["reason"] = situation.reason or ""
    block["running"] = [
        {
            "dossier": session.dossier,
            "category": session.category.value if session.category else None,
            "step": session.step.value if session.step else None,
            "since": clock.time_fact(session.since) if session.since else None,
        }
        for session in situation.run_end
    ]
    if situation.wait:
        block["wait"] = {
            wait.category.value: {
                "until": clock.time_fact(wait.until) if wait.until else None,
                "reason": wait.reason or "",
            }
            for wait in situation.wait
        }
    block["connector"] = (
        None
        if situation.connector is None
        else {"name": situation.connector, "display": situation.display}
    )
    return block


def _window(round_: settings.Settings) -> dict[str, Any]:
    return {
        "start": f"{round_.value('times.quiet_window_start'):02d}:00",
        "end": f"{round_.value('times.quiet_window_end'):02d}:00",
        "rest_days": [_WEEKDAY[day] for day in sorted(set(round_.value("times.rest_days")))],
    }


def _notices(round_: settings.Settings) -> dict[str, Any]:
    target = feedback.target(round_, service=True)
    if target is None:
        return {"enabled": False}
    inbox = locations.compose(round_).inbox
    try:
        folder = target.folder.relative_to(inbox).as_posix()
    except ValueError:
        folder = None
    return {
        "enabled": True,
        "sender": target.sender,
        "valid_min": math.ceil(target.valid.total_seconds() / 60),
        "folder": folder,
    }


def _traces(book: ledger.Ledger) -> Mapping[str, dict[str, Any]]:
    """Per trace the last run that ended without error: its end and the number of its cases.
    A trace without such a run is missing."""
    begin = {e.run: e for e in ledger.events(book, event=domain.Event.RUN_BEGIN)}
    ends = [e for e in ledger.events(book, event=domain.Event.RUN_FINISH) if e.text is None]
    traces: dict[str, dict[str, Any]] = {}
    for name, (run_types, kind) in _TRACES.items():
        last = next((e for e in reversed(ends) if e.run_type in run_types), None)
        if last is None:
            continue
        beginning = begin.get(last.run)
        attempts = ledger.attempts(book, types=[kind], to=beginning.id) if beginning else []
        cases = {v.dossier_id for v in attempts if v.run == last.run}
        traces[name] = {"time": clock.time_fact(last.time), "process": len(cases)}
    return traces


def _running(book: ledger.Ledger) -> dict[str, str] | None:
    """What has been running since when: the most recent started run if it has no end. An older one
    without an end was aborted (crash) and is not running."""
    begin = [e for e in ledger.events(book, event=domain.Event.RUN_BEGIN) if e.run_type]
    if not begin:
        return None
    newest = begin[-1]
    finish = {e.run for e in ledger.events(book, event=domain.Event.RUN_FINISH)}
    if newest.run in finish:
        return None
    return {"run_type": str(newest.run_type), "since": clock.time_fact(newest.time)}


_CASE_TYPES = (domain.AttemptType.CASE, domain.AttemptType.DEPTH_CASE)


def _fix(book: ledger.Ledger, since: datetime) -> list[tally_rule.Fix]:
    """The cases (reading and deep scan) that had failed and were read again with an end from
    `since` on."""
    attempts = ledger.attempts(book, types=_CASE_TYPES)
    once_more = ledger.once_more_lines(book)
    return [
        fix
        for kind in _CASE_TYPES
        for fix in tally_rule.fix(kind=kind, attempts=attempts, once_more=once_more, since=since)
    ]


def _failures(book: ledger.Ledger) -> list[tally_rule.Failed]:
    """The cases that are now abandoned (reading and deep scan), the most recent first."""
    types = _CASE_TYPES
    attempts = ledger.attempts(book, types=types)
    once_more = ledger.once_more_lines(book)
    per_dossier: dict[str, tally_rule.Failed] = {}
    for kind in types:
        for case in tally_rule.failures(kind=kind, attempts=attempts, once_more=once_more):
            so_far = per_dossier.get(case.dossier_id)
            if so_far is None or so_far.since < case.since:
                per_dossier[case.dossier_id] = case
    return sorted(per_dossier.values(), key=lambda g: (g.since, g.dossier_id), reverse=True)


# --- _state.js --------------------------------------------------------------------------------


def state_write(
    round_: settings.Settings,
    *,
    now: datetime,
    by_products: Iterable[tuple[str, str]] = (),
) -> None:
    """Replaces `_state.js` in the web folder entirely. `now` is the actual time of the state;
    `by_products` are the pairs (what, reason) of the files that could not be written since the
    last state — they stand there with the time of this state. Memory must be there
    (`FileNotFoundError`, nothing is created)."""
    web = locations.compose(round_).memory / round_.value("dossier.web_folder")
    beside = [
        {"text": wording.by_product(what, reason, now), "fix": False}
        for what, reason in by_products
    ]
    running = None
    try:
        book = ledger.open_ledger(round_.start.log_folder)
        incident = beside + _incident(book, round_, now)
        running = _running(book)
    except ledger.NotReadable as error:
        reason = str(error).removeprefix(_PREFIX_NOT_READABLE)
        incomplete = {"text": wording.ledger_not_readable(reason), "fix": False}
        incident = [incomplete, *beside]
    content: dict[str, Any] = {
        "time": clock.time_fact(now),
        "time_text": wording.time_text(now),
        "alarm_min": alarm_min(round_, now),
        "incident": incident,
    }
    if running is not None:
        content["running"] = running
    web_folder.state_write(web, content)


def _incident(
    book: ledger.Ledger, round_: settings.Settings, now: datetime
) -> list[dict[str, Any]]:
    """First what is open (most recent "since" first), then what was fixed in the last
    `times.incident_days` days (most recent end first)."""
    since = now - timedelta(days=round_.value("times.incident_days"))
    events = ledger.fault_event(book)
    failed = _failures(book)
    fix_cases = _fix(book, since)
    open_ = [
        (s.since, wording.incident_open(s.trigger, s.text, s.since))
        for s in fault_state.open_ones(events).values()
    ]
    open_ += [(g.since, wording.case_open(g.folder_name, g.reason, g.since)) for g in failed]
    fix = [
        (b.end, wording.incident_fix(b.trigger, b.text, b.begin, b.end))
        for b in fault_state.finish(events, since)
    ]
    fix += [(b.end, wording.case_fix(b.folder_name, b.reason, b.begin, b.end)) for b in fix_cases]
    open_.sort(key=lambda entry: entry[0], reverse=True)
    fix.sort(key=lambda entry: entry[0], reverse=True)
    return [{"text": text, "fix": False} for _, text in open_] + [
        {"text": text, "fix": True} for _, text in fix
    ]
