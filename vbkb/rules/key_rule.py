"""Key rule: which dossier a folder belongs to and what the dossier is called (bracket rule).

Order per folder: known from the manifest, else path (exactly one key with the same type and
the same folder name, case exact; not if the identifier of the folder belongs to another
dossier), else identifier with number check (exactly one key carries the identifier, the number
is not empty and equal), else new. Two dossiers are never silently merged. A dossier belongs to
exactly one folder; `distribute` resolves the swap and the new folder on the name of a renamed one.

Pure: folders, keys and sources are passed in. The number is always recomputed by the name
rule from type and folder name, never from a stored field. The dossier name is only a marker;
a dossier is found via its dossier ID.
"""

import dataclasses
import enum
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path, PurePath
from typing import Protocol

from vbkb.base import rel_path_text
from vbkb.rules import name_rule

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)
# Forbidden in Windows folder names; dropped in the bracket.
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class Key(Protocol):
    """What the rule needs from the key of a dossier (`dossier_key.Key`)."""

    @property
    def dossier_id(self) -> str: ...

    @property
    def type(self) -> str | None: ...

    @property
    def path(self) -> Path | None: ...

    @property
    def folder_name(self) -> str | None: ...

    @property
    def folder_identifier(self) -> str | None: ...


@_fixed
class Folder:
    """A folder of the run: type, path below the root of its type, identifier (empty if the server
    supplies none). `known` is the dossier ID if the manifest names this path and the dossier
    lies under the remembered name. `was_read_last` is that dossier ID if its key carries the
    identifier of another folder: only a hint among several dossiers on this path. `path` is the
    full path; only a folder that has one can prove a rename."""

    type: str
    folder_name: str
    identifier: str | None = None
    known: str | None = None
    was_read_last: str | None = None
    path: Path | None = None


class Rule(enum.StrEnum):
    """How the assignment came about."""

    KNOWN = "known"
    REL_PATH = "rel_path"
    IDENTIFIER = "identifier"
    NEW = "new"
    OVERLOOKED = "overlooked"  # the dossier belongs to another folder in this run


@_fixed
class Assignment:
    """Result for a folder: the dossier ID (empty for new) and who keeps it.

    `owner` names, for `OVERLOOKED`, for the swap and for a renamed folder (both `NEW`), the folder
    the dossier belongs to.
    """

    rule: Rule
    dossier_id: str | None = None
    owner: str | None = None


# --- Assign -------------------------------------------------------------------------------------


def other_folder(remembered: str | None, identifier: str | None) -> bool:
    """Whether the identifier remembered in a key and the one on the server name two different
    folders; if one of them is missing, that is not known."""
    return bool(remembered and identifier and remembered != identifier)


def assign(folder: Folder, key: Iterable[Key], sources: Sequence[name_rule.Source]) -> Assignment:
    """The dossier of a folder by known, path, identifier with number check; else new.

    A key without type or folder name is never the dossier of a folder. Among several keys on
    the same path the one with the identifier of the folder counts, then the one read last;
    otherwise, and with several keys of the same identifier: new (do not guess). A folder whose
    identifier belongs to another dossier never gets the one that only has its path.
    """
    if folder.known:
        return Assignment(rule=Rule.KNOWN, dossier_id=folder.known)
    all_ = list(key)
    on_rel_path = [
        s
        for s in all_
        if _with_rel_path(s) and (s.type, s.folder_name) == (folder.type, folder.folder_name)
    ]
    with_identifier = [
        s for s in all_ if folder.identifier and s.folder_identifier == folder.identifier
    ]
    both = [s for s in on_rel_path if s in with_identifier]
    if len(both) == 1:
        return Assignment(rule=Rule.REL_PATH, dossier_id=both[0].dossier_id)
    if on_rel_path:
        if len(on_rel_path) > 1:
            on_rel_path = [s for s in on_rel_path if s.dossier_id == folder.was_read_last]
        if with_identifier or not on_rel_path:
            return Assignment(rule=Rule.NEW)
        return Assignment(rule=Rule.REL_PATH, dossier_id=on_rel_path[0].dossier_id)
    if len(with_identifier) != 1 or not _with_rel_path(with_identifier[0]):
        return Assignment(rule=Rule.NEW)
    remember = with_identifier[0]
    number = name_rule.split(folder.folder_name, sources, folder.type).number
    earlier = name_rule.split(remember.folder_name, sources, remember.type).number
    if number and number == earlier:
        return Assignment(rule=Rule.IDENTIFIER, dossier_id=remember.dossier_id)
    return Assignment(rule=Rule.NEW)


def _with_rel_path(key: Key) -> bool:
    return bool(key.type and key.folder_name)


