"""Tests for `tasks.circuit_breakers`: AI faults, the situation at the start of a round,
circuit breaker 2.

Cases of the circuit breakers and the AI triggers of the faults (quota calculator), with the
test connector `example`. What a single session makes of it (attempt, "Hallo")
is checked by `test_ai_session.py`.
"""

import dataclasses
import logging
from datetime import datetime, timedelta

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock
from vbkb.config import settings
from vbkb.rules import fault_state
from vbkb.storage import ledger
from vbkb.tasks import circuit_breakers, faults

START = datetime(2026, 11, 23, 10, 0)
UNTIL = datetime(2026, 11, 23, 14, 0)
TRIGGER = domain.FaultTrigger
CATEGORY = domain.AiCategory
STEP = domain.AiStep
OTHER_STEPS = [STEP.DOCUMENTS, STEP.PARTIES, STEP.FINDINGS, STEP.CALIBRATION]
RESULT = domain.Result
CONDITION = circuit_breakers.Condition
AI = domain.Process.AI
RUN = "ki_runde-20261123T100000-abcdef"
# Dossier IDs differ from the names: The fault names the names.
NAMES = {
    "id-3301": "3301 Erste Akte",
    "id-3302": "3302 Zweite Akte",
    "id-3303": "3303 Dritte Akte",
    "id-3304": "3304 Vierte Akte",
}


def _name(dossier_id: str) -> str:
    return NAMES[dossier_id]


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def round_(tmp_path, fake_clock):
    locations = test_locations.fresh_locations(tmp_path, example=False)
    start = settings.start(locations.config)
    state = settings.for_round(start, addons=connector_example.SETTINGS)
    yield state
    ledger.close(ledger.open_ledger(start.log_folder))


@pytest.fixture
def book(round_):
    return ledger.open_ledger(round_.start.log_folder)


def _attempt(book, dossier, step, result, *, inputs="e1", run=RUN):
    entry = ledger.attempt_begin(
        book,
        kind=domain.AttemptType.AI,
        dossier_id=dossier,
        run=run,
        unit=domain.AttemptAi(step=step, inputs=inputs),
    )
    if result is not None:
        ledger.attempt_finish(book, entry.id, result, f"{result}: vorgegeben")
    return entry.id


def _failed(book, dossier, step=STEP.INITIAL_FILL):
    return _attempt(book, dossier, step, RESULT.ERROR)


def _open(book):
    return fault_state.open_ones(ledger.fault_event(book))


def _sequence(book):
    return circuit_breakers.sequence_check(book, names=_name)


def _excused(book):
    return circuit_breakers.excused(
        ledger.attempts(book, types=[domain.AttemptType.AI]),
        ledger.once_more_lines(book),
        ledger.fault_event(book),
    )


# --- Situation at the start of a round ---------------------------------------------------------


def test_without_fault_free(round_, book):
    situation = circuit_breakers.situation(round_, book, connector_example.CONNECTOR)
    assert situation == circuit_breakers.Situation(condition=CONDITION.FREE)
    assert not situation.hello


def test_without_connector_ai_switched_off(round_, book):
    """Without a connector the AI is switched off, without a fault."""
    situation = circuit_breakers.situation(round_, book, None)
    assert situation.condition is CONDITION.DISABLED and not situation.hello
    assert _open(book) == {}


def test_ai_off_open_is_switched_off_without_hallo(round_, book):
    """Circuit breaker 2 open → the round does not work, no "Hallo" (only by hand)."""
    faults.ai_notify(book, process=AI, trigger=TRIGGER.AI_FROM, text="drei Akten")
    faults.ai_notify(book, process=AI, trigger=TRIGGER.HALTED, text="keine Antwort")
    situation = circuit_breakers.situation(round_, book, connector_example.CONNECTOR)
    assert (situation.condition, situation.hello, situation.reason) == (
        CONDITION.DISABLED,
        False,
        "drei Akten",
    )


