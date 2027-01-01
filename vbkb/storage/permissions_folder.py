"""The reports of the permissions check: text files for the administrator and the AI he asks.

They lie in `<log folder>\\permissions\\Permissions_<YYYY-MM-DD>.md` (`report_folder`); they all
stay. A report holds names of folders, accounts and areas: it never belongs into a memory or the
log.
"""

from pathlib import Path

from vbkb.storage import report_folder, structure_folder

FOLDER = "permissions"
_REPORTS = report_folder.ReportFolder(folder=FOLDER, name="Permissions", extension=".md")
newest = _REPORTS.newest


def prepare(log_folder: Path) -> None:
    """Creates the folder `permissions` and tries whether a report can be written there; `OSError`
    if not."""
    structure_folder.try_writing(_REPORTS.created(log_folder) / "Permissions.md")


def write(log_folder: Path, text: str) -> Path:
    """Writes the report, never over another one, and returns its place; `OSError` if that fails."""
    # Names may hold single surrogates.
    return _REPORTS.write(log_folder, text.encode("utf-8", "replace"))
