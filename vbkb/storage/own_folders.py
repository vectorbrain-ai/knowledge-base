"""The program's own folders on the volumes: memory, work folder, log folder and inbox.

The memory may lie in the share that is read in. So that the program never reads itself in, its own
folders count as locked wherever `storage.blocklist` counts, without an entry by a person:
`blocklist` gives the locks of the person and those of the program for one volume, both in the form
of `storage.blocklist`. Whoever needs the locks of a volume asks here, never the setting alone.

A folder is recognized by its path and, over the server, also under another name (drive letter,
share, short name, link), under Linux also over a mount of its own, by the mount table. If the
server does not answer and the path alone does not show it, nobody knows whether the volume holds an
own folder: `domain.Environment`, never "none". Only the inbox stops nothing: if it is gone, its
path alone counts. A typing error there must not stop the program, and an inbox that was read in is
cleaned up as soon as it is recognized again.

The locks carry the path alone, no identifier: that one may also be the identifier of a real folder
(on another file system, in an old dossier key), whose texts would go. So a junction in the volume
to an own folder is not left out; the permissions check reports it.
"""

import os
import weakref
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import access_rights, files, log
from vbkb.config import locations, settings
from vbkb.storage import file_store

# Stands for "something in this folder"; no such file is needed.
_ANY = "vbkb-own-folder"

_log = log.logger(__name__)


class _Answers:
    """What the server said in a round, by volume and own folder: reading in asks for every case
    anew. A refusal is not kept."""

    def __init__(self, round_: settings.Settings) -> None:
        self.round = weakref.ref(round_)
        self.places: dict[tuple[Path, Path], tuple[str, ...]] = {}
        self.inbox_gone: bool | None = None  # None: not asked yet


_answers: list[_Answers] = []  # only those of the latest round


def blocklist(
    round_: settings.Settings, kind: str, root: Path, *, sure: bool = True
) -> list[dict[str, Any]]:
    """The locks for the volume `root` of the type `kind`: `storage.blocklist` and the own folders
    on this volume; `sure` as in `own`."""
    return [*round_.value("storage.blocklist"), *own(round_, kind, root, sure=sure)]


def own(
    round_: settings.Settings, kind: str, root: Path, *, sure: bool = True
) -> list[dict[str, Any]]:
    """The own folders on the volume `root` as locks of the type `kind`. If it cannot be told
    whether one lies there: `Environment`; with `sure=False`, for callers that read nothing in, only
    those that can be told, and for the inbox always."""
    root = Path(root)
    location = locations.compose(round_)
    places: dict[str, None] = {}
    for folder, is_inbox in _folders(location):
        try:
            if not (is_inbox and _inbox_gone(round_, folder)):
                places.update(dict.fromkeys(_asked(round_, root, folder)))
                continue
        except domain.Environment:
            if sure and not is_inbox and _by_path(root, folder) is None:
                raise
        by_path = _by_path(root, folder)
        if by_path is not None:
            places[by_path] = None
    return [
        {"type": kind, "rel_path": rel_path, "identifier": ""}
        for rel_path in places
        if rel_path  # a volume cannot be locked as a whole; `vbkb check` names one in the memory
    ]


def lies_in(folder: Path, outer: Path) -> bool:
    """Whether `folder` is `outer` or lies in it, also under another name; by the path alone if the
    server does not answer."""
    try:
        return bool(tuple(_places(Path(outer), Path(folder))))
    except domain.Environment:
        return _by_path(Path(outer), Path(folder)) is not None


def own_by_path(location: locations.Locations, kind: str, root: Path) -> list[dict[str, Any]]:
    """Like `own`, by the paths alone, without asking the server."""
    found = (_by_path(Path(root), folder) for folder, _ in _folders(location))
    return [{"type": kind, "rel_path": path, "identifier": ""} for path in found if path]


def _folders(location: locations.Locations) -> Iterator[tuple[Path, bool]]:
    """The own folders and whether it is the inbox; one that is not entered yet lies nowhere. The
    inbox usually lies in the memory and is left out with it; the others always count. A new own
    folder also belongs into `send.blocked` (add-on questions)."""
    for folder in (location.memory, location.work_dir, location.log_folder):
        if folder.is_absolute():
            yield folder, False
    inbox, memory = location.inbox, location.memory
    in_memory = memory.is_absolute() and _by_path(memory, inbox) is not None
    if inbox.is_absolute() and not in_memory:
        yield inbox, True


def _of(round_: settings.Settings) -> _Answers:
    if not _answers or _answers[0].round() is not round_:
        _answers[:] = [_Answers(round_)]
    return _answers[0]


def _inbox_gone(round_: settings.Settings, inbox: Path) -> bool:
    """Whether the inbox and the folder above it are gone; asked and logged once per round, because
    a server that is gone answers slowly."""
    answers = _of(round_)
    if answers.inbox_gone is None:
        try:
            _require_answer(inbox)
            answers.inbox_gone = False
        except domain.Environment as error:
            answers.inbox_gone = True
            _log.warning(
                "Inbox (machine.exchange): %s. If it lies on a volume under another name, it is "
                "read in until it is there again.",
                log.error_text(error),
            )
    return answers.inbox_gone


def _asked(round_: settings.Settings, root: Path, folder: Path) -> tuple[str, ...]:
    """`_places`, asked once per round."""
    places = _of(round_).places
    if (root, folder) not in places:
        places[(root, folder)] = tuple(_places(root, folder))
    return places[(root, folder)]


def _places(outer: Path, folder: Path) -> Iterator[str]:
    """The paths of `folder` from `outer`, one for every way there (empty: it is `outer`). None: it
    lies elsewhere."""
    above = list(file_store.folders_to((outer,), folder / _ANY / _ANY))
    for here in above:
        if here.path.name == _ANY:  # every way begins with what stands for "in the folder"
            rel_path = here.path.parent.relative_to(outer)
            yield rel_path.as_posix() if rel_path.parts else ""
    if not above:
        by_mount = access_rights.path_by_mount(outer, folder)
        if by_mount is None:
            _require_answer(folder)
        else:
            yield by_mount


def _require_answer(folder: Path) -> None:
    """`folders_to` takes a folder on a drive or a server that is gone for a missing one. Then it
    would be wrong to say that it lies elsewhere: `Environment`. A folder that is not created yet
    shows by the one above it; the root would not do, under Linux it always answers."""
    for place in (folder, folder.parent):
        try:
            os.stat(files.long(place))
            return
        except PermissionError:
            return
        except OSError as error:
            last = error
    raise domain.Environment(f"Not reachable: {folder} ({log.error_text(last)})") from last


def _by_path(outer: Path, folder: Path) -> str | None:
    """The path of `folder` from `outer` by the names alone; `None` if it lies elsewhere."""
    # Related to `tasks.permissions_check._by_name`, which also resolves links: that needs the
    # server, and here it is the answer for when the server gives none.
    root, place = (Path(os.path.abspath(path)) for path in (outer, folder))
    if not place.is_relative_to(root):
        return None
    rel_path = place.relative_to(root)
    return rel_path.as_posix() if rel_path.parts else ""
