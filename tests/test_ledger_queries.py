"""Tests for the ledger's queries on the system log and on the read attempts.

The system log is read: the fault events (from which `fault_state` computes the open
faults), the last run per run type, and how many of the last read attempts failed.
None of this changes the ledger.
"""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock
from vbkb.rules import fault_state
from vbkb.storage import ledger

START = datetime(2026, 12, 8, 9, 55, 0)
DETECT = domain.Event.FAULT_DETECT
CHANGE = domain.Event.FAULT_CHANGE
PAST = domain.Event.FAULT_PAST


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def book(tmp_path: Path, fake_clock: FakeClock):
    folder = tmp_path / "log"
    folder.mkdir()
    open_ = ledger.open_ledger(folder)
    yield open_
    ledger.close(open_)


def _fault(book, event, trigger, text=None):
    return ledger.event_enter(book, process="service", event=event, trigger=trigger, text=text)


def _run(book, event, run, run_type=None, process="service"):
    return ledger.event_enter(book, process=process, event=event, run=run, run_type=run_type)


# --- Fault events (open faults) -------------------------------------------------------------


def test_fault_events_are_only_those_of_faults_in_order(book):
    _run(book, "run_begin", "sweep-1", "sweep")
    first = _fault(book, DETECT, "precheck", "Gedächtnis weg")
    _run(book, "run_finish", "sweep-1")
    secondary = _fault(book, CHANGE, "precheck", "Arbeitsordner weg")
    third = _fault(book, PAST, "precheck")
    assert ledger.fault_event(book) == [first, secondary, third]


def test_fault_events_empty_log_is_empty(book):
    assert ledger.fault_event(book) == []


def test_open_faults_are_computed_by_the_rule_from_the_events(book, fake_clock):
    _fault(book, DETECT, "precheck", "old")
    _fault(book, PAST, "precheck")
    fake_clock.before_places(timedelta(minutes=5))
    _fault(book, DETECT, "round", "Runde gescheitert")
    _fault(book, DETECT, "precheck", "again")
    open_ = fault_state.open_ones(ledger.fault_event(book))
    assert set(open_) == {
        domain.FaultTrigger.ROUND,
        domain.FaultTrigger.PRECHECK,
    }
    assert open_[domain.FaultTrigger.ROUND].text == "Runde gescheitert"


def test_fault_events_survive_a_process_restart(tmp_path, fake_clock):
    folder = tmp_path / "log"
    folder.mkdir()
    first = ledger.open_ledger(folder)
    _fault(first, DETECT, "round", "Runde gescheitert")
    ledger.close(first)
    secondary = ledger.open_ledger(folder)
    try:
        open_ = fault_state.open_ones(ledger.fault_event(secondary))
        assert set(open_) == {domain.FaultTrigger.ROUND}
    finally:
        ledger.close(secondary)


# --- Last runs per run type -----------------------------------------------------------------


def test_last_runs_empty_log_is_empty(book):
    assert ledger.last_runs(book) == {}


def test_last_run_per_run_type_with_its_end(book, fake_clock):
    _run(book, "run_begin", "sweep-1", "sweep")
    _run(book, "run_finish", "sweep-1")
    fake_clock.before_places(timedelta(hours=1))
    second = _run(book, "run_begin", "sweep-2", "sweep")
    second_end = _run(book, "run_finish", "sweep-2")
    poll = _run(book, "run_begin", "poll-1", "poll")
    runs = ledger.last_runs(book)
    assert set(runs) == {"sweep", "poll"}
    assert runs["sweep"] == ledger.LastRun(begin=second, finish=second_end)
    assert runs["poll"] == ledger.LastRun(begin=poll, finish=None)


def test_run_without_end_is_an_aborted_run(book):
    begin = _run(book, "run_begin", "sweep-1", "sweep")
    assert ledger.last_runs(book)["sweep"].finish is None
    assert ledger.last_runs(book)["sweep"].begin == begin


