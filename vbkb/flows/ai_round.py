"""AI round: the AI's own process, which handles the pending AI work round after round.

**Start** (`launch`): read the config (the three locations), log `_ai.log` in the log folder,
then the lock `running\\ai.lock` without waiting; if another holds it, this start ends ("läuft
bereits"). Then round after round with a pause of one tick (`times.tick_s`), or exactly one
round (`once`).

**Awake:** the process does not keep the machine awake for its whole life. Before every round and
at every step of the pause (`times.daemon_s`, at most `clock.PAUSE_STEP_MAX_S`, by the wall
clock) `Awake` asks the rule
`time_rule.stay_awake` with the config read last — in continuous operation under Windows always
yes, so the hold stays taken without a gap; in energy saving mode, and under Linux in continuous
operation too, only the first round after the start or after waking (a gap far longer than a
step in the pause: the pause ends, the next round follows at once) and, after a round that got
work done (`Round.worked`), the pause and the next round. The AI process has no afterglow (the
service keeps it) and no daemons.

**Round** (`round`): config with the keys of the connector that
`ai.connector` names — loaded by the caller (`load`), no connector means "AI switched off".

1. Start check of memory, work folder and ledger only, without volumes; if it fails, the round
   ends silently (the fault is entered by the service).
2. Circuit breakers (`circuit_breakers.situation`): AI switched off → no work; circuit breaker 1
   open → a "Hallo" (not before a known wait time), without an answer the round ends.
3. At night without a pending request the round first asks the connector whether maintenance
   may start at all; if it says no, the night list (which reads all dossiers) is not built.
   Outside the quiet window but in the legacy window it asks for legacy instead; if the answer
   is no, the list is built as by day, without legacy (cheap, no dossier is read for it). With
   a pending request it does not ask, but a lock already known has the same effect.
   If maintenance or legacy may start, the open refill orders (`dossier_refill`) come first, before
   the list and before any session; for them it asks with a pending request too. If a location is
   gone meanwhile, the round ends silently as under 1.
4. Task list, then per item check the dossier fresh (`task_list.still_open`) and run the
   step. Precedence: as long as a dossier request lies in the inbox, nothing of the categories
   maintenance and legacy starts. The time counts before every item, not only for the list:
   maintenance no longer starts after the end of the quiet window, legacy not after the end of
   its own; such items are skipped, because others behind them may still have time. It counts
   before every session too: of an item of several sessions (documents) the one already begun is
   finished, what it stored stays and the rest waits for the next window (no failure, no fault,
   no lock). Once the list is older than `LIST_AGE`, nothing of these two categories starts
   from it any more: the round ends and the next one builds the list anew.
5. If the connector says no, the round ends cleanly: nothing counted, no fault. A refusal
   without a time applies for the recheck deadline `ai.new_check_min`; until then (or until
   the time) the process does not ask again for this category — nor for any lower-ranked one.

**Request**: Its first item reports "läuft", only the last reports the end ("ist
aufbereitet", "ist noch leer", "nicht möglich") and acknowledges; if the last item fails only
for the first time or the round stops earlier, "wartet" is shown again and the request stays.
If the round ends because the AI cannot, every pending dossier request shows the reason:
"wartet auf KI-Kontingent [bis …]" for a refusal for requests (also
a known wait time after circuit breaker 1), "KI gerade nicht erreichbar", "KI abgemeldet"
(fault open), "KI abgeschaltet" (no connector or circuit breaker 2).

**Error:** A program error in an item is a failure (the session counted it) and costs only
this item; an unreadable ledger ends the round (line in the log). A round never ends on an
error, only on an abort; the process never ends on a round.

**Shared and per agent:** `_Agent` works on one item after the other and keeps what concerns only
that item (refusal, "time over"); `_Round` keeps what its agents share, changed only under
`_Round.guard`. If the quota calculator names no number of agents (`agents`), exactly one agent
works, item by item, in the thread of the round.

**Side by side** (`_SideBySide`, only if the calculator names a number): The thread of the round
keeps the list and starts the agents, each in a thread of its own with one group (`_groups`: the
items of one dossier in one category); never two on one dossier. As soon as one is done the next
group begins; if the number falls, nobody is stopped. Lower categories begin only once no dossier
request lies in the inbox. The awake hold is taken and released by the thread of the round.
- *Closing* (`_Closing`): list older than `LIST_AGE` (here for requests too), a request waits
  while something else runs or would be next, circuit breaker (own or found open in the ledger),
  refusal without others beside, error. No further session begins then, those running finish and
  count; no failure, no lock. A waiting request does not stop the work on requests.
- *Refusal beside other agents:* nothing is locked, but this agent stops and its dossier is
  through for this round, with all its groups: the refused question left an attempt of this round,
  so a second try would take the item for done. The next round takes it up; a request stays in the
  inbox and shows "wartet" again. The next agent begins once another one is through with its
  dossier or nobody works any more, not after each session: a dossier with many bundles would
  otherwise cost the round one more dossier with each of them. *Refusal without others:* as above
  under 5, the round ends.
- *End:* error before circuit breaker before refusal before "finished".

**Quota report** (`quota_report`): core part (connector, AI faults, running sessions,
requests, running cases not prepared yet with the text of their core documents, dossiers to be
refilled, state and forecast of the dormant cases, given-up dossiers) and below it the display
of the connector, unread; without a round, without writing anything.
"""

import contextlib
import dataclasses
import enum
import math
import threading
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, module_directory, page_shape, settings
from vbkb.flows import ai_agents, deep_scan_trace, requests, run
from vbkb.render import ai_jobs, side_sheets, wording
from vbkb.rules import document_rule, facts_list, fault_state, tally_rule, time_rule
from vbkb.storage import ai_ledger, dossier_parts, inbox, ledger, manifest
from vbkb.tasks import (
    ai_session,
    circuit_breakers,
    document_ai,
    document_errors,
    dossier_assignment,
    dossier_refill,
    dossier_session,
    feedback,
    key_facts,
    parties_ai,
    start_check,
    task_list,
    web_output,
)

AI_LOCK = "ai.lock"
LOG = "_ai.log"
RUN_TYPE = "ai_round"
MB = 1024 * 1024
# Size of the preliminary question "may maintenance start at all?" in KB.
PRELIMINARY_QUESTION_KB = 1
# How old the list may get before the next round builds it anew (with one agent not for requests).
LIST_AGE = timedelta(hours=1)
# How long the round waits for its agents at most before it looks again (real time).
STEP_S = 2
# Period of the successful initial fills from which the report computes the forecast.
REPORT_DAYS = 7

Load = Callable[[str], domain.AiConnector | None]

_RANK = {
    domain.AiCategory.REQUEST: 0,
    domain.AiCategory.MAINTENANCE: 1,
    domain.AiCategory.LEGACY: 2,
}
_TEXT_SESSION = frozenset({domain.AiStep.INITIAL_FILL, domain.AiStep.UPDATE})
_FAILED = frozenset({domain.Result.ERROR, domain.Result.TIMEOUT})
# Open faults with which no session may begin.
_BREAKERS = fault_state.HELLO_TRIGGERS | {domain.FaultTrigger.AI_FROM}
_END_STATE = {
    task_list.End.PREPARE: feedback.State.FINISHED,
    task_list.End.EMPTY: feedback.State.EMPTY,
    task_list.End.NOT_POSSIBLE: feedback.State.ERROR,
}

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Outcome(enum.StrEnum):
    """How a start of the AI process ended."""

    FINISH = "finish"  # the requested rounds have run
    OCCUPIED = "occupied"  # another AI process holds the lock
    IMPOSSIBLE = "impossible"  # config or locations are missing at start


class End(enum.StrEnum):
    """How a round ended."""

    FINISHED = "finished"  # nothing left to do, or the rest waits behind a request
    QUIET = "quiet"  # config, memory, work folder or ledger not reachable
    DISABLED = "disabled"  # AI switched off: no connector or circuit breaker 2
    NOT_REACHABLE = "not_reachable"  # circuit breaker 1, the "Hallo" stayed without an answer
    LOGOUT = "logout"  # fault "KI abgemeldet" open, no "Hallo" or without an answer
    WAIT = "wait"  # the connector says no (or its wait time is still running)
    CIRCUIT_BREAKER = "circuit_breaker"  # a session of this round has opened a circuit breaker
    FAILED = "failed"  # program error outside an item, ledger not readable


