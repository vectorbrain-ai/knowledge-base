"""Structure test: before the first reading in, tell from names alone what would be missing or be
read wrongly.

**Flow** (`running`, started by hand):

1. Read the config. Data sources and volumes suffice; memory, work and log folder may be missing.
   Without a volume of a data source the test is impossible.
2. List the names of every volume down to the bottom, by the same rules as reading in: excluded
   and locked folders are not entered, ignored files do not count. Whatever is not readable is
   named with its reason, the rest goes on. A volume without content counts as not reachable, as
   in the start check: one with cases needs subfolders.
3. The names of the folders next to the volumes, without entering them.
4. The account and the comparison of the cases (`structure_pattern`).
5. The short report for the screen, and the full one as a file: into the work folder, or to the
   place the call names. Whether it can be written there is tried before step 2, which takes long
   on a big file server.

The full report is the only thing written, and nothing is remembered. Names of folders and files
never go to the log, only into the two reports.
"""

import contextlib
import dataclasses
import enum
import os
from collections.abc import Iterator
from pathlib import Path, PurePath

from vbkb import domain
from vbkb.base import catalog, files, log
from vbkb.config import load, locations, settings
from vbkb.render import structure_report, wording
from vbkb.rules import name_rule, structure_pattern
from vbkb.storage import file_store, structure_folder
from vbkb.tasks import case_read, overall_check

# Folders of Windows at the top of a drive; they are no filing.
_OF_THE_SYSTEM = frozenset({"$recycle.bin", "system volume information"})

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Outcome(enum.StrEnum):
    """How a structure test ended."""

    FINISHED = "finished"  # also if something was found or not readable
    IMPOSSIBLE = "impossible"  # config, data sources, volumes or a place for the report missing


@_fixed
class Result:
    """How the test ended. `notice` is for the screen: the short report and where the full one is,
    or the sentence for `IMPOSSIBLE`. It names folders and must not go to the log."""

    outcome: Outcome
    notice: str
    checked: structure_report.Checked | None = None


def running(config: Path, report: Path | None = None) -> Result:
    """A full structure test with the config at this location. `report`: the file for the full
    report; without it, the report goes into the work folder."""
    try:
        loaded = load.load(config)
        catalog.use(loaded.values["language"])
        round_ = overall_check.round_unchecked(config, loaded)
        location = locations.compose(round_)
        if not any(source.volumes for source in location.sources):
            raise domain.RunImpossible(wording.text("structure.notice.no_volume", config=config))
        _require_place(report, round_, location)
    except domain.RunImpossible as error:
        return Result(outcome=Outcome.IMPOSSIBLE, notice=str(error) or type(error).__name__)
    checked = _check(round_, location)
    stored = _store(checked, report, location.work_dir)
    notice = f"{structure_report.short(checked)}\n\n{stored}"
    return Result(outcome=Outcome.FINISHED, notice=notice, checked=checked)


# --- The full report ----------------------------------------------------------------------------


def _require_place(
    report: Path | None, round_: settings.Settings, location: locations.Locations
) -> None:
    """Impossible if there is no place for the full report, one where it must not go, or one that
    cannot be written to."""
    if report is None:
        if not (location.work_dir.is_absolute() and location.work_dir.is_dir()):
            raise domain.RunImpossible(wording.text("structure.notice.no_work_dir"))
    elif not report.parent.is_dir():
        text = wording.text("structure.notice.report_without_folder", folder=report.parent)
        raise domain.RunImpossible(text)
    elif report.exists(follow_symlinks=False):
        raise domain.RunImpossible(wording.text("structure.notice.report_exists", file=report))
    elif _forbidden(report.parent, [location.memory, *(v.path for v in _volumes(round_))]):
        raise domain.RunImpossible(wording.text("structure.notice.report_forbidden", file=report))
    try:
        if report is None:
            structure_folder.prepare(location.work_dir)
        else:
            structure_folder.try_writing(report)
    except OSError as error:
        place = _place(report, location.work_dir)
        reason = log.error_text(error)
        text = wording.text("structure.notice.report_not_writable", place=place, reason=reason)
        raise domain.RunImpossible(text) from error


def _forbidden(folder: Path, places: list[Path]) -> bool:
    """Whether a folder lies in one of these locations of the config. The same folder can have
    several names (share, drive letter, prefix for long paths), so not only the text counts."""
    above = list(_identities(folder))
    return any(_lies_in(folder, above, place) for place in places)


def _lies_in(folder: Path, above: list[os.stat_result], place: Path) -> bool:
    """In a missing or unreachable place nothing lies."""
    if not place.is_absolute():  # not entered yet
        return False
    try:
        if file_store.folder_under(place, folder):
            return True
        own = os.stat(files.long(place))
    except (domain.Environment, OSError):
        return False
    return any(os.path.samestat(own, one) for one in above)


