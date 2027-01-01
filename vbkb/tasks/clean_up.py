"""Cleaning up in the sweep: remove machine text of excluded and vanished cases.

The sweep checks the whole stock against blocklist and exclusion list; there is no flag "list
changed", the poll never cleans up. Per dossier (read from the keys of the dossiers,
with path and identifier of the folder) the following applies:

- **Fully blocked or excluded:** document index, web page, list of logs and images, the
  full-text sheets of the program (also in subfolders), empty subfolders and what workstations
  found (inbox, waiting and done) are dropped; the state carries `excluded`, the page is rebuilt.
  Page, `_Parts`, notes and parties stay. The manifest is deleted last: if cleaning up aborts
  before, the next sweep carries on.
- **Free again:** if a dossier carries `excluded` but the folder is no longer blocked, the
  mark is removed (it hangs on the dossier, not on a flag); the case is then read like any
  other.
- **Subfolder blocked:** analyses whose original lies in a subfolder blocked by its name, and
  empty blocked folders of the dossier, are dropped. Their path alone shows it, so this also
  holds if the server is not reachable or has a new name.
- **Unreadable analysis:** a file in another character set, or locked, stays and is named in a
  warning; everything else in the dossier and in the stock is still cleaned up. The same holds for
  a file that cannot be deleted (write-protected, open); the next sweep tries again.
- **Original gone:** analyses whose original is missing on the server, or lies in a subfolder
  blocked by its identifier, are dropped. They stay if the folder now on the path of the dossier
  is not the one of this dossier, or if that is in doubt; an identifier nobody knows (restored
  backup, new server) is no doubt.

Free folders (folders without a case) have no dossier, only a folder in the memory: if the
free folder is excluded or its server folder is missing while the volume is reachable, its
folder is deleted completely, together with empty intermediate folders. The free folder of the
loose files of a volume goes with the last of them and after a change of its name. Any other free
folder that is called differently today goes once it is read under the new name and all its full
texts are there too. Unless it is excluded, none of them goes if its folder in the memory holds a
file that the program did not write: it stays with its entry in the stock, a warning names it, and
the reconcile reports it. If the folder of an excluded one is a dossier (its source had cases before
or has them now), it is cleaned like an excluded dossier, without the mark, and its entry goes only
if nothing blocked is left; so is an excluded dossier whose source has become one for the search
only. A free folder that shares the folder of that dossier in the memory keeps its own full texts
and is read anew in the same run. In a free folder that stays, subfolders blocked by their name are
cleaned as in a dossier. The blocks are those reading in applies to the same entry, also if a volume
lies in another one; those of the outer volume never remove a whole entry whose folder lies on the
inner one. A **case** whose folder has vanished is never cleaned up (renamed or moved has a path of
its own). If a volume is not reachable, no free folder is removed.
"""

import dataclasses
import errno
import os
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path, PurePath, PurePosixPath

from vbkb import domain
from vbkb.base import clock, files, log
from vbkb.config import locations, settings
from vbkb.render import wording
from vbkb.rules import document_rule, key_rule, name_rule
from vbkb.storage import (
    analyses,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    inbox,
    manifest,
    own_folders,
)
from vbkb.tasks import case_read, dossier_assignment, dossier_publish

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)
# Folder on the server → the names of the folders in it; `None`: not reachable, never "empty".
_Listed = dict[Path, set[str] | None]


@_fixed
class Result:
    """What the sweep cleaned up: dossier IDs of the newly excluded and of the released
    dossiers, folder names of the removed free folders, number of deleted analyses."""

    excluded: tuple[str, ...] = ()
    release: tuple[str, ...] = ()
    units: tuple[str, ...] = ()
    analyses: int = 0


# --- The sweep --------------------------------------------------------------------------------


