"""Tests for `tasks.attempt`: start before the work, result exactly once, counting from the log."""

from pathlib import Path

import pytest

from tests.environment.places import ProcessDies
from vbkb import domain
from vbkb.base import locks
from vbkb.rules import tally_rule
from vbkb.storage import ledger
from vbkb.tasks import attempt

RUN_1 = "poll-20261208T100000-aaaaaa"
RUN_2 = "poll-20261208T100500-bbbbbb"
RUN_3 = "poll-20261208T101000-cccccc"
DOSSIER = "a1b2c3d4e5f6"
OTHER_DOSSIER = "0f9e8d7c6b5a"

FILE = domain.AttemptFile(rel_path="Schriftverkehr/Brief.pdf", checksum="1" * 64)
NEIGHBOR = domain.AttemptFile(rel_path="Plaene/Grundriss.pdf", checksum="2" * 64)
CASE = domain.AttemptCase(folder_name="1370_Halle_Nord", state="3" * 64)
AI = domain.AttemptAi(step=domain.AiStep.KEY_FACTS, inputs="4" * 64)


@pytest.fixture
def book(tmp_path: Path):
    folder = tmp_path / "log"
    folder.mkdir()
    open_ = ledger.open_ledger(folder)
    yield open_
    ledger.close(open_)


def _attempt(book, run=RUN_1, *, kind="read", dossier_id=DOSSIER, unit=FILE):
    return attempt.attempt(book, kind=kind, dossier_id=dossier_id, run=run, unit=unit)


def _sole(book) -> domain.Attempt:
    (entry,) = ledger.attempts(book)
    return entry


def _fail(book, error: BaseException, run=RUN_1, **kwargs) -> None:
    with pytest.raises(type(error)), _attempt(book, run, **kwargs):
        raise error


def _tally(book, *, kind="read", dossier_id=DOSSIER, unit=FILE, run=None):
    return attempt.tally(book, kind=kind, dossier_id=dossier_id, unit=unit, run=run)


# --- Start and result -----------------------------------------------------------------------


def test_start_is_in_the_ledger_before_the_work(book):
    """The attempt is open on disk before work is done."""
    with _attempt(book) as entry:
        open_ = _sole(book)
        assert open_.id == entry.id
        assert open_.end is None
        assert open_.result is None
        assert open_.unit == FILE
        assert open_.run == RUN_1
    assert _sole(book).result is domain.Result.OK


def test_success_is_ok_without_reason(book):
    with _attempt(book):
        pass
    entry = _sole(book)
    assert entry.result is domain.Result.OK
    assert entry.end is not None
    assert entry.reason is None


def test_environment_is_recorded_and_passes_on(book):
    """A locked file is environment: it is in the ledger, the exception goes on
    unchanged to the caller."""
    error = domain.Environment("Datei am Arbeitsplatz geöffnet")
    with pytest.raises(domain.Environment) as caught, _attempt(book):
        raise error
    assert caught.value is error
    entry = _sole(book)
    assert entry.result is domain.Result.ENVIRONMENT
    assert entry.reason == "Environment: Datei am Arbeitsplatz geöffnet"


def test_timeout_is_a_kind_of_its_own(book):
    """A timeout is a kind of its own."""
    _fail(book, domain.Timeout("Frist 60 s überschritten"))
    entry = _sole(book)
    assert entry.result is domain.Result.TIMEOUT
    assert entry.reason == "Timeout: Frist 60 s überschritten"


def test_unit_error_is_failure(book):
    _fail(book, domain.UnitError("PDF kaputt"))
    assert _sole(book).result is domain.Result.ERROR


def test_program_error_is_failure_with_error_type(book):
    """A program error ends the entry as a
    failure and goes on upward."""
    _fail(book, ValueError("unexpected"), kind="case", unit=CASE)
    entry = _sole(book)
    assert entry.result is domain.Result.ERROR
    assert entry.reason == "ValueError: unexpected"


def test_unclassified_access_error_is_failure(book):
    """An exception from the work that nobody classified as
    environment is a failure and counts."""
    _fail(book, OSError("Netz weg"), kind="ai", unit=AI)
    assert _sole(book).result is domain.Result.ERROR
    assert _tally(book, kind="ai", unit=AI).unsuccessful == 1


