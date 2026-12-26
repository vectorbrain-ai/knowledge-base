"""The workstation's settings: where mails and answers are kept, for how long, and which AI runs."""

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
    # Empty means: find it (`workstation.complete`).
    setup: str = ""
    ai: str = ""
    ai_program: str = ""
    ai_model: str = ""


# Files saved by older versions do not have these.
_AI_FIELDS = ("setup", "ai", "ai_program", "ai_model")


def proposal(home: Path) -> Settings:
    """What the settings page suggests before anything is saved."""
    return Settings(home / "mails", home / "answers", 30)


def load(home: Path) -> Settings | None:
    """The saved settings; `None` if there are none yet."""
    try:
        # `utf-8-sig`: an editor may have saved the file with a BOM.
        raw = json.loads((home / FILE_NAME).read_bytes().decode("utf-8-sig"))
        ai_fields = {name: raw.get(name, "") for name in _AI_FIELDS}
        # Whether the files exist is not checked: a network drive may be off.
        return _checked(raw["mails"], raw["answers"], raw["keep_days"], **ai_fields)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError, MailError):
        raise MailError("settings_unreadable") from None


def save(
    home: Path,
    mails: str,
    answers: str,
    keep_days: int,
    setup: str = "",
    ai: str = "",
    ai_program: str = "",
    ai_model: str = "",
) -> Settings:
    """Checks the values, creates both folders and writes the settings."""
    settings = _checked(
        mails, answers, keep_days, _bare(setup), ai, _bare(ai_program), ai_model.strip()
    )
    for file in (settings.setup, settings.ai_program):
        if file and not os.path.isfile(file):
            raise MailError("file_missing", path=file)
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
            **{name: getattr(settings, name) for name in _AI_FIELDS},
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


def _bare(path: str) -> str:
    """Without the quotes that "Copy as path" of Windows puts around a path."""
    path = path.strip()
    if len(path) > 1 and path[0] == path[-1] and path[0] in "\"'":
        path = path[1:-1].strip()
    return path


def _checked(
    mails: str,
    answers: str,
    keep_days: int,
    setup: str,
    ai: str,
    ai_program: str,
    ai_model: str,
) -> Settings:
    # `True` is an `int` in Python.
    if type(keep_days) is not int or keep_days < 0:
        raise MailError("bad_keep_days")
    if ai not in ("", "claude", "opencode"):
        raise MailError("bad_value", field="ai")
    if not isinstance(ai_model, str):
        raise MailError("bad_value", field="ai_model")
    settings = Settings(Path(mails), Path(answers), keep_days, setup, ai, ai_program, ai_model)
    for folder in (settings.mails, settings.answers):
        if not folder.is_absolute():
            raise MailError("path_not_absolute", folder=str(folder))
    for file in (setup, ai_program):
        # `Path` rejects what is not text.
        if file != "" and not Path(file).is_absolute():
            raise MailError("path_not_absolute", folder=file)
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
