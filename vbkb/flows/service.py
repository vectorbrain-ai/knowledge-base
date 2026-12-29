"""Service: a long-lived process that ingests round after round, with lock and wake state.

**Start** (`launch`): read the config (the three locations); if it or a location is missing, the
start ends with the message. Then the log `_service.log` in the log folder (rotated like any log
from `machine.log_max_mb`, archive `machine.log_archive`, empty = the log folder). Take the lock
`running\\service.lock` without waiting; if another holds it, this start ends ("läuft
bereits"). After that it starts the notices tick (only with feature `notices`, once at once, then
every `times.tick_s` in a thread of its own) and runs round after round. It does not know the
task scheduler: it is started and ends.

**Round** (`round`), config once per round:

1. Start check. If the config is missing or broken, or a location is not reachable, the fault
   "precheck" is open and nothing is read in this round; otherwise it is over. Then the alert
   (`alert`), also after a failed check as long as the config is readable; it loads the AI
   connector for its check via `load`.
2. The daemons of the add-ons, if their tick is due — also after a failed check.
3. Requests: deep scan requests, then dossier requests. Then what the workstations found is
   entered into the dossiers (`findings_intake`).
4. Reading: the sweep if it is due according to the system log, otherwise the poll. It ends
   early (`run.Outcome.INTERRUPTED`, `_Round.stop`) as soon as a request lies there that did not
   before step 3 (what stays pending does not end it again), the sources or the blocklist in the
   config have changed, or the next sweep is due. What the workstations find meanwhile is entered
   in between, without ending it.
5. The suspicion of encryption (`suspicion.last`, `suspicion.share_percent`).
6. The heartbeat, at the end of every round, also after a failed check or round; with the
   way to the AI connector (`load`, from the caller) including `ai_condition` and the page
   "KI-Kontingent" (see `tick`).

After every round, before an awake hold ends, the notice board entries are renewed once (feature
`notices`, `_NotifyTick`), so that they outlast the next planned sleep.

During the steps 3 and 4 the tick goes on in a thread of its own (`Tick.running`), so that a case
that takes hours does not silence the heartbeat. An error in the requests of one kind
costs only this step (line in the log). If the sweep or the poll fails or a program error goes
through the round, the fault "round" is open ("<error type>: <text>"); it is over with the first
round whose sweep or poll goes through; an interrupted one changes nothing. If ingest is occupied
(run by hand), reading is skipped in this round, without a fault.

**Pause:** none after an interrupted reading, the next round follows at once.
Otherwise one tick (`times.tick_s`) after the end of the round, by the wall clock in steps of
`times.daemon_s`, at most `clock.PAUSE_STEP_MAX_S` (so that waking by the wake timer is noticed
before Windows sends the machine back to sleep); at every step the daemons start that are due by
their own interval (`times.daemon_s`). `RunImpossible` is caught only here
(and in the run): the round reports it as a fault, the service never ends on a round. An abort
(Ctrl+C, crash) goes through; lock, awake hold and notices tick are released.

**Awake** (`ai_round.Awake`): before every round and at every step of the pause the rule
`time_rule.stay_awake` decides with the config read last. In continuous operation the machine
stays awake throughout, without a gap, where the system is held then
(`processes.held_in_continuous_operation`: Windows). In energy saving mode (all seven days rest
days), and on Linux always, only the first round after the start or after waking is held, with
those that follow it without a pause (waking: a gap far longer than a step; the pause ends, the
next round follows at once), and the pause while the afterglow (`times.afterglow_min`) after the
end of the last addon attempt in the ledger runs.
The places that work hold the machine awake themselves while they work.
"""

import dataclasses
import enum
import threading
from collections.abc import Iterable
from datetime import datetime, timedelta
from pathlib import Path

from vbkb import domain
from vbkb.base import clock, locks, log
from vbkb.config import load as config_load
from vbkb.config import locations, module_directory, settings
from vbkb.flows import ai_round, requests, run, tick
from vbkb.render import wording
from vbkb.rules import time_rule
from vbkb.storage import inbox, ledger
from vbkb.tasks import alert, faults, feedback, findings_intake, start_check

