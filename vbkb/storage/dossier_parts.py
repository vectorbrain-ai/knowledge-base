"""The machine parts of a dossier under `_Parts\\`: state, header, snippets, parties, text
blocks.

Every writer holds the dossier lock `_Parts\\.lock` (short, re-enterable in the same
thread).
A change is computed under the lock against what currently lies on disk, and written
completely or not at all: if a file fails, or the page afterwards, all parts come back
byte for
byte. The state is written last.

Reading is three-valued: a part that is missing or not valid (broken, empty, not an
object,
old format) is "not there" (`None`); not readable (locked, location not checkable) is an
`OSError`. The state is a JSON object; its fields keep their order, new ones are added
at the end, unknown ones stay. What only humans write (`further`) is unknown to this
module.
"""

import contextlib
import copy
import dataclasses
import errno
import json
import os
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

from vbkb.base import files, locks
from vbkb.config import settings

PathLike = str | os.PathLike[str]

PARTS = "_Parts"
LOCK = ".lock"
STATE = "state.json"
INVENTORY = "inventory"
EDIT = "edit"
ERRORS = "errors"
HEADER = "header"
PARTIES = "parties_list"
# Field of the state: names of the parts that are still to be written anew (`dossier_refill`).
REWRITE = "rewrite"
RESERVED = frozenset({"state", HEADER, INVENTORY, "further", EDIT, "key", PARTIES})
PART_NAME = re.compile(r"[A-Za-z0-9_-]+")

_TEXT_BLOCK = {INVENTORY: "inventory.md", EDIT: "edit.md", ERRORS: "errors.md"}
# Parts that do not go as `<name>.json` via `parts` (own form or another owner).
_NONE_JSON_PART = RESERVED - {HEADER, PARTIES}

_REQUIRED = ("type", "num", "name", "folder_path")
_TEXT_LIST = frozenset(
    {
        "tags",
        "remarks",
        "refs",
        "facts_missing",
        "facts_uncertain",
        "facts_from_notes",
        "facts_not_adopt",
        REWRITE,
    }
)
_DAYS = frozenset({"still_not_incorporated", "incorporated_until", "excluded"})
_CHECK_TOTALS = frozenset({"parties_base", "facts_fingerprint"})
_CHECKSUM = re.compile(r"[0-9a-f]{64}")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
_MINUTE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Parts:
    """What was read of a dossier; `None` means "not there" in each case.

    `parts` holds the requested JSON parts (snippets, `header`, `parties_list`) by name.
    """

    state: dict[str, Any] | None
    parts: Mapping[str, dict[str, Any] | None]
    inventory: str | None
    edit: str | None
    errors: str | None


@_fixed
class Change:
    """What a change writes.

    `state`: fields of the state (`None` writes `null`). `remarks`: append at the end of
    `remarks`, each text only once. `parts`: JSON parts by name, `None` removes the part.
    `texts`: text blocks `INVENTORY`, `EDIT` and `ERRORS`, `None` removes the block.
    """

    state: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    remarks: tuple[str, ...] = ()
    parts: Mapping[str, Mapping[str, Any] | None] = dataclasses.field(default_factory=dict)
    texts: Mapping[str, str | None] = dataclasses.field(default_factory=dict)


# --- Locations and lock -----------------------------------------------------------------------


def parts_folder(dossier: PathLike) -> Path:
    """The folder `_Parts` of the dossier."""
    return Path(dossier) / PARTS


@contextlib.contextmanager
def lock(dossier: PathLike) -> Iterator[None]:
    """The dossier lock as a block; re-enterable in the same thread, others wait.

    The dossier itself must be there (`FileNotFoundError`); only `_Parts` is created.
    """
    if not os.path.isdir(files.long(dossier)):
        raise FileNotFoundError(errno.ENOENT, "Dossier missing", os.fspath(dossier))
    with locks.short(parts_folder(dossier) / LOCK):
        yield


# --- State ------------------------------------------------------------------------------------


