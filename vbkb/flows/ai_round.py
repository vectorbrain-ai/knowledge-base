"""AI round: the AI's own process, which handles the pending AI work round after round.

**Start** (`launch`): read the config (the three locations), log `_ai.log` in the log folder,
then the lock `running\\ai.lock` without waiting; if another holds it, this start ends ("läuft
bereits"). Then round after round with a pause of one tick (`times.tick_s`), or exactly one
round (`once`).

**Awake:** the process does not keep the machine awake for its whole life. Before every round and
at every step of the pause (`times.daemon_s`, at most `clock.PAUSE_STEP_MAX_S`, by the wall
clock) `Awake` asks the rule
`time_rule.stay_awake` with the config read last — in continuous operation always yes, so the
hold stays taken without a gap; in energy saving mode only the first round after the start or
after waking (a gap far longer than a step in the pause: the pause ends, the next round follows at
once). The AI process has no afterglow (the service keeps it) and no daemons.

**Round** (`round`): config with the keys of the connector that
`ai.connector` names — loaded by the caller (`load`), no connector means "AI switched off".

1. Start check of memory, work folder and ledger only, without volumes; if it fails, the round
   ends silently (the fault is entered by the service).
2. Circuit breakers (`circuit_breakers.situation`): AI switched off → no work; circuit breaker 1
   open → a "Hallo" (not before a known wait time), without an answer the round ends.
3. At night without a pending request the round first asks the connector whether maintenance
   may start at all; if it says no, the night list (which reads all dossiers) is not built.
4. Task list, then per item check the dossier fresh (`task_list.still_open`) and run the
   step. Precedence: as long as a dossier request lies in the inbox, nothing of the categories
   maintenance and legacy starts.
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

**Quota report** (`quota_report`): core part (connector, AI faults, running sessions,
requests, state and forecast of the dormant cases, given-up dossiers) and below it the
display of the connector, unread; without a round, without writing anything.
"""

import contextlib
import dataclasses
import enum
import math
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, module_directory, page_shape, settings
from vbkb.flows import deep_scan_trace, requests, run
from vbkb.render import ai_jobs, side_sheets, wording
from vbkb.rules import facts_list, fault_state, tally_rule, time_rule
from vbkb.storage import ai_ledger, dossier_parts, inbox, ledger, manifest
from vbkb.tasks import (
    ai_session,
    circuit_breakers,
    document_ai,
    dossier_assignment,
    dossier_session,
    feedback,
    key_facts,
    parties_ai,
    start_check,
    task_list,
)

