"""Dossier assignment: which dossier belongs to each folder of a run, and bringing the marker
up to date.

Once per run, before anything is read or created. A folder is known if a manifest names its
type and folder name and its dossier lies under the name remembered there. If the folder time
differs from the manifest or stands in a second one, the key of this dossier must not carry the
identifier of another folder. Otherwise the keys of all dossiers are read once and the key rule
decides (path, identifier with number check, otherwise new; a dossier belongs to exactly one
folder).

Then the marker: the dossier folder is named like the file-store folder (bracket rule) and lies
under the dossier folder of its type. If it already fits, nothing happens. Otherwise a single
rename, of a folder that carries the key of this dossier ID only. If that fails, the dossier
stays where it is and the case is read anyway; the next run tries again.

Free folders (folders without a case) have no dossier and no key: their ID comes from the
manifest, otherwise from their last attempt in the ledger (so the limit of two attempts also
applies if it fails before its first manifest), otherwise it is new.
"""

import collections
import dataclasses
import enum
import os
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path

from vbkb import domain
from vbkb.base import files, log
from vbkb.config import locations, settings
from vbkb.render import wording
from vbkb.rules import key_rule, name_rule
from vbkb.storage import dossier_key, dossier_sheets, file_store, ledger, manifest

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Folder:
    """A folder of the run: type, path under the root of its type, full path and the identifier
    of the file store (empty if it supplies none). `time` is the time of the folder itself; without
    it a known folder is not checked against the key of its dossier."""

    type: str
    folder_name: str
    path: Path
    identifier: str | None
    time: datetime | None = None


class Marker(enum.StrEnum):
    """What happened to the name of the dossier."""

    FITS = "fits"  # nothing to do
    CATCH_UP = "catch_up"  # renamed or moved into the type folder
    FAILED = "failed"  # stays where it is; the case is read anyway
    NEW = "new"  # new dossier, its name is free; it is created while reading
    FREE_FOLDER = "free_folder"  # folder without a case, no dossier
    OVERLOOKED = "overlooked"  # not assigned in this run; do not read


@_fixed
class Assignment:
    """Result for one folder.

    `dossier` is the folder in memory (dossier or free folder), `dossier_name` the name of the
    dossier (empty for a free folder). Overlooked: no dossier ID and no dossier. `reason` says why
    it was overlooked or why the marker failed.
    """

    folder: Folder
    marker: Marker
    dossier_id: str | None
    dossier: Path | None
    dossier_name: str | None
    new: bool
    reason: str | None


@_fixed
class _Known:
    """A folder named by a manifest, and its dossier under the name remembered there."""

    dossier_id: str
    dossier: Path


# --- Assign -------------------------------------------------------------------------------------


