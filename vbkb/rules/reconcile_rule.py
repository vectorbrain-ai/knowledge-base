"""Reconcile rules: what the night reconcile holds against each other and when something
is a hit.

Held against each other are the folders of the file store, the dossiers in the memory
(key,
state, from the manifest the document series and archives), the free folders without a
dossier
and the failed cases from the ledger. Every hit carries a fixed identifier `NL-xx` with
its
weight (`CATALOG`) and the finished sentence for the report.

A dossier belongs to the server folder on its path (case exact), otherwise to the one
with its
identifier if the number is equal (like the key rule). An equal number alone means the same
case only where numbers must be unique (`_same_place`). Only folders that are cases
have dossiers; blocklist and exclusion list apply as when reading in (name rule).

Pure: everything is passed in, also the wordings; nothing is read. A type under
`not_check` (volume, collection folder or dossier folder not readable) gets no
hit at all — never hits from an outage.
"""

import dataclasses
import enum
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Sequence
from datetime import date, datetime
from pathlib import PurePath

from vbkb import domain
from vbkb.base import rel_path_text
from vbkb.rules import account_rule, key_rule, name_rule

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)

WordAccordingTo = Callable[..., str]
"""Like `render.wording.text`: key and placeholder values → text."""

SEPARATOR = ", "
EXTRA_SEPARATOR = "; "
PLACES_NAMED = 5  # NL-21 names this many places, those with the most files
IMPOSSIBLE_BEFORE = datetime(1970, 1, 1)


@_fixed
class Check:
    """A check of the catalog: its weight and the name of its sentence
    (`reconcile.sentence.<name>`)."""

    weight: domain.Weight
    name: str


# Identifier, weight, name of the sentence; NL-10, NL-14, NL-15 and NL-16 are never assigned.
_CATALOG = (
    ("NL-01", "important", "folder_without_dossier"),
    ("NL-02", "important", "two_dossiers"),
    ("NL-03", "important", "dossier_without_folder"),
    ("NL-04", "important", "remark_trotz_folder"),
    ("NL-05", "important", "deviates"),
    ("NL-06", "important", "locked_with_content"),
    ("NL-07", "important", "without_number"),
    ("NL-08", "important", "number_multiple"),
    ("NL-09", "important", "key_unreadable"),
    ("NL-11", "hint", "error_notice_without_folder"),
    ("NL-12", "important", "folder_time_impossible"),
    ("NL-13", "hint", "row_without_text"),
    ("NL-17", "hint", "two_bereiche"),
    ("NL-18", "important", "archive_duplicate"),
    ("NL-19", "important", "archive_unreadable"),
    ("NL-20", "important", "free_folder_without_folder"),
    ("NL-21", "important", "loose_files"),
)
CATALOG: dict[str, Check] = {
    identifier: Check(weight=domain.Weight(weight), name=name)
    for identifier, weight, name in _CATALOG
}
_RANK = {domain.Weight.IMPORTANT: 0, domain.Weight.HINT: 1}


# --- What is passed in ------------------------------------------------------------------------


@_fixed
class ServerFolder:
    """A listed folder of the file store: type, path below the root of the type (segments with
    `/`), full path, identifier (empty without) and its time.

    All listed folders are passed in, also collection folders and locked ones; whether one
    is a
    case is decided here by the name rule.
    """

    type: str
    rel_path: str
    path: PurePath
    time: datetime
    identifier: str | None = None


class KeyState(enum.StrEnum):
    """What came out when reading the key of a dossier."""

    PRESENT = "present"
    MISSING = "missing"
    UNREADABLE = "unreadable"  # broken or without a valid dossier ID → NL-09
    NOT_OPENED = "not_opened"  # access error: no hit (line in the run)


@_fixed
class Row:
    """A document series from the manifest: folder in the case, pattern, whether without text."""

    folder: str
    pattern: str
    without_text: bool


@_fixed
class Archive:
    """An archive from the manifest: its path in the case, the paths of its entries, whether
    it could
    be opened when reading in (a single unreadable file in it does not count)."""

    name: str
    entries: tuple[str, ...] = ()
    readable: bool = True