def in_sweep(round_: settings.Settings) -> Result:
    """Cleans up the whole stock, dossiers and free folders; errors go out unchanged."""
    location = locations.compose(round_)
    rules = round_.value("storage.sources")
    excluded: list[str] = []
    release: list[str] = []
    figure = 0
    directory = dossier_key.read_all(location)
    stay: list[dossier_key.Discovery] = []
    checkers: dict[tuple[str, PurePath], name_rule.Checker | None] = {}
    for discovery in directory.dossiers.values():
        key = discovery.key
        if key.path is None or key.folder_name is None:
            continue
        own = case_read.volume_root(discovery.type, key.folder_name, key.path, round_=round_)
        whose = (own.type, own.path)
        if whose not in checkers:
            checkers[whose] = _checker(round_, *whose)
        checker = checkers[whose]
        if checker is not None and checker.match(key.folder_name, key.folder_identifier):
            if _exclude(round_, location.inbox, discovery.dossier, key.dossier_id):
                excluded.append(key.dossier_id)
            continue
        if _release(round_, discovery.dossier, key.dossier_id):
            release.append(key.dossier_id)
        if checker is not None:
            figure += _blocked_subfolders(discovery.dossier, key.folder_name, checker)
        stay.append(discovery)
    other = _with_other_folder([discovery.key for discovery in stay], directory, rules)
    for discovery in stay:
        key = discovery.key
        if key.dossier_id in other:
            _log.info(
                "Analyses of %s not cleaned up: the folder on its path may not be its own.",
                discovery.dossier_name,
            )
        else:
            folder = dossier_assignment.Folder(
                type=discovery.type,
                folder_name=key.folder_name,
                path=key.path,
                identifier=key.folder_identifier,
            )
            figure += len(analysis_clean_up(round_, folder=folder, dossier=discovery.dossier))
    units, in_units = _units(round_, location)
    return Result(
        excluded=tuple(excluded),
        release=tuple(release),
        units=units,
        analyses=figure + in_units,
    )


def _checker(round_: settings.Settings, kind: str, root: Path) -> name_rule.Checker | None:
    """The checker for this volume, also if it is not reachable: then an own folder that only the
    server could recognize stays unknown, and its texts wait for the next sweep."""
    blocklist = own_folders.blocklist(round_, kind, root, sure=False)
    return name_rule.checker(kind, root, round_.value("storage.sources"), blocklist)


def _blocked_subfolders(memory: Path, folder: str, checker: name_rule.Checker) -> int:
    """Deletes the analyses in the subfolders blocked by name and those subfolders, if empty;
    returns the number of analyses. The server is not asked. `memory` is the dossier or the folder
    of a free folder, `folder` its path on the server from the root of the volume."""

    def blocked(rel_path: str) -> bool:
        return checker.match(f"{folder}/{rel_path}")

    figure = 0
    # A cleaned name in the memory does not tell the one on the server; its analyses do.
    cleaned = set()
    for analysis in _readable(memory):
        # Only the folder counts: reading in never puts a file to the exclusions.
        subfolder = document_rule.outer(analysis.rel_path).rpartition("/")[0]
        if subfolder and blocked(subfolder):
            figure += bool(_analysis_delete(memory, analysis))
            for above in (subfolder, *map(str, PurePosixPath(subfolder).parents[:-1])):
                if blocked(above):
                    cleaned.add(dossier_sheets.unit(memory, above).relative_to(memory).as_posix())
    _empty_subfolders(memory, lambda name: name in cleaned or blocked(name))
    return figure


def _readable(memory: Path, skipped: list[Path] | None = None) -> list[analyses.Analysis]:
    """The analyses in this folder; a file that alone is unreadable stays, is reported and goes
    into `skipped`."""
    skipped = [] if skipped is None else skipped
    find = analyses.existing_one(memory, skipped=skipped)
    for file in skipped:
        _log.warning("%s: %s cannot be read and is not cleaned up.", memory.name, file)
    return find


def _delete(name: str, memory: Path, delete: Callable[..., object], *what: object) -> bool | None:
    """Calls `delete(*what)`; whether there was something to delete. `None` if a single file stays
    because it is write-protected or open: a warning names it with `name`, the next sweep tries
    again. If nothing at all can be written in `memory`, the error goes out."""
    try:
        return bool(delete(*what))
    except PermissionError as error:
        if not _writable(memory):
            raise
        _log.warning(
            "%s: %s cannot be deleted now (%s) and stays until the next sweep.",
            name,
            error.filename,
            log.error_text(error),
        )
        return None


def _writable(folder: Path) -> bool:
    """Whether a file can be created and deleted in the folder; tried out, because Windows does not
    tell it beforehand."""
    trial = folder / f"_Clean-up.{os.getpid()}.tmp"
    try:
        files.write_bytes(trial, b"")
        os.remove(files.long(trial))
    except OSError:
        return False
    return True