@_fixed
class Edit:
    """An item the round has touched; `result` is empty if nothing ran."""

    dossier_id: str
    step: domain.AiStep | None
    result: domain.Result | None = None
    end: task_list.End | None = None


@_fixed
class Round:
    """What a round did. `category`: the category that waits (for `WAIT`); `until`: until when.
    `worked`: it got something done and ended neither on a refusal nor on a fault — the next round
    probably finds more. Failed work alone does not count, so that a lasting error does not keep
    the machine awake."""

    end: End
    edit: tuple[Edit, ...] = ()
    category: domain.AiCategory | None = None
    until: datetime | None = None
    reason: str | None = None
    worked: bool = False


@_fixed
class Result:
    """How the AI process ended, with a sentence for the output; `rounds` the rounds that ran."""

    outcome: Outcome
    notice: str
    rounds: tuple[Round, ...] = ()


@_fixed
class Output:
    """A text for the command line; `possible` is false if the config was missing."""

    possible: bool
    text: str


@_fixed
class Features:
    """Switches and values of the steps for a round."""

    switch: task_list.Switch
    value_documents: document_ai.Values
    value_key_facts: key_facts.Values
    value_parties: parties_ai.Values


# Per category: until when the process does not ask again (refusal with time or recheck deadline).
LockTime = dict[domain.AiCategory, datetime]


def features(round_: settings.Settings) -> Features:
    """The features of the AI work according to the config of the round.

    The switches `features.keywords`, `features.facts` and `features.ai_round` are not yet in the
    registry; until then: keywords with the deep scan (without it there are none), facts if the
    page has a section with source "facts" (only for that are they read), parties with their
    feature; the AI round runs if its process is started.

    The parties get template, word for the case and fields from the config. The rules of the
    facts list are built once and go to the task list and to the key facts, so that due date
    and fingerprint compute the same; they come from `features.facts.*`. From the same section
    the reading of the facts gets the allowed terms (the same four lists as the rules, so that job
    and facts list compute with the same terms), word for the case, reference, hints, keywords,
    the types for the follow-up reading of the total (also in the task list, which makes up for
    one that was cut off), the month names and the date forms; the key facts get word and hints."""
    shape = page_shape.shape(round_)
    rules = _rules(round_)
    facts = _facts(round_)
    value_documents = document_ai.Values(
        location=facts_list._LOCATION,
        lists=ai_jobs.Lists(
            appointment_types=rules.appointment_types,
            roles=rules.roles,
            document_type=rules.document_type,
            amount_type=rules.amount_type,
        ),
        case=facts.case,
        reference=facts.reference,
        hints=facts.hints,
        keywords=facts.keywords,
        total_from=facts.total_from,
        months=facts.months,
        date_patterns=facts.date_patterns,
    )
    return Features(
        switch=task_list.Switch(
            keywords=round_.enabled("deep_scan"),
            facts=bool(shape.snippet("facts")),
            parties=round_.enabled("parties"),
            rules=rules,
            facts_value=value_documents.facts_value(),
            total_from=facts.total_from,
        ),
        value_documents=value_documents,
        value_key_facts=key_facts.Values(rules=rules, case=facts.case, hints=facts.hints),
        value_parties=parties_ai.Values(
            template=round_.value("features.parties.template"),
            fields=tuple(_field(raw) for raw in round_.value("features.parties.fields")),
            case=round_.value("features.parties.case_genitive"),
        ),
    )


def _rules(round_: settings.Settings) -> facts_list.Rules:
    """The rules of the facts list from `features.facts.*`; empty term list = all allowed."""

    def items(name: str) -> tuple[str, ...]:
        return tuple(round_.value(f"features.facts.{name}"))

    return facts_list.Rules(
        single_role=items("single_role"),
        own_roles=items("own_roles"),
        legal_forms=items("legal_forms"),
        similar=round_.value("features.facts.similar"),
        without_fingerprint=items("without_fingerprint"),
        appointment_types=items("appointment_types") or None,
        roles=items("roles") or None,
        document_type=items("document_type") or None,
        amount_type=items("amount_type") or None,
    )


@dataclasses.dataclass(frozen=True, kw_only=True)
class _Facts:
    """The values of the job to the AI when reading the facts, once from the config."""

    case: str
    reference: str
    hints: tuple[str, ...]
    keywords: tuple[str, ...]
    total_from: tuple[str, ...]
    months: tuple[str, ...]
    date_patterns: tuple[str, ...]


def _facts(round_: settings.Settings) -> _Facts:
    """The job values of the facts from `features.facts.*`."""

    def items(name: str) -> tuple[str, ...]:
        return tuple(round_.value(f"features.facts.{name}"))

    return _Facts(
        case=round_.value("features.facts.case"),
        reference=round_.value("features.facts.reference"),
        hints=items("hints"),
        keywords=items("keywords"),
        total_from=items("total_from"),
        months=items("months"),
        date_patterns=items("date_patterns"),
    )


def _field(raw: Mapping[str, Any]) -> page_shape.Field:
    """A field of the parties from the config (all fields of the part `field` are filled)."""
    return page_shape.Field(
        name=raw["name"],
        type=raw["type"],
        value_list=raw["value_list"],
        instruction=raw["instruction"],
        caption=raw["caption"],
        header=raw["header"],
        subfields=tuple(_field(under) for under in raw["subfields"]),
    )


def lock_file(work_dir: Path) -> Path:
    """The lock of the AI process: only one runs at a time."""
    return Path(work_dir) / run.RUNNING / AI_LOCK


def settings_read(
    start: settings.Start, load: Load
) -> tuple[settings.Settings, domain.AiConnector | None]:
    """The config of the round with the keys of the connector that `ai.connector` names (via
    `load`) and of the switched-on add-ons — read by the module directory —, plus the
    connector itself (`None`: AI switched off)."""
    round_, directory = module_directory.read(start, ai_load=load)
    return round_, directory.connector


# --- Start --------------------------------------------------------------------------------------


def launch(
    config: Path,
    *,
    load: Load,
    once: bool = False,
    rounds: int | None = None,
) -> Result:
    """The AI process with the config at this location. `load` loads the connector for the name in
    `ai.connector`; `once`: exactly one round; `rounds`: at most that many (for trials)."""
    try:
        start = settings.start(config)
        first = module_directory.for_round(start, ai_load=load)
    except domain.RunImpossible as error:
        notice = str(error) or type(error).__name__
        _log.error("AI process does not start: %s", notice)
        return Result(outcome=Outcome.IMPOSSIBLE, notice=notice)
    _log_setup(first)
    file = lock_file(start.work_dir)
    try:
        lock = locks.take(file)
    except OSError as error:
        notice = wording.text("ai_process.lock_failed", reason=log.error_text(error))
        _log.error("AI process does not start: lock failed (%s)", log.error_text(error))
        return Result(outcome=Outcome.IMPOSSIBLE, notice=notice)
    if lock is None:
        holder = locks.holder(file)
        notice = wording.text("ai_process.occupied", holder=holder or "unknown")
        _log.warning("AI process does not start: already running (%s).", holder or "unknown")
        return Result(outcome=Outcome.OCCUPIED, notice=notice)
    try:
        _log.info("AI process started (config %s).", start.config)
        running = _Loop(start, load, first).running(1 if once else rounds)
    finally:
        locks.release(lock)
    notice = wording.text("ai_process.finished", count=len(running))
    _log.info("AI process finished after %d rounds.", len(running))
    return Result(outcome=Outcome.FINISH, notice=notice, rounds=tuple(running))


def _log_setup(round_: settings.Settings) -> None:
    """The log `_ai.log` in the log folder; archive as in the service."""
    log_folder = round_.start.log_folder
    log.setup(
        log_folder / LOG,
        max_bytes=round_.value("machine.log_max_mb") * MB,
        archive=round_.value("machine.log_archive") or log_folder,
    )