AI_LOCK = "ai.lock"
LOG = "_ai.log"
RUN_TYPE = "ai_round"
MB = 1024 * 1024
# Size of the preliminary question "may maintenance start at all?" in KB.
PRELIMINARY_QUESTION_KB = 1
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
    """What a round did. `category`: the category that waits (for `WAIT`); `until`: until when."""

    end: End
    edit: tuple[Edit, ...] = ()
    category: domain.AiCategory | None = None
    until: datetime | None = None
    reason: str | None = None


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
    the types for the follow-up reading of the total, the month names and the date forms; the key
    facts get word and hints."""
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
                running.append(run_round(self.start, self.load, self.lock_time))
                if rounds is not None and len(running) >= rounds:
                    return running
                if rounds is None:
                    running.clear()  # without a limit the process remembers no rounds
                woke = awake.pause(self.read)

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
    exception) releases it. `addon_end` gives the end of the last addon attempt for the afterglow
    (only the service has one); it is asked only in energy saving mode.

    In energy saving mode, where keeping awake works (`processes.awake_effective`), it remembers
    in the process (never on disk) the next planned wake time (`time_rule.next_wake`). Has it
    passed when deciding, that counts as waking: the machine may have slept in a part of the
    round that was not held, and the wake timer woke it there, where no gap of the pause shows.
    A failed take or release of the hold (`OSError`) is a warning, never the end of the
    process; `held` follows the real state, and the next decision tries again."""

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
        end = self.addon_end(round_) if saving and self.addon_end is not None else None
        awake = time_rule.stay_awake(
            saving=saving,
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
        keeping awake does not work)."""
        if saving is None:
            saving = time_rule.energy_saving(deep_scan_trace.rest(round_))
        now = clock.now()
        planned = self.wake_at
        passed = planned is not None and now >= planned
        self.wake_at = None
        if saving and processes.awake_effective():
            wake = time_rule.Wake(
                every_h=round_.value("times.wake_every_h"),
                start=round_.value("times.wake_window_start"),
                end=round_.value("times.wake_window_end"),
            )
            self.wake_at = time_rule.next_wake(now, wake)
        if passed:
            _log.info(
                "Planned wake time %s passed; next round at once, held.", clock.time_fact(planned)
            )
        return passed

    def pause(
        self,
        read: Callable[[], settings.Settings],
        step: Callable[[settings.Settings], object] | None = None,
    ) -> bool:
        """The pause of one tick (`times.tick_s`) after a round, in steps of `times.daemon_s`, at
        most `clock.PAUSE_STEP_MAX_S`, by the wall clock (`clock.sleep_until`); `read` reads the
        config anew. Per step: if the gap since the previous step shows that the machine slept
        (`clock.SLEPT_MIN_S`, measured against the step width), the pause ends at once and returns
        True (the next round is the first after waking); otherwise `step` (the due daemons of
        the service), then the decision for the next step. The last step is checked as well: a
        sleep usually lasts far beyond the end of the pause. A planned wake time passed
        (`wake_passed`) ends the pause in the same way. Tick and step width count from the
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
            self.decide(round_, woke=False)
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


@_fixed
class _Outcome:
    """How an item turned out; `end`: the round takes no more items."""

    result: domain.Result | None
    end: bool = False
    abandon: bool = False
    circuit_breaker: bool = False


@_fixed
class _Refusal:
    category: domain.AiCategory
    until: datetime | None
    reason: str | None


