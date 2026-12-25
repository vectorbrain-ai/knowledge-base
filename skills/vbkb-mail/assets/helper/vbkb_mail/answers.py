"""Lists and reads the answers the AI has written, and hands out their attachments."""

import base64
import os
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .formats import MAX_BYTES, MailError, has_surrogate, parse_answer
from .settings import Settings

CHUNK_BYTES = 700_000

# Thunderbird accepts at most 1 MB per message, so the list shortens what it shows.
_MAX_ENTRIES = 50
_MAX_TEXT = 100
_MAX_NAMES = 10

_LISTED = ("to", "subject", "title", "start")


def list_answers(settings: Settings) -> list[dict]:
    """The newest answers first; one that cannot be used has `error` instead of its content."""
    entries = []
    for name, modified in _newest_first(settings.answers):
        entry = {"file": name, "time": modified}
        try:
            answer = _read(settings, name)
        except MailError as error:
            if not os.path.lexists(settings.answers / name):
                continue  # Deleted since the folder was listed.
            values = {key: _cut(value) for key, value in error.values.items()}
            entry["error"] = {"code": error.code, "values": values}
        else:
            entry["kind"] = answer["kind"]
            entry.update((field, _cut(answer[field])) for field in _LISTED if field in answer)
            if "attachments" in answer:
                paths = answer["attachments"]
                entry["attachments"] = [_cut(_name(path)) for path in paths[:_MAX_NAMES]]
                if len(paths) > _MAX_NAMES:
                    entry["attachments"].append("…")
        entries.append(entry)
        if len(entries) == _MAX_ENTRIES:
            break
    return entries


def read_answer(settings: Settings, file: str) -> dict:
    """The checked answer; of the attachments only the names."""
    answer = _read(settings, file)
    if "attachments" in answer:
        answer["attachments"] = [_name(path) for path in answer["attachments"]]
    return answer


def read_attachment(settings: Settings, file: str, index: int, offset: int) -> dict:
    """The part of an attachment that starts at `offset`, with the size of the whole file."""
    paths = _read(settings, file).get("attachments", [])
    if not 0 <= index < len(paths):
        raise MailError("no_such_attachment")
    path = Path(paths[index])
    try:
        # Asked before opening: opening a pipe would wait forever.
        if not path.is_file():
            raise FileNotFoundError
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            stream.seek(offset)
            content = stream.read(CHUNK_BYTES)
    except (OSError, ValueError):
        raise MailError("attachment_missing", name=_name(paths[index])) from None
    return {
        "name": _name(paths[index]),
        "size": size,
        "content": base64.b64encode(content).decode("ascii"),
    }


def _newest_first(folder: Path) -> list[tuple[str, str]]:
    """Name and time of every answer file."""
    found = []
    try:
        with os.scandir(folder) as items:
            for item in items:
                if not _is_answer_name(item.name):
                    continue
                try:
                    info = item.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    found.append((info.st_mtime, item.name))
    except OSError:
        raise MailError("folder_missing", folder=str(folder)) from None
    found.sort(reverse=True)
    return [(name, _iso(modified)) for modified, name in found]


def _iso(modified: float) -> str:
    # `fromtimestamp` fails on Windows for times before 1970.
    try:
        time = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=int(modified))
    except OverflowError:  # After the year 9999.
        time = datetime.max.replace(microsecond=0, tzinfo=UTC)
    return time.isoformat()


def _read(settings: Settings, file: str) -> dict:
    """The checked answer with the full paths of its attachments."""
    if not _is_answer_name(file):
        raise MailError("bad_file_name")
    path = settings.answers / file
    try:
        # `lstat`: a link could lead to any file on the computer.
        if not stat.S_ISREG(path.lstat().st_mode):
            raise FileNotFoundError
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES)
    except OSError:
        if not settings.answers.is_dir():
            raise MailError("folder_missing", folder=str(settings.answers)) from None
        raise MailError("answer_unreadable", file=file) from None

    answer = parse_answer(data)
    for attachment in answer.get("attachments", []):
        if not Path(attachment).is_absolute():
            raise MailError("path_not_absolute", folder=attachment)
    return answer


def _is_answer_name(name: str) -> bool:
    """Whether `name` is a plain `.json` name, on every system; `a:b` is a hidden stream."""
    if has_surrogate(name) or any(char in name for char in "/\\:\0"):
        return False
    return Path(name).suffix.lower() == ".json"


def _name(path: str) -> str:
    # A bare drive or share has no name.
    return Path(path).name or path


def _cut(text: str) -> str:
    return text if len(text) <= _MAX_TEXT else text[:_MAX_TEXT] + "…"
