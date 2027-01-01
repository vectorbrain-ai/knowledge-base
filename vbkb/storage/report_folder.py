"""Reports with the day in their name, in a folder of their own: `<name>_<YYYY-MM-DD><extension>`, a
second one of the same day with `_2`, `_3` …

What is there already is never overwritten. Only the folder of the reports is created, never the one
it lies in or a folder above.
"""

import dataclasses
import os
import re
from datetime import date
from pathlib import Path

from vbkb.base import clock, files


@dataclasses.dataclass(frozen=True, kw_only=True)
class ReportFolder:
    """One kind of report. `place` is everywhere the folder in which `folder` lies."""

    folder: str
    name: str
    extension: str

    def created(self, place: Path) -> Path:
        """The folder of the reports, created if it is missing; `OSError` if that fails."""
        folder = Path(place) / self.folder
        Path(files.long(folder)).mkdir(exist_ok=True)
        return folder

    def write(self, place: Path, data: bytes | str) -> Path:
        """Writes the report and returns where it is; `OSError` if that fails."""
        folder = self.created(place)
        name = f"{self.name}_{clock.now():%Y-%m-%d}"
        file, number = folder / f"{name}{self.extension}", 1
        while not files.create(file, data):
            number += 1
            file = folder / f"{name}_{number}{self.extension}"
        return file

    def newest(self, place: Path, today: date) -> date | None:
        """The day of the newest report, from the file names; `None` without one. A day after
        `today` does not count: the clock was wrong then, and the check would rest until that day.
        A link is no report. A folder that cannot be listed holds none; `prepare` of the reports
        names the reason."""
        try:
            with os.scandir(files.long(Path(place) / self.folder)) as entries:
                names = [entry.name for entry in entries if entry.is_file(follow_symlinks=False)]
        except OSError:
            return None
        days = [day for name in names if (day := self._day(name)) is not None and day <= today]
        return max(days, default=None)

    def _day(self, file_name: str) -> date | None:
        """The day in the name of a report; `None` for any other file."""
        match = re.fullmatch(
            rf"{re.escape(self.name)}_([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})(?:_[0-9]+)?"
            rf"{re.escape(self.extension)}",
            file_name,
        )
        try:
            return date.fromisoformat(match[1]) if match else None
        except ValueError:  # no real day
            return None