def _analysis_delete(memory: Path, analysis: analyses.Analysis) -> bool | None:
    return _delete(memory.name, memory, analyses.delete, memory, analysis.rel_path)


def _empty_subfolders(memory: Path, abandon: Callable[[str], bool]) -> bool:
    """Deletes the empty subfolders to abandon; `True` if there were any. A placeholder that is
    open, or that a person saved in another character set, does not stop the clean-up."""
    remove = dossier_sheets.empty_subfolder_remove
    try:
        return bool(_delete(memory.name, memory, remove, memory, abandon, _placeholders()))
    except files.Unreadable as error:
        if error.errno != errno.EILSEQ:
            raise
        _log.warning(
            "%s: empty subfolders not all removed, %s cannot be read.", memory.name, error.filename
        )
        return False


def _placeholders() -> set[str]:
    """The text of `_Folder.md` in every language: one written under another language is still
    the program's own."""
    return {texts["human_task.placeholder"] for texts in wording.CORE.per_language.values()}


def _with_other_folder(
    keys: Sequence[dossier_key.Key],
    directory: dossier_key.Directory,
    sources: Sequence[name_rule.Source],
) -> set[str]:
    """The dossiers whose path now holds a folder that the key rule would not give them, or that
    may be another one: their own folder shows up elsewhere, or a key is unreadable and may
    carry the unknown identifier."""
    listed: dict[Path, dict[str, str | None]] = {}
    present = {key.dossier_id: dossier_assignment.identifier_at(key.path, listed) for key in keys}
    on_server = {identifier for folders in listed.values() for identifier in folders.values()}
    all_ = [discovery.key for discovery in directory.dossiers.values()]
    other = set()
    for key in keys:
        identifier = present[key.dossier_id]
        if identifier and identifier == key.folder_identifier:
            continue
        folder = key_rule.Folder(type=key.type, folder_name=key.folder_name, identifier=identifier)
        in_doubt = key_rule.other_folder(key.folder_identifier, identifier) and (
            directory.unreadable or key.folder_identifier in on_server
        )
        if in_doubt or key_rule.assign(folder, all_, sources).dossier_id != key.dossier_id:
            other.add(key.dossier_id)
    return other


def analysis_clean_up(
    round_: settings.Settings, *, folder: dossier_assignment.Folder, dossier: Path
) -> tuple[str, ...]:
    """Deletes the analyses of the program whose original is missing on the server or lies in
    an excluded subfolder; returns their paths.

    Analyses created by hand stay. If the folder of the case is not reachable, nothing is
    deleted.
    """
    present = _readable(dossier)
    if not present:
        return ()
    try:
        items = case_read.list_files(folder, round_=round_)
    except domain.Environment as error:
        _log.warning("Analyses of %s not cleaned up: %s", folder.folder_name, log.error_text(error))
        return ()
    rel_paths = {file.rel_path for file in items.files}
    delete = []
    for analysis in present:
        gone = document_rule.outer(analysis.rel_path) not in rel_paths
        if gone and _analysis_delete(dossier, analysis):
            delete.append(analysis.rel_path)
    return tuple(delete)


# --- Dossiers ---------------------------------------------------------------------------------


def _exclude(round_: settings.Settings, box: Path, dossier: Path, dossier_id: str) -> bool:
    """Removes the machine text of the dossier, marks the exclusion and deletes the manifest
    last; `True` if there was something to do."""
    change = any(_machine_text_delete(round_, dossier, _readable(dossier)))
    _delete(dossier.name, box, inbox.findings_remove, box, dossier_id)
    list_file = round_.value("features.sidecar.file_name")
    today = clock.now().date().isoformat()

    def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change | None:
        if parts.state is None or parts.state.get("excluded"):
            return None
        return dossier_parts.Change(state={"excluded": today})

    beforehand = dossier_parts.state_read(dossier)
    dossier_publish.change(
        dossier,
        calculate,
        dossier_id=dossier_id,
        values=dossier_publish.values(round_, lists=[list_file]),
    )
    change |= beforehand is not None and not beforehand.get("excluded")
    change |= manifest.delete(round_.start.work_dir, dossier_id)
    if change:
        _log.info("Dossier %s excluded: machine text removed.", dossier.name)
    return change


