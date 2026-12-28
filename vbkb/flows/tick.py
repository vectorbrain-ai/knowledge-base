"""Tick of the service: write the heartbeat at most once per tick (`times.tick_s`) and start the
add-on daemons at most once per their own interval (`times.daemon_s`), also in the middle of a long
case.

A `Tick` belongs to the process, not to the round: it only remembers when heartbeat and daemons
were last due, each with its own counter. The round gives it its settings at
every use; it reads the interval anew each time. While the round serves requests and reads, a
thread of its own (`Tick.running`) does both when they are due; both wake at the shorter of the two
intervals. An error there costs only this tick.

**Heartbeat** (only writer): `_pulse.json` and `_state.js` entirely anew, with the actual
time. If one of the files fails, that costs only it (warning in the log); the state names
every file that could not be written since the last state. At the end of the round it
writes at once (`immediately=True`).

**AI part**: If the tick gets `load` (the way to the
connector, passed explicitly, `cli.ai_connector`), it loads at every heartbeat the connector
that `ai.connector` names, reads the config with its keys and gives `heartbeat.Ai` to
`_pulse.json` (`ai_condition`) and to the page "KI-Kontingent", which it then builds every
time and writes only if the content changed; if the page is missing, it writes the overview
without lists anew with the AI part (page and card of the home page). No connector means "AI
switched off"; without `load` (AI round off) there is neither `ai_condition` nor page. The page is
a byproduct of its own; while the run writes its web output it waits for the next tick.

**Daemons** of the add-ons: they come via the extension point as `domain.Daemon`, passed
explicitly, without a registration list as state; without daemons nothing starts. At each due
tick every daemon whose lock nobody holds starts as a process of its own, detached, in the code
folder; its log `_<name>.log` in the log folder first gets the line "Start" and is rotated like
any log from `machine.log_max_mb`. The environment tells it log file, lock, config and the
valid folders of `features.addon_paths` (`VBKB_ADDON_PATHS`, so a module from there loads in the
fresh process); it writes "Ende"
itself via `daemon_run.execute`. An error at the start costs only this daemon (line in the
log), an error at the kick-off as a whole only this tick.

**Outage** of the daemons ("like systemd"): Before the start the due tick checks every daemon
(`daemon_run.outage`: stuck beyond `times.daemon_stuck_min`, or crashed) and records in the
system log a fault of the core for all dropped-out daemons (trigger `daemon`, one line per
daemon with add-on and name); if none has dropped out, it is over. Add-ons never write to
`system`. An error in this check costs only it, the daemons start anyway.

Both only if memory is reachable; otherwise the tick stays due and comes at the next call.
Volumes of the file store play no role.
"""

import contextlib
import dataclasses
import os
import re
import threading
from collections.abc import Iterable, Iterator
from datetime import timedelta
from pathlib import Path

from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, module_directory, settings
from vbkb.flows import ai_round, daemon_run
from vbkb.render import wording
from vbkb.storage import ledger
from vbkb.tasks import faults, heartbeat, web_output

MB = 1024 * 1024
# Name of the thread (appears in tracebacks, fixed English).
THREAD = "tick"

_NAME = re.compile(r"[a-z0-9_]+")
_log = log.logger(__name__)


class _Counter:
    """When a task of the tick was last due (monotonic clock)."""

    def __init__(self) -> None:
        self.last: float | None = None

    def due(self, interval_s: float) -> bool:
        return self.last is None or clock.monotonic() - self.last >= interval_s

    def been(self) -> None:
        self.last = clock.monotonic()


