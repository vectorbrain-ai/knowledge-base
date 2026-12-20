"""Name rule: whether a folder of the file store is a case, free folder, collection folder,
locked or nothing, and how its name splits into type, number and display name.

Pure: the sources come as mappings with all fields of `storage.sources`, the blocklist
like `storage.blocklist`; nothing is read. Listing level by level is done by the caller
with the file store, here only the verdict per folder is made. The type comes from the
volume;
only without a type (or with an unknown one) does the pattern decide, the source with
the
lowest rank first.
"""

import dataclasses
import enum
import re
from collections.abc import Iterable, Mapping, Sequence
from pathlib import PurePath
from typing import Any, Protocol, TypeVar

from vbkb import domain
from vbkb.config import locations

UNKNOWN = "unknown"
STAR = "*"
DOUBLE_STAR = "**"

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)
_SEPARATOR = re.compile(r"[\\/]+")
_T = TypeVar("_T")

Source = Mapping[str, Any]


class Verdict(enum.StrEnum):
    """What a candidate on a volume or under a collection folder is."""

    CASE = "case"
    FREE_FOLDER = "free_folder"  # folder without case, recorded only as text
    WITHOUT_NUMBER = "without_number"  # not a case, silent; only the night reconcile names it


@_fixed
class Name:
    """A split folder name: type, number (with prefix, empty without a hit), display name."""

    type: str
    number: str | None
    name: str


@_fixed
class CollectionFolder:
    """A collection folder: the cases lie `depth` levels below it.

    `from_itself` is false if its year lies before `starting_at_year`; a request still
    finds a
    case in it.
    """

    depth: int
    only_known: bool
    from_itself: bool


class FolderImage(Protocol):
    """What the checker needs from a folder of the file store."""

    @property
    def path(self) -> PurePath: ...

    @property
    def identifier(self) -> str | None: ...


# --- Split names --------------------------------------------------------------------------------


def parts(rel_path: str) -> tuple[str, ...]:
    """The segments of a path; `/` and `\\` count the same, empty segments are dropped."""
    return tuple(part for part in _SEPARATOR.split(rel_path) if part)


def exclude_members(entry: str) -> tuple[str, ...]:
    """The segments of an entry in `exclude`, lowercase; `**` several times
    in a row counts as once."""
    members: list[str] = []
    for part in parts(entry):
        part = part.casefold()
        if not (part == DOUBLE_STAR and members and members[-1] == DOUBLE_STAR):
            members.append(part)
    return tuple(members)


def member_fits(pattern: str, name: str) -> bool:
    """Whether a folder name (lowercase) fits a segment that is not `**`."""
    return pattern == STAR or pattern == name


def exclude_match(pattern: Sequence[str], members: Sequence[str]) -> bool:
    """Whether an exclusion hits the path: the exclusion must fit the first segments,
    everything
    below is hit with it. `*` is exactly one folder name, `**` any number, also none."""
    if not pattern:
        return True
    header, remainder = pattern[0], pattern[1:]
    if header == DOUBLE_STAR:
        return any(
            exclude_match(remainder, members[starting_at:])
            for starting_at in range(len(members) + 1)
        )
    return (
        bool(members) and member_fits(header, members[0]) and exclude_match(remainder, members[1:])
    )


def source_from(sources: Iterable[Source], kind: str | None) -> Source | None:
    """The source of a type; none if the type does not exist."""
    return next((source for source in sources if source["type"] == kind), None)


def to_rank(sources: Iterable[Source]) -> list[Source]:
    """The sources by `order`, with equal rank in the order of the config."""
    return sorted(sources, key=lambda source: source["order"])


def split(folder_name: str, sources: Sequence[Source], kind: str | None = None) -> Name:
    """Type, number and display name of a folder; the last segment of the path is split.

    With a known type its pattern applies, and the type stays even without a hit. Without a
    type or
    with an unknown type the first source by rank whose pattern hits applies; otherwise
    `UNKNOWN`.
    """
    member = (parts(folder_name) or ("",))[-1]
    own = source_from(sources, kind) if kind is not None else None
    if own is not None:
        return _hit(member, own) or Name(type=own["type"], number=None, name=_display(member, own))
    for source in to_rank(sources):
        name = _hit(member, source)
        if name is not None:
            return name
    return Name(type=UNKNOWN, number=None, name=member.strip())


