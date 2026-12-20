"""The key of a dossier `_Parts\\key.json` and the directory of all keys.

The key connects the dossier in the memory with its folder on the server: dossier ID
(mandatory,
12 characters lowercase hex, assigned once, never changed), number (only for
searching), type,
path, folder name and folder identifier. Writing is done under the dossier lock,
atomically and
only if a field changes.

Unreadable is not empty: a broken key or one without a valid dossier ID is `Unreadable`,
never "missing" — otherwise the folder would get a new ID. Only when writing a known key
is a broken one replaced, with a warning.
"""

import dataclasses
import enum
import errno
import json
import logging
import os
import re
import secrets
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vbkb.base import files
from vbkb.config import locations
from vbkb.storage import dossier_parts

FILE = "key.json"
DOSSIER_ID = re.compile(r"[0-9a-f]{12}")
FIELDS = ("dossier_id", "number", "type", "path", "folder_name", "folder_identifier")

_log = logging.getLogger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Unreadable(files.Unreadable):
    """The key is there but broken or without a valid dossier ID."""


@_fixed
class Key:
    """Content of the key; empty means `None`."""

    dossier_id: str
    number: str | None
    type: str | None
    path: Path | None
    folder_name: str | None
    folder_identifier: str | None


@_fixed
class Discovery:
    """A dossier with a key: where it lies, under which type, what its folder is called."""

    key: Key
    dossier: Path
    type: str
    dossier_name: str


@_fixed
class Directory:
    """All keys of all dossiers.

    `dossiers`: dossier ID → first find (types in the order of the config, names sorted).
    `duplicate`: further dossiers with an already assigned ID (copied dossier), untouched.
    `unreadable`: dossiers whose key is there but not readable.
    """

    dossiers: Mapping[str, Discovery]
    duplicate: tuple[Discovery, ...]
    unreadable: tuple[Path, ...]


def new_dossier_id() -> str:
    """A new, random dossier ID of 12 characters lowercase hex."""
    return secrets.token_hex(6)


def file(dossier: Path) -> Path:
    """Location of the key of a dossier."""
    return dossier_parts.parts_folder(dossier) / FILE


# --- read and write ---------------------------------------------------------------------------


def read(dossier: Path) -> Key | None:
    """The key of the dossier; `None` if there is none.

    Broken or without a valid dossier ID: `Unreadable`. Not readable (locked, location not
    checkable):
    the `OSError` of reading.
    """
    location = file(dossier)
    data = files.read_bytes(location)
    if data is None:
        return None
    return _split(location, data)


def write(dossier: Path, key: Key) -> bool:
    """Writes the key if a field changes; `True` if it was written.

    A broken key is replaced with a warning. If the dossier already carries a readable
    key with another dossier ID, that is `ValueError`: a dossier ID never changes.
    """
    new = _as_json(key)
    location = file(dossier)
    with dossier_parts.lock(dossier):
        data = files.read_bytes(location)
        if data is not None:
            try:
                old = _split(location, data)
            except Unreadable as error:
                _log.warning("Key unreadable, will be rewritten: %s (%s)", location, error)
            else:
                if old.dossier_id != key.dossier_id:
                    raise ValueError(
                        f"Dossier {dossier} has dossier ID {old.dossier_id}, not {key.dossier_id}"
                    )
                if _raw(data) == new:
                    return False
        files.write_json(location, new)
        return True


def _split(location: Path, data: bytes) -> Key:
    try:
        value = _raw(data)
    except (UnicodeDecodeError, ValueError) as error:
        raise Unreadable(errno.EINVAL, f"Key is not JSON ({error})", os.fspath(location)) from error
    if not isinstance(value, dict):
        raise Unreadable(errno.EINVAL, "Key is not an object", os.fspath(location))
    dossier_id = value.get("dossier_id")
    if not isinstance(dossier_id, str) or not DOSSIER_ID.fullmatch(dossier_id):
        raise Unreadable(errno.EINVAL, "Key without a valid dossier ID", os.fspath(location))
    fields = {}
    for field in FIELDS[1:]:
        content = value.get(field)
        if content is not None and not isinstance(content, str):
            raise Unreadable(
                errno.EINVAL, f"Field {field} in the key is not a text", os.fspath(location)
            )
        fields[field] = content or None
    path = fields.pop("path")
    return Key(dossier_id=dossier_id, path=Path(path) if path else None, **fields)


def _raw(data: bytes) -> Any:
    return json.loads(data.decode("utf-8-sig"))


