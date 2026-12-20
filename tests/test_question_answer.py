"""Tests for the answer AI of the addon `questions`.

Without the cases that the Claude connector covers (error pattern, tool profile, work folder,
deadline in the process). The question goes through the gate `tasks.ai_call` (task type `inquiry`,
category Request); tested against the test connector `beispiel`, never against `claude`. The answer
comes as JSON `{"text", "files"}`; „not reachable“ is `domain.Environment`, „too complex“
`domain.Timeout`, an empty answer is no error.
"""

import dataclasses
import json

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import answer, wording
from vbkb.base import clock
from vbkb.config import settings
from vbkb.storage import ai_ledger, ledger

QUESTION = "Wie ist der Stand bei 4711?"
CATEGORY = domain.AiCategory
ERROR_TYPE = domain.AiErrorType


# --- Environment ------------------------------------------------------------------------------


@pytest.fixture
def world(tmp_path):
    reason = {"ai": {"connector": ""}, "features": {"addons": [questions.ADDON]}}
    locations = test_locations.fresh_locations(tmp_path / "world", config=reason, example=False)
    yield locations
    ledger.close(ledger.open_ledger(locations.log_folder))


def _round(locations, config: dict | None = None) -> settings.Settings:
    if config:
        locations.config_change(config)
    return settings.for_round(
        settings.start(locations.config),
        addons=questions.SETTINGS + connector_example.SETTINGS,
    )


def _observe(
    *,
    text: str | None = "Antwort",
    error_type: domain.AiErrorType | None = None,
    reason: str | None = None,
    duration_s: float = 0,
    fake_clock: list[float] | None = None,
):
    """A test connector that records question, start, deadline and running sessions and gives
    exactly the preset answer; `duration_s` advances the clock `fake_clock` at the start."""
    seen: dict[str, object] = {"starts": []}
    reason_connector = connector_example.CONNECTOR

    def may_launch(state, category, size):
        seen["question"] = (category, size)
        return reason_connector.may_launch(state, category, size)

    def launch(state, job):
        seen["starts"].append(job)
        seen["deadline_s"] = state.value("ai.deadline_s")
        seen["running"] = ai_ledger.run_end(state.start.work_dir)
        if fake_clock is not None:
            fake_clock[0] += duration_s
        if error_type is not None:
            return domain.AiAnswer(error_type=error_type, reason=reason or f"preset: {error_type}")
        return domain.AiAnswer(text=text)

    return (
        dataclasses.replace(reason_connector, may_launch=may_launch, launch=launch),
        seen,
    )


@pytest.fixture
def fake_clock(monkeypatch):
    state = [1000.0]
    monkeypatch.setattr(clock, "monotonic", lambda: state[0])
    return state


# --- Job --------------------------------------------------------------------------------------


def test_default_carries_neutral_job_and_question(world):
    """The default names no company
    as long as `company.name` is empty, carries the question exactly once at the end and demands
    the JSON with `text` and `files` (files only on explicit request)."""
    text = answer.job(_round(world), QUESTION)
    assert text.endswith(QUESTION) and text.count(QUESTION) == 1
    assert '"text"' in text and '"files"' in text and "explicitly" in text
    for placeholder in ("{company}", "{question}", "{memory}"):
        assert placeholder not in text


def test_job_comes_from_the_config_and_foreign_braces_break_nothing(world):
    """The job comes from `questions.job`, the question is at the
    end; foreign braces (`{x}`, `{}`, `{0}`, an open `{`) stay as they are."""
    round_ = _round(world, {"questions": {"job": "Antworte {x} {} {0} { knapp: {question}"}})
    assert answer.job(round_, QUESTION) == f"Antworte {{x}} {{}} {{0}} {{ knapp: {QUESTION}"


def test_job_inserts_the_company_name(world):
    """`{company}` becomes `company.name`, also several
    times."""
    round_ = _round(
        world,
        {
            "company": {"name": "Beispiel GmbH"},
            "questions": {"job": "{company}/{company}: {question}"},
        },
    )
    assert answer.job(round_, QUESTION) == f"Beispiel GmbH/Beispiel GmbH: {QUESTION}"
    default = answer.job(_round(world, {"questions": {"job": wording.JOB}}), QUESTION)
    assert "of the company Beispiel GmbH asks" in default


def test_job_names_the_language_of_the_answer(world):
    """`{language}` becomes the name of the configured language (base layer)."""
    for language, name in (("de", "German"), ("en", "English")):
        round_ = _round(world, {"language": language})
        assert f"Answer in {name}." in answer.job(round_, QUESTION)


def test_default_names_the_location_of_the_memory(world):
    """`{memory}` is `machine.memory`,
    the placeholder does not stay."""
    round_ = _round(world)
    text = answer.job(round_, QUESTION)
    assert str(round_.start.memory) in text
    assert "{memory}" not in text


def test_job_without_placeholder_appends_the_question(world):
    """Without `{question}` it comes as
    „Question: …“ at the end."""
    round_ = _round(world, {"questions": {"job": "Antworte knapp."}})
    assert answer.job(round_, QUESTION) == f"Antworte knapp.\n\nQuestion: {QUESTION}"


