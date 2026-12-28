"""Tests for `tasks.ai_session`: one AI job as an attempt of kind `ki`, the "Hallo" and the
counting with the excused failures of circuit breaker 2.

Cases of the AI session and of the circuit breakers (program error), with a connector that
delivers given answers in order (test connector `example`).
"""

import dataclasses
import threading
from datetime import datetime, timedelta

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock
from vbkb.config import settings
from vbkb.rules import fault_state
from vbkb.storage import ai_ledger, ledger
from vbkb.tasks import ai_call, ai_session, circuit_breakers

START = datetime(2026, 11, 23, 10, 0)
UNTIL = datetime(2026, 11, 23, 14, 0)
TRIGGER = domain.FaultTrigger
CATEGORY = domain.AiCategory
STEP = domain.AiStep
RESULT = domain.Result
ERROR_TYPE = domain.AiErrorType
OUTCOME = ai_call.Outcome
JOB = domain.AiJob(task_type="initial_fill", text="Schreib die Akte.")
NAMES = {
    "a00000003301": "3301 Erste Akte",
    "a00000003302": "3302 Zweite Akte",
    "a00000003303": "3303 Dritte Akte",
    "a00000003304": "3304 Vierte Akte",
}


def _run(number: int) -> str:
    return f"ki_runde-20261123T10{number:02d}00-abcdef"


FIRST_RUN = _run(0)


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


def _text(text: str = "Antwort") -> domain.AiAnswer:
    return domain.AiAnswer(text=text)


def _error(error_type: domain.AiErrorType, reason: str = "keine Antwort") -> domain.AiAnswer:
    return domain.AiAnswer(error_type=error_type, reason=reason)


def _connector(*answers, no: bool = False, until: datetime | None = None):
    """The test connector whose `launch` delivers the answers in order (an answer or a
    function of the job); plus the list of the jobs started."""
    remainder = list(answers)
    started: list[domain.AiJob] = []

    def launch(state, job):
        started.append(job)
        answer = remainder.pop(0)
        return answer(job) if callable(answer) else answer

    base = connector_example.connector(no=no, until=until, reason="Anbieter lehnt ab")
    return dataclasses.replace(base, launch=launch), started


def _session(
    round_,
    book,
    connector,
    *,
    dossier="a00000003301",
    step=STEP.INITIAL_FILL,
    category=CATEGORY.MAINTENANCE,
    run=FIRST_RUN,
    job=None,
    evaluate=None,
    names=NAMES.__getitem__,
):
    return ai_session.execute(
        round_,
        book,
        connector,
        dossier_id=dossier,
        step=step,
        inputs="e1",
        category=category,
        run=run,
        job=job or (lambda: JOB),
        evaluate=evaluate or (lambda text: f"was_read: {text}"),
        names=names,
    )


def _attempts(book):
    return ledger.attempts(book, types=[domain.AttemptType.AI])


def _open(book):
    return fault_state.open_ones(ledger.fault_event(book))


def _detect(book, trigger):
    return [
        e
        for e in ledger.fault_event(book)
        if e.trigger is trigger and e.event is domain.Event.FAULT_DETECT
    ]


def _tally(book, dossier="a00000003301", step=STEP.INITIAL_FILL):
    return ai_session.tally(book, dossier_id=dossier, unit=domain.AttemptAi(step=step, inputs="e1"))


# --- A session as an attempt -------------------------------------------------------------------


def test_success_records_ok_and_returns_the_value(round_, book):
    connector, started = _connector(_text("Inhalt"))
    session = _session(round_, book, connector, category=CATEGORY.REQUEST)
    assert (session.result, session.value, session.outcome) == (
        RESULT.OK,
        "was_read: Inhalt",
        OUTCOME.ANSWER,
    )
    assert session.circuit_breaker is None and not session.round_end
    assert started == [
        dataclasses.replace(JOB, dossier_id="a00000003301", category=CATEGORY.REQUEST, size_kb=1)
    ]
    [attempt] = _attempts(book)
    assert attempt.id == session.attempt_id
    assert (attempt.dossier_id, attempt.run, attempt.result) == (
        "a00000003301",
        FIRST_RUN,
        RESULT.OK,
    )
    assert attempt.unit == domain.AttemptAi(step=STEP.INITIAL_FILL, inputs="e1")