def _as_json(key: Key) -> dict[str, str | None]:
    """The fields in fixed order; checks that they would come back like that (`ValueError`)."""
    if not isinstance(key.dossier_id, str) or not DOSSIER_ID.fullmatch(key.dossier_id):
        raise ValueError(f"not a dossier ID: {key.dossier_id!r}")
    if key.path is not None and not isinstance(key.path, Path):
        raise ValueError(f"path is not a path: {key.path!r}")
    values: dict[str, str | None] = {
        "dossier_id": key.dossier_id,
        "number": key.number,
        "type": key.type,
        "path": os.fspath(key.path) if key.path is not None else None,
        "folder_name": key.folder_name,
        "folder_identifier": key.folder_identifier,
    }
    for field, content in values.items():
        if content is not None and (not isinstance(content, str) or not content):
            raise ValueError(
                f"Field {field} is not a text, or is empty instead of None: {content!r}"
            )
    return values


# --- Directory --------------------------------------------------------------------------------


def read_all(round_: locations.Locations) -> Directory:
    """Reads the keys of all dossiers of all types.

    A missing dossier folder of a type means "no dossiers". If a dossier folder or a
    key is not readable (locked, memory gone), the error goes through, never "empty".
    Broken keys stand under `unreadable` and in a warning.
    """
    dossiers: dict[str, Discovery] = {}
    duplicate: list[Discovery] = []
    unreadable: list[Path] = []
    seen: set[str] = set()
    for source in round_.sources:
        folder = source.dossier_folder
        if folder is None or os.path.normcase(os.fspath(folder)) in seen:
            continue
        seen.add(os.path.normcase(os.fspath(folder)))
        for dossier in _dossiers(folder):
            try:
                key = read(dossier)
            except Unreadable:
                unreadable.append(dossier)
                continue
            if key is None:
                continue
            discovery = Discovery(
                key=key, dossier=dossier, type=source.type, dossier_name=dossier.name
            )
            if key.dossier_id in dossiers:
                duplicate.append(discovery)
            else:
                dossiers[key.dossier_id] = discovery
    if unreadable:
        _log.warning("Keys unreadable (%d): %s", len(unreadable), "; ".join(map(str, unreadable)))
    return Directory(dossiers=dossiers, duplicate=tuple(duplicate), unreadable=tuple(unreadable))


class KeyState(enum.StrEnum):
    """What came out when reading the key of a dossier."""

    PRESENT = "present"
    MISSING = "missing"
    UNREADABLE = "unreadable"  # broken or without a valid dossier ID
    NOT_OPENED = "not_opened"  # cannot be opened right now (locked, network gone)


@_fixed
class DossierFolder:
    """A folder in the dossier folder of a type and the state of its key: `key` only
    with `PRESENT`, `reason` with `UNREADABLE` and `NOT_OPENED`."""

    dossier: Path
    type: str
    dossier_name: str
    state: KeyState
    key: Key | None = None
    reason: str | None = None


def dossiers_of_type(dossier_folder: Path, kind: str) -> tuple[DossierFolder, ...]:
    """All dossiers in the dossier folder of a type, by name, each with the state of its key.

    A single dossier never raises: a key that cannot be opened right now is
    `NOT_OPENED` with a reason, a broken one `UNREADABLE` — neither is ever "missing". If
    the
    dossier folder is missing, there are no dossiers; if it is itself not readable (memory
    gone, locked),
    the `OSError` goes through, never "empty". Only read, nothing written.
    """
    result: list[DossierFolder] = []
    for dossier in _dossiers(Path(dossier_folder)):
        folder = {"dossier": dossier, "type": kind, "dossier_name": dossier.name}
        try:
            key = read(dossier)
        except Unreadable as error:
            state, reason = KeyState.UNREADABLE, _reason(error)
        except OSError as error:
            state, reason = KeyState.NOT_OPENED, _reason(error)
        else:
            if key is None:
                result.append(DossierFolder(**folder, state=KeyState.MISSING))
            else:
                result.append(DossierFolder(**folder, state=KeyState.PRESENT, key=key))
            continue
        result.append(DossierFolder(**folder, state=state, reason=reason))
    return tuple(result)


def _reason(error: OSError) -> str:
    return error.strerror or str(error) or type(error).__name__


def find(directory: Directory, text: str) -> tuple[Discovery, ...]:
    """All dossiers whose dossier ID, number or folder name is exactly `text`."""
    search = text.strip()
    if not search:
        return ()
    return tuple(
        discovery
        for discovery in directory.dossiers.values()
        if search in (discovery.key.dossier_id, discovery.key.number, discovery.key.folder_name)
    )


def _dossiers(folder: Path) -> list[Path]:
    """The subfolders of a dossier folder, sorted by name; if it is missing, none."""
    try:
        with os.scandir(files.long(folder)) as entries:
            names = [e.name for e in entries if e.is_dir(follow_symlinks=False)]
    except FileNotFoundError:
        if os.path.isdir(files.long(folder.parent)):
            return []
        raise
    return [folder / name for name in sorted(names)]