class Tick:
    """The tick of a service; `daemons` are the daemons of the registered, switched-on add-ons."""

    def __init__(
        self, *, daemons: Iterable[domain.Daemon] = (), load: ai_round.Load | None = None
    ) -> None:
        self.daemons_of_addons = tuple(daemons)
        self.load = load
        self._heartbeat = _Counter()
        self._daemons = _Counter()
        self._lock = threading.Lock()
        self._write = threading.Lock()

    @contextlib.contextmanager
    def running(self, round_: settings.Settings) -> Iterator[None]:
        """Heartbeat and daemons go on in a thread of their own as long as the block runs; its end
        waits for the thread, so afterwards nothing of the tick still writes."""
        halt = threading.Event()

        def beat() -> None:
            while not halt.wait(_interval_s(round_)):
                self._beat(round_)

        thread = threading.Thread(target=beat, name=THREAD, daemon=True)
        thread.start()
        try:
            yield
        finally:
            halt.set()
            thread.join()

    def _beat(self, round_: settings.Settings) -> None:
        """What is due; an error costs only this tick (line in the log)."""
        try:
            self.heartbeat(round_)
            self.daemons(round_)
        except (Exception, domain.RunImpossible) as error:
            _log.error("Tick skipped (%s)", log.error_text(error))

    # --- Heartbeat ---

    def heartbeat(self, round_: settings.Settings, *, immediately: bool = False) -> bool:
        """Writes the heartbeat if it is due (or `immediately`) and memory is there; returns
        whether it was due. In the same tick only one thread writes."""
        with self._lock:
            if not (immediately or self._heartbeat.due(round_.value("times.tick_s"))):
                return False
            if not _memory_present(round_):
                return False
            self._heartbeat.been()
        with self._write:
            _heartbeat_write(round_, self.load)
        return True

    # --- Daemons ---

    def daemons(self, round_: settings.Settings) -> list[str]:
        """Starts the daemons if their tick is due and memory is there; returns the names of the
        started ones. An error at the kick-off costs only this tick (empty list)."""
        if not self.daemons_of_addons:
            return []
        try:
            with self._lock:
                if not self._daemons.due(round_.value("times.daemon_s")):
                    return []
                if not _memory_present(round_):
                    return []
                self._daemons.been()
            _outage_notify(round_, self.daemons_of_addons)
            return [daemon.name for daemon in self.daemons_of_addons if _launch(round_, daemon)]
        except Exception as error:
            _log.error("Daemons not launched (%s)", log.error_text(error))
            return []


def _interval_s(round_: settings.Settings) -> int:
    return min(round_.value("times.tick_s"), round_.value("times.daemon_s"))


def _memory_present(round_: settings.Settings) -> bool:
    return locations.compose(round_).memory.is_dir()


@dataclasses.dataclass(frozen=True)
class _AiPart:
    """The settings of the round with the keys of the connector and the AI part."""

    round: settings.Settings
    ai: heartbeat.Ai


def _heartbeat_write(round_: settings.Settings, load: ai_round.Load | None) -> None:
    """First `_pulse.json` (with `load` including the state of the AI), then the page
    "KI-Kontingent", last `_state.js` with everything not written since (also what has just failed);
    if the state succeeds, the list counts as reported."""
    part: _AiPart | None = None
    with log.by_product(wording.text("heartbeat.inbox"), __name__, log_as="inbox heartbeat"):
        part = _ai_part(round_, load)
        if part is None:
            heartbeat.pulse_write(round_)
        else:
            heartbeat.pulse_write(part.round, ai=part.ai)
    if part is not None:
        with log.by_product(
            wording.text("heartbeat.page", name=wording.text("web.ai.title")),
            __name__,
            log_as="AI quota page",
        ):
            _ai_page_write(part)
    by_products = log.failure_by_products()
    with log.by_product(wording.text("heartbeat.overview"), __name__, log_as="overview heartbeat"):
        heartbeat.state_write(round_, now=clock.now(), by_products=by_products)
        log.forget_by_products(by_products)


def _ai_part(round_: settings.Settings, load: ai_round.Load | None) -> _AiPart | None:
    """The AI part according to `ai.connector`, loaded via `load`; without `load` (AI round off)
    none. No connector means "AI switched off". If the keys of the connector do not fit the
    config, only this byproduct fails."""
    if load is None:
        return None
    try:
        with_connector, connector = ai_round.settings_read(round_.start, load)
    except domain.RunImpossible as error:
        raise ValueError(str(error) or type(error).__name__) from error
    lock = ai_round.lock_file(round_.start.work_dir)
    return _AiPart(round=with_connector, ai=heartbeat.Ai(connector=connector, lock=lock))


def _ai_page_write(part: _AiPart) -> None:
    """The page "KI-Kontingent", only if the content changed. If it is missing (never written, or
    an overview without AI part removed it with its card), the tick writes home page
    and activity anew with the AI part, so that the card is there again too. If the run is just
    writing its web output, the page waits for the next tick instead of holding up the state."""
    if not web_output.LOCK.acquire(blocking=False):
        return
    try:
        round_, ai = part.round, part.ai
        tables = ai.connector.tables if ai.connector is not None else ()
        book = ledger.open_ledger(round_.start.log_folder, tables=tables)
        web = locations.compose(round_).memory / round_.value("dossier.web_folder")
        if (web / web_output.AI_PAGE).is_file():
            web_output.ai_page_write(round_, book=book, ai=ai)
        else:
            web_output.overview_write(round_, book=book, with_lists=False, ai=ai)
    finally:
        web_output.LOCK.release()


