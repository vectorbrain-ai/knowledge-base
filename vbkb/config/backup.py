"""Backups of the settings: a copy of the config and its base, with a comment.

This module alone knows where they lie, what they are called and how they are built:

    <location>/<YYYY-MM-DD-HHMMSS>/files/...      the files as they were
    <location>/<YYYY-MM-DD-HHMMSS>/comment.txt    one line of text (UTF-8), may be empty

**Location:** beside the config folder, not inside it: the whole folder `locations.CONFIGURATION`
is also read as one by others, who would take a copy in it for settings in use. Every config folder
in there has a folder of its own for its backups.

**What is copied** (`present`): the config itself and, if it lies in the same folder, its base. No
other file there, so neither passwords nor a second config; `read` too takes only these two from a
backup, whatever else lies in it. A base in another folder may belong to several computers: it is
not copied (`outside_base`), and a backup is always read together with the one of today.

A backup appears as a whole or not at all (`files.folder_create`) and never replaces another one.
Nothing here deletes one. A backup belongs to the config whose file name it holds: that of another
config in the same folder is unknown here. A name that comes from outside only counts if it is
exactly the name of an existing backup of this config (`_folder`).

The settings files themselves are only written by `write.restore`; `read` says what it needs.
"""

import contextlib
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files
from vbkb.config import load, locations

FOLDER_ENDING = "_backups"
FILES = "files"
COMMENT = "comment.txt"
COMMENT_MAX = 500

_NAME_FORMAT = "%Y-%m-%d-%H%M%S"
_NAME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{6}")


@dataclass(frozen=True)
class Backup:
    """One backup in the list; `name` is that of its folder."""

    name: str
    time: datetime
    comment: str


@dataclass(frozen=True)
class Content:
    """What `backup` would bring back: `files`, by name, belong beside the config. `raw` is the
    content of its config as `load.evaluate` takes it, together with the path `config`: a base in
    the backup counts there instead of the one of today."""

    backup: Backup
    config: Path
    raw: dict[str, Any]
    files: dict[str, bytes]


def location(config: Path) -> Path:
    """The folder with the backups of this config; it need not exist yet."""
    folder = Path(os.path.abspath(config)).parent
    if _same_name(folder.parent.name, locations.CONFIGURATION):
        whole = folder.parent
        return whole.parent / f"{whole.name}{FOLDER_ENDING}" / folder.name
    return folder.parent / f"{folder.name}{FOLDER_ENDING}"


def backups(config: Path) -> tuple[Backup, ...]:
    """All backups of this config, newest first; also one that is damaged, which only `read`
    notices."""
    place = location(config)
    try:
        names = os.listdir(files.long(place))
    except FileNotFoundError:
        return ()
    found = []
    for name in sorted(names, reverse=True):
        time = _time(name)
        if time is not None and _is_of(config, place / name):
            found.append(Backup(name, time, _comment_read(place / name / COMMENT)))
    return tuple(found)


def present(config: Path) -> dict[str, bytes]:
    """The files a backup would hold now, by name."""
    config = Path(os.path.abspath(config))
    found = {config.name: files.read_bytes(config)}
    base = load.base_file(config)
    if base is not None and _is_beside(base, config):
        found.setdefault(base.name, files.read_bytes(base))
    return {name: data for name, data in found.items() if data is not None}


def create(config: Path, content: Mapping[str, bytes], comment: str) -> Backup:
    """Creates a backup of `content` (from `present`). If there is one of this second already, it
    gets the next free one."""
    place = location(config)
    os.makedirs(files.long(place), exist_ok=True)
    comment = _one_line(comment)
    parts: dict[str, bytes | str] = {f"{FILES}/{name}": data for name, data in content.items()}
    time = clock.now().replace(microsecond=0)
    while True:
        name = time.strftime(_NAME_FORMAT)
        try:
            files.folder_create(place / name, {**parts, COMMENT: comment})
        except FileExistsError:
            time += timedelta(seconds=1)
        else:
            return Backup(name, time, comment)


def comment_write(config: Path, name: str, comment: str) -> str:
    """Sets the comment of a backup and returns it as it stands there now: in one line, at most
    `COMMENT_MAX` characters. Unknown name: `LookupError`."""
    comment = _one_line(comment)
    files.write_text(_folder(config, name) / COMMENT, comment)
    return comment


def read(config: Path, name: str) -> Content:
    """What the backup `name` would bring back. Unknown name: `LookupError`; damaged:
    `RunImpossible` or `OSError`. Whether its values are valid is not checked here."""
    config = Path(os.path.abspath(config))
    folder = _folder(config, name) / FILES
    own = folder / config.name
    found = {config.name: _held(own)}
    raw = files.read_json(own)
    if not isinstance(raw, dict):
        raise domain.RunImpossible(f"Not a JSON object: {own}")
    base = load.base_file(own)
    if base is not None:
        # A name without a folder counts from the config, not from its copy.
        if base.is_relative_to(folder):
            base = config.parent / base.relative_to(folder)
        if _is_beside(base, config):
            found.setdefault(base.name, _held(folder / base.name))
            base = folder / base.name
        raw = {**raw, load.BASE: str(base)}
    chosen = Backup(name, _time(name), _comment_read(folder.with_name(COMMENT)))
    return Content(backup=chosen, config=own, raw=raw, files=found)


def outside_base(config: Path) -> Path | None:
    """The base of the config if it lies in another folder and so is in no backup."""
    base = load.base_file(Path(os.path.abspath(config)))
    return None if base is None or _is_beside(base, config) else base


# --- Files ------------------------------------------------------------------------------------


def _held(file: Path) -> bytes:
    """The content of a file that belongs to a backup."""
    data = files.read_bytes(file)
    if data is None:
        raise domain.RunImpossible(f"The backup {file.parent.parent} holds no {file.name}")
    return data


def _is_same(one: Path, other: Path) -> bool:
    """Whether both name the same file, by path or on the disk (link, other spelling)."""
    if os.path.normcase(os.path.abspath(one)) == os.path.normcase(os.path.abspath(other)):
        return True
    with contextlib.suppress(OSError):
        return os.path.samefile(files.long(one), files.long(other))
    return False


def _is_beside(file: Path, config: Path) -> bool:
    return _is_same(file.parent, Path(config).parent)


def _same_name(one: str, other: str) -> bool:
    return os.path.normcase(one) == os.path.normcase(other)


# --- Names and comments -----------------------------------------------------------------------


def _time(name: str) -> datetime | None:
    """When the backup was made, from its name; none if this is no name of a backup."""
    if not _NAME.fullmatch(name):
        return None
    try:
        return datetime.strptime(name, _NAME_FORMAT)
    except ValueError:
        return None


def _folder(config: Path, name: str) -> Path:
    """The folder of an existing backup of this config. The name may come from outside: only one in
    exactly the own form leads anywhere, so never a path."""
    folder = location(config) / name if _time(name) is not None else None
    if folder is None or not _is_of(config, folder):
        raise LookupError(f"no such backup: {name!r}")
    return folder


def _is_of(config: Path, folder: Path) -> bool:
    """Whether the backup in `folder` holds the file of this config, readable or not."""
    return os.path.isfile(files.long(folder / FILES / Path(config).name))


def _one_line(text: str) -> str:
    return " ".join(text.split())[:COMMENT_MAX].rstrip()


def _comment_read(file: Path) -> str:
    """The comment; empty if there is none or it cannot be read. It may be edited by hand."""
    try:
        return _one_line(files.read_human_text(file) or "")
    except OSError:
        return ""