class _Round:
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
        # The connector with an observer around `may_launch`: every refusal is noted.
        self.observe = (
            None
            if connector is None
            else dataclasses.replace(connector, may_launch=self._may_launch)
        )
        self.book: ledger.Ledger | None = None
        self.run = ""
        self.features: Features | None = None
        self.stock: dict[str, manifest.StockEntry] | None = None
        self.refusal: _Refusal | None = None
        self.edit: list[Edit] = []
        self.running: dict[str, domain.Request] = {}
        self.finish: set[str] = set()
        # The awake hold of the items (`hold`): taken at the first item really worked on
        self.awake: contextlib.ExitStack | None = None
        self.holding = False

    # --- Flow ---

    def expire(self) -> Round:
        lines = start_check.check(self.location, volumes=False)
        if lines:
            reason = "; ".join(lines)
            _log.warning("[AI] Start check failed (%d findings) — round ends quietly.", len(lines))
            return self.end(End.QUIET, reason=reason)
        tables = self.connector.tables if self.connector is not None else ()
        self.book = ledger.open_ledger(self.round.start.log_folder, tables=tables)
        situation = circuit_breakers.situation(self.round, self.book, self.observe)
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
            hello = ai_session.hello(self.round, self.book, self.observe)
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
        night = time_rule.in_quiet_window(now, deep_scan_trace.rest(self.round))
        if night and not self.request_located():
            wait = self.maintenance_wait(now)
            if wait is not None:
                return wait
        items = task_list.build(
            self.round, self.book, now=now, switch=self.features.switch, run=self.run
        )
        with contextlib.ExitStack() as awake:
            self.awake = awake
            for item in items.item:
                if item.category is not domain.AiCategory.REQUEST and self.request_located():
                    _log.info("[AI] A request is waiting — maintenance and dormant cases follow.")
                    break
                locked = self.locked(item.category, clock.now())
                if locked is not None:
                    return self.end(End.WAIT, category=item.category, until=locked)
                outcome = self.item(item)
                if outcome.end:
                    return self.end_to(outcome)
            return self.end(End.FINISHED)

    def hold(self) -> None:
        """Keeps the machine awake from the first item really worked on to the end of the items;
        not before, so that a round that only finds its items locked or done does not reset the
        idle timer of the system (it would never sleep in energy saving mode)."""
        if self.awake is not None and not self.holding:
            self.awake.enter_context(processes.awake_held())
            self.holding = True

    def maintenance_wait(self, now: datetime) -> Round | None:
        """At night without a request: may maintenance start at all? Otherwise the round ends
        without building the night list."""
        locked = self.locked(domain.AiCategory.MAINTENANCE, now)
        if locked is not None:
            return self.end(End.WAIT, category=domain.AiCategory.MAINTENANCE, until=locked)
        awake = circuit_breakers.protected(self.book, self.observe)
        release = awake.may_launch(
            self.round, domain.AiCategory.MAINTENANCE, PRELIMINARY_QUESTION_KB
        )
        if release.allowed:
            return None
        _log.info("[AI] Maintenance is waiting — no night list.")
        return self.end(
            End.WAIT,
            category=domain.AiCategory.MAINTENANCE,
            until=release.until,
            reason=release.reason,
        )

    # --- One item ---

    def item(self, item: task_list.Item) -> _Outcome:
        """Checks the dossier fresh, runs the item and reports the request."""
        self.refusal = None
        try:
            fresh = task_list.still_open(
                self.round, self.book, item, switch=self.features.switch, run=self.run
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
            self.edit.append(Edit(dossier_id=fresh.dossier_id, step=None, end=fresh.end))
            return _Outcome(result=None)
        self.hold()
        request = fresh.request
        if request is not None and request.file not in self.running:
            requests.dossier_running(self.round, request, since=clock.now())
            self.running[request.file] = request
        outcome = self.protected_execute(fresh, self.execute)
        self.edit.append(Edit(dossier_id=fresh.dossier_id, step=fresh.step, result=outcome.result))
        if request is not None and fresh.last:
            self.sequence_end(fresh, outcome)
        if not outcome.end and outcome.result is domain.Result.OK and fresh.step in _TEXT_SESSION:
            parties = self.protected_execute(fresh, self.parties_afterwards)
            if parties.end:
                return parties
        return outcome

    def protected_execute(
        self, item: task_list.Item, tasks: Callable[[task_list.Item], _Outcome]
    ) -> _Outcome:
        """A program error costs only this item: the session counted it as a failure, here it is in
        the log with traceback. An unreadable ledger carries on."""
        try:
            return tasks(item)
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
        values = self.features
        shared = {"run": self.run, "names": self.name}
        if step is domain.AiStep.DOCUMENTS:
            was_read = document_ai.execute(
                self.round,
                self.book,
                self.observe,
                item,
                values=values.value_documents,
                switch=values.switch,
                **shared,
            )
            if was_read.halt:
                return _Outcome(result=None, end=True, circuit_breaker=self.refusal is None)
            result = domain.Result.ERROR if was_read.error else domain.Result.OK
            return _Outcome(result=result)
        if step is domain.AiStep.KEY_FACTS:
            end = key_facts.execute(
                self.round,
                self.book,
                self.observe,
                item,
                values=values.value_key_facts,
                **shared,
            )
            return _from_session(end.result, end.session, abandon=end.abandon)
        if step is domain.AiStep.PARTIES:
            end = parties_ai.execute(
                self.round,
                self.book,
                self.observe,
                item,
                values=values.value_parties,
                **shared,
            )
            return _from_session(end.result, end.session)
        end = dossier_session.execute(self.round, self.book, self.observe, item, **shared)
        return _from_session(end.result, end.session, abandon=end.abandon)

    def parties_afterwards(self, item: task_list.Item) -> _Outcome:
        """Right after a successful initial fill or update, the parties of the same dossier,
        if due — in the same category, as an attempt of its own."""
        end = parties_ai.after_dossier_session(
            self.round,
            self.book,
            self.observe,
            item,
            domain.Result.OK,
            switch=self.features.switch,
            run=self.run,
            names=self.name,
            values=self.features.value_parties,
        )
        if end is None:
            return _Outcome(result=None)
        if end.result is not None:
            self.edit.append(
                Edit(
                    dossier_id=item.dossier_id,
                    step=domain.AiStep.PARTIES,
                    result=end.result,
                )
            )
        return _from_session(end.result, end.session)

    # --- Request ---

    def sequence_end(self, item: task_list.Item, outcome: _Outcome) -> None:
        """After the last item of a request: succeeded → "ist aufbereitet"; the step
        failed for the second time → "nicht möglich"; otherwise it stays."""
        request = item.request
        if outcome.result is domain.Result.OK:
            given_up = task_list.given_up(
                self.round, self.book, item, switch=self.features.switch, run=self.run
            )
            if given_up is None:
                requests.dossier_finish(self.round, request, feedback.State.FINISHED)
            else:
                reason = self.cause(dataclasses.replace(item, reason=given_up), None)
                requests.dossier_finish(self.round, request, feedback.State.ERROR, reason=reason)
            self.finish.add(request.file)
            return
        kind = self.abandon(item, outcome)
        if kind is not None:
            reason = self.cause(item, kind)
            requests.dossier_finish(self.round, request, feedback.State.ERROR, reason=reason)
            self.finish.add(request.file)

    def abandon(self, item: task_list.Item, outcome: _Outcome) -> tally_rule.FailType | None:
        """The type of the last failure, if the step (any but parties) is now given up — also
        if the line in the dossier could not be written."""
        if item.step is domain.AiStep.PARTIES or (outcome.result not in _FAILED):
            return None
        tally = ai_session.tally(
            self.book,
            dossier_id=item.dossier_id,
            unit=domain.AttemptAi(step=item.step, inputs=item.inputs),
            run=self.run,
        )
        if not (outcome.abandon or tally.abandon) or not tally.failures:
            return None
        return tally.failures[-1].type

    def cause(self, item: task_list.Item, kind: tally_rule.FailType | None) -> str:
        """The reason for "nicht möglich": the line "Nicht möglich: …" of the dossier as it
        stands there; if it cannot be read, the same line built anew, otherwise the reason
        of the list."""
        try:
            line = (dossier_parts.read(item.dossier).edit or "").strip()
        except OSError as error:
            _log.warning("[AI] %s: edit not readable (%s)", item.name, error)
            line = ""
        if line.startswith(side_sheets.not_possible()):
            return line
        if kind is not None:
            today = clock.now().date()
            return side_sheets.edit(at=today, reason=kind, papers_from=None).strip()
        return item.reason or ""

    def request_finish(self, item: task_list.Item) -> None:
        """An item without a session: report the end of the request and acknowledge it."""
        state = _END_STATE[item.end]
        reason = self.cause(item, None) if item.end is task_list.End.NOT_POSSIBLE else ""
        requests.dossier_finish(self.round, item.request, state, reason=reason)
        self.finish.add(item.request.file)

    def request_located(self) -> bool:
        return bool(inbox.requests(self.location.inbox, domain.RequestType.HUB))

    # --- Refusals and lock times ---

    def _may_launch(self, settings_, category: domain.AiCategory, size: int) -> domain.AiRelease:
        """`may_launch` of the connector; a refusal (or a faulty quota calculator for maintenance
        and dormant cases) locks the category until the time or for the recheck deadline."""
        category = domain.AiCategory(category)
        try:
            release = self.connector.may_launch(settings_, category, size)
        except Exception:
            if category is not domain.AiCategory.REQUEST:
                self.decline(category, None, None)
            raise
        if not release.allowed:
            self.decline(category, release.until, release.reason)
        return release

    def decline(
        self, category: domain.AiCategory, until: datetime | None, reason: str | None
    ) -> None:
        self.refusal = _Refusal(category=category, until=until, reason=reason)
        deadline = timedelta(minutes=self.round.value("ai.new_check_min"))
        self.lock_time[category] = until if until is not None else clock.now() + deadline

    def locked(self, category: domain.AiCategory, now: datetime) -> datetime | None:
        """Until when the category is not asked: its own lock or that of a category with
        precedence (if a request waits, everything behind it waits too)."""
        for other, until in list(self.lock_time.items()):
            if until <= now:
                del self.lock_time[other]
        locks_ = [
            until for other, until in self.lock_time.items() if _RANK[other] <= _RANK[category]
        ]
        return max(locks_, default=None)

    # --- End ---

    def end_to(self, outcome: _Outcome) -> Round:
        """The end of the round after an item that ended it."""
        if self.refusal is not None:
            return self.end(
                End.WAIT,
                category=self.refusal.category,
                until=self.refusal.until,
                reason=self.refusal.reason,
            )
        return self.end(End.CIRCUIT_BREAKER if outcome.circuit_breaker else End.WAIT)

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
        wait = dict(self.running)
        if state is not None:
            for request in inbox.requests(self.location.inbox, domain.RequestType.HUB):
                wait.setdefault(request.file, request)
        for file, request in wait.items():
            if file not in self.finish:
                requests.dossier_wait(
                    self.round,
                    request,
                    state or feedback.State.WAIT,
                    until=until if state is feedback.State.QUOTA else None,
                )
        self.running.clear()
        _log.info("[AI] Round over: %s (%d items).", kind, len(self.edit))
        return Round(end=kind, edit=tuple(self.edit), category=category, until=until, reason=reason)

    def name(self, dossier_id: str) -> str:
        """The name of the dossier for the text of a fault (never the ID if a name exists)."""
        if self.stock is None:
            self.stock = manifest.stock(self.round.start.work_dir)
        entry = self.stock.get(dossier_id)
        if entry is None or entry.header.dossier is None:
            return dossier_id
        return entry.header.dossier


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
        lines.append(f"- {dossier} ({session.category or '?'}){since}")
    return lines


def _requests(inbox_location: Path) -> list[str]:
    located = inbox.requests(inbox_location, domain.RequestType.HUB)
    if not located:
        return [wording.text("ai_report.requests_none")]
    return [wording.text("ai_report.requests", count=len(located))] + [
        f"- {a.case}" for a in located
    ]


def _dossier_part(round_: settings.Settings, book: ledger.Ledger, now: datetime) -> list[str]:
    """State and forecast of the dormant cases and the given-up dossiers."""
    active_days = round_.value("times.active_days")
    filled = open_ = 0
    abandon: list[str] = []
    for entry in manifest.stock(round_.start.work_dir).values():
        if entry.header.dossier is None:
            continue
        folder = dossier_assignment.dossier_folder(round_, entry.header.type, entry.header.dossier)
        if folder is None:
            continue
        try:
            parts = dossier_parts.read(folder)
        except OSError as error:
            _log.warning("[AI] Report: %s not readable (%s)", entry.header.dossier, error)
            continue
        line = (parts.edit or "").strip()
        if line.startswith(side_sheets.not_possible()):
            abandon.append(f"- {entry.header.dossier}: {line}")
        if parts.state is None or time_rule.is_active(entry.newest, now, active_days):
            continue
        if dossier_parts.is_filled(parts.state):
            filled += 1
        else:
            open_ += 1
    forecast = _forecast(round_, book, now, open_)
    lines = [wording.text("ai_report.legacy", filled=filled, open=open_, forecast=forecast)]
    lines += (
        [wording.text("ai_report.abandoned_none")]
        if not abandon
        else [wording.text("ai_report.abandoned"), *abandon]
    )
    return lines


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