def _hit(member: str, source: Source) -> Name | None:
    """Split by the pattern of the source; without a pattern, without the group `number` or
    with an
    empty number no hit."""
    pattern = source["number_pattern"]
    if not pattern:
        return None
    expression = re.compile(pattern)
    if "number" not in expression.groupindex:
        return None
    hit = expression.match(member)
    if hit is None or not hit.group("number"):
        return None
    if "name" in expression.groupindex:
        remainder = hit.group("name") or ""
    else:
        remainder = member[hit.end() :]
    return Name(
        type=source["type"],
        number=source["key_prefix"] + hit.group("number"),
        name=_display(remainder, source),
    )


def _display(text: str, source: Source) -> str:
    if source["name_underscores"]:
        # Several spaces become one (golden master: `Nord__u` → "Nord u").
        text = " ".join(text.replace("___", " – ").replace("_", " ").split())
    return text.strip()


# --- Verdict per folder -------------------------------------------------------------------------


def collection_folder(name: str, source: Source) -> CollectionFolder | None:
    """The first collection folder rule of the source whose pattern hits at the start (case
    irrelevant)."""
    for rule in source["collection_folder"]:
        if not rule["pattern"]:
            continue
        hit = re.match(rule["pattern"], name, re.IGNORECASE)
        if hit is not None:
            return CollectionFolder(
                depth=rule["depth"],
                only_known=rule["only_known"],
                from_itself=not _before_starting_at_year(hit, rule["starting_at_year"]),
            )
    return None


def _before_starting_at_year(hit: re.Match[str], starting_at_year: int) -> bool:
    if not starting_at_year or "year" not in hit.re.groupindex:
        return False
    year = hit.group("year")
    return bool(year) and year.isdigit() and int(year) < starting_at_year


def classify(folder_name: str, source: Source) -> Verdict:
    """What a candidate is; collection folders and locks are checked by the caller beforehand.

    On the volume of an `only_text` source every folder is a free folder. Otherwise it is a
    case with a number, without a number depending on `without_number`.
    """
    if source["only_text"]:
        return Verdict.FREE_FOLDER
    if _hit((parts(folder_name) or ("",))[-1], source) is not None:
        return Verdict.CASE
    return {"as_case": Verdict.CASE, "general": Verdict.FREE_FOLDER}.get(
        source["without_number"], Verdict.WITHOUT_NUMBER
    )


def is_case_rel_path(kind: str, rel_path: str, sources: Sequence[Source]) -> bool:
    """Whether a path below the root of a type is a case or a free folder.

    A collection folder itself and its intermediate levels never, a folder without a number
    by
    `without_number`. Unknown type: yes, so that nothing is concealed. Before
    `starting_at_year`
    yes (a request finds it).
    """
    source = source_from(sources, kind)
    if source is None or source["only_text"]:
        return True
    members = parts(rel_path)
    if not members:
        return False
    rule = collection_folder(members[0], source)
    if rule is not None:
        if len(members) - 1 != rule.depth:
            return False
    elif len(members) != 1:
        return False
    return classify(members[-1], source) is not Verdict.WITHOUT_NUMBER


# --- Free folders -------------------------------------------------------------------------------


def unit(rule: Source, source: locations.Source, volume: locations.Volume, rel_path: str) -> Name:
    """Name and number of a free folder of the `only_text` source.

    On the first own volume it is named like its path, otherwise "<volume> – <path>"; the
    volume is named after its name in the config, without a name after its root folder.
    The number is the key prefix of the source before the name.
    """
    own = [vol for vol in source.volumes if vol.type == source.type]
    if own and volume == own[0]:
        name = rel_path
    else:
        name = f"{volume.name or volume.path.name} – {rel_path}"
    return Name(type=rule["type"], number=rule["key_prefix"] + name, name=name)


