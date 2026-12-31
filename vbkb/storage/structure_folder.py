"""The full report of the structure test: a JSON file for the AI of the administrator.

It lies in `<work_dir>\\structure\\Structure_<YYYY-MM-DD>.json`, a second one of the same day with
`_2`, `_3` …, or where the call wants it. What is there already is never overwritten. The report
holds names of folders and files: it never belongs into the memory or the log.

Only the folder `structure` is created, never the work folder itself or a folder above.
"""

import errno
import json
import os
import re
import secrets
from collections.abc import Mapping
from datetime import date
from pathlib import Path

from vbkb.base import clock, files

FOLDER = "structure"
_REPORT = re.compile(r"Structure_([0-9]{4}-[0-9]{2}-[0-9]{2})(?:_[0-9]+)?\.json")


def prepare(work_dir: Path) -> None:
    """Creates the folder `structure` and tries whether a report can be written there; `OSError`
    if not."""
    folder = Path(work_dir) / FOLDER
    Path(files.long(folder)).mkdir(exist_ok=True)
    try_writing(folder / "Structure.json")


def try_writing(file: Path) -> None:
    """Creates an empty file next to `file`, named after it, and removes it again; `OSError` if
    that fails."""
    probe = file.with_name(f"{file.name}.{secrets.token_hex(4)}")
    files.create(probe, b"")
    os.remove(files.long(probe))


def write(work_dir: Path, content: Mapping[str, object]) -> Path:
    """Writes the report into the work folder and returns its place; `OSError` if that fails."""
    folder = Path(work_dir) / FOLDER
    Path(files.long(folder)).mkdir(exist_ok=True)
    name = f"Structure_{clock.now():%Y-%m-%d}"
    file, number = folder / f"{name}.json", 1
    while not files.create(file, _text(content)):
        number += 1
        file = folder / f"{name}_{number}.json"
    return file


def write_to(file: Path, content: Mapping[str, object]) -> Path:
    """Writes the report to exactly this place; `OSError` if that fails or something is there."""
    if not files.create(file, _text(content)):
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(file))
    return file


def newest(work_dir: Path, today: date) -> date | None:
    """The day of the newest report in the work folder, from the file names; `None` without one.
    A day after `today` does not count: the clock was wrong then, and the check would rest until
    that day. A folder that cannot be listed holds no report; `prepare` names the reason."""
    try:
        with os.scandir(files.long(Path(work_dir) / FOLDER)) as entries:
            names = [entry.name for entry in entries if entry.is_file()]
    except OSError:
        return None
    days = [day for name in names if (day := _day(name)) is not None and day <= today]
    return max(days, default=None)


def _day(name: str) -> date | None:
    """The day in the name of a report; `None` for any other file."""
    match = _REPORT.fullmatch(name)
    try:
        return date.fromisoformat(match[1]) if match else None
    except ValueError:  # no real day
        return None


def _text(content: Mapping[str, object]) -> str:
    # Only ASCII: names may hold single surrogates, which UTF-8 does not know.
    return json.dumps(content, indent=2) + "\n"
