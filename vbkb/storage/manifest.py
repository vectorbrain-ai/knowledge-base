"""The case manifest `<work_dir>\\manifests\\<dossier ID>.jsonl`: read, write, the stock.

One manifest per case, written atomically by ingesting at the end of the case. It is valid or
not there: a manifest that does not exactly match the format (truncated, without header, one
field too many or too few, wrong kind of a value) counts as missing, and the case is read
anew. Not readable (locked, location not checkable), on the other hand, is an `OSError` and
never "not there".

JSONL, one object per line with the field `line`: first `header`, then `folder`, `file`,
`without_result`, `series`, `series_reject`, `duplicate`, at most once `occurrences`, last
`end` with the number of lines before it. Empty means `null`, never an empty text. The manifest
carries no text of the files (that is in the text cache) and no folder identifier (that is
only in the key of the dossier).

All manifests together are the stock. So that not every poll parses thousands of manifests
anew, the process remembers per manifest the result for file ID, modification time and size;
if one of them changes, it is read anew. The stock is thus always the same as freshly read.
"""

import copy
import dataclasses
import json
import keyword
import math
import os
import re
import threading
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import checksum, clock, files

MANIFEST_FOLDER = "manifests"
EXTENSION = ".jsonl"
DOSSIER_ID = re.compile(r"[0-9a-f]{12}")
CHECKSUM = re.compile(r"[0-9a-f]{64}")
# Path of a series or of a rejected candidate directly in the case folder (a path is never empty).
STEM_FOLDER = "."
RATING_FIELDS = ("core_document_terms", "archives", "read", "page_shape", "checksum")

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


# --- Data types ------------------------------------------------------------------------------


@_fixed
class Header:
    """First line: who the case is and how it was read.

    `dossier` is the folder name of the dossier, empty for a free folder; `folder_name` the path
    under the root of the type, `folder_path` the full path. `folder_time` is the time of the
    folder, read immediately before the file list. `rating` is the imprint of the rating (fields
    `RATING_FIELDS`), as the update rule forms it.
    """

    dossier_id: str
    dossier: str | None
    type: str
    number: str | None
    folder_name: str
    folder_path: Path
    folder_time: datetime
    was_read: datetime
    rating: dict[str, Any]


@_fixed
class Folder:
    """A subfolder of the case (path with `/`)."""

    rel_path: str
    phase_hint: str | None
    bulk_data_candidate: bool


@_fixed
class WithoutResult:
    """A file to be read again by the next sweep; the rest of the manifest holds. `checksum` is
    empty if even that could not be formed. `was_read`: it was read, only its full-text sheet or
    more of a text cut off at a page limit is pending; every other entry is "not readable". A
    container has one entry per content concerned, so it can have both kinds."""

    rel_path: str
    reason: str
    checksum: str | None = None
    was_read: bool = False


@_fixed
class Period:
    """First and last day of a series."""

    from_: date
    until: date


@_fixed
class Series:
    """A series of files of the same kind; its members each stand as a file with `series`."""

    rel_path: str
    count: int
    period: Period
    pattern: str
    extension: str
    example: tuple[str, ...]
    sample: tuple[str, ...]
    similar: float | None
    without_text: bool
    remark: str | None
    via_term: bool


@_fixed
class SeriesReject:
    """A candidate that did not become a series, with its similarity (for the calibration)."""

    rel_path: str
    pattern: str
    similar: float


@_fixed
class Duplicate:
    """A checksum that occurs under several paths."""

    checksum: str
    rel_paths: tuple[str, ...]


@_fixed
class Occurrence:
    """A place where a party could be (mail, postal code)."""

    rel_path: str
    name: str
    date: date | None
    anchor: tuple[str, ...]
    text: str
    count: int
    further_occurrence_locations: tuple[str, ...]


@_fixed
class MailHeader:
    """Sender, subject and date of a mail, from its fields."""

    rel_path: str
    sender: str | None
    subject: str | None
    date: datetime | None


@_fixed
class Occurrences:
    """Result of the search for parties; empty lists mean "searched, nothing found"."""

    occurrences: tuple[Occurrence, ...]
    mail_header_data: tuple[MailHeader, ...]