def test_failure_without_text_names_the_error_type(book):
    _fail(book, KeyError())
    assert _sole(book).reason == "KeyError"


def test_run_impossible_is_environment(book):
    """What makes the run impossible is down to the environment and costs no attempt;
    the exception goes on to the flow."""
    _fail(book, domain.RunImpossible("Gedächtnis: nicht erreichbar"))
    assert _sole(book).result is domain.Result.ENVIRONMENT
    assert _tally(book).unsuccessful == 0


def test_occupied_short_lock_is_environment(book):
    """`locks.Occupied` after the deadline is the environment, not a failure of the
    unit — it costs no attempt."""
    _fail(book, locks.Occupied("Sperre belegt: dossier.lock"))
    assert _sole(book).result is domain.Result.ENVIRONMENT
    assert _tally(book).unsuccessful == 0


@pytest.mark.parametrize("abort", [ProcessDies(), KeyboardInterrupt(), SystemExit(1)])
def test_abort_leaves_the_attempt_open(book, abort):
    """Without a result means aborted; Ctrl+C goes on upward."""
    _fail(book, abort)
    entry = _sole(book)
    assert entry.end is None
    assert entry.result is None


def test_result_exactly_once(book):
    with _attempt(book) as entry:
        pass
    beforehand = _sole(book)
    assert ledger.attempt_finish(book, entry.id, "error", "später") is False
    assert _sole(book) == beforehand


def test_unit_does_not_fit_then_no_work(book):
    work = []
    with pytest.raises(ValueError), _attempt(book, kind="case", unit=FILE):
        work.append(True)
    assert work == []
    assert ledger.attempts(book) == []


def test_every_attempt_kind_runs_through_the_bracket(book):
    units = {
        "read": (DOSSIER, FILE),
        "case": (DOSSIER, CASE),
        "ai": (DOSSIER, AI),
    }
    for kind, (dossier_id, unit) in units.items():
        with _attempt(book, kind=kind, dossier_id=dossier_id, unit=unit):
            pass
    assert [v.type.value for v in ledger.attempts(book)] == list(units)
    assert {v.result for v in ledger.attempts(book)} == {domain.Result.OK}


# --- Counting --------------------------------------------------------------------------------


def test_two_failures_then_given_up(book):
    """Failed twice at the same state, then not touched any more."""
    _fail(book, ValueError("one"), RUN_1, kind="case", unit=CASE)
    assert not _tally(book, kind="case", unit=CASE).abandon
    _fail(book, ValueError("two"), RUN_2, kind="case", unit=CASE)
    tally = _tally(book, kind="case", unit=CASE, run=RUN_3)
    assert tally.abandon
    assert [f.reason for f in tally.failures] == ["ValueError: one", "ValueError: two"]


def test_first_timeout_is_only_one_attempt(book):
    """First one attempt, after the second finally "zu lange"."""
    _fail(book, domain.Timeout("Frist"), RUN_1)
    assert _tally(book, run=RUN_2).unsuccessful == 1
    assert not _tally(book, run=RUN_2).abandon
    _fail(book, domain.Timeout("Frist"), RUN_2)
    tally = _tally(book, run=RUN_3)
    assert tally.abandon
    assert {f.type for f in tally.failures} == {tally_rule.FailType.TIMEOUT}


def test_environment_never_counts(book):
    """Network briefly gone or file open — tried again each time."""
    for run in (RUN_1, RUN_2, RUN_3):
        _fail(book, domain.Environment("Netz weg"), run, kind="case", unit=CASE)
    tally = _tally(book, kind="case", unit=CASE)
    assert tally.unsuccessful == 0
    assert not tally.abandon
    assert len(ledger.attempts(book)) == 3


def test_crashed_twice_is_final(book):
    """Two crashes on the same file; the third run does not touch it any more."""
    _fail(book, ProcessDies(), RUN_1)
    _fail(book, ProcessDies(), RUN_2)
    tally = _tally(book, run=RUN_3)
    assert tally.abandon
    assert {f.type for f in tally.failures} == {tally_rule.FailType.CRASHED}


