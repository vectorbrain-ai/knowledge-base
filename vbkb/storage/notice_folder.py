"""The notice folder: the entries of the scan machine about requests.

In the notice folder lies one subfolder per workstation, `<MACHINE>_<USER>` (name according to
`IDENTIFIER`, without `.` and `..`; there are no other folders here). The scan machine touches
in it only `anf-<type>-<case>.json` (`type` = `deep_scan` or `hub`); everything else, also
entries of add-ons and files of foreign senders, is unknown to the functions about requests: they
never list, write or delete it.

Every change happens under the short lock `<work_dir>\\running\\notices.lock`; whoever does not
get it waits briefly, then it is `locks.Occupied`. Writing is atomic. If writing or deleting
fails at the folder (a file lies in its place, disk full), a warning goes to the log and
nothing is created or removed: the run goes on.

A package with its own entries uses the functions `addon_…`: it touches only files with its
own prefix (`<prefix>-<rest>.json`, never `anf-`), under the same lock and just as
atomically. Unlike above, an error at the folder here surfaces as an `OSError` to the caller,
who decides what to log.
"""

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import files, locks, log

IDENTIFIER = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
PREFIX = "anf-"
EXTENSION = ".json"
SUBFOLDER_DEFAULT = "_notices"
LOCK = "notices.lock"
_TYPES = "|".join(kind.value for kind in domain.RequestType)
_NAME = re.compile(rf"^anf-(?P<type>{_TYPES})-(?P<case>.+)\.json$")
_FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_ADDON_PREFIX = re.compile(r"^[a-z0-9]+-$")
_ADDON_REMAINDER = re.compile(r"^[A-Za-z0-9_.-]+$")

_log = log.logger(__name__)


@dataclass(frozen=True)
class Entry:
    """An own entry; `content` is `None` if the file does not contain a JSON object."""

    identifier: str
    type: domain.RequestType
    case: str
    content: dict[str, Any] | None


@dataclass(frozen=True)
class AddonEntry:
    """An entry of a package: file name including prefix; `content` is `None` if the file
    does not contain a JSON object."""

    identifier: str
    name: str
    content: dict[str, Any] | None


def default(inbox: Path) -> Path:
    """The notice folder if the config names none: `_notices` in the inbox."""
    return Path(inbox) / SUBFOLDER_DEFAULT


def lock_file(work_dir: Path) -> Path:
    """The lock file of the entries, in the folder of the running work."""
    return Path(work_dir) / "running" / LOCK


def own(folder: Path) -> list[Entry]:
    """All own entries of all workstations, sorted by identifier, type and case.

    A missing notice folder has no entries. Subfolders with an invalid name are skipped.
    """
    try:
        with os.scandir(files.long(folder)) as entries:
            identifiers = [e.name for e in entries if _is_identifier(e.name) and e.is_dir()]
    except FileNotFoundError:
        return []
    find = [entry for identifier in sorted(identifiers) for entry in _own(folder, identifier)]
    return sorted(find, key=lambda e: (e.identifier, e.type.value, e.case))


def write(
    folder: Path,
    lock: Path,
    identifier: str,
    kind: domain.RequestType,
    case: str,
    content: Mapping[str, Any],
) -> bool:
    """Writes the entry for type and case into the folder of the workstation (whole, atomic).

    An existing entry is replaced, also a foreign content under this name. The folder of the
    workstation is created, the notice folder too, but not its parents. If it does not succeed,
    the result is `False`.
    """
    _check_identifier(identifier)
    name = _file_name(kind, case)
    target = Path(folder) / identifier / name
    try:
        with locks.short(lock):
            for under in (Path(folder), Path(folder) / identifier):
                if not os.path.isdir(files.long(under)):
                    os.mkdir(files.long(under))
            files.write_json(target, dict(content))
    except locks.Occupied:
        raise
    except OSError as error:
        _log.warning(
            "Notice folder: entry %s for %s not written (%s)",
            name,
            identifier,
            log.error_text(error),
        )
        return False
    return True


def delete(folder: Path, lock: Path, identifier: str, kind: domain.RequestType, case: str) -> bool:
    """Deletes the own entry; `False` if it was not there or the deletion failed."""
    _check_identifier(identifier)
    name = _file_name(kind, case)
    try:
        with locks.short(lock):
            os.remove(files.long(Path(folder) / identifier / name))
    except FileNotFoundError:
        return False
    except locks.Occupied:
        raise
    except OSError as error:
        _log.warning(
            "Notice folder: entry %s of %s not deleted (%s)",
            name,
            identifier,
            log.error_text(error),
        )
        return False
    return True


