"""The inbox: read the requests of the workstations and acknowledge them by moving.

A deep scan request ("read this case now") lies as `<inbox>\\<case>.json`, a dossier request as
`<inbox>\\hub\\<case>.json`; asking for one type never yields the other. Files starting with `_`
(`_pulse.json`, `_done`, `_notices`) are not requests. The requests are written by the
workstation; here they are only read and moved.

A request that cannot be deciphered (not UTF-8, not JSON, not an object without a case) counts
as a request for the case from its file name, without machine and time; it does not block the
inbox. Not readable (locked, location not checkable), on the other hand, is an `OSError`. A
request stays in place until it is acknowledged: there is no expiry date. Acknowledging moves
it to `_done\\<case>_<timestamp>.json` beside it; whatever is already gone is acknowledged
silently. When reading, each request carries the latest receipt of the same file from the
`_done` beside it (`previous_receipt`); if `_done` is missing, none.

Contradictions and unclear places found at a workstation (`FindingFile`) lie as
`<inbox>\\<FINDINGS_FOLDER>\\<dossier ID>_<6 hex>.json`, one or many per file; names starting with
`_` or `.` are provisional. The dossier ID stands in the content too and must be the same: by the
name the files of a dossier are found again when it is excluded (`findings_remove`).

`pending` only says what lies there, without opening a file: comparing two of its answers shows
whether something came in between.
"""

import contextlib
import dataclasses
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files, log

EXTENSION = ".json"
DOSSIER_FOLDER = "hub"
FINDINGS_FOLDER = "findings"
DONE = "_done"
TIMESTAMP = "%Y%m%d_%H%M%S_%f"

_log = log.logger(__name__)


@dataclasses.dataclass(frozen=True, kw_only=True)
class FindingFile:
    """A file with contradictions as they stand there (unchecked). Without `dossier_id` the file
    is unusable."""

    file: str
    dossier_id: str | None = None
    computer: str | None = None
    time: datetime | None = None
    findings: tuple[Any, ...] = ()


def requests(inbox: Path, kind: domain.RequestType) -> list[domain.Request]:
    """The requests of this type, oldest first; those without a time (broken) before all others.

    The same time is decided by the file name. A missing inbox is no request.
    """
    folder = _folder(inbox, kind)
    names = [entry.name for entry in _entries(folder)]
    receipts = _receipts(folder / DONE) if names else {}
    was_read = (_read(folder, name, kind, receipts.get(name)) for name in names)
    return sorted(
        (a for a in was_read if a is not None),
        key=lambda a: (a.time is not None, a.time or datetime.min, a.file),
    )


def pending(inbox: Path) -> frozenset[tuple[str, str, int]]:
    """What lies there, requests of both kinds and contradictions: kind, file name, time of change
    (ns), so that the same request asked again counts as another one."""
    lying = {str(kind): _entries(_folder(inbox, kind)) for kind in domain.RequestType}
    lying[FINDINGS_FOLDER] = _finding_entries(inbox)
    found = set()
    for kind, entries in lying.items():
        for entry in entries:
            with contextlib.suppress(FileNotFoundError):  # taken away since the list
                found.add((kind, entry.name, entry.stat().st_mtime_ns))
    return frozenset(found)


def next_request(inbox: Path, kind: domain.RequestType) -> domain.Request | None:
    """The oldest request of this type; `None` if there is none."""
    items = requests(inbox, kind)
    return items[0] if items else None


def acknowledge(inbox: Path, request: domain.Request) -> None:
    """Moves the request to `_done` beside it; one that has already been taken away is silent."""
    _to_done(_folder(inbox, request.type), request.file)


# --- Contradictions of the workstations -------------------------------------------------------


def findings(inbox: Path) -> list[FindingFile]:
    """The files with contradictions, oldest first; those without a time before all others.

    One that is not readable now (locked) stays out with a warning and costs the others nothing;
    if the folder cannot be listed, that is an `OSError`."""
    folder = Path(inbox) / FINDINGS_FOLDER
    was_read = (_findings_read(folder, entry.name) for entry in _finding_entries(inbox))
    return sorted(
        (file for file in was_read if file is not None),
        key=lambda file: (file.time is not None, file.time or datetime.min, file.file),
    )


def findings_done(inbox: Path, file: FindingFile) -> None:
    """Moves the file to `_done` beside it; one that has already been taken away is silent."""
    _to_done(Path(inbox) / FINDINGS_FOLDER, file.file)


def findings_remove(inbox: Path, dossier_id: str) -> bool:
    """Deletes the files of this dossier, waiting and done; `True` if there was one."""
    folder = Path(inbox) / FINDINGS_FOLDER
    removed = False
    for place in (folder, folder / DONE):
        for name in _file_names(place):
            if name.startswith(f"{dossier_id}_"):
                with contextlib.suppress(FileNotFoundError):
                    os.remove(files.long(place / name))
                    removed = True
    return removed


