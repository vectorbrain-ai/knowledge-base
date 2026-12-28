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
from vbkb.base import rel_path_text
from vbkb.config import locations

UNKNOWN = "unknown"
STAR = "*"
DOUBLE_STAR = "**"
# Files of the operating system that make no loose files. Never applied to cases: their file lists
# would change and every case would be read anew.
NOT_COUNTED = frozenset({"thumbs.db", "desktop.ini", ".ds_store"})

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)
_SEPARATOR = re.compile(r"[\\/]+")
_FORBIDDEN = re.compile(r'[<>:"|?*\x00-\x1f]')  # in folder names under Windows, without slashes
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


def filed_under(folder_name: str) -> str:
    """The folders above the case for display, "2024 › Meyer, Anna"; empty without one."""
    return " › ".join(parts(folder_name)[:-1])


def _comparable_parts(rel_path: str) -> tuple[str, ...]:
    return rel_path_text.comparable_all(parts(rel_path))


def exclude_members(entry: str) -> tuple[str, ...]:
    """The segments of an entry in `exclude`, comparable; `**` several times
    in a row counts as once."""
    members: list[str] = []
    for part in _comparable_parts(entry):
        if not (part == DOUBLE_STAR and members and members[-1] == DOUBLE_STAR):
            members.append(part)
    return tuple(members)


def member_fits(pattern: str, name: str) -> bool:
    """Whether a folder name (`rel_path_text.comparable`) fits a segment that is not `**`."""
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
    `UNKNOWN`. Number and name come in normal Unicode form.
    """
    member = rel_path_text.normal((parts(folder_name) or ("",))[-1])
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
    expression = re.compile(rel_path_text.normal(pattern))
    if "number" not in expression.groupindex:
        return None
    member = rel_path_text.normal(member)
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
    and Unicode form irrelevant)."""
    name = rel_path_text.normal(name)
    for rule in source["collection_folder"]:
        if not rule["pattern"]:
            continue
        hit = re.match(rel_path_text.normal(rule["pattern"]), name, re.IGNORECASE)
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


def place(members: tuple[str, ...], source: Source | None) -> tuple[Verdict | None, bool]:
    """What a listed folder is and whether reading in reads it by itself.

    On the source of the free folders every one is a free folder. Otherwise a candidate is a
    first-level folder that is not a collection folder, or one exactly `depth` levels below
    a collection folder; collection folders and intermediate levels are nothing. Below a
    collection folder before `starting_at_year` or with `only_known` nothing is read by itself,
    the collection folder included.
    """
    if source is None or not members:
        return None, True
    if source["only_text"]:
        return Verdict.FREE_FOLDER, True
    rule = collection_folder(members[0], source)
    depth = 0 if rule is None else rule.depth
    from_itself = rule is None or (rule.from_itself and not rule.only_known)
    if len(members) - 1 != depth:
        return None, from_itself
    return classify(members[-1], source), from_itself


# --- Free folders -------------------------------------------------------------------------------


def volume_label(volume: locations.Volume) -> str:
    """What a volume is called: its name in the config, otherwise its folder, otherwise (a share or
    a drive without a folder) the share or the drive letter. What no folder name may contain becomes
    `_`, otherwise the memory refuses the name and the whole run fails; slashes stay where they
    separate folders; in a path the memory refuses they become `_` too."""
    path = volume.path
    label = volume.name or path.name or (parts(path.drive) or ("",))[-1].rstrip(":")
    label = _FORBIDDEN.sub("_", label)
    if any(not part.strip() or part in (".", "..") for part in re.split(r"[\\/]", label)[:-1]):
        return re.sub(r"[\\/]", "_", label)  # the memory refuses such a path, e.g. a network path
    return label


def unit(rule: Source, source: locations.Source, volume: locations.Volume, rel_path: str) -> Name:
    """Name and number of a free folder of the `only_text` source.

    On the first own volume it is named like its path, otherwise "<volume> – <path>"
    (`volume_label`).
    The number is the key prefix of the source before the name.
    """
    own = source.own_volumes
    if own and volume == own[0]:
        name = rel_path
    else:
        name = f"{volume_label(volume)} – {rel_path}"
    return Name(type=rule["type"], number=rule["key_prefix"] + name, name=name)