SERVICE_LOCK = "service.lock"
LOG = "_service.log"
# Name of the thread (appears in tracebacks, fixed English).
NOTIFY_TICK = "notify tick"
MB = 1024 * 1024
# The end waits this long for the notices tick before it goes on without it.
NOTIFY_TICK_END_S = 30.0
# The settings that say what may be read; only their change ends a reading. Never compare all
# values: the locations of the round are those from the start of the service.
READING_KEYS = ("storage.sources", "storage.blocklist")

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Outcome(enum.StrEnum):
    """How a service ended."""

    FINISH = "finish"  # the requested number of rounds has run
    OCCUPIED = "occupied"  # another service holds the lock
    IMPOSSIBLE = "impossible"  # config or locations are missing at start


@_fixed
class Round:
    """What a round did. `start_check`: its error lines, empty means passed; `was_read`:
    the run type of the reading (`sweep`, `poll`) or empty; `iteration`: its result;
    `failed`: the text of the fault "round" if the round failed; `pause`: whether a tick of pause
    follows."""

    start_check: tuple[str, ...] = ()
    was_read: str | None = None
    iteration: run.Iteration | None = None
    failed: str | None = None
    pause: bool = True


@_fixed
class Result:
    """How the service ended, with a sentence for the log; `rounds` only for a limited number."""

    outcome: Outcome
    notice: str
    rounds: tuple[Round, ...] = ()


def lock_file(work_dir: Path) -> Path:
    """The lock of the service: only one runs at a time."""
    return Path(work_dir) / run.RUNNING / SERVICE_LOCK


# --- Start --------------------------------------------------------------------------------------


def launch(
    config: Path,
    *,
    daemons: Iterable[domain.Daemon] = (),
    load: ai_round.Load | None = None,
    rounds: int | None = None,
) -> Result:
    """The service with the config at this location. `daemons`: daemons in addition to those of the
    switched-on add-ons that the module directory supplies at start. `load`: loads the AI
    connector for the name from `ai.connector` for the AI part of the tick (without: AI round off).
    It always reads the config with the keys of the add-ons and of the chosen connector
    (`module_directory`). `rounds`: at most that many rounds, then it ends (for trials);
    without a number it runs until the process ends."""
    try:
        start = settings.start(config)
        first, directory = module_directory.read(start)
    except domain.RunImpossible as error:
        notice = str(error) or type(error).__name__
        _log.error("Service does not start: %s", notice)
        return Result(outcome=Outcome.IMPOSSIBLE, notice=notice)
    _log_setup(first)
    file = lock_file(start.work_dir)
    try:
        lock = locks.take(file)
    except OSError as error:
        notice = wording.text("service.lock_failed", reason=log.error_text(error))
        _log.error("Service does not start: lock failed (%s)", log.error_text(error))
        return Result(outcome=Outcome.IMPOSSIBLE, notice=notice)
    if lock is None:
        holder = locks.holder(file)
        notice = wording.text("service.occupied", holder=holder or "unknown")
        _log.warning("Service does not start: already running (%s).", holder or "unknown")
        return Result(outcome=Outcome.OCCUPIED, notice=notice)
    notify_tick = _NotifyTick(start)
    try:
        _log.info("Service started (config %s).", start.config)
        notify_tick.launch(first)
        tick_ = tick.Tick(daemons=(*daemons, *directory.daemons), load=load)
        afterglow = _Afterglow(directory.addon_types)
        running = _Loop(start, tick_, first, afterglow, notify_tick).running(rounds)
    finally:
        notify_tick.stop()
        locks.release(lock)
    notice = wording.text("service.finished", count=len(running))
    _log.info("Service finished after %d rounds.", len(running))
    return Result(outcome=Outcome.FINISH, notice=notice, rounds=tuple(running))


def _log_setup(round_: settings.Settings) -> None:
    """The log `_service.log` in the log folder; archive as for the daemons."""
    log_folder = round_.start.log_folder
    log.setup(
        log_folder / LOG,
        max_bytes=round_.value("machine.log_max_mb") * MB,
        archive=round_.value("machine.log_archive") or log_folder,
    )