@dataclasses.dataclass
class _Loop:
    """Round after round with a tick; the lock times of the refusals live only in the process."""

    start: settings.Start
    load: Load
    last: settings.Settings
    lock_time: LockTime = dataclasses.field(default_factory=dict)

    def running(self, rounds: int | None) -> list[Round]:
        running: list[Round] = []
        woke = True  # the first round after the start is held as a whole
        with Awake() as awake:
            while True:
                awake.decide(self.last, woke=woke)
                result = run_round(self.start, self.load, self.lock_time)
                running.append(result)
                if rounds is not None and len(running) >= rounds:
                    return running
                if rounds is None:
                    running.clear()  # without a limit the process remembers no rounds
                # After work the machine stays awake over the pause to the end of the next round
                woke = awake.pause(self.read, worked=result.worked) or result.worked

    def read(self) -> settings.Settings:
        """The config anew; unreadable: the one read last counts."""
        try:
            self.last = module_directory.for_round(self.start, ai_load=self.load)
        except domain.RunImpossible:
            pass  # the round has already reported it; the last config counts
        return self.last


@dataclasses.dataclass
class Awake:
    """The awake hold of a long-lived loop (AI process, service): decided by
    `time_rule.stay_awake` before every round and at every step of the pause, with the config
    read last, so that switching the mode of operation works without a restart.

    The hold stays taken as long as the decision stays yes: taken on no to yes, released on yes
    to no, never released and taken again between two steps; the end of the block (also by an
    exception) releases it. Where continuous operation does not hold the machine throughout
    (`processes.held_in_continuous_operation`), the rule of energy saving mode decides there too.
    `addon_end` gives the end of the last addon attempt for the afterglow (only the service has
    one); it is asked only where that rule decides.

    In energy saving mode, where waking is set up (`processes.wake_set_up`), it remembers
    in the process (never on disk) the next planned wake time (`time_rule.next_wake`). Has it
    passed when deciding, that counts as waking: the machine may have slept in a part of the
    round that was not held, and the wake timer woke it there, where no gap of the pause shows.
    A failed take or release of the hold (`OSError`) is a warning, never the end of the
    process; `held` follows the real state, and the next decision tries again. On Linux a hold
    that could not be taken raises nothing (`processes.awake_held` warns); there the next try
    comes with the next change from no to yes."""

    addon_end: Callable[[settings.Settings], datetime | None] | None = None
    held: bool = dataclasses.field(init=False, default=False)
    wake_at: datetime | None = dataclasses.field(init=False, default=None)
    _stack: contextlib.ExitStack = dataclasses.field(
        init=False, default_factory=contextlib.ExitStack
    )

    def __enter__(self) -> "Awake":
        return self

    def __exit__(self, *error: object) -> None:
        self._stack.close()
        self.held = False

    def decide(self, round_: settings.Settings, *, woke: bool) -> bool:
        """Takes or releases the hold according to the rule; returns the decision. A planned wake
        time passed since the last decision counts as `woke`."""
        saving = time_rule.energy_saving(deep_scan_trace.rest(round_))
        woke = self.wake_passed(round_, saving=saving) or woke
        may_sleep = saving or not processes.held_in_continuous_operation()
        end = self.addon_end(round_) if may_sleep and self.addon_end is not None else None
        awake = time_rule.stay_awake(
            saving=may_sleep,
            now=clock.now(),
            last_addon_end=end,
            afterglow=timedelta(minutes=round_.value("times.afterglow_min")),
            woke=woke,
        )
        if awake and not self.held:
            try:
                self._stack.enter_context(processes.awake_held())
            except OSError as error:
                _log.warning(
                    "Keeping the machine awake failed (%s); next try at the next step.",
                    log.error_text(error),
                )
            else:
                self.held = True
        elif not awake and self.held:
            self.held = False  # also if the release fails: the depth is already back to 0
            try:
                self._stack.close()
            except OSError as error:
                _log.warning("Releasing the awake hold failed (%s).", log.error_text(error))
        return awake

    def wake_passed(self, round_: settings.Settings, *, saving: bool | None = None) -> bool:
        """Whether the remembered wake time has passed (a log line); then, and every time, the
        next one is remembered with the config `round_` (none outside energy saving mode or where
        waking is not set up)."""
        if saving is None:
            saving = time_rule.energy_saving(deep_scan_trace.rest(round_))
        now = clock.now()
        planned = self.wake_at
        passed = planned is not None and now >= planned
        self.wake_at = None
        if saving and processes.wake_set_up():
            self.wake_at = time_rule.next_wake(now, time_rule.wake_from(round_.value))
        if passed:
            _log.info(
                "Planned wake time %s passed; next round at once, held.", clock.time_fact(planned)
            )
        return passed

    def pause(
        self,
        read: Callable[[], settings.Settings],
        step: Callable[[settings.Settings], object] | None = None,
        *,
        worked: bool = False,
    ) -> bool:
        """The pause of one tick (`times.tick_s`) after a round, in steps of `times.daemon_s`, at
        most `clock.PAUSE_STEP_MAX_S`, by the wall clock (`clock.sleep_until`); `read` reads the
        config anew. Per step: if the gap since the previous step shows that the machine slept
        (`clock.SLEPT_MIN_S`, measured against the step width), the pause ends at once and returns
        True (the next round is the first after waking); otherwise `step` (the due daemons of
        the service), then the decision for the next step. The last step is checked as well: a
        sleep usually lasts far beyond the end of the pause. A planned wake time passed
        (`wake_passed`) ends the pause in the same way. `worked`: the round before got work done,
        the pause is held like the first round after waking. Tick and step width count from the
        config read at the start of the pause."""
        round_ = read()
        step_s = min(round_.value("times.daemon_s"), clock.PAUSE_STEP_MAX_S)
        slept_s = max(2 * step_s, clock.SLEPT_MIN_S)
        deadline = clock.now() + timedelta(seconds=round_.value("times.tick_s"))
        last = clock.now()
        for number, gap in enumerate(clock.sleep_until(deadline, step_s)):
            if gap.total_seconds() > slept_s:
                return self.woke(gap)
            if number:
                round_ = read()
            if self.wake_passed(round_):
                return True
            if step is not None:
                step(round_)
            self.decide(round_, woke=worked)
            last = clock.now()
        gap = clock.now() - last
        return self.woke(gap) if gap.total_seconds() > slept_s else False

    def woke(self, gap: timedelta) -> bool:
        """The machine slept: a log line; the wake time that woke it is not reported again (the
        next decision remembers the next one)."""
        self.wake_at = None
        _log.info("Machine woke after %d s asleep; next round at once.", gap.total_seconds())
        return True


# --- Round --------------------------------------------------------------------------------------


def run_round(start: settings.Start, load: Load, lock_time: LockTime | None = None) -> Round:
    """A round of the AI; never ends on an error (only on an abort). `lock_time` holds the
    refusals of earlier rounds of the same process; the round enters new ones."""
    try:
        round_, connector = settings_read(start, load)
        location = locations.compose(round_)
    except domain.RunImpossible as error:
        reason = str(error) or type(error).__name__
        _log.error("[AI] Config: %s — round ends quietly.", reason)
        return Round(end=End.QUIET, reason=reason)
    tasks = _Round(round_, location, connector, {} if lock_time is None else lock_time)
    try:
        return tasks.expire()
    except (Exception, domain.RunImpossible) as error:
        reason = _error_type(error)
        _log.error("[AI] Round failed: %s", reason, exc_info=error)
    try:
        return tasks.end(End.FAILED, reason=reason)
    except (Exception, domain.RunImpossible) as error:
        _log.error("[AI] 'waiting' not reset: %s", _error_type(error))
        return Round(end=End.FAILED, reason=reason)


def agents_allowed(round_: settings.Settings, connector: domain.AiConnector) -> int:
    """How many sessions may run side by side now: the number of the quota calculator, held
    between 1 and `domain.AGENTS_AT_MOST`. If it names none, or none that is usable (line in the
    log), one."""
    number, unusable = _agents_number(round_, connector)
    if unusable is not None:
        _agents_unusable(unusable)
    return number


def _agents_number(
    round_: settings.Settings, connector: domain.AiConnector
) -> tuple[int, str | None]:
    """The number as in `agents_allowed`, and what was not usable about that of the calculator."""
    if connector.agents is None:
        return 1, None
    try:
        number = connector.agents(round_)
    except Exception as error:
        return 1, _error_type(error)
    if isinstance(number, int) and not isinstance(number, bool):
        return min(max(number, 1), domain.AGENTS_AT_MOST), None
    return 1, repr(number)


def _agents_unusable(unusable: str) -> None:
    _log.warning("AI quota calculator: number of agents not usable (%s); one agent.", unusable)


