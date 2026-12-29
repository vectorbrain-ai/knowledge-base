"""Ingest a case: scaffold, key, reading, series, archives, full-text sheets, duplicates,
occurrences, document index, inventory, state, publishing — and the manifest last.

The run assigns the folder (`dossier_assignment`), lists it (`list_files`), decides about
being due (`due`) and then hands it over here. `read` always works in an attempt of the
type `case` at its state (folder time and file list); if the case has failed twice at this
state, it is not touched.

Reading goes through the read pipeline: checksums (taken over if date and size are equal), then
all files whole, series and archives too; only series without a reader (photos) stay unread. A
file that could not be read is missing individually and appears in the manifest under "without
result"; one that was given up and one with a first error stands as a file without text and in
the inventory under "not readable".

Every file with a reader gets a sheet with its full text (`analyses`), or a placeholder with the
reason; of the contents of archives and mails those that count as a document. A manifest means:
read whole, the sheets are written, ready for the AI. If the volume is gone after reading, the
case ends without a manifest and without a counted attempt.

Extras (document index, list of logs and images, occurrences) never cost the case: if they
fail, a warning goes to the log. Inventory, state and page go through the gate
`dossier_publish`; if that fails, the case fails. The manifest is written last and
atomically: if the run aborts before, it is missing, and the next run reads the case anew.
"""

import dataclasses
import json
import os
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path

from vbkb import domain
from vbkb.base import checksum, clock, files, log
from vbkb.config import locations, page_shape, settings
from vbkb.render import side_sheets, wording
from vbkb.rules import change, document_rule, name_rule, series_rule, tally_rule
from vbkb.storage import (
    ai_cache,
    analyses,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    human_task,
    ledger,
    manifest,
    text_cache,
)
from vbkb.tasks import (
    archives,
    attempt,
    dossier_assignment,
    dossier_publish,
    parties_occurrences,
    read_pipeline,
    reader,
)

WITHOUT_EXTENSION = "ohne-endung"

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


# --- Data types ---------------------------------------------------------------------------------


@_fixed
class Sidecar:
    """Values of the list of logs and images (feature `sidecar`); the word lists of the log and
    image folders come from the lists under `read.`."""

    file_name: str
    title: str
    name_logs: str
    name_images: str
    group_folder: str = ""
    identifier_pattern: str = ""
    name_identifier: str = ""


@_fixed
class Features:
    """Values of the extras features; empty means: feature off. Without being passed in, those of
    the config apply (`from_round`)."""

    sidecar: Sidecar | None = None
    parties: parties_occurrences.Values | None = None


def from_round(round_: settings.Settings) -> Features:
    """The features according to the config: the list of logs and images only if
    `features.sidecar.enabled`; the occurrences of the parties only if
    `features.parties.enabled`."""
    sidecar = None
    if round_.enabled("sidecar"):
        sidecar = Sidecar(
            **{
                field.name: round_.value(f"features.sidecar.{field.name}")
                for field in dataclasses.fields(Sidecar)
            }
        )
    parties = None
    if round_.enabled("parties"):
        parties = parties_occurrences.values(
            round_,
            enabled=True,
            context_char=round_.value("features.parties.context_char"),
            postal_code_pattern=round_.value("features.parties.postal_code_pattern"),
        )
    return Features(sidecar=sidecar, parties=parties)


@_fixed
class Result:
    """What happened to the case: read (with the manifest that was written) or not touched
    because it is given up at this state (`abandon` is then the tally, `manifest` empty)."""

    assignment: dossier_assignment.Assignment
    was_read: bool
    # Without a default: with `= None` the field in the class body shadowed the module `manifest`.
    manifest: manifest.Manifest | None
    abandon: tally_rule.Tally | None = None


# --- List, state, due ---------------------------------------------------------------------------