def _machine_text_delete(
    round_: settings.Settings, dossier: Path, texts: Iterable[analyses.Analysis]
) -> list[bool | None]:
    """Deletes the generated sheets except the page, these analyses and the empty subfolders; per
    step whether there was something to delete, `None` for a file that stays (`_delete`)."""
    list_file = round_.value("features.sidecar.file_name")
    return [
        *(
            _delete(dossier.name, dossier, dossier_sheets.delete, dossier, sheet)
            for sheet in (dossier_sheets.DOCUMENT_INDEX, dossier_sheets.WEB_PAGE, list_file)
        ),
        *(_analysis_delete(dossier, analysis) for analysis in texts),
        _empty_subfolders(dossier, lambda _: True),
    ]


def _release(round_: settings.Settings, dossier: Path, dossier_id: str) -> bool:
    """Takes the mark "excluded" out of a dossier whose folder is free again."""
    state = dossier_parts.state_read(dossier)
    if state is None or not state.get("excluded"):
        return False
    list_file = round_.value("features.sidecar.file_name")
    dossier_publish.change(
        dossier,
        lambda _: dossier_parts.Change(state={"excluded": None}),
        dossier_id=dossier_id,
        values=dossier_publish.values(round_, lists=[list_file]),
    )
    _log.info("Dossier %s released again: 'excluded' remark removed.", dossier.name)
    return True


# --- Free folders -----------------------------------------------------------------------------


def _units(round_: settings.Settings, location: locations.Locations) -> tuple[tuple[str, ...], int]:
    """Removes the free folders that are gone and cleans the blocked subfolders of the others;
    returns the names of the removed ones and the number of analyses deleted in the others."""
    rules = round_.value("storage.sources")
    checker: dict[tuple[str, PurePath], name_rule.Checker | None] = {}
    by_person: dict[tuple[str, PurePath], name_rule.Checker | None] = {}
    listed: _Listed = {}
    remove: dict[str, Path] = {}
    excluded: set[str] = set()
    subfolders: dict[str, tuple[Path, str, name_rule.Checker]] = {}
    stock: Mapping[str, manifest.StockEntry] = manifest.stock(round_.start.work_dir)
    free = {i: entry.header for i, entry in stock.items() if entry.header.dossier is None}
    # Nobody else asks about them: `dossier_key.read_all` passes over the folders of such a source.
    text_only = {source.type for source in location.sources if source.dossier_folder is None}
    former = {
        i: entry.header
        for i, entry in stock.items()
        if entry.header.dossier is not None and entry.header.type in text_only
    }
    entries = free | former
    for dossier_id, header in entries.items():
        source = round_.source(header.type)
        if source is None:
            continue
        volume = location.volume(header.folder_path)
        if volume is None:
            _log.warning(
                "Free folder %s: no volume for %s — not cleaned up.",
                header.folder_name,
                header.folder_path,
            )
            continue
        members = header.folder_path.relative_to(volume.path).parts
        reading = _reading(header, volume, round_, location)
        whose = (reading.type, reading.path)
        if whose not in checker:
            checker[whose] = _checker(round_, *whose)
            by_person[whose] = name_rule.checker(*whose, rules, round_.value("storage.blocklist"))
        lock = checker[whose]
        folder = "/".join(header.folder_path.relative_to(reading.path).parts)
        root = round_.start.memory / (source["dossier_folder"] or source["type"])
        # What an outer volume excludes may be a volume of its own: that entry stays.
        blocked = reading.path == volume.path and lock is not None and lock.match(folder)
        if lock is not None and folder:  # without: the loose files of a volume
            subfolders[dossier_id] = (_memory(root, header), folder, lock)
        if blocked or (
            dossier_id in free
            and (
                _vanished(header, volume.path, members, round_, location, listed)
                or (
                    members
                    and _renamed(header, free.values(), root, rules, location)
                    and _on_server(volume.path, members, listed)
                )
            )
        ):
            remove[dossier_id] = root
            # Nobody locked what is only a folder of the program: what a person wrote stays.
            person = by_person[whose]
            if blocked and (dossier_id in former or (person is not None and person.match(folder))):
                excluded.add(dossier_id)
    # After a change of the name only in case, the new entry lies in the same folder.
    staying: dict[tuple[str, str], list[str]] = defaultdict(list)
    for i, header in free.items():
        if i not in remove:
            staying[_place(header)].append(i)
    removed = []
    by_hand = set()
    for dossier_id, root in remove.items():
        header = entries[dossier_id]
        name = header.folder_name
        sharing = staying.get(_place(header), [])
        if dossier_id in former or not sharing:
            if dossier_id in excluded:
                gone = _excluded_remove(round_, root, header, sharing)
            elif _by_hand(name, _memory(root, header)):
                by_hand.add(dossier_id)
                continue
            else:
                gone = _free_folder_remove(root, name)
            if not gone:
                continue  # with its entry in the stock the next sweep tries again
        manifest.delete(round_.start.work_dir, dossier_id)
        removed.append(name)
        _log.info("Entry of free folder %s removed from the stock.", name)
    figure = sum(
        _blocked_subfolders(memory, folder, lock)
        for i, (memory, folder, lock) in subfolders.items()
        if (i not in remove or i in by_hand) and dossier_sheets.is_there(memory)
    )
    return tuple(removed), figure