def assign(
    folder: Sequence[Folder],
    *,
    round_: settings.Settings,
    book: ledger.Ledger,
    seen: Sequence[Folder] = (),
) -> tuple[Assignment, ...]:
    """The assignment of all folders of a run, in their order; brings the markers up to date.

    First the existing dossiers (with marker), then the new ones, so that a name freed in the same
    run (swap) can go to the new folder. `seen`: listed folders that are not due; they get no
    assignment and only show where a renamed folder is now.
    """
    location = locations.compose(round_)
    stock = manifest.stock(round_.start.work_dir)
    result: dict[int, Assignment] = {}
    dossiers: list[tuple[int, Folder, _Known | None]] = []
    was_read_last: dict[int, str] = {}
    times = collections.Counter(e.header.folder_time for e in stock.values())
    for place, entry in enumerate(folder):
        source = location.source(entry.type)
        if source is None:
            raise ValueError(f"unknown type: {entry.type!r}")
        if source.dossier_folder is None:
            result[place] = _unit(entry, round_, stock, book)
        else:
            known = _known(entry, source.dossier_folder, stock)
            if known is not None and _other_folder(
                entry, known, stock[known.dossier_id].header, times
            ):
                was_read_last[place] = known.dossier_id
                known = None
            dossiers.append((place, entry, known))
    run = _Run(location=location)
    unknown = sum(1 for _, _, known in dossiers if known is None)
    if unknown:
        run.directory_read(unknown)
    assignment = []
    for place, entry, known in dossiers:
        if known is None and run.directory is None:
            reason = wording.text("assignment.keys_unreadable", reason=run.error)
            result[place] = _overlooked(entry, reason)
        else:
            assignment.append((place, entry, known))
    verdicts = key_rule.distribute(
        [
            key_rule.Folder(
                type=entry.type,
                folder_name=entry.folder_name,
                path=entry.path,
                identifier=entry.identifier,
                known=known.dossier_id if known is not None else None,
                was_read_last=was_read_last.get(place),
            )
            for place, entry, known in assignment
        ],
        run.key(),
        round_.value("storage.sources"),
        seen=[
            key_rule.Folder(
                type=entry.type,
                folder_name=entry.folder_name,
                path=entry.path,
                identifier=entry.identifier,
            )
            for entry in seen
        ],
        volume=location.volume,
    )
    new: list[tuple[int, Folder, str | None]] = []
    for (place, entry, known), verdict in zip(assignment, verdicts, strict=True):
        if verdict.rule is key_rule.Rule.OVERLOOKED:
            reason = wording.text("assignment.key_taken", owner=verdict.owner)
            _log.warning(
                "[Dossier] %s %s: key already taken by %s — next run.",
                entry.type,
                entry.folder_name,
                verdict.owner,
            )
            result[place] = _overlooked(entry, reason)
        elif verdict.rule is key_rule.Rule.NEW:
            new.append((place, entry, verdict.owner))
        elif verdict.rule is key_rule.Rule.KNOWN and known is not None:
            result[place] = run.marker(entry, verdict.dossier_id, known.dossier)
        else:
            dossier = run.directory.dossiers[verdict.dossier_id].dossier
            result[place] = run.marker(entry, verdict.dossier_id, dossier)
    for place, entry, owner in new:
        if owner:
            _log.warning(
                "[Dossier] %s %s: different folder than remembered, the dossier belongs to %s"
                " — new dossier.",
                entry.type,
                entry.folder_name,
                owner,
            )
        result[place] = run.new_dossier(entry)
    return tuple(result[place] for place in range(len(folder)))


def key(assignment: Assignment, *, round_: settings.Settings) -> dossier_key.Key:
    """The key the dossier carries after this assignment: path and identifier of the folder, the
    number recomputed from type and folder name."""
    if assignment.dossier_id is None or assignment.dossier_name is None:
        raise ValueError(f"no dossier assigned: {assignment.folder.folder_name!r}")
    entry = assignment.folder
    name = name_rule.split(entry.folder_name, round_.value("storage.sources"), entry.type)
    return dossier_key.Key(
        dossier_id=assignment.dossier_id,
        number=name.number or None,
        type=entry.type,
        path=Path(entry.path),
        folder_name=entry.folder_name,
        folder_identifier=entry.identifier or None,
    )


def identifier_catch_up(assignment: Assignment, *, round_: settings.Settings) -> None:
    """Brings the identifier in the key up to date for a case that is unchanged (same name, times
    and files). A restored backup or a new server gives every folder a new one; with the old one in
    the key, a folder that moves up later would get this dossier. Without an identifier from the
    server, or if the key is missing or broken, nothing is written."""
    entry = assignment.folder
    if assignment.dossier is None or assignment.dossier_name is None or not entry.identifier:
        return
    try:
        present = dossier_key.read(assignment.dossier)
        if (
            present is not None
            and present.dossier_id == assignment.dossier_id
            and present.folder_identifier != entry.identifier
        ):
            dossier_key.write(assignment.dossier, key(assignment, round_=round_))
    except OSError as error:
        _log.warning(
            "[Dossier] %s %s: identifier in the key not brought up to date (%s) — next sweep.",
            entry.type,
            entry.folder_name,
            log.error_text(error),
        )


def dossier_folder(round_: settings.Settings, kind: str, dossier_name: str | None) -> Path | None:
    """The folder of a dossier: the stored name under the dossier folder of the type. Nothing for
    a free folder (no dossier name), a type without a dossier folder and an unknown type."""
    folder = locations.compose(round_).dossier_folder(kind)
    if folder is None or not dossier_name:
        return None
    return dossier_sheets.dossier(folder, dossier_name)


