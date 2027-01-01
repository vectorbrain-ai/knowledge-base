"""Paths in foreign text: volume, absolute, notation with `/`.

Pure calculation over a text (setting, template, answer of the AI), without file access and
the same on every operating system: under Linux too a Windows path must be recognized, for
instance to reject it. The knowledge of what Windows paths look like is only here (and in
`files`/`long_rel_path` for the access itself).
"""

import hashlib
import os
import re
import unicodedata
from collections.abc import Iterable
from pathlib import PurePosixPath, PureWindowsPath

PathLike = str | os.PathLike[str]
# Between a container (archive, mail) and what lies in it: `<archive> › <path in the archive>`.
ARCHIVE_SEPARATOR = " › "
# A name may have 255 (Windows characters, Linux bytes); writing atomically needs some of them.
NAME_MAX_BYTES = 230
FORBIDDEN_IN_FILE_NAMES = re.compile(r'[\x00-\x1f<>:"/\\|?*]')
_EXTENSION_MAX_CHAR = 10


def file_name(text: str) -> str:
    """The text as a name that every operating system can carry; empty if nothing is left. A name
    that is too long is cut before its extension."""
    name = FORBIDDEN_IN_FILE_NAMES.sub("_", text).strip().rstrip(". ")
    if not too_long(name):
        return name
    _, point, extension = name.rpartition(".")
    end = point + extension if len(extension) <= _EXTENSION_MAX_CHAR else ""
    return shortened(name.removesuffix(end), end)


def own_name(name: str, source: str, end: str = "") -> str:
    """The name itself if every operating system can carry it. One that `file_name` has to clean or
    cut carries a piece of the checksum of `source` before its `end`, and so stays different from
    the names of other sources."""
    cleaned = file_name(name)
    if cleaned == name:
        return name
    mark = hashlib.sha256(_as_bytes(source)).hexdigest()[:8]
    return shortened(cleaned.removesuffix(end), f" ~{mark}{end}")


def too_long(name: str) -> bool:
    return len(_as_bytes(name)) > NAME_MAX_BYTES


def shortened(text: str, end: str) -> str:
    """The text, cut so that it fits into a file name together with `end`."""
    room = NAME_MAX_BYTES - len(_as_bytes(end))
    return _as_bytes(text)[:room].decode("utf-8", "ignore").rstrip(". ") + end


def _as_bytes(text: str) -> bytes:
    return text.encode("utf-8", "surrogatepass")  # a Windows name may hold a lone surrogate


def normal(text: str) -> str:
    """The text in composed Unicode form; a Mac may store "ü" as "u" plus a combining mark. Only
    to compare and to display, never to open a file: the server knows the name in its own form."""
    return unicodedata.normalize("NFC", text)


def comparable(text: str) -> str:
    """The text for a comparison in which neither case nor Unicode form counts."""
    return normal(normal(text).casefold())  # casefold can decompose again


def comparable_all(texts: Iterable[str]) -> tuple[str, ...]:
    """Every text as `comparable`, in the same order; equal and empty ones stay."""
    return tuple(comparable(text) for text in texts)


def comparable_words(words: Iterable[str]) -> tuple[str, ...]:
    """The words of a list as `comparable`, without spaces around them, each once; empty ones are
    dropped."""
    return tuple(dict.fromkeys(comparable(word.strip()) for word in words if word.strip()))


def volume(text: PathLike) -> str:
    """Volume of a Windows path ("C:", with a network path `\\\\computer\\share`); empty if the path
    has none."""
    return PureWindowsPath(text).drive


def network_path(text: PathLike) -> bool:
    """A network path (computer and share instead of drive letter, also written with `/`)."""
    return len(volume(text)) > 2


def absolute(text: PathLike) -> bool:
    """Absolute in Windows or POSIX form (`C:\\…`, `\\\\computer\\share\\…`, `/…`);
    "C:a" is not."""
    return PureWindowsPath(text).is_absolute() or PurePosixPath(text).is_absolute()


def beneath(text: PathLike) -> bool:
    """Whether a path names something below its folder: not empty, no volume or root before it, no
    `..`, in either form."""
    # `storage.dossier_sheets._parts` is kept apart: it cleans names Windows does not allow instead
    # of refusing them, and a `\` is part of a name there.
    path = PureWindowsPath(text)
    return bool(path.parts) and not path.anchor and ".." not in path.parts


def with_slash(text: PathLike) -> str:
    """The path in Windows reading, written with `/` (`C:\\a\\b` → `C:/a/b`)."""
    return PureWindowsPath(text).as_posix()