def list_files(
    folder: dossier_assignment.Folder, *, round_: settings.Settings
) -> file_store.FileList:
    """The files of the case with date and size; ignored names and `_Notes.md` are missing,
    blocked and excluded subfolders are not entered. Not readable: `Environment`.

    Blocks and exclusions are those of the volume the folder is read from (`volume_root`): a free
    folder can lie on the volume of another type.
    For the loose files of a volume only the files directly in it, no subfolder.
    """
    location = locations.compose(round_)
    root = Path(folder.path)
    if dossier_assignment.is_loose_files(folder.type, folder.folder_name, root, location):
        return file_store.FileList(
            folder_time=file_store.folder(root).time,  # before the list, as in `file_list`
            folder=(),
            files=loose_files(root, round_=round_),
        )
    volume = volume_root(folder.type, folder.folder_name, root, round_=round_)
    checker = name_rule.checker(
        volume.type,
        volume.path,
        round_.value("storage.sources"),
        round_.value("storage.blocklist"),
    )
    return file_store.file_list(
        Path(folder.path),
        ignore=ignored(round_),
        excluded=checker,
    )


def volume_root(
    folder_type: str, folder_name: str, path: Path, *, round_: settings.Settings
) -> locations.Volume:
    """The volume a case or free folder is read from. The path alone does not tell, a volume can lie
    in another one and two sources can share one path. The name of a case is its path below the
    root, its volume one of its own type. For a free folder it is the volume that gives it this
    name today, otherwise the innermost one above it, on a shared path that of its own source: the
    name of a volume may contain a slash, so the segments do not count. Never the folder itself,
    which can be a volume of its own by now."""
    root = Path(path)
    location = locations.compose(round_)
    source = location.source(folder_type)
    if source is not None and source.dossier_folder is None:
        rule = name_rule.source_from(round_.value("storage.sources"), source.type)
        today = name_rule.unit_names(rule, source, root)
        if folder_name in today:
            return today[folder_name]
        above = location.volume(root.parent)
        if above is not None:
            same = [volume for volume in source.volumes if volume.path == above.path]
            # Its own volumes come first. Only the first of all puts no name before its folders,
            # so a former name with one before it is more likely from the last.
            plain = folder_name == root.relative_to(above.path).as_posix()
            return same[0 if plain else -1] if same else above
    for _ in name_rule.parts(folder_name):
        root = root.parent
    return locations.Volume(type=folder_type, path=root, name="")


def loose_files(volume: Path, *, round_: settings.Settings) -> tuple[file_store.File, ...]:
    """The files directly in a volume that count as loose files: without the ignored names,
    `_Notes.md` and the files of the operating system. Not readable: `Environment`."""
    return file_store.loose_files(volume, ignore=[*ignored(round_), *name_rule.NOT_COUNTED])


def ignored(round_: settings.Settings) -> list[str]:
    """The names of files that reading in leaves out everywhere: the ignored names, `_Notes.md`."""
    return [*round_.value("read.ignore_file_names"), human_task.NOTES]


def state(items: file_store.FileList) -> str:
    """The state of a case for the ledger: SHA-256 over folder time and file list (path,
    date, size)."""
    value = [
        clock.time_fact(items.folder_time),
        [[d.rel_path, clock.time_fact(d.date), d.size] for d in items.files],
    ]
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return checksum.from_bytes(text.encode("utf-8", "backslashreplace"))


def due(
    assignment: dossier_assignment.Assignment,
    items: file_store.FileList,
    *,
    round_: settings.Settings,
) -> change.Reason | None:
    """Why the case has to be read (manifest missing, folder changed, rating differs,
    file without result), or nothing. A dossier renamed since the last read, or a folder now
    under another main folder, counts as a changed folder: the AI round finds the dossier by the
    type and name in the manifest."""
    old_ones = manifest.read(round_.start.work_dir, _dossier_id(assignment))
    manifest_state = None
    if old_ones is not None:
        header = old_ones.header
        if (header.dossier, header.type) != (assignment.dossier_name, assignment.folder.type):
            return change.Reason.FOLDER_CHANGE
        manifest_state = change.ManifestState(
            folder_name=old_ones.header.folder_name,
            folder_time=old_ones.header.folder_time,
            files=old_ones.files,
            without_result=tuple(o.rel_path for o in old_ones.without_result),
            rating=old_ones.header.rating,
        )
    return change.due(
        folder_name=assignment.folder.folder_name,
        folder_time=items.folder_time,
        files=items.files,
        manifest=manifest_state,
        rating=change.rating(round_.value),
    )


# --- Read ---------------------------------------------------------------------------------------


def read(
    assignment: dossier_assignment.Assignment,
    items: file_store.FileList,
    *,
    round_: settings.Settings,
    book: ledger.Ledger,
    run: str,
    features: Features | None = None,
    again: bool = False,
) -> Result:
    """Reads the case in an attempt of the type `case`; the manifest last.

    `features` empty means: those of the config (`from_round`). `again` as in
    `read_pipeline.read`. If the case is given up at
    this state, nothing happens. Every exception goes out unchanged after the entry in the
    ledger; a dossier that belongs to another folder is a `domain.UnitError`, and nothing is
    written.
    """
    dossier_id = _dossier_id(assignment)
    unit = domain.AttemptCase(folder_name=assignment.folder.folder_name, state=state(items))
    kind = domain.AttemptType.CASE
    tally = attempt.tally(book, kind=kind, dossier_id=dossier_id, unit=unit, run=run)
    if tally.abandon:
        _log.info(
            "Case %s %s: given up at this state — not touched.",
            assignment.folder.type,
            assignment.folder.folder_name,
        )
        return Result(assignment=assignment, was_read=False, manifest=None, abandon=tally)
    with attempt.attempt(book, kind=kind, dossier_id=dossier_id, run=run, unit=unit):
        written = _Read(
            assignment,
            items,
            round_,
            book,
            run,
            features if features is not None else from_round(round_),
            again,
        ).execute()
    return Result(assignment=assignment, was_read=True, manifest=written)


def _dossier_id(assignment: dossier_assignment.Assignment) -> str:
    if assignment.dossier_id is None or assignment.dossier is None:
        raise ValueError(
            f"folder without dossier, cannot be read: {assignment.folder.folder_name!r}"
        )
    return assignment.dossier_id


# --- One pass -----------------------------------------------------------------------------------


@_fixed
class _ReadResult:
    """What reading produced: the file lines, "without result", the contents given up, the
    results with the beginnings of the texts and the series."""

    files: tuple[domain.ManifestEntry, ...]
    without_result: tuple[manifest.WithoutResult, ...]
    not_readable: Mapping[str, tally_rule.FailType]
    results: Mapping[str, read_pipeline.Result]
    series_list: series_rule.Result

    @property
    def loose(self) -> set[str]:
        return manifest.loose_without_result(self.without_result)


class _Read:
    """One pass over a case, in this order: scaffold, read, full-text sheets, extras, publish,
    manifest."""

    def __init__(
        self,
        assignment: dossier_assignment.Assignment,
        items: file_store.FileList,
        round_: settings.Settings,
        book: ledger.Ledger,
        run: str,
        features: Features,
        again: bool,
    ) -> None:
        self.assignment = assignment
        self.folder = assignment.folder
        self.items = items
        self.round = round_
        self.book = book
        self.run = run
        self.features = features
        self.again = again
        self.dossier_id = _dossier_id(assignment)
        self.dossier = Path(assignment.dossier)
        self.is_dossier = assignment.dossier_name is not None
        self.name = name_rule.split(
            self.folder.folder_name, round_.value("storage.sources"), self.folder.type
        )
        self.was_read_around = clock.now().replace(microsecond=0)

    def execute(self) -> manifest.Manifest:
        old_ones = manifest.read(self.round.start.work_dir, self.dossier_id)
        if self.is_dossier:
            self.scaffold()
        else:
            folder_name = self.folder.folder_name
            root = self.dossier.parents[folder_name.count("/")]  # as `dossier_sheets.unit`
            dossier_sheets.free_folder_create(root, folder_name)
        was_read = self.file_read(manifest.known_check_totals(old_ones) if old_ones else {})
        # If the volume went away while reading, the rest would describe half a case. Nothing after
        # this needs the volume.
        file_store.folder(Path(self.folder.path))
        without_sheet = self.sheets(was_read, old_ones)
        was_read = dataclasses.replace(
            was_read, without_result=(*was_read.without_result, *without_sheet)
        )
        new = self.manifest_build(was_read, self.occurrences(was_read))
        self.document_index(new)
        if self.is_dossier:
            self.sidecar(was_read)
            self.publish(was_read)
        manifest.write(self.round.start.work_dir, new)
        return new

    # --- Scaffold and key ---

    def scaffold(self) -> None:
        """Dossier, key, state, notes and subfolders — only what is missing. If the dossier belongs
        to another folder, nothing is created."""
        if not os.path.isdir(files.long(self.dossier)):
            dossier_sheets.dossier_create(self.dossier.parent, self.dossier.name)
        try:
            present = dossier_key.read(self.dossier)
        except dossier_key.Unreadable:
            present = None  # is written anew with the same dossier ID (with a warning)
        if present is not None and present.dossier_id != self.dossier_id:
            raise domain.UnitError(
                f"the dossier {self.dossier.name} belongs to another folder ({present.folder_name})"
            )
        dossier_key.write(self.dossier, dossier_assignment.key(self.assignment, round_=self.round))
        dossier_parts.state_create(
            self.dossier,
            dossier_parts.new_state(
                self.round,
                kind=self.folder.type,
                num=self.name.number,
                name=self.name.name,
                folder_path=self.folder.path,
            ),
        )
        human_task.template_create(
            self.dossier, self.name.number, self.name.name, wording.text("human_task.notes")
        )
        dossier_sheets.subfolder_create(
            self.dossier, self.items.folder, wording.text("human_task.placeholder")
        )

    # --- Read ---

    def file_read(self, known: read_pipeline.Known) -> _ReadResult:
        """Checksums, then everything whole in one go, also series and archives; only the series
        without a reader (photos) stay unread. Then what a series is."""
        case = Path(self.folder.path)
        totals = read_pipeline.check_totals(case, self.items.files, known=known, values=self.round)
        with_total = [d for d in self.items.files if isinstance(totals[d.rel_path], str)]
        rules = series_rule.SeriesRule.disabled(
            self.round.value,
            text_extensions=reader.EXTENSIONS,
            archive_extensions=archives.EXTENSIONS,
        )
        proposal = series_rule.proposal(with_total, rules)
        unread = {rel_path for s in proposal.without_text for rel_path in s.members}
        results = read_pipeline.read(
            [
                read_pipeline.Job(
                    rel_path=d.rel_path, path=case / d.rel_path, checksum=totals[d.rel_path]
                )
                for d in with_total
                if d.rel_path not in unread
            ],
            book=self.book,
            dossier_id=self.dossier_id,
            run=self.run,
            values=self.round,
            again=self.again,
        )
        for result in results.values():
            if (
                isinstance(result, read_pipeline.WasRead)
                and not result.from_cache
                and result.entry.pages_failed
            ):
                _log.warning(
                    "Case %s %s: %s — %s",
                    self.folder.type,
                    self.folder.folder_name,
                    result.rel_path,
                    result.entry.warning,
                )
        decide = series_rule.decide(
            proposal, {rel_path: _beginning(results[rel_path]) for rel_path in proposal.too_read}
        )
        members = {rel_path: s for s in decide.series_list for rel_path in s.members}
        return self._classify(totals, results, decide, members)

    def _classify(
        self,
        totals: Mapping[str, str | read_pipeline.Without],
        results: Mapping[str, read_pipeline.Result],
        decide: series_rule.Result,
        members: Mapping[str, series_rule.Series],
    ) -> _ReadResult:
        """Per file of the case (and per archive member) a line of the manifest or "without
        result"; the members of a series without a reader appear only with their name."""
        phases = self.round.value("read.phases")
        outlier = set(decide.outlier)
        lines: list[domain.ManifestEntry] = []
        without: list[manifest.WithoutResult] = []
        not_readable: dict[str, tally_rule.FailType] = {}
        for file in self.items.files:
            total = totals[file.rel_path]
            if isinstance(total, read_pipeline.Without):
                without.append(manifest.WithoutResult(rel_path=file.rel_path, reason=total.warning))
                continue
            series = members.get(file.rel_path)
            remark = wording.text(series_rule.REMARK_OUTLIER) if file.rel_path in outlier else None
            location = _Location(
                rel_path=file.rel_path, name=file.name, date=file.date, size=file.size
            )
            result = results.get(file.rel_path)
            if result is None:  # Series without a reader
                lines.append(_line(location, total, phases, series=_series_rel_path(series)))
                continue
            line = self._result_line(result, location, phases, series, remark, not_readable)
            if line is not None:
                lines.append(line)
        for result in results.values():
            if result.failed is not None:
                without.append(_without_result(result, result.failed, results))
            if result.archive is None or result.member is None:
                continue
            member = result.member
            location = _Location(
                rel_path=result.rel_path,
                name=member.path.rpartition("/")[2],
                date=member.date,
                size=member.size,
            )
            line = self._result_line(result, location, phases, None, None, not_readable)
            if line is not None:
                lines.append(dataclasses.replace(line, archive=result.archive))
        return _ReadResult(
            files=tuple(lines),
            without_result=tuple(without),
            not_readable=not_readable,
            results=results,
            series_list=decide,
        )

    def _result_line(
        self,
        result: read_pipeline.Result,
        location: "_Location",
        phases: Sequence[Mapping[str, object]],
        series: series_rule.Series | None,
        remark: str | None,
        not_readable: dict[str, tally_rule.FailType],
    ) -> domain.ManifestEntry | None:
        """The line for a result of the read pipeline; `None` if the file is individually missing
        in this read (then it appears under "without result")."""
        if isinstance(result, read_pipeline.WasRead):
            entry = result.entry
            return domain.ManifestEntry(
                rel_path=location.rel_path,
                name=location.name,
                extension=_extension(location.name),
                date=location.date,
                size=location.size,
                checksum=result.checksum,
                kind=entry.kind,
                phase_hint=document_rule.phase(location.rel_path, phases),
                text_source=entry.text_source,
                with_text=result.with_text,
                truncated=entry.truncated,
                warning=entry.warning,
                remark=remark,
                series=_series_rel_path(series),
                subject=entry.subject,
                sender=entry.sender,
                date_mail=entry.date_mail,
                attachments=entry.attachments,
            )
        line = _line(location, result.checksum, phases, series=_series_rel_path(series))
        if result.not_readable is not None:
            not_readable[location.rel_path] = result.not_readable
            return dataclasses.replace(line, warning=result.warning, remark=remark)
        return line if series is not None else None

    # --- Full-text sheets ---

    def sheets(
        self, was_read: _ReadResult, old_ones: manifest.Manifest | None
    ) -> list[manifest.WithoutResult]:
        """Deletes the orphaned sheets and writes those of the files that were read. A sheet that is
        locked costs only itself: its file is returned as "without result", so that the next
        sweep tries again."""
        self._memory_reachable()  # reading can have taken hours
        counted = {line.rel_path for line in document_rule.tally(was_read.files, was_read.loose)}
        with_sheet = {
            rel_path: result
            for rel_path, result in was_read.results.items()
            if reader.has_reader(_extension(rel_path.rpartition("/")[2]))
            and (result.archive is None or rel_path in counted)
        }
        # First delete, then write: after `Plan.pdf` became `plan.pdf`, Windows takes the old sheet
        # for the new one.
        without = self._orphaned_delete(was_read, old_ones, with_sheet)
        outdated = self._outdated(was_read, old_ones, with_sheet)
        for rel_path in outdated:
            result = with_sheet[rel_path]
            subfolder = document_rule.outer(rel_path).rpartition("/")[0]
            try:
                if subfolder and not self.is_dossier:  # a dossier has them from the scaffold
                    dossier_sheets.subfolder_create(
                        self.dossier, [subfolder], wording.text("human_task.placeholder")
                    )
                self._sheet_write(result)
            except OSError as error:
                reason = self._sheet_failed(rel_path, error)
                without.append(_without_result(result, reason, was_read.results))
        return without

    def _orphaned_delete(
        self,
        was_read: _ReadResult,
        old_ones: manifest.Manifest | None,
        with_sheet: Mapping[str, read_pipeline.Result],
    ) -> list[manifest.WithoutResult]:
        """Deletes the sheets of files that get none any more. What is "without result" now, or lies
        in such a container, keeps its sheet."""
        if old_ones is None or any(
            read_pipeline.is_container(o.rel_path, self.round) for o in old_ones.without_result
        ):
            # The old manifest does not name the contents of a container that was locked then.
            present = [a.rel_path for a in analyses.existing_one(self.dossier, skipped=[])]
        else:  # Over the network it would take too long to open every sheet
            present = [f.rel_path for f in old_ones.files if reader.has_reader(f.extension)]
        kept = {o.rel_path for o in was_read.without_result}
        without = []
        for rel_path in present:
            outer = document_rule.outer(rel_path)
            if rel_path in with_sheet or not kept.isdisjoint((rel_path, outer)):
                continue
            try:
                analyses.delete(self.dossier, rel_path)
            except OSError as error:
                reason = self._sheet_failed(rel_path, error)
                container = was_read.results.get(outer)
                if container is not None:  # Without the original, the sweep cleans up by itself
                    without.append(_without_result(container, reason, was_read.results))
        return without

    def _outdated(
        self,
        was_read: _ReadResult,
        old_ones: manifest.Manifest | None,
        with_sheet: Mapping[str, read_pipeline.Result],
    ) -> list[str]:
        """The files whose sheet has to be compared or written: not if the text came from the text
        cache, the line is the one of the last manifest and the sheet is there. The whole line,
        because another case can have read the same content better in the meantime."""
        if old_ones is None:
            return list(with_sheet)
        before = {line.rel_path: line for line in old_ones.files}
        without = {o.rel_path for o in old_ones.without_result}
        now = {line.rel_path: line for line in was_read.files}

        def current(rel_path: str, result: read_pipeline.Result) -> bool:
            return (
                isinstance(result, read_pipeline.WasRead)
                and result.from_cache
                and now[rel_path] == before.get(rel_path)
                and without.isdisjoint((rel_path, document_rule.outer(rel_path)))
                and os.path.exists(files.long(analyses.path(self.dossier, rel_path)))
            )

        return [
            rel_path for rel_path, result in with_sheet.items() if not current(rel_path, result)
        ]

    def _sheet_write(self, result: read_pipeline.Result) -> None:
        """The sheet with the full text from the text cache, or the placeholder."""
        rel_path = result.rel_path
        name = (rel_path if result.member is None else result.member.path).rpartition("/")[2]
        folder_name = self.folder.folder_name
        common = {
            "title": wording.text(
                "deep_scan.title",
                name=name,
                dossier=self.assignment.dossier_name or folder_name.rpartition("/")[2],
            ),
            "source_label": wording.text("deep_scan.source", rel_path=rel_path),
            "rel_path": rel_path,
            "scanned_at": self.was_read_around,
            "source_hash": result.checksum,
            "case_page": self.is_dossier,
        }
        if isinstance(result, read_pipeline.Without):
            analyses.placeholder_write(
                self.dossier,
                **common,
                kind=text_cache.NONE_READ_RESULT_KIND,
                reason=(result.abandon or result.error_type).value,
                sentence=self._placeholder_text(result),
            )
            return
        entry = text_cache.require(self.round.start.work_dir, result.checksum, name=result.checksum)
        analyses.write(
            self.dossier,
            **common,
            full_text_heading=wording.text("deep_scan.full_text"),
            kind=entry.kind,
            text_source=entry.text_source,
            truncated=entry.truncated,
            full_text=entry.text,
            warning=entry.warning,
        )

    def _placeholder_text(self, result: read_pipeline.Without) -> str:
        """Reason and hint as in the block "Not readable"; a first timeout and a problem of the
        machine are provisional. Names the setting if the time per scanned page ran out."""
        late = f"\n\n{wording.text('deep_scan.page_late')}" if result.page_late else ""
        kind = result.not_readable
        if kind is None:
            return wording.text("deep_scan.just_not_readable") + late
        sentence = wording.text(
            "deep_scan.not_readable_sentence", reason=side_sheets.not_readable_text(kind)
        )
        if kind is tally_rule.FailType.CRASHED:
            hint = wording.text("side_sheets.new_save")
        else:
            number = self.name.number or self.folder.folder_name
            hint = wording.text("deep_scan.once_more_hint", number=number)
        return f"{sentence}{late}\n\n{hint}"

    def _sheet_failed(self, rel_path: str, error: OSError) -> str:
        """Why the sheet stays as it is, also as a warning."""
        self._memory_reachable()
        reason = f"full-text sheet not up to date — {log.error_text(error)}"
        _log.warning("%s: %s — %s", self.folder.folder_name, rel_path, reason)
        return reason

    def _memory_reachable(self) -> None:
        """If the memory itself is gone, that is not up to the case: `Environment`."""
        try:
            os.stat(files.long(self.dossier))
        except OSError as error:
            raise domain.Environment(
                f"{self.dossier} not reachable: {log.error_text(error)}"
            ) from error

    # --- Extras ---

    def occurrences(self, was_read: _ReadResult) -> manifest.Occurrences | None:
        values = self.features.parties
        if values is None:
            return None
        find = None
        name = self.folder.folder_name
        what = wording.text("heartbeat.occurrences", name=name)
        with log.by_product(what, __name__, log_as=f"occurrences of {name}"):
            find = parties_occurrences.find(
                [
                    (line, None if line.series else _beginning(was_read.results.get(line.rel_path)))
                    for line in was_read.files
                ],
                values=values,
            )
        return find

    def document_index(self, case: manifest.Manifest) -> None:
        """With the keywords from the store, and the facts if a section of the project page shows
        them."""
        name = self.folder.folder_name
        what = wording.text("heartbeat.document_index", name=name)
        with log.by_product(what, __name__, log_as=f"document index of {name}"):
            with_facts = page_shape.shape(self.round).snippet("facts")
            # Only the own case: the store of the whole company is large
            own = {line.checksum for line in case.files}
            dossier_publish.document_index_write(
                self.round,
                self.dossier,
                case,
                keywords=ai_cache.keywords_load(self.book, own),
                facts=ai_cache.facts_load(self.book, own) if with_facts else {},
            )

    def sidecar(self, was_read: _ReadResult) -> None:
        values = self.features.sidecar
        if values is None:
            return
        name = self.folder.folder_name
        what = wording.text("heartbeat.sidecar", name=name)
        with log.by_product(what, __name__, log_as=f"list of logs and images of {name}"):
            text = side_sheets.sidecar(
                files=was_read.files,
                gives_it=os.path.isfile(files.long(self.dossier / values.file_name)),
                number=self.name.number,
                name=self.name.name,
                case_path=Path(self.folder.path),
                state=self.was_read_around,
                log_words=self.round.value("read.protocol_folder"),
                image_names=self.round.value("read.image_folder"),
                title=values.title or wording.text("side_sheets.sidecar.title"),
                name_logs=values.name_logs or wording.text("side_sheets.sidecar.name_logs"),
                name_images=values.name_images or wording.text("side_sheets.sidecar.name_images"),
                group_folder=values.group_folder,
                identifier_pattern=values.identifier_pattern,
                name_identifier=values.name_identifier
                or wording.text("side_sheets.sidecar.name_identifier"),
                tag=self.round.value("company.tag"),
            )
            if text is not None:
                dossier_sheets.write(self.dossier, values.file_name, text)

    # --- Inventory, state, page ---

    def publish(self, was_read: _ReadResult) -> None:
        inventory = side_sheets.inventory(
            files=was_read.files,
            series_list=was_read.series_list.series_list,
            not_readable=was_read.not_readable,
            number=self.name.number or self.name.name,
            loose=was_read.loose,
        )
        lists = [self.features.sidecar.file_name] if self.features.sidecar else []

        def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change:
            return dossier_parts.Change(
                state={
                    "type": self.folder.type,
                    "num": self.name.number,
                    "name": self.name.name,
                    "folder_path": os.fspath(self.folder.path),
                    "count_documents": document_rule.count_documents(
                        was_read.files, was_read.loose
                    ),
                    "still_not_incorporated": self._still_not_incorporated(parts.state, was_read),
                },
                texts={dossier_parts.INVENTORY: inventory},
            )

        dossier_publish.change(
            self.dossier,
            calculate,
            dossier_id=self.dossier_id,
            values=dossier_publish.values(self.round, lists=lists),
        )

    def _still_not_incorporated(
        self, state_: Mapping[str, object] | None, was_read: _ReadResult
    ) -> str | None:
        """Day of the newest core document that is not in the basis — only for a
        filled dossier; an unfilled one is filled completely by the initial fill anyway."""
        if not dossier_parts.is_filled(state_):
            return None
        return document_rule.newest_open(
            was_read.files, self.round.value("read.core_documents"), state_["base"]
        )

    # --- Manifest ---

    def manifest_build(
        self, was_read: _ReadResult, occurrences: manifest.Occurrences | None
    ) -> manifest.Manifest:
        phases = self.round.value("read.phases")
        candidates = {_series_rel_path(s) for s in was_read.series_list.series_list} | {
            a.rel_path or manifest.STEM_FOLDER for a in was_read.series_list.reject
        }
        return manifest.Manifest(
            header=manifest.Header(
                dossier_id=self.dossier_id,
                dossier=self.assignment.dossier_name,
                type=self.folder.type,
                number=self.name.number,
                folder_name=self.folder.folder_name,
                folder_path=Path(self.folder.path),
                folder_time=self.items.folder_time,
                was_read=self.was_read_around,
                rating=change.rating(self.round.value),
            ),
            folder=tuple(
                manifest.Folder(
                    rel_path=rel_path,
                    phase_hint=document_rule.phase(rel_path, phases),
                    bulk_data_candidate=rel_path in candidates,
                )
                for rel_path in self.items.folder
            ),
            files=was_read.files,
            without_result=was_read.without_result,
            series_list=tuple(_manifest_series(s) for s in was_read.series_list.series_list),
            series_reject=tuple(
                manifest.SeriesReject(
                    rel_path=a.rel_path or manifest.STEM_FOLDER,
                    pattern=a.pattern,
                    similar=a.similar,
                )
                for a in was_read.series_list.reject
            ),
            duplicates=tuple(
                manifest.Duplicate(checksum=d.checksum, rel_paths=d.rel_paths)
                for d in change.duplicates(was_read.files)
            ),
            occurrences=occurrences,
        )