@pytest.mark.parametrize("trigger", [TRIGGER.QUOTA, TRIGGER.PRECHECK, TRIGGER.ROUND])
def test_other_faults_do_not_shut_the_ai_down(round_, book, trigger):
    ledger.event_enter(book, process=AI, event=domain.Event.FAULT_DETECT, trigger=trigger, text="x")
    situation = circuit_breakers.situation(round_, book, connector_example.CONNECTOR)
    assert set(_open(book)) == {trigger}
    assert situation == circuit_breakers.Situation(condition=CONDITION.FREE)


def test_halted_without_wait_time_unreachable_with_hallo(round_, book):
    """Circuit breaker 1 open, the connector names no wait time → "nicht
    erreichbar", "Hallo"."""
    faults.ai_notify(book, process=AI, trigger=TRIGGER.HALTED, text="keine Antwort")
    situation = circuit_breakers.situation(round_, book, connector_example.CONNECTOR)
    assert situation == circuit_breakers.Situation(
        condition=CONDITION.NOT_REACHABLE, hello=True, reason="keine Antwort"
    )


def test_halted_with_known_wait_time_waits_without_hallo(round_, book):
    """If the connector knows the end, it says "wartet … bis" and no "Hallo" before it."""
    faults.ai_notify(book, process=AI, trigger=TRIGGER.HALTED, text="Limit")
    connector = connector_example.connector(no=True, until=UNTIL, reason="Anbieter lehnt ab")
    situation = circuit_breakers.situation(round_, book, connector)
    assert situation == circuit_breakers.Situation(
        condition=CONDITION.WAIT, until=UNTIL, reason="Anbieter lehnt ab"
    )


def test_situation_asks_the_connector_like_a_hallo(round_, book):
    """It asks for the category request with size and task type of the "Hallo"; nothing starts."""
    faults.ai_notify(book, process=AI, trigger=TRIGGER.HALTED, text="x")
    question = []

    def may_launch(state, category, size, task_type):
        question.append((category, size, task_type))
        return domain.AiRelease(allowed=True)

    connector = dataclasses.replace(connector_example.CONNECTOR, may_launch=may_launch)
    circuit_breakers.situation(round_, book, connector)
    assert question == [(CATEGORY.REQUEST, circuit_breakers.HELLO_KB, "hello")]
    assert circuit_breakers.HELLO == domain.AiJob(task_type="hello", text="Hallo")


def test_without_fault_the_connector_is_not_asked(round_, book):
    def may_launch(state, category, size, task_type):
        raise AssertionError("nicht fragen")

    connector = dataclasses.replace(connector_example.CONNECTOR, may_launch=may_launch)
    assert circuit_breakers.situation(round_, book, connector).condition is CONDITION.FREE


def test_logged_out_stays_logged_out_even_with_wait_time(round_, book):
    """ "abgemeldet" is a state of its own (waiting does not help); "Hallo" only if
    the connector allows it."""
    faults.ai_notify(book, process=AI, trigger=TRIGGER.LOGOUT, text="Anmeldung")
    free = circuit_breakers.situation(round_, book, connector_example.CONNECTOR)
    assert (free.condition, free.hello) == (CONDITION.LOGOUT, True)
    no = circuit_breakers.situation(round_, book, connector_example.connector(no=True, until=UNTIL))
    assert (no.condition, no.hello, no.until) == (CONDITION.LOGOUT, False, UNTIL)


# --- Circuit breaker 1: halted and free again --------------------------------------------------


def test_halted_names_the_dossier_not_the_dossier_id(book):
    """Fault "angehalten"."""
    event = circuit_breakers.halted(book, dossier="3301 Erste Akte", reason="keine Antwort")
    assert event is not None and event.process is AI
    fault = _open(book)[TRIGGER.HALTED]
    assert fault.text == "3301 Erste Akte: keine Antwort"
    assert "id-3301" not in fault.text


