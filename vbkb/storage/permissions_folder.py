"""The reports of the permissions check: text files for the administrator and the AI he asks.

They lie in `<log folder>\\permissions\\Permissions_<YYYY-MM-DD>.md`, a second one of the same day
with `_2`, `_3` …; they all stay. A report holds names of folders, accounts and areas: it never
belongs into a memory or the log.

Only the folder `permissions` is created, never the log folder itself or a folder above.
"""

import os
import re
from datetime import date
from pathlib import Path

from vbkb.base import clock, files
from vbkb.storage import structure_folder

FOLDER = "permissions"
_REPORT = re.compile(r"Permissions_([0-9]{4}-[0-9]{2}-[0-9]{2})(?:_[0-9]+)?\.md")


def prepare(log_folder: Path) -> None:
    """Creates the folder `permissions` and tries whether a report can be written there; `OSError`
    if not."""
    folder = Path(log_folder) / FOLDER
    Path(files.long(folder)).mkdir(exist_ok=True)
    structure_folder.try_writing(folder / "Permissions.md")


def write(log_folder: Path, text: str) -> Path:
    """Writes the report, never over another one, and returns its place; `OSError` if that fails."""
    folder = Path(log_folder) / FOLDER
    name = f"Permissions_{clock.now():%Y-%m-%d}"
    data = text.encode("utf-8", "replace")  # Names may hold single surrogates.
    file, number = folder / f"{name}.md", 1
    while not files.create(file, data):
        number += 1
        file = folder / f"{name}_{number}.md"
    return file


def newest(log_folder: Path, today: date) -> date | None:
    """The day of the newest report in this log folder, from the file names; `None` without one. A
    day after `today` does not count. A folder that cannot be listed holds no report."""
    try:
        days = [day for day in _days(Path(log_folder) / FOLDER) if day <= today]
    except OSError:
        return None
    return max(days, default=None)


def _days(folder: Path) -> list[date]:
    """The day of every report in the folder."""
    found = []
    with os.scandir(files.long(folder)) as entries:
        for entry in entries:
            match = _REPORT.fullmatch(entry.name)
            if match is None or not entry.is_file(follow_symlinks=False):
                continue
            try:
                found.append(date.fromisoformat(match[1]))
            except ValueError:  # no real day
                continue
    return found