def test_job_is_built_inside_the_attempt_with_category_recorded(round_, book):
    """First the start is on disk, then the job is built; it is launched with dossier
    and category as the running session."""
    seen = {}

    def job():
        seen["open"] = [v.result for v in _attempts(book)]
        return JOB

    def answer(_job):
        [running] = ai_ledger.run_end(round_.start.work_dir)
        seen["running"] = (running.dossier_id, running.category)
        return _text()

    connector, _ = _connector(answer)
    _session(round_, book, connector, category=CATEGORY.LEGACY, job=job)
    assert seen == {"open": [None], "running": ("a00000003301", CATEGORY.LEGACY)}


def test_unreadable_state_is_failure(round_, book):
    """A read error on the dossier counts (not environment),
    without fault and without launch; the error goes to the caller."""
    connector, started = _connector()

    def job():
        raise OSError("state.json nicht lesbar")

    with pytest.raises(OSError):
        _session(round_, book, connector, job=job)
    [attempt] = _attempts(book)
    assert attempt.result is RESULT.ERROR
    assert attempt.reason == "OSError: state.json nicht lesbar"
    assert started == [] and _open(book) == {}
    assert _tally(book).unsuccessful == 1


@pytest.mark.parametrize(
    ("answer", "duration_s", "result"),
    [
        (_text(), 0, RESULT.OK),
        (_error(ERROR_TYPE.ENVIRONMENT), 0, RESULT.ENVIRONMENT),
        (_error(ERROR_TYPE.ENVIRONMENT), 7200, RESULT.ENVIRONMENT),
        (_error(ERROR_TYPE.QUOTA, "Limit"), 0, RESULT.ENVIRONMENT),
        (_error(ERROR_TYPE.JOB, "500 Fehler"), 0, RESULT.ERROR),
        (_error(ERROR_TYPE.JOB, "500 Fehler"), 7199, RESULT.ERROR),
        (_error(ERROR_TYPE.JOB, "Frist"), 7200, RESULT.TIMEOUT),
    ],
)
def test_classify(round_, book, fake_clock, answer, duration_s, result):
    """`classify`: limit, no answer, time without output (environment of the connector)
    never count; an error of the job after the deadline `ai.deadline_s` has passed
    is a timeout, otherwise a failure; good is ok."""

    def running(_job):
        fake_clock.before_places(timedelta(seconds=duration_s))
        return answer

    connector, _ = _connector(running)
    session = _session(round_, book, connector)
    assert session.result is result
    [attempt] = _attempts(book)
    assert attempt.result is result
    tally = result in (RESULT.ERROR, RESULT.TIMEOUT)
    assert _tally(book).unsuccessful == (1 if tally else 0)


def test_evaluation_failing_is_failure(round_, book):
    """An unusable answer (check of the task) is a failure of the unit."""

    def evaluate(text):
        raise domain.UnitError("Teil fehlt")

    connector, _ = _connector(_text())
    session = _session(round_, book, connector, evaluate=evaluate)
    assert (session.result, session.reason, session.circuit_breaker) == (
        RESULT.ERROR,
        "Teil fehlt",
        None,
    )
    assert _attempts(book)[0].reason == "UnitError: Teil fehlt"


def test_failure_without_stop_reason_lets_the_round_go_on(round_, book):
    """A failure (500) stops nothing."""
    connector, _ = _connector(_error(ERROR_TYPE.JOB, "500 interner Fehler"))
    session = _session(round_, book, connector, step=STEP.DOCUMENTS)
    assert session.result is RESULT.ERROR and not session.round_end
    assert _open(book) == {}


# --- Circuit breaker 1 -------------------------------------------------------------------------