def test_halted_without_dossier_and_without_reason(book):
    circuit_breakers.halted(book, dossier=None, reason=None)
    assert _open(book)[TRIGGER.HALTED].text == "ohne Angabe"


def test_halted_opens_only_once(book, fake_clock):
    circuit_breakers.halted(book, dossier="3301 Erste Akte", reason="keine Antwort")
    fake_clock.before_places(timedelta(minutes=5))
    assert circuit_breakers.halted(book, dossier="3301 Erste Akte", reason="keine Antwort") is None
    assert _open(book)[TRIGGER.HALTED].since == START


def test_halted_keeps_its_first_text(book, fake_clock):
    """Several sessions that fail at the same time report one fault, with the first text."""
    circuit_breakers.halted(book, dossier="3301 Erste Akte", reason="keine Antwort")
    fake_clock.before_places(timedelta(minutes=5))
    assert circuit_breakers.halted(book, dossier="3302 Zweite Akte", reason="Limit") is None
    fault = _open(book)[TRIGGER.HALTED]
    assert (fault.since, fault.text) == (START, "3301 Erste Akte: keine Antwort")
    assert len(ledger.fault_event(book)) == 1


def test_ai_answers_closes_halted_and_logged_out_not_ai_off(book):
    for trigger in (TRIGGER.HALTED, TRIGGER.LOGOUT, TRIGGER.AI_FROM):
        faults.ai_notify(book, process=AI, trigger=trigger, text="x")
    circuit_breakers.ai_answer(book)
    assert set(_open(book)) == {TRIGGER.AI_FROM}


# --- Circuit breaker 2: three dossiers in a row ------------------------------------------------


def test_three_dossiers_in_a_row_switch_off_with_names(book, caplog):
    """Fault "KI abgeschaltet" with the names of the three dossiers, never the
    dossier IDs."""
    _failed(book, "id-3301")
    assert _sequence(book) is None
    _failed(book, "id-3302", STEP.UPDATE)
    assert _sequence(book) is None
    _failed(book, "id-3303", STEP.REFILL)
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert _sequence(book) == ("id-3301", "id-3302", "id-3303")
    assert "AI disabled after 3 failed dossiers in a row: id-3301, id-3302, id-3303" in caplog.text
    assert "hintereinander" not in caplog.text
    fault = _open(book)[TRIGGER.AI_FROM]
    assert fault.text == (
        "drei Akten hintereinander gescheitert: 3301 Erste Akte, 3302 Zweite Akte, 3303 Dritte Akte"
    )
    assert "id-" not in fault.text


def test_timeout_counts_too(book):
    _attempt(book, "id-3301", STEP.INITIAL_FILL, RESULT.TIMEOUT)
    _failed(book, "id-3302")
    _attempt(book, "id-3303", STEP.UPDATE, RESULT.TIMEOUT)
    assert _sequence(book) == ("id-3301", "id-3302", "id-3303")


def test_the_same_dossier_three_times_is_no_sequence(book):
    for _ in range(3):
        _failed(book, "id-3301")
    _failed(book, "id-3302")
    assert _sequence(book) is None
    assert _open(book) == {}


def test_key_facts_count_for_the_circuit_breaker(book):
    """Key facts count for circuit breaker 2: three dossiers whose key facts fail."""
    for dossier in ("id-3301", "id-3302", "id-3303"):
        _failed(book, dossier, STEP.KEY_FACTS)
    assert _sequence(book) == ("id-3301", "id-3302", "id-3303")


@pytest.mark.parametrize(
    "step",
    [STEP.INITIAL_FILL, STEP.UPDATE, STEP.REFILL, STEP.KEY_FACTS],
)
def test_ok_of_a_dossier_step_ends_the_sequence(book, step):
    """Only the last `ok` of a dossier session counts, key facts included."""
    _failed(book, "id-3301")
    _failed(book, "id-3302")
    _attempt(book, "id-3304", step, RESULT.OK)
    _failed(book, "id-3303")
    assert _sequence(book) is None


