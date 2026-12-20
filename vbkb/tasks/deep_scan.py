"""Deep scan: read an ingested case completely and write the analyses into the dossier.

The deep scan does not determine the dossier itself: it gets the assignment of the case and
reads only its manifest (`manifest.read`, never the stock). If the manifest is missing (the
case was never ingested or ingesting aborted), the folder is skipped — a deep scan alone
creates no manifest, otherwise the sweep would take the case for read.

A pass runs in an attempt of the type `depth_case` at the state of the case; if the case has
failed twice at this state, it is not touched. The files with a deep scan extension are read
(`features.deep_scan.extensions`, only those for which there is a reader), per file like
this:

1. Analysis with the same checksum and text in the text cache (depth "full"): nothing to do.
2. If ingesting gave up the content (tally rule type `read`) or it is in the manifest under
   "without result": placeholder, without opening the file.
3. Otherwise through the read pipeline with depth "full" (text cache, tally rule type `depth`,
   suspects individually): text that was read becomes the analysis; whatever was not read
   becomes a placeholder — final after two unsuccessful attempts or on an error at the file,
   provisional ("currently not readable") on environment or first timeout.

After that the pass cleans up the analyses whose original is missing and sets `deep_scan_state`
in the state of the dossier to its beginning (only for a dossier with a state; page through the
gate `dossier_publish`). Whether the feature is on and when scanning happens is decided by the
caller. If it passes a halt check, the pass asks it before the first document and before each
piece of as many documents as workers read; if it names a reason, the pass ends with `Halted`:
the finished analyses stay, no cleaning up, no state, and the attempt does not count
(environment). The next pass skips the finished documents. Keywords arise only with the AI.
"""

import dataclasses
from collections.abc import Callable
from datetime import datetime
from pathlib import Path, PurePath

from vbkb import domain
from vbkb.base import clock, log
from vbkb.config import settings
from vbkb.render import side_sheets, wording
from vbkb.rules import tally_rule
from vbkb.storage import (
    analyses,
    dossier_parts,
    dossier_sheets,
    file_store,
    ledger,
    manifest,
    text_cache,
)
from vbkb.tasks import (
    attempt,
    case_read,
    clean_up,
    dossier_assignment,
    dossier_publish,
    read_pipeline,
)

WITHOUT_MANIFEST = "no manifest — the case has not been ingested yet"

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)
_ENVIRONMENT = "environment"  # Reason for a provisional placeholder (`analyses.REASONS`)
_TALLY = frozenset({domain.Result.ERROR, domain.Result.TIMEOUT})

Halt = Callable[[], str | None]