def test_open_attempt_of_the_own_run_is_no_crash(book):
    with _attempt(book, RUN_1):
        assert _tally(book, run=RUN_1).unsuccessful == 0
        assert _tally(book, run=RUN_2).unsuccessful == 1


def test_neighbor_of_a_crash_stays_readable(book):
    """Both open neighbors are suspect (read singly); only the guilty file is given up
    after two crashes."""
    with pytest.raises(ProcessDies):
        with _attempt(book, RUN_1, unit=NEIGHBOR), _attempt(book, RUN_1):
            raise ProcessDies()
    assert _tally(book, run=RUN_2).suspicion
    assert _tally(book, unit=NEIGHBOR, run=RUN_2).suspicion
    with _attempt(book, RUN_2, unit=NEIGHBOR):
        pass
    _fail(book, ProcessDies(), RUN_2)
    assert _tally(book, run=RUN_3).abandon
    assert not _tally(book, unit=NEIGHBOR, run=RUN_3).abandon


def test_abort_by_the_environment_does_not_count(book):
    """If a `fault_detect` follows the open attempt, it was the environment."""
    _fail(book, ProcessDies(), RUN_1)
    ledger.event_enter(
        book,
        process="service",
        event="fault_detect",
        trigger="precheck",
        text="Gedächtnis: nicht erreichbar",
    )
    assert _tally(book, run=RUN_2).unsuccessful == 0


def test_files_count_across_dossiers(book):
    """A content is one unit, also in another case."""
    _fail(book, ProcessDies(), RUN_1, dossier_id=OTHER_DOSSIER)
    _fail(book, ProcessDies(), RUN_2)
    assert _tally(book, dossier_id=DOSSIER, run=RUN_3).abandon
    assert _tally(book, dossier_id=OTHER_DOSSIER, run=RUN_3).abandon


def test_retry_gives_two_new_attempts(book):
    """ "nochmal" lifts the limit; then two attempts again."""
    for run in (RUN_1, RUN_2):
        _fail(book, domain.UnitError("broken"), run)
    assert _tally(book).abandon
    ledger.once_more_enter(book, dossier_id=DOSSIER, who="PC-07", request="1370.json")
    assert _tally(book).unsuccessful == 0
    _fail(book, domain.UnitError("broken"), RUN_3)
    assert not _tally(book).abandon
    _fail(book, domain.UnitError("broken"), "poll-20261208T101500-dddddd")
    assert _tally(book).abandon


def test_new_state_gets_two_new_attempts(book):
    """A changed folder is a new unit."""
    for run in (RUN_1, RUN_2):
        _fail(book, ValueError("x"), run, kind="case", unit=CASE)
    new = domain.AttemptCase(folder_name=CASE.folder_name, state="6" * 64)
    assert _tally(book, kind="case", unit=CASE).abandon
    assert _tally(book, kind="case", unit=new).unsuccessful == 0


def test_counts_for_many_units(book):
    _fail(book, domain.UnitError("x"), RUN_1)
    tallies = attempt.tallies(
        book, kind="read", dossier_id=DOSSIER, units=[FILE, NEIGHBOR], run=RUN_2
    )
    assert tallies[FILE].unsuccessful == 1
    assert tallies[NEIGHBOR].unsuccessful == 0


def _seen_attempts(monkeypatch) -> list[list[domain.Attempt]]:
    """What `tallies` gets from the ledger, per query."""
    seen: list[list[domain.Attempt]] = []
    query = ledger.attempts

    def recorded(*args, **kwargs):
        seen.append(query(*args, **kwargs))
        return seen[-1]

    monkeypatch.setattr(ledger, "attempts", recorded)
    return seen