def test_inserted_values_are_not_replaced_again(world):
    """A question that itself contains `{company}` or `{memory}` stays literal; a company name
    with `{question}` does not double the question (one pass)."""
    round_ = _round(
        world,
        {"company": {"name": "A {question} B"}, "questions": {"job": "{company} | {question}"}},
    )
    question = "Was ist {company} und {memory}?"
    assert answer.job(round_, question) == "A {question} B | Was ist {company} und {memory}?"


# --- Call through the gate --------------------------------------------------------------------


def test_answer_stripped_of_whitespace_and_question_in_the_job(world):
    """The answer comes back without whitespace around it, the question is in the job; the
    connector records the start itself (consumption)."""
    round_ = _round(world)
    connector = connector_example.connector(answer="  \n Vorgang 4711 ist fertig. \n")
    result = answer.answer(round_, connector, QUESTION)
    assert result == answer.Answer(text="Vorgang 4711 ist fertig.", files=())
    book = ledger.open_ledger(round_.start.log_folder, tables=[connector_example.CALLS])
    lines = [dict(z.values) for z in ledger.addon_lines(book, connector_example.CALLS)]
    assert [(z["task_type"], z["result"]) for z in lines] == [("inquiry", "ok")]


def test_task_type_inquiry_category_request_without_dossier(world):
    """Task type `inquiry`, category Request (the quota calculator is asked, `may_launch`),
    no dossier; the job is the one from `job`. Afterwards no session runs any more."""
    round_ = _round(world)
    connector, seen = _observe()
    answer.answer(round_, connector, QUESTION)
    category, size = seen["question"]
    assert category is CATEGORY.REQUEST and size >= 1
    [job] = seen["starts"]
    assert job == domain.AiJob(task_type="inquiry", text=answer.job(round_, QUESTION))
    [session] = seen["running"]
    assert (session.category, session.dossier_id) == (CATEGORY.REQUEST, None)
    assert ai_ledger.run_end(round_.start.work_dir) == []


def test_session_deadline_is_the_answer_time(world):
    """The connector sees as the deadline of
    the session (`ai.deadline_s`) the answer time `questions.answer_time_s`; the round itself
    stays unchanged, all other values apply as in it."""
    round_ = _round(world, {"questions": {"answer_time_s": 42}, "company": {"name": "Beispiel"}})
    connector, seen = _observe()
    answer.answer(round_, connector, QUESTION)
    assert seen["deadline_s"] == 42
    assert round_.value("ai.deadline_s") == 7200
    default, seen_default = _observe()
    answer.answer(_round(world, {"questions": {"answer_time_s": 180}}), default, QUESTION)
    assert seen_default["deadline_s"] == 180


def test_empty_answer_is_no_error(world):
    """Reachable but nothing said — empty, no error (quietly done)."""
    for text in ("", "   \n "):
        result = answer.answer(_round(world), _observe(text=text)[0], QUESTION)
        assert result == answer.Answer(text="") and result.empty


# --- Not reachable, too complex ---------------------------------------------------------------


def test_may_launch_no_is_not_reachable(world):
    """If the connector (quota calculator) says no, nothing starts; that is „not reachable“
    (environment, deadline applies), with its reason."""
    started = []
    no = connector_example.connector(no=True, reason="Reserve für die Nacht")
    connector = dataclasses.replace(no, launch=lambda *a: started.append(a) or no.launch(*a))
    with pytest.raises(domain.Environment, match="Reserve für die Nacht"):
        answer.answer(_round(world), connector, QUESTION)
    assert started == []


def test_without_connector_not_reachable(world):
    """If no AI is chosen, it is not reachable — no quiet success."""
    with pytest.raises(domain.Environment):
        answer.answer(_round(world), None, QUESTION)


@pytest.mark.parametrize("error_type", [ERROR_TYPE.ENVIRONMENT, ERROR_TYPE.QUOTA])
def test_environment_and_quota_are_not_reachable(world, error_type, fake_clock):
    """On the side of the addon: login, network,
    program missing, subscription exhausted → „not reachable“, never an empty answer; the reason
    of the connector (e.g. return value and output) is in the message. Also after a long
    duration."""
    reason = "keine Antwort (Rückgabe 1): Anmeldung abgelaufen"
    connector, _ = _observe(
        error_type=error_type, reason=reason, duration_s=500, fake_clock=fake_clock
    )
    with pytest.raises(domain.Environment) as error:
        answer.answer(_round(world), connector, QUESTION)
    assert reason in str(error.value)
    assert not isinstance(error.value, domain.UnitError)


def test_time_exceeded_is_too_complex(world, fake_clock):
    """If the session fails after the answer
    time is over, that is „too complex“ — `Timeout`, not „not reachable“ (otherwise it would
    block the channel and cost a full run each time)."""
    round_ = _round(world, {"questions": {"answer_time_s": 60}})
    connector, _ = _observe(error_type=ERROR_TYPE.JOB, duration_s=60, fake_clock=fake_clock)
    with pytest.raises(domain.Timeout) as error:
        answer.answer(round_, connector, QUESTION)
    assert not isinstance(error.value, domain.Environment)
    assert "60 s" in str(error.value)