def new_state(
    round_: settings.Settings,
    *,
    kind: str,
    num: str | None,
    name: str | None,
    folder_path: PathLike,
) -> dict[str, Any]:
    """State of a new dossier: header, tags, no documents, all AI fields empty.

    The tags are the company tag (if set) and then `dossier.tags`.
    """
    tag = round_.value("company.tag")
    tags = ([tag] if tag else []) + list(round_.value("dossier.tags"))
    return {
        "remarks": [],
        "type": kind,
        "num": num,
        "name": name,
        "folder_path": os.fspath(folder_path),
        "incorporated_until": None,
        "base": None,
        "parties_base": None,
        "still_not_incorporated": None,
        "count_documents": 0,
        "deep_scan_state": None,
        "tags": tags,
    }


def state_read(dossier: PathLike) -> dict[str, Any] | None:
    """The state of the dossier; `None` if it is missing or not valid (then there is no
    dossier)."""
    state = _json_read(parts_folder(dossier) / STATE)
    return state if state is not None and valid(state) else None


def state_create(dossier: PathLike, state: Mapping[str, Any]) -> bool:
    """Creates the state of a new dossier if no valid one is there; otherwise everything stays
    (`False`).

    An invalid state counts as not there (old format) and is replaced.
    """
    data = _json_bytes(dict(state))
    if not valid(json.loads(data)):
        raise ValueError(f"State is not valid: {dict(state)!r}")
    with lock(dossier):
        if state_read(dossier) is not None:
            return False
        files.write_bytes(parts_folder(dossier) / STATE, data)
        return True


def valid(state: Any) -> bool:
    """Whether a value is a valid state: object with header, every known field of its type."""
    if not isinstance(state, dict) or any(field not in state for field in _REQUIRED):
        return False
    if not isinstance(state["type"], str) or not state["type"]:
        return False
    return all(_field_valid(field, value) for field, value in state.items())


def is_filled(state: Mapping[str, Any] | None) -> bool:
    """Filled means: the basis is set, also as an empty list."""
    return state is not None and isinstance(state.get("base"), list)


def is_skeleton(state: Mapping[str, Any] | None) -> bool:
    """Skeleton means: the dossier is there but not yet filled."""
    return state is not None and not is_filled(state)


def _field_valid(field: str, value: Any) -> bool:
    if field in ("num", "name", "folder_path"):
        return value is None or isinstance(value, str)
    if field in _TEXT_LIST:
        return value is None or (isinstance(value, list) and all(isinstance(w, str) for w in value))
    if field == "base":
        return value is None or (
            isinstance(value, list)
            and all(isinstance(w, str) and _CHECKSUM.fullmatch(w) for w in value)
        )
    if field == "count_documents":
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0
    if field in _CHECK_TOTALS:
        return value is None or (isinstance(value, str) and bool(_CHECKSUM.fullmatch(value)))
    if field in _DAYS:
        return value is None or _shape_ok(value, _DAY, date.fromisoformat)
    if field == "deep_scan_state":
        return value is None or _shape_ok(value, _TIME, datetime.fromisoformat)
    if field == "change_until":
        return value is None or _shape_ok(value, _MINUTE, datetime.fromisoformat)
    return True


def _shape_ok(value: Any, shape: re.Pattern[str], read: Callable[[str], object]) -> bool:
    if not isinstance(value, str) or not shape.fullmatch(value):
        return False
    try:
        read(value)
    except ValueError:
        return False
    return True


# --- Read parts -------------------------------------------------------------------------------


def read(dossier: PathLike, names: Iterable[str] = ()) -> Parts:
    """State, the requested JSON parts and the text blocks of the dossier, without lock."""
    names = _name_check(names)
    folder = parts_folder(dossier)
    return Parts(
        state=state_read(dossier),
        parts={name: _json_read(folder / f"{name}.json") for name in names},
        inventory=_text_read(folder / _TEXT_BLOCK[INVENTORY]),
        edit=_text_read(folder / _TEXT_BLOCK[EDIT]),
        errors=_text_read(folder / _TEXT_BLOCK[ERRORS]),
    )


def errors_read(dossier: PathLike) -> str | None:
    """The line of `errors.md`; `None` if it is not there."""
    return _text_read(parts_folder(dossier) / _TEXT_BLOCK[ERRORS])