@_fixed
class Dossier:
    """A dossier in the memory: type and name of its dossier folder, its key (dossier ID,
    number, path, full path, identifier), from the state number, path and the remarks, from
    the
    manifest series and archives. `reason` says why for an unreadable key."""

    type: str
    name: str
    key: KeyState = KeyState.PRESENT
    reason: str | None = None
    dossier_id: str | None = None
    number: str | None = None
    rel_path: str | None = None
    path: str | None = None
    identifier: str | None = None
    state_number: str | None = None
    state_path: str | None = None
    excluded: date | None = None
    folder_delete: date | None = None
    rows: tuple[Row, ...] = ()
    archives: tuple[Archive, ...] = ()

    def __post_init__(self) -> None:
        if self.key is KeyState.PRESENT and not self.dossier_id:
            raise ValueError(f"dossier {self.name!r} has a key but no dossier ID")


@_fixed
class FreeFolder:
    """A free folder in the memory: type, path as on the server, whether it has contents."""

    type: str
    rel_path: str
    content: bool = True


@_fixed
class LooseFiles:
    """The files directly in a folder above the cases: type, path of the folder as in
    `ServerFolder` (empty: the volume itself) and their number, without system files."""

    type: str
    rel_path: str
    count: int


@_fixed
class Failed:
    """A case that failed twice according to the ledger; the type, if known."""

    folder_name: str
    type: str | None = None


@_fixed
class Stock:
    """Everything a night holds against each other.

    `sources` and `blocklist` like `storage.sources` and `storage.blocklist`. `failures` is
    `None` if the ledger was not readable. Types under `not_check` drop out entirely.
    """

    sources: Sequence[name_rule.Source]
    blocklist: Sequence[name_rule.Source] = ()
    folder: Sequence[ServerFolder] = ()
    dossiers: Sequence[Dossier] = ()
    units: Sequence[FreeFolder] = ()
    failures: Sequence[Failed] | None = ()
    not_check: Collection[str] = frozenset()
    loose: Sequence[LooseFiles] = ()


@_fixed
class Hit:
    """A hit: the message in the format of the check program together with the finished
    sentence for the report."""

    finding: domain.Finding
    sentence: str


def check(stock: Stock, *, today: date, word_according_to: WordAccordingTo) -> tuple[Hit, ...]:
    """All hits of a night, important before hints, within it by identifier; `since` is today."""
    check = _Check(stock, today, word_according_to)
    check.server()
    check.loose_files()
    check.dossiers()
    check.units()
    check.failures()
    return tuple(sorted(check.hit, key=lambda t: (_RANK[t.finding.weight], t.finding.identifier)))


# --- Computation ------------------------------------------------------------------------------


def _rel_path(members: tuple[str, ...]) -> str:
    return "/".join(members)


def _above(members: tuple[str, ...]) -> tuple[str, ...]:
    return rel_path_text.comparable_all(members[:-1])


def _same_place(a: tuple[str, ...], b: tuple[str, ...]) -> bool:
    """Whether an equal number means the same case for these two paths: in the same folder, or if
    one of them lies at the top. Every client or year may start its numbers anew."""
    return len(a) == 1 or len(b) == 1 or _above(a) == _above(b)


@dataclasses.dataclass
class _Slot:
    """A server folder with what the name rule says about it."""

    folder: ServerFolder
    members: tuple[str, ...]
    compared: str  # its path as `rel_path_text.comparable`
    verdict: name_rule.Verdict | None  # None: collection folder or intermediate level
    from_itself: bool  # whether reading in reads it itself (not before `starting_at_year`)
    number: str | None
    locked: tuple[str, ...] | None  # topmost locked part of the path

    @property
    def case(self) -> bool:
        return self.verdict is name_rule.Verdict.CASE


def _same_number(slots: list[_Slot]) -> list[list[_Slot]]:
    """The folders of one number, grouped by `_same_place`. If the number exists exactly twice,
    an equal name is enough: probably a copy in another folder."""
    if any(len(p.members) == 1 for p in slots):  # one at the top connects them all
        return [slots]
    if len(slots) == 2 and len({rel_path_text.comparable(p.members[-1]) for p in slots}) == 1:
        return [slots]
    groups: dict[tuple[str, ...], list[_Slot]] = defaultdict(list)
    for slot in slots:
        groups[_above(slot.members)].append(slot)
    return list(groups.values())


