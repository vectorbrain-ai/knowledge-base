"""Tests for `tasks.faults`: faults in the system log and the suspicion of encryption.

A change appears exactly once in the system log (detected, changed, over); the same state writes
nothing. The suspicion compares the share of failed ones among the last read attempts with the
limit.
"""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock
from vbkb.rules import fault_state
from vbkb.storage import ledger
from vbkb.tasks import faults

START = datetime(2026, 10, 5, 9, 55, 0)
TRIGGER = domain.FaultTrigger
EVENT = domain.Event
PROCESS = domain.Process.SERVICE
SUSPICION = {"last": 10, "share_percent": 20}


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


def _notify(book, trigger, text):
    return faults.notify(book, process=PROCESS, trigger=trigger, text=text)


def _close(book, trigger):
    return faults.close(book, process=PROCESS, trigger=trigger)


def _suspicion(book):
    return faults.suspicion_check(book, process=PROCESS, **SUSPICION)


def _events(book):
    return [(e.event, e.trigger, e.text) for e in ledger.fault_event(book)]


def _swap(book):
    return [event for event, _, _ in _events(book)]


def _failed(book, number, result="error", kind="read"):
    """A read attempt on the file `nummer` that ends with `ergebnis`."""
    attempt = ledger.attempt_begin(
        book,
        kind=kind,
        dossier_id="A1",
        run="poll-20261005T095500-abcdef",
        unit=domain.AttemptFile(rel_path=f"Ordner/file{number}.pdf", checksum=f"total{number}"),
    )
    ledger.attempt_finish(book, attempt.id, result, "broken")


def _open(book):
    return fault_state.open_ones(ledger.fault_event(book))


# --- Open, change, close -----------------------------------------------------------------------


def test_report_opens_with_detected_and_text(book):
    event = _notify(book, TRIGGER.ROUND, "OSError: kein Speicherplatz")
    assert event is not None
    assert event.event is EVENT.FAULT_DETECT
    assert event.process is PROCESS
    assert _open(book)[TRIGGER.ROUND].text == "OSError: kein Speicherplatz"


def test_same_error_ten_rounds_one_entry(book, fake_clock):
    for _ in range(10):
        _notify(book, TRIGGER.PRECHECK, "Gedächtnis: nicht erreichbar")
        fake_clock.before_places(timedelta(minutes=5))
    assert _events(book) == [(EVENT.FAULT_DETECT, TRIGGER.PRECHECK, "Gedächtnis: nicht erreichbar")]


def test_other_text_is_changed_and_keeps_the_start(book, fake_clock):
    _notify(book, TRIGGER.PRECHECK, "ein Laufwerk")
    fake_clock.before_places(timedelta(minutes=5))
    event = _notify(book, TRIGGER.PRECHECK, "zwei Laufwerke")
    assert event is not None
    assert event.event is EVENT.FAULT_CHANGE
    fault = _open(book)[TRIGGER.PRECHECK]
    assert (fault.since, fault.text) == (START, "zwei Laufwerke")


def test_closing_writes_over_once(book):
    _notify(book, TRIGGER.ROUND, "Fehler")
    event = _close(book, TRIGGER.ROUND)
    assert event is not None
    assert event.event is EVENT.FAULT_PAST
    assert _close(book, TRIGGER.ROUND) is None
    assert _open(book) == {}
    assert _swap(book) == [EVENT.FAULT_DETECT, EVENT.FAULT_PAST]


def test_closing_without_open_fault_writes_nothing(book):
    assert _close(book, TRIGGER.ROUND) is None
    assert _events(book) == []


def test_after_over_the_same_kind_is_a_new_fault_again(book, fake_clock):
    _notify(book, TRIGGER.ROUND, "Fehler")
    _close(book, TRIGGER.ROUND)
    fake_clock.before_places(timedelta(hours=1))
    event = _notify(book, TRIGGER.ROUND, "Fehler")
    assert event is not None
    assert event.event is EVENT.FAULT_DETECT
    assert _open(book)[TRIGGER.ROUND].since == START + timedelta(hours=1)


def test_triggers_are_independent(book):
    _notify(book, TRIGGER.ROUND, "Fehler")
    _notify(book, TRIGGER.PRECHECK, "rel_path")
    _close(book, TRIGGER.ROUND)
    assert set(_open(book)) == {TRIGGER.PRECHECK}


@pytest.mark.parametrize("trigger", ["connector", "quota", "ai_from", "logout", "halted"])
def test_triggers_of_later_batches_do_not_belong_here(book, trigger):
    with pytest.raises(ValueError):
        _notify(book, trigger, "x")
    with pytest.raises(ValueError):
        _close(book, trigger)
    assert _events(book) == []


def test_unknown_trigger_is_an_error(book):
    with pytest.raises(ValueError):
        _notify(book, "gives_it_not", "x")


# --- AI triggers: the AI process opens and closes them through its own calls -------------------

AI = domain.Process.AI


