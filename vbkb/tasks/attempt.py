"""Attempt on a unit: the only place that opens and closes attempts in the ledger.

The beginning is on the disk before work is done; the result is entered exactly once, and
according to how the work ends:

- without an exception → `ok`;
- `domain.Environment`, `domain.RunImpossible` or an occupied short lock
  (`locks.Occupied`) → `environment` (never counts);
- `domain.Timeout` → `timeout`;
- any other `Exception` (fault of the unit, program error, access error that is not
  classified) → `error`;
- any other base exception (crash, Ctrl+C, process end) → nothing: the attempt stays open
  and counts as aborted.

The bracket catches nothing: every exception runs on unchanged to the caller after the entry,
who decides what follows from it. Whether a unit still gets an attempt is told by `tally`
from the same lines; it is asked before opening.
"""

from collections.abc import Iterable
from types import TracebackType

from vbkb import domain
from vbkb.base import locks
from vbkb.rules import tally_rule
from vbkb.storage import ledger


class Bracket:
    """An attempt as a `with` block; `__enter__` returns the line of the beginning."""

    def __init__(
        self,
        book: ledger.Ledger,
        *,
        kind: domain.AttemptType | str,
        dossier_id: str | None,
        run: str,
        unit: tally_rule.Unit,
    ) -> None:
        self._ledger = book
        self._type = kind
        self._dossier_id = dossier_id
        self._run = run
        self._unit = unit
        self.entry: domain.Attempt | None = None

    def __enter__(self) -> domain.Attempt:
        self.entry = ledger.attempt_begin(
            self._ledger,
            kind=self._type,
            dossier_id=self._dossier_id,
            run=self._run,
            unit=self._unit,
        )
        return self.entry

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> bool:
        result = _result(error)
        if result is not None:
            ledger.attempt_finish(self._ledger, self.entry.id, result, _reason(error))
        return False


def attempt(
    book: ledger.Ledger,
    *,
    kind: domain.AttemptType | str,
    dossier_id: str | None,
    run: str,
    unit: tally_rule.Unit,
) -> Bracket:
    """Bracket around the work on a unit: `with attempt.attempt(...) as entry: …`.

    `type` is a core type or an attempt type registered in the ledger. The unit must fit the
    type and `dossier_id` is empty exactly for attempt types without `with_dossier`; otherwise
    `ValueError` on opening, before work is done.
    """
    return Bracket(book, kind=kind, dossier_id=dossier_id, run=run, unit=unit)


def _result(error: BaseException | None) -> domain.Result | None:
    if error is None:
        return domain.Result.OK
    if isinstance(error, (domain.Environment, domain.RunImpossible, locks.Occupied)):
        return domain.Result.ENVIRONMENT
    if isinstance(error, domain.Timeout):
        return domain.Result.TIMEOUT
    if isinstance(error, Exception):
        return domain.Result.ERROR
    return None


def _reason(error: BaseException | None) -> str | None:
    """Error type and text (`ValueError: …`); without text only the error type."""
    if error is None:
        return None
    text = str(error)
    return f"{type(error).__name__}: {text}" if text else type(error).__name__


# --- Tally -----------------------------------------------------------------------------------


def tallies(
    book: ledger.Ledger,
    *,
    kind: domain.AttemptType | str,
    dossier_id: str | None,
    units: Iterable[tally_rule.Unit],
    run: str | None = None,
) -> dict[tally_rule.Unit, tally_rule.Tally]:
    """The tally of many units of a type and dossier, from lines read once.

    For files the attempts of all dossiers count too (a content is one unit); only those at the
    contents asked for are loaded. `run` is the own run: its open attempts are still running and
    are no crash. An attempt type of a package must be registered in the ledger.
    """
    kind = ledger.attempt_type(book, kind)
    units = list(units)
    if kind is domain.AttemptType.READ:
        # A unit of another type is refused by `tally_rule`.
        checksums = {unit.checksum for unit in units if isinstance(unit, domain.AttemptFile)}
        attempts = ledger.attempts(book, types=[kind], checksums=checksums)
    else:
        attempts = ledger.attempts(book, dossier_id=dossier_id, types=[kind])
    once_more = ledger.once_more_lines(book, dossier_id=dossier_id) if dossier_id else []
    detect = ledger.events(book, event=domain.Event.FAULT_DETECT)
    return {
        unit: tally_rule.tally(
            kind=kind,
            dossier_id=dossier_id,
            unit=unit,
            attempts=attempts,
            once_more=once_more,
            events=detect,
            run=run,
        )
        for unit in units
    }


def tally(
    book: ledger.Ledger,
    *,
    kind: domain.AttemptType | str,
    dossier_id: str | None,
    unit: tally_rule.Unit,
    run: str | None = None,
) -> tally_rule.Tally:
    """The tally of a unit; `abandon` means: do not touch any more."""
    return tallies(book, kind=kind, dossier_id=dossier_id, units=[unit], run=run)[unit]