# --- Entries of a package ---------------------------------------------------------------------


def addon_entries(folder: Path, prefix: str) -> list[AddonEntry]:
    """All entries with this prefix in all workstations, sorted by identifier and name.

    A missing notice folder has none; subfolders with an invalid name and everything there that
    is not a folder are skipped. The caller never sees other files.
    """
    _check_prefix(prefix)
    try:
        with os.scandir(files.long(folder)) as entries:
            identifiers = [e.name for e in entries if _is_identifier(e.name) and e.is_dir()]
    except FileNotFoundError:
        return []
    items = []
    for identifier in sorted(identifiers):
        under = Path(folder) / identifier
        try:
            with os.scandir(files.long(under)) as entries:
                names = [e.name for e in entries if e.is_file() and _is_addon_name(e.name, prefix)]
        except FileNotFoundError:
            continue
        for name in sorted(names):
            data = files.read_bytes(under / name)
            if data is not None:
                items.append(AddonEntry(identifier=identifier, name=name, content=_object(data)))
    return items


def addon_write(
    folder: Path, lock: Path, identifier: str, name: str, content: Mapping[str, Any]
) -> None:
    """Writes the entry of a package (whole, atomic) into the folder of the workstation; creates
    it and the notice folder, not its parents. If it fails, `OSError`."""
    _check_identifier(identifier)
    _check_addon_name(name)
    with locks.short(lock):
        for under in (Path(folder), Path(folder) / identifier):
            if not os.path.isdir(files.long(under)):
                os.mkdir(files.long(under))
        files.write_json(Path(folder) / identifier / name, dict(content))


def addon_delete(folder: Path, lock: Path, identifier: str, name: str) -> bool:
    """Deletes the entry of a package; `False` if it was not there. If it fails, `OSError`."""
    _check_identifier(identifier)
    _check_addon_name(name)
    try:
        with locks.short(lock):
            os.remove(files.long(Path(folder) / identifier / name))
    except FileNotFoundError:
        return False
    return True


def _check_prefix(prefix: str) -> None:
    if not _ADDON_PREFIX.match(prefix) or prefix == PREFIX:
        raise ValueError(f"not an add-on prefix: {prefix!r}")


def _is_addon_name(name: str, prefix: str) -> bool:
    if not name.startswith(prefix) or not name.endswith(EXTENSION):
        return False
    remainder = name[len(prefix) : -len(EXTENSION)]
    return _ADDON_REMAINDER.match(remainder) is not None and remainder not in (".", "..")


def _check_addon_name(name: str) -> None:
    prefix = name.partition("-")[0] + "-"
    _check_prefix(prefix)
    if not _is_addon_name(name, prefix):
        raise ValueError(f"not an add-on entry: {name!r}")


def _is_identifier(name: str) -> bool:
    return IDENTIFIER.match(name) is not None and name not in (".", "..")


def _check_identifier(identifier: str) -> None:
    if not _is_identifier(identifier):
        raise ValueError(f"not a workstation identifier: {identifier!r}")


def _file_name(kind: domain.RequestType, case: str) -> str:
    if not isinstance(case, str) or not case or _FORBIDDEN.search(case):
        raise ValueError(f"not a case usable in a file name: {case!r}")
    return f"{PREFIX}{domain.RequestType(kind).value}-{case}{EXTENSION}"


def _own(folder: Path, identifier: str) -> list[Entry]:
    under = Path(folder) / identifier
    try:
        with os.scandir(files.long(under)) as entries:
            names = [e.name for e in entries if _NAME.match(e.name) and e.is_file()]
    except FileNotFoundError:
        return []
    items = []
    for name in names:
        hit = _NAME.match(name)
        assert hit is not None
        data = files.read_bytes(under / name)
        if data is None:
            continue
        items.append(
            Entry(
                identifier=identifier,
                type=domain.RequestType(hit["type"]),
                case=hit["case"],
                content=_object(data),
            )
        )
    return items


def _object(data: bytes) -> dict[str, Any] | None:
    try:
        value = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None