# --- Helpers ------------------------------------------------------------------------------------


@_fixed
class _Location:
    """Where a file lies: path in the case (archive member: `<archive> › <path>`), name, date,
    size."""

    rel_path: str
    name: str
    date: datetime
    size: int


def _line(
    location: _Location, total: str, phases: Iterable[Mapping[str, object]], *, series: str | None
) -> domain.ManifestEntry:
    """A file whose text was not read: type from the extension, without text source."""
    extension = _extension(location.name)
    return domain.ManifestEntry(
        rel_path=location.rel_path,
        name=location.name,
        extension=extension,
        date=location.date,
        size=location.size,
        checksum=total,
        kind=extension or WITHOUT_EXTENSION,
        phase_hint=document_rule.phase(location.rel_path, phases),
        series=series,
    )


def _manifest_series(series: series_rule.Series) -> manifest.Series:
    return manifest.Series(
        rel_path=_series_rel_path(series),
        count=series.count,
        period=manifest.Period(from_=series.period.from_, until=series.period.until),
        pattern=series.pattern,
        extension=series.extension,
        example=series.example,
        sample=series.sample,
        similar=series.similar,
        without_text=series.without_text,
        remark=wording.text(series.remark) if series.remark else None,
        via_term=series.via_term,
    )


def _series_rel_path(series: series_rule.Series | None) -> str | None:
    if series is None:
        return None
    return series.rel_path or manifest.STEM_FOLDER


def _without_result(
    result: read_pipeline.Result, reason: str, results: Mapping[str, read_pipeline.Result]
) -> manifest.WithoutResult:
    """The entry under "without result". An archive member appears under the path of its archive,
    so that the manifest names only paths of the file store there."""
    was_read = isinstance(result, read_pipeline.WasRead)
    if result.archive is None:
        return manifest.WithoutResult(
            rel_path=result.rel_path, reason=reason, checksum=result.checksum, was_read=was_read
        )
    outer = document_rule.outer(result.archive)
    container = results.get(outer)
    return manifest.WithoutResult(
        rel_path=outer,
        reason=f"{result.rel_path}: {reason}",
        checksum=container and container.checksum,
        was_read=was_read,
    )


def _beginning(result: read_pipeline.Result | None) -> str | None:
    return result.entry.text if isinstance(result, read_pipeline.WasRead) else None


def _extension(name: str) -> str:
    stem, point, extension = name.rpartition(".")
    return extension.lower() if point and stem else ""
