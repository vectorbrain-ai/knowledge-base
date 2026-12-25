"""File and folder names made from text that comes out of a mail."""

import os
import re
import unicodedata
from pathlib import Path

# Windows reserves these names with any extension.
_RESERVED = re.compile(r"(CON|PRN|AUX|NUL|(COM|LPT)[1-9¹²³])(\..*)?", re.IGNORECASE)


def safe_name(name: str, length: int) -> str:
    """`name` as a single file name of at most `length` characters; the extension survives."""
    name = _clean(name).strip("._") or "unnamed"
    short = _shorten(name, length)
    if _RESERVED.fullmatch(short):
        short = "_" + _shorten(name, length - 1)
    return short


def safe_title(text: str, length: int) -> str:
    """`text` as part of a folder name, cut at the end; empty if it has no letter or digit."""
    return _clean(text).strip("._-")[:length].rstrip("._-")


def _clean(text: str) -> str:
    # NFC first: a decomposed umlaut would otherwise lose its dots.
    return re.sub(r"(?:[^\w.-]|_)+", "_", unicodedata.normalize("NFC", text))


def _shorten(name: str, length: int) -> str:
    if len(name) <= length:
        return name
    stem, extension = os.path.splitext(name)
    room = length - len(extension)
    if extension and room > 0:
        return stem[:room].rstrip("._") + extension
    return name[:length].rstrip("._")


def free_path(path: Path) -> Path:
    """`path`, or with `_2`, `_3` … before the extension if something is already there."""
    # A folder has no extension: the dot in `offer_v1.2` belongs to its name.
    stem, extension = (path.name, "") if path.is_dir() else (path.stem, path.suffix)
    free, number = path, 1
    while os.path.lexists(free):
        number += 1
        free = path.with_name(f"{stem}_{number}{extension}")
    return free
