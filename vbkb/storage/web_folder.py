"""The web folder and the files at the top of the memory that the scan machine maintains for
workstations.

The web folder holds the pages (`index.html`, the lists, `General.html`, `Activity.html`,
`AI-Quota.html`), the heartbeat of the start page `_state.js` and, from the nightly
reconcile, the start page file `_reconcile.js` together with the reports
`Reconcile\\Reconcile_<YYYY-MM-DD>.md`; at the top of the memory `_Dossier_Structure.json`,
`_Customization.md` and `_Folder_Directory.txt`. Here only location, form and writing are
defined, for `_state.js`, `_reconcile.js` and `_Dossier_Structure.json` also reading — other
modules compute the content and pass it in. Writing is atomic and always whole; what stays
unchanged is not rewritten (except `_state.js`, whose time changes, and the files of the reconcile,
which are created anew every night).

This module never creates the folder of the memory: if it is missing, it is a
`FileNotFoundError` (otherwise the next start check would take a removed memory for
reachable). The web folder is created only by `web_create`, and only in an existing memory.
"""

import json
import os
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from vbkb.base import files

STATE = "_state.js"
STATE_VARIABLE = "VBKB_STATE"
DOSSIER_STRUCTURE = "_Dossier_Structure.json"
CUSTOMIZATION = "_Customization.md"
FOLDER_DIRECTORY = "_Folder_Directory.txt"
PAGE_EXTENSION = ".html"
RECONCILE = "_reconcile.js"
RECONCILE_FOLDER = "Reconcile"

_RECONCILE_REPORT = re.compile(r"Reconcile_(\d{4}-\d{2}-\d{2})\.md")

_HEADER_LINE = (
    "# Folder directory: type<TAB>path relative to the drive of the type "
    "(folders only, down to the recognized case)"
)
_PAGE_NAME = re.compile(r'[^/\\:*?"<>|\x00-\x1f]+\.html')
_SINGLE_REPLACE_CHAR = re.compile("[\ud800-\udfff]")
_IN_SCRIPT_HARMLESS = {
    "<": "\\u003c",
    ">": "\\u003e",
    "&": "\\u0026",
    " ": "\\u2028",
    " ": "\\u2029",
}


# --- Web folder and pages -------------------------------------------------------------------


def web_create(web: Path) -> None:
    """Creates the web folder if it is missing; the memory above it must be there."""
    if not os.path.isdir(files.long(Path(web).parent)):
        raise FileNotFoundError(f"memory missing: {Path(web).parent}")
    os.makedirs(files.long(web), exist_ok=True)


def page_write(web: Path, name: str, text: str) -> bool:
    """Writes the page `name` (e.g. `index.html`, `Projekte.html`) anew in full if the text
    changes; `True` if written. A name other than `<…>.html` is a `ValueError`."""
    return _write(Path(web) / _page_name(name), _encoding(text))


def page_remove(web: Path, name: str) -> bool:
    """Deletes the page `name`; `False` if it was not there."""
    return _remove(Path(web) / _page_name(name))


def _page_name(name: str) -> str:
    if (
        not isinstance(name, str)
        or not _PAGE_NAME.fullmatch(name)
        or not name[: -len(PAGE_EXTENSION)].strip(". ")
    ):
        raise ValueError(f"not a page name in the web folder: {name!r}")
    return name


# --- Heartbeat of the start page ------------------------------------------------------------


def state_write(web: Path, content: Mapping[str, Any]) -> None:
    """Writes `_state.js` in full: one line `window.VBKB_STATE = {JSON};`.

    The JSON is compact, umlauts stand as characters; `<`, `>`, `&` and the line separators
    U+2028/U+2029 go out as `\\u…` (so text does not close a `<script>` element and does not
    break a line), likewise a single surrogate character from a Windows path.
    """
    raw = json.dumps(dict(content), ensure_ascii=False, separators=(",", ":"))
    for char, replace in _IN_SCRIPT_HARMLESS.items():
        raw = raw.replace(char, replace)
    raw = _SINGLE_REPLACE_CHAR.sub(lambda t: f"\\u{ord(t[0]):04x}", raw)
    files.write_text(Path(web) / STATE, f"window.{STATE_VARIABLE} = {raw};\n")


def state_read(web: Path) -> dict[str, Any] | None:
    """The content of `_state.js` as `state_write` got it; none if the file does not exist. A file
    that does not look as `state_write` leaves it is a `ValueError`."""
    text = files.read_text(Path(web) / STATE)
    if text is None:
        return None
    raw = text.strip().removeprefix(f"window.{STATE_VARIABLE} = ").removesuffix(";")
    content = json.loads(raw)
    if not isinstance(content, dict):
        raise ValueError(f"no object in {STATE}")
    return content


# --- Nightly reconcile ----------------------------------------------------------------------


