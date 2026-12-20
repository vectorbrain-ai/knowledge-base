"""Tests for `tasks.ai_call`: the only place in the core that reaches the AI.

The cases that hold without anything provider-specific: gate, running session, failure kinds,
refusal of a session without tools, no connector. They use the test connector `example`. What hangs
on `claude` (call form, output, error texts, models, consumption row) is checked by the connector
itself.
"""

import dataclasses
import logging
from datetime import datetime

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.config import settings
from vbkb.storage import ai_ledger, ledger
from vbkb.tasks import ai_call

OUTCOME = ai_call.Outcome
CATEGORY = domain.AiCategory
DOSSIER = "a1b2c3d4e5f6"
JOB = domain.AiJob(task_type="key_facts", text="Lies die Unterlagen.")
UNTIL = datetime(2026, 12, 10, 19, 30)


@pytest.fixture
def round_(tmp_path):
    locations = test_locations.fresh_locations(tmp_path, example=False)
    start = settings.start(locations.config)
    state = settings.for_round(start, addons=connector_example.SETTINGS)
    yield state
    ledger.close(ledger.open_ledger(start.log_folder))


def _calls(round_) -> list[dict[str, str | None]]:
    """What the test connector noted about its starts (as a connector notes its consumption)."""
    book = ledger.open_ledger(round_.start.log_folder, tables=[connector_example.CALLS])
    return [dict(z.values) for z in ledger.addon_lines(book, connector_example.CALLS)]


def _observe(round_, connector=connector_example.CONNECTOR, *, launch=None):
    """The connector that notes what it was asked and started with, and which sessions are running
    at that moment."""
    seen: dict[str, object] = {}
    folder = round_.start.work_dir

    def may_launch(state, category, size):
        seen["question"] = (state, category, size, ai_ledger.run_end(folder))
        return connector.may_launch(state, category, size)

    def start(state, job):
        seen["start"] = (state, job, ai_ledger.run_end(folder))
        if launch is not None:
            return launch(state, job)
        return connector.launch(state, job)

    return (
        dataclasses.replace(connector, may_launch=may_launch, launch=start),
        seen,
    )


# --- Gate: ask, enter, start, remove ---------------------------------------------------------


def test_answer_is_passed_on(round_):
    result = ai_call.call(
        round_, connector_example.CONNECTOR, JOB, category=CATEGORY.MAINTENANCE, dossier_id=DOSSIER
    )
    assert result == ai_call.Result(outcome=OUTCOME.ANSWER, text=connector_example.ANSWER_DEFAULT)
    assert [z["task_type"] for z in _calls(round_)] == ["key_facts"]


def test_connector_gets_settings_category_size_and_job_unchanged(round_):
    connector, seen = _observe(round_)
    ai_call.call(round_, connector, JOB, category=CATEGORY.REQUEST, dossier_id=DOSSIER)
    state, category, size, _ = seen["question"]
    assert state is round_ and category is CATEGORY.REQUEST and size == 1
    state, job, _ = seen["start"]
    assert state is round_ and job is JOB


def test_running_session_only_during_the_start(round_):
    """The question is asked before the entry (the quota calculator does not count the own
    session), the start happens with the session entered, afterwards it is removed again."""
    connector, seen = _observe(round_)
    ai_call.call(round_, connector, JOB, category=CATEGORY.LEGACY, dossier_id=DOSSIER)
    assert seen["question"][3] == []
    [session] = seen["start"][2]
    assert (session.dossier_id, session.category) == (DOSSIER, CATEGORY.LEGACY)
    assert session.since is not None and session.process is not None
    assert ai_ledger.run_end(round_.start.work_dir) == []


def test_work_without_dossier(round_):
    connector, seen = _observe(round_)
    result = ai_call.call(round_, connector, JOB, category=CATEGORY.MAINTENANCE)
    assert result.outcome is OUTCOME.ANSWER
    [session] = seen["start"][2]
    assert session.dossier_id is None and session.category is CATEGORY.MAINTENANCE


@pytest.mark.parametrize(
    ("text", "size"),
    [("", 0), ("x", 1), ("x" * 1024, 1), ("x" * 1025, 2), ("ä" * 1024, 2)],
)
def test_size_is_job_kb_rounded_up(round_, text, size):
    """The size is the job in KB (UTF-8); a started KB counts in full."""
    connector, seen = _observe(round_)
    job = domain.AiJob(task_type="keywords", text=text)
    ai_call.call(round_, connector, job, category=CATEGORY.MAINTENANCE)
    assert seen["question"][2] == size


def test_size_given_by_caller(round_):
    """A dossier session reads more than the job (core documents, index): then the caller states
    the size itself."""
    connector, seen = _observe(round_)
    ai_call.call(round_, connector, JOB, category=CATEGORY.MAINTENANCE, size_kb=640)
    assert seen["question"][2] == 640


def test_unknown_category_is_an_error_before_any_question(round_):
    connector, seen = _observe(round_)
    with pytest.raises(ValueError):
        ai_call.call(round_, connector, JOB, category="eilig")
    assert seen == {}


def test_missing_dossier_id_is_an_error_without_start(round_):
    connector, seen = _observe(round_)
    with pytest.raises(ValueError):
        ai_call.call(round_, connector, JOB, category=CATEGORY.MAINTENANCE, dossier_id="../x")
    assert "start" not in seen and _calls(round_) == []