def without_duplicates(pairs: Iterable[tuple[str, _T]]) -> tuple[list[_T], list[str]]:
    """Per name (case irrelevant) only the first; plus the names of the skipped ones."""
    seen: set[str] = set()
    keep: list[_T] = []
    duplicate: list[str] = []
    for name, value in pairs:
        if name.casefold() in seen:
            duplicate.append(name)
        else:
            seen.add(name.casefold())
            keep.append(value)
    return keep, duplicate


# --- Order and find -----------------------------------------------------------------------------


def sort(cases: Iterable[domain.Case], sources: Sequence[Source]) -> list[domain.Case]:
    """The cases by type in the order of the sources (unknown last), within it the
    highest number first and folders without a number at the end of their block. Nothing is
    dropped."""
    rank = {source["type"]: place for place, source in enumerate(to_rank(sources))}

    def key(case: domain.Case) -> tuple[Any, ...]:
        figures = tuple(-int(z) for z in re.findall(r"\d+", case.number or ""))
        return (
            rank.get(case.type, len(rank)),
            case.number is None,
            figures,
            case.number or "",
            case.folder_name,
        )

    return sorted(cases, key=key)


def find(cases: Iterable[domain.Case], text: str) -> tuple[domain.Case, ...]:
    """All cases whose number, folder name or last segment is exactly `text`, by
    folder name. The number is only a search word: several hits are possible."""
    search = text.strip()
    if not search:
        return ()
    hit = [
        case
        for case in cases
        if search in (case.number, case.folder_name, (parts(case.folder_name) or ("",))[-1])
    ]
    return tuple(sorted(hit, key=lambda case: case.folder_name))


# --- Blocklist and exclusion list ---------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Checker:
    """Blocklist and exclusion list of a volume: if a folder is hit, it is missing together
    with all below it.

    Paths apply from the root of the volume, per segment, case irrelevant. An exclusion may
    carry `*`
    for exactly one folder name and `**` for any number of levels (`**/Personal`: every
    folder `Personal`, however deep). A lock hits its path or its identifier, the
    identifier also after renaming and moving, but never a copy (other identifier).
    """

    root: PurePath
    excludes: tuple[tuple[str, ...], ...]
    lock_rel_paths: tuple[tuple[str, ...], ...]
    lock_identifiers: frozenset[str]

    def __call__(self, folder: FolderImage) -> bool:
        """For the file store: whether a folder (full path, identifier) is excluded."""
        rel_path = PurePath(folder.path).relative_to(self.root)
        return self._match(tuple(part.casefold() for part in rel_path.parts), folder.identifier)

    def match(self, rel_path: str, identifier: str | None = None) -> bool:
        """Whether a path from the root (with `/` or `\\`) with this identifier is excluded."""
        return self._match(tuple(part.casefold() for part in parts(rel_path)), identifier)

    def _match(self, members: tuple[str, ...], identifier: str | None) -> bool:
        if identifier and identifier in self.lock_identifiers:
            return True
        if any(
            members[: len(rel_path)] == rel_path
            for rel_path in self.lock_rel_paths
            if len(members) >= len(rel_path)
        ):
            return True
        return any(exclude_match(pattern, members) for pattern in self.excludes)


def checker(
    kind: str, root: PurePath, sources: Sequence[Source], blocklist: Iterable[Source]
) -> Checker | None:
    """The checker for a volume of type `type`: exclusions of the source of this type and the
    locks of this type. Without entries (also without a source) none, then nothing is
    filtered.

    Empty entries do not count; a lock without a path locks only via its identifier.
    """
    source = source_from(sources, kind)
    excludes = tuple(
        members
        for entry in (source["exclude"] if source is not None else ())
        if (members := exclude_members(entry))
    )
    own = [lock for lock in blocklist if lock["type"] == kind]
    lock_rel_paths = tuple(
        members
        for lock in own
        if (members := tuple(part.casefold() for part in parts(lock["rel_path"])))
    )
    identifiers = frozenset(lock["identifier"] for lock in own if lock["identifier"])
    if not (excludes or lock_rel_paths or identifiers):
        return None
    return Checker(PurePath(root), excludes, lock_rel_paths, identifiers)