def test_only_the_attempts_of_the_asked_files_are_loaded_and_the_count_stays(book, monkeypatch):
    """Two dossiers, several files per run, failures, crashes and "again": the same tally as from
    all lines, but only the lines of the asked contents are loaded."""
    third = domain.AttemptFile(rel_path="Fotos/Dach.jpg", checksum="7" * 64)
    moved = domain.AttemptFile(rel_path="Alt/Brief.pdf", checksum=FILE.checksum)
    _fail(book, domain.UnitError("broken"), RUN_1, dossier_id=OTHER_DOSSIER, unit=moved)
    with pytest.raises(ProcessDies):
        with _attempt(book, RUN_1, unit=NEIGHBOR), _attempt(book, RUN_1, unit=third):
            raise ProcessDies()
    ledger.once_more_enter(book, dossier_id=OTHER_DOSSIER, who="PC-07")
    _fail(book, ProcessDies(), RUN_2)
    with _attempt(book, RUN_2, dossier_id=OTHER_DOSSIER, unit=NEIGHBOR):
        pass
    _fail(book, domain.Timeout("too long"), RUN_2, dossier_id=OTHER_DOSSIER, unit=third)
    units = [FILE, NEIGHBOR, third]
    everything = ledger.attempts(book)
    seen = _seen_attempts(monkeypatch)
    for dossier_id in (DOSSIER, OTHER_DOSSIER):
        from_all_lines = {
            unit: tally_rule.tally(
                kind="read",
                dossier_id=dossier_id,
                unit=unit,
                attempts=everything,
                once_more=ledger.once_more_lines(book, dossier_id=dossier_id),
                run=RUN_3,
            )
            for unit in units
        }
        assert any(tally.failures for tally in from_all_lines.values())
        for asked in ([FILE], [NEIGHBOR, third], units):
            seen.clear()
            tallies = attempt.tallies(
                book, kind="read", dossier_id=dossier_id, units=iter(asked), run=RUN_3
            )
            assert tallies == {unit: from_all_lines[unit] for unit in asked}
            checksums = {unit.checksum for unit in asked}
            assert seen == [[a for a in everything if a.unit.checksum in checksums]]


def test_no_unit_loads_no_attempt(book, monkeypatch):
    _fail(book, domain.UnitError("broken"), RUN_1)
    seen = _seen_attempts(monkeypatch)
    assert attempt.tallies(book, kind="read", dossier_id=DOSSIER, units=[]) == {}
    assert seen == [[]]


def test_unit_does_not_fit_then_no_count(book):
    with pytest.raises(ValueError, match="does not match type"):
        _tally(book, unit=CASE)


# --- Add-on kinds ---------------------------------------------------------------------------

EXAMPLE = domain.AddonType(name="example", addon="example_addon", fields=("source",))
WITH_DOSSIER = domain.AddonType(
    name="with_dossier", addon="example_addon", fields=("source",), with_dossier=True
)
ADDON = domain.AttemptAddon(values=(("source", "q1"),))


@pytest.fixture
def addon_ledger(tmp_path: Path):
    folder = tmp_path / "log"
    folder.mkdir()
    open_ = ledger.open_ledger(folder, addons=[EXAMPLE, WITH_DOSSIER])
    yield open_
    ledger.close(open_)


def test_addon_kind_through_bracket_and_counting(addon_ledger):
    """An add-on takes the same bracket and counting as the core: two failures, given up."""
    with _attempt(addon_ledger, kind="example", dossier_id=None, unit=ADDON) as entry:
        assert entry.type == "example"
    assert _sole(addon_ledger).result is domain.Result.OK
    for run in (RUN_1, RUN_2):
        _fail(
            addon_ledger,
            domain.UnitError("broken"),
            run,
            kind="example",
            dossier_id=None,
            unit=ADDON,
        )
    assert _tally(addon_ledger, kind="example", dossier_id=None, unit=ADDON).abandon


def test_addon_kind_with_dossier_counts_per_dossier(addon_ledger):
    for run in (RUN_1, RUN_2):
        _fail(addon_ledger, domain.UnitError("broken"), run, kind="with_dossier", unit=ADDON)
    assert _tally(addon_ledger, kind="with_dossier", unit=ADDON).abandon
    assert (
        _tally(addon_ledger, kind="with_dossier", dossier_id=OTHER_DOSSIER, unit=ADDON).unsuccessful
        == 0
    )


def test_unregistered_addon_kind_is_not_counted(book):
    with pytest.raises(ValueError):
        _tally(book, kind="example", dossier_id=None, unit=ADDON)