@_fixed
class Manifest:
    """A whole case manifest; `occurrences` is empty if no search was made."""

    header: Header
    folder: tuple[Folder, ...] = ()
    files: tuple[domain.ManifestEntry, ...] = ()
    without_result: tuple[WithoutResult, ...] = ()
    series_list: tuple[Series, ...] = ()
    series_reject: tuple[SeriesReject, ...] = ()
    duplicates: tuple[Duplicate, ...] = ()
    occurrences: Occurrences | None = None


@_fixed
class StockEntry:
    """A case in the stock: its header and the date of its newest file (empty without a file).

    `check_totals` are the checksums of the loose files (not of the archive contents); they belong
    to the manifest, not to the equality of two entries. So does `file_count`: the files on the
    server, without archive contents, with those without a result.
    """

    header: Header
    newest: datetime | None
    check_totals: frozenset[str] = dataclasses.field(default=frozenset(), compare=False, repr=False)
    file_count: int = dataclasses.field(default=0, compare=False)


# --- Shape of the lines ----------------------------------------------------------------------

# Kinds of values; `?` means: may be empty (`null`).
_TEXT, _TEXT_EMPTY, _TEXT_OR_NOTHING = "text", "text?", "text0"
_INTEGER, _COMMA, _COMMA_EMPTY, _YES_NO = "whole", "comma", "komma?", "yes_no"
_TIME, _TIME_EMPTY, _DAY, _DAY_EMPTY = "time", "zeit?", "day", "tag?"
_CHECKSUM, _CHECKSUM_EMPTY = "checksum", "checksum?"
_DOSSIER_ID, _PATH, _TEXTS, _RATING = "dossier_id", "path", "texts", "rating"
_MAY_EMPTY = frozenset({_TEXT_EMPTY, _COMMA_EMPTY, _TIME_EMPTY, _DAY_EMPTY, _CHECKSUM_EMPTY})

_SHAPE: dict[type, tuple[tuple[str, Any], ...]] = {
    Header: (
        ("dossier_id", _DOSSIER_ID),
        ("dossier", _TEXT_EMPTY),
        ("type", _TEXT),
        ("number", _TEXT_EMPTY),
        ("folder_name", _TEXT),
        ("folder_path", _PATH),
        ("folder_time", _TIME),
        ("was_read", _TIME),
        ("rating", _RATING),
    ),
    Folder: (("rel_path", _TEXT), ("phase_hint", _TEXT_EMPTY), ("bulk_data_candidate", _YES_NO)),
    domain.Attachment: (("name", _TEXT), ("checksum", _CHECKSUM)),
    domain.ManifestEntry: (
        ("rel_path", _TEXT),
        ("name", _TEXT),
        ("extension", _TEXT_OR_NOTHING),
        ("date", _TIME),
        ("size", _INTEGER),
        ("checksum", _CHECKSUM),
        ("kind", _TEXT),
        ("phase_hint", _TEXT_EMPTY),
        ("text_source", _TEXT_EMPTY),
        ("with_text", _YES_NO),
        ("truncated", _YES_NO),
        ("warning", _TEXT_EMPTY),
        ("remark", _TEXT_EMPTY),
        ("series", _TEXT_EMPTY),
        ("archive", _TEXT_EMPTY),
        ("subject", _TEXT_EMPTY),
        ("sender", _TEXT_EMPTY),
        ("date_mail", _TIME_EMPTY),
        ("attachments", ("list", domain.Attachment)),
    ),
    WithoutResult: (
        ("rel_path", _TEXT),
        ("reason", _TEXT),
        ("checksum", _CHECKSUM_EMPTY),
        ("was_read", _YES_NO),
    ),
    Period: (("from", _DAY), ("until", _DAY)),
    Series: (
        ("rel_path", _TEXT),
        ("count", _INTEGER),
        ("period", ("a", Period)),
        ("pattern", _TEXT),
        ("extension", _TEXT_OR_NOTHING),
        ("example", _TEXTS),
        ("sample", _TEXTS),
        ("similar", _COMMA_EMPTY),
        ("without_text", _YES_NO),
        ("remark", _TEXT_EMPTY),
        ("via_term", _YES_NO),
    ),
    SeriesReject: (("rel_path", _TEXT), ("pattern", _TEXT), ("similar", _COMMA)),
    Duplicate: (("checksum", _CHECKSUM), ("rel_paths", _TEXTS)),
    Occurrence: (
        ("rel_path", _TEXT),
        ("name", _TEXT),
        ("date", _DAY_EMPTY),
        ("anchor", _TEXTS),
        ("text", _TEXT),
        ("count", _INTEGER),
        ("further_occurrence_locations", _TEXTS),
    ),
    MailHeader: (
        ("rel_path", _TEXT),
        ("sender", _TEXT_EMPTY),
        ("subject", _TEXT_EMPTY),
        ("date", _TIME_EMPTY),
    ),
    Occurrences: (
        ("occurrences", ("list", Occurrence)),
        ("mail_header_data", ("list", MailHeader)),
    ),
}

