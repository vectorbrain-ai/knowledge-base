"""Ingest as a run: lock, start check, find cases, read; start and end in the system log.

Three runs take the same path: sweep and poll (by hand or in the service) and the run by hand for
exactly one case.

**Sweep and poll** (`sweep`, `poll` by hand; `traverse` with the already checked round of the
service):

1. Take the ingest lock without waiting; if another holds it: skipped, nothing done.
2. Run start with run type and process into the system log.
3. Only in the sweep: clean-up (locked, excluded, vanished units). The poll never cleans up.
4. Candidates: all cases and units of the volumes, without collection folders before
   `starting_at_year` and without unknown cases under `only_known` (known: a manifest or the
   key of a dossier names path or number); a second unit of the same name is skipped. The
   poll takes of these only what has no manifest, whose folder time has changed or whose
   newest file according to the manifest is at most `times.active_days` old; dormant ones are
   not listed.
5. Assign (once for all), list, due-ness from the manifest — a file without a result makes the
   case due only in the sweep. With `all` every one is read. For an unchanged case the sweep only
   brings the folder identifier in the key up to date.
6. In the sweep the folder directory: the reading after it can take days.
7. Read: first the cases whose folder changed, then the rest, in both the youngest first (its
   newest file or the folder itself, whichever is younger). If a case fails, the next one goes on.
   Web output follows for the cases read, at the end and while reading at most every
   `OVERVIEW_S`. A sweep that got through all cases does the quote search before the last one.
   Without work only the page of the customization follows (`_Customization.md`, written only if
   it changed). These and the folder directory are byproducts, their failure does not cost the
   run.
8. Run end into the system log: without text if the run went through; otherwise with the reason.

Before every listing and every case the run asks the passed `stop`. If it says yes, the run ends
there, never inside a case (`INTERRUPTED`): what was read gets its byproducts, the rest stays due,
and the end carries a text, so a sweep does not count as complete.

A run writes no heartbeat and starts no daemons; the tick does that, in the service beside the run
in a thread of its own. Both write the overview, one at a time (`web_output.LOCK`).

**Run by hand for exactly one case** (`vbkb run --case <no>`):

1. Read the config (the three locations, then the round) and check the locations (start check).
   If that fails, nothing is read and nothing is written to the ledger.
2. Take the ingest lock without waiting. If another holds it, the run is skipped:
   no "once more", no attempt, no entry.
3. Run start into the system log, then find the case on the file store: number, folder name or
   dossier ID; locked and excluded folders do not exist, `starting_at_year` and `only_known`
   do not apply (they only mean "not by themselves"). Ambiguous or unknown: nothing read.
4. Assign, list, "once more" by hand, read — always, even if unchanged.
5. Run end into the system log, with the reason if nothing was read.

Only here is `RunImpossible` caught: the run reports it as a result and ends. An error when
reading comes back with a full traceback. An abort (Ctrl+C, crash) goes through; the run
then stays open in the system log. The lock and the wake state of the machine are always released.
"""

import contextlib
import dataclasses
import enum
import secrets
import traceback
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, module_directory, settings
from vbkb.render import wording
from vbkb.rules import change, name_rule, time_rule
from vbkb.storage import dossier_key, file_store, ledger, manifest
from vbkb.tasks import (
    case_read,
    clean_up,
    document_errors,
    dossier_assignment,
    folder_directory,
    quote_search,
    start_check,
    web_output,
)

RUN_TYPE_CASE = "case"
RUN_TYPE_POLL = "poll"
FROM_HAND = "von Hand"
RUNNING = "running"
INGEST_LOCK = "ingest.lock"
# Name of the web output in the log line of a failed byproduct (fixed English).
WEB_OUTPUT = "web output"
# While reading, the web output runs at most this often (a first run takes days).
OVERVIEW_S = 3600

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Outcome(enum.StrEnum):
    """How a run ended."""

    WAS_READ = "was_read"
    FINISHED = "finished"  # sweep or poll went through, even without work
    INTERRUPTED = "interrupted"  # sweep or poll ended early for a request; no error
    OCCUPIED = "occupied"  # another ingest holds the lock; nothing done
    UNKNOWN = "unknown"  # no case for this input
    AMBIGUOUS = "ambiguous"  # several folders for this input
    OVERLOOKED = "overlooked"  # the folder could not be assigned to a dossier in this run
    FAILED = "failed"  # error or environment while listing or reading
    IMPOSSIBLE = "impossible"  # config, locations or start check: the run cannot go


