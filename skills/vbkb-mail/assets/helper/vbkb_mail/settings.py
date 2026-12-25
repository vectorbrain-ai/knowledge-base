"""The workstation's settings: where mails and answers are kept, and for how long."""

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .formats import MailError

FILE_NAME = "settings.json"


@dataclass(frozen=True)
class Settings:
    mails: Path
    answers: Path
    keep_days: int


def proposal(home: Path) -> Settings:
    """What the settings page suggests before anything is saved."""
    return Settings(home / "mails", home / "answers", 30)


def load(home: Path) -> Settings | None:
    """The saved settings; `None` if there are none yet."""
    try:
        # `utf-8-sig`: an editor may have saved the file with a BOM.
        raw = json.loads((home / FILE_NAME).read_bytes().decode("utf-8-sig"))
        return _checked(raw["mails"], raw["answers"], raw["keep_days"])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, RecursionError, MailError):
        raise MailError("settings_unreadable") from None


def save(home: Path, mails: str, answers: str, keep_days: int) -> Settings:
    """Checks the values, creates both folders and writes the settings."""
    settings = _checked(mails, answers, keep_days)
    for folder in (settings.mails, settings.answers):
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError):
            raise MailError("folder_not_creatable", folder=str(folder)) from None
    home.mkdir(parents=True, exist_ok=True)
    write_json(
        home / FILE_NAME,
        {
            "mails": str(settings.mails),
            "answers": str(settings.answers),
            "keep_days": settings.keep_days,
        },
    )
    return settings


def write_json(path: Path, value: object) -> None:
    """Writes next to `path` first and then swaps, so `path` is never half written."""
    # Mail text can contain half an emoji, which UTF-8 rejects. As a `\u` escape it is valid JSON.
    data = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8", "backslashreplace")
    # Always the same name: what a failed swap leaves behind is overwritten next time.
    new = path.with_name(path.name + ".tmp")
    new.write_bytes(data)
    os.replace(new, path)


def _checked(mails: str, answers: str, keep_days: int) -> Settings:
    # `True` is an `int` in Python.
    if type(keep_days) is not int or keep_days < 0:
        raise MailError("bad_keep_days")
    settings = Settings(Path(mails), Path(answers), keep_days)
    for folder in (settings.mails, settings.answers):
        if not folder.is_absolute():
            raise MailError("path_not_absolute", folder=str(folder))
    first, second = _real(settings.mails), _real(settings.answers)
    if first == second:
        raise MailError("same_folder")
    if first in second.parents or second in first.parents:
        raise MailError("nested_folder")
    return settings


def _real(folder: str | Path) -> Path:
    """For comparing only: links followed, on Windows in lower case."""
    if os.name == "nt":
        # Drops dots and spaces at the end of a name as Windows does; `realpath` keeps them
        # while the folder does not exist.
        folder = os.path.abspath(folder)
    try:
        path = os.path.realpath(folder)
    except (OSError, ValueError):
        # A network drive that is off, for example.
        path = os.path.normpath(folder)
    return Path(os.path.normcase(path))