@dataclasses.dataclass
class _Loop:
    """Round after round with a tick; the pause is the tick of the last config read, the awake
    hold is decided per round and per step of the pause (`ai_round.Awake`)."""

    start: settings.Start
    tick: tick.Tick
    last: settings.Settings
    afterglow: "_Afterglow | None" = None
    notify_tick: "_NotifyTick | None" = None

    def running(self, rounds: int | None) -> list[Round]:
        running: list[Round] = []
        number = 0
        # The first round after the start is held as a whole, up to the next pause
        woke = True
        addon_end = None if self.afterglow is None else self.afterglow.end
        with ai_round.Awake(addon_end=addon_end) as awake:
            while True:
                # Read anew: a round without a pause follows at once, and the mode of operation may
                # have changed in the meantime
                awake.decide(self.read(), woke=woke)
                result = run_round(self.start, self.tick)
                if self.notify_tick is not None:
                    # Before the hold is released: the machine may sleep before the thread's turn
                    self.notify_tick.after_round(self.read())
                number += 1
                if rounds is not None:
                    running.append(result)
                    if number >= rounds:
                        return running
                if result.pause:
                    if self.afterglow is not None:
                        self.afterglow.warned = False
                    woke = awake.pause(self.read, self.tick.daemons)

    def read(self) -> settings.Settings:
        """The config anew; unreadable: the one read last counts."""
        try:
            self.last = module_directory.for_round(self.start)
        except domain.RunImpossible:
            pass  # the round has already reported it as a fault; the last config counts
        return self.last


class _Afterglow:
    """The end of the latest addon attempt in the ledger, for the afterglow of the energy saving
    mode; generic over the attempt types of the switched-on add-ons, never by their name.

    It remembers in the process (never on disk) the attempts up to which everything is finished
    (`to`) and the latest end seen; attempts still open are read again next time. An unreadable
    ledger means no new end (a warning, once per pause), never an abort."""

    def __init__(self, addon_types: Iterable[domain.AddonType]) -> None:
        self.addon_types = tuple(addon_types)
        self.to: int | None = None
        self.latest: datetime | None = None
        self.warned = False

    def end(self, round_: settings.Settings) -> datetime | None:
        try:
            book = ledger.open_ledger(round_.start.log_folder, addons=self.addon_types)
            types = list(book.addons)
            if not types:
                return self.latest
            found = ledger.attempts(book, types=types, to=self.to)
        except (Exception, domain.RunImpossible) as error:
            if not self.warned:
                _log.warning("Afterglow: ledger not readable (%s)", _error_type(error))
                self.warned = True
            return self.latest
        # An attempt open longer than a daemon may be stuck is taken as broken off (a crash
        # never ends it) and counts as done here, so that `to` moves on past it
        stuck = timedelta(minutes=round_.value("times.daemon_stuck_min"))
        now = clock.now()
        still_open = [
            attempt.id
            for attempt in found
            if attempt.end is None and now - attempt.beginning <= stuck
        ]
        if found:
            self.to = min(still_open) - 1 if still_open else found[-1].id
        for attempt in found:
            if attempt.end is not None and (self.latest is None or attempt.end > self.latest):
                self.latest = attempt.end
        return self.latest


# --- Round --------------------------------------------------------------------------------------


def run_round(start: settings.Start, tick_: tick.Tick) -> Round:
    """A round of the service; never ends on an error (only on an abort)."""
    try:
        setting = module_directory.for_round(start)
        wording.use(setting.value("language"))
        location = locations.compose(setting)
    except domain.RunImpossible as error:
        reason = str(error) or type(error).__name__
        lines = (f"{wording.text('service.config')}: {reason}",)
        _log.error("Start check failed: config: %s", reason)
        _fault(start, domain.FaultTrigger.PRECHECK, "\n".join(lines))
        return Round(start_check=lines)
    return _Round(setting, location, tick_).expire()


