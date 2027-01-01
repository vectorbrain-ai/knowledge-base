"""The full report of the structure test: a JSON file for the AI of the administrator.

It lies in `<work_dir>\\structure\\Structure_<YYYY-MM-DD>.json` (`report_folder`), or where the call
wants it. What is there already is never overwritten. The report holds names of folders and files:
it never belongs into the memory or the log.
"""

import errno
import json
import os
import secrets
from collections.abc import Mapping
from pathlib import Path

from vbkb.base import files
from vbkb.storage import report_folder

FOLDER = "structure"
_REPORTS = report_folder.ReportFolder(folder=FOLDER, name="Structure", extension=".json")
newest = _REPORTS.newest


def prepare(work_dir: Path) -> None:
    """Creates the folder `structure` and tries whether a report can be written there; `OSError`
    if not."""
    try_writing(_REPORTS.created(work_dir) / "Structure.json")


def try_writing(file: Path) -> None:
    """Creates an empty file next to `file`, named after it, and removes it again; `OSError` if
    that fails."""
    probe = file.with_name(f"{file.name}.{secrets.token_hex(4)}")
    files.create(probe, b"")
    os.remove(files.long(probe))


def write(work_dir: Path, content: Mapping[str, object]) -> Path:
    """Writes the report into the work folder and returns its place; `OSError` if that fails."""
    return _REPORTS.write(work_dir, _text(content))


def write_to(file: Path, content: Mapping[str, object]) -> Path:
    """Writes the report to exactly this place; `OSError` if that fails or something is there."""
    if not files.create(file, _text(content)):
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(file))
    return file


def _text(content: Mapping[str, object]) -> str:
    # Only ASCII: names may hold single surrogates, which UTF-8 does not know.
    return json.dumps(content, indent=2) + "\n"
