"""State of a channel of the questions from the road: read pointer, deadline per message,
remembered answer, remember list of the unknown.

- **Read pointer:** the add-on table `<channel>_read_pointer` (columns `mark`, `time`); the
  youngest row counts, "create anew" means a new row. No row or one without a mark: no read
  pointer — the watcher then aborts instead of answering the whole inbox. An empty mark is
  never stored (otherwise the channel could not start).
- **Deadline per message:** from the attempts of the add-on type `<channel>_message` (field
  `mark`, without dossier) via the counting rule — start of the first failed attempt of this
  mark since its last successful one. None: no deadline ("no blockade"; better try once too
  often). It has expired when more than the configured minutes have passed since.
- **Remembered answer:** `answer_<channel>.json` in the state folder, `{"mark", "answer",
  "reason"?, "files"?}`, written atomically before sending, deleted after sending. `files`
  are the already checked originals that go out with it (full paths). It counts only for its
  mark; a broken one counts as none (then the next run asks the AI once more).
- **Selection:** `selection_<channel>.json`, per identifier the numbered list of several
  hits and when it was sent, `{"<identifier>": {"time", "files": [full path …]}}`. It counts
  for the configured minutes; a new list of the same identifier replaces the old one. Missing
  or broken means none.
- **Remember list:** `unknown_<channel>.json`, `[{identifier, name, last, count}]`, one entry
  per identifier, newest first, at most `REMEMBER_AT_MOST`, never an empty identifier and
  never a text. It is only a help: missing or broken means empty, the next remembering starts
  it anew.

The state folder is `<log folder>\\questions\\`; the files carry the channel in the name. The
channel add-on registers the add-on type and table (`message_type`, `read_pointer_table`
give their form); `state` receives them as arguments. Nothing is written to the system log here.
"""

import dataclasses
import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files
from vbkb.rules import tally_rule
from vbkb.storage import ledger

FOLDER = "questions"
MARK = "mark"
TIME = "time"
MESSAGE = "_message"
READ_POINTER = "_read_pointer"
ANSWER_FILE = "answer_{channel}.json"
REMEMBER_FILE = "unknown_{channel}.json"
SELECTION_FILE = "selection_{channel}.json"
REMEMBER_AT_MOST = 50

_CHANNEL = re.compile(r"[a-z][a-z0-9_]*\Z")
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


def _channel(channel: str) -> str:
    """A channel name as it appears in table and file names; anything else is a programming
    error."""
    if not _CHANNEL.match(channel):
        raise ValueError(f"invalid channel name: {channel!r}")
    return channel


def _mark(mark: str) -> str:
    if not mark.strip():
        raise ValueError("empty mark")
    return mark


# --- Registration -----------------------------------------------------------------------------


def message_type(channel: str) -> domain.AddonType:
    """The add-on type `<channel>_message`: one attempt per handling of a message, field `mark`,
    without dossier. The channel add-on names it in `ADDON_TYPES`."""
    return domain.AddonType(name=_channel(channel) + MESSAGE, addon=channel, fields=(MARK,))


def read_pointer_table(channel: str) -> domain.AddonTable:
    """The add-on table `<channel>_read_pointer` (columns `mark`, `time`). The channel add-on
    names it in `TABLES`."""
    return domain.AddonTable(
        name=_channel(channel) + READ_POINTER, addon=channel, columns=(MARK, TIME)
    )


def message_free_folder(mark: str) -> domain.AttemptAddon:
    """The unit of an attempt of the add-on type `<channel>_message`."""
    return domain.AttemptAddon(values=((MARK, _mark(mark)),))


# --- Read pointer -----------------------------------------------------------------------------


@_fixed
class ReadPointer:
    """Mark of the last settled message and its time (as the channel delivers it; empty if it
    knows none)."""

    mark: str
    time: str = ""


def read_pointer(book: ledger.Ledger, table: domain.AddonTable) -> ReadPointer | None:
    """The valid read pointer: the youngest row of the table; `None` if there is none or it
    carries no mark."""
    line = ledger.last_addon_line(book, table)
    if line is None:
        return None
    values = dict(line.values)
    mark = values.get(MARK) or ""
    if not mark.strip():
        return None
    return ReadPointer(mark=mark, time=values.get(TIME) or "")