def _identities(folder: Path) -> Iterator[os.stat_result]:
    """The folder and all above it, links resolved; those without an identity are left out: some
    file systems give every folder the number 0."""
    resolved = Path(os.path.realpath(files.long(folder)))
    for one in (resolved, *resolved.parents):
        with contextlib.suppress(OSError):
            state = os.stat(one)
            if state.st_ino:
                yield state


def _place(report: Path | None, work_dir: Path) -> Path:
    return work_dir / structure_folder.FOLDER if report is None else report


def _store(checked: structure_report.Checked, report: Path | None, work_dir: Path) -> str:
    """Writes the full report; the sentence that says where it is, or why there is none."""
    content = structure_report.full(checked)
    try:
        if report is None:
            file = structure_folder.write(work_dir, content)
        else:
            file = structure_folder.write_to(report, content)
    except OSError as error:
        place, reason = _place(report, work_dir), log.error_text(error)
        return wording.text("structure.notice.report_not_written", place=place, reason=reason)
    return wording.text("structure.notice.report_written", file=file)


# --- The test -----------------------------------------------------------------------------------


def _check(round_: settings.Settings, location: locations.Locations) -> structure_report.Checked:
    volumes = [
        structure_pattern.Listed(
            volume=volume,
            tree=_tree(volume, round_),
            neighbours=_neighbours(volume.path, location),
        )
        for volume in _volumes(round_)
    ]
    sources = round_.value("storage.sources")
    account, findings = structure_pattern.account(volumes, sources)
    patterns = structure_pattern.learn(volumes, sources)
    words = structure_pattern.Words(
        office=round_.value("structure.office_words"),
        template=round_.value("structure.template_words"),
    )
    suspicious = structure_pattern.suspicious(volumes, sources, patterns, words)
    return structure_report.Checked(
        account=account,
        findings=(*findings, *suspicious),
        patterns=patterns,
        sources=sources,
        volumes=volumes,
        unreadable=tuple(dict(_unreadable(volumes)).items()),
    )


def _volumes(round_: settings.Settings) -> list[locations.Volume]:
    """The volumes as the config lists them. Those of the sources would not do: with `general` a
    volume is there twice, and one whose type has no data source is missing, though nothing in it
    would be read."""
    return [
        locations.Volume(type=entry["type"], path=Path(entry["path"]), name=entry["name"])
        for entry in round_.value("machine.volumes")
    ]


def _tree(volume: locations.Volume, round_: settings.Settings) -> structure_pattern.Tree:
    """The names of a volume; if it is not reachable, only its root with the reason."""
    checker = name_rule.checker(
        volume.type,
        volume.path,
        round_.value("storage.sources"),
        round_.value("storage.blocklist"),
    )
    source = name_rule.source_from(round_.value("storage.sources"), volume.type)
    with_cases = source is not None and not source["only_text"]
    ignore = case_read.ignored(round_)
    try:
        root, *below = file_store.names(volume.path, ignore=ignore, excluded=checker)
        locked = checker is not None and checker(file_store.folder(volume.path))
    except domain.Environment as error:
        root, below = file_store.NamesOf("", reason=log.error_text(error.__cause__ or error)), []
    else:
        if not root.folder and with_cases:
            reason = wording.text("start_check.volume_without_folders")
            root = file_store.NamesOf("", reason=reason)
        elif not root.folder and not structure_pattern.loose_files(root.files):
            root = file_store.NamesOf("", reason=wording.text("start_check.volume_empty"))
        elif locked:  # as in reading in: only the loose files are left out
            root = dataclasses.replace(root, files=())
    return structure_pattern.Tree(_folder(entry) for entry in (root, *below))


def _folder(entry: file_store.NamesOf) -> structure_pattern.TreeFolder:
    reason = entry.reason
    if reason == file_store.JUNCTION:
        reason = wording.text("structure.reason.junction")
    return structure_pattern.TreeFolder(
        members=name_rule.parts(entry.rel_path),
        files=entry.files,
        excluded=entry.excluded,
        reason=reason or None,
    )


def _neighbours(volume: Path, location: locations.Locations) -> tuple[str, ...]:
    """The names of the folders next to a volume, without those of the system and those that lead
    to a location of the program itself: the config names them."""
    above = volume.parent
    if above == volume:
        return ()
    try:
        names = next(file_store.names(above)).folder  # only the first step: nothing is entered
    except domain.Environment as error:
        reason = log.error_text(error.__cause__ or error)
        _log.info("[Structure] Folders next to a volume not listable (%s).", reason)
        return ()
    own = (location.memory, location.work_dir, location.log_folder, location.inbox)
    return tuple(
        name
        for name in names
        if name.casefold() not in _OF_THE_SYSTEM
        and not any(path.is_relative_to(above / name) for path in own)
    )


def _unreadable(volumes: list[structure_pattern.Listed]) -> Iterator[tuple[PurePath, str]]:
    for listed in volumes:
        for folder in listed.tree.under(()):
            if folder.reason is not None:
                yield listed.volume.path.joinpath(*folder.members), folder.reason