def _finding_entries(inbox: Path) -> list[os.DirEntry[str]]:
    entries = _entries(Path(inbox) / FINDINGS_FOLDER)
    return [entry for entry in entries if not entry.name.startswith(".")]


def _findings_read(folder: Path, name: str) -> FindingFile | None:
    """`None` if the file is not readable now or was taken away."""
    try:
        data = files.read_bytes(folder / name)
    except OSError as error:
        _log.warning("Findings %s not readable, they stay (%s)", name, log.error_text(error))
        return None
    if data is None:
        return None
    try:
        value = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return FindingFile(file=name)
    if not isinstance(value, dict) or not isinstance(value.get("findings"), list):
        return FindingFile(file=name)
    dossier_id = value.get("dossier_id")
    if not _is_text(dossier_id) or not name.startswith(f"{dossier_id}_"):
        return FindingFile(file=name)
    return FindingFile(
        file=name,
        dossier_id=dossier_id,
        computer=_text_or_none(value.get("computer")),
        time=_time(value.get("time")),
        findings=tuple(value["findings"]),
    )


# --- Files -------------------------------------------------------------------------------------


def _to_done(folder: Path, name: str) -> None:
    target_folder = folder / DONE
    try:
        os.mkdir(files.long(target_folder))
    except FileExistsError:
        pass
    stem = name[: -len(EXTENSION)]
    target = target_folder / f"{stem}_{clock.now().strftime(TIMESTAMP)}{EXTENSION}"
    try:
        os.replace(files.long(folder / name), files.long(target))
    except FileNotFoundError:
        pass


def _file_names(folder: Path) -> list[str]:
    """The names of all files in the folder; without the folder none."""
    try:
        with os.scandir(files.long(folder)) as entries:
            return [entry.name for entry in entries if entry.is_file()]
    except FileNotFoundError:
        return []


def _folder(inbox: Path, kind: domain.RequestType) -> Path:
    if kind == domain.RequestType.HUB:
        return Path(inbox) / DOSSIER_FOLDER
    return Path(inbox)


def _entries(folder: Path) -> list[os.DirEntry[str]]:
    """The files in the folder that are requests; without the folder none."""
    try:
        with os.scandir(files.long(folder)) as entries:
            return [
                e
                for e in entries
                if e.name.endswith(EXTENSION) and not e.name.startswith("_") and e.is_file()
            ]
    except FileNotFoundError:
        return []


def _receipts(done: Path) -> dict[str, datetime]:
    """Per file name of a request its latest receipt in `_done`; without the folder none.

    The timestamp is read from the end of the name (`<case>_<timestamp>.json`), so that a case
    with `_` in its name is recognized correctly; other names do not count."""
    parts_in_stamp = TIMESTAMP.count("_") + 1
    newest: dict[str, datetime] = {}
    for name in _file_names(done):
        if not name.endswith(EXTENSION):
            continue
        parts = name[: -len(EXTENSION)].rsplit("_", parts_in_stamp)
        if len(parts) != parts_in_stamp + 1 or not parts[0]:
            continue
        try:
            acknowledged = datetime.strptime("_".join(parts[1:]), TIMESTAMP)
        except ValueError:
            continue
        file = parts[0] + EXTENSION
        if file not in newest or acknowledged > newest[file]:
            newest[file] = acknowledged
    return newest


def _read(
    folder: Path,
    name: str,
    kind: domain.RequestType,
    previous_receipt: datetime | None,
) -> domain.Request | None:
    """Reads a request; `None` if it was taken away between the list and the read."""
    data = files.read_bytes(folder / name)
    if data is None:
        return None
    replace = domain.Request(
        file=name, type=kind, case=name[: -len(EXTENSION)], previous_receipt=previous_receipt
    )
    try:
        value = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return replace
    if not isinstance(value, dict) or not _is_text(value.get("case")):
        return replace
    return domain.Request(
        file=name,
        type=kind,
        case=value["case"],
        computer=_text_or_none(value.get("computer")),
        time=_time(value.get("time")),
        workplace=_text_or_none(value.get("identifier")),
        previous_receipt=previous_receipt,
    )


def _is_text(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _text_or_none(value: object) -> str | None:
    return value if _is_text(value) else None


def _time(value: object) -> datetime | None:
    """Time at the workstation; with a zone converted to local time, unreadable = none."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.strip())
        if moment.tzinfo is not None:
            moment = moment.astimezone().replace(tzinfo=None)
    except (ValueError, OSError, OverflowError):  # the last two: outside what the system converts
        return None
    return moment