@pytest.mark.parametrize("step", OTHER_STEPS)
def test_ok_of_another_kind_in_between_does_not_interrupt(book, step):
    """An `ok` of another kind in between does not interrupt the count: documents, parties do not
    reset."""
    _failed(book, "id-3301")
    _attempt(book, "id-3304", step, RESULT.OK)
    _failed(book, "id-3302")
    _failed(book, "id-3303")
    assert _sequence(book) == ("id-3301", "id-3302", "id-3303")


@pytest.mark.parametrize("step", OTHER_STEPS)
def test_other_kinds_do_not_trigger(book, step):
    for dossier in ("id-3301", "id-3302", "id-3303"):
        _failed(book, dossier, step)
    assert _sequence(book) is None


def test_environment_and_open_attempts_neither_count_nor_reset(book):
    _failed(book, "id-3301")
    _attempt(book, "id-3304", STEP.INITIAL_FILL, RESULT.ENVIRONMENT)
    _attempt(book, "id-3304", STEP.INITIAL_FILL, None)
    _failed(book, "id-3302")
    assert _sequence(book) is None
    _failed(book, "id-3303")
    assert _sequence(book) == ("id-3301", "id-3302", "id-3303")


def test_request_before_does_not_trigger(book):
    """A failed request before does not count towards the sequence."""
    ledger.once_more_enter(book, dossier_id="id-3304", who="PC-1", request="anf-1.json")
    _failed(book, "id-3304")
    _failed(book, "id-3301")
    _failed(book, "id-3302")
    assert _sequence(book) is None
    _failed(book, "id-3303")
    assert _sequence(book) == ("id-3301", "id-3302", "id-3303")


def test_request_does_not_count_until_the_ok_of_its_dossier_session(book):
    """The sequence of a request (key facts, dossier session) does not count; after the
    `ok` of its dossier session the dossier counts again."""
    ledger.once_more_enter(book, dossier_id="id-3304", who="PC-1", request="anf-1.json")
    _failed(book, "id-3304", STEP.KEY_FACTS)
    _attempt(book, "id-3304", STEP.INITIAL_FILL, RESULT.OK)
    _failed(book, "id-3304", STEP.UPDATE)
    _failed(book, "id-3301")
    _failed(book, "id-3302")
    assert _sequence(book) == ("id-3304", "id-3301", "id-3302")


def test_retry_by_hand_is_no_request(book):
    ledger.once_more_enter(book, dossier_id="id-3304", who="von Hand")
    for dossier in ("id-3304", "id-3301", "id-3302"):
        _failed(book, dossier)
    assert _sequence(book) == ("id-3304", "id-3301", "id-3302")


def test_open_circuit_breaker_is_not_reported_anew(book):
    for dossier in ("id-3301", "id-3302", "id-3303"):
        _failed(book, dossier)
    _sequence(book)
    _failed(book, "id-3304")
    assert _sequence(book) is None
    detect = [e for e in ledger.fault_event(book) if e.trigger is TRIGGER.AI_FROM]
    assert len(detect) == 1


# --- Several sessions at the same time ---------------------------------------------------------


def _finish(book, fake_clock, attempt_id, result=RESULT.ERROR):
    """Ends an open attempt one minute later."""
    fake_clock.before_places(timedelta(minutes=1))
    ledger.attempt_finish(book, attempt_id, result, f"{result}: vorgegeben")


def _begin(book, *dossiers):
    return [_attempt(book, dossier, STEP.INITIAL_FILL, None) for dossier in dossiers]


@pytest.mark.parametrize("with_ok", [True, False])
def test_in_a_row_goes_by_the_end(book, fake_clock, with_ok):
    """The end of the attempts decides: D begins last, but its `ok` lies between the failures of
    A and B and that of C."""
    a, b, c, d = _begin(book, "id-3301", "id-3302", "id-3303", "id-3304")
    _finish(book, fake_clock, b)
    _finish(book, fake_clock, a)
    if with_ok:
        _finish(book, fake_clock, d, RESULT.OK)
    _finish(book, fake_clock, c)
    assert _sequence(book) == (None if with_ok else ("id-3302", "id-3301", "id-3303"))