# Line type -> data type; the lists of the manifest in the order in which they are written.
_LINES: dict[str, type] = {
    "header": Header,
    "folder": Folder,
    "file": domain.ManifestEntry,
    "without_result": WithoutResult,
    "series": Series,
    "series_reject": SeriesReject,
    "duplicate": Duplicate,
    "occurrences": Occurrences,
}
_LISTS = {
    "folder": "folder",
    "file": "files",
    "without_result": "without_result",
    "series": "series_list",
    "series_reject": "series_reject",
    "duplicate": "duplicates",
}


class _Invalid(Exception):
    """The content does not match the format; the manifest counts as not there."""


# --- Reading and writing ---------------------------------------------------------------------


def read(work_dir: Path, dossier_id: str) -> Manifest | None:
    """The manifest of a case; `None` if it is missing or invalid.

    If it is not readable (locked, location not checkable): `OSError`.
    """
    if not _is_dossier_id(dossier_id):
        raise ValueError(f"not a dossier ID: {dossier_id!r}")
    data = files.read_bytes(_path(Path(work_dir), dossier_id))
    if data is None:
        return None
    return _manifest_or_nothing(data, dossier_id)


def write(work_dir: Path, manifest: Manifest) -> None:
    """Writes the manifest atomically; an existing one is replaced completely.

    What would not come back exactly like this when reading (no valid dossier ID, empty name, time
    with a fraction, list instead of tuple …) is a `ValueError`, and nothing is written. The
    manifest creates the manifest folder, not the work folder (`FileNotFoundError`).
    """
    if not isinstance(manifest, Manifest) or not isinstance(manifest.header, Header):
        raise ValueError("not a manifest")
    dossier_id = manifest.header.dossier_id
    if not _is_dossier_id(dossier_id):
        raise ValueError(f"Manifest without a valid dossier ID: {dossier_id!r}")
    text = "".join(
        json.dumps(line, ensure_ascii=False, allow_nan=False, default=_not_json) + "\n"
        for line in _lines(manifest)
    )
    # Single surrogate characters (from Windows paths) go out as a JSON escape.
    data = text.encode("utf-8", "backslashreplace")
    try:
        back = _manifest_from(data, dossier_id)
    except _Invalid as error:
        raise ValueError(f"Manifest {dossier_id} would be invalid: {error}") from error
    if back != manifest:
        raise ValueError(f"Manifest {dossier_id} would not come back unchanged")
    folder = Path(work_dir) / MANIFEST_FOLDER
    if not os.path.isdir(files.long(folder)):
        os.mkdir(files.long(folder))
    files.write_bytes(_path(Path(work_dir), dossier_id), data)


def delete(work_dir: Path, dossier_id: str) -> bool:
    """Deletes the manifest of a case; `False` if there was none."""
    if not _is_dossier_id(dossier_id):
        raise ValueError(f"not a dossier ID: {dossier_id!r}")
    try:
        os.remove(files.long(_path(Path(work_dir), dossier_id)))
    except FileNotFoundError:
        return False
    return True


# --- What follows from a manifest -----------------------------------------------------------