def unit_names(
    rule: Source, source: locations.Source, path: PurePath
) -> dict[str, locations.Volume]:
    """What the folder `path` is called today as a free folder: one name per volume above it."""
    return {
        unit(rule, source, volume, path.relative_to(volume.path).as_posix()).name: volume
        for volume in source.volumes
        if volume.path in path.parents
    }


@_fixed
class SameLabel:
    """A volume called like some that are read before it. Of two free folders with the same name
    only the first is read, so folders or loose files of this one can stay unread.

    `folders`: the earlier volumes with the same label before their folders; `loose_files`: those
    with the same name for their loose files.
    """

    volume: locations.Volume
    folders: tuple[locations.Volume, ...]
    loose_files: tuple[locations.Volume, ...]

    @property
    def others(self) -> tuple[locations.Volume, ...]:
        return tuple(dict.fromkeys((*self.folders, *self.loose_files)))


def same_label(volumes: Iterable[locations.Volume], sources: Sequence[Source]) -> list[SameLabel]:
    """The volumes whose label (case irrelevant, as when reading in) an earlier one has too, in the
    order of reading in. Only where both really use it: before folders (see `unit`) all but the
    first own volume of the `only_text` source, for loose files only its own ones. The same path
    given twice does not count, nothing stays unread there.
    """
    if not any(source["only_text"] for source in sources):
        return []
    volumes = list(volumes)
    found = []
    folders: dict[str, list[locations.Volume]] = {}
    loose_files: dict[str, list[locations.Volume]] = {}
    for source in sources:
        if not source["only_text"] and source["without_number"] != "general":
            continue
        own = [volume for volume in volumes if volume.type == source["type"]]
        for volume in own:
            before_folders = not source["only_text"] or volume != own[0]
            in_folders = _earlier(folders, volume) if before_folders else ()
            in_loose = _earlier(loose_files, volume) if source["only_text"] else ()
            if in_folders or in_loose:
                found.append(SameLabel(volume=volume, folders=in_folders, loose_files=in_loose))
    return found


def _earlier(
    users: dict[str, list[locations.Volume]], volume: locations.Volume
) -> tuple[locations.Volume, ...]:
    """The volumes entered before under the label of this one; enters it too."""
    same = users.setdefault(volume_label(volume).casefold(), [])  # as in `run.selection`
    before = tuple(other for other in same if other.path != volume.path)
    same.append(volume)
    return before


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
    """All cases whose number, folder name or last segment is exactly `text` (Unicode form
    irrelevant), by folder name. The number is only a search word: several hits are possible."""
    search = rel_path_text.normal(text.strip())
    if not search:
        return ()
    hit = []
    for case in cases:
        folder_name = rel_path_text.normal(case.folder_name)
        number = rel_path_text.normal(case.number or "")
        if search in (number, folder_name, (parts(folder_name) or ("",))[-1]):
            hit.append(case)
    return tuple(sorted(hit, key=lambda case: case.folder_name))


# --- Blocklist and exclusion list ---------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Checker:
    """Blocklist and exclusion list of a volume: if a folder is hit, it is missing together
    with all below it.

    Paths apply from the root of the volume, per segment, case and Unicode form irrelevant. An
    exclusion may carry `*`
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
        members = rel_path_text.comparable_all(rel_path.parts)
        return self._match(members, folder.identifier if self.lock_identifiers else None)

    def match(self, rel_path: str, identifier: str | None = None) -> bool:
        """Whether a path from the root (with `/` or `\\`) with this identifier is excluded."""
        return self._match(_comparable_parts(rel_path), identifier)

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
        members for lock in own if (members := _comparable_parts(lock["rel_path"]))
    )
    identifiers = frozenset(lock["identifier"] for lock in own if lock["identifier"])
    if not (excludes or lock_rel_paths or identifiers):
        return None
    return Checker(PurePath(root), excludes, lock_rel_paths, identifiers)