@_fixed
class _Outcome:
    """How an item turned out; `end`: the round takes no more items."""

    result: domain.Result | None
    end: bool = False
    abandon: bool = False
    circuit_breaker: bool = False
    idle: bool = False  # the step ended without an error, but got nothing done


@_fixed
class _Refusal:
    category: domain.AiCategory
    until: datetime | None
    reason: str | None


class _Closing(enum.StrEnum):
    """Why the agents of a round begin no further session."""

    LIST_OLD = "list too old"
    REQUEST = "a request is waiting"  # does not hold for requests
    CIRCUIT_BREAKER = "circuit breaker"
    WAIT = "the connector says no"
    FAILED = "error"


class _Round:
    """The round and what its agents share: `lock_time`, `running`, `finish`, `edit`, `worked`,
    `stock`, `holding`, `hold_wanted`, `closing`, `working`, `refused`, `refusal` and `skipped`,
    read and changed only under `guard`. The guard is the innermost lock and held only for a
    moment: under it nobody starts a session, asks the connector, runs a step, reads or writes
    files or waits for another lock."""

    def __init__(
        self,
        round_: settings.Settings,
        location: locations.Locations,
        connector: domain.AiConnector | None,
        lock_time: LockTime,
    ) -> None:
        self.round = round_
        self.location = location
        self.connector = connector
        self.lock_time = lock_time
        self.guard = threading.RLock()
        # Held by the threads of the round while they read or write requests and their notices:
        # Windows refuses to open a file that another thread is just replacing or taking away.
        # Outside `guard` and outside the lock of the notice board.
        self.post = threading.Lock()
        self.book: ledger.Ledger | None = None
        self.run = ""
        self.features: Features | None = None
        self.stock: dict[str, manifest.StockEntry] | None = None
        self.edit: list[Edit] = []
        self.worked = False
        self.running: dict[str, domain.Request] = {}
        self.finish: set[str] = set()
        # The awake hold of the items (`hold`): taken at the first item really worked on
        self.awake: contextlib.ExitStack | None = None
        self.hold_wanted = False
        self.holding = False
        # Only with several agents (`_SideBySide`); set before the first one starts
        self.pool: ai_agents.Pool[bool] | None = None
        self.closing: set[_Closing] = set()
        self.working: set[_Agent] = set()  # started, not done and not refused
        self.refused = False  # a refusal beside others; nobody is through since
        self.refusal: _Refusal | None = None  # the one that ends the round
        self.skipped = 0  # items whose time is over
        # Works on the items if there is only one agent; "Hallo" and the preliminary question
        # always go through it.
        self.agent = _Agent(self)

    # --- Flow ---

    def expire(self) -> Round:
        lines = start_check.check(self.location, volumes=False)
        if lines:
            reason = "; ".join(lines)
            _log.warning("[AI] Start check failed (%d findings) — round ends quietly.", len(lines))
            return self.end(End.QUIET, reason=reason)
        tables = self.connector.tables if self.connector is not None else ()
        self.book = ledger.open_ledger(self.round.start.log_folder, tables=tables)
        situation = circuit_breakers.situation(self.round, self.book, self.agent.observe)
        condition = circuit_breakers.Condition
        if situation.condition is condition.DISABLED:
            return self.end(End.DISABLED, reason=situation.reason)
        logout = situation.condition is condition.LOGOUT
        if situation.condition is not condition.FREE and not situation.hello:
            if logout:
                return self.end(End.LOGOUT, until=situation.until, reason=situation.reason)
            return self.end(
                End.WAIT,
                category=domain.AiCategory.REQUEST,
                until=situation.until,
                reason=situation.reason,
            )
        if situation.hello:
            hello = ai_session.hello(self.round, self.book, self.agent.observe)
            if not hello.answered:
                _log.info("[AI] No answer to 'hello' — round ends.")
                if logout:
                    return self.end(End.LOGOUT, reason=situation.reason)
                return self.end(End.NOT_REACHABLE, reason=hello.reason or situation.reason)
            _log.info("[AI] The AI answers again.")
        return self.work()

    def work(self) -> Round:
        now = clock.now()
        self.run = run.run_identifier(RUN_TYPE)
        self.features = features(self.round)
        locked = self.locked(domain.AiCategory.REQUEST, now)
        if locked is not None:
            return self.end(End.WAIT, category=domain.AiCategory.REQUEST, until=locked)
        wait = None
        categories = task_list.open_categories(self.round, now)
        night = domain.AiCategory.MAINTENANCE in categories
        asked = domain.AiCategory.LEGACY in categories and not self.request_located()
        if asked:
            wait = self.maintenance_wait(
                domain.AiCategory.MAINTENANCE if night else domain.AiCategory.LEGACY, now
            )
            if wait is not None and night:
                return self.end_wait(wait)
        elif domain.AiCategory.LEGACY in categories and not night:
            locked = self.locked(domain.AiCategory.LEGACY, now)
            if locked is not None:
                wait = _Refusal(category=domain.AiCategory.LEGACY, until=locked, reason=None)
        if domain.AiCategory.LEGACY in categories and wait is None:
            unreachable = self.refill_orders(now, night=night, asked=asked)
            if unreachable is not None:
                return self.end(End.QUIET, reason=unreachable)
        items = task_list.build(
            self.round,
            self.book,
            now=now,
            switch=self.features.switch,
            run=self.run,
            legacy=wait is None,
        )
        built = clock.now()
        for dossier in items.errors:
            self.errors_align(dossier)
        for dossier in items.not_possible:
            self.line_align(dossier)
        skipped = 0
        with contextlib.ExitStack() as awake:
            self.awake = awake
            if self.connector.agents is not None:
                return _SideBySide(self, items.item, built).run(wait)
            for item in items.item:
                if item.category is not domain.AiCategory.REQUEST:
                    if clock.now() - built > LIST_AGE:
                        _log.info("[AI] The task list is too old — the next round builds it anew.")
                        break
                    if not self.has_time(item.category):
                        skipped += 1
                        continue
                    if self.request_located():
                        _log.info(
                            "[AI] A request is waiting — maintenance and dormant cases follow."
                        )
                        break
                locked = self.locked(item.category, clock.now())
                if locked is not None:
                    return self.end(End.WAIT, category=item.category, until=locked)
                outcome = self.agent.item(item)
                if outcome.end:
                    return self.end_to(outcome, self.agent.refusal)
            if skipped:
                _log.info("[AI] %d items skipped, their time is over.", skipped)
            return self.end(End.FINISHED) if wait is None else self.end_wait(wait)

    def hold(self) -> None:
        """Keeps the machine awake from the first item really worked on to the end of the items;
        not before, so that a round that only finds its items locked or done does not reset the
        idle timer of the system (it would never sleep in energy saving mode). Windows notes the
        hold for the thread that takes it: an agent in a thread of its own only reports the work,
        the thread of the round takes the hold (`hold_take`)."""
        with self.guard:
            if self.holding:
                return
            self.hold_wanted = True
        if self.pool is None:
            self.hold_take()
        else:
            self.pool.wake()

    def hold_take(self) -> None:
        """Takes the reported hold, if it is not taken yet; only in the thread of the round."""
        with self.guard:
            if self.awake is None or self.holding or not self.hold_wanted:
                return
        # Outside the guard: taking it waits for a lock of its own
        self.awake.enter_context(processes.awake_held())
        with self.guard:
            self.holding = True

    def has_time(self, category: domain.AiCategory) -> bool:
        """Whether work of the category may still begin at this time of day."""
        return category in task_list.open_categories(self.round, clock.now())

    def maintenance_wait(self, category: domain.AiCategory, now: datetime) -> _Refusal | None:
        """Without a request, before the dossiers are read: may the `category` start at all
        (maintenance at night, legacy when only its own window is open)? The refusal, or `None`."""
        locked = self.locked(category, now)
        if locked is not None:
            return _Refusal(category=category, until=locked, reason=None)
        guarded = circuit_breakers.protected(self.book, self.agent.observe)
        release = guarded.may_launch(self.round, category, PRELIMINARY_QUESTION_KB, None)
        if release.allowed:
            return None
        _log.info("[AI] The AI may not start %s now — its dossiers are not read.", category)
        return _Refusal(category=category, until=release.until, reason=release.reason)

    def refill_orders(self, now: datetime, *, night: bool, asked: bool) -> str | None:
        """Carries out the open refill orders if maintenance (`night`) or legacy may start; `asked`:
        the connector has already said yes. The location that is gone meanwhile, or `None`."""
        orders = dossier_refill.open_orders(self.round, self.book)
        if not orders:
            return None
        category = domain.AiCategory.MAINTENANCE if night else domain.AiCategory.LEGACY
        if not asked and self.maintenance_wait(category, now) is not None:
            return None
        reason = dossier_refill.work(self.round, self.book, self.location, orders)
        if reason is not None:
            _log.warning("[AI] Refill orders not finished (%s) — round ends quietly.", reason)
        return reason

    # --- Shared by the agents ---

    def close(self, reason: _Closing) -> bool:
        """No further session begins, for this reason; whether the reason is new."""
        with self.guard:
            new = reason not in self.closing
            self.closing.add(reason)
        if new:
            _log.info("[AI] No further session begins (%s); those running finish.", reason)
        return new

    def closed(self, category: domain.AiCategory) -> bool:
        """Whether no session of the category may begin any more in this round."""
        with self.guard:
            return self._closed(category)

    def _closed(self, category: domain.AiCategory) -> bool:
        """`closed`, for whoever holds the guard."""
        if category is domain.AiCategory.REQUEST:
            return bool(self.closing - {_Closing.REQUEST})
        return bool(self.closing)

    def begin(self, agent: "_Agent", category: domain.AiCategory) -> bool:
        """Counts the agent as working, unless the round is closing. In one step: a refusal that
        another agent gets at the same time either sees this one or stops it."""
        with self.guard:
            if self._closed(category):
                return False
            self.working.add(agent)
            return True

    def leave(self, agent: "_Agent") -> None:
        """The agent is through with its dossier: after a refusal beside others the next one may
        begin. The refused agent itself does not count, `decline` has already taken it out."""
        with self.guard:
            if agent in self.working:
                self.working.remove(agent)
                self.refused = False

    def skip(self, count: int) -> None:
        """Counts items whose time is over."""
        with self.guard:
            self.skipped += count

    def closing_now(self) -> frozenset[_Closing]:
        with self.guard:
            return frozenset(self.closing)

    def refused_now(self) -> bool:
        with self.guard:
            return self.refused

    def noted(self, edit: Edit, *, worked: bool = False) -> None:
        """Adds an item to the result of the round; `worked`: it got something done."""
        with self.guard:
            self.edit.append(edit)
            self.worked = self.worked or worked

    def errors_align(self, item: task_list.Item | task_list.DossierRef) -> None:
        """Brings `errors.md` of the dossier in line with the ledger, before the end of a request is
        reported; if that fails, the next list names the dossier again."""
        try:
            document_errors.align(
                self.round, self.book, item, switch=self.features.switch, run=self.run
            )
        except ledger.NotReadable:
            raise
        except (OSError, domain.Environment, domain.UnitError) as error:
            _log.warning("[AI] %s: errors.md not updated (%s)", item.name, _error_type(error))

    def line_align(self, item: task_list.Item | task_list.DossierRef) -> None:
        """Writes the line "Nicht möglich: …" of a given-up step that is missing in the dossier (the
        AI process died) or does not fit the ledger; if that fails, the next list names the dossier
        again."""
        try:
            dossier_session.line_align(
                self.round, self.book, item, switch=self.features.switch, run=self.run
            )
        except ledger.NotReadable:
            raise
        except (OSError, domain.Environment, domain.UnitError) as error:
            _log.warning("[AI] %s: edit.md not updated (%s)", item.name, _error_type(error))

    # --- Request ---

    def request_begin(self, request: domain.Request) -> None:
        """Reports "läuft" at the first item of the request. Written outside the guard, under
        `post` (the notice board has a lock of its own); all items of a request belong to one
        dossier and thus to one agent, so nobody comes in between."""
        with self.guard:
            if request.file in self.running:
                return
        with self.post:
            requests.dossier_running(self.round, request, since=clock.now())
        with self.guard:
            self.running[request.file] = request

    def request_end(
        self, request: domain.Request, state: feedback.State, *, reason: str = ""
    ) -> None:
        """Reports the end of the request and acknowledges it; only then does it count as ended.
        Written outside the guard, as in `request_begin`."""
        with self.post:
            requests.dossier_finish(self.round, request, state, reason=reason)
        with self.guard:
            self.finish.add(request.file)

    def request_located(self) -> bool:
        with self.post:
            return bool(inbox.requests(self.location.inbox, domain.RequestType.HUB))

    # --- Refusals and lock times ---

    def decline(
        self,
        agent: "_Agent",
        category: domain.AiCategory,
        until: datetime | None,
        reason: str | None,
    ) -> _Refusal | None:
        """The connector said no to the agent. Without others working: locks the category until the
        time or for the recheck deadline and returns the refusal, with which the round ends. While
        others work: locks nothing, `None`. The agent then no longer counts as working, so of
        several refused at the same time the last one has nobody beside it."""
        deadline = timedelta(minutes=self.round.value("ai.new_check_min"))
        locked = until if until is not None else clock.now() + deadline
        refusal = _Refusal(category=category, until=until, reason=reason)
        with self.guard:
            self.working.discard(agent)
            if self.working:
                self.refused = True
                return None
            self.lock_time[category] = locked
            if self.pool is not None:
                self.refusal = refusal
                self.closing.add(_Closing.WAIT)
        return refusal

    def locked(self, category: domain.AiCategory, now: datetime) -> datetime | None:
        """Until when the category is not asked: its own lock or that of a category with
        precedence (if a request waits, everything behind it waits too)."""
        with self.guard:
            for other, until in list(self.lock_time.items()):
                if until <= now:
                    del self.lock_time[other]
            locks_ = [
                until for other, until in self.lock_time.items() if _RANK[other] <= _RANK[category]
            ]
        return max(locks_, default=None)

    # --- End ---

    def end_to(self, outcome: _Outcome, refusal: _Refusal | None) -> Round:
        """The end of the round after an item that ended it, with the refusal of its agent."""
        if refusal is not None:
            return self.end_wait(refusal)
        return self.end(End.CIRCUIT_BREAKER if outcome.circuit_breaker else End.WAIT)

    def end_wait(self, refusal: _Refusal) -> Round:
        """The end of the round because the connector says no."""
        return self.end(
            End.WAIT, category=refusal.category, until=refusal.until, reason=refusal.reason
        )

    def end(
        self,
        kind: End,
        *,
        category: domain.AiCategory | None = None,
        until: datetime | None = None,
        reason: str | None = None,
    ) -> Round:
        """The end of the round: requests whose sequence was not finished are "wartet" again. If the
        round waits for the AI (quota of the request, not reachable, logged out, switched off),
        every pending dossier request reports what for."""
        state = _ai_wait(kind, category)
        with self.guard:
            wait = dict(self.running)
            finish = set(self.finish)
        if state is not None:
            for request in inbox.requests(self.location.inbox, domain.RequestType.HUB):
                wait.setdefault(request.file, request)
        for file, request in wait.items():
            if file not in finish:
                requests.dossier_wait(
                    self.round,
                    request,
                    state or feedback.State.WAIT,
                    until=until if state is feedback.State.QUOTA else None,
                )
        with self.guard:
            self.running.clear()
            edit = tuple(self.edit)
            worked = self.worked
        _log.info("[AI] Round over: %s (%d items).", kind, len(edit))
        return Round(
            end=kind,
            edit=edit,
            category=category,
            until=until,
            reason=reason,
            worked=worked and kind is End.FINISHED,
        )

    def name(self, dossier_id: str) -> str:
        """The name of the dossier for the text of a fault (never the ID if a name exists). The
        stock is read outside the guard; if two read it at once, the first one counts."""
        with self.guard:
            stock = self.stock
        if stock is None:
            was_read = manifest.stock(self.round.start.work_dir)
            with self.guard:
                if self.stock is None:
                    self.stock = was_read
                stock = self.stock
        entry = stock.get(dossier_id)
        if entry is None or entry.header.dossier is None:
            return dossier_id
        return entry.header.dossier