def test_timeout_is_never_not_reachable():
    """Separate error classes without
    relationship — an `except` on „not reachable“ never catches „too complex“."""
    assert not issubclass(domain.Timeout, domain.Environment)
    assert not issubclass(domain.Environment, domain.Timeout)
    with pytest.raises(domain.Timeout):
        try:
            raise domain.Timeout("zu komplex")
        except domain.Environment:
            pytest.fail("„nicht erreichbar“ fängt eine Zeitüberschreitung")


def test_session_error_before_the_time_is_an_error_of_this_question(world, fake_clock):
    """If the session fails by itself (error type `job`) before the answer time is over, that is
    an error of this question (deadline in the watcher), neither „too complex“ nor „not
    reachable“."""
    round_ = _round(world, {"questions": {"answer_time_s": 60}})
    connector, _ = _observe(
        error_type=ERROR_TYPE.JOB, reason="broken", duration_s=59, fake_clock=fake_clock
    )
    with pytest.raises(domain.UnitError, match="broken") as error:
        answer.answer(round_, connector, QUESTION)
    assert type(error.value) is domain.UnitError


def test_too_complex_notice_names_the_answer_time_in_minutes(world):
    """The fixed text „zu komplex“ (`questions.texts.timeout`) with `{minutes}` from the
    answer time: 180 s → 3; not a whole minute → with a decimal, never rounded up."""
    timeout = wording.CATALOG.per_language["de"][questions.TIMEOUT]
    assert answer.hint_too_complex(_round(world)) == timeout.format(minutes=3)
    round_ = _round(
        world,
        {"questions": {"answer_time_s": 90, "texts": {"timeout": "Über {minutes} min."}}},
    )
    assert answer.hint_too_complex(round_) == "Über 1,5 min."
    round_ = _round(world, {"questions": {"answer_time_s": 100}})
    assert answer.hint_too_complex(round_) == "Über 1,6 min."


def test_too_complex_notice_uses_the_decimal_sign_of_the_language(world):
    """Under `en` with a point: „2.5 minutes“, not „2,5“."""
    round_ = _round(world, {"language": "en", "questions": {"answer_time_s": 150}})
    assert answer.hint_too_complex(round_) == (
        questions.setting_text(round_, questions.TIMEOUT).replace("{minutes}", "2.5")
    )
    assert "2.5" in answer.hint_too_complex(round_)


# --- Reading the answer -----------------------------------------------------------------------


def test_json_answer_with_text_and_files(world):
    """The answer is JSON `{"text", "files"}`; text without whitespace around it, files as
    named (checked only when sending)."""
    raw = json.dumps(
        {"text": " Hier der Vertrag. ", "files": ["Projekte/1001/Verträge/v.pdf"]},
        ensure_ascii=False,
    )
    result = answer.answer(_round(world), _observe(text=f"\n{raw}\n")[0], QUESTION)
    assert result == answer.Answer(
        text="Hier der Vertrag.", files=("Projekte/1001/Verträge/v.pdf",)
    )
    assert not result.empty


@pytest.mark.parametrize(
    "raw",
    [
        "Vorgang 4711 ist fertig.",
        '{"text": "abgeschnitten"',
        '```json\n{"text": "x", "files": []}\n```',
        "[1, 2]",
        '"nur ein Text"',
        '{"answer": "x"}',
        '{"text": 5, "files": []}',
        '{"text": "x", "files": "a.pdf"}',
        '{"text": "x", "files": [3]}',
    ],
)
def test_invalid_json_counts_as_text_as_delivered(raw):
    """No valid JSON of the demanded shape → the text as it came, without files; nothing
    is repaired."""
    assert answer.read(f"  {raw} \n") == answer.Answer(text=raw, files=())


def test_json_without_files_and_empty_json():
    """`files` may be missing (no files); empty text without files is empty (quiet), empty
    text with files is not."""
    assert answer.read('{"text": "Ja."}') == answer.Answer(text="Ja.")
    assert answer.read('{"text": " ", "files": []}').empty
    with_file = answer.read('{"text": "", "files": ["a.pdf"]}')
    assert with_file == answer.Answer(text="", files=("a.pdf",)) and not with_file.empty


def test_inquiry_returns_the_raw_text_for_other_jobs(world):
    """For a job of its own (e.g. the filing) there is the call without reading: the text
    of the AI without whitespace around it, with the same error rule."""
    round_ = _round(world)
    connector, seen = _observe(text=' {"target": "Projekte/1001/Verträge"} ')
    assert answer.inquiry(round_, connector, "Wohin?") == '{"target": "Projekte/1001/Verträge"}'
    assert seen["starts"] == [domain.AiJob(task_type="inquiry", text="Wohin?")]
    with pytest.raises(domain.Environment):
        answer.inquiry(round_, None, "Wohin?")