def test_ok_that_began_first_and_ends_last_ends_the_sequence(book, fake_clock):
    [ok] = _begin(book, "id-3304")
    for dossier in ("id-3301", "id-3302", "id-3303"):
        _failed(book, dossier)
    _finish(book, fake_clock, ok, RESULT.OK)
    assert _sequence(book) is None


def test_attempt_still_running_at_the_switch_off_counts_for_the_next_sequence(book, fake_clock):
    running, *three = _begin(book, "id-3304", "id-3301", "id-3302", "id-3303")
    for attempt_id in three:
        _finish(book, fake_clock, attempt_id)
    assert _sequence(book) == ("id-3301", "id-3302", "id-3303")
    _finish(book, fake_clock, running)
    assert _sequence(book) is None
    circuit_breakers.again_enabled(book)
    _failed(book, "id-3301")
    assert _sequence(book) is None
    _failed(book, "id-3302")
    assert _sequence(book) == ("id-3304", "id-3301", "id-3302")


def test_excused_are_exactly_those_that_triggered(book, fake_clock):
    """Neither the failure before the last `ok` nor the one that ended after the switch-off is
    excused, whatever the order in which they began."""
    late, a, b, c, beforehand, ok = _begin(
        book, "id-3304", "id-3301", "id-3302", "id-3303", "id-3304", "id-3304"
    )
    _finish(book, fake_clock, beforehand)
    _finish(book, fake_clock, ok, RESULT.OK)
    for attempt_id in (c, a, b):
        _finish(book, fake_clock, attempt_id)
    assert _sequence(book) == ("id-3303", "id-3301", "id-3302")
    assert _excused(book) == {a, b, c}
    _finish(book, fake_clock, late)
    assert _excused(book) == {a, b, c}


# --- The three do not count; switched on again by hand -----------------------------------------


def test_sequence_is_excused_before_and_ok_stay(book):
    """The failures of the sequence do
    not count; the ones before and the `ok` stay."""
    beforehand = _failed(book, "id-3301")
    ok = _attempt(book, "id-3304", STEP.INITIAL_FILL, RESULT.OK)
    sequence = [_failed(book, dossier) for dossier in ("id-3301", "id-3302", "id-3303")]
    assert _excused(book) == frozenset()
    _sequence(book)
    excused = _excused(book)
    assert excused == frozenset(sequence)
    assert beforehand not in excused and ok not in excused


def test_request_in_the_sequence_stays_counted(book):
    ledger.once_more_enter(book, dossier_id="id-3304", who="PC-1", request="anf-1.json")
    request = _failed(book, "id-3304")
    sequence = [_failed(book, dossier) for dossier in ("id-3301", "id-3302", "id-3303")]
    _sequence(book)
    assert _excused(book) == frozenset(sequence)
    assert request not in _excused(book)


def test_switch_on_again_by_hand_names_the_dossiers(book):
    """`--ai-reenable` switches the AI on again and names the dossiers."""
    for dossier in ("id-3301", "id-3302", "id-3303"):
        _failed(book, dossier)
    _sequence(book)
    text = circuit_breakers.again_enabled(book)
    assert text == (
        "drei Akten hintereinander gescheitert: 3301 Erste Akte, 3302 Zweite Akte, 3303 Dritte Akte"
    )
    assert _open(book) == {}
    [past] = [e for e in ledger.fault_event(book) if e.event is domain.Event.FAULT_PAST]
    assert past.process is domain.Process.HAND
    assert circuit_breakers.again_enabled(book) is None


def test_after_switching_on_again_the_sequence_starts_anew(book):
    """The excused three do not count for the next sequence; three new ones are needed."""
    for dossier in ("id-3301", "id-3302", "id-3303"):
        _failed(book, dossier)
    _sequence(book)
    circuit_breakers.again_enabled(book)
    _failed(book, "id-3301")
    _failed(book, "id-3302")
    assert _sequence(book) is None
    _failed(book, "id-3304")
    assert _sequence(book) == ("id-3301", "id-3302", "id-3304")
    assert len(_excused(book)) == 6


# --- AI quota calculator faulty (core side of the refusal) --------------------------------


def _quota_broken(connector=connector_example.CONNECTOR):
    def may_launch(state, category, size, task_type):
        raise ZeroDivisionError("division by zero")

    return dataclasses.replace(connector, may_launch=may_launch)


def test_quota_error_request_starts(round_, book):
    """An error in the quota calculator does not hold up a request; the fault "quota" is open
    with text `<type>: <text>`."""
    awake = circuit_breakers.protected(book, _quota_broken())
    release = awake.may_launch(round_, CATEGORY.REQUEST, 10, None)
    assert release == domain.AiRelease(allowed=True)
    assert _open(book)[TRIGGER.QUOTA].text == "ZeroDivisionError: division by zero"


@pytest.mark.parametrize("category", [CATEGORY.MAINTENANCE, CATEGORY.LEGACY])
def test_quota_error_upkeep_and_backlog_wait(round_, book, category):
    """On a quota calculator error upkeep and backlog wait with reason "quota calculator faulty
    (…)", without a time (the round asks again after the recheck deadline)."""
    awake = circuit_breakers.protected(book, _quota_broken())
    release = awake.may_launch(round_, category, 10, None)
    assert release == domain.AiRelease(
        allowed=False, reason="Kontingentrechner gestört (ZeroDivisionError: division by zero)"
    )
    assert TRIGGER.QUOTA in _open(book)


def test_quota_error_opens_only_once(round_, book, fake_clock):
    awake = circuit_breakers.protected(book, _quota_broken())
    for category in (CATEGORY.MAINTENANCE, CATEGORY.REQUEST, CATEGORY.LEGACY):
        awake.may_launch(round_, category, 10, None)
        fake_clock.before_places(timedelta(minutes=30))
    detect = [e for e in ledger.fault_event(book) if e.trigger is TRIGGER.QUOTA]
    assert [e.event for e in detect] == [domain.Event.FAULT_DETECT]


def test_quota_ok_again_closes_only_for_upkeep_or_backlog(round_, book):
    """If the quota calculator calculates again for upkeep or backlog, the fault closes; a
    calculation for a request does not close it."""
    circuit_breakers.protected(book, _quota_broken()).may_launch(
        round_, CATEGORY.MAINTENANCE, 10, None
    )
    awake = circuit_breakers.protected(book, connector_example.CONNECTOR)
    assert awake.may_launch(round_, CATEGORY.REQUEST, 10, None).allowed
    assert TRIGGER.QUOTA in _open(book)
    assert awake.may_launch(round_, CATEGORY.LEGACY, 10, None).allowed
    assert _open(book) == {}


def test_quota_refusal_stays_unchanged(round_, book):
    connector = connector_example.connector(no=True, until=UNTIL, reason="full")
    awake = circuit_breakers.protected(book, connector)
    assert awake.may_launch(round_, CATEGORY.MAINTENANCE, 10, None) == domain.AiRelease(
        allowed=False, until=UNTIL, reason="full"
    )
    assert awake.name == connector.name and awake.launch is connector.launch


def test_guard_without_connector_is_no_connector(book):
    assert circuit_breakers.protected(book, None) is None


def test_base_exception_in_the_quota_calculator_passes_through(round_, book):
    def may_launch(state, category, size, task_type):
        raise KeyboardInterrupt

    connector = dataclasses.replace(connector_example.CONNECTOR, may_launch=may_launch)
    with pytest.raises(KeyboardInterrupt):
        circuit_breakers.protected(book, connector).may_launch(
            round_, CATEGORY.MAINTENANCE, 10, None
        )
    assert _open(book) == {}