@dataclasses.dataclass
class _Round:
    """One round. `before`: what lay in the inbox and is not new for `stop`; `last_sweep`: from
    when `stop` counts to the next sweep, in the poll the last complete one, in a sweep its own
    start."""

    round: settings.Settings
    location: locations.Locations
    tick: tick.Tick
    before: frozenset[tuple[str, str, int]] = frozenset()
    last_sweep: datetime | None = None
    lines: tuple[str, ...] = ()
    was_read: str | None = None
    iteration: run.Iteration | None = None
    failed: str | None = None
    inbox_warned: bool = False

    def expire(self) -> Round:
        try:
            self.steps()
        except (Exception, domain.RunImpossible) as error:
            self.failed = _error_type(error)
            _log.error("Round failed: %s", self.failed, exc_info=error)
            _fault(self.round.start, domain.FaultTrigger.ROUND, self.failed)
        self.tick.heartbeat(self.round, immediately=True)
        iteration = self.iteration
        return Round(
            start_check=self.lines,
            was_read=self.was_read,
            iteration=iteration,
            failed=self.failed,
            pause=iteration is None or iteration.outcome is not run.Outcome.INTERRUPTED,
        )

    def steps(self) -> None:
        round_ = self.round
        self.lines = start_check.check(self.location)
        self.inbox_create()
        self.tick.daemons(round_)
        if self.lines:
            count = len(self.lines)
            _log.error("Start check failed: %d finding%s", count, "" if count == 1 else "s")
            _fault(round_.start, domain.FaultTrigger.PRECHECK, "\n".join(self.lines))
            self.alert()
            return
        book = ledger.open_ledger(round_.start.log_folder)
        faults.close(book, process=domain.Process.SERVICE, trigger=domain.FaultTrigger.PRECHECK)
        self.alert()
        with self.tick.running(round_):
            # Before serving: what arrives while a request is served must end the reading after it
            self.before = self.pending()
            self.requests()
            self.findings()
            self.read(book)
        faults.suspicion_check(
            book,
            process=domain.Process.SERVICE,
            last=round_.value("suspicion.last"),
            share_percent=round_.value("suspicion.share_percent"),
        )

    def alert(self) -> None:
        """The alert, also after a failed start check; with the chosen AI connector (via the
        way of the tick), otherwise without. An error costs only this step."""
        try:
            if self.tick.load is None:
                setting, connector = self.round, None
            else:
                setting, connector = ai_round.settings_read(self.round.start, self.tick.load)
            alert.run_round(setting, connector=connector)
        except (Exception, domain.RunImpossible) as error:
            _log.error("Alert skipped: %s", _error_type(error))

    def inbox_create(self) -> None:
        """The inbox (only the folder, never the location above it), so that the heartbeat has a
        place — only if memory is reachable, also after a failed start check.
        If it fails, the heartbeat itself reports that it is missing."""
        if not self.location.memory.is_dir():
            return
        try:
            self.location.inbox.mkdir(exist_ok=True)
        except OSError as error:
            _log.warning("Inbox not created (%s)", log.error_text(error))

    def pending(self) -> frozenset[tuple[str, str, int]]:
        """What lies in the inbox; nothing if it is not readable (one warning per round)."""
        try:
            return inbox.pending(self.location.inbox)
        except OSError as error:
            if not self.inbox_warned:
                _log.warning("Inbox not readable (%s)", log.error_text(error))
                self.inbox_warned = True
            return frozenset()

    def requests(self) -> None:
        """Deep scan requests, then dossier requests; an error costs only those of its kind."""
        for kind in (domain.RequestType.DEEP_SCAN, domain.RequestType.HUB):
            try:
                requests.serve(self.round, kind)
            except (Exception, domain.RunImpossible) as error:
                _log.error("Requests (%s) skipped: %s", kind, _error_type(error))

    def findings(self) -> None:
        """What the workstations found; an error costs only this step."""
        try:
            findings_intake.run(self.round)
        except (Exception, domain.RunImpossible) as error:
            _log.error("Findings skipped: %s", _error_type(error))

    def stop(self) -> bool:
        """Whether the reading ends here; asked before every listing and every case. What the
        workstations found comes last: it is entered only if the reading goes on."""
        new = self.pending() - self.before
        if any(kind != inbox.FINDINGS_FOLDER for kind, _, _ in new):
            _log.info("Reading ends early: a new request waits.")
            return True
        if self.reading_changed():
            _log.info("Reading ends early: sources or blocklist changed.")
            return True
        if self.sweep_due(clock.now()):
            _log.info("Reading ends early: the next sweep is due.")
            return True
        if new:
            self.findings()
            # Not asked anew: what arrived during the entering is still new next time
            self.before |= new
        return False

    def reading_changed(self) -> bool:
        """Whether the config, with its base, now says something else about what may be read than
        in this round. Not usable: no, the next round reports it."""
        start = self.round.start
        try:
            values = config_load.load(start.config).values
            if all(values[key] == self.round.value(key) for key in READING_KEYS):
                return False
            # Only now with the keys of the add-ons: that takes longer and writes warnings
            module_directory.for_round(start)
        except (Exception, domain.RunImpossible):
            return False
        return True

    def sweep_due(self, now: datetime) -> bool:
        return time_rule.sweep_due(now, time_rule.quiet_rest(self.round.value), self.last_sweep)

    def read(self, book: ledger.Ledger) -> None:
        """The sweep if it is due; otherwise the poll; both until `stop` says yes."""
        round_ = self.round
        now = clock.now()
        self.last_sweep = time_rule.last_sweep(ledger.events(book, event=domain.Event.RUN_FINISH))
        if self.sweep_due(now):
            _log.info("Round: sweep (tonight's sweep is due).")
            run_type = time_rule.RUN_TYPE_SWEEP
            # Otherwise it would stay due and end itself again and again
            self.last_sweep = now
        else:
            run_type = run.RUN_TYPE_POLL
        self.was_read = run_type
        self.iteration = run.traverse(
            round_,
            run_type=run_type,
            process=domain.Process.SERVICE,
            stop=self.stop,
        )
        outcome = self.iteration.outcome
        if outcome is run.Outcome.FINISHED:
            faults.close(book, process=domain.Process.SERVICE, trigger=domain.FaultTrigger.ROUND)
        elif outcome in (run.Outcome.FAILED, run.Outcome.IMPOSSIBLE):
            self.failed = _iteration_text(self.iteration)
            faults.notify(
                book,
                process=domain.Process.SERVICE,
                trigger=domain.FaultTrigger.ROUND,
                text=self.failed,
            )