@_fixed
class Result:
    """What the run did: outcome and sentence for humans; `run` is the run identifier (empty if
    it never began), `hit` the folder names for ambiguous input, `dossier` the folder in
    memory, `error` the full error with traceback."""

    outcome: Outcome
    notice: str
    run: str | None = None
    hit: tuple[str, ...] = ()
    dossier: Path | None = None
    error: str | None = None


@_fixed
class Iteration:
    """What a sweep or poll did. `was_read` names the cases read as "<type>
    <folder name>"; `failed` those whose reading failed or that are given up at their state,
    `overlooked` those that could not be assigned or listed — both with reason
    ("<type> <folder name>: <reason>"). `error` is the full error if the run itself failed."""

    outcome: Outcome
    notice: str
    run_type: str
    run: str | None = None
    was_read: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    overlooked: tuple[str, ...] = ()
    error: str | None = None


@_fixed
class _Candidate:
    """A folder of the file store that is a case or unit, with the entry for the assignment,
    its folder time and the collection folder under which it lies."""

    case: domain.Case
    folder: dossier_assignment.Folder
    time: datetime
    collect: name_rule.CollectionFolder | None = None


def lock_file(work_dir: Path) -> Path:
    """The ingest lock: only one run at a time."""
    return Path(work_dir) / RUNNING / INGEST_LOCK


def run_identifier(run_type: str) -> str:
    """`<run type>-<YYYYMMDD>T<HHMMSS>-<6 hex>`."""
    return f"{run_type}-{clock.now():%Y%m%dT%H%M%S}-{secrets.token_hex(3)}"


# --- Run by hand for one case -------------------------------------------------------------------


def case(config: Path, search: str, *, features: case_read.Features | None = None) -> Result:
    """Reads exactly the case for `search` (number, folder name or dossier ID), always and with
    "once more" by hand. `features` empty means: the features of the config
    (`case_read.from_round`)."""
    try:
        start = settings.start(config)
        round_ = module_directory.for_round(start)
        location = locations.compose(round_)
        start_check.require(location)
    except domain.RunImpossible as error:
        notice = impossible_text(error)
        _log.error("Manual run not possible: %s", _impossible_line(error))
        return Result(outcome=Outcome.IMPOSSIBLE, notice=notice)
    file = lock_file(start.work_dir)
    lock = locks.take(file)
    if lock is None:
        notice = wording.text("run.case.occupied", occupied=_occupied(file))
        _log.warning("Manual run skipped: another read holds the lock (%s).", file)
        return Result(outcome=Outcome.OCCUPIED, notice=notice)
    try:
        with processes.awake_held():
            return _locked(round_, location, search, features)
    finally:
        locks.release(lock)


def _locked(
    round_: settings.Settings,
    location: locations.Locations,
    search: str,
    features: case_read.Features | None,
) -> Result:
    """The run under the lock, between start and end in the system log."""
    book = ledger.open_ledger(round_.start.log_folder)
    identifier = run_identifier(RUN_TYPE_CASE)
    _event(book, domain.Event.RUN_BEGIN, identifier)
    _log.info("Run %s: --case %s", identifier, search)
    try:
        result = _one(round_, location, book, identifier, search, features)
    except domain.RunImpossible as error:
        result = Result(outcome=Outcome.IMPOSSIBLE, notice=impossible_text(error), run=identifier)
    except Exception as error:
        result = Result(
            outcome=Outcome.FAILED,
            notice=wording.text("run.case.not_read", reason=log.error_text(error)),
            run=identifier,
            error="".join(traceback.format_exception(error)),
        )
    was_read = result.outcome is Outcome.WAS_READ
    _event(book, domain.Event.RUN_FINISH, identifier, None if was_read else result.notice)
    if was_read:
        _log.info("Run %s finished: %s", identifier, result.outcome.value)
    else:
        _log.error("Run %s finished: %s", identifier, _outcome_line(result.outcome, result.error))
    return result


