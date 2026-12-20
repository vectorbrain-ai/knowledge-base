"""Long paths under Windows: the prefix `\\\\?\\`, so that paths from 260 characters work without
the setting `LongPathsEnabled` — at the company nobody changes the registry.

Small base module without further dependency, so that `storage.file_store` may use it too (it
must not import `base.files`). Under other systems every path stays unchanged.
"""

import os

PathLike = str | os.PathLike[str]

WINDOWS = os.name == "nt"

PREFIX = "\\\\?\\"
PREFIX_UNC = "\\\\?\\UNC\\"
LIMIT = 240  # below MAX_PATH (260) and the folder limit 248, with room for `\*` when listing


def long(path: PathLike, *, windows: bool | None = None) -> str:
    """Path with prefix for long paths (Windows), absolute, without `.`/`..`; else unchanged.

    `windows` replaces the switch `WINDOWS` (for the caller who keeps it himself).
    """
    text = os.fspath(path)
    if not (WINDOWS if windows is None else windows) or text.startswith(PREFIX):
        return text
    text = os.path.abspath(text)
    if text.startswith("\\\\"):
        return PREFIX_UNC + text[2:]
    return PREFIX + text


def long_if_necessary(path: PathLike) -> str:
    """Like `long`, but only for paths that come near the limit of 260 characters; shorter ones stay
    as they are (foreign programs and substitute places then see the caller's path too)."""
    text = os.fspath(path)
    if WINDOWS and len(os.path.abspath(text)) >= LIMIT:
        return long(text)
    return text