def _groups(items: Iterable[task_list.Item]) -> list[tuple[task_list.Item, ...]]:
    """The items of one dossier in one category together, in the order of their first item."""
    groups: dict[tuple[str, domain.AiCategory], list[task_list.Item]] = {}
    for item in items:
        groups.setdefault((item.dossier_id, item.category), []).append(item)
    return [tuple(group) for group in groups.values()]


class _SideBySide:
    """The items of a round with several agents. Used only by the thread of the round: it keeps
    the list, starts the agents and collects them; what the agents need lies in `common`.

    An error never ends the round while agents still work: the next round would put a second one
    on their dossiers. Only an abort (Ctrl+C) goes up at once, it ends the process."""

    def __init__(self, common: _Round, items: tuple[task_list.Item, ...], built: datetime) -> None:
        self.common = common
        self.built = built
        self.pool: ai_agents.Pool[bool] = ai_agents.Pool()
        common.pool = self.pool
        self.open = _groups(items)  # not begun
        self.running: dict[str, domain.AiCategory] = {}  # dossier ID → category of its group
        self.locked: _Refusal | None = None  # the next group waits for this lock
        self.error: BaseException | None = None
        self.number_reported = False

    def run(self, wait: _Refusal | None) -> Round:
        """Until nobody works and nothing may begin any more; `wait` as in `_Round.work`."""
        try:
            while True:
                if self.error is None:
                    try:
                        self.common.hold_take()
                        self.closing_check()
                        self.move_up()
                    except (Exception, domain.RunImpossible) as error:
                        self.failed(error)
                if not self.pool.count():
                    break
                done = self.pool.next(STEP_S)
                if done is not None:
                    self.collect(done)
        except BaseException:
            self.common.close(_Closing.FAILED)  # whoever still works begins nothing more
            raise
        return self.end(wait)

    def failed(self, error: BaseException) -> None:
        """Notes the first error; the round ends with it once nobody works any more."""
        self.common.close(_Closing.FAILED)
        if self.error is None:
            self.error = error
        else:
            _log.error("[AI] Another error while closing: %s", _error_type(error))

    def collect(self, done: ai_agents.Done[bool]) -> None:
        """Takes back a finished agent. If it was refused beside others, its dossier is through for
        this round: its groups of other categories do not begin either."""
        self.running.pop(done.dossier_id)
        if done.error is not None:
            if not isinstance(done.error, (Exception, domain.RunImpossible)):
                raise done.error
            self.failed(done.error)
        elif done.value:
            self.open = [group for group in self.open if group[0].dossier_id != done.dossier_id]

    def closing_check(self) -> None:
        """Reasons to close that no agent reports."""
        common = self.common
        reasons = common.closing_now()
        if _Closing.LIST_OLD not in reasons and clock.now() - self.built > LIST_AGE:
            if (self.open or self.running) and common.close(_Closing.LIST_OLD):
                _log.info("[AI] The task list is too old — the next round builds it anew.")
        if (
            _Closing.REQUEST not in reasons
            and any(c is not domain.AiCategory.REQUEST for c in self.running.values())
            and common.request_located()
        ):
            self.close_for_request()
        # Of several sessions failing together only one reports the circuit breaker
        if _Closing.CIRCUIT_BREAKER not in reasons and not _BREAKERS.isdisjoint(
            fault_state.open_ones(ledger.fault_event(common.book))
        ):
            common.close(_Closing.CIRCUIT_BREAKER)

    def close_for_request(self) -> None:
        if self.common.close(_Closing.REQUEST):
            _log.info("[AI] A request is waiting — maintenance and dormant cases follow.")

    def move_up(self) -> None:
        """Starts agents as long as the number allows it. After a refusal beside others nobody
        begins until another agent is through with its dossier or nobody works any more; in that
        case the next one asks alone."""
        self.locked = None
        number = None
        while self.open:
            count = self.pool.count()
            if count:
                if self.common.refused_now():
                    return
                number = self.number() if number is None else number
                if count >= number:
                    return
            group = self.next_group()
            if group is None or not self.start(group):
                return

    def number(self) -> int:
        """How many agents may work now; an unusable number is reported once per round."""
        number, unusable = _agents_number(self.common.round, self.common.connector)
        if unusable is not None and not self.number_reported:
            self.number_reported = True
            _agents_unusable(unusable)
        return number

    def next_group(self) -> tuple[task_list.Item, ...] | None:
        """The first open group that may begin. A group whose time is over is dropped, one whose
        dossier is taken is passed over; a lock or a waiting request holds up all behind it."""
        common = self.common
        for group in list(self.open):
            category = group[0].category
            if common.closed(category):
                return None
            if not common.has_time(category):
                self.open.remove(group)
                common.skip(len(group))
                continue
            if category is not domain.AiCategory.REQUEST and common.request_located():
                # Requests of this round may still be at work: then their end decides
                if domain.AiCategory.REQUEST not in self.running.values():
                    self.close_for_request()
                return None
            until = common.locked(category, clock.now())
            if until is not None:
                self.locked = _Refusal(category=category, until=until, reason=None)
                return None
            if not self.pool.busy(group[0].dossier_id):
                return group
        return None

    def start(self, group: tuple[task_list.Item, ...]) -> bool:
        """Starts an agent on the group; false if the round is closing."""
        agent = _Agent(self.common)
        if not self.common.begin(agent, group[0].category):
            return False
        try:
            self.pool.start(group[0].dossier_id, lambda: agent.group(group))
        except Exception:
            self.common.leave(agent)
            raise
        self.open.remove(group)
        self.running[group[0].dossier_id] = group[0].category
        return True

    def end(self, wait: _Refusal | None) -> Round:
        common = self.common
        if self.error is not None:
            raise self.error
        reasons = common.closing_now()
        if _Closing.CIRCUIT_BREAKER in reasons:
            return common.end(End.CIRCUIT_BREAKER)
        if _Closing.WAIT in reasons:
            return (
                common.end(End.WAIT) if common.refusal is None else common.end_wait(common.refusal)
            )
        if self.locked is not None:
            return common.end_wait(self.locked)
        if common.skipped:
            _log.info("[AI] %d items skipped, their time is over.", common.skipped)
        return common.end(End.FINISHED) if wait is None else common.end_wait(wait)


