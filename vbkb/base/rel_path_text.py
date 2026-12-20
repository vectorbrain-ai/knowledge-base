"""Paths in foreign text: volume, absolute, notation with `/`.

Pure calculation over a text (setting, template, answer of the AI), without file access and
the same on every operating system: under Linux too a Windows path must be recognized, for
instance to reject it. The knowledge of what Windows paths look like is only here (and in
`files`/`long_rel_path` for the access itself).
"""

import os
from pathlib import PurePosixPath, PureWindowsPath

PathLike = str | os.PathLike[str]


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


def with_slash(text: PathLike) -> str:
    """The path in Windows reading, written with `/` (`C:\\a\\b` → `C:/a/b`)."""
    return PureWindowsPath(text).as_posix()