def test_environment_opens_halted_with_the_dossier_name(round_, book):
    """No answer → fault "KI angehalten" with the name of the dossier, nothing
    counted, the round ends; the answer is not evaluated (the dossier stays
    unchanged)."""
    evaluated = []
    connector, _ = _connector(_error(ERROR_TYPE.ENVIRONMENT, "keine Antwort (Rückgabe 1)"))
    session = _session(round_, book, connector, evaluate=evaluated.append)
    assert (session.result, session.circuit_breaker) == (RESULT.ENVIRONMENT, TRIGGER.HALTED)
    assert session.round_end and evaluated == []
    fault = _open(book)[TRIGGER.HALTED]
    assert fault.text == "3301 Erste Akte: keine Antwort (Rückgabe 1)"
    assert "a00000003301" not in fault.text
    assert _tally(book).unsuccessful == 0


def test_limit_halts_at_once_nothing_stored(round_, book):
    """Limit → halt, nothing evaluated."""
    evaluated = []
    connector, _ = _connector(_error(ERROR_TYPE.QUOTA, "Limit: 5h"))
    session = _session(round_, book, connector, step=STEP.DOCUMENTS, evaluate=evaluated.append)
    assert (session.result, session.circuit_breaker) == (RESULT.ENVIRONMENT, TRIGGER.HALTED)
    assert session.round_end and evaluated == []


def test_connector_refusal_does_not_count_and_raises_no_fault(round_, book):
    """The connector says no → nothing starts, nothing counted, no fault, the
    round ends; the time goes to the request ("wartet … bis")."""
    connector, started = _connector(no=True, until=UNTIL)
    session = _session(round_, book, connector, category=CATEGORY.REQUEST)
    assert (session.result, session.outcome, session.until) == (
        RESULT.ENVIRONMENT,
        OUTCOME.WAIT,
        UNTIL,
    )
    assert session.round_end and session.circuit_breaker is None
    assert session.reason.startswith("wartet bis ")
    assert started == [] and _open(book) == {}
    assert _tally(book).unsuccessful == 0


def test_without_connector_switched_off_without_fault(round_, book):
    session = _session(round_, book, None)
    assert (session.result, session.outcome) == (RESULT.ENVIRONMENT, OUTCOME.DISABLED)
    assert session.round_end and _open(book) == {}


def test_environment_from_the_task_is_no_circuit_breaker(round_, book):
    """Environment that does not come from the AI (for instance while evaluating) never
    counts, but opens no AI fault and does not stop the round."""

    def evaluate(text):
        raise domain.Environment("Gedächtnis gesperrt")

    connector, _ = _connector(_text())
    session = _session(round_, book, connector, evaluate=evaluate)
    assert (session.result, session.circuit_breaker, session.round_end) == (
        RESULT.ENVIRONMENT,
        None,
        False,
    )
    assert _open(book) == {}


def test_ai_not_answering_then_hallo_then_go_on(round_, book):
    """Fault, nothing counted; the next round asks only "Hallo"; if the AI answers,
    the fault is over and the work goes on by itself."""
    connector, started = _connector(_error(ERROR_TYPE.ENVIRONMENT), _text("Hallo!"), _text())
    _session(round_, book, connector, category=CATEGORY.REQUEST, run=_run(0))
    situation = circuit_breakers.situation(round_, book, connector)
    assert (situation.condition, situation.hello) == (
        circuit_breakers.Condition.NOT_REACHABLE,
        True,
    )
    hello = ai_session.hello(round_, book, connector)
    assert hello.answered
    assert (
        circuit_breakers.situation(round_, book, connector).condition
        is circuit_breakers.Condition.FREE
    )
    session = _session(round_, book, connector, category=CATEGORY.REQUEST, run=_run(5))
    assert session.result is RESULT.OK
    assert [a.task_type for a in started] == ["initial_fill", "hello", "initial_fill"]
    assert _open(book) == {}


def test_empty_answer_to_hallo_does_not_end_the_fault(round_, book):
    """A "Hallo" without answer (empty) does not end the fault."""
    connector, _ = _connector(
        _error(ERROR_TYPE.ENVIRONMENT), _text("  "), _error(ERROR_TYPE.ENVIRONMENT)
    )
    _session(round_, book, connector)
    assert not ai_session.hello(round_, book, connector).answered
    assert not ai_session.hello(round_, book, connector).answered
    assert TRIGGER.HALTED in _open(book)
    assert len(_detect(book, TRIGGER.HALTED)) == 1