def known_check_totals(manifest: Manifest) -> dict[tuple[str, datetime, int], str]:
    """Checksum per (path, date, size): if all three match, it is taken over."""
    return {(d.rel_path, d.date, d.size): d.checksum for d in manifest.files}


def loose_without_result(without_result: Iterable[WithoutResult]) -> set[str]:
    """The checksums of the loose files without a result this time, for `document_rule.tally`: they
    may have no line, but they lie in the case. An entry for a content names its container, which
    is a loose file too."""
    return {entry.checksum for entry in without_result if entry.checksum}


def occurrence_imprint(manifest: Manifest) -> str | None:
    """Checksum over the occurrences (not over mail headers and read time); without a search
    `None`."""
    if manifest.occurrences is None:
        return None
    items = [_object(Occurrence, f) for f in manifest.occurrences.occurrences]
    text = json.dumps(items, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return checksum.from_bytes(text.encode("utf-8", "backslashreplace"))


# --- Stock -----------------------------------------------------------------------------------

_Attribute = tuple[int, int, int]
_remember: dict[str, dict[str, tuple[_Attribute, StockEntry | None]]] = {}
_remember_lock = threading.Lock()


def stock(work_dir: Path) -> dict[str, StockEntry]:
    """All valid manifests as dossier ID → header and newest file, sorted by dossier ID.

    Without the manifest folder empty; if the work folder itself is missing or a manifest is not
    readable: `OSError`. Copies are handed out; whoever changes them changes nothing remembered.
    """
    work_dir = Path(work_dir)
    folder = work_dir / MANIFEST_FOLDER
    try:
        with os.scandir(files.long(folder)) as entries:
            names = sorted(e.name for e in entries)
    except FileNotFoundError:
        if os.path.isdir(files.long(work_dir)):
            return {}
        raise
    key = os.path.normcase(os.path.abspath(folder))
    with _remember_lock:
        old = dict(_remember.get(key, {}))
    new: dict[str, tuple[_Attribute, StockEntry | None]] = {}
    for name in names:
        dossier_id = name[: -len(EXTENSION)] if name.endswith(EXTENSION) else ""
        if not _is_dossier_id(dossier_id):
            continue
        was_read = _stock_read(folder / name, dossier_id, old.get(dossier_id))
        if was_read is not None:
            new[dossier_id] = was_read
    with _remember_lock:
        _remember[key] = new
    return {
        dossier_id: _copy(entry)
        for dossier_id, (_, entry) in sorted(new.items())
        if entry is not None
    }


def to_rel_path(stock: Mapping[str, StockEntry], kind: str, folder_name: str) -> str | None:
    """Dossier ID of the case with this type and this folder name; if there are several, the one
    read last, without a hit `None`."""
    hit = [
        entry.header
        for entry in stock.values()
        if entry.header.type == kind and entry.header.folder_name == folder_name
    ]
    if not hit:
        return None
    return max(hit, key=lambda header: (header.was_read, header.dossier_id)).dossier_id


def _stock_read(
    path: Path, dossier_id: str, remember: tuple[_Attribute, StockEntry | None] | None
) -> tuple[_Attribute, StockEntry | None] | None:
    """What is remembered as long as the file is the same; otherwise read anew. `None`: gone in the
    meantime."""
    try:
        state = os.stat(files.long(path))
    except FileNotFoundError:
        return None
    attribute = (state.st_ino, state.st_mtime_ns, state.st_size)
    if remember is not None and remember[0] == attribute:
        return remember
    data = files.read_bytes(path)
    if data is None:
        return None
    manifest = _manifest_or_nothing(data, dossier_id)
    if manifest is None:
        return attribute, None
    newest = max((d.date for d in manifest.files if d.archive is None), default=None)
    totals = frozenset(d.checksum for d in manifest.files if d.archive is None)
    # A file can have a line and still be without a result.
    on_server = {d.rel_path for d in manifest.files if d.archive is None}
    on_server.update(o.rel_path for o in manifest.without_result)
    return attribute, StockEntry(
        header=manifest.header, newest=newest, check_totals=totals, file_count=len(on_server)
    )


def _copy(entry: StockEntry) -> StockEntry:
    header = dataclasses.replace(entry.header, rating=copy.deepcopy(entry.header.rating))
    return dataclasses.replace(entry, header=header)


# --- Helpers: paths --------------------------------------------------------------------------


def _is_dossier_id(value: object) -> bool:
    return isinstance(value, str) and DOSSIER_ID.fullmatch(value) is not None


def _path(work_dir: Path, dossier_id: str) -> Path:
    return work_dir / MANIFEST_FOLDER / f"{dossier_id}{EXTENSION}"


# --- Helpers: data type -> lines -------------------------------------------------------------


def _lines(manifest: Manifest) -> list[dict[str, Any]]:
    lines = [_line("header", manifest.header)]
    for kind, field in _LISTS.items():
        for entry in _require(getattr(manifest, field), tuple):
            lines.append(_line(kind, entry))
    if manifest.occurrences is not None:
        lines.append(_line("occurrences", manifest.occurrences))
    lines.append({"line": "end", "lines": len(lines)})
    return lines


def _line(kind: str, value: object) -> dict[str, Any]:
    return {"line": kind, **_object(_LINES[kind], value)}


def _object(category: type, value: object) -> dict[str, Any]:
    _require(value, category)
    return {
        field: _toward(shape, getattr(value, _attribute(field)))
        for field, shape in _SHAPE[category]
    }


def _toward(shape: Any, value: Any) -> Any:
    """A value in its form in the file; whatever does not fit is checked by reading back."""
    if value is None:
        return None
    if isinstance(shape, tuple):
        kind, category = shape
        if kind == "list":
            return [_object(category, entry) for entry in _require(value, tuple)]
        return _object(category, value)
    if shape in (_TIME, _TIME_EMPTY):
        return clock.time_fact(_require(value, datetime))
    if shape in (_DAY, _DAY_EMPTY):
        return _require(value, date).isoformat()
    if shape == _PATH:
        return str(_require(value, Path))
    if shape == _TEXTS:
        return list(_require(value, tuple))
    return value


def _require(value: Any, kind: type) -> Any:
    if not isinstance(value, kind):
        raise ValueError(f"{kind.__name__} expected, not {type(value).__name__}: {value!r}")
    return value


def _not_json(value: object) -> object:
    raise ValueError(f"not a value for the manifest: {value!r}")


# --- Helpers: lines -> data type -------------------------------------------------------------


def _manifest_or_nothing(data: bytes, dossier_id: str) -> Manifest | None:
    try:
        return _manifest_from(data, dossier_id)
    except _Invalid:
        return None


def _manifest_from(data: bytes, dossier_id: str) -> Manifest:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise _Invalid("not UTF-8") from error
    if not text.endswith("\n"):
        raise _Invalid("no line ending at the end")
    try:
        lines = [json.loads(z, parse_constant=_none_figure) for z in text[:-1].split("\n")]
    except json.JSONDecodeError as error:
        raise _Invalid(f"not JSON ({error})") from error
    if len(lines) < 2:
        raise _Invalid("no head or end")
    end = lines[-1]
    if not isinstance(end, dict) or end != {"line": "end", "lines": len(lines) - 1}:
        raise _Invalid("End missing or names a different line count")
    if end["lines"].__class__ is not int:
        raise _Invalid("Line count is not an integer")
    header = _line_from(lines[0], "header")
    if header.dossier_id != dossier_id:
        raise _Invalid("Dossier ID in the header does not match the name")
    lists: dict[str, list[Any]] = {field: [] for field in _LISTS.values()}
    occurrences: list[Occurrences] = []
    for line in lines[1:-1]:
        kind = line.get("line") if isinstance(line, dict) else None
        if kind in _LISTS:
            lists[_LISTS[kind]].append(_line_from(line, kind))
        elif kind == "occurrences":
            occurrences.append(_line_from(line, kind))
        else:
            raise _Invalid(f"unknown line: {line!r}"[:200])
    if len(occurrences) > 1:
        raise _Invalid("occurrences more than once")
    return Manifest(
        header=header,
        occurrences=occurrences[0] if occurrences else None,
        **{field: tuple(entries) for field, entries in lists.items()},
    )


def _none_figure(value: str) -> object:
    raise _Invalid(f"not a number: {value}")


def _line_from(line: Any, kind: str) -> Any:
    if not isinstance(line, dict) or line.get("line") != kind:
        raise _Invalid(f"line {kind} expected")
    values = dict(line)
    del values["line"]
    return _object_from(_LINES[kind], values)


def _attribute(field: str) -> str:
    """A field that is a Python keyword (`from`) is called `from_` as an attribute."""
    return field + "_" if keyword.iskeyword(field) else field


def _object_from(category: type, value: Any) -> Any:
    shape = _SHAPE[category]
    if not isinstance(value, dict) or set(value) != {field for field, _ in shape}:
        raise _Invalid(f"{category.__name__}: fields do not match")
    return category(**{_attribute(field): _from_here(kind, value[field]) for field, kind in shape})


def _from_here(shape: Any, value: Any) -> Any:
    """A value from the file in its form; if it does not fit exactly: `_Invalid`."""
    if value is None and shape in _MAY_EMPTY:
        return None
    if isinstance(shape, tuple):
        kind, category = shape
        if kind == "list" and isinstance(value, list):
            return tuple(_object_from(category, entry) for entry in value)
        if kind == "a":
            return _object_from(category, value)
    elif shape in (_TEXT, _TEXT_EMPTY):
        if _is_text(value):
            return value
    elif shape == _TEXT_OR_NOTHING:
        if isinstance(value, str):
            return value
    elif shape == _INTEGER:
        if value.__class__ is int and value >= 0:
            return value
    elif shape in (_COMMA, _COMMA_EMPTY):
        if _is_figure(value):
            return float(value)
    elif shape == _YES_NO:
        if value.__class__ is bool:
            return value
    elif shape in (_TIME, _TIME_EMPTY):
        return _time_from(value)
    elif shape in (_DAY, _DAY_EMPTY):
        return _day_from(value)
    elif shape in (_CHECKSUM, _CHECKSUM_EMPTY):
        if isinstance(value, str) and CHECKSUM.fullmatch(value):
            return value
    elif shape == _DOSSIER_ID:
        if _is_dossier_id(value):
            return value
    elif shape == _PATH:
        if _is_text(value):
            return Path(value)
    elif shape == _TEXTS:
        if isinstance(value, list) and all(_is_text(t) for t in value):
            return tuple(value)
    elif shape == _RATING:
        return _rating_from(value)
    raise _Invalid(f"Value does not match type {shape}: {value!r}"[:200])


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and value != ""


def _is_figure(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def _time_from(value: Any) -> datetime:
    if isinstance(value, str):
        try:
            return clock.time_fact_read(value)
        except ValueError:
            pass
    raise _Invalid(f"not a time: {value!r}"[:200])


def _day_from(value: Any) -> date:
    if isinstance(value, str):
        try:
            day = date.fromisoformat(value)
        except ValueError:
            day = None
        if day is not None and day.isoformat() == value:
            return day
    raise _Invalid(f"not a day: {value!r}"[:200])


def _rating_from(value: Any) -> dict[str, Any]:
    """The imprint of the rating: exactly its fields, each in its kind."""
    if not isinstance(value, dict) or set(value) != set(RATING_FIELDS):
        raise _Invalid("Rating: fields do not match")
    term_core = value["core_document_terms"]
    read_lists = value["read"]
    valid = (
        isinstance(term_core, list)
        and all(isinstance(b, str) for b in term_core)
        and type(value["archives"]) is bool
        and isinstance(read_lists, dict)
        and all(
            isinstance(items, list) and all(isinstance(b, str) for b in items)
            for items in read_lists.values()
        )
        and isinstance(value["page_shape"], str)
        and CHECKSUM.fullmatch(value["page_shape"]) is not None
        and isinstance(value["checksum"], str)
        and CHECKSUM.fullmatch(value["checksum"]) is not None
    )
    if not valid:
        raise _Invalid("rating: a field has the wrong kind")
    return value