class _Agent:
    """Works on one item after the other, in the thread that calls it: with several agents on one
    group each (`group`), otherwise on all items of the round. Here lies what concerns only the
    item at hand: the refusal, "time over" and "set aside" of its sessions. The preliminary
    question and "Hallo" go through the agent of the round (`_Round.agent`) too, before the first
    item. What the agents of a round share lies in `common` and is changed only through its methods
    (`_Round.guard`)."""

    def __init__(self, common: _Round) -> None:
        self.common = common
        self.round = common.round
        self.connector = common.connector
        # The connector with an observer around `may_launch`: every refusal is noted.
        self.observe = (
            None
            if self.connector is None
            else dataclasses.replace(self.connector, may_launch=self._may_launch)
        )
        self.refusal: _Refusal | None = None
        # The running step was stopped before a session: by the time, or the round is closing
        self.time_over = False
        self.set_aside = False  # refused beside other agents: this one begins nothing more

    # --- A group ---

    def group(self, items: tuple[task_list.Item, ...]) -> bool:
        """Works on the items of one dossier; whether a refusal beside other agents stopped it."""
        try:
            for item in items:
                if self.common.closed(item.category):
                    break
                if not self.common.has_time(item.category):
                    self.common.skip(1)
                    continue
                outcome = self.item(item)
                if self.set_aside:
                    break
                if outcome.end:
                    # A refusal has closed the round already
                    breaker = outcome.circuit_breaker and self.refusal is None
                    self.common.close(_Closing.CIRCUIT_BREAKER if breaker else _Closing.WAIT)
                    break
            return self.set_aside
        finally:
            self.common.leave(self)

    # --- One item ---

    def item(self, item: task_list.Item) -> _Outcome:
        """Checks the dossier fresh, runs the item and reports the request."""
        self.refusal = None
        try:
            fresh = task_list.still_open(
                self.round,
                self.common.book,
                item,
                switch=self.common.features.switch,
                run=self.common.run,
            )
        except ledger.NotReadable:
            raise
        except Exception as error:
            _log.error(
                "[AI] %s: cannot be checked (%s)", item.name, _error_type(error), exc_info=error
            )
            return _Outcome(result=None)
        if fresh is None:
            return _Outcome(result=None)
        if fresh.end is not None:
            self.request_finish(fresh)
            self.common.noted(Edit(dossier_id=fresh.dossier_id, step=None, end=fresh.end))
            return _Outcome(result=None)
        if not self.common.has_time(fresh.category):
            return _Outcome(result=None)  # the fresh check can change the category
        self.common.hold()
        request = fresh.request
        if request is not None:
            self.common.request_begin(request)
        outcome = self.protected_execute(fresh, self.execute)
        self.common.noted(
            Edit(dossier_id=fresh.dossier_id, step=fresh.step, result=outcome.result),
            worked=outcome.result is domain.Result.OK and not outcome.idle,
        )
        if request is not None and fresh.last:
            self.sequence_end(fresh, outcome)
        if (
            not outcome.end
            and outcome.result is domain.Result.OK
            and fresh.step in _TEXT_SESSION
            and self.common.has_time(fresh.category)
            and not self.common.closed(fresh.category)
        ):
            parties = self.protected_execute(fresh, self.parties_afterwards)
            if parties.end:
                return parties
        return outcome

    def protected_execute(
        self, item: task_list.Item, tasks: Callable[[task_list.Item], _Outcome]
    ) -> _Outcome:
        """A program error costs only this item: the session counted it as a failure, here it is in
        the log with traceback. An unreadable ledger carries on. A step stopped only because its
        time is over does not end the round: items behind it may still have time. Neither does one
        stopped because the round is closing or because of a refusal beside other agents."""
        self.time_over = False
        try:
            outcome = tasks(item)
            stopped = self.time_over or self.set_aside
            return dataclasses.replace(outcome, end=False) if stopped else outcome
        except ledger.NotReadable:
            raise
        except Exception as error:
            _log.error(
                "[AI] %s: %s failed (%s)",
                item.name,
                item.step,
                _error_type(error),
                exc_info=error,
            )
            return _Outcome(result=domain.Result.ERROR)

    def execute(self, item: task_list.Item) -> _Outcome:
        """The step of the item."""
        step = item.step
        values = self.common.features
        shared = {"run": self.common.run, "names": self.common.name}
        if step is domain.AiStep.DOCUMENTS:
            try:
                was_read = document_ai.execute(
                    self.round,
                    self.common.book,
                    self.observe,
                    item,
                    values=values.value_documents,
                    switch=values.switch,
                    **shared,
                )
            finally:
                self.common.errors_align(item)
            stopped = self.time_over or self.set_aside
            if was_read.halt and stopped and item.category is domain.AiCategory.REQUEST:
                return _Outcome(result=None)  # not through: the request must not count as done
            if was_read.halt and not stopped:
                return _Outcome(result=None, end=True, circuit_breaker=self.refusal is None)
            result = domain.Result.ERROR if was_read.error else domain.Result.OK
            # Bundles that failed stay open without an error of the step
            stored = was_read.keywords or was_read.facts or was_read.look_up
            return _Outcome(result=result, idle=not stored)
        if step is domain.AiStep.KEY_FACTS:
            end = key_facts.execute(
                self.round,
                self.common.book,
                self.observe,
                item,
                values=values.value_key_facts,
                **shared,
            )
            if end.line_removed:  # it may have been that of another given-up step
                self.common.line_align(item)
            return _from_session(end.result, end.session, abandon=end.abandon)
        if step is domain.AiStep.PARTIES:
            end = parties_ai.execute(
                self.round,
                self.common.book,
                self.observe,
                item,
                values=values.value_parties,
                **shared,
            )
            return _from_session(end.result, end.session)
        end = dossier_session.execute(self.round, self.common.book, self.observe, item, **shared)
        return _from_session(end.result, end.session, abandon=end.abandon)

    def parties_afterwards(self, item: task_list.Item) -> _Outcome:
        """Right after a successful initial fill or update, the parties of the same dossier,
        if due — in the same category, as an attempt of its own."""
        end = parties_ai.after_dossier_session(
            self.round,
            self.common.book,
            self.observe,
            item,
            domain.Result.OK,
            switch=self.common.features.switch,
            run=self.common.run,
            names=self.common.name,
            values=self.common.features.value_parties,
        )
        if end is None:
            return _Outcome(result=None)
        if end.result is not None:
            self.common.noted(
                Edit(
                    dossier_id=item.dossier_id,
                    step=domain.AiStep.PARTIES,
                    result=end.result,
                )
            )
        return _from_session(end.result, end.session)

    # --- Request ---

    def sequence_end(self, item: task_list.Item, outcome: _Outcome) -> None:
        """After the last item of a request: succeeded → "ist aufbereitet", also with given-up
        documents, but "nicht möglich" if another step is given up (`task_list.given_up`); the
        step failed for the second time → "nicht möglich"; otherwise it stays."""
        request = item.request
        if outcome.result is domain.Result.OK:
            failure = task_list.given_up(
                self.round,
                self.common.book,
                item,
                switch=self.common.features.switch,
                run=self.common.run,
            )
            if failure is None:
                self.common.request_end(request, feedback.State.FINISHED)
            else:
                reason = self.cause(item, failure)
                self.common.request_end(request, feedback.State.ERROR, reason=reason)
            return
        failure = self.abandon(item, outcome)
        if failure is not None:
            reason = self.cause(item, failure)
            self.common.request_end(request, feedback.State.ERROR, reason=reason)

    def abandon(self, item: task_list.Item, outcome: _Outcome) -> tally_rule.Failure | None:
        """The last failure, if the step (any but parties) is now given up — also
        if the line in the dossier could not be written."""
        if item.step is domain.AiStep.PARTIES or (outcome.result not in _FAILED):
            return None
        tally = ai_session.tally(
            self.common.book,
            dossier_id=item.dossier_id,
            unit=domain.AttemptAi(step=item.step, inputs=item.inputs),
            run=self.common.run,
        )
        if not (outcome.abandon or tally.abandon) or not tally.failures:
            return None
        return tally.failures[-1]

    def cause(self, item: task_list.Item, failure: tally_rule.Failure | None) -> str:
        """The reason for "nicht möglich": the line "Nicht möglich: …" of the dossier as it
        stands there; if it cannot be read or is gone (a later session of the dossier succeeded
        and removed it), the same line built anew from the failure; without one the reason of
        the list."""
        try:
            line = (dossier_parts.read(item.dossier).edit or "").strip()
        except OSError as error:
            _log.warning("[AI] %s: edit not readable (%s)", item.name, error)
            line = ""
        if line.startswith(side_sheets.not_possible()):
            return line
        if failure is not None:
            day = failure.time.date()
            return side_sheets.edit(at=day, reason=failure.type, papers_from=None).strip()
        return item.reason or ""

    def request_finish(self, item: task_list.Item) -> None:
        """An item without a session: report the end of the request and acknowledge it."""
        state = _END_STATE[item.end]
        reason = self.cause(item, item.failure) if item.end is task_list.End.NOT_POSSIBLE else ""
        self.common.request_end(item.request, state, reason=reason)

    # --- Refusals ---

    def _may_launch(
        self, settings_, category: domain.AiCategory, size: int, task_type: str | None
    ) -> domain.AiRelease:
        """`may_launch` of the connector; a refusal (or a faulty quota calculator for maintenance
        and dormant cases) locks the category until the time or for the recheck deadline, but only
        if no other agent works; otherwise this one is set aside. Once the time of the category is
        over or the round is closing, no session begins; that is no refusal and locks nothing."""
        category = domain.AiCategory(category)
        if self.common.closed(category):
            self.time_over = True
            return domain.AiRelease(allowed=False)
        if not self.common.has_time(category):
            _log.info("[AI] The time for %s is over — no further session begins.", category)
            self.time_over = True
            return domain.AiRelease(allowed=False)
        try:
            release = self.connector.may_launch(settings_, category, size, task_type)
        except Exception:
            if category is not domain.AiCategory.REQUEST:  # a request begins anyway
                self._declined(category, None, None)
            raise
        if not release.allowed:
            self._declined(category, release.until, release.reason)
        return release

    def _declined(
        self, category: domain.AiCategory, until: datetime | None, reason: str | None
    ) -> None:
        self.refusal = self.common.decline(self, category, until, reason)
        self.set_aside = self.refusal is None


