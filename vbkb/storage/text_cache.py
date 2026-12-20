"""The text cache `<work_dir>\\texts\\`: text that was read, by checksum and depth.

One file per content and depth: `texts\\beginning\\<checksum>.json` (the truncated beginning
from ingesting) and `texts\\full\\<checksum>.json` (the whole text from the deep scan). The two
depths are kept apart; neither overwrites the other. There is no reader version and no
reading variant: whoever improves a reader deletes the affected entries by hand.

It holds **only text that was read**, never an error: an entry without `text_source` or with
`kind` "error" is not stored (`ValueError`). Text that was read but is empty is an entry.

An entry is valid or not there: if the file is missing or does not exactly match the format
(truncated, one field too many or too few, wrong kind of a value), it is read anew. Not
readable (locked, location not checkable), on the other hand, is an `OSError` and never "not
there".

Writing is atomic. If storing fails on the machine (target held, disk full), it costs only
this entry and thus a new reading, never the run: a warning in the log, then it goes on.
Threads of this process store one after another, because otherwise they would share the name
of the temporary file.
"""

import contextlib
import dataclasses
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files, log

FOLDER = "texts"
BEGINNING = "beginning"
FULL = "full"
DEPTHS = (BEGINNING, FULL)
EXTENSION = ".json"
CHECKSUM = re.compile(r"[0-9a-f]{64}")
NONE_READ_RESULT_KIND = "error"

_log = log.logger(__name__)
_store_lock = threading.Lock()

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


# --- Data types ------------------------------------------------------------------------------


@_fixed
class ArchiveContent:
    """A file in an archive: path in the archive (with `/`), size, date in the archive, checksum."""

    path: str
    size: int
    date: datetime
    checksum: str


@_fixed
class Entry:
    """Text that was read from a content, without the fields of the location (path, name, date,
    size).

    `text_source` says what was used for reading and is never empty. Mail fields only for mails,
    `content` only for archives and mails, `ocr_mode` only for the full text of a PDF.
    """

    kind: str
    text_source: str
    text: str
    truncated: bool
    warning: str | None = None
    subject: str | None = None
    sender: str | None = None
    date_mail: datetime | None = None
    attachments: tuple[domain.Attachment, ...] = ()
    content: tuple[ArchiveContent, ...] = ()
    ocr_mode: str | None = None


_FIELDS = tuple(field.name for field in dataclasses.fields(Entry))


class _Invalid(Exception):
    """The content does not match the format; the entry counts as not there."""


# --- Reading and storing ---------------------------------------------------------------------


def read(work_dir: Path, depth: str, checksum: str) -> Entry | None:
    """The entry for depth and checksum; `None` if it is missing or invalid.

    If it is not readable (locked, location not checkable): `OSError`.
    """
    data = files.read_bytes(_path(work_dir, depth, checksum))
    if data is None:
        return None
    try:
        return _entry_from(data, depth)
    except _Invalid:
        return None


def present(work_dir: Path, depth: str, checksum: str) -> bool:
    """Whether a file exists for depth and checksum, without opening it; whether it is valid is
    only told by `read`. If the location is not checkable: `OSError`."""
    try:
        os.stat(files.long(_path(work_dir, depth, checksum)))
    except FileNotFoundError:
        return False
    return True


def store(work_dir: Path, depth: str, checksum: str, entry: Entry) -> bool:
    """Stores the entry atomically; an existing one of the same depth is replaced completely.

    What would not come back exactly like this when reading (no text that was read, empty instead
    of missing text, time with a fraction, list instead of tuple, `ocr_mode` at the beginning …)
    is a `ValueError`, and nothing is written. If writing fails on the machine, a warning goes to
    the log and the result is `False`; the run goes on. The folder `texts\\` is created by the
    cache, the work folder is not.
    """
    target = _path(work_dir, depth, checksum)
    value = _object(entry)
    try:
        as_json = json.dumps(value, allow_nan=False, default=_not_json)
        back = _entry_from_value(json.loads(as_json), depth)
    except _Invalid as error:
        raise ValueError(f"entry {depth}/{checksum} would be invalid: {error}") from error
    if back != entry:
        raise ValueError(f"entry {depth}/{checksum} would not read back unchanged")
    try:
        with _store_lock:
            for folder in (Path(work_dir) / FOLDER, target.parent):
                if not os.path.isdir(files.long(folder)):
                    with contextlib.suppress(FileExistsError):
                        os.mkdir(files.long(folder))
            files.write_json(target, value)
    except OSError as error:
        _log.warning(
            "Text cache: entry %s/%s not stored (%s); will be read again next time",
            depth,
            checksum,
            log.error_text(error),
        )
        return False
    return True


# --- Helpers ---------------------------------------------------------------------------------


def _path(work_dir: Path, depth: str, checksum: str) -> Path:
    if depth not in DEPTHS:
        raise ValueError(f"not a text cache depth: {depth!r}")
    if not _is_checksum(checksum):
        raise ValueError(f"not a checksum: {checksum!r}")
    return Path(work_dir) / FOLDER / depth / f"{checksum}{EXTENSION}"