def loose_name(volume: locations.Volume) -> str:
    """The name of the free folder made of the loose files of a volume, in the set language."""
    return wording.text("free_folder.loose_files", volume=name_rule.volume_label(volume))


def loose_volume(
    folder_type: str, folder_name: str, path: Path, location: locations.Locations
) -> locations.Volume | None:
    """The volume whose loose files this free folder means; none for every other folder. The only
    place that decides this: an own volume of an `only_text` source with the same path and the
    name of the entry. The path alone is not enough, a volume can be a folder of another one."""
    source = location.source(folder_type)
    if source is None or source.dossier_folder is not None:
        return None
    return next(
        (
            volume
            for volume in source.volumes
            if volume.type == source.type
            and volume.path == Path(path)
            and folder_name == loose_name(volume)
        ),
        None,
    )


def former_loose_files(
    folder_type: str, folder_name: str, path: Path, *, round_: settings.Settings
) -> bool:
    """Whether a free folder read earlier is the entry of loose files that is no longer called so:
    from before a change of the language or of the volume name, or of a volume that is no longer
    given under this path. Read as an ordinary folder it would mean the whole volume. On an own
    open volume it carries none of today's names for the path; a volume that is also a folder of
    another one keeps the entry named after that folder. Elsewhere the name decides: that of an
    ordinary free folder ends with the name of its folder."""
    path = Path(path)
    source = locations.compose(round_).source(folder_type)
    if source is None or source.dossier_folder is not None:
        return False
    here = [vol for vol in source.volumes if vol.type == source.type and vol.path == path]
    if not here:
        return not path.name or not folder_name.endswith(path.name)
    rule = name_rule.source_from(round_.value("storage.sources"), source.type)
    today = {loose_name(volume) for volume in here}
    return folder_name not in {*today, *name_rule.unit_names(rule, source, path)}


def folder_now(kind: str, folder_name: str, path: Path, *, round_: settings.Settings) -> Folder:
    """The folder with the identifier and time it has on the file store now; without both if there
    is none on `path`. If the folder above is not readable: `Environment`. For the loose files of a
    volume the volume itself is asked: above it there may be no folder or no permission."""
    if loose_volume(kind, folder_name, path, locations.compose(round_)) is not None:
        here = file_store.folder(path)
    else:
        here = file_store.folder_if_present(path)
    return Folder(
        type=kind,
        folder_name=folder_name,
        path=path,
        identifier=here.identifier if here else None,
        time=here.time if here else None,
    )


def identifier_at(path: Path, listed: dict[Path, dict[str, str | None]]) -> str | None:
    """The identifier of the folder that lies on `path` now; empty if there is none or it is not
    reachable. `listed` remembers the folders above, so that each is listed only once."""
    above = path.parent
    if above not in listed:
        try:
            folders = file_store.subfolder(above)
        except domain.Environment:
            folders = ()
        # Compared like the file system does: Windows also finds a folder that differs in case.
        listed[above] = {os.path.normcase(o.name): o.identifier for o in folders}
    return listed[above].get(os.path.normcase(path.name))


# --- known and overlooked -----------------------------------------------------------------------


def _known(
    entry: Folder, dossier_folder: Path, stock: Mapping[str, manifest.StockEntry]
) -> _Known | None:
    """Known if a manifest names type and folder name and the dossier lies under the remembered
    name; no key is read for that."""
    dossier_id = manifest.to_rel_path(stock, entry.type, entry.folder_name)
    if dossier_id is None:
        return None
    name = stock[dossier_id].header.dossier
    if name is None:
        return None
    dossier = dossier_sheets.dossier(dossier_folder, name)
    if os.path.isdir(files.long(dossier)):
        return _Known(dossier_id=dossier_id, dossier=dossier)
    _log.warning(
        '[Dossier] %s %s: no dossier under the remembered name "%s" — assigning via the keys.',
        entry.type,
        entry.folder_name,
        name,
    )
    return None