def _one(
    round_: settings.Settings,
    location: locations.Locations,
    book: ledger.Ledger,
    identifier: str,
    search: str,
    features: case_read.Features | None,
) -> Result:
    hit = find(round_, location, search)
    if not hit:
        return Result(
            outcome=Outcome.UNKNOWN,
            notice=wording.text("run.case.unknown", search=search),
            run=identifier,
        )
    if len(hit) > 1:
        names = tuple(k.case.folder_name for k in hit)
        return Result(
            outcome=Outcome.AMBIGUOUS,
            notice=wording.text("run.case.ambiguous", search=search, names=", ".join(names)),
            run=identifier,
            hit=names,
        )
    folder = hit[0].folder
    named = f"{folder.type} {folder.folder_name}"
    (assignment,) = dossier_assignment.assign([folder], round_=round_, book=book)
    if assignment.dossier_id is None or assignment.dossier is None:
        return Result(
            outcome=Outcome.OVERLOOKED,
            notice=wording.text("run.case.not_assigned", named=named, reason=assignment.reason),
            run=identifier,
        )
    again = read_again(
        assignment, round_=round_, book=book, run=identifier, who=FROM_HAND, features=features
    )
    if isinstance(again, Exception):
        environment = isinstance(again, domain.Environment)
        key = "run.case.read_error" if environment else "run.case.failed"
        reason = log.error_text(again)
        if environment:  # without `error`, the line at the end of the run has no reason
            _log.error("Run %s: not read (%s)", identifier, reason)
        return Result(
            outcome=Outcome.FAILED,
            notice=wording.text(key, named=named, reason=reason),
            run=identifier,
            dossier=assignment.dossier,
            error=None if environment else "".join(traceback.format_exception(again)),
        )
    if not again.was_read:
        return Result(
            outcome=Outcome.FAILED,
            notice=wording.text("run.case.twice_failed", named=named),
            run=identifier,
            dossier=assignment.dossier,
        )
    return Result(
        outcome=Outcome.WAS_READ,
        notice=wording.text("run.case.was_read", named=named, dossier=assignment.dossier),
        run=identifier,
        dossier=assignment.dossier,
    )


def read_again(
    assignment: dossier_assignment.Assignment,
    *,
    round_: settings.Settings,
    book: ledger.Ledger,
    run: str,
    who: str,
    request: str | None = None,
    once_more: bool = True,
    features: case_read.Features | None = None,
) -> case_read.Result | Exception:
    """Reads an assigned case now, even if unchanged: list, "once more" by `who` (with
    `once_more`; for a request with its file name), read. If listing fails, nothing is entered.
    Files with failed pages are read again. An error that prevented the reading is returned, not
    raised. The caller holds the ingest lock."""
    try:
        items = case_read.list_files(assignment.folder, round_=round_)
    except Exception as error:
        return error
    if once_more:
        ledger.once_more_enter(
            book, dossier_id=str(assignment.dossier_id), who=who, request=request
        )
        errors_clear(round_, assignment)
    try:
        return case_read.read(
            assignment, items, round_=round_, book=book, run=run, features=features, again=True
        )
    except Exception as error:
        return error


def errors_clear(round_: settings.Settings, assignment: dossier_assignment.Assignment) -> None:
    """After a "once more" line the documents count anew: their line in the dossier goes. If that
    fails, the reading goes on; the AI round makes up for it."""
    if assignment.dossier is None:
        return
    try:
        document_errors.clear(round_, assignment.dossier, dossier_id=str(assignment.dossier_id))
    except (OSError, domain.Environment, domain.UnitError) as error:
        _log.warning("errors.md not removed (%s)", log.error_text(error))


def _event(
    book: ledger.Ledger,
    event: domain.Event,
    identifier: str,
    text: str | None = None,
    *,
    process: domain.Process = domain.Process.HAND,
    run_type: str = RUN_TYPE_CASE,
) -> None:
    ledger.event_enter(
        book, process=process, event=event, run=identifier, run_type=run_type, text=text
    )


def impossible_text(error: domain.RunImpossible) -> str:
    """The sentence for humans for an impossible run; a failed start check comes from the
    catalog (`run.start_check_failed`), not as the text of the exception."""
    if isinstance(error, start_check.Failed):
        return wording.text("run.start_check_failed", lines="\n".join(error.lines))
    return str(error) or type(error).__name__


def _impossible_line(error: domain.RunImpossible) -> str:
    """The reason for the log line (English, fixed), not the display text: for the start check
    only the number of its error lines (the lines are display)."""
    if isinstance(error, start_check.Failed):
        return f"start check failed ({_findings(len(error.lines))})"
    return str(error) or type(error).__name__


def _findings(count: int) -> str:
    """The number of error lines of a start check for the log, in singular or plural."""
    return f"{count} finding" if count == 1 else f"{count} findings"


def _outcome_line(outcome: Outcome, error: str | None) -> str:
    """The outcome for the log line (English, fixed): outcome, on error the last line."""
    lines = [line for line in (error or "").splitlines() if line.strip()]
    return f"{outcome.value} ({lines[-1]})" if lines else outcome.value


def _occupied(file: Path) -> str:
    holder = locks.holder(file)
    if holder:
        return wording.text("run.occupied_by", holder=holder)
    return wording.text("run.occupied")


# --- Sweep and poll -----------------------------------------------------------------------------


def sweep(
    config: Path,
    *,
    all_: bool = False,
    one: bool = False,
    features: case_read.Features | None = None,
) -> Iteration:
    """Sweep by hand (`vbkb run`): all cases, with clean-up and folder directory. `all_`
    also reads unchanged ones, `one` only the next pending one."""
    return _from_hand(config, time_rule.RUN_TYPE_SWEEP, all_=all_, one=one, features=features)


def poll(
    config: Path, *, one: bool = False, features: case_read.Features | None = None
) -> Iteration:
    """Poll by hand (`vbkb run --poll`): active, new and changed cases."""
    return _from_hand(config, RUN_TYPE_POLL, one=one, features=features)


def _from_hand(config: Path, run_type: str, **more: Any) -> Iteration:
    try:
        round_ = module_directory.for_round(settings.start(config))
        start_check.require(locations.compose(round_))
    except domain.RunImpossible as error:
        notice = impossible_text(error)
        _log.error("Manual run not possible: %s", _impossible_line(error))
        return Iteration(outcome=Outcome.IMPOSSIBLE, notice=notice, run_type=run_type)
    return traverse(round_, run_type=run_type, process=domain.Process.HAND, **more)


def traverse(
    round_: settings.Settings,
    *,
    run_type: str,
    process: domain.Process,
    all_: bool = False,
    one: bool = False,
    stop: Callable[[], bool] | None = None,
    features: case_read.Features | None = None,
) -> Iteration:
    """A sweep (`time_rule.RUN_TYPE_SWEEP`) or poll (`RUN_TYPE_POLL`) with a round whose start check
    has already passed. `stop` says whether the run is to end before the next listing or case;
    `process` goes into the system log."""
    if run_type not in (time_rule.RUN_TYPE_SWEEP, RUN_TYPE_POLL):
        raise ValueError(f"not a run type for sweep or poll: {run_type!r}")
    file = lock_file(round_.start.work_dir)
    lock = locks.take(file)
    if lock is None:
        notice = wording.text("run.skipped", reason=_occupied(file))
        _log.warning("Run %s skipped: another read holds the lock (%s).", run_type, file)
        return Iteration(outcome=Outcome.OCCUPIED, notice=notice, run_type=run_type)
    try:
        walk = _Cycle(
            round=round_,
            run_type=run_type,
            process=process,
            all=all_,
            one=one,
            stop=stop,
            features=features,
        )
        return walk.locked()
    finally:
        locks.release(lock)


class _Interrupted(Exception):
    """`stop` said yes: the run ends before the next listing or case."""


@dataclasses.dataclass
class _Cycle:
    """A sweep or poll under the lock; collects what happened to the cases."""

    round: settings.Settings
    run_type: str
    process: domain.Process
    all: bool
    one: bool
    stop: Callable[[], bool] | None
    features: case_read.Features | None
    was_read: list[dossier_assignment.Assignment] = dataclasses.field(default_factory=list)
    # Dossier IDs still without web output: read, or linked by the quote search
    unpublished: list[str] = dataclasses.field(default_factory=list)
    failed: list[str] = dataclasses.field(default_factory=list)
    overlooked: list[str] = dataclasses.field(default_factory=list)
    # A volume was gone after listing, or a case failed and is not given up: the stock has gaps
    unreadable: bool = False
    cleaned_up: bool = False

    @property
    def is_sweep(self) -> bool:
        return self.run_type == time_rule.RUN_TYPE_SWEEP

    def locked(self) -> Iteration:
        """Between start and end in the system log."""
        book = ledger.open_ledger(self.round.start.log_folder)
        identifier = run_identifier(self.run_type)
        kind = {"process": self.process, "run_type": self.run_type}
        _event(book, domain.Event.RUN_BEGIN, identifier, **kind)
        _log.info("Run %s: %s", identifier, self.run_type)
        try:
            outcome = self.work(book, identifier)
            result = self.result(outcome, self.notice(outcome), identifier)
        except domain.RunImpossible as error:
            result = self.result(Outcome.IMPOSSIBLE, impossible_text(error), identifier)
        except Exception as error:
            result = self.result(
                Outcome.FAILED,
                wording.text("run.failed", reason=log.error_text(error)),
                identifier,
                "".join(traceback.format_exception(error)),
            )
        text = None if result.outcome is Outcome.FINISHED else result.notice
        _event(book, domain.Event.RUN_FINISH, identifier, text, **kind)
        if result.outcome in (Outcome.FINISHED, Outcome.INTERRUPTED):
            _log.info("Run %s finished: %s", identifier, result.outcome.value)
        else:
            _log.error(
                "Run %s finished: %s", identifier, _outcome_line(result.outcome, result.error)
            )
        return result

    def notice(self, outcome: Outcome) -> str:
        return wording.text(
            f"run.{outcome}",
            what=wording.text(f"run.{self.run_type}"),
            was_read=len(self.was_read),
            failed=len(self.failed),
            overlooked=len(self.overlooked),
        )

    def result(
        self, outcome: Outcome, notice: str, identifier: str, error: str | None = None
    ) -> Iteration:
        return Iteration(
            outcome=outcome,
            notice=notice,
            run_type=self.run_type,
            run=identifier,
            was_read=tuple(_named(z.folder) for z in self.was_read),
            failed=tuple(self.failed),
            overlooked=tuple(self.overlooked),
            error=error,
        )

    # --- Flow ---

    def work(self, book: ledger.Ledger, identifier: str) -> Outcome:
        """Clean up (sweep), select, assign, list, read, then the byproducts, also if `stop` ended
        the run early. The machine is kept awake for the whole sweep; in the poll only once due
        cases are found (reading and the byproducts), so that a poll without work does not hold
        it."""
        round_ = self.round
        location = locations.compose(round_)
        with contextlib.ExitStack() as awake:
            if self.is_sweep:
                awake.enter_context(processes.awake_held())
                what = wording.text("heartbeat.clean_up")
                with log.by_product(what, __name__, log_as="clean-up"):
                    cleaned_up = clean_up.in_sweep(round_)
                    self.cleaned_up = cleaned_up != clean_up.Result()
            stock = manifest.stock(round_.start.work_dir)
            candidates, seen = self.selection(location, stock)
            outcome = Outcome.FINISHED
            try:
                due_items = self.due_items(candidates, seen, book)
                if self.is_sweep and not self.one:
                    self.unreadable = bool(start_check.volume_lines(location))
                if self.is_sweep:
                    what = wording.text("heartbeat.folder_directory")
                    with log.by_product(what, __name__, log_as="folder directory"):
                        folder_directory.maintain(round_)
                elif due_items:
                    awake.enter_context(processes.awake_held())
                self.read_all(due_items[:1] if self.one else due_items, book, identifier)
                if self.is_sweep and not self.one:
                    self.link()
            except _Interrupted:
                outcome = Outcome.INTERRUPTED
            self.afterwards(book)
        return outcome

    def read_all(
        self,
        due_items: Sequence[tuple[dossier_assignment.Assignment, file_store.FileList]],
        book: ledger.Ledger,
        identifier: str,
    ) -> None:
        """One case after the other; every `OVERVIEW_S` the byproducts of those read since."""
        last = clock.monotonic()
        for assignment, items in due_items:
            if self.unpublished and clock.monotonic() - last >= OVERVIEW_S:
                self.publish(book)
                last = clock.monotonic()
            self.ask_stop()
            self.read(assignment, items, book, identifier)

    def ask_stop(self) -> None:
        """Before every listing and every case."""
        if self.stop is not None and self.stop():
            raise _Interrupted

    def selection(
        self, location: locations.Locations, stock: Mapping[str, manifest.StockEntry]
    ) -> tuple[list[_Candidate], list[dossier_assignment.Folder]]:
        """The candidates by themselves: without `starting_at_year`, unknown ones under
        `only_known` and duplicate units; in the poll only new, changed and active ones. The
        folders of the others come second."""
        known = _Known(location=location, stock=stock)
        now = clock.now()
        active_days = self.round.value("times.active_days")
        units: set[str] = set()
        choose = []
        seen = []
        for candidate in _candidates(self.round, location):
            case = candidate.case
            if candidate.collect is not None:
                if not candidate.collect.from_itself:
                    continue
                if candidate.collect.only_known and not known(case):
                    continue
            source = location.source(case.type)
            if source is not None and source.dossier_folder is None:
                name = case.folder_name.casefold()
                if name in units:
                    _log.warning("FREE FOLDER DUPLICATE: %s — skipped.", case.folder_name)
                    continue
                units.add(name)
            if self.is_sweep or _in_poll(candidate, stock, now, active_days):
                choose.append(candidate)
            else:
                seen.append(candidate.folder)
        return _order(choose, self.round.value("storage.sources")), seen

    def due_items(
        self,
        candidates: Sequence[_Candidate],
        seen: Sequence[dossier_assignment.Folder],
        book: ledger.Ledger,
    ) -> list[tuple[dossier_assignment.Assignment, file_store.FileList]]:
        """Assign (once for all), list and decide by the manifest; changed folders first, then the
        youngest."""
        if not candidates:
            return []
        assignments = dossier_assignment.assign(
            [k.folder for k in candidates], round_=self.round, book=book, seen=seen
        )
        due = []
        for assignment in assignments:
            named = _named(assignment.folder)
            if assignment.dossier_id is None or assignment.dossier is None:
                reason = wording.text("run.not_assigned", reason=assignment.reason)
                self.overlooked.append(f"{named}: {reason}")
                continue
            self.ask_stop()
            try:
                items = case_read.list_files(assignment.folder, round_=self.round)
            except domain.Environment as error:
                reason = wording.text("run.read_error", reason=log.error_text(error))
                _log.warning("%s: read error (%s) — next run.", named, log.error_text(error))
                self.overlooked.append(f"{named}: {reason}")
                continue
            why = None
            if not self.all:
                why = case_read.due(assignment, items, round_=self.round)
                if why is None and self.is_sweep:
                    dossier_assignment.identifier_catch_up(assignment, round_=self.round)
                if why is None or (why.only_in_sweep and not self.is_sweep):
                    continue
            youngest = max([items.folder_time, *(file.date for file in items.files)])
            due.append((why is change.Reason.FOLDER_CHANGE, youngest, (assignment, items)))
        # Stable: at the same age the order of the candidates stays
        due.sort(key=lambda entry: entry[:2], reverse=True)
        return [case for _, _, case in due]

    def read(
        self,
        assignment: dossier_assignment.Assignment,
        items: file_store.FileList,
        book: ledger.Ledger,
        identifier: str,
    ) -> None:
        """A case; if it fails, the next one goes on (the ledger has it)."""
        named = _named(assignment.folder)
        try:
            was_read = case_read.read(
                assignment,
                items,
                round_=self.round,
                book=book,
                run=identifier,
                features=self.features,
            )
        except domain.Environment as error:
            _log.warning("%s: not read (%s) — next run.", named, error)
            self.failed.append(f"{named}: {log.error_text(error)}")
            self.unreadable = True
            return
        except Exception as error:
            _log.error("%s: not read (%s)", named, error, exc_info=error)
            self.failed.append(f"{named}: {log.error_text(error)}")
            self.unreadable = True
            return
        if not was_read.was_read:
            self.failed.append(f"{named}: {wording.text('run.twice_failed')}")
            return
        self.was_read.append(assignment)
        self.unpublished.append(str(assignment.dossier_id))

    def link(self) -> None:
        """Quote search over all cases. What it notes stays, so it needs the whole stock: not after
        an interruption, nor if a volume was gone after listing or a case could not be read just
        now. A single folder that cannot be listed does not count: it may stay so for good."""
        if self.unreadable:
            _log.info("Quote search: waits for the next sweep, not everything could be read.")
            return
        what = wording.text("heartbeat.quote_search")
        with log.by_product(what, __name__, log_as="quote search"):
            for hit in quote_search.search(self.round):
                self.unpublished += [hit.successor, *hit.predecessor]

    def publish(self, book: ledger.Ledger) -> None:
        """Web output for the cases read (or linked) since the last time."""
        cases, self.unpublished = self.unpublished, []
        web = wording.text("heartbeat.web_output")
        with log.by_product(web, __name__, log_as=WEB_OUTPUT), web_output.LOCK:
            web_output.maintain(self.round, book=book, process=cases)

    def afterwards(self, book: ledger.Ledger) -> None:
        """The byproducts of the cases read last; without any the overview after a clean-up,
        otherwise only the customization."""
        if self.unpublished:
            self.publish(book)
        elif self.cleaned_up:
            web = wording.text("heartbeat.web_output")
            with log.by_product(web, __name__, log_as=WEB_OUTPUT), web_output.LOCK:
                web_output.overview_write(self.round, book=book)
        else:
            # Without work the overview stays as it is, the customization follows every run.
            what = wording.text("heartbeat.customization")
            with log.by_product(what, __name__, log_as="customization"), web_output.LOCK:
                web_output.customization_write(self.round)


def _named(folder: dossier_assignment.Folder) -> str:
    return f"{folder.type} {folder.folder_name}"


def _in_poll(
    candidate: _Candidate,
    stock: Mapping[str, manifest.StockEntry],
    now: datetime,
    active_days: int,
) -> bool:
    """Due in the poll: without manifest (new or renamed), with changed folder time or active."""
    dossier_id = manifest.to_rel_path(stock, candidate.case.type, candidate.case.folder_name)
    if dossier_id is None:
        return True
    entry = stock[dossier_id]
    if entry.header.folder_time != candidate.time:
        return True
    return time_rule.is_active(entry.newest, now, active_days)


def _order(candidates: Sequence[_Candidate], sources: Sequence[Any]) -> list[_Candidate]:
    """By rank of the source, highest number first; cases from collection folders last."""
    to_case = {id(k.case): k for k in candidates}
    cases = name_rule.sort([k.case for k in candidates], sources)
    return sorted((to_case[id(v)] for v in cases), key=lambda k: k.collect is not None)


@dataclasses.dataclass
class _Known:
    """Whether a case is known under `only_known`: a manifest or (if the manifest is missing)
    the key of a dossier names its path or its number, in its type. The keys
    are read at most once per run."""

    location: locations.Locations
    stock: Mapping[str, manifest.StockEntry]
    _key: list[dossier_key.Key] | None = None

    def __call__(self, case: domain.Case) -> bool:
        if any(
            _mentioned(e.header.type, e.header.folder_name, e.header.number, case)
            for e in self.stock.values()
        ):
            return True
        if self._key is None:
            try:
                find = dossier_key.read_all(self.location).dossiers.values()
            except OSError as error:
                _log.warning("Dossier keys not readable: %s", log.error_text(error))
                find = ()
            self._key = [f.key for f in find]
        return any(_mentioned(s.type, s.folder_name, s.number, case) for s in self._key)


def _mentioned(kind: str, folder_name: str | None, number: str | None, case: domain.Case) -> bool:
    if kind != case.type:
        return False
    return folder_name == case.folder_name or (case.number is not None and number == case.number)


# --- Locating cases on the file store -----------------------------------------------------------


def find(
    round_: settings.Settings, location: locations.Locations, search: str
) -> tuple[_Candidate, ...]:
    """The folders for number, folder name or last member; otherwise for a dossier ID via the
    keys of the dossiers (type and folder name), then via the manifests, which alone know the ID
    of a folder without a case. Locked and excluded folders do not exist, `starting_at_year` and
    `only_known` do not apply; the requests search the same way."""
    candidates = list(_candidates(round_, location))
    to_case = {id(k.case): k for k in candidates}
    hit = name_rule.find([k.case for k in candidates], search)
    if hit:
        return tuple(to_case[id(v)] for v in hit)
    text = search.strip()
    if not dossier_key.DOSSIER_ID.fullmatch(text):
        return ()
    named = []
    discovery = dossier_key.read_all(location).dossiers.get(text)
    if discovery is not None:
        named.append((discovery.type, discovery.key.folder_name))
    entry = manifest.stock(round_.start.work_dir).get(text)
    if entry is not None:
        named.append((entry.header.type, entry.header.folder_name))
    for name in named:
        found = tuple(k for k in candidates if (k.case.type, k.case.folder_name) == name)
        if found:
            return found
    return ()


def _candidates(round_: settings.Settings, location: locations.Locations) -> Iterator[_Candidate]:
    """All cases and units on the own volumes of every source, without locked and excluded
    folders; collection folders regardless of `starting_at_year` and `only_known`. The loose files
    of an `only_text` volume come after its folders: a real folder of the same name wins."""
    rules = round_.value("storage.sources")
    blocklist = round_.value("storage.blocklist")
    for source in location.sources:
        rule = name_rule.source_from(rules, source.type)
        for volume in source.volumes:
            if volume.type != source.type:
                continue
            walk = _Walk(location=location, rules=rules, source=source, rule=rule, volume=volume)
            checker = name_rule.checker(volume.type, volume.path, rules, blocklist)
            for folder in file_store.subfolder(volume.path):
                if checker is not None and checker(folder):
                    continue
                yield from walk.top(folder, checker)
            if rule["only_text"] and case_read.loose_files(volume.path, round_=round_):
                here = file_store.folder(volume.path)
                if checker is None or not checker(here):
                    name = dossier_assignment.loose_name(volume)
                    yield _new(source.type, rule["key_prefix"] + name, name, here)


@_fixed
class _Walk:
    """A volume of a source: what its folders are according to the name rule."""

    location: locations.Locations
    rules: Sequence[Any]
    source: locations.Source
    rule: Any
    volume: locations.Volume

    def top(
        self, folder: file_store.Folder, checker: name_rule.Checker | None
    ) -> Iterator[_Candidate]:
        if self.rule["only_text"]:
            yield self._unit(self.source, self.rule, folder, folder.name)
            return
        collect = name_rule.collection_folder(folder.name, self.rule)
        if collect is None:
            yield from self._candidate(folder, folder.name)
            return
        layer = [(folder, folder.name)]
        for _ in range(collect.depth):
            layer = [
                (under, f"{rel_path}/{under.name}")
                for above, rel_path in layer
                for under in self._subfolder(above)
                if checker is None or not checker(under)
            ]
        for under, rel_path in layer:
            yield from self._candidate(under, rel_path, collect)

    def _subfolder(self, folder: file_store.Folder) -> tuple[file_store.Folder, ...]:
        """If a collection folder cannot be listed, it yields nothing in this run."""
        try:
            return file_store.subfolder(folder.path)
        except domain.Environment as error:
            _log.warning("Collection folder passed over: %s", log.error_text(error))
            return ()

    def _candidate(
        self,
        folder: file_store.Folder,
        rel_path: str,
        collect: name_rule.CollectionFolder | None = None,
    ) -> Iterator[_Candidate]:
        verdict = name_rule.classify(rel_path, self.rule)
        if verdict is name_rule.Verdict.CASE:
            name = name_rule.split(rel_path, self.rules, self.source.type)
            yield _new(self.source.type, name.number, rel_path, folder, collect)
        elif verdict is name_rule.Verdict.FREE_FOLDER:
            units = next(
                (
                    q
                    for q in self.location.sources
                    if q.dossier_folder is None and self.volume in q.volumes
                ),
                None,
            )
            if units is not None:
                rule = name_rule.source_from(self.rules, units.type)
                yield self._unit(units, rule, folder, rel_path, collect)

    def _unit(
        self,
        source: locations.Source,
        rule: Any,
        folder: file_store.Folder,
        rel_path: str,
        collect: name_rule.CollectionFolder | None = None,
    ) -> _Candidate:
        name = name_rule.unit(rule, source, self.volume, rel_path)
        return _new(source.type, name.number, name.name, folder, collect)


def _new(
    kind: str,
    number: str | None,
    folder_name: str,
    folder: file_store.Folder,
    collect: name_rule.CollectionFolder | None = None,
) -> _Candidate:
    return _Candidate(
        time=folder.time,
        collect=collect,
        case=domain.Case(
            type=kind, number=number or None, folder_name=folder_name, folder_path=folder.path
        ),
        folder=dossier_assignment.Folder(
            type=kind,
            folder_name=folder_name,
            path=folder.path,
            identifier=folder.identifier,
            time=folder.time,
        ),
    )