def reconcile_ref(day: date) -> str:
    """The report of the night `day`, relative to the web folder:
    `Reconcile/Reconcile_<YYYY-MM-DD>.md` (as it stands in `_reconcile.js`, and only this pattern is
    taken by the start page)."""
    return f"{RECONCILE_FOLDER}/{_report_name(day)}"


def reconcile_read(web: Path) -> bytes | None:
    """The bytes of `_reconcile.js` as they lie; `None` if it does not exist."""
    return files.read_bytes(Path(web) / RECONCILE)


def reconcile_write(web: Path, day: date, report: str, start_page: str) -> Path:
    """Writes the report of the night `day` and then the start page file, both atomic and
    whole; a second report on the same day replaces the first. It creates the folder `Reconcile`
    only in an existing web folder (otherwise `FileNotFoundError`). Result: the location of the
    report."""
    if not os.path.isdir(files.long(web)):
        raise FileNotFoundError(f"web folder missing: {web}")
    folder = Path(web) / RECONCILE_FOLDER
    os.makedirs(files.long(folder), exist_ok=True)
    location = folder / _report_name(day)
    files.write_bytes(location, _encoding(report))
    files.write_bytes(Path(web) / RECONCILE, _encoding(start_page))
    return location


def reconcile_keep(web: Path, count: int) -> tuple[str, ...]:
    """Deletes all reports in the folder `Reconcile` except the `count` newest (by the day in the
    name). Only files of exactly the pattern `Reconcile_<YYYY-MM-DD>.md` with a real day are
    deleted; everything else stays. Result: the names of the deleted ones, sorted. Fewer than
    one is a `ValueError` (the new report always stays)."""
    if count < 1:
        raise ValueError(f"at least one report is kept, not {count}")
    folder = Path(web) / RECONCILE_FOLDER
    try:
        with os.scandir(files.long(folder)) as entries:
            names = [
                e.name for e in entries if e.is_file(follow_symlinks=False) and _is_report(e.name)
            ]
    except FileNotFoundError:
        return ()
    old = sorted(sorted(names, reverse=True)[count:])
    for name in old:
        _remove(folder / name)
    return tuple(old)


def _report_name(day: date) -> str:
    return f"Reconcile_{day.isoformat()}.md"


def _is_report(name: str) -> bool:
    hit = _RECONCILE_REPORT.fullmatch(name)
    if hit is None:
        return False
    try:
        date.fromisoformat(hit[1])
    except ValueError:
        return False
    return True


# --- At the top of the memory ---------------------------------------------------------------


def dossier_structure_write(memory: Path, content: Mapping[str, Any]) -> bool:
    """Writes `_Dossier_Structure.json` only if the content changed; `True` if written."""
    text = json.dumps(dict(content), ensure_ascii=False, indent=2) + "\n"
    return _write(Path(memory) / DOSSIER_STRUCTURE, _encoding(text))


def dossier_structure_read(memory: Path) -> dict[str, Any] | None:
    """The content of `_Dossier_Structure.json`; `None` if it is missing or unusable."""
    try:
        content = files.read_json(Path(memory) / DOSSIER_STRUCTURE)
    except files.Unreadable:
        return None
    return content if isinstance(content, dict) else None


def customization_write(memory: Path, text: str) -> bool:
    """Writes `_Customization.md` (the page of the customization, Markdown) only if the text
    changed; `True` if written."""
    return _write(Path(memory) / CUSTOMIZATION, _encoding(text))


def folder_directory_write(
    memory: Path,
    volumes: Sequence[tuple[str, str]],
    entries: Iterable[tuple[str, str]],
) -> bool:
    """Writes `_Folder_Directory.txt` directly into the memory, only if the content changed.

    `volumes` are pairs (type, root), `entries` pairs (type, path relative to the root of the
    type) in the desired order. Type, root and path are not empty and without tab and line
    break, otherwise `ValueError`. `True` if written.
    """
    lines = [_HEADER_LINE]
    lines += [f"# {_field(kind)}\t{_field(root)}" for kind, root in volumes]
    lines += [f"{_field(kind)}\t{_field(rel_path)}" for kind, rel_path in entries]
    return _write(Path(memory) / FOLDER_DIRECTORY, _encoding("\n".join(lines) + "\n"))


def folder_directory_remove(memory: Path) -> bool:
    """Deletes `_Folder_Directory.txt`; `False` if it was not there."""
    return _remove(Path(memory) / FOLDER_DIRECTORY)


def _field(value: str) -> str:
    if not isinstance(value, str) or not value or re.search(r"[\t\r\n]", value):
        raise ValueError(f"not a field of the folder directory: {value!r}")
    return value


# --- Writing --------------------------------------------------------------------------------


def _encoding(text: str) -> bytes:
    return text.encode("utf-8", "backslashreplace")


def _write(location: Path, data: bytes) -> bool:
    if files.read_bytes(location) == data:
        return False
    files.write_bytes(location, data)
    return True


def _remove(location: Path) -> bool:
    try:
        os.remove(files.long(location))
    except FileNotFoundError:
        return False
    return True
