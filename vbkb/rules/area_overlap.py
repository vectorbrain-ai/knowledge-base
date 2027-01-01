"""Rules of the permissions check: whether reading in gets to a folder, and whether a memory is open
to more people than the folder it was read from.

Pure: the ways from one folder to another and the rights come from outside, nothing is read here.
Which folders reading in leaves out is said by the name rule alone; it is not rebuilt here.
"""

import enum
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePath

from vbkb.base import access_rights
from vbkb.rules import name_rule

# --- Reading in --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """A folder on the way from a volume to another folder: its path from the volume, its
    identifier if known, and whether the account may not look at it."""

    rel_path: str
    identifier: str | None = None
    denied: bool = False


Way = Sequence[Step]
"""The folders from the volume (not included) down to the folder meant (included), in any order;
empty if both are the same folder."""


class Reach(enum.Enum):
    """What reading in a volume does with another folder."""

    READ = "read"
    SPARED = "spared"  # lies in the volume, but an exclusion or a lock keeps it out
    OUTSIDE = "outside"
    UNKNOWN = "unknown"


def kept_out(
    kind: str,
    way: Way,
    sources: Sequence[name_rule.Source],
    blocklist: Iterable[name_rule.Source],
) -> bool | None:
    """Whether the exclusions or locks of a volume of this type keep reading in from going this
    way; `None` if a lock by identifier may hit a folder that does not show its own."""
    checker = name_rule.checker(kind, PurePath(), sources, blocklist)
    if checker is None:
        return False
    if any(checker.match(step.rel_path, step.identifier) for step in way):
        return True
    return None if checker.lock_identifiers and any(step.denied for step in way) else False


def reach(
    kind: str,
    ways: Iterable[Way] | None,
    sources: Sequence[name_rule.Source],
    blocklist: Sequence[name_rule.Source],
) -> Reach:
    """What reading in does with a folder to which these ways lead from the volume; one open way is
    enough. `None`: the ways cannot be determined."""
    if ways is None:
        return Reach.UNKNOWN
    # The volume itself is always read: exclusions apply to what lies in it.
    kept = [kept_out(kind, way, sources, blocklist) if way else False for way in ways]
    if not kept:
        return Reach.OUTSIDE
    if False in kept:
        return Reach.READ
    return Reach.UNKNOWN if None in kept else Reach.SPARED


# --- Who may open the memory --------------------------------------------------------------------


class Doubt(enum.StrEnum):
    """Why a comparison of two folders stays open."""

    OWNER = "owner"  # an entry for the owner, who is not known
    KINDS = "kinds"  # local accounts here, those of a server there
    CREATOR_GROUP = "creator_group"  # an entry for the group of whoever creates a folder
    ORDER = "order"  # refused at the memory too, but only after others are let in
    FILES = "files"  # may list the original, but the right is not passed on to the files


@dataclass(frozen=True)
class Comparison:
    """A memory against a folder read into it. `uncovered`: may open the memory, but not the folder;
    `not_refused`: expressly refused at the folder, but not at the memory; `doubts`: what cannot be
    decided, with whom it concerns."""

    uncovered: tuple[access_rights.Reader, ...] = ()
    not_refused: tuple[access_rights.Reader, ...] = ()
    doubts: tuple[tuple[Doubt, access_rights.Reader], ...] = ()

    @property
    def violated(self) -> bool:
        return bool(self.uncovered or self.not_refused)


def compared(memory: access_rights.Rights, original: access_rights.Rights) -> Comparison:
    """Whether only those get into the memory who also get into the original. By the entries alone:
    who belongs to which group is not known."""
    if not memory.readers:
        return Comparison()
    uncovered: list[access_rights.Reader] = []
    not_refused: list[access_rights.Reader] = []
    doubts: list[tuple[Doubt, access_rights.Reader]] = []
    names = replace(original, readers=original.names_only)
    files_too = replace(
        original, readers=tuple(one for one in original.readers if one not in original.partly)
    )
    for reader in memory.readers:
        if access_rights.covered(reader, original):
            if (
                reader not in memory.names_only
                and access_rights.covered(reader, names)
                and not access_rights.covered(reader, files_too)
            ):
                doubts.append((Doubt.FILES, reader))
        elif reader.identity == access_rights.OWNER_RIGHTS:
            doubts.append((Doubt.OWNER, reader))
        elif reader.identity == access_rights.CREATOR_GROUP:
            doubts.append((Doubt.CREATOR_GROUP, reader))
        elif _other_kind(reader, original):
            doubts.append((Doubt.KINDS, reader))
        else:
            uncovered.append(reader)
    for reader in original.denied:
        if reader.identity == access_rights.OWNER_RIGHTS:
            doubts.append((Doubt.OWNER, reader))
        elif access_rights.gets_everywhere(reader) or reader in uncovered:
            continue
        elif access_rights.refused(reader, memory):
            at_original = access_rights.let_in_before(reader, original)
            before = access_rights.let_in_before(reader, memory)
            first = tuple(one for one in before if one not in at_original)
            if access_rights.covered(reader, access_rights.Rights(first, ())):
                not_refused.append(reader)
            elif first:
                doubts.append((Doubt.ORDER, reader))
        elif _other_kind(reader, memory):
            doubts.append((Doubt.KINDS, reader))
        else:
            not_refused.append(reader)
    if memory.entries and memory.entries == original.entries:
        # The same access list lets the same people in, whatever its entries look like one by one.
        # Open stays only for whom a placeholder stands.
        open_ = (Doubt.OWNER, Doubt.CREATOR_GROUP)
        return Comparison(doubts=tuple(one for one in doubts if one[0] in open_))
    return Comparison(tuple(uncovered), tuple(not_refused), tuple(doubts))


def differs(folder: access_rights.Rights, above: access_rights.Rights) -> bool:
    """Whether other readers may open the folder than the one above it, others are refused, a
    refusal comes after others, or others get only the names. Beyond that the order of the entries
    does not matter."""
    return _identities(folder) != _identities(above)


def same_entered(one: access_rights.Rights, other: access_rights.Rights) -> bool:
    """Whether the same are let in and refused at both, whatever the order and the reach."""
    return _identities(one)[:2] == _identities(other)[:2]


def _identities(rights: access_rights.Rights) -> tuple[set[str] | set[tuple[str, str]], ...]:
    return (
        {reader.identity for reader in rights.readers},
        {reader.identity for reader in rights.denied},
        {(first.identity, then.identity) for first, then in rights.late},
        {reader.identity for reader in rights.names_only},
    )


def _other_kind(reader: access_rights.Reader, rights: access_rights.Rights) -> bool:
    """Whether all entries there are of the other kind (server list against local mode)."""
    kinds = {access_rights.of_a_list(one) for one in (*rights.readers, *rights.denied)}
    return bool(kinds) and access_rights.of_a_list(reader) not in kinds