def _other_folder(
    entry: Folder, known: _Known, header: manifest.Header, times: Mapping[datetime, int]
) -> bool:
    """Whether another folder now lies on the path of the known dossier. Its key is read only if
    the folder time differs from the manifest or proves nothing because a second manifest carries
    it too (`times`: how many carry each; copying to a new server can give neighbours the same
    second). Without a readable key the dossier stays known."""
    if entry.time is None or not entry.identifier:
        return False
    if entry.time == header.folder_time and times[entry.time] < 2:
        return False
    try:
        key = dossier_key.read(known.dossier)
    except OSError:
        return False
    if key is None or not key_rule.other_folder(key.folder_identifier, entry.identifier):
        return False
    _log.warning(
        "[Dossier] %s %s: different folder than remembered — assigning via the keys.",
        entry.type,
        entry.folder_name,
    )
    return True


def _overlooked(entry: Folder, reason: str) -> Assignment:
    return Assignment(
        folder=entry,
        marker=Marker.OVERLOOKED,
        dossier_id=None,
        dossier=None,
        dossier_name=None,
        new=False,
        reason=reason,
    )


# --- Dossiers of a run: directory, occupied names, marker ---------------------------------------


@dataclasses.dataclass
class _Run:
    """What a run knows about the dossiers: the directory (read once) and, per dossier folder,
    the occupied names, including what was already renamed or assigned in this run."""

    location: locations.Locations
    directory: dossier_key.Directory | None = None
    error: str | None = None
    occupied_names: dict[str, dict[str, str | None]] = dataclasses.field(default_factory=dict)

    def directory_read(self, unknown: int) -> dossier_key.Directory | None:
        """The keys of all dossiers, once per run; not readable: none (with a log line)."""
        if self.directory is not None or self.error is not None:
            return self.directory
        try:
            self.directory = dossier_key.read_all(self.location)
        except OSError as error:
            self.error = log.error_text(error)
            who = "unknown folder remains" if unknown == 1 else "unknown folders remain"
            _log.warning(
                "[Dossier] Dossier keys not readable (%s) — %d %s for the next run.",
                self.error,
                unknown,
                who,
            )
            return None
        for discovery in self.directory.duplicate:
            first = self.directory.dossiers[discovery.key.dossier_id]
            _log.warning(
                "[Key] %s %s and %s %s carry the same key (copied dossier?) — %s %s applies; "
                "please check the other folder.",
                first.type,
                first.dossier_name,
                discovery.type,
                discovery.dossier_name,
                first.type,
                first.dossier_name,
            )
        return self.directory

    def key(self) -> list[dossier_key.Key]:
        if self.directory is None:
            return []
        return [discovery.key for discovery in self.directory.dossiers.values()]

    def occupied(self, dossier_folder: Path) -> dict[str, str | None]:
        """Dossier name → dossier ID below it (`None`: key unreadable) in a dossier folder.

        A dossier without a key does not occupy its name.
        """
        key = _folder_key(dossier_folder)
        if key not in self.occupied_names:
            occupied: dict[str, str | None] = {}
            if self.directory is not None:
                for discovery in (*self.directory.dossiers.values(), *self.directory.duplicate):
                    if _folder_key(discovery.dossier.parent) == key:
                        occupied[discovery.dossier.name] = discovery.key.dossier_id
                for dossier in self.directory.unreadable:
                    if _folder_key(dossier.parent) == key:
                        occupied[dossier.name] = None
            self.occupied_names[key] = occupied
        return self.occupied_names[key]

    def new_dossier(self, entry: Folder) -> Assignment:
        """New dossier ID and the first free name of the bracket rule."""
        dossier_folder = self._dossier_folder(entry.type)
        dossier_id = dossier_key.new_dossier_id()
        occupied = self.occupied(dossier_folder)
        name = key_rule.dossier_name(entry.path, dossier_id, occupied)
        occupied[name] = dossier_id
        return Assignment(
            folder=entry,
            marker=Marker.NEW,
            dossier_id=dossier_id,
            dossier=dossier_sheets.dossier(dossier_folder, name),
            dossier_name=name,
            new=True,
            reason=None,
        )

    def marker(self, entry: Folder, dossier_id: str, now: Path) -> Assignment:
        """An existing dossier under `now`: check the marker and, if necessary, bring it up to date
        in one step. Only a folder with the key of this dossier ID is renamed."""
        target_folder = self._dossier_folder(entry.type)
        equal_type = _folder_key(now.parent) == _folder_key(target_folder)
        if equal_type and key_rule.fits(now.name, entry.path, dossier_id):
            return _existing(entry, dossier_id, now, Marker.FITS)
        try:
            carrier = dossier_key.read(now)
        except OSError as error:  # broken (`Unreadable`) or locked: it is read anyway
            reason = log.error_text(error)
            _log.warning("[Dossier] %s not renamed (key: %s) — next run.", now.name, reason)
            return _existing(entry, dossier_id, now, Marker.FAILED, reason)
        if carrier is not None and carrier.dossier_id != dossier_id:
            reason = f"the dossier {now.name} belongs to another folder ({carrier.folder_name})"
            _log.warning("[Dossier] %s %s: %s.", entry.type, entry.folder_name, reason)
            return _existing(entry, dossier_id, now, Marker.FAILED, reason)
        if self.directory_read(0) is None:
            reason = f"dossier keys not readable ({self.error})"
            return _existing(entry, dossier_id, now, Marker.FAILED, reason)
        occupied = self.occupied(target_folder)
        name = key_rule.dossier_name(entry.path, dossier_id, occupied)
        new = dossier_sheets.dossier(target_folder, name)
        try:
            dossier_sheets.rename(now, new)
        except OSError as error:
            reason = log.error_text(error)
            _log.warning("[Dossier] %s → %s not renamed (%s) — next run.", now.name, name, reason)
            return _existing(entry, dossier_id, now, Marker.FAILED, reason)
        beforehand = self.occupied(now.parent)
        if beforehand.get(now.name) == dossier_id:
            del beforehand[now.name]
        occupied[name] = dossier_id
        return _existing(entry, dossier_id, new, Marker.CATCH_UP)

    def _dossier_folder(self, kind: str) -> Path:
        folder = self.location.dossier_folder(kind)
        if folder is None:
            raise ValueError(f"Type without dossier folder: {kind!r}")
        return folder