def read_pointer_set(
    book: ledger.Ledger, table: domain.AddonTable, mark: str, time_text: str = ""
) -> ReadPointer:
    """Makes `mark` the valid read pointer (new row). An empty mark is `ValueError`; the
    previous read pointer then stays untouched."""
    _mark(mark)
    ledger.addon_line_enter(book, table, {MARK: mark, TIME: time_text})
    return ReadPointer(mark=mark, time=time_text)


# --- Deadline ---------------------------------------------------------------------------------


def deadline_begin(
    book: ledger.Ledger, kind: domain.AddonType, mark: str, *, run: str | None = None
) -> datetime | None:
    """Since when the message `mark` is stuck: start of its first failed attempt since the last
    successful one; `None` if it is not stuck. `run`: the own run, whose open attempts are
    still running."""
    return tally_rule.first_one_fail(
        kind=kind,
        dossier_id=None,
        unit=message_free_folder(mark),
        attempts=ledger.attempts(book, types=[kind]),
        run=run,
    )


def deadline_expire(
    book: ledger.Ledger,
    kind: domain.AddonType,
    mark: str,
    minutes: float,
    *,
    run: str | None = None,
) -> bool:
    """Has the message `mark` been stuck for longer than `minutes`
    (`questions.deadline_ai_min`, `questions.deadline_drive_min` or
    `questions.deadline_blockade_min`, whichever applies to the failure)? If it is not stuck,
    nothing has expired."""
    begin = deadline_begin(book, kind, mark, run=run)
    return begin is not None and clock.now() - begin > timedelta(minutes=minutes)


# --- State folder -----------------------------------------------------------------------------


def folder(log_folder: Path) -> Path:
    """The state folder in the log folder; it is created only when writing."""
    return Path(log_folder) / FOLDER


def _file(log_folder: Path, pattern: str, channel: str) -> Path:
    return folder(log_folder) / pattern.format(channel=_channel(channel))


def _read(file: Path) -> Any | None:
    """The JSON value of the file; `None` if it is missing or broken (no JSON, not UTF-8).
    A locked or unreachable file remains an error."""
    try:
        return files.read_json(file)
    except files.Unreadable:
        if file.is_file():
            return None
        raise


def _write(file: Path, value: Any) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    files.write_json(file, value)


# --- Remembered answer ------------------------------------------------------------------------


@_fixed
class RememberAnswer:
    """The finished answer (or the fixed hint) for the message `mark`; for a hint, `reason` names
    the occasion (such as `timeout`), otherwise empty; `files` the checked originals that go
    out with it (full paths)."""

    mark: str
    answer: str
    reason: str = ""
    files: tuple[str, ...] = ()


def answer_remember(
    log_folder: Path,
    channel: str,
    mark: str,
    answer: str,
    *,
    reason: str = "",
    files: Sequence[str] = (),
) -> RememberAnswer:
    """Remembers the answer before sending, atomically; a remembered one for another mark is
    thereby replaced. An empty mark is `ValueError`."""
    files = tuple(str(file) for file in files)
    remember = RememberAnswer(mark=_mark(mark), answer=answer, reason=reason, files=files)
    value: dict[str, Any] = {"mark": mark, "answer": answer}
    if reason:
        value["reason"] = reason
    if files:
        value["files"] = list(files)
    _write(_file(log_folder, ANSWER_FILE, channel), value)
    return remember


def _texts(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(t, str) and t for t in value)


def remember_answer(log_folder: Path, channel: str, mark: str) -> RememberAnswer | None:
    """The remembered answer for exactly this mark; otherwise, and if the file is missing or
    broken, `None`."""
    value = _read(_file(log_folder, ANSWER_FILE, channel))
    if not isinstance(value, dict) or not {"mark", "answer"} <= set(value) <= {
        "mark",
        "answer",
        "reason",
        "files",
    }:
        return None
    reason = value.get("reason", "")
    if not all(isinstance(w, str) for w in (value["mark"], value["answer"], reason)):
        return None
    files = value.get("files", [])
    if not _texts(files):
        return None
    if value["mark"] != mark:
        return None
    return RememberAnswer(mark=mark, answer=value["answer"], reason=reason, files=tuple(files))


def answer_forget(log_folder: Path, channel: str) -> None:
    """Deletes the remembered answer after sending (or when the message is given up)."""
    _file(log_folder, ANSWER_FILE, channel).unlink(missing_ok=True)


# --- Remember list ----------------------------------------------------------------------------