def test_end_belongs_to_the_run_id_not_to_the_type(book):
    _run(book, "run_begin", "sweep-1", "sweep")
    _run(book, "run_begin", "poll-1", "poll")
    end_poll = _run(book, "run_finish", "poll-1")
    runs = ledger.last_runs(book)
    assert runs["sweep"].finish is None
    assert runs["poll"].finish == end_poll


def test_runs_without_run_type_do_not_count(book):
    _run(book, "run_begin", "ki-1", None, process="ai")
    assert ledger.last_runs(book) == {}


def test_run_types_of_all_processes_stand_side_by_side(book):
    ai = _run(book, "run_begin", "ki-1", "ai_round", process="ai")
    sweep = _run(book, "run_begin", "sweep-1", "sweep")
    runs = ledger.last_runs(book)
    assert runs["ai_round"].begin == ai
    assert runs["sweep"].begin == sweep


# --- Last read attempts ---------------------------------------------------------------------


def _attempt(book, kind, result, rel_path="a.pdf"):
    unit = domain.AttemptFile(rel_path=rel_path, checksum="p")
    attempt = ledger.attempt_begin(book, kind=kind, dossier_id="akte-1", run="sweep-1", unit=unit)
    if result is not None:
        ledger.attempt_finish(book, attempt.id, result)
    return attempt


def test_without_attempts_nothing_was_read(book):
    assert ledger.last_reading(book, 10) == (0, 0)


def test_read_and_deep_scan_count_failed_are_error_and_timeout(
    book,
):
    _attempt(book, "read", "ok")
    _attempt(book, "depth", "ok")
    _attempt(book, "read", "error")
    _attempt(book, "read", "timeout")
    _attempt(book, "depth", "error")
    _attempt(book, "depth", "timeout")
    assert ledger.last_reading(book, 10) == (6, 4)


def test_environment_and_open_attempts_do_not_count(book):
    _attempt(book, "read", "environment")
    _attempt(book, "depth", None)
    _attempt(book, "read", "ok")
    assert ledger.last_reading(book, 10) == (1, 0)


def test_other_types_do_not_count(book):
    case = ledger.attempt_begin(
        book,
        kind="case",
        dossier_id="akte-1",
        run="sweep-1",
        unit=domain.AttemptCase(folder_name="1370_Halle_Nord", state="s"),
    )
    ledger.attempt_finish(book, case.id, "error")
    ai = ledger.attempt_begin(
        book,
        kind="ai",
        dossier_id="akte-1",
        run="ki-1",
        unit=domain.AttemptAi(step=domain.AiStep.DOCUMENTS, inputs="e"),
    )
    ledger.attempt_finish(book, ai.id, "timeout")
    assert ledger.last_reading(book, 10) == (0, 0)


def test_only_the_last_ones_count(book, fake_clock):
    for number in range(3):
        _attempt(book, "read", "error", rel_path=f"old{number}.pdf")
    fake_clock.before_places(timedelta(days=30))
    for number in range(2):
        _attempt(book, "read", "ok", rel_path=f"new{number}.pdf")
    assert ledger.last_reading(book, 2) == (2, 0)
    assert ledger.last_reading(book, 3) == (3, 1)
    assert ledger.last_reading(book, 100) == (5, 3)


def test_an_open_attempt_counts_with_its_end(book):
    attempt = _attempt(book, "read", None)
    _attempt(book, "read", "ok", rel_path="b.pdf")
    assert ledger.last_reading(book, 10) == (1, 0)
    ledger.attempt_finish(book, attempt.id, "error")
    assert ledger.last_reading(book, 10) == (2, 1)


def test_queries_do_not_change_the_ledger(book):
    _attempt(book, "read", "error")
    _run(book, "run_begin", "sweep-1", "sweep")
    _fault(book, DETECT, "round", "x")
    beforehand = (ledger.attempts(book), ledger.events(book))
    ledger.fault_event(book)
    ledger.last_runs(book)
    ledger.last_reading(book, 10)
    assert (ledger.attempts(book), ledger.events(book)) == beforehand
