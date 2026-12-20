"""Key rule: which dossier a folder belongs to and what the dossier is called (bracket rule).

Order per folder: known from the manifest, else path (exactly one key with the same type and
the same folder name, case exact), else identifier with number check (exactly one key
carries the identifier, the number is not empty and equal), else new. Two dossiers are never
silently merged. A dossier belongs to exactly one folder; `distribute` resolves the swap.

Pure: folders, keys and sources are passed in. The number is always recomputed by the name
rule from type and folder name, never from a stored field. The dossier name is only a marker;
a dossier is found via its dossier ID.
"""

import dataclasses
import enum
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import PurePath
from typing import Protocol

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
    def folder_name(self) -> str | None: ...

    @property
    def folder_identifier(self) -> str | None: ...


@_fixed
class Folder:
    """A folder of the run: type, path below the root of its type, identifier (empty if the server
    supplies none). `known` is the dossier ID if the manifest names this path and the dossier
    lies under the remembered name."""

    type: str
    folder_name: str
    identifier: str | None = None
    known: str | None = None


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

    `owner` names, for `OVERLOOKED` and for the swap (`NEW`), the folder that keeps the dossier.
    """

    rule: Rule
    dossier_id: str | None = None
    owner: str | None = None


# --- Assign -------------------------------------------------------------------------------------


def assign(folder: Folder, key: Iterable[Key], sources: Sequence[name_rule.Source]) -> Assignment:
    """The dossier of a folder by known, path, identifier with number check; else new.

    A key without type or folder name is never the dossier of a folder. Several keys on
    the same path or with the same identifier: new (do not guess).
    """
    if folder.known:
        return Assignment(rule=Rule.KNOWN, dossier_id=folder.known)
    all_ = list(key)
    on_rel_path = [
        s
        for s in all_
        if _with_rel_path(s) and (s.type, s.folder_name) == (folder.type, folder.folder_name)
    ]
    if len(on_rel_path) == 1:
        return Assignment(rule=Rule.REL_PATH, dossier_id=on_rel_path[0].dossier_id)
    if on_rel_path or not folder.identifier:
        return Assignment(rule=Rule.NEW)
    with_identifier = [s for s in all_ if s.folder_identifier == folder.identifier]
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
) -> tuple[Assignment, ...]:
    """Assigns all folders of a run; a dossier belongs to exactly one folder.

    If several claim the same dossier, the known folder keeps it, otherwise the first of the
    listing; the others are overlooked (next run). Exception swap: if exactly one folder
    carries the remembered identifier and a folder with another identifier lies on the remembered
    path, the dossier follows the identifier, and the folder on the old path gets a new one.
    """
    all_ = list(key)
    remember_identifier = {s.dossier_id: s.folder_identifier for s in all_}
    result = [assign(o, all_, sources) for o in folder]
    place_per_dossier: dict[str, list[int]] = {}
    for place, assignment in enumerate(result):
        if assignment.dossier_id:
            place_per_dossier.setdefault(assignment.dossier_id, []).append(place)
    for dossier_id, places in place_per_dossier.items():
        if len(places) < 2:
            continue
        identifier = remember_identifier.get(dossier_id)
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
    return tuple(result)


# --- Dossier name -------------------------------------------------------------------------------


def names(folder_path: PurePath, dossier_id: str) -> tuple[str, ...]:
    """The names of the bracket rule in their order.

    The last segment of the folder path; after it in brackets the parent folder on the
    server (directly under the volume root the drive letter or the share), without
    forbidden characters; last with the dossier ID. If nothing is left of the parent name, the
    second name is missing.
    """
    path = PurePath(folder_path)
    name = path.name
    parent = path.parent.name or (name_rule.parts(path.parent.drive) or ("",))[-1]
    bracket = _FORBIDDEN.sub("", parent).strip(" ").rstrip(". ")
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
