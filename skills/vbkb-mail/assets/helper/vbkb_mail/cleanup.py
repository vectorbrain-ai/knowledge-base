"""Removes mails and answers after `keep_days`. When in doubt, something stays."""

import os
from collections.abc import Mapping
from pathlib import Path

from .formats import MAX_BYTES, MailError, parse_answer
from .mail_store import read_mail
from .settings import Settings

# What `save_mail` always writes. `mails` can be any folder, even a whole drive: a `mail.json`
# without these fields is from another program.
_MAIL_FIELDS = {"message_id", "subject", "from", "to", "cc", "date"}
# FAT and some network drives store times only this exactly, in seconds.
_TIME_STEP = 2


def mail_expired(
    mail: dict, files: Mapping[str, float], saved: float, keep_days: int, now: float
) -> bool:
    """Whether a mail folder may go: past the deadline, nothing added, nothing edited.

    `files` maps names such as `attachments/Plan.pdf` to their modification time, `saved` is
    that of `mail.json`.
    """
    known = {"mail.json", "mail.eml"}
    known.update(f"attachments/{entry['file']}" for entry in mail["attachments"] if "file" in entry)
    return (
        _is_past(saved, keep_days, now)
        and mail.keys() >= _MAIL_FIELDS
        and files.keys() <= known
        and all(time <= saved + _TIME_STEP for time in files.values())
    )


def clean_up(settings: Settings, now: float) -> int:
    """The number of mails and answers removed. What fails stays for the next time."""
    removed = 0
    for folder, remove in ((settings.mails, _remove_mail), (settings.answers, _remove_answer)):
        try:
            entries = _entries(folder)
        except (OSError, ValueError):
            continue
        for entry in entries:
            try:
                removed += remove(entry, settings.keep_days, now)
            except (OSError, ValueError, MailError):
                continue
    return removed


def _remove_mail(entry: os.DirEntry, keep_days: int, now: float) -> bool:
    if not _is_real_folder(entry):
        return False
    folder = Path(entry.path)
    saved = os.lstat(folder / "mail.json").st_mtime
    # Checked first: most mails are recent, and on a network drive every look inside costs time.
    if not _is_past(saved, keep_days, now):
        return False
    files = _files(folder)
    if files is None or not mail_expired(read_mail(folder), files, saved, keep_days, now):
        return False

    # `mail.json` last: if a file is in use, the next run can still tell that this is a mail.
    for name in files:
        if name.startswith("attachments/"):
            (folder / name).unlink()
    if (folder / "attachments").exists():
        (folder / "attachments").rmdir()
    (folder / "mail.eml").unlink(missing_ok=True)
    (folder / "mail.json").unlink()
    folder.rmdir()
    return True


def _remove_answer(entry: os.DirEntry, keep_days: int, now: float) -> bool:
    if not entry.name.lower().endswith(".json") or not entry.is_file(follow_symlinks=False):
        return False
    if not _is_past(os.lstat(entry.path).st_mtime, keep_days, now):
        return False
    with open(entry.path, "rb") as file:
        parse_answer(file.read(MAX_BYTES))
    Path(entry.path).unlink()
    return True


def _is_past(saved: float, keep_days: int, now: float) -> bool:
    # Plain seconds: `keep_days` has no upper limit, and a `timedelta` would overflow.
    return keep_days > 0 and now - saved > keep_days * 86400


def _files(folder: Path) -> dict[str, float] | None:
    """All files with their times; `None` if there is a link or an additional folder."""
    files = {}
    for entry in _entries(folder):
        if entry.name == "attachments" and _is_real_folder(entry):
            inside = [(f"attachments/{item.name}", item) for item in _entries(entry.path)]
        else:
            inside = [(entry.name, entry)]
        for name, item in inside:
            if not item.is_file(follow_symlinks=False):
                return None
            # Not `item.stat()`: on Windows the folder listing can hold an outdated time.
            files[name] = os.lstat(item.path).st_mtime
    return files


def _entries(folder: str | Path) -> list[os.DirEntry]:
    with os.scandir(folder) as entries:
        return list(entries)


def _is_real_folder(entry: os.DirEntry) -> bool:
    return entry.is_dir(follow_symlinks=False) and not entry.is_junction()