def errors_there(dossier: PathLike) -> bool:
    """Whether `errors.md` lies in the dossier, without reading anything."""
    return os.path.isfile(files.long(parts_folder(dossier) / _TEXT_BLOCK[ERRORS]))


def _json_read(path: Path) -> dict[str, Any] | None:
    data = files.read_bytes(path)
    if data is None:
        return None
    try:
        value = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _text_read(path: Path) -> str | None:
    data = files.read_bytes(path)
    if data is None:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _name_check(names: Iterable[str]) -> list[str]:
    result = []
    for name in names:
        if (
            not isinstance(name, str)
            or not PART_NAME.fullmatch(name)
            or name.lower() in _NONE_JSON_PART
        ):
            raise ValueError(f"not the name of a JSON part: {name!r}")
        if name not in result:
            result.append(name)
    return result


# --- change -----------------------------------------------------------------------------------


def change(
    dossier: PathLike,
    calculate: Callable[[Parts], Change | None],
    *,
    names: Iterable[str] = (),
    afterwards: Callable[[Parts], None] | None = None,
) -> Parts:
    """Changes the parts of the dossier in one go under the dossier lock.

    `calculate` gets the parts as they apply under the lock (state, the parts from `names`,
    text blocks) and returns the change (`None`: nothing). Only what changes is written,
    the state last. `afterwards` still runs under the lock with the new parts (e.g.
    building the page); if writing or `afterwards` fails, all files come back as they were
    before. A change that would result in an invalid state or an invalid part is
    `ValueError` before anything is written. Result: the parts afterwards.
    """
    names = _name_check(names)
    with lock(dossier):
        old = read(dossier, names)
        change = calculate(old)
        if change is None:
            return old
        plan = _plan(dossier, old, change)
        beforehand = {path: files.read_bytes(path) for path, _ in plan}
        written: list[Path] = []
        finished = False
        try:
            for path, data in plan:
                if data == beforehand[path]:
                    continue
                written.append(path)
                _store(path, data)
            new = read(dossier, [*names, *(n for n in change.parts if n not in names)])
            if afterwards is not None:
                afterwards(new)
            finished = True
        finally:
            if not finished:
                for path in reversed(written):
                    _store(path, beforehand[path])
        return new


def _plan(dossier: PathLike, old: Parts, change: Change) -> list[tuple[Path, bytes | None]]:
    """New contents per file, checked; the state last."""
    folder = parts_folder(dossier)
    plan: list[tuple[Path, bytes | None]] = []
    for name in sorted(_name_check(change.parts)):
        value = change.parts[name]
        if value is not None and not isinstance(value, Mapping):
            raise ValueError(f"Part {name} is not an object: {value!r}")
        plan.append((folder / f"{name}.json", None if value is None else _json_bytes(dict(value))))
    for name, text in change.texts.items():
        if name not in _TEXT_BLOCK:
            raise ValueError(f"not a text block of the dossier: {name!r}")
        if text is not None and not isinstance(text, str):
            raise ValueError(f"Text block {name} is not a text: {text!r}")
        data = None if text is None else text.encode("utf-8", "backslashreplace")
        plan.append((folder / _TEXT_BLOCK[name], data))
    if change.state or change.remarks:
        state = copy.deepcopy(old.state) if old.state is not None else {}
        for field, value in change.state.items():
            state[field] = copy.deepcopy(value)
        for remark in change.remarks:
            if state.get("remarks") is None:
                state["remarks"] = []
            if remark not in state["remarks"]:
                state["remarks"].append(remark)
        data = _json_bytes(state)
        if not valid(json.loads(data)):
            raise ValueError(f"State would not be valid: {state!r}")
        plan.append((folder / STATE, data))
    return plan


def _json_bytes(value: dict[str, Any]) -> bytes:
    """The same form as `files.write_json`: indent 2, umlauts literal, line ending."""
    try:
        text = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    except TypeError as error:
        raise ValueError(f"not JSON: {error}") from error
    return (text + "\n").encode("utf-8", "backslashreplace")


def _store(path: Path, data: bytes | None) -> None:
    if data is None:
        with contextlib.suppress(FileNotFoundError):
            os.remove(files.long(path))
    else:
        files.write_bytes(path, data)