def _addon_paths(round_: settings.Settings) -> str:
    """The valid folders of `features.addon_paths` for the environment of a daemon, so its fresh
    process finds a module from there before it reads the config (`vbkb.addons`)."""
    folders, _ = module_directory.addon_folders(round_.value(module_directory.ADDON_PATHS))
    return os.pathsep.join(str(folder) for folder in folders)


def _launch(round_: settings.Settings, daemon: domain.Daemon) -> bool:
    """A daemon: not while its lock is held; otherwise "Start" into its log and start
    detached. An error costs only it."""
    try:
        _check(daemon)
        if daemon.lock is not None and locks.occupied(daemon.lock):
            return False
        log_file = _start_enter(round_, daemon)
        command = processes.start_command(daemon.module, extra_addon=daemon.extra_addon)
        environment = {
            log.LOG_FILE_VARIABLE: str(log_file),
            daemon_run.CONFIG_VARIABLE: str(round_.start.config),
            module_directory.PATHS_VARIABLE: _addon_paths(round_),
        }
        if daemon.lock is not None:
            environment[daemon_run.LOCK_VARIABLE] = str(daemon.lock)
        number = processes.detached(
            command, work_dir=processes.code_folder(), environment=environment
        )
    except Exception as error:
        _log.error(
            "Daemon %s (add-on %s) not started (%s)",
            daemon.name,
            daemon.addon,
            log.error_text(error),
        )
        return False
    _log.info("Daemon %s (add-on %s) started, process %s", daemon.name, daemon.addon, number)
    return True


def _check(daemon: domain.Daemon) -> None:
    if not _NAME.fullmatch(daemon.name):
        raise ValueError(f"daemon name is not lowercase letters, digits or _: {daemon.name!r}")
    if not daemon.module or not all(part.isidentifier() for part in daemon.module.split(".")):
        raise ValueError(f"not a module name: {daemon.module!r}")


def _log_file(round_: settings.Settings, daemon: domain.Daemon) -> Path:
    """The log of the daemon: `_<name>.log` in the log folder."""
    return round_.start.log_folder / f"_{daemon.name}.log"


def _start_enter(round_: settings.Settings, daemon: domain.Daemon) -> Path:
    """Appends the line "Start" (in the form of the daemon run) to the log of the daemon;
    beforehand the file is rotated if it is full. Returns its location."""
    archive = round_.value("machine.log_archive") or round_.start.log_folder
    file = log.LogFile(
        _log_file(round_, daemon),
        max_bytes=round_.value("machine.log_max_mb") * MB,
        archive=archive,
    )
    try:
        file.write(daemon_run.line(daemon_run.START))
    finally:
        file.close()
    return file.path


def _outage_notify(round_: settings.Settings, daemons: Iterable[domain.Daemon]) -> None:
    """Checks before the start whether daemons have dropped out (`daemon_run.outage`), and matches
    the one fault "Dienst eines Pakets läuft nicht" to it: open with one line per
    dropped-out daemon, otherwise over. An error costs only this check."""
    try:
        now = clock.now()
        limit = timedelta(minutes=round_.value("times.daemon_stuck_min"))
        lines = []
        for daemon in daemons:
            if not _NAME.fullmatch(daemon.name):
                continue
            outage = daemon_run.outage(daemon, _log_file(round_, daemon), now=now, limit=limit)
            if outage is not None:
                lines.append(_outage_text(outage))
        book = ledger.open_ledger(round_.start.log_folder)
        process = domain.Process.SERVICE
        trigger = domain.FaultTrigger.DAEMON
        if lines:
            faults.notify(book, process=process, trigger=trigger, text="\n".join(lines))
        else:
            faults.close(book, process=process, trigger=trigger)
    except Exception as error:
        _log.error("Daemon outage not checked (%s)", log.error_text(error))


def _outage_text(outage: daemon_run.Outage) -> str:
    names = {"addon": outage.daemon.addon, "daemon": outage.daemon.name}
    if outage.type is daemon_run.Type.STUCK and outage.since is not None:
        return wording.text("daemon.stuck", **names, time=wording.time_text(outage.since))
    return wording.text("daemon.crashed", **names)