@pytest.mark.parametrize("trigger", ["logout", "halted", "ai_from", "quota"])
def test_ai_triggers_open_change_close(book, fake_clock, trigger):
    event = faults.ai_notify(book, process=AI, trigger=trigger, text="only_then")
    assert event is not None and event.event is EVENT.FAULT_DETECT
    assert event.process is AI
    assert faults.ai_notify(book, process=AI, trigger=trigger, text="only_then") is None
    fake_clock.before_places(timedelta(minutes=5))
    change = faults.ai_notify(book, process=AI, trigger=trigger, text="then")
    assert change is not None and change.event is EVENT.FAULT_CHANGE
    assert _open(book)[TRIGGER(trigger)].since == START
    past = faults.ai_close(book, process=AI, trigger=trigger)
    assert past is not None and past.event is EVENT.FAULT_PAST
    assert faults.ai_close(book, process=AI, trigger=trigger) is None
    assert _open(book) == {}


def test_quota_error_opens_only_once(book, fake_clock):
    """Repeated quota calculator errors open the fault only once."""
    for _ in range(5):
        faults.ai_notify(book, process=AI, trigger="quota", text="ZeroDivisionError: x")
        fake_clock.before_places(timedelta(minutes=5))
    assert _events(book) == [(EVENT.FAULT_DETECT, TRIGGER.QUOTA, "ZeroDivisionError: x")]


def test_ai_from_closes_by_hand(book):
    """ "KI abgeschaltet" is lifted only by a person (`--ai-reenable`): process `hand`."""
    faults.ai_notify(book, process=AI, trigger="ai_from", text="drei Akten")
    past = faults.ai_close(book, process=domain.Process.HAND, trigger="ai_from")
    assert past is not None and past.process is domain.Process.HAND


@pytest.mark.parametrize("trigger", ["precheck", "round", "encryption", "connector"])
def test_ai_calls_take_only_ai_triggers(book, trigger):
    """One place per fault: triggers of the service and "KI-Anschluss meldet eine Störung"
    do not go through the AI calls."""
    with pytest.raises(ValueError):
        faults.ai_notify(book, process=AI, trigger=trigger, text="x")
    with pytest.raises(ValueError):
        faults.ai_close(book, process=AI, trigger=trigger)
    assert _events(book) == []


def test_ai_triggers_leave_other_faults_alone(book):
    _notify(book, TRIGGER.ROUND, "Fehler")
    faults.ai_notify(book, process=AI, trigger="halted", text="keine Antwort")
    faults.ai_close(book, process=AI, trigger="halted")
    assert set(_open(book)) == {TRIGGER.ROUND}


def test_round_since_and_fixed_survive_restart(tmp_path, fake_clock):
    folder = tmp_path / "log"
    folder.mkdir()
    first = ledger.open_ledger(folder)
    _notify(first, TRIGGER.ROUND, "OSError: kein Speicherplatz")
    ledger.close(first)
    fake_clock.before_places(timedelta(minutes=5))
    secondary = ledger.open_ledger(folder)
    try:
        assert _open(secondary)[TRIGGER.ROUND].since == START
        _close(secondary, TRIGGER.ROUND)
        fix = fault_state.finish(ledger.fault_event(secondary), START)
        assert [(b.begin, b.end) for b in fix] == [(START, START + timedelta(minutes=5))]
    finally:
        ledger.close(secondary)


# --- Suspicion of encryption -------------------------------------------------------------------


def _was_read(book, ok=0, error=0, kind="read", starting_at=0):
    """`ok` successful, then `fehler` failed read attempts, each its own file from number `ab`."""
    for number in range(starting_at, starting_at + ok):
        _failed(book, number, "ok", kind=kind)
    for number in range(starting_at + ok, starting_at + ok + error):
        _failed(book, number, kind=kind)


def _warning(share, count, last=10):
    return (
        f"Verdacht auf Verschlüsselung (Ransomware): {share} % der letzten {last} "
        f"gelesenen Dateien nicht lesbar ({count})"
    )


def _check(book, **values):
    return faults.suspicion_check(book, process=PROCESS, **{**SUSPICION, **values})


def test_below_the_share_no_fault(book):
    _was_read(book, ok=9, error=1)
    assert _suspicion(book) == 1
    assert _events(book) == []


def test_exactly_at_the_share_no_fault(book):
    _was_read(book, ok=8, error=2)
    assert _suspicion(book) == 2
    assert _events(book) == []


def test_above_the_share_exactly_one_fault_with_share_and_count(book):
    _was_read(book, ok=7, error=3)
    assert _suspicion(book) == 3
    assert _suspicion(book) == 3
    assert _events(book) == [(EVENT.FAULT_DETECT, TRIGGER.ENCRYPTION, _warning("30", 3))]
    assert set(_open(book)) == {TRIGGER.ENCRYPTION}


def test_share_with_one_decimal_place(book):
    _was_read(book, ok=7, error=5)
    _check(book, last=12)
    assert _events(book)[0][2] == _warning("41,7", 5, last=12)


def test_as_long_as_there_are_fewer_attempts_nothing_is_checked(book):
    """A fresh ledger: even nothing but broken files is no suspicion yet."""
    _was_read(book, error=9)
    assert _suspicion(book) is None
    assert _events(book) == []


def test_only_the_last_attempts_count(book):
    """Older failures drop out of the window as soon as enough new ones are read, whenever."""
    _was_read(book, error=10)
    assert _suspicion(book) == 10
    _was_read(book, ok=9, starting_at=10)
    assert _suspicion(book) == 1
    assert _swap(book) == [EVENT.FAULT_DETECT, EVENT.FAULT_PAST]
    assert _open(book) == {}


def test_time_plays_no_role(book, fake_clock):
    _was_read(book, ok=7, error=3)
    fake_clock.before_places(timedelta(days=30))
    assert _suspicion(book) == 3
    assert set(_open(book)) == {TRIGGER.ENCRYPTION}


def test_count_changes_is_changed(book):
    _was_read(book, ok=7, error=3)
    _suspicion(book)
    _failed(book, 10, "timeout")
    _suspicion(book)
    assert _events(book) == [
        (EVENT.FAULT_DETECT, TRIGGER.ENCRYPTION, _warning("30", 3)),
        (EVENT.FAULT_CHANGE, TRIGGER.ENCRYPTION, _warning("40", 4)),
    ]
    assert _open(book)[TRIGGER.ENCRYPTION].since == START


def test_window_and_share_come_from_the_call(book):
    _was_read(book, ok=6, error=4)
    assert _check(book, share_percent=40) == 4
    assert _events(book) == []
    assert _check(book, last=11) is None
    assert _check(book, last=5) == 4
    assert _events(book) == [(EVENT.FAULT_DETECT, TRIGGER.ENCRYPTION, _warning("80", 4, last=5))]


def test_unchanged_unreadable_files_are_not_counted_again(book, fake_clock):
    # Two attempts per file, then it is no longer read: further rounds bring nothing new.
    _was_read(book, ok=6)
    for number in range(10, 12):
        _failed(book, number)
        _failed(book, number)
    first = _suspicion(book)
    for _ in range(5):
        fake_clock.before_places(timedelta(minutes=5))
        assert _suspicion(book) == first
    assert first == 4
    assert len(_events(book)) == 1


def test_environment_and_open_attempts_do_not_count(book):
    _was_read(book, ok=10)
    for number in range(10, 14):
        _failed(book, number, "environment")
    attempt = ledger.attempt_begin(
        book,
        kind="read",
        dossier_id="A1",
        run="poll-20261005T095500-abcdef",
        unit=domain.AttemptFile(rel_path="offen.pdf", checksum="x"),
    )
    assert attempt.end is None
    assert _suspicion(book) == 0
    assert _events(book) == []


def test_deep_scan_counts(book):
    _was_read(book, ok=6, error=4, kind="depth")
    assert _suspicion(book) == 4
    assert set(_open(book)) == {TRIGGER.ENCRYPTION}


def test_suspicion_leaves_other_faults_alone(book):
    _notify(book, TRIGGER.ROUND, "Fehler")
    _suspicion(book)
    assert set(_open(book)) == {TRIGGER.ROUND}


# --- Triggers of the alert: "KI-Anschluss meldet eine Störung" and "Mail nicht verschickt" -----


@pytest.mark.parametrize("trigger", ["connector", "mail"])
def test_alert_opens_changes_and_closes_its_triggers(book, fake_clock, trigger):
    def notify(text):
        return faults.alert_notify(book, process=PROCESS, trigger=trigger, text=text)

    detect = notify("only_then")
    assert detect is not None and detect.event is EVENT.FAULT_DETECT
    assert notify("only_then") is None
    fake_clock.before_places(timedelta(minutes=5))
    change = notify("then")
    assert change is not None and change.event is EVENT.FAULT_CHANGE
    assert _open(book)[TRIGGER(trigger)].since == START
    past = faults.alert_close(book, process=PROCESS, trigger=trigger)
    assert past is not None and past.event is EVENT.FAULT_PAST
    assert faults.alert_close(book, process=PROCESS, trigger=trigger) is None


@pytest.mark.parametrize("trigger", ["precheck", "round", "encryption", "quota"])
def test_alert_takes_only_its_triggers(book, trigger):
    """One place per fault: the alert opens only what belongs to it."""
    with pytest.raises(ValueError):
        faults.alert_notify(book, process=PROCESS, trigger=trigger, text="x")
    with pytest.raises(ValueError):
        faults.alert_close(book, process=PROCESS, trigger=trigger)
    assert _events(book) == []


@pytest.mark.parametrize("call", ["notify", "ai_notify"])
def test_mail_not_sent_does_not_go_through_the_other_calls(book, call):
    with pytest.raises(ValueError):
        getattr(faults, call)(book, process=PROCESS, trigger="mail", text="x")
    assert _events(book) == []