def _existing(
    entry: Folder, dossier_id: str, dossier: Path, marker: Marker, reason: str | None = None
) -> Assignment:
    return Assignment(
        folder=entry,
        marker=marker,
        dossier_id=dossier_id,
        dossier=dossier,
        dossier_name=dossier.name,
        new=False,
        reason=reason,
    )


def _folder_key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


# --- Free folders -------------------------------------------------------------------------------


def _unit(
    entry: Folder,
    round_: settings.Settings,
    stock: Mapping[str, manifest.StockEntry],
    book: ledger.Ledger,
) -> Assignment:
    """A free folder is mirrored under `<memory>\\<dossier folder of the source or type>`."""
    source = round_.source(entry.type)
    root = round_.start.memory / (source["dossier_folder"] or source["type"])
    dossier_id = manifest.to_rel_path(stock, entry.type, entry.folder_name)
    if dossier_id is None:
        dossier_id = _from_ledger(entry.folder_name, stock, book)
    return Assignment(
        folder=entry,
        marker=Marker.FREE_FOLDER,
        dossier_id=dossier_id or dossier_key.new_dossier_id(),
        dossier=dossier_sheets.unit(root, entry.folder_name),
        dossier_name=None,
        new=dossier_id is None,
        reason=None,
    )


def _from_ledger(
    folder_name: str, stock: Mapping[str, manifest.StockEntry], book: ledger.Ledger
) -> str | None:
    """The dossier ID of the last attempt at a case of this path that no manifest carries."""
    attempts = ledger.attempts(book, types=[domain.AttemptType.CASE])
    for attempt in reversed(attempts):
        unit = attempt.unit
        if (
            isinstance(unit, domain.AttemptCase)
            and unit.folder_name == folder_name
            and attempt.dossier_id not in stock
        ):
            return attempt.dossier_id
    return None