_AI_WAIT = {
    End.DISABLED: feedback.State.AI_FROM,
    End.NOT_REACHABLE: feedback.State.NOT_REACHABLE,
    End.LOGOUT: feedback.State.LOGOUT,
}


def _ai_wait(kind: End, category: domain.AiCategory | None) -> feedback.State | None:
    """What a dossier request waits for at the AI after the end of this round; empty if not for
    the AI (it then simply waits or not at all)."""
    if kind is End.WAIT and category is domain.AiCategory.REQUEST:
        return feedback.State.QUOTA
    return _AI_WAIT.get(kind)


def _from_session(
    result: domain.Result | None,
    session: ai_session.Session | None,
    *,
    abandon: bool = False,
) -> _Outcome:
    end = session is not None and session.round_end
    circuit_breaker = session is not None and session.circuit_breaker is not None
    return _Outcome(result=result, end=end, abandon=abandon, circuit_breaker=circuit_breaker)


def _error_type(error: BaseException) -> str:
    return f"{type(error).__name__}: {log.error_text(error)}"


# --- "AI back on" by hand ---------------------------------------------------------------------


def ai_reenable(config: Path) -> Output:
    """Lifts "AI switched off" (circuit breaker 2) by hand and names the dossiers on which it had
    been triggered."""
    try:
        start = settings.start(config)
        round_ = module_directory.for_round(start)
    except domain.RunImpossible as error:
        return Output(possible=False, text=str(error) or type(error).__name__)
    text = circuit_breakers.again_enabled(ledger.open_ledger(round_.start.log_folder))
    if text is None:
        return Output(possible=True, text=wording.text("ai_process.not_disabled"))
    _log.info("[AI] Switched back on by hand.")
    return Output(possible=True, text=wording.text("ai_process.reenabled", text=text))