class _Check:
    def __init__(self, stock: Stock, today: date, word_according_to: WordAccordingTo) -> None:
        self.stock = stock
        self.today = today
        self.word_according_to = word_according_to
        self.hit: list[Hit] = []
        self._notify: set[tuple[str, str, str, str]] = set()
        self.sources = list(stock.sources)
        all_ = [source["type"] for source in name_rule.to_rank(self.sources)]
        self.all_check = not any(kind in stock.not_check for kind in all_)
        self.types = [kind for kind in all_ if kind not in stock.not_check]
        self.checker = {
            kind: name_rule.checker(kind, PurePath(), self.sources, stock.blocklist)
            for kind in self.types
        }
        folder = [o for o in stock.folder if o.type in self.checker]
        self.identifier_at = {(o.type, name_rule.parts(o.rel_path)): o.identifier for o in folder}
        self.slots = [self._slot(o) for o in folder]
        self.to_rel_path: dict[tuple[str, tuple[str, ...]], _Slot] = {
            (p.folder.type, p.members): p for p in self.slots
        }

    # --- Report -----------------------------------------------------------------------------

    def notify(
        self, identifier: str, kind: str, topic: str, extra: str = "", **values: object
    ) -> None:
        key = (identifier, kind, topic, extra)
        if key in self._notify:
            return
        self._notify.add(key)
        check = CATALOG[identifier]
        finding = domain.Finding(
            identifier=identifier,
            weight=check.weight,
            type=kind,
            topic=topic,
            extra=extra,
            since=self.today,
        )
        sentence = self.word_according_to(f"reconcile.sentence.{check.name}", **values)
        self.hit.append(Hit(finding=finding, sentence=sentence))

    def extra(self, name: str, **values: object) -> str:
        return self.word_according_to(f"reconcile.extra.{name}", **values)

    # --- Name rule and locks ----------------------------------------------------------------

    def number(self, rel_path: str, kind: str) -> str | None:
        return name_rule.split(rel_path, self.sources, kind).number

    def _slot(self, folder: ServerFolder) -> _Slot:
        members = name_rule.parts(folder.rel_path)
        source = name_rule.source_from(self.sources, folder.type)
        verdict, from_itself = name_rule.place(members, source)
        return _Slot(
            folder=folder,
            members=members,
            compared=rel_path_text.comparable(folder.rel_path),
            verdict=verdict,
            from_itself=from_itself,
            number=self.number(folder.rel_path, folder.type) if verdict else None,
            locked=self.locked_starting_at(folder.type, members, folder.identifier),
        )

    def locked_starting_at(
        self, kind: str, members: tuple[str, ...], identifier: str | None
    ) -> tuple[str, ...] | None:
        """The topmost part of the path that the blocklist or exclusion list hit (via the path or
        the identifier of the folder there); `identifier` applies to the whole path."""
        checker = self.checker.get(kind)
        if checker is None:
            return None
        for end in range(1, len(members) + 1):
            part = members[:end]
            identifiers = {self.identifier_at.get((kind, part))}
            if end == len(members):
                identifiers.add(identifier)
            if any(checker.match(_rel_path(part), k) for k in identifiers):
                return part
        return None

    def free(self, kind: str, members: tuple[str, ...]) -> bool:
        """Whether there is a shared folder on the server exactly on this path."""
        slot = self.to_rel_path.get((kind, members))
        return slot is not None and slot.locked is None

    # --- Server folders: NL-07, NL-08, NL-12, NL-17 -----------------------------------------

    def server(self) -> None:
        per_number: dict[tuple[str, str], list[_Slot]] = defaultdict(list)
        per_rel_path: dict[tuple[str, ...], list[_Slot]] = defaultdict(list)
        for slot in self.slots:
            if slot.locked is not None:
                continue
            kind, rel_path = slot.folder.type, slot.folder.rel_path
            if slot.folder.time < IMPOSSIBLE_BEFORE:
                self.notify("NL-12", kind, rel_path, folder=rel_path)
            if slot.verdict is name_rule.Verdict.WITHOUT_NUMBER:
                self.notify("NL-07", kind, rel_path, folder=rel_path)
            if slot.case and slot.number:
                per_number[(kind, slot.number)].append(slot)
            if slot.verdict in (name_rule.Verdict.CASE, name_rule.Verdict.FREE_FOLDER):
                per_rel_path[slot.members].append(slot)
        for (kind, number), slots in per_number.items():
            for group in _same_number(slots):
                if len(group) > 1:
                    names = SEPARATOR.join(p.folder.rel_path for p in group)
                    self.notify("NL-08", kind, number, names, num=number, count=len(group))
        for slots in per_rel_path.values():
            types = [kind for kind in self.types if any(p.folder.type == kind for p in slots)]
            if len(types) > 1:
                rel_path = slots[0].folder.rel_path
                items = SEPARATOR.join(types)
                self.notify("NL-17", types[0], rel_path, items, folder=rel_path, types=items)

    # --- Loose files between the cases: NL-21 -----------------------------------------------

    def loose_files(self) -> None:
        """One message per type; the same path on two volumes is one place."""
        for kind in self.types:
            source = name_rule.source_from(self.sources, kind)
            tally: Counter[str] = Counter()
            for entry in self.stock.loose:
                if entry.type != kind or not entry.count:
                    continue
                pot = account_rule.loose(name_rule.parts(entry.rel_path), source)
                if pot is account_rule.Pot.LEFT_OVER:
                    tally[entry.rel_path] += entry.count
            if not tally:
                continue
            places = sorted(tally, key=lambda rel_path: (-tally[rel_path], rel_path))
            extra = SEPARATOR.join(p or self.extra("at_the_top") for p in places[:PLACES_NAMED])
            if len(places) > PLACES_NAMED:
                extra += " " + self.extra("more_places", count=len(places) - PLACES_NAMED)
            self.notify(
                "NL-21", kind, kind, extra, type=kind, files=tally.total(), places=len(places)
            )

    # --- Dossiers: NL-01 to NL-06, NL-09, NL-13, NL-18, NL-19 -------------------------------

    def dossiers(self) -> None:
        dossiers = [a for a in self.stock.dossiers if a.type in self.checker]
        without_key: list[Dossier] = []
        occupied: dict[int, list[Dossier]] = defaultdict(list)
        loose: list[Dossier] = []
        for dossier in dossiers:
            self.from_manifest(dossier)
            if dossier.key is not KeyState.PRESENT:
                self.without_key(dossier)
                without_key.append(dossier)
                continue
            slot = self.slot_of_dossier(dossier)
            if dossier.excluded is None and self.locked_with_content(dossier, slot):
                continue
            if slot is None:
                loose.append(dossier)
            else:
                occupied[id(slot)].append(dossier)
        slots = {id(p): p for p in self.slots}
        displaced: list[Dossier] = []
        for key, dossier_there in occupied.items():
            elsewhere = _displaced(dossier_there, slots[key].folder.identifier)
            displaced += elsewhere
            occupied[key] = [a for a in dossier_there if a not in elsewhere]
        groups = self.two_dossiers(occupied, loose, slots)
        in_group = {id(a) for group in groups.values() for a in group[1]}
        for key, dossier_there in occupied.items():
            if len(dossier_there) == 1 and id(dossier_there[0]) not in in_group:
                self.with_folder(dossier_there[0], slots[key])
        hints: dict[int, list[Dossier]] = defaultdict(list)
        free = [
            p
            for p in self.slots
            if p.case and p.locked is None and id(p) not in occupied and id(p) not in groups
        ]
        for dossier in loose + displaced:
            if id(dossier) not in in_group and dossier.excluded is None:
                self.without_folder(dossier, free, hints)
        for slot in free:
            self.without_dossier(slot, hints.get(id(slot), []), without_key)

    def from_manifest(self, dossier: Dossier) -> None:
        if dossier.excluded is not None:
            return
        for row in dossier.rows:
            if row.without_text:
                text = (
                    self.extra("row", folder=row.folder, pattern=row.pattern)
                    if row.folder
                    else row.pattern
                )
                self.notify(
                    "NL-13", dossier.type, dossier.name, text, dossier=dossier.name, row=text
                )
        for archive in dossier.archives:
            if len(set(archive.entries)) < len(archive.entries):
                self.notify(
                    "NL-18",
                    dossier.type,
                    dossier.name,
                    archive.name,
                    dossier=dossier.name,
                    archive=archive.name,
                )
            if not archive.readable:
                self.notify(
                    "NL-19",
                    dossier.type,
                    dossier.name,
                    archive.name,
                    dossier=dossier.name,
                    archive=archive.name,
                )

    def without_key(self, dossier: Dossier) -> None:
        if dossier.key is KeyState.MISSING:
            extra = self.extra("key_missing")
        elif dossier.key is KeyState.UNREADABLE:
            extra = self.extra("key_unreadable", reason=dossier.reason or "")
        else:
            return
        self.notify("NL-09", dossier.type, dossier.name, extra, dossier=dossier.name)

    def slot_of_dossier(self, dossier: Dossier) -> _Slot | None:
        """The folder on the path of the dossier, otherwise the only one with its identifier at
        equal
        number; only folders that are cases."""
        if dossier.rel_path:
            slot = self.to_rel_path.get((dossier.type, name_rule.parts(dossier.rel_path)))
            if slot is not None and slot.case:
                return slot
        with_identifier = self.with_identifier(dossier)
        if len(with_identifier) != 1:
            return None
        number = self.number(dossier.rel_path or dossier.name, dossier.type)
        return with_identifier[0] if number and number == with_identifier[0].number else None

    def with_identifier(self, dossier: Dossier) -> list[_Slot]:
        """The case folders with the identifier of the dossier. Only of its type: another type can
        lie on another volume, where the same identifier means a different folder."""
        if not dossier.identifier:
            return []
        return [
            p
            for p in self.slots
            if p.case
            and p.folder.type == dossier.type
            and p.folder.identifier == dossier.identifier
        ]

    def locked_with_content(self, dossier: Dossier, slot: _Slot | None) -> bool:
        """NL-06: a dossier with content from a locked folder (also via the identifier)."""
        part = slot.locked if slot is not None else None
        if part is None:
            members = name_rule.parts(dossier.rel_path or dossier.name)
            part = self.locked_starting_at(dossier.type, members, dossier.identifier)
        if part is None:
            return False
        rel_path = _rel_path(part)
        self.notify("NL-06", dossier.type, rel_path, folder=rel_path)
        return True

    def two_dossiers(
        self, occupied: dict[int, list[Dossier]], loose: list[Dossier], slots: dict[int, _Slot]
    ) -> dict[int | str, tuple[str, list[Dossier]]]:
        """NL-02: several dossiers for one folder — on the same path, with equal number in the
        same place (`_same_place`) without a folder of their own, or the same dossier ID without a
        folder. Key: place or dossier ID."""
        groups: dict[int | str, tuple[str, list[Dossier]]] = {
            key: (slots[key].folder.rel_path, list(dossiers))
            for key, dossiers in occupied.items()
            if len(dossiers) > 1
        }
        per_number: dict[tuple[str, str | None], list[_Slot]] = defaultdict(list)
        for slot in self.slots:
            if slot.number and id(slot) in occupied:
                per_number[(slot.folder.type, slot.number)].append(slot)
        per_id: dict[str, list[Dossier]] = defaultdict(list)
        for dossier in loose:
            if dossier.excluded is not None:
                continue
            rel_path = dossier.rel_path or dossier.name
            members = name_rule.parts(rel_path)
            same_number = per_number.get((dossier.type, self.number(rel_path, dossier.type)), [])
            target = next((id(p) for p in same_number if _same_place(p.members, members)), None)
            if target is not None:
                group = groups.setdefault(
                    target, (slots[target].folder.rel_path, list(occupied[target]))
                )
                group[1].append(dossier)
            elif dossier.dossier_id:
                per_id[dossier.dossier_id].append(dossier)
        for dossier_id, dossiers in per_id.items():
            if len(dossiers) > 1:
                groups[dossier_id] = (dossiers[0].rel_path or dossiers[0].name, dossiers)
        for rel_path, dossiers in groups.values():
            names = SEPARATOR.join(a.name for a in dossiers)
            self.notify("NL-02", dossiers[0].type, rel_path, names, folder=rel_path, dossiers=names)
        return groups

    def with_folder(self, dossier: Dossier, slot: _Slot) -> None:
        """NL-04 for a remark, otherwise NL-05 if number, folder or name deviate."""
        if slot.locked is not None:
            return
        remarks = [
            self.extra(name, date=day.isoformat())
            for name, day in (
                ("excluded", dossier.excluded),
                ("folder_delete", dossier.folder_delete),
            )
            if day is not None
        ]
        if remarks:
            self.notify(
                "NL-04",
                dossier.type,
                dossier.name,
                EXTRA_SEPARATOR.join(remarks),
                dossier=dossier.name,
            )
            return
        extras = self.deviations(dossier, slot)
        if extras:
            self.notify(
                "NL-05",
                dossier.type,
                dossier.name,
                EXTRA_SEPARATOR.join(extras),
                dossier=dossier.name,
            )

    def deviations(self, dossier: Dossier, slot: _Slot) -> list[str]:
        folder = slot.folder
        extras: list[str] = []
        for number in (dossier.number, dossier.state_number):
            if number and number != slot.number:
                extras.append(self.extra("number", dossier=number, folder=slot.number or ""))
        if dossier.rel_path and dossier.rel_path != folder.rel_path:
            extras.append(self.extra("folder", dossier=dossier.rel_path, folder=folder.rel_path))
        else:
            server = str(PurePath(folder.path))
            for path in (dossier.path, dossier.state_path):
                if path and str(PurePath(path)) != server:
                    extras.append(self.extra("folder", dossier=path, folder=server))
        if dossier.name not in key_rule.names(PurePath(folder.path), dossier.dossier_id or ""):
            extras.append(self.extra("name", dossier=dossier.name, folder=slot.members[-1]))
        return list(dict.fromkeys(extras))

    def without_folder(
        self, dossier: Dossier, free: list[_Slot], hints: dict[int, list[Dossier]]
    ) -> None:
        """NL-03 with a hint where the folder probably is: the only one with the identifier of the
        dossier, even if it already has a dossier; otherwise the first free one that is equal
        except for case and Unicode form, or that has the same number in the same place. A free
        folder names the dossier in turn in its NL-01."""
        rel_path = dossier.rel_path or dossier.name
        members = name_rule.parts(rel_path)
        number = self.number(rel_path, dossier.type)
        compared = rel_path_text.comparable(rel_path)
        places = [p for p in self.with_identifier(dossier) if p.locked is None]
        if len(places) != 1:
            of_type = [p for p in free if p.folder.type == dossier.type]
            places = [p for p in of_type if p.compared == compared] or [
                p
                for p in of_type
                if number and p.number == number and _same_place(p.members, members)
            ]
        extra = ""
        if places:
            name = "large_small" if places[0].compared == compared else "renamed_to"
            extra = self.extra(name, folder=places[0].folder.rel_path)
            hints[id(places[0])].append(dossier)
        self.notify("NL-03", dossier.type, dossier.name, extra, dossier=dossier.name)

    def without_dossier(
        self, slot: _Slot, rename_from: list[Dossier], without_key: list[Dossier]
    ) -> None:
        """NL-01 on a free folder without a dossier. Not if a dossier without a readable key
        is named after it (it probably belongs to it), and under a collection folder that
        reading in
        does not read by itself, only with the hint about a renamed dossier."""
        folder = slot.folder
        if any(
            a.type == folder.type and key_rule.fits(a.name, PurePath(folder.path), "")
            for a in without_key
        ):
            return
        if not slot.from_itself and not rename_from:
            return
        extra = (
            self.extra("rename_from", dossier=SEPARATOR.join(a.name for a in rename_from))
            if rename_from
            else ""
        )
        self.notify("NL-01", folder.type, folder.rel_path, extra, folder=folder.rel_path)

    # --- Free folders: NL-06, NL-20 ---------------------------------------------------------

    def units(self) -> None:
        for unit in self.stock.units:
            if unit.type not in self.checker or not unit.content:
                continue
            members = name_rule.parts(unit.rel_path)
            part = self.locked_starting_at(unit.type, members, None)
            if part is not None:
                self.notify("NL-06", unit.type, _rel_path(part), folder=_rel_path(part))
            for end in range(1, len(members) + 1):
                if not self.free(unit.type, members[:end]):
                    rel_path = _rel_path(members[:end])
                    self.notify("NL-20", unit.type, rel_path, dossier=rel_path)
                    break

    # --- Ledger: NL-11 ----------------------------------------------------------------------

    def failures(self) -> None:
        if self.stock.failures is None:
            return
        for scenario in self.stock.failures:
            members = name_rule.parts(scenario.folder_name)
            if scenario.type is not None:
                if scenario.type not in self.checker:
                    continue
                present = (scenario.type, members) in self.to_rel_path
            else:
                if not self.all_check:
                    continue
                present = any((kind, members) in self.to_rel_path for kind in self.types)
            if not present:
                self.notify(
                    "NL-11", scenario.type or "", scenario.folder_name, folder=scenario.folder_name
                )


def _displaced(dossiers: list[Dossier], identifier: str | None) -> list[Dossier]:
    """The dossiers on the path of a folder that belong to another one: exactly one carries the
    identifier of the folder, theirs is a different one."""
    if not identifier or sum(a.identifier == identifier for a in dossiers) != 1:
        return []
    return [a for a in dossiers if key_rule.other_folder(a.identifier, identifier)]