# --- Failure kinds ----------------------------------------------------------------------------


@pytest.mark.parametrize("error_type", list(domain.AiErrorType))
def test_failure_kind_is_passed_on_and_session_removed(round_, error_type):
    connector = connector_example.connector(error_type=error_type)
    result = ai_call.call(round_, connector, JOB, category=CATEGORY.MAINTENANCE, dossier_id=DOSSIER)
    assert result.outcome is OUTCOME.ERROR
    assert result.error_type is error_type and result.text is None
    assert result.reason == f"preset: {error_type}"
    assert ai_ledger.run_end(round_.start.work_dir) == []
    assert [z["result"] for z in _calls(round_)] == [str(error_type)]


def test_log_line_of_failure_kind_without_the_reason(round_, caplog):
    """The log line is own English text; the reason (shown in the configured language) does not
    belong in it."""
    connector = connector_example.connector(error_type=domain.AiErrorType.ENVIRONMENT)
    with caplog.at_level(logging.INFO, logger="vbkb"):
        ai_call.call(round_, connector, JOB, category=CATEGORY.MAINTENANCE, dossier_id=DOSSIER)
    lines = [r.getMessage() for r in caplog.records if "ended with error type" in r.getMessage()]
    assert len(lines) == 1
    assert "preset:" not in lines[0]


def test_program_error_in_connector_passes_through_and_session_removed(round_):
    """No catching below the flows: the error reaches the caller."""

    def broken(state, job):
        raise RuntimeError("Anschluss kaputt")

    connector, _ = _observe(round_, launch=broken)
    with pytest.raises(RuntimeError, match="Anschluss kaputt"):
        ai_call.call(round_, connector, JOB, category=CATEGORY.MAINTENANCE, dossier_id=DOSSIER)
    assert ai_ledger.run_end(round_.start.work_dir) == []


@pytest.mark.parametrize(
    "answer",
    [
        domain.AiAnswer(),
        domain.AiAnswer(reason="nothing"),
        domain.AiAnswer(text="yes", error_type=domain.AiErrorType.JOB),
    ],
)
def test_answer_without_exactly_one_part_is_a_connector_error(round_, answer):
    connector, _ = _observe(round_, launch=lambda state, job: answer)
    with pytest.raises(ValueError, match="example"):
        ai_call.call(round_, connector, JOB, category=CATEGORY.MAINTENANCE)
    assert ai_ledger.run_end(round_.start.work_dir) == []


def test_empty_answer_is_an_answer(round_):
    """Whether an empty text is good enough is checked by the work step; the gate passes it on."""
    connector = connector_example.connector(answer="")
    result = ai_call.call(round_, connector, JOB, category=CATEGORY.MAINTENANCE)
    assert result == ai_call.Result(outcome=OUTCOME.ANSWER, text="")


# --- Refusal: starts nothing -----------------------------------------------------------------


def test_refusal_starts_nothing(round_, caplog):
    """No start, no row from the connector, no
    running session; reason and message in the log say „wartet“."""
    connector, seen = _observe(
        round_, connector_example.connector(no=True, until=UNTIL, reason="voll")
    )
    with caplog.at_level(logging.INFO, logger="vbkb"):
        result = ai_call.call(
            round_, connector, JOB, category=CATEGORY.MAINTENANCE, dossier_id=DOSSIER
        )
    assert result == ai_call.Result(
        outcome=OUTCOME.WAIT,
        until=UNTIL,
        reason="wartet bis Donnerstag, 10.12., 19:30 Uhr (voll)",
    )
    assert "start" not in seen and _calls(round_) == []
    assert not (round_.start.work_dir / ai_ledger.RUNNING / ai_ledger.SUBFOLDER).exists()
    notice = "\n".join(r.getMessage() for r in caplog.records)
    assert "declined, until " in notice and "wartet" not in notice and "voll" not in notice
    assert "key_facts" in notice


def test_refusal_without_time_of_day(round_):
    """Without a time of day the round asks again after the recheck deadline; the gate only says
    „wartet“ with the reason."""
    connector = connector_example.connector(no=True)
    result = ai_call.call(round_, connector, JOB, category=CATEGORY.REQUEST)
    assert result.outcome is OUTCOME.WAIT and result.until is None
    assert result.reason == f"wartet ({connector_example.REASON_NO})"
    assert result.text is None and result.error_type is None
    assert _calls(round_) == []


# --- No connector: AI switched off -----------------------------------------------------------


def test_without_connector_ai_is_switched_off(round_, caplog):
    with caplog.at_level(logging.INFO, logger="vbkb"):
        result = ai_call.call(round_, None, JOB, category=CATEGORY.REQUEST)
    assert result == ai_call.Result(outcome=OUTCOME.DISABLED, reason="KI abgeschaltet")
    assert not (round_.start.work_dir / ai_ledger.RUNNING / ai_ledger.SUBFOLDER).exists()
    notice = "\n".join(r.getMessage() for r in caplog.records)
    assert "AI disabled (no connector)" in notice and "KI abgeschaltet" not in notice


def test_every_outcome_has_a_name():
    assert {a.value for a in OUTCOME} == {"answer", "error", "wait", "disabled"}