def test_hallo_has_category_request_own_kind_and_no_dossier(round_, book):
    """Core part: kind `hallo`, category request,
    without dossier."""
    seen = {}

    def may_launch(state, category, size, task_type):
        seen["question"] = (category, size)
        return domain.AiRelease(allowed=True)

    def answer(job):
        [running] = ai_ledger.run_end(round_.start.work_dir)
        seen["running"] = (running.dossier_id, running.category)
        return _text("Hallo")

    connector, started = _connector(answer)
    connector = dataclasses.replace(connector, may_launch=may_launch)
    ai_session.hello(round_, book, connector)
    filled = {"category": CATEGORY.REQUEST, "size_kb": circuit_breakers.HELLO_KB}
    assert started == [dataclasses.replace(circuit_breakers.HELLO, **filled)]
    assert seen == {
        "question": (CATEGORY.REQUEST, circuit_breakers.HELLO_KB),
        "running": (None, CATEGORY.REQUEST),
    }
    assert _attempts(book) == []


def test_known_wait_time_no_hallo_before_the_end(round_, book):
    """Limit with a known end → "wartet … bis 14:00" instead of "nicht erreichbar", in the
    following rounds too, without "Hallo" before the end."""
    limit, started = _connector(_error(ERROR_TYPE.QUOTA, "Limit"))
    _session(round_, book, limit, category=CATEGORY.REQUEST)
    afterwards, _ = _connector(no=True, until=UNTIL)
    for _ in range(3):
        situation = circuit_breakers.situation(round_, book, afterwards)
        assert (situation.condition, situation.until, situation.hello) == (
            circuit_breakers.Condition.WAIT,
            UNTIL,
            False,
        )
        hello = ai_session.hello(round_, book, afterwards)
        assert (hello.answered, hello.outcome, hello.until) == (False, OUTCOME.WAIT, UNTIL)
    assert [a.task_type for a in started] == ["initial_fill"]
    assert TRIGGER.HALTED in _open(book)


def test_repeated_environment_after_answering_hallo_counts(round_, book):
    """The fault arises exactly once in the first round; afterwards the repetition
    counts as a failure without a new fault, the second dossier is next; after three
    rounds the dossier has failed and the fault is over."""
    environment = _error(ERROR_TYPE.ENVIRONMENT, "Überlast")
    connector, _ = _connector(environment, _text("Hallo"), environment, _text(), environment)
    first = _session(round_, book, connector, run=_run(0))
    assert first.circuit_breaker is TRIGGER.HALTED
    assert ai_session.hello(round_, book, connector).answered
    secondary = _session(round_, book, connector, run=_run(5))
    assert (secondary.result, secondary.circuit_breaker, secondary.round_end) == (
        RESULT.ERROR,
        None,
        False,
    )
    other = _session(round_, book, connector, dossier="a00000003302", run=_run(5))
    assert other.result is RESULT.OK
    third = _session(round_, book, connector, run=_run(10))
    assert third.result is RESULT.ERROR and third.circuit_breaker is None
    assert _tally(book).abandon
    assert len(_detect(book, TRIGGER.HALTED)) == 1
    assert _open(book) == {}


def test_repeated_quota_after_answering_hallo_counts(round_, book):
    """R2: a limit in the middle of the session follows the same rule as the environment —
    the repetition of the unit after an answered "Hallo" counts, after three paid sessions
    the dossier has failed instead of starting again every round."""
    limit = _error(ERROR_TYPE.QUOTA, "Limit")
    connector, started = _connector(limit, _text("Hallo"), limit, limit)
    first = _session(round_, book, connector, run=_run(0))
    assert (first.result, first.circuit_breaker) == (RESULT.ENVIRONMENT, TRIGGER.HALTED)
    assert ai_session.hello(round_, book, connector).answered
    secondary = _session(round_, book, connector, run=_run(5))
    assert (secondary.result, secondary.circuit_breaker) == (RESULT.ERROR, None)
    third = _session(round_, book, connector, run=_run(10))
    assert third.result is RESULT.ERROR and third.circuit_breaker is None
    assert _tally(book).abandon
    assert [a.task_type for a in started].count("initial_fill") == 3
    assert len(_detect(book, TRIGGER.HALTED)) == 1
    assert _open(book) == {}


