"""The working copy of a dossier session under `<work_dir>\\running\\session\\<dossier ID>\\`.

The AI session works in it, not in the dossier: it contains the dossier's current AI files
and the core document extract `core_documents.md`, beside it under `core_texts\\` the whole texts
of which the extract holds only the beginning or nothing. Every session begins with an empty or
freshly filled copy; whatever an aborted session (power failure) left in it does not count
and is discarded on creation. After the session the copy is always discarded. Everything under
`running\\` may go as soon as no process is running.

The folder is named after the dossier ID, never after the number; without a dossier ID there
is no copy.
"""

import dataclasses
import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path

from vbkb.base import files
from vbkb.storage import dossier_key

RUNNING = "running"
FOLDER = "session"
CORE_DOCUMENTS = "core_documents.md"
TEXTS = "core_texts"
BYTE_PER_KB = 1024

NONE_DOCUMENT = "No document of the dossier is a core document."
_NOT_INCLUDE = "## Not included"

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class ExtractDocument:
    """A core document for the extract: name, path in the case (source) and its whole text."""

    name: str
    rel_path: str
    text: str


@_fixed
class Extract:
    """What went into the extract (names in the order of submission) and what no longer fit."""

    path: Path
    include: tuple[str, ...]
    not_include: tuple[str, ...]


def folder(work_dir: Path, dossier_id: str | None) -> Path:
    """The folder of the copy of this dossier; without a valid dossier ID `ValueError`."""
    if not isinstance(dossier_id, str) or dossier_key.DOSSIER_ID.fullmatch(dossier_id) is None:
        raise ValueError(f"no dossier ID for a working copy: {dossier_id!r}"[:200])
    return Path(work_dir) / RUNNING / FOLDER / dossier_id


def create(
    work_dir: Path, dossier_id: str | None, content: Mapping[str, bytes | str] | None = None
) -> Path:
    """Creates the copy anew, with `content` (path under the folder with `/` → content); an
    existing one is discarded completely beforehand. All or nothing: if filling fails, no
    half copy remains."""
    target = folder(work_dir, dossier_id)
    discard(work_dir, dossier_id)
    os.makedirs(files.long(target.parent), exist_ok=True)
    files.folder_create(target, content or {})
    return target


def discard(work_dir: Path, dossier_id: str | None) -> bool:
    """Deletes the copy together with its content; `False` if there was none. If something in it
    cannot be deleted (it is still open), that is an `OSError`; the copy may go as soon as no
    process is running."""
    copy = folder(work_dir, dossier_id)
    if not os.path.lexists(files.long(copy)):
        return False
    shutil.rmtree(files.long(copy))
    return True


def extract_write(
    work_dir: Path,
    dossier_id: str | None,
    documents: Sequence[ExtractDocument],
    *,
    beginning_char: int,
    upper_limit_kb: int,
) -> Extract:
    """Writes the core document extract as `core_documents.md` into the copy of the dossier.

    `documents` come in the order of their rank. Of each the beginning (`beginning_char`
    characters) is included until the upper limit is reached (beginnings in UTF-8, 1 KB = 1024
    bytes); a document whose beginning no longer fits is skipped — a smaller one behind it can
    still get in — and appears only by name under "Not included". What is not complete in the
    extract lies whole under `core_texts\\<rank>.txt`, and the extract names that file. Without
    documents the extract is still created, with `NONE_DOCUMENT`. If the copy is missing, its
    folder is created; an existing one stays untouched.
    """
    if type(upper_limit_kb) is not int or upper_limit_kb <= 0:
        raise ValueError(f"upper limit in KB must be a positive number: {upper_limit_kb!r}")
    copy = folder(work_dir, dossier_id)
    free = upper_limit_kb * BYTE_PER_KB
    include: list[str] = []
    skipped: list[str] = []
    parts = ["# Core documents\n"]
    remainder: list[str] = []
    os.makedirs(files.long(copy), exist_ok=True)
    for rank, document in enumerate(documents, start=1):
        beginning = document.text[:beginning_char]
        size = len(beginning.encode("utf-8", "backslashreplace"))
        fits = size <= free
        whole = "Complete below."
        if not fits or beginning != document.text:
            # Named after the rank: a document name may hold anything, also a path.
            name = f"{rank:02d}.txt"
            os.makedirs(files.long(copy / TEXTS), exist_ok=True)
            files.write_text(copy / TEXTS / name, document.text)
            whole = f"`{TEXTS}/{name}` ({len(document.text)} characters)"
            if fits:
                whole = f"Whole text: {whole}"
        if fits:
            free -= size
            include.append(document.name)
            parts.append(
                f"## {document.name}\n\nSource: {document.rel_path}\n{whole}\n\n{beginning}\n"
            )
        else:
            skipped.append(document.name)
            remainder.append(f"- {document.name}: {whole}\n")
    if not documents:
        parts.append(f"{NONE_DOCUMENT}\n")
    if remainder:
        parts.append(f"{_NOT_INCLUDE}\n\n{''.join(remainder)}")
    target = copy / CORE_DOCUMENTS
    files.write_text(target, "\n".join(parts))
    return Extract(path=target, include=tuple(include), not_include=tuple(skipped))
