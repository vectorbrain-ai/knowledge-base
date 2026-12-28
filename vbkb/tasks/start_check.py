"""Start check: whether what a round needs is reachable before it reads anything.

Checked in this order:

1. Company memory: reachable and writable (write probe);
2. Work folder: writable (write probe); if it itself is missing, it is created, because it may
   be deleted at any time — if the location above it is missing, it is not reachable;
3. Log folder: reachable; it is never created, because it must not be lost;
4. Ledger: readable (only if the log folder is there);
5. on request every volume of the file store, once per path, even if it serves several sources:
   reachable and with content (see `volume_lines`).

The result is error lines for humans (`<What>: nicht erreichbar (<path>) — <text of the system>`)
in the configured language, empty means passed. The check writes neither to the ledger nor
to the log: what a failed check means (fault, abort of the manual run, ending silently) is
decided by the caller.

The write probe is a file with a random name at the top of the location, removed again at once.
If creating, writing or removing fails, the location is not writable. Otherwise the check
reads and writes no file; a broken ledger stays unchanged.
"""

import os
import secrets
import stat
from collections.abc import Iterable
from pathlib import Path

from vbkb import domain
from vbkb.base import files, log
from vbkb.config import locations
from vbkb.render import wording
from vbkb.rules import name_rule
from vbkb.storage import file_store, ledger

# The parts of the error lines (place, state, "kein Ordner") are display and come from the
# catalog (`start_check.*`); only the inserted text of the system stays as it is.
TEST_PREFIX = "_vbkb_write_test_"
TEST_CONTENT = b"Schreibprobe der Startpruefung\n"


class Failed(domain.RunImpossible):
    """The start check has failed; `lines` are its error lines in a fixed order.

    The text of the exception is an error text (prefix in English); it is displayed via
    `run.impossible_text`."""

    def __init__(self, lines: Iterable[str]) -> None:
        self.lines = tuple(lines)
        super().__init__("Start check failed: " + "; ".join(self.lines))


def check(location: locations.Locations, *, volumes: bool = True) -> tuple[str, ...]:
    """Checks the locations of the round; empty means passed.

    `volumes=False` is the check of the AI: it never reads originals, missing volumes do not
    stop it.
    """
    lines: list[str] = []
    memory = wording.text("start_check.memory")
    reason = _none_folder(location.memory)
    if reason is not None:
        lines.append(_line(memory, _NOT_REACHABLE, location.memory, reason))
    else:
        _writable(memory, location.memory, lines)
    work_dir = wording.text("start_check.work_dir")
    reason = _work_dir_present(location.work_dir)
    if reason is not None:
        lines.append(_line(work_dir, _NOT_REACHABLE, location.work_dir, reason))
    else:
        _writable(work_dir, location.work_dir, lines)
    reason = _none_folder(location.log_folder)
    if reason is not None:
        log_folder = wording.text("start_check.log_folder")
        lines.append(_line(log_folder, _NOT_REACHABLE, location.log_folder, reason))
    else:
        try:
            ledger.open_ledger(location.log_folder)
        except ledger.NotReadable as error:
            # Place as for the log folder, so that `affected` assigns it to the ledger; the path
            # is already in the error text.
            log_folder = wording.text("start_check.log_folder")
            condition = wording.text("start_check.ledger_unreadable")
            lines.append(f"{log_folder}: {condition} — {log.error_text(error)}")
    if volumes:
        lines += volume_lines(location)
    return tuple(lines)


def require(location: locations.Locations, *, volumes: bool = True) -> None:
    """Like `check`, but a failed check makes the run impossible (`Failed`)."""
    lines = check(location, volumes=volumes)
    if lines:
        raise Failed(lines)


# --- Single locations ------------------------------------------------------------------------


_NOT_REACHABLE = "start_check.not_reachable"
_NOT_WRITABLE = "start_check.not_writable"


def _line(what: str, condition_key: str, path: Path, reason: str) -> str:
    return f"{what}: {wording.text(condition_key)} ({path}) — {reason}"


def _none_folder(path: Path) -> str | None:
    """Why `path` is not a reachable folder; `None` if it is one."""
    try:
        facts = os.stat(files.long(path))
    except OSError as error:
        return log.error_text(error)
    return None if stat.S_ISDIR(facts.st_mode) else wording.text("start_check.none_folder")


def _work_dir_present(path: Path) -> str | None:
    """Creates a missing work folder (only it, not the location above); otherwise like
    `_none_folder`."""
    reason = _none_folder(path)
    if reason is None or os.path.lexists(files.long(path)):
        return reason
    try:
        os.mkdir(files.long(path))
    except FileExistsError:
        pass
    except OSError as error:
        return log.error_text(error)
    return _none_folder(path)


def _writable(what: str, folder: Path, lines: list[str]) -> None:
    reason = _write_test(folder)
    if reason is not None:
        lines.append(_line(what, _NOT_WRITABLE, folder, reason))


def _write_test(folder: Path) -> str | None:
    """Creates a probe file at the top of `folder` and removes it; `None` means succeeded.

    Exclusive with a random name, without a second attempt: a leftover of an earlier probe never
    disturbs, and a refused file is at once "not writable" (`tempfile.mkstemp` would take it on
    Windows for an occupied name and keep trying endlessly).
    """
    name = os.path.join(files.long(folder), f"{TEST_PREFIX}{os.getpid()}_{secrets.token_hex(6)}")
    try:
        handle = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))
    except OSError as error:
        return log.error_text(error)
    reason = None
    try:
        os.write(handle, TEST_CONTENT)
    except OSError as error:
        reason = log.error_text(error)
    finally:
        os.close(handle)
    try:
        os.remove(name)
    except OSError as error:
        reason = reason or log.error_text(error)
    return reason


def volume_lines(location: locations.Locations) -> list[str]:
    """One line per volume path, named after the type of the first entry. A volume without
    content counts as not mounted: an open one may hold just loose files, one with cases needs
    subfolders, also if the same path is an open one too."""
    lines: list[str] = []
    seen: set[str] = set()
    with_cases = {
        _key(volume.path)
        for source in location.sources
        if source.dossier_folder is not None
        for volume in source.volumes
    }
    for source in location.sources:
        for volume in source.volumes:
            key = _key(volume.path)
            if key in seen:
                continue
            seen.add(key)
            try:
                reason = _without_content(volume.path, cases=key in with_cases)
            except domain.Environment as error:
                cause = error.__cause__ if error.__cause__ is not None else error
                reason = log.error_text(cause)
            if reason is not None:
                what = wording.text("start_check.volume", type=volume.type)
                lines.append(_line(what, _NOT_REACHABLE, volume.path, reason))
    return lines


def _key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def _without_content(path: Path, *, cases: bool) -> str | None:
    """Why the volume counts as not mounted; `None` if it has content. Not readable:
    `Environment`."""
    if file_store.subfolder(path):
        return None
    if cases:
        return wording.text("start_check.volume_without_folders")
    if file_store.loose_files(path, ignore=name_rule.NOT_COUNTED):
        return None
    return wording.text("start_check.volume_empty")