def _is_checksum(value: object) -> bool:
    return isinstance(value, str) and CHECKSUM.fullmatch(value) is not None


def _object(entry: Entry) -> dict[str, Any]:
    """The entry as a JSON object; whatever does not fit is found by reading it back."""
    if not isinstance(entry, Entry):
        raise ValueError(f"not a text cache entry: {entry!r}"[:200])
    value: dict[str, Any] = {field: getattr(entry, field) for field in _FIELDS}
    if isinstance(entry.date_mail, datetime):
        value["date_mail"] = clock.time_fact(entry.date_mail)
    value["attachments"] = [_attachment_toward(a) for a in _tuple(entry.attachments)]
    value["content"] = [_content_toward(i) for i in _tuple(entry.content)]
    return value


def _not_json(value: object) -> object:
    raise ValueError(f"not a value for the text cache: {value!r}"[:200])


def _tuple(value: Any) -> tuple[Any, ...]:
    if not isinstance(value, tuple):
        raise ValueError(f"tuple expected, not {type(value).__name__}: {value!r}"[:200])
    return value


def _attachment_toward(attachment: Any) -> dict[str, Any]:
    if not isinstance(attachment, domain.Attachment):
        raise ValueError(f"not an attachment: {attachment!r}"[:200])
    return {"name": attachment.name, "checksum": attachment.checksum}


def _content_toward(content: Any) -> dict[str, Any]:
    if not isinstance(content, ArchiveContent) or not isinstance(content.date, datetime):
        raise ValueError(f"not an archive content: {content!r}"[:200])
    return {
        "path": content.path,
        "size": content.size,
        "date": clock.time_fact(content.date),
        "checksum": content.checksum,
    }


def _entry_from(data: bytes, depth: str) -> Entry:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise _Invalid("not UTF-8") from error
    try:
        value = json.loads(text, parse_constant=_none_figure)
    except json.JSONDecodeError as error:
        raise _Invalid(f"not JSON ({error})") from error
    return _entry_from_value(value, depth)


def _none_figure(value: str) -> object:
    raise _Invalid(f"not a number: {value}")


def _entry_from_value(value: Any, depth: str) -> Entry:
    """An entry from the JSON value; if it does not exactly match the format: `_Invalid`."""
    if not isinstance(value, dict) or set(value) != set(_FIELDS):
        raise _Invalid("fields do not match")
    kind = _text(value["kind"])
    if kind == NONE_READ_RESULT_KIND:
        raise _Invalid("an error is not a read text")
    text = value["text"]
    if not isinstance(text, str):
        raise _Invalid("text is not a text")
    if type(value["truncated"]) is not bool:
        raise _Invalid("truncated is not yes/no")
    ocr_mode = _text_or_empty(value["ocr_mode"])
    if ocr_mode is not None and depth != FULL:
        raise _Invalid("ocr_mode only with the full text")
    date_mail = value["date_mail"]
    return Entry(
        kind=kind,
        text_source=_text(value["text_source"]),
        text=text,
        truncated=value["truncated"],
        warning=_text_or_empty(value["warning"]),
        subject=_text_or_empty(value["subject"]),
        sender=_text_or_empty(value["sender"]),
        date_mail=None if date_mail is None else _time(date_mail),
        attachments=tuple(_attachment_from(a) for a in _list(value["attachments"])),
        content=tuple(_content_from(i) for i in _list(value["content"])),
        ocr_mode=ocr_mode,
    )


def _attachment_from(value: Any) -> domain.Attachment:
    if not isinstance(value, dict) or set(value) != {"name", "checksum"}:
        raise _Invalid("attachment: fields do not match")
    return domain.Attachment(name=_text(value["name"]), checksum=_checksum(value["checksum"]))


def _content_from(value: Any) -> ArchiveContent:
    if not isinstance(value, dict) or set(value) != {"path", "size", "date", "checksum"}:
        raise _Invalid("archive content: fields do not match")
    size = value["size"]
    if type(size) is not int or size < 0:
        raise _Invalid(f"not a size: {size!r}"[:200])
    return ArchiveContent(
        path=_text(value["path"]),
        size=size,
        date=_time(value["date"]),
        checksum=_checksum(value["checksum"]),
    )


def _list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise _Invalid(f"not a list: {value!r}"[:200])
    return value


def _text(value: Any) -> str:
    """A text that is not empty (empty means `null`)."""
    if not isinstance(value, str) or value == "":
        raise _Invalid(f"not a text: {value!r}"[:200])
    return value


def _text_or_empty(value: Any) -> str | None:
    return None if value is None else _text(value)


def _checksum(value: Any) -> str:
    if not _is_checksum(value):
        raise _Invalid(f"not a checksum: {value!r}"[:200])
    return value


def _time(value: Any) -> datetime:
    if isinstance(value, str):
        try:
            return clock.time_fact_read(value)
        except ValueError:
            pass
    raise _Invalid(f"not a time value: {value!r}"[:200])
