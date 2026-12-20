"""Cleaning up in the sweep: remove machine text of excluded and vanished cases.

The sweep checks the whole stock against blocklist and exclusion list; there is no flag "list
changed", the poll never cleans up. Per dossier (read from the keys of the dossiers,
with path and identifier of the folder) the following applies:

- **Fully blocked or excluded:** document index, web page, list of logs and images, the
  analyses of the deep scan (also in subfolders) and empty subfolders are dropped;
  the state carries `excluded`, the page is rebuilt. Page, `_Parts`, notes and
  parties stay. The manifest is deleted last: if cleaning up aborts before, the next sweep
  carries on.
- **Free again:** if a dossier carries `excluded` but the folder is no longer blocked, the
  mark is removed (it hangs on the dossier, not on a flag); the case is then read like any
  other.
- **Subfolder blocked or original gone:** analyses whose original is missing on the server
  or lies in a blocked subfolder, and empty blocked folders of the dossier, are dropped.

Free folders (folders without a case) have no dossier, only a folder in the memory: if the
free folder is excluded or its server folder is missing while the volume is reachable, its
folder is deleted completely, together with empty intermediate folders. A **case** whose
folder has vanished is never cleaned up (renamed or moved has a path of its own). If a volume
is not reachable, nothing is removed.
"""

import dataclasses
from collections.abc import Mapping
from pathlib import Path, PurePath

from vbkb import domain
from vbkb.base import clock, log
from vbkb.config import locations, settings
from vbkb.render import wording
from vbkb.rules import document_rule, name_rule
from vbkb.storage import (
    analyses,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    manifest,
)
from vbkb.tasks import case_read, dossier_assignment, dossier_publish

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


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
    blocklist = round_.value("storage.blocklist")
    excluded: list[str] = []
    release: list[str] = []
    figure = 0
    for discovery in dossier_key.read_all(location).dossiers.values():
        key = discovery.key
        if key.path is None or key.folder_name is None:
            continue
        checker = name_rule.checker(
            discovery.type, _root(key.path, key.folder_name), rules, blocklist
        )
        if checker is not None and checker.match(key.folder_name, key.folder_identifier):
            if _exclude(round_, discovery.dossier, key.dossier_id):
                excluded.append(key.dossier_id)
            continue
        if _release(round_, discovery.dossier, key.dossier_id):
            release.append(key.dossier_id)
        folder = dossier_assignment.Folder(
            type=discovery.type,
            folder_name=key.folder_name,
            path=key.path,
            identifier=key.folder_identifier,
        )
        figure += len(analysis_clean_up(round_, folder=folder, dossier=discovery.dossier))
        if checker is not None:
            name = key.folder_name
            dossier_sheets.empty_subfolder_remove(
                discovery.dossier,
                lambda rel_path, name=name, checker=checker: checker.match(f"{name}/{rel_path}"),
                wording.text("human_task.placeholder"),
            )
    units = _units(round_, location)
    return Result(
        excluded=tuple(excluded),
        release=tuple(release),
        units=units,
        analyses=figure,
    )


def analysis_clean_up(
    round_: settings.Settings, *, folder: dossier_assignment.Folder, dossier: Path
) -> tuple[str, ...]:
    """Deletes the analyses of the deep scan whose original is missing on the server or lies in
    an excluded subfolder; returns their paths.

    Analyses created by hand stay. If the folder of the case is not reachable, nothing is
    deleted.
    """
    present = analyses.existing_one(dossier)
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
        original = analysis.rel_path.partition(document_rule.ARCHIVE_SEPARATOR)[0]
        if original not in rel_paths and analyses.delete(dossier, analysis.rel_path):
            delete.append(analysis.rel_path)
    return tuple(delete)


# --- Dossiers ---------------------------------------------------------------------------------


def _exclude(round_: settings.Settings, dossier: Path, dossier_id: str) -> bool:
    """Removes the machine text of the dossier, marks the exclusion and deletes the manifest
    last; `True` if there was something to do."""
    change = False
    list_file = round_.value("features.sidecar.file_name")
    for sheet in (dossier_sheets.DOCUMENT_INDEX, dossier_sheets.WEB_PAGE, list_file):
        change |= dossier_sheets.delete(dossier, sheet)
    for analysis in analyses.existing_one(dossier):
        change |= analyses.delete(dossier, analysis.rel_path)
    change |= bool(
        dossier_sheets.empty_subfolder_remove(
            dossier, lambda _: True, wording.text("human_task.placeholder")
        )
    )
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


def _root(path: Path, folder_name: str) -> Path:
    """The root of the volume: the folder name is the path below it."""
    root = Path(path)
    for _ in name_rule.parts(folder_name):
        root = root.parent
    return root


# --- Free folders -----------------------------------------------------------------------------


def _units(round_: settings.Settings, location: locations.Locations) -> tuple[str, ...]:
    rules = round_.value("storage.sources")
    blocklist = round_.value("storage.blocklist")
    checker: dict[PurePath, name_rule.Checker | None] = {}
    remove = []
    stock: Mapping[str, manifest.StockEntry] = manifest.stock(round_.start.work_dir)
    for dossier_id, entry in stock.items():
        header = entry.header
        source = round_.source(header.type)
        if header.dossier is not None or source is None:
            continue
        volume = location.volume(header.folder_path)
        if volume is None:
            _log.warning(
                "Free folder %s: no volume for %s — not cleaned up.",
                header.folder_name,
                header.folder_path,
            )
            continue
        if volume.path not in checker:
            checker[volume.path] = name_rule.checker(volume.type, volume.path, rules, blocklist)
        members = header.folder_path.relative_to(volume.path).parts
        lock = checker[volume.path]
        if (lock is not None and lock.match("/".join(members))) or (
            _on_server(volume.path, members) is False
        ):
            root = round_.start.memory / (source["dossier_folder"] or source["type"])
            dossier_sheets.free_folder_remove(root, header.folder_name)
            manifest.delete(round_.start.work_dir, dossier_id)
            remove.append(header.folder_name)
            _log.info("Free folder %s removed.", header.folder_name)
    return tuple(remove)


def _on_server(root: Path, members: tuple[str, ...]) -> bool | None:
    """Whether the folder lies on the server; `None` if the volume or a folder on the way
    there is not reachable (then nothing counts as vanished)."""
    current = Path(root)
    for member in members:
        try:
            folder = file_store.subfolder(current)
        except domain.Environment:
            return None
        find = next((o for o in folder if o.name == member), None)
        if find is None:
            return False
        current = find.path
    return True