@_fixed
class Unknown:
    """A sender who is not on the list: identifier, name (such as the @username, empty if none
    came), when last seen (time fact) and how often."""

    identifier: str
    name: str
    last: str
    count: int


def _unknown(entry: object) -> Unknown | None:
    """An entry of the remember list, `None` if the shape is wrong."""
    if not isinstance(entry, dict) or set(entry) != {"identifier", "name", "last", "count"}:
        return None
    identifier, name, last, count = (
        entry["identifier"],
        entry["name"],
        entry["last"],
        entry["count"],
    )
    if not (isinstance(identifier, str) and identifier.strip() and isinstance(name, str)):
        return None
    if not isinstance(last, str) or type(count) is not int or count < 1:
        return None
    try:
        clock.time_fact_read(last)
    except ValueError:
        return None
    return Unknown(identifier=identifier, name=name, last=last, count=count)


def unknown(log_folder: Path, channel: str) -> list[Unknown]:
    """The remember list, newest first; missing or broken (even one wrong entry) means empty."""
    value = _read(_file(log_folder, REMEMBER_FILE, channel))
    if not isinstance(value, list):
        return []
    items = [_unknown(entry) for entry in value]
    if any(entry is None for entry in items):
        return []
    return items


def _remember_write(log_folder: Path, channel: str, items: list[Unknown]) -> None:
    _write(
        _file(log_folder, REMEMBER_FILE, channel),
        [dataclasses.asdict(entry) for entry in items[:REMEMBER_AT_MOST]],
    )


def unknown_remember(log_folder: Path, channel: str, identifier: str, name: str = "") -> None:
    """Remembers the sender of a text message who is not on the list — only identifier and name,
    never the text. Whoever is already on it is counted up, gets the new time and moves to the
    front; their name stays if none comes. An empty identifier is never remembered."""
    identifier = identifier.strip()
    if not identifier:
        return
    items = unknown(log_folder, channel)
    old = next((entry for entry in items if entry.identifier == identifier), None)
    new = Unknown(
        identifier=identifier,
        name=name.strip() or (old.name if old else ""),
        last=clock.time_fact(clock.now()),
        count=(old.count if old else 0) + 1,
    )
    _remember_write(
        log_folder, channel, [new, *(entry for entry in items if entry.identifier != identifier)]
    )


def unknown_forget(log_folder: Path, channel: str, identifier: str) -> bool:
    """Removes exactly this identifier from the remember list (when enabling it); `False` if it
    was not on it — then the file stays untouched."""
    identifier = identifier.strip()
    items = unknown(log_folder, channel)
    remainder = [entry for entry in items if entry.identifier != identifier]
    if len(remainder) == len(items):
        return False
    _remember_write(log_folder, channel, remainder)
    return True


# --- Selection of several hits ----------------------------------------------------------------


def _selection(log_folder: Path, channel: str) -> dict[str, dict[str, Any]]:
    """All remembered lists of the channel; missing or broken (even a wrong entry): none."""
    value = _read(_file(log_folder, SELECTION_FILE, channel))
    if not isinstance(value, dict):
        return {}
    for entry in value.values():
        if not isinstance(entry, dict) or set(entry) != {"time", "files"}:
            return {}
        if not isinstance(entry["time"], str) or not _texts(entry["files"]):
            return {}
        try:
            clock.time_fact_read(entry["time"])
        except ValueError:
            return {}
    return value


def selection_remember(
    log_folder: Path, channel: str, identifier: str, files: Sequence[str]
) -> None:
    """Remembers the numbered list of several hits for this identifier (replaces its previous one),
    atomically, with the time of remembering. An empty identifier or list is `ValueError`."""
    identifier = identifier.strip()
    files = [str(file) for file in files]
    if not identifier or not files:
        raise ValueError("selection without identifier or without files")
    all_ = _selection(log_folder, channel)
    all_[identifier] = {"time": clock.time_fact(clock.now()), "files": files}
    _write(_file(log_folder, SELECTION_FILE, channel), all_)


def selection(
    log_folder: Path, channel: str, identifier: str, minutes: float
) -> tuple[str, ...] | None:
    """The remembered list of this identifier if it was remembered at most `minutes` minutes ago;
    otherwise, and if there is none, `None`."""
    entry = _selection(log_folder, channel).get(identifier.strip())
    if entry is None:
        return None
    if clock.now() - clock.time_fact_read(entry["time"]) > timedelta(minutes=minutes):
        return None
    return tuple(entry["files"])
