"""Taking back the mobile uploads of an identifier since a point in time ("stolen phone" route).

Every successful upload of this identifier (compared like the latch, across all channels) whose
attempt did not begin before that point:

- **unchanged** (checksum as at upload) → moved via `file_store.remove` to
  `<log folder>\\mobile_upload\\quarantine\\<time>\\`; if a file of the same name is already there,
  into the subfolder numbered by its attempt. Nothing is overwritten.
- **changed** (edited at the workstation) → stays where it is, only listed.
- **missing** (already removed, moved, deleted, or under no volume any more) → only listed.

Blocking the identifier (config) is done by the command beforehand; here things are only read
and moved. The quarantine folder is created only when something has to go into it.
"""

import dataclasses
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb.addons.mobile_upload import intake, key
from vbkb.addons.questions import latch
from vbkb.base import clock
from vbkb.config import locations
from vbkb.storage import file_store, ledger


@dataclasses.dataclass(frozen=True, kw_only=True)
class Result:
    """What the take-back did: the quarantine folder of this run, the removed uploads with their new
    location, the changed ones and the missing ones."""

    folder: Path
    remove: tuple[tuple[intake.Storage, Path], ...] = ()
    change: tuple[intake.Storage, ...] = ()
    missing: tuple[intake.Storage, ...] = ()


def quarantine(log_folder: Path, moment: datetime) -> Path:
    """The quarantine folder of a take-back at this point in time (not created)."""
    return Path(log_folder) / key.ADDON / key.QUARANTINE / moment.strftime(key.QUARANTINE_TIME)


def take_back(round_: Any, book: ledger.Ledger, identifier: str, since: datetime) -> Result:
    """Takes back the uploads of the identifier since `since` (see above). If the file store is not
    reachable: `domain.Environment`; whatever was removed up to then stays removed."""
    search = latch.identifier(identifier)
    folder = quarantine(round_.start.log_folder, clock.now())
    volumes = locations.compose(round_)
    out: list[tuple[intake.Storage, Path]] = []
    change: list[intake.Storage] = []
    missing: list[intake.Storage] = []
    for storage in intake.storage(book):
        if latch.identifier(storage.identifier) != search or storage.time < since:
            continue
        target = Path(storage.target)
        volume = volumes.volume(target)
        if volume is None or file_store.file_under(volume.path, target) is None:
            missing.append(storage)
        elif file_store.checksum_read(target) != storage.checksum:
            change.append(storage)
        else:
            out.append((storage, _remove(target, folder, storage.id, volume.path)))
    return Result(folder=folder, remove=tuple(out), change=tuple(change), missing=tuple(missing))


def _remove(target: Path, folder: Path, number: int, root: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    try:
        return file_store.remove(target, folder, root=root)
    except file_store.TargetPresent:
        under = folder / str(number)
        under.mkdir()
        return file_store.remove(target, under, root=root)