def _reading(
    header: manifest.Header,
    volume: locations.Volume,
    round_: settings.Settings,
    location: locations.Locations,
) -> locations.Volume:
    """The volume whose blocks reading in applies to this entry. For the loose files of the
    outermost `volume`, and for an entry whose source has cases now, `volume_root` only has the type
    of the entry to go by: that counts where this type has a volume, otherwise the volume there."""
    entry = (header.type, header.folder_name, header.folder_path)
    read = case_read.volume_root(*entry, round_=round_)
    there = location.volume(read.path) or volume
    volumes = (one for source in location.sources for one in source.volumes)
    return next((v for v in volumes if (v.type, v.path) == (read.type, there.path)), there)


def _memory(root: Path, header: manifest.Header) -> Path:
    """The folder of this entry in the memory; that of a dossier is not named like its path."""
    if header.dossier is not None:
        return dossier_sheets.dossier(root, header.dossier)
    return dossier_sheets.free_folder(root, header.folder_name)


def _free_folder_remove(root: Path, name: str) -> bool:
    """Whether nothing is left of the folder of this free folder."""
    return _delete(name, root, dossier_sheets.free_folder_remove, root, name) is not None


def _excluded_remove(
    round_: settings.Settings, root: Path, header: manifest.Header, sharing: Sequence[str]
) -> bool:
    """Removes the folder of an excluded entry; whether nothing blocked is left in it. If it is a
    dossier, because its source had cases before or has them now, only the machine text goes, as
    in every excluded dossier. `sharing` are the free folders that stay and lie in the same folder
    of the memory: their full texts stay, for the sheets they are read anew in this run."""
    memory = _memory(root, header)
    skipped: list[Path] = []
    texts = None
    try:
        os.stat(files.long(round_.start.memory))  # gone: an error, never "nothing left"
        if not dossier_sheets.is_there(memory):
            if header.dossier is not None:
                _log.warning(
                    "Dossier %s of the excluded folder %s is not in the memory. If a person "
                    "renamed or moved it, its full texts are still there under the other name.",
                    header.dossier,
                    header.folder_name,
                )
            return True
        if header.dossier is not None or dossier_sheets.is_dossier(memory):
            known = _known_files(round_, sharing)
            texts = [
                analysis
                for analysis in _readable(memory, skipped)
                if not known or (analysis.rel_path, analysis.source_hash) not in known
            ]
    except OSError as error:
        _log.warning(
            "Free folder %s is excluded, but not cleaned up: its folder in the memory cannot be "
            "listed (%s). The next sweep tries again.",
            header.folder_name,
            log.error_text(error),
        )
        return False
    if texts is None:
        return _free_folder_remove(root, header.folder_name)
    for dossier_id in sharing:  # before the sheets: an abort must not leave it without them
        manifest.delete(round_.start.work_dir, dossier_id)
    done = _machine_text_delete(round_, memory, texts)
    _log.info("Free folder %s is a dossier: only its machine text goes.", header.folder_name)
    return not skipped and None not in done


def _known_files(round_: settings.Settings, dossier_ids: Iterable[str]) -> set[tuple[str, object]]:
    """Path and checksum of the files in these manifests."""
    cases = (manifest.read(round_.start.work_dir, dossier_id) for dossier_id in dossier_ids)
    return {(file.rel_path, file.checksum) for case in cases if case for file in case.files}