def _error_type(error: BaseException) -> str:
    return f"{type(error).__name__}: {log.error_text(error)}"


def _iteration_text(iteration: run.Iteration) -> str:
    """The "<error type>: <text>" from the last traceback line; otherwise the run's sentence."""
    lines = [line for line in (iteration.error or "").splitlines() if line.strip()]
    return lines[-1].strip() if lines else iteration.notice


def _fault(start: settings.Start, trigger: domain.FaultTrigger, text: str) -> None:
    """Opens or changes the fault; if the ledger itself is not there, it stays with the log."""
    try:
        book = ledger.open_ledger(start.log_folder)
        faults.notify(book, process=domain.Process.SERVICE, trigger=trigger, text=text)
    except (Exception, domain.RunImpossible) as error:
        _log.error("Fault %s not entered: %s", trigger, _error_type(error))


# --- Notices tick -------------------------------------------------------------------------------


class _NotifyTick:
    """Renews the entries in the notice board per tick, beside the rounds in a thread of its own,
    also while a long case is read; once at once at start, and once at the end of every round
    (`after_round`): after waking the machine may fall asleep again before the thread gets its
    turn. It reads the config anew per tick; without memory or without the feature it does
    nothing in this tick."""

    def __init__(self, start: settings.Start) -> None:
        self.start = start
        self._halt = threading.Event()
        # One tick at a time: the lock of the notice folder covers only the single write, so an
        # older tick could overwrite the validity of a newer one
        self._ticking = threading.Lock()
        self._thread: threading.Thread | None = None
        self._interval_s = 0

    def launch(self, round_: settings.Settings) -> None:
        if not round_.enabled("notices"):
            return
        self._interval_s = round_.value("times.tick_s")
        self.once()
        self._thread = threading.Thread(target=self._running, name=NOTIFY_TICK, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._halt.set()
        if self._thread is not None:
            self._thread.join(NOTIFY_TICK_END_S)

    def _running(self) -> None:
        while not self._halt.wait(self._interval_s):
            self.once()

    def after_round(self, round_: settings.Settings) -> None:
        if round_.enabled("notices"):
            self.once()

    def once(self) -> None:
        """One tick; an error costs only it (line in the log)."""
        with self._ticking:
            self._tick()

    def _tick(self) -> None:
        try:
            round_ = module_directory.for_round(self.start)
            self._interval_s = round_.value("times.tick_s")
            location = locations.compose(round_)
            if not location.memory.is_dir():
                return
            retain = timedelta(days=round_.value("features.notices.retain_days"))
            now = clock.now()
            feedback.tick(
                feedback.target(round_, now=now),
                inbox_location=location.inbox,
                now=now,
                retain=retain,
            )
        except (Exception, domain.RunImpossible) as error:
            _log.warning("Notice tick skipped: %s", _error_type(error))