# --- Quota report -----------------------------------------------------------------------------


def quota_report(config: Path, *, load: Load) -> Output:
    """The report: core part and below it the display of the connector, unread. Reads all
    dossiers and the ledger, runs no round and writes nothing."""
    try:
        start = settings.start(config)
        round_, connector = settings_read(start, load)
    except domain.RunImpossible as error:
        return Output(possible=False, text=str(error) or type(error).__name__)
    tables = connector.tables if connector is not None else ()
    book = ledger.open_ledger(start.log_folder, tables=tables)
    now = clock.now()
    lines = [wording.text("ai_report.title", time=wording.date_time(now))]
    lines.append(
        wording.text("ai_report.connector", name=connector.name)
        if connector is not None
        else wording.text("ai_report.connector_none")
    )
    open_ones = fault_state.open_ones(ledger.fault_event(book))
    for trigger in sorted(fault_state.HELLO_TRIGGERS | {domain.FaultTrigger.AI_FROM}):
        fault = open_ones.get(trigger)
        if fault is not None:
            lines.append(wording.text("ai_report.fault", trigger=trigger, text=fault.text))
    lines += _run_end(start.work_dir)
    lines += _requests(locations.compose(round_).inbox)
    lines += _dossier_part(round_, book, now)
    lines.append("")
    lines.append(
        connector.display(round_) if connector is not None else wording.text("ai_report.no_display")
    )
    return Output(possible=True, text="\n".join(lines))


def _run_end(work_dir: Path) -> list[str]:
    """The running sessions with dossier, category, task (if the entry names it) and start."""
    sessions = ai_ledger.run_end(work_dir)
    if not sessions:
        return [wording.text("ai_report.sessions_none")]
    lines = [wording.text("ai_report.sessions")]
    for session in sessions:
        since = (
            wording.text("ai_report.session_since", time=session.since)
            if session.since is not None
            else ""
        )
        dossier = session.dossier_id or wording.text("ai_report.without_dossier")
        kind = ", ".join(filter(None, (_category(session.category), _task(session.task_type))))
        lines.append(f"- {dossier} ({kind}){since}")
    return lines


def _category(category: str | None) -> str:
    """The name of the category, or the category itself if it is none of the known ones."""
    if category in list(domain.AiCategory):
        return wording.text(f"ai.category.{category}")
    return category or "?"


def _task(task_type: str | None) -> str:
    """The name of the AI step, or the task type itself if it is none of the steps."""
    if task_type in list(domain.AiStep):
        return wording.text(f"ai.step.{task_type}")
    return task_type or ""


def _requests(inbox_location: Path) -> list[str]:
    located = inbox.requests(inbox_location, domain.RequestType.HUB)
    if not located:
        return [wording.text("ai_report.requests_none")]
    return [wording.text("ai_report.requests", count=len(located))] + [
        f"- {a.case}" for a in located
    ]


def _dossier_part(round_: settings.Settings, book: ledger.Ledger, now: datetime) -> list[str]:
    """The running cases not prepared yet, the dossiers to be refilled, state and forecast of the
    dormant cases and the given-up dossiers. Cases without documents are neither prepared nor
    refilled, so the first two leave them out."""
    active_days = round_.value("times.active_days")
    shape = page_shape.shape(round_)
    names = [s.part for s in shape.snippet("ai")] + [dossier_parts.HEADER]
    filled = open_ = running = running_kb = refill = 0
    abandon: list[str] = []
    for entry in manifest.stock(round_.start.work_dir).values():
        if entry.header.dossier is None:
            continue
        folder = dossier_assignment.dossier_folder(round_, entry.header.type, entry.header.dossier)
        if folder is None:
            continue
        try:
            parts = dossier_parts.read(folder, names)
            is_filled = dossier_parts.is_filled(parts.state)
            is_running = time_rule.is_active(entry.newest, now, active_days)
            lacking = is_filled and (
                shape.missing("ai", parts.parts)
                or shape.header_missing(parts.parts.get(dossier_parts.HEADER))
                or dossier_refill.marked(parts.state, shape)
            )
            unprepared = is_running and parts.state is not None and not is_filled
            if (lacking or unprepared) and _has_documents(round_, entry.header.dossier_id):
                if lacking:
                    refill += 1
                else:
                    running += 1
                    size = web_output.core_document_kb(round_, entry.header.dossier_id)
                    running_kb += size or 0
        except OSError as error:
            _log.warning("[AI] Report: %s not readable (%s)", entry.header.dossier, error)
            continue
        line = (parts.edit or "").strip()
        if line.startswith(side_sheets.not_possible()):
            abandon.append(f"- {entry.header.dossier}: {line}")
        if parts.state is None or is_running:
            continue
        if is_filled:
            filled += 1
        else:
            open_ += 1
    forecast = _forecast(round_, book, now, open_)
    lines = [
        _counted("ai_report.running", running, size=running_kb),
        _counted("ai_report.refill", refill),
        wording.text("ai_report.legacy", filled=filled, open=open_, forecast=forecast),
    ]
    lines += (
        [wording.text("ai_report.abandoned_none")]
        if not abandon
        else [wording.text("ai_report.abandoned"), *abandon]
    )
    return lines


def _has_documents(round_: settings.Settings, dossier_id: str) -> bool:
    case = manifest.read(round_.start.work_dir, dossier_id)
    return case is not None and document_rule.count_documents(case.files) > 0


def _counted(key: str, count: int, **values: Any) -> str:
    """The report line `key` for `count` dossiers: `key_none`, `key_one` or `key`."""
    suffix = {0: "_none", 1: "_one"}.get(count, "")
    return wording.text(key + suffix, count=count, **values)


def _forecast(round_: settings.Settings, book: ledger.Ledger, now: datetime, open_: int) -> str:
    """When the open dormant cases would be done, based on the successful initial fills of the
    last `REPORT_DAYS` days."""
    if open_ == 0:
        return wording.text("ai_report.forecast.nothing_open")
    if not round_.value("ai.legacy_prepare"):
        return wording.text("ai_report.forecast.paused")
    since = now - timedelta(days=REPORT_DAYS)
    succeeded = sum(
        1
        for v in ledger.attempts(book, types=[domain.AttemptType.AI])
        if v.result is domain.Result.OK
        and v.unit.step is domain.AiStep.INITIAL_FILL
        and v.end is not None
        and v.end >= since
    )
    if succeeded == 0:
        return wording.text("ai_report.forecast.unknown", days=REPORT_DAYS)
    days = math.ceil(open_ * REPORT_DAYS / succeeded)
    return wording.text(
        "ai_report.forecast.day" if days == 1 else "ai_report.forecast.days", days=days
    )