class Halted(domain.Environment):
    """The halt check ended the pass before a document; `reason` is its reason."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"halted: {reason}")
        self.reason = reason


@_fixed
class Result:
    """What happened to the case.

    `scanned`: a whole pass ran. Otherwise `reason` (manifest missing) or `abandon` (the tally of
    the case at this state). `documents`: all files with a deep scan extension that are done
    afterwards (newly read, already current or with a placeholder). `written`, `placeholder`
    and `cleaned_up` name the paths of the files whose analysis was newly created, rewritten
    by a placeholder or deleted.
    """

    assignment: dossier_assignment.Assignment
    scanned: bool
    begin: datetime | None = None
    documents: int = 0
    written: tuple[str, ...] = ()
    placeholder: tuple[str, ...] = ()
    cleaned_up: tuple[str, ...] = ()
    reason: str | None = None
    abandon: tally_rule.Tally | None = None


def scan(
    assignment: dossier_assignment.Assignment,
    *,
    round_: settings.Settings,
    book: ledger.Ledger,
    run: str,
    halt: Halt | None = None,
) -> Result:
    """Scans the case deeply; errors go out unchanged after the entry in the ledger.

    The assignment must name a dossier or a free folder (dossier ID and folder in the
    memory), otherwise `ValueError`. `halt` (without: never stop) is asked before the documents;
    a reason ends the pass with `Halted`.
    """
    if assignment.dossier_id is None or assignment.dossier is None:
        raise ValueError(
            f"Folder without dossier, not scannable: {assignment.folder.folder_name!r}"
        )
    dossier_id = assignment.dossier_id
    old_ones = manifest.read(round_.start.work_dir, dossier_id)
    if old_ones is None:
        _log.info("Deep scan %s: %s — skipped.", assignment.folder.folder_name, WITHOUT_MANIFEST)
        return Result(assignment=assignment, scanned=False, reason=WITHOUT_MANIFEST)
    items = case_read.list_files(assignment.folder, round_=round_)
    unit = domain.AttemptCase(
        folder_name=assignment.folder.folder_name, state=case_read.state(items)
    )
    kind = domain.AttemptType.DEPTH_CASE
    tally = attempt.tally(book, kind=kind, dossier_id=dossier_id, unit=unit, run=run)
    if tally.abandon:
        _log.info(
            "Deep scan %s: given up at this state — left untouched.",
            assignment.folder.folder_name,
        )
        return Result(assignment=assignment, scanned=False, abandon=tally)
    with attempt.attempt(book, kind=kind, dossier_id=dossier_id, run=run, unit=unit):
        return _Cycle(assignment, old_ones, items, round_, book, run, halt).execute()


# --- One pass ---------------------------------------------------------------------------------


@_fixed
class _Placeholder:
    """Why a file gets no text; `provisional` means: the next pass tries again."""

    reason: str
    provisional: bool = False


class _Cycle:
    def __init__(
        self,
        assignment: dossier_assignment.Assignment,
        old_ones: manifest.Manifest,
        items: file_store.FileList,
        round_: settings.Settings,
        book: ledger.Ledger,
        run: str,
        halt: Halt | None = None,
    ) -> None:
        self.halt = halt
        self.assignment = assignment
        self.old_ones = old_ones
        self.items = items
        self.round = round_
        self.book = book
        self.run = run
        self.dossier_id = str(assignment.dossier_id)
        self.dossier = Path(str(assignment.dossier))
        self.dossier_name = assignment.dossier_name or Path(assignment.folder.folder_name).name
        self.begin = clock.now().replace(microsecond=0)
        self.work_dir = round_.start.work_dir
        self.written: list[str] = []
        self.placeholder: list[str] = []
        self.done = 0

    def execute(self) -> Result:
        self.stop()
        files = self.files()
        totals = read_pipeline.check_totals(
            Path(self.assignment.folder.path),
            files,
            known=manifest.known_check_totals(self.old_ones),
            values=self.round,
            depth=text_cache.FULL,
        )
        too_read = []
        for file in files:
            total = totals[file.rel_path]
            if isinstance(total, read_pipeline.Without):
                _log.warning("Deep scan: %s — %s", file.rel_path, total.warning)
            elif not self.already_done(file.rel_path, total):
                too_read.append(
                    read_pipeline.Job(rel_path=file.rel_path, path=self.path(file), checksum=total)
                )
        self.subfolder([job.rel_path for job in too_read])
        too_read = self.from_ingest_decide(too_read)
        for piece in self.pieces(too_read):
            self.stop()
            results = read_pipeline.read(
                piece,
                book=self.book,
                dossier_id=self.dossier_id,
                run=self.run,
                values=self.round,
                depth=text_cache.FULL,
            )
            for job in piece:
                self.classify(job, results[job.rel_path])
        cleaned_up = clean_up.analysis_clean_up(
            self.round, folder=self.assignment.folder, dossier=self.dossier
        )
        self.state_set()
        return Result(
            assignment=self.assignment,
            scanned=True,
            begin=self.begin,
            documents=self.done,
            written=tuple(self.written),
            placeholder=tuple(self.placeholder),
            cleaned_up=cleaned_up,
        )

    # --- Halt ---

    def stop(self) -> None:
        """Asks the halt check; a reason ends the pass."""
        if self.halt is None:
            return
        reason = self.halt()
        if reason:
            _log.info("Deep scan %s: halted (%s).", self.assignment.folder.folder_name, reason)
            raise Halted(reason)

    def pieces(self, jobs: list[read_pipeline.Job]) -> list[list[read_pipeline.Job]]:
        """Without a halt check everything in one piece, otherwise as many at a time as workers
        read."""
        if not jobs:
            return []
        if self.halt is None:
            return [jobs]
        size = self.round.worker_depth()
        return [jobs[i : i + size] for i in range(0, len(jobs), size)]

    # --- Which files ---

    def files(self) -> list[file_store.File]:
        return read_pipeline.depth_readable(
            self.items.files, self.round.value("features.deep_scan.extensions")
        )

    def path(self, file: file_store.File) -> Path:
        return Path(self.assignment.folder.path) / file.rel_path

    def already_done(self, rel_path: str, total: str) -> bool:
        """Analysis with this checksum (no placeholder) and the text in the text cache."""
        header = analyses.header_read(self.dossier, rel_path)
        current = (
            bool(header)
            and header.get("source_hash") == total
            and "reason" not in header
            and text_cache.present(self.work_dir, text_cache.FULL, total)
        )
        if current:
            self.done += 1
        return current

    def subfolder(self, rel_paths: list[str]) -> None:
        """The subfolder of the dossier for every analysis that can arise (only what is missing)."""
        folder = {rel_path.rpartition("/")[0] for rel_path in rel_paths}
        dossier_sheets.subfolder_create(
            self.dossier, sorted(o for o in folder if o), wording.text("human_task.placeholder")
        )

    # --- Take over from ingesting ---

    def from_ingest_decide(self, jobs: list[read_pipeline.Job]) -> list[read_pipeline.Job]:
        """Writes the placeholders for files that ingesting could not read; returns the
        others."""
        if not jobs:
            return []
        tallies = attempt.tallies(
            self.book,
            kind=domain.AttemptType.READ,
            dossier_id=self.dossier_id,
            units=[domain.AttemptFile(rel_path=a.rel_path, checksum=a.checksum) for a in jobs],
            run=self.run,
        )
        without_result = {o.rel_path for o in self.old_ones.without_result}
        remaining = []
        for job in jobs:
            tally = tallies[domain.AttemptFile(rel_path=job.rel_path, checksum=job.checksum)]
            if tally.abandon:
                kind = tally.failures[-1].type
                self.placeholder_write(job, _Placeholder(reason=kind.value))
            elif job.rel_path in without_result and not text_cache.present(
                self.work_dir, text_cache.FULL, job.checksum
            ):
                provisional = _Placeholder(reason=_ENVIRONMENT, provisional=True)
                self.placeholder_write(job, provisional)
            else:
                remaining.append(job)
        return remaining

    # --- Results ---

    def classify(self, job: read_pipeline.Job, result: read_pipeline.Result) -> None:
        if isinstance(result, read_pipeline.WasRead):
            entry = result.entry
            analyses.write(
                self.dossier,
                **self.labels(job.rel_path),
                full_text_heading=wording.text("deep_scan.full_text"),
                rel_path=job.rel_path,
                kind=entry.kind,
                text_source=entry.text_source,
                truncated=entry.truncated,
                scanned_at=self.begin,
                source_hash=job.checksum,
                full_text=entry.text,
                warning=entry.warning,
                case_page=self.assignment.dossier_name is not None,
            )
            self.written.append(job.rel_path)
            self.done += 1
            return
        if result.abandon is not None:
            placeholder = _Placeholder(reason=result.abandon.value)
        elif result.error_type is domain.Result.ERROR:
            placeholder = _Placeholder(reason=tally_rule.FailType.ERROR.value)
        elif result.error_type is domain.Result.TIMEOUT:
            placeholder = _Placeholder(reason=tally_rule.FailType.TIMEOUT.value, provisional=True)
        else:
            placeholder = _Placeholder(reason=_ENVIRONMENT, provisional=True)
        if result.error_type in _TALLY:
            # This attempt may have been the second unsuccessful one: then the file is now
            # given up and the placeholder final.
            tally = attempt.tally(
                self.book,
                kind=domain.AttemptType.DEPTH,
                dossier_id=self.dossier_id,
                unit=domain.AttemptFile(rel_path=job.rel_path, checksum=job.checksum),
                run=self.run,
            )
            if tally.abandon:
                placeholder = _Placeholder(reason=tally.failures[-1].type.value)
        self.placeholder_write(job, placeholder)

    def placeholder_write(self, job: read_pipeline.Job, placeholder: _Placeholder) -> None:
        written = analyses.placeholder_write(
            self.dossier,
            **self.labels(job.rel_path),
            rel_path=job.rel_path,
            kind=text_cache.NONE_READ_RESULT_KIND,
            scanned_at=self.begin,
            source_hash=job.checksum,
            reason=placeholder.reason,
            sentence=self.sentence(placeholder),
            case_page=self.assignment.dossier_name is not None,
        )
        if written:
            self.placeholder.append(job.rel_path)
        self.done += 1

    def labels(self, rel_path: str) -> dict[str, str]:
        """Title and source line of the sheet in the configured language."""
        name = PurePath(rel_path.replace("\\", "/")).name
        return {
            "title": wording.text("deep_scan.title", name=name, dossier=self.dossier_name),
            "source_label": wording.text("deep_scan.source", rel_path=rel_path),
        }

    def sentence(self, placeholder: _Placeholder) -> str:
        """The text of a placeholder; reason and hint as in the block "Not readable"."""
        if placeholder.provisional:
            return wording.text("deep_scan.just_not_readable")
        kind = tally_rule.FailType(placeholder.reason)
        reason = side_sheets.not_readable_text(kind)
        sentence = wording.text("deep_scan.not_readable_sentence", reason=reason)
        if kind is tally_rule.FailType.CRASHED:
            hint = wording.text("side_sheets.new_save")
        else:
            number = self.old_ones.header.number or self.assignment.folder.folder_name
            hint = wording.text("deep_scan.once_more_hint", number=number)
        return f"{sentence}\n\n{hint}"

    # --- State ---

    def state_set(self) -> None:
        """`deep_scan_state` = beginning of this pass, only in a dossier with a state; other parts
        of the dossier stay as they are."""
        if self.assignment.dossier_name is None or dossier_parts.state_read(self.dossier) is None:
            return
        begin = clock.time_fact(self.begin)

        def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change | None:
            if parts.state is None:
                return None
            return dossier_parts.Change(state={"deep_scan_state": begin})

        dossier_publish.change(
            self.dossier,
            calculate,
            dossier_id=self.dossier_id,
            values=dossier_publish.values(
                self.round, lists=[self.round.value("features.sidecar.file_name")]
            ),
        )
