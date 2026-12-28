"""The working copy of a dossier session under `<work_dir>\\running\\session\\<dossier ID>\\`.

The AI session works in it, not in the dossier: under `core_texts\\` it contains the whole texts
of the core documents of which the job holds only the beginning or the name. Every session begins
with an empty or freshly filled copy; whatever an aborted session (power failure) left in it does
not count and is discarded on creation. After the session the copy is always discarded. Everything
under `running\\` may go as soon as no process is running.

The folder is named after the dossier ID, never after the number; without a dossier ID there
is no copy.
"""

import os
import shutil
from collections.abc import Mapping
from pathlib import Path

from vbkb import domain
from vbkb.base import files
from vbkb.storage import dossier_key

RUNNING = "running"
FOLDER = "session"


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


def texts_write(work_dir: Path, dossier_id: str | None, texts: Mapping[int, str]) -> None:
    """Writes whole texts of core documents into the copy of the dossier, each under its number
    (`domain.CORE_TEXT`). Without texts no folder."""
    copy = folder(work_dir, dossier_id)
    if texts:
        os.makedirs(files.long(copy / domain.CORE_TEXTS), exist_ok=True)
    for number, text in texts.items():
        files.write_text(copy / domain.CORE_TEXT.format(number), text)