def test_environment_without_answer_to_hallo_does_not_count(round_, book):
    """If the "Hallo" is not answered, nothing counts, the dossier is not tried again, the
    rounds end as disturbed."""
    environment = _error(ERROR_TYPE.ENVIRONMENT)
    connector, started = _connector(environment, environment, environment)
    _session(round_, book, connector)
    for _ in range(2):
        assert circuit_breakers.situation(round_, book, connector).hello
        assert not ai_session.hello(round_, book, connector).answered
    assert [a.task_type for a in started] == ["initial_fill", "hello", "hello"]
    assert _tally(book).unsuccessful == 0
    assert TRIGGER.HALTED in _open(book)


# --- Several sessions at the same time ---------------------------------------------------------


def _other(book, *, run, dossier="a00000003302"):
    """The open attempt of another session."""
    return ledger.attempt_begin(
        book,
        kind=domain.AttemptType.AI,
        dossier_id=dossier,
        run=run,
        unit=domain.AttemptAi(step=STEP.INITIAL_FILL, inputs="e1"),
    ).id


def _second_outage(round_, book, fake_clock, error_type, *, during=lambda: None):
    """The second outage at the same dossier after an answered "Hallo"; `during` runs while the
    session is at the AI."""

    def outage(_job):
        during()
        fake_clock.before_places(timedelta(minutes=1))
        return _error(error_type, "Überlast")

    connector, _ = _connector(_error(error_type, "Überlast"), _text("Hallo"), outage)
    _session(round_, book, connector, run=_run(0))
    fake_clock.before_places(timedelta(minutes=1))
    assert ai_session.hello(round_, book, connector).answered
    fake_clock.before_places(timedelta(minutes=1))
    return _session(round_, book, connector, run=_run(5))


@pytest.mark.parametrize("error_type", [ERROR_TYPE.ENVIRONMENT, ERROR_TYPE.QUOTA])
@pytest.mark.parametrize("ended", [True, False])
def test_second_outage_beside_another_session_does_not_count(
    round_, book, fake_clock, error_type, ended
):
    """Another session ran at the same time (still open or ended meanwhile): the outage is not
    the fault of the dossier, "KI angehalten" opens as the first time."""

    def during():
        other = _other(book, run=_run(5))
        if ended:
            fake_clock.before_places(timedelta(minutes=1))
            ledger.attempt_finish(book, other, RESULT.OK)

    session = _second_outage(round_, book, fake_clock, error_type, during=during)
    assert (session.result, session.circuit_breaker) == (RESULT.ENVIRONMENT, TRIGGER.HALTED)
    assert _tally(book).unsuccessful == 0
    assert _open(book)[TRIGGER.HALTED].text == "3301 Erste Akte: Überlast"
    assert len(_detect(book, TRIGGER.HALTED)) == 2


def test_second_outage_alone_still_counts(round_, book, fake_clock):
    """A session that ended before the own one began does not matter."""
    before = _other(book, run=_run(0))
    ledger.attempt_finish(book, before, RESULT.OK)
    session = _second_outage(round_, book, fake_clock, ERROR_TYPE.ENVIRONMENT)
    assert (session.result, session.circuit_breaker) == (RESULT.ERROR, None)
    assert _tally(book).unsuccessful == 1
    assert _open(book) == {}


def test_open_attempt_of_a_crashed_run_is_no_other_session(round_, book, fake_clock):
    """An attempt that a crash left open would otherwise count as a running session forever."""
    _other(book, run=_run(1))
    session = _second_outage(round_, book, fake_clock, ERROR_TYPE.ENVIRONMENT)
    assert (session.result, session.circuit_breaker) == (RESULT.ERROR, None)
    assert _tally(book).unsuccessful == 1


@pytest.mark.parametrize("way", ["halted", "failed", "program_error"])
def test_only_one_session_at_a_time_reports(round_, book, way):
    """Assessing and reporting happen under one lock, and it is free again afterwards. The name of
    the dossier is asked for exactly there."""
    locked = []

    def names(dossier_id):
        locked.append(ai_session._report.locked())
        return NAMES[dossier_id]

    def evaluate(text):
        raise ValueError("Programmfehler")

    answer = {
        "halted": _error(ERROR_TYPE.ENVIRONMENT),
        "failed": _error(ERROR_TYPE.JOB),
        "program_error": _text(),
    }[way]
    for dossier in ("a00000003302", "a00000003303"):
        ledger.attempt_finish(book, _other(book, run=_run(0), dossier=dossier), RESULT.ERROR)
    connector, _ = _connector(answer)
    try:
        _session(round_, book, connector, evaluate=evaluate, names=names)
    except ValueError:
        assert way == "program_error"
    assert locked and all(locked)
    assert not ai_session._report.locked()


class _Meeting:
    """Brings the sessions together at the switch-off: whoever is about to write it waits until
    every other session is about to write it too or stands at the occupied lock. Without the lock
    all of them therefore write."""

    def __init__(self, lock, sessions: int) -> None:
        self._lock = lock
        self._sessions = sessions
        self._there: set[int] = set()
        self._counting = threading.Lock()
        self._complete = threading.Event()

    def arrive(self) -> None:
        with self._counting:
            self._there.add(threading.get_ident())
            if len(self._there) == self._sessions:
                self._complete.set()

    def wait(self) -> None:
        self.arrive()
        assert self._complete.wait(10), "not all sessions came to the switch-off"

    def __enter__(self) -> None:
        if not self._lock.acquire(blocking=False):
            self.arrive()
            assert self._lock.acquire(timeout=10), "the lock never became free"

    def __exit__(self, *_error) -> None:
        self._lock.release()


def test_four_sessions_failing_at_once_switch_off_once(round_, book, monkeypatch):
    """Four threads have all ended their attempt before the first one checks the sequence: "KI
    abgeschaltet" is in the ledger exactly once, and one session reports it."""
    meeting = _Meeting(ai_session._report, len(NAMES))
    ended = threading.Barrier(len(NAMES))
    finish, enter = ledger.attempt_finish, ledger.event_enter

    def attempt_finish(*args, **kwargs):
        value = finish(*args, **kwargs)
        ended.wait(10)
        return value

    def event_enter(*args, **kwargs):
        if kwargs["trigger"] is TRIGGER.AI_FROM:
            meeting.wait()
        return enter(*args, **kwargs)

    monkeypatch.setattr(ai_session, "_report", meeting)
    monkeypatch.setattr(ledger, "attempt_finish", attempt_finish)
    monkeypatch.setattr(ledger, "event_enter", event_enter)
    connector, _ = _connector(*[_error(ERROR_TYPE.JOB, "500")] * len(NAMES))
    sessions, errors = [], []

    def run(dossier):
        try:
            sessions.append(_session(round_, book, connector, dossier=dossier))
        except BaseException as error:
            errors.append(error)

    threads = [threading.Thread(target=run, args=(d,), daemon=True) for d in NAMES]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert not any(thread.is_alive() for thread in threads)
    assert errors == []
    assert [e.trigger for e in ledger.fault_event(book)] == [TRIGGER.AI_FROM]
    breakers = [s.circuit_breaker for s in sessions]
    assert (breakers.count(TRIGGER.AI_FROM), breakers.count(None)) == (1, 3)
    assert all(_tally(book, dossier).unsuccessful == 0 for dossier in NAMES)


# --- Circuit breaker 2 -------------------------------------------------------------------------


def test_three_dossiers_in_a_row_switch_off_and_do_not_count(round_, book):
    """The third failed dossier switches the AI off; the fault names the dossiers, the
    three failures do not count against the dossiers."""
    error = _error(ERROR_TYPE.JOB, "500")
    connector, _ = _connector(error, error, error)
    first = _session(round_, book, connector, dossier="a00000003301")
    secondary = _session(round_, book, connector, dossier="a00000003302", step=STEP.KEY_FACTS)
    assert first.circuit_breaker is None and secondary.circuit_breaker is None
    assert _tally(book).unsuccessful == 1
    third = _session(round_, book, connector, dossier="a00000003303", step=STEP.UPDATE)
    assert (third.result, third.circuit_breaker, third.round_end) == (
        RESULT.ERROR,
        TRIGGER.AI_FROM,
        True,
    )
    assert _open(book)[TRIGGER.AI_FROM].text == (
        "drei Akten hintereinander gescheitert: 3301 Erste Akte, 3302 Zweite Akte, 3303 Dritte Akte"
    )
    assert _tally(book, "a00000003301").unsuccessful == 0
    assert _tally(book, "a00000003302", STEP.KEY_FACTS).unsuccessful == 0
    assert _tally(book, "a00000003303", STEP.UPDATE).unsuccessful == 0
    assert (
        circuit_breakers.situation(round_, book, connector).condition
        is circuit_breakers.Condition.DISABLED
    )


def test_program_error_counts_and_triggers_circuit_breaker_2(round_, book):
    """A program error in the session is a failure (entry ended, sequence updated) and
    goes to the caller; three of them trigger the circuit breaker."""

    def evaluate(text):
        raise ValueError("Programmfehler")

    connector, _ = _connector(_text(), _text(), _text())
    for dossier in ("a00000003301", "a00000003302", "a00000003303"):
        with pytest.raises(ValueError):
            _session(round_, book, connector, dossier=dossier, evaluate=evaluate)
    assert [v.result for v in _attempts(book)] == [RESULT.ERROR] * 3
    assert TRIGGER.AI_FROM in _open(book)


def test_ctrl_c_passes_through_the_attempt_stays_open(round_, book):
    def evaluate(text):
        raise KeyboardInterrupt

    connector, _ = _connector(_text())
    with pytest.raises(KeyboardInterrupt):
        _session(round_, book, connector, evaluate=evaluate)
    [attempt] = _attempts(book)
    assert attempt.result is None
    assert ai_ledger.run_end(round_.start.work_dir) == []


def test_key_facts_is_a_dossier_step_of_the_breaker_not_of_the_dossier_session():
    """Key facts are no step of the dossier session (part of the circuit breaker)."""
    assert STEP.KEY_FACTS in circuit_breakers.DOSSIER_STEPS
    assert STEP.KEY_FACTS not in circuit_breakers.DOSSIER_SESSION
    assert circuit_breakers.DOSSIER_SESSION < circuit_breakers.DOSSIER_STEPS


def test_quota_error_does_not_hold_up_the_request(round_, book):
    """The session asks through the guard: a quota calculator error does not hold up a request,
    the upkeep waits with "quota calculator faulty (…)" without a time."""

    def may_launch(state, category, size, task_type):
        raise ZeroDivisionError("division by zero")

    connector, started = _connector(_text())
    connector = dataclasses.replace(connector, may_launch=may_launch)
    request = _session(round_, book, connector, category=CATEGORY.REQUEST)
    assert request.result is RESULT.OK
    maintenance = _session(
        round_, book, connector, dossier="a00000003302", category=CATEGORY.MAINTENANCE
    )
    assert (maintenance.outcome, maintenance.until) == (OUTCOME.WAIT, None)
    assert "Kontingentrechner gestört (ZeroDivisionError: division by zero)" in maintenance.reason
    assert len(started) == 1
    assert TRIGGER.QUOTA in _open(book)


# --- Counting ----------------------------------------------------------------------------------


def test_counting_per_run_and_after_retry(round_, book):
    error = _error(ERROR_TYPE.JOB, "500")
    connector, _ = _connector(error, error, error)
    _session(round_, book, connector, run=_run(0))
    _session(round_, book, connector, run=_run(5))
    assert _tally(book).abandon
    ledger.once_more_enter(book, dossier_id="a00000003301", who="von Hand")
    assert _tally(book).unsuccessful == 0
    _session(round_, book, connector, run=_run(10))
    assert _tally(book).unsuccessful == 1
    assert _tally(book, "a00000003302").unsuccessful == 0
