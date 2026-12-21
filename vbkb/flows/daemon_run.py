"""Run of an add-on daemon: the core helper for the daemon process and how the tick recognizes that
a daemon has dropped out ("like Apache and systemd").

**Core helper** (`execute`): The daemon that the tick starts as a process of its own runs its
work through it. It holds the daemon's lock as long as the work runs and writes "Ende" into
its log at the end — also after an error that aborts the work (the error is in the log before
it). Only a crash of the process leaves "Ende" missing. The tick tells it log file and lock via
the environment (`VBKB_LOG_FILE`, `VBKB_DAEMON_LOCK`), and tells the daemon the location of its
config (`VBKB_DAEMON_CONFIG`, read via `config`). If another run already holds the lock, it
does nothing and only writes "Ende".

**Outage** (`outage`): The lock is an operating system lock and falls with the process. If it
is held longer than the limit (since the time in the lock file), the daemon is **stuck**. If it
is free but the log last has "Start" without a following "Ende", it has **crashed**; if the next
run is already running (lock held, under the limit), the crash of the previous one still counts
until a run finishes with "Ende". The "Start" lines since the last "Ende" count as a crash only
once the first of them is older than `CRASH_GRACE`: the tick writes "Start" before the process
runs, and the process takes the lock only after starting the interpreter and its imports. Only
the lines "Start" and "Ende" that this helper forms (`line`) are counted, in the current log, with
the time of their line; without a lock nothing can be recognized. There is no monitoring process
or restart: the next tick starts anyway.
"""

import dataclasses
import enum
import logging
import os
import re
import traceback
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from vbkb import domain
from vbkb.base import clock, files, locks, log

START = "Start"
END = "End"
LOCK_VARIABLE = "VBKB_DAEMON_LOCK"
CONFIG_VARIABLE = "VBKB_DAEMON_CONFIG"

# A run whose "Start" line is younger than this has not crashed yet, it may still be starting
# (cold start of Python with a virus scanner). Five minutes: the former interval of the
# daemons, far above a normal start of seconds. Measured by the wall clock in local time: a
# sleep right after the start, or the clock put forward, can still give a false crash that the
# next tick closes again.
CRASH_GRACE = timedelta(seconds=300)

_log = log.logger(__name__)
_STAMP = "%Y-%m-%d %H:%M:%S,%f"
_MARK = re.compile(
    r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3}) INFO " + re.escape(__name__) + f": ({START}|{END})"
)


class Type(enum.StrEnum):
    """How a daemon dropped out."""

    CRASHED = "crashed"
    STUCK = "stuck"


@dataclasses.dataclass(frozen=True, kw_only=True)
class Outage:
    """A daemon that dropped out; when stuck, with the time since which it holds the lock."""

    daemon: domain.Daemon
    type: Type
    since: datetime | None = None


# --- Lines in the daemon's log ----------------------------------------------------------------


def line(text: str, level: str = "INFO") -> str:
    """A line in the daemon's log in the fixed form, with this helper as origin."""
    now = clock.now()
    stamp = f"{now:%Y-%m-%d %H:%M:%S},{now.microsecond // 1000:03d}"
    return f"{stamp} {level} {__name__}: {text}\n"


def _enter(log_file: Path | None, text: str, level: str = "INFO") -> None:
    """Appends the line to the daemon's log file; without a log file it goes to the log of the
    process. The file is rotated by the tick, not here."""
    if log_file is None:
        _log.log(logging.getLevelName(level), "%s", text)
        return
    file = log.LogFile(log_file)
    try:
        file.write(line(text, level))
    finally:
        file.close()


# --- Core helper for the daemon process -------------------------------------------------------


def execute(tasks: Callable[[], object]) -> int:
    """Runs the work of a daemon under its lock and writes "Ende" at the end; returns the return
    value of the process (0, 1 after an error of the work)."""
    log_file = _path(os.environ.get("VBKB_LOG_FILE"))
    path = _path(os.environ.get("VBKB_DAEMON_LOCK"))
    lock = locks.take(path) if path is not None else None
    try:
        if path is not None and lock is None:
            _enter(log_file, f"already running ({locks.holder(path) or 'unknown'})")
            return 0
        tasks()
        return 0
    except Exception as error:
        text = f"Work aborted ({type(error).__name__}: {log.error_text(error)})"
        history = "".join(traceback.format_exception(error)).rstrip("\n")
        _enter(log_file, f"{text}\n{history}", "ERROR")
        return 1
    finally:
        _enter(log_file, END)
        locks.release(lock)


def config() -> Path | None:
    """Location of the config with which the tick runs (it tells the daemon via the environment);
    none if the daemon was not started by the tick."""
    return _path(os.environ.get("VBKB_DAEMON_CONFIG"))


def _path(value: str | None) -> Path | None:
    return Path(value) if value else None


# --- Recognizing an outage (in the tick, before the start) ------------------------------------


def outage(
    daemon: domain.Daemon, log_file: Path, *, now: datetime, limit: timedelta
) -> Outage | None:
    """Whether the daemon is stuck (lock held longer than `limit`) or crashed (lock free, last run
    without "Ende"; with a run in progress: the previous one without "Ende"; in both cases only
    once the first "Start" since the last "Ende" is older than `CRASH_GRACE`); otherwise
    `None`."""
    if daemon.lock is None:
        return None
    open_ = _open_starts(_marks(log_file))
    overdue = bool(open_) and now - open_[0] > CRASH_GRACE
    if locks.occupied(daemon.lock):
        since = _held_since(daemon.lock)
        if since is not None and now - since > limit:
            return Outage(daemon=daemon, type=Type.STUCK, since=since)
        if len(open_) >= 2 and overdue:
            return Outage(daemon=daemon, type=Type.CRASHED)
        return None
    if overdue:
        return Outage(daemon=daemon, type=Type.CRASHED)
    return None


def _open_starts(marks: list[tuple[str, datetime]]) -> list[datetime]:
    """The times of the "Start" lines after the last "Ende", oldest first."""
    open_: list[datetime] = []
    for mark, time in marks:
        if mark == START:
            open_.append(time)
        else:
            open_.clear()
    return open_


def _marks(log_file: Path) -> list[tuple[str, datetime]]:
    """The lines "Start" and "Ende" of this helper in the log, in their order, each with the time
    of its line."""
    data = files.read_bytes(log_file)
    if data is None:
        return []
    marks = []
    for line_ in data.decode("utf-8", "replace").splitlines():
        hit = _MARK.fullmatch(line_)
        if hit is None:
            continue
        try:
            moment = datetime.strptime(hit.group(1), _STAMP)
        except ValueError:
            continue  # a damaged line (impossible date) must not stop the check of the others
        marks.append((hit.group(2), moment))
    return marks


def _held_since(path: Path) -> datetime | None:
    """Since when the lock is held, according to the lock file (`<process number> <time>`); `None`
    if it does not say."""
    parts = (locks.holder(path) or "").split()
    if len(parts) != 2:
        return None
    try:
        return clock.time_fact_read(parts[1])
    except ValueError:
        return None