def _by_hand(name: str, memory: Path) -> bool:
    """Whether the folder of this free folder that is gone, called differently today or a folder of
    the program itself must stay, because a person has put something into it or a file in it cannot
    be read; a warning says so."""
    foreign = dossier_sheets.free_folder_foreign(
        memory,
        [analysis.path for analysis in analyses.existing_one(memory, skipped=[])],
        _placeholders(),
        ignore=name_rule.NOT_COUNTED,
    )
    if foreign:
        _log.warning(
            "Free folder %s is no longer on the server, is called differently today or is now a "
            "folder of the program itself, but not removed: its folder in the memory holds files "
            "that the program did not write or cannot read.",
            name,
        )
    return foreign


def _place(header: manifest.Header) -> tuple[str, str]:
    """The folder of this entry in the memory, compared as the file system does."""
    return header.type, os.path.normcase(header.dossier or header.folder_name)


def _vanished(
    header: manifest.Header,
    root: Path,
    members: tuple[str, ...],
    round_: settings.Settings,
    location: locations.Locations,
    listed: _Listed,
) -> bool:
    """Whether what the free folder was read from is gone. The loose files of a volume are gone
    with the last one that counts, or if their entry is called differently today or its folder is
    no longer there."""
    entry = (header.type, header.folder_name, header.folder_path)
    former = dossier_assignment.former_loose_files(*entry, round_=round_)
    if not former and not dossier_assignment.is_loose_files(*entry, location):
        return _on_server(root, members, listed) is False
    # Listing a folder that is gone would only say "not readable".
    if former and _on_server(root, members, listed) is False:
        return True
    try:
        loose = case_read.loose_files(header.folder_path, round_=round_)
    except domain.Environment:
        return False
    return former or not loose


def _renamed(
    header: manifest.Header,
    free: Iterable[manifest.Header],
    root: Path,
    rules: Sequence[name_rule.Source],
    location: locations.Locations,
) -> bool:
    """Whether the folder of this ordinary free folder is called differently today and was already
    read under that name, with every full text it has. No, if a person has put something into its
    folder in the memory or a file there cannot be read."""
    path = header.folder_path
    source = location.source(header.type)
    if (
        source is None
        or source.dossier_folder is not None
        or dossier_assignment.is_loose_files(header.type, header.folder_name, path, location)
    ):
        return False
    rule = name_rule.source_from(rules, source.type)
    today = name_rule.unit_names(rule, source, path)
    if header.folder_name in today:
        return False
    successors = [
        other
        for other in free
        if (other.type, other.folder_path) == (header.type, path) and other.folder_name in today
    ]
    if not successors:
        return False
    if any(_place(other) == _place(header) for other in successors):
        return True  # only the entry goes, the folder stays
    memory = _memory(root, header)
    try:
        if _by_hand(header.folder_name, memory):
            return False
        texts = _full_texts(memory)
        if any(texts <= _full_texts(_memory(root, other)) for other in successors):
            return True
    except OSError as error:
        _log.warning(
            "Free folder %s is called differently today, but not removed: a file in the memory "
            "under its former or its new name cannot be read: %s",
            header.folder_name,
            log.error_text(error),
        )
        return False
    _log.info(
        "Free folder %s is called differently today and stays until its full texts are there "
        "under the new name.",
        header.folder_name,
    )
    return False


def _full_texts(memory: Path) -> set[str]:
    """The files with a full text in this folder; a placeholder for an unreadable file is none."""
    return {
        analysis.rel_path for analysis in analyses.existing_one(memory) if analysis.reason is None
    }


def _on_server(root: Path, members: tuple[str, ...], listed: _Listed) -> bool | None:
    """Whether the folder lies on the server; `None` if the volume or a folder on the way
    there is not reachable (then nothing counts as vanished). `listed` remembers the folders
    above, so that each is listed only once."""
    current = Path(root)
    for member in members:
        if current not in listed:
            try:
                listed[current] = {o.name for o in file_store.subfolder(current)}
            except domain.Environment:
                listed[current] = None
        names = listed[current]
        if names is None:
            return None
        if member not in names:
            return False
        current = current / member
    return True