def distribute(
    folder: Sequence[Folder],
    key: Iterable[Key],
    sources: Sequence[name_rule.Source],
    *,
    volume: Callable[[Path], object | None],
    seen: Sequence[Folder] = (),
) -> tuple[Assignment, ...]:
    """Assigns all folders of a run; a dossier belongs to exactly one folder.

    If several claim the same dossier, the known folder keeps it, otherwise the first of the
    listing; the others are overlooked (next run). Exception swap: if exactly one folder
    carries the remembered identifier and a folder with another identifier lies on the remembered
    path, the dossier follows the identifier, and the folder on the old path gets a new one.
    It also gets a new one if the folder of the dossier was only renamed (`_renamed_to`).
    `seen`: folders on the file store that are not part of the run; they only prove such a rename.
    `volume`: the volume of a path (`Locations.volume`).
    """
    all_ = list(key)
    per_id = {s.dossier_id: s for s in all_}
    result = [assign(o, all_, sources) for o in folder]
    place_per_dossier: dict[str, list[int]] = {}
    for place, assignment in enumerate(result):
        if assignment.dossier_id:
            place_per_dossier.setdefault(assignment.dossier_id, []).append(place)
    for dossier_id, places in place_per_dossier.items():
        if len(places) < 2:
            continue
        dossier = per_id.get(dossier_id)
        identifier = dossier.folder_identifier if dossier else None
        carrier = [i for i in places if result[i].rule is Rule.IDENTIFIER]
        age_rel_path = [
            i
            for i in places
            if result[i].rule in (Rule.KNOWN, Rule.REL_PATH)
            and folder[i].identifier
            and folder[i].identifier != identifier
        ]
        if identifier and len(carrier) == 1 and age_rel_path:
            holder, new = carrier[0], set(age_rel_path)
        else:
            known = [i for i in places if result[i].rule is Rule.KNOWN]
            holder, new = (known or places)[0], set()
        owner = folder[holder].folder_name
        for i in places:
            if i in new:
                result[i] = Assignment(rule=Rule.NEW, owner=owner)
            elif i != holder:
                result[i] = Assignment(rule=Rule.OVERLOOKED, dossier_id=dossier_id, owner=owner)
    for i, assignment in enumerate(result):
        # Not `KNOWN`: there the unchanged folder time says that it is still the same folder.
        if assignment.rule is Rule.REL_PATH:
            dossier = per_id[assignment.dossier_id]
            renamed = _renamed_to(folder[i], dossier, [*folder, *seen], all_, volume)
            if renamed is not None:
                result[i] = Assignment(rule=Rule.NEW, owner=renamed)
    return tuple(result)


def _renamed_to(
    here: Folder,
    dossier: Key,
    folder: Sequence[Folder],
    key: Sequence[Key],
    volume: Callable[[Path], object | None],
) -> str | None:
    """The name the folder of a dossier has now, if another folder lies on its path (`here`).

    Exactly one other folder of the type carries the remembered identifier; `folder` are those of
    the run and those only seen. It must lie on the volume where the dossier last had its folder:
    on another one the same identifier means a different folder. A second key with it proves
    nothing: it does not tell which of the two names is the newer one. If a dossier with another
    identifier (or none) was on the path of that folder before, the server only gave out its
    identifiers anew: no rename.
    """
    remembered = dossier.folder_identifier
    if not other_folder(remembered, here.identifier) or dossier.path is None:
        return None
    # The folder above: the folder itself can be a volume of its own.
    root = volume(dossier.path.parent)
    if root is None:
        return None
    places = {
        o.folder_name
        for o in folder
        if o.type == here.type
        and o.folder_name != here.folder_name
        and o.identifier == remembered
        and o.path is not None
        and volume(o.path.parent) == root
    }
    if len(places) != 1:
        return None
    (name,) = places
    if any(
        (s.type, s.folder_name) == (here.type, name) and s.folder_identifier != remembered
        for s in key
    ):
        return None
    return name


# --- Dossier name -------------------------------------------------------------------------------


def names(folder_path: PurePath, dossier_id: str) -> tuple[str, ...]:
    """The names of the bracket rule in their order.

    The last segment of the folder path; after it in brackets the parent folder on the
    server (directly under the volume root the drive letter or the share), without
    forbidden characters; last with the dossier ID. If nothing is left of the parent name, the
    second name is missing. All in composed Unicode form, whatever form the server has: a typed
    path opens no folder in decomposed form.
    """
    path = PurePath(folder_path)
    name = rel_path_text.normal(path.name)
    parent = path.parent.name or (name_rule.parts(path.parent.drive) or ("",))[-1]
    bracket = rel_path_text.normal(_FORBIDDEN.sub("", parent).strip(" ").rstrip(". "))
    with_parent = (f"{name} ({bracket})",) if bracket else ()
    return (name, *with_parent, f"{name} ({dossier_id})")


def dossier_name(folder_path: PurePath, dossier_id: str, occupied: Mapping[str, str | None]) -> str:
    """The first name of the bracket rule that no other dossier occupies.

    `occupied`: dossier name → dossier ID that lies under it (or already goes there in the same
    run); `None` for a dossier with an unreadable key. A dossier without a key occupies nothing and
    is not in it. Case does not count (Windows).
    """
    taken = {name.casefold(): holder for name, holder in occupied.items()}
    candidates = names(folder_path, dossier_id)
    for name in candidates:
        holder = taken.get(name.casefold(), dossier_id)
        if holder == dossier_id:
            return name
    return candidates[-1]


def fits(dossier_name_now: str, folder_path: PurePath, dossier_id: str) -> bool:
    """Whether the marker already fits: the name of the dossier is one of the names of the bracket
    rule (case irrelevant). Whether the type fits is checked by the caller at the dossier folder."""
    now = dossier_name_now.casefold()
    return any(now == name.casefold() for name in names(folder_path, dossier_id))
