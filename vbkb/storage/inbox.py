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

`pending` only says what lies there, without opening a file: comparing two of its answers shows
whether a request came in between.
"""

import contextlib
import json
import os
from datetime import datetime
from pathlib import Path

from vbkb import domain
from vbkb.base import clock, files

EXTENSION = ".json"
DOSSIER_FOLDER = "hub"
DONE = "_done"
TIMESTAMP = "%Y%m%d_%H%M%S_%f"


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
    """What lies there of both kinds: kind, file name and time of change (ns), so that the same
    request asked again counts as another one."""
    found = set()
    for kind in domain.RequestType:
        for entry in _entries(_folder(inbox, kind)):
            with contextlib.suppress(FileNotFoundError):  # taken away since the list
                found.add((str(kind), entry.name, entry.stat().st_mtime_ns))
    return frozenset(found)


def next_request(inbox: Path, kind: domain.RequestType) -> domain.Request | None:
    """The oldest request of this type; `None` if there is none."""
    items = requests(inbox, kind)
    return items[0] if items else None


def acknowledge(inbox: Path, request: domain.Request) -> None:
    """Moves the request to `_done` beside it; one that has already been taken away is silent."""
    folder = _folder(inbox, request.type)
    case = request.file[: -len(EXTENSION)]
    target_folder = folder / DONE
    try:
        os.mkdir(files.long(target_folder))
    except FileExistsError:
        pass
    target = target_folder / f"{case}_{clock.now().strftime(TIMESTAMP)}{EXTENSION}"
    try:
        os.replace(files.long(folder / request.file), files.long(target))
    except FileNotFoundError:
        pass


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
    try:
        with os.scandir(files.long(done)) as entries:
            names = [e.name for e in entries if e.name.endswith(EXTENSION) and e.is_file()]
    except FileNotFoundError:
        return {}
    for name in names:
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
    except ValueError:
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment
