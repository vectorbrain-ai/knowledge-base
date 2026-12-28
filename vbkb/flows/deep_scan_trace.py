"""Deep scan trace: pending deep scan requests and at night the full text, under one lock.

Only one deep scan runs at a time: requests and full text take the lock
`running\\deep_scan.lock` without waiting (before the ingest lock that the ingest of a
request needs). If another holds it, nothing happens (reason `locked`), requests
stay pending. Ingest and deep scan do not lock each other.

**Requests** (`request_serve`, only with feature `deep_scan`): in a run of type
`deep_scan` that begins only if a request is pending; the work on each is done by
`requests`. A full text is never attached.

**Full text** (`full_text`: one switch `full_text` together with `deep_scan`, one budget
per round, only in the quiet window): a queue, first a case halted this night, then all
cases, dormant ones too (types in the order of the sources, within them the newest file first),
then the folders without a case (those under `features.full_text.precedence` in their order, case
does not matter, then the most recently changed first). The queue comes from the manifests —
type and path from the header, never from the volume —; a folder that is no longer there is
dropped, and one that is another folder than the one last read waits for the next reading.
Skipped is what was already scanned completely this night or failed (attempts
`depth_case` since the start of the quiet window in the ledger; no marker in the process), and
a case whose last complete deep scan (`deep_scan_state`) is not before its last reading. In
energy saving mode (every day a rest day) the quiet window never ends; there "this night" is
the current day from `times.quiet_window_start` on (`time_rule.day_begin`).
Before each case and after the last one, pending requests are served, in the same run (type
`full_text`) under the same lock; a case of the queue served that way is not scanned again.
Before each case and before each piece of documents the stop
check asks budget and quiet window; a halted case does not count as done and comes first in the
next round. If a case fails, the next one goes on; the counting rule (two attempts per state)
holds as always. If folders without a case got something, the home page and lists are
written anew.

The checkmark `meanwhile` runs before each case. Nobody writes a heartbeat here; the tick
does that.
"""

import contextlib
import dataclasses
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TypeVar

from vbkb import domain
from vbkb.base import clock, locks, log, processes
from vbkb.config import locations, settings
from vbkb.flows import requests, run
from vbkb.render import wording
from vbkb.rules import time_rule
from vbkb.storage import dossier_parts, inbox, ledger, manifest
from vbkb.tasks import deep_scan, dossier_assignment, web_output

DEEP_SCAN_LOCK = "deep_scan.lock"
RUN_TYPE_DEEP_SCAN = "deep_scan"
RUN_TYPE_FULL_TEXT = "full_text"

DISABLED = "disabled"
LOCKED = "locked"
BUDGET = "budget"
WINDOW = "window"

_DONE = frozenset({domain.Result.OK, domain.Result.ERROR, domain.Result.TIMEOUT})
_HOUR = timedelta(hours=1)
_LONGEST_NIGHT = 24 * 31  # Hours that are gone back at most

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)
_T = TypeVar("_T")


def lock_file(work_dir: Path) -> Path:
    """The lock of the deep scan trace."""
    return Path(work_dir) / run.RUNNING / DEEP_SCAN_LOCK


def rest(round_: settings.Settings) -> time_rule.Rest:
    """The quiet window according to the config."""
    return time_rule.Rest(
        start=round_.value("times.quiet_window_start"),
        end=round_.value("times.quiet_window_end"),
        rest_days=frozenset(round_.value("times.rest_days")),
        holiday=frozenset(date.fromisoformat(day) for day in round_.value("times.holiday")),
    )


class Halt:
    """The stop check of the full text: `budget` as soon as the budget of the round is used up,
    `window` as soon as the quiet window ends, otherwise nothing."""

    def __init__(self, round_: settings.Settings) -> None:
        self.times = rest(round_)
        self.end = clock.monotonic() + 60 * round_.value("features.full_text.budget_min")

    def __call__(self) -> str | None:
        if clock.monotonic() >= self.end:
            return BUDGET
        if not time_rule.in_quiet_window(clock.now(), self.times):
            return WINDOW
        return None


# --- Requests -----------------------------------------------------------------------------------


def request_serve(
    round_: settings.Settings,
    *,
    service: bool,
    meanwhile: Callable[[], object] | None = None,
) -> requests.Result:
    """Serves the pending deep scan requests under the lock of the trace. `service`:
    process in the system log and whether waiting entries may arise."""
    if not round_.enabled("deep_scan"):
        return requests.Result(reason=DISABLED)
    kind = domain.RequestType.DEEP_SCAN
    if not inbox.requests(locations.compose(round_).inbox, kind):
        return requests.Result()
    locked = _Locked(round_, service, RUN_TYPE_DEEP_SCAN)
    return locked.execute(
        lambda book, identifier: requests.deep_scan_serve(
            round_, book=book, run=identifier, service=service, meanwhile=meanwhile
        ),
        requests.Result(reason=LOCKED),
    )


# --- Full text ----------------------------------------------------------------------------------


@_fixed
class FullText:
    """What the full text of a round did.

    `reason`: why it did not run or ended (`disabled`, `locked`, `window`, `budget`); empty if
    the queue is worked off. `scanned`, `failed`: "<type> <folder name>"; `halted`: the
    case in which it stopped; `remainder`: how many of the queue are still open (with the halted
    one); `served`: the requests that were due meanwhile."""

    reason: str | None = None
    run: str | None = None
    scanned: tuple[str, ...] = ()
    failed: tuple[str, ...] = ()
    halted: str | None = None
    remainder: int = 0
    served: tuple[requests.Served, ...] = ()


def full_text(
    round_: settings.Settings,
    *,
    service: bool,
    meanwhile: Callable[[], object] | None = None,
) -> FullText:
    """A piece of full text with the budget of this round, only in the quiet window. Budget 0 means:
    only on request (reason `disabled`)."""
    if not (round_.enabled("deep_scan") and round_.enabled("full_text")):
        return FullText(reason=DISABLED)
    if round_.value("features.full_text.budget_min") <= 0:
        return FullText(reason=DISABLED)
    if not time_rule.in_quiet_window(clock.now(), rest(round_)):
        return FullText(reason=WINDOW)
    locked = _Locked(round_, service, RUN_TYPE_FULL_TEXT)
    return locked.execute(
        lambda book, identifier: _FullText(
            round=round_,
            book=book,
            run_identifier=identifier,
            service=service,
            meanwhile=meanwhile,
            halt=Halt(round_),
        ).work(),
        FullText(reason=LOCKED),
    )


@_fixed
class _Item:
    """A case or folder without a case of the queue, from its manifest."""

    dossier_id: str
    type: str
    folder_name: str
    path: Path

    @property
    def named(self) -> str:
        return f"{self.type} {self.folder_name}"


@dataclasses.dataclass
class _FullText:
    round: settings.Settings
    book: ledger.Ledger
    run_identifier: str
    service: bool
    meanwhile: Callable[[], object] | None
    halt: Halt
    scanned: list[str] = dataclasses.field(default_factory=list)
    failed: list[str] = dataclasses.field(default_factory=list)
    # Cases the environment left out, "<case>: <reason>"; only for the closing line
    left_out: list[str] = dataclasses.field(default_factory=list)
    served: list[requests.Served] = dataclasses.field(default_factory=list)
    units: bool = False
    # The awake hold of the queue (`hold`): taken at the first case really scanned
    awake: contextlib.ExitStack | None = None
    holding: bool = False

    def work(self) -> FullText:
        """The queue; the machine is kept awake from the first case really scanned to the end of
        the queue (`hold`), the requests in between hold it themselves."""
        row = self.row()
        _log.info("Full text %s: %d in the queue.", self.run_identifier, len(row))
        with contextlib.ExitStack() as awake:
            self.awake = awake
            for place, item in enumerate(row):
                self.requests()
                if any(served.dossier_id == item.dossier_id for served in self.served):
                    continue  # Scanned on request since the queue was built
                reason = self.halt()
                if reason:
                    return self.result(reason, remainder=len(row) - place)
                if self.meanwhile is not None:
                    self.meanwhile()
                try:
                    self.scan(item)
                except deep_scan.Halted as halt:
                    return self.result(halt.reason, remainder=len(row) - place, halted=item)
            self.requests()
            return self.result(None)

    def result(
        self, reason: str | None, *, remainder: int = 0, halted: _Item | None = None
    ) -> FullText:
        if self.units or halted is not None:
            what = wording.text("heartbeat.web_output")
            with log.by_product(what, __name__, log_as=run.WEB_OUTPUT):
                web_output.overview_write(self.round, book=self.book)
        left_out = ""
        if self.left_out:
            left_out = f", {len(self.left_out)} left out (first: {self.left_out[0]})"
        _log.info(
            "Full text %s: %d scanned, %d failed%s, end: %s, open: %d.",
            self.run_identifier,
            len(self.scanned),
            len(self.failed),
            left_out,
            reason or "all done",
            remainder,
        )
        return FullText(
            reason=reason,
            run=self.run_identifier,
            scanned=tuple(self.scanned),
            failed=tuple(self.failed),
            halted=halted.named if halted else None,
            remainder=remainder,
            served=tuple(self.served),
        )

    def requests(self) -> None:
        """Pending requests go first, in the same run."""
        result = requests.deep_scan_serve(
            self.round,
            book=self.book,
            run=self.run_identifier,
            service=self.service,
            meanwhile=self.meanwhile,
        )
        self.served.extend(result.served)

    def scan(self, item: _Item) -> None:
        """A case; environment (folder gone) skips it, counted for the closing line; an error
        counts in the ledger. Loose files under a former name wait for the sweep, which replaces
        their entry."""
        if dossier_assignment.former_loose_files(
            item.type, item.folder_name, item.path, round_=self.round
        ):
            self.left_out.append(f"{item.named}: former name of the loose files of a volume")
            return
        try:
            # Looked up now: since the last reading another folder may have taken this path.
            folder = dossier_assignment.folder_now(
                item.type, item.folder_name, item.path, round_=self.round
            )
            (assignment,) = dossier_assignment.assign([folder], round_=self.round, book=self.book)
            if assignment.dossier_id != item.dossier_id or assignment.dossier is None:
                _log.warning("Full text: %s not assigned — left out.", item.named)
                return
            result = deep_scan.scan(
                assignment,
                round_=self.round,
                book=self.book,
                run=self.run_identifier,
                halt=self.halt_holding,
            )
        except deep_scan.Halted:
            self.units = self.units or assignment.dossier_name is None
            raise
        except domain.Environment as error:
            self.left_out.append(f"{item.named}: {log.error_text(error)}")
            return
        except Exception as error:
            _log.error("Full text: %s failed (%s)", item.named, error, exc_info=error)
            self.failed.append(f"{item.named}: {log.error_text(error)}")
            return
        if result.scanned:
            self.scanned.append(item.named)
            self.units = self.units or assignment.dossier_name is None

    def halt_holding(self) -> str | None:
        """The halt check of a pass. The deep scan asks it only when the pass really works (after
        the manifest and the tally: a case given up at its state does not get here) and before
        each piece of documents; without a reason to halt, the machine is held (`hold`)."""
        reason = self.halt()
        if not reason:
            self.hold()
        return reason

    def hold(self) -> None:
        """Keeps the machine awake from the first case really scanned on; not for a queue that is
        only halted, left out or given up, so that it does not reset the idle timer of the system
        every round (it would never sleep in energy saving mode). If the system refuses, that is
        a warning, not an error of the case; the next case tries again."""
        if self.awake is None or self.holding:
            return
        try:
            self.awake.enter_context(processes.awake_held())
        except OSError as error:
            _log.warning(
                "Keeping the machine awake failed (%s); next try at the next case.",
                log.error_text(error),
            )
        else:
            self.holding = True

    # --- The queue ---

    def row(self) -> list[_Item]:
        round_ = self.round
        location = locations.compose(round_)
        stock = manifest.stock(round_.start.work_dir)
        done, halted = self.this_night(_night_begin(clock.now(), rest(round_)))
        front: list[_Item] = []
        cases: list[_Item] = []
        units: list[tuple[manifest.StockEntry, _Item]] = []
        for source in round_.sources():
            kind = source["type"]
            dossiers = location.source(kind)
            if dossiers is None:
                continue
            entries = [(e, _item(e)) for e in stock.values() if e.header.type == kind]
            entries = [(e, p) for e, p in entries if p.dossier_id not in done]
            front += [p for _, p in entries if p.dossier_id in halted]
            entries = [(e, p) for e, p in entries if p.dossier_id not in halted]
            if dossiers.dossier_folder is None:
                units += entries
                continue
            cases += [p for e, p in _newest_initially(entries) if not self.already_current(e)]
        return front + cases + self.free_folder_sort(units)

    def free_folder_sort(self, units: list[tuple[manifest.StockEntry, _Item]]) -> list[_Item]:
        """First the precedence folders in their order, then the most recently changed first."""
        precedence = [name.casefold() for name in self.round.value("features.full_text.precedence")]
        initially = sorted(
            (precedence.index(p.folder_name.casefold()), p)
            for _, p in units
            if p.folder_name.casefold() in precedence
        )
        remaining = [(e, p) for e, p in units if p.folder_name.casefold() not in precedence]
        return [p for _, p in initially] + [p for _, p in _newest_initially(remaining)]

    def this_night(self, begin: datetime) -> tuple[set[str], set[str]]:
        """From the ledger: what was scanned completely or failed this night, and what was
        last halted (environment) and is not yet done."""
        last: dict[str, domain.Attempt] = {}
        done: set[str] = set()
        for attempt in ledger.attempts(self.book, types=[domain.AttemptType.DEPTH_CASE]):
            if attempt.beginning < begin or attempt.dossier_id is None:
                continue
            last[attempt.dossier_id] = attempt
            if attempt.result in _DONE:
                done.add(attempt.dossier_id)
        halted = {
            dossier_id
            for dossier_id, attempt in last.items()
            if attempt.result is domain.Result.ENVIRONMENT and dossier_id not in done
        }
        return done, halted

    def already_current(self, entry: manifest.StockEntry) -> bool:
        """The last complete deep scan is not before the last reading."""
        dossier = dossier_assignment.dossier_folder(
            self.round, entry.header.type, entry.header.dossier
        )
        state = dossier_parts.state_read(dossier) if dossier is not None else None
        text = (state or {}).get("deep_scan_state")
        if not isinstance(text, str):
            return False
        try:
            scanned = clock.time_fact_read(text)
        except ValueError:
            return False
        return scanned >= entry.header.was_read


def _item(entry: manifest.StockEntry) -> _Item:
    header = entry.header
    return _Item(
        dossier_id=header.dossier_id,
        type=header.type,
        folder_name=header.folder_name,
        path=header.folder_path,
    )


_OLD = datetime(1970, 1, 2)


def _newest_initially(
    entries: list[tuple[manifest.StockEntry, _Item]],
) -> list[tuple[manifest.StockEntry, _Item]]:
    return sorted(entries, key=lambda ep: (ep[0].newest or _OLD, ep[1].dossier_id), reverse=True)


def _night_begin(now: datetime, times: time_rule.Rest) -> datetime:
    """Start of the quiet window in which `now` lies (full hour); in energy saving mode, where it
    never ends, the start of the current day (`time_rule.day_begin`)."""
    if time_rule.energy_saving(times):
        return time_rule.day_begin(now, times.start)
    begin = now.replace(minute=0, second=0, microsecond=0)
    for _ in range(_LONGEST_NIGHT):
        beforehand = begin - _HOUR
        if not time_rule.in_quiet_window(beforehand, times):
            break
        begin = beforehand
    return begin


# --- Lock and run ------------------------------------------------------------------------------


@dataclasses.dataclass
class _Locked:
    """A run of the trace under its lock, between start and end in the system log."""

    round: settings.Settings
    service: bool
    run_type: str

    def execute(self, tasks: Callable[[ledger.Ledger, str], _T], occupied: _T) -> _T:
        """The work under the lock; if it is held, equal to `occupied`."""
        book = ledger.open_ledger(self.round.start.log_folder)
        file = lock_file(self.round.start.work_dir)
        lock = locks.take(file)
        if lock is None:
            _log.info("Deep-scan trace locked (%s) — skipped.", locks.holder(file))
            return occupied
        try:
            identifier = run.run_identifier(self.run_type)
            self.event(book, domain.Event.RUN_BEGIN, identifier, None)
            try:
                result = tasks(book, identifier)
            except (Exception, domain.RunImpossible) as error:
                text = log.error_text(error)
                self.event(book, domain.Event.RUN_FINISH, identifier, text)
                raise
            self.event(book, domain.Event.RUN_FINISH, identifier, None)
            return result
        finally:
            locks.release(lock)

    def event(
        self, book: ledger.Ledger, event: domain.Event, identifier: str, text: str | None
    ) -> None:
        ledger.event_enter(
            book,
            process=domain.Process.SERVICE if self.service else domain.Process.HAND,
            event=event,
            run=identifier,
            run_type=self.run_type,
            text=text,
        )
