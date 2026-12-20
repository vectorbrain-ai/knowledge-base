"""Tests for the task type `inquiry` of the Claude connector.

Answer a question from the memory, read-only: read tools, the work folder is the memory,
execute nothing, write nothing, no network, no extra connections. Model and effort under
`ai_claude.inquiry.*` (sonnet, medium); the deadline comes from the caller.

Against the stand-in program of the test environment (never a real `claude`). The cases on the
failure picture: a return code not 0 without an answer is environment, not an empty answer, and
the error message shows return code and output.
In addition: the gate `tasks.ai_call` applies to `addons.questions.answer`.
"""

import re
from pathlib import Path

import pytest

from tests import ai_claude_tests as tests
from tests import test_import_check as import_check
from tests.environment import locations as test_locations
from tests.environment import places, replace_program
from vbkb import domain
from vbkb.addons.ai_claude import call, defaults
from vbkb.config import registry, settings
from vbkb.storage import ledger

INQUIRY = "inquiry"
Type = domain.AiErrorType
Erg = call.ResultType
MODULE_FOLDER = Path(call.__file__).parent


def _job(text="Wo liegt der Vertrag zu Projekt 1001?") -> domain.AiJob:
    return domain.AiJob(task_type=INQUIRY, text=text)


@pytest.fixture
def locations(tmp_path):
    return test_locations.fresh_locations(tmp_path / "locations", example=False)


def _round(locations):
    return settings.for_round(settings.start(locations.config), addons=defaults.SETTINGS)


@pytest.fixture
def round_(locations):
    state = _round(locations)
    yield state
    ledger.close(ledger.open_ledger(state.start.log_folder))


@pytest.fixture
def replace(tmp_path, monkeypatch):
    program = replace_program.ReplaceProgram(tmp_path / "replace")
    program.on_path(monkeypatch)
    return program


def _value(arguments: list[str], switch: str) -> str:
    return arguments[arguments.index(switch) + 1]


# --- Task type and keys ----------------------------------------------------------------------


def test_own_keys_in_the_registry():
    own = {e.key: e for e in defaults.SETTINGS}
    model = own["ai_claude.inquiry.model"]
    effort = own["ai_claude.inquiry.effort"]
    assert (model.type, model.default) == ("text", "sonnet")
    assert (effort.type, effort.default) == ("text", "medium")
    assert {"ai_claude.inquiry.model", "ai_claude.inquiry.effort"} <= set(
        registry.entries(defaults.SETTINGS)
    )


def test_connector_has_no_deadline_of_its_own():
    """The deadline comes from the caller; the connector has no key of its own for the inquiry
    apart from model and effort."""
    own = {e.key for e in defaults.SETTINGS if e.key.startswith("ai_claude.inquiry.")}
    assert own == {"ai_claude.inquiry.model", "ai_claude.inquiry.effort"}


def test_default_is_sonnet_medium(round_):
    assert defaults.INQUIRY == INQUIRY
    assert defaults.model(round_, INQUIRY) == defaults.ModelChoice("sonnet", "medium")


def test_model_and_effort_configurable_without_other_types(locations):
    locations.config_change({"ai_claude": {"inquiry": {"model": "opus", "effort": "low"}}})
    state = _round(locations)
    assert defaults.model(state, INQUIRY) == defaults.ModelChoice("opus", "low")
    assert defaults.model(state, "key_facts") == defaults.ModelChoice("sonnet", "medium")
    ledger.close(ledger.open_ledger(state.start.log_folder))


def test_follows_no_other_type(locations):
    locations.config_change({"ai_claude": {"initial_fill": {"model": "different"}}})
    state = _round(locations)
    assert defaults.SETTING_FROM[INQUIRY] == INQUIRY
    assert defaults.model(state, INQUIRY).model == "sonnet"
    ledger.close(ledger.open_ledger(state.start.log_folder))


def test_read_only_no_dossier_session_and_no_core_step():
    assert defaults.ONLY_READ == {INQUIRY}
    assert call.only_read(INQUIRY) and not call.with_tool(INQUIRY)
    assert INQUIRY not in {s.value for s in domain.AiStep}
    for kind in defaults.SETTING_FROM.keys() - {INQUIRY}:
        assert not call.only_read(kind), kind


# --- Tool profile and command line -----------------------------------------------------------


def test_tool_list_is_read_only():
    """Only reading and searching: no writing, no executing, no network, no sub-agents."""
    tools = call.TOOL_READ.split(",")
    assert tools == ["Read", "Glob", "Grep"]
    for forbidden in ("Write", "Edit", "NotebookEdit", "Bash", "WebFetch", "WebSearch", "Task"):
        assert forbidden not in tools


def test_command_line_read_only_without_extra_connections(round_):
    choice = defaults.model(round_, INQUIRY)
    command = call.command("claude", round_, INQUIRY, choice)
    assert command[:2] == ["claude", "-p"]
    assert (_value(command, "--model"), _value(command, "--effort")) == ("sonnet", "medium")
    assert _value(command, "--tools") == call.TOOL_READ
    # no MCP servers, no slash commands, nothing from the user profile, no log
    for switch in (
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--safe-mode",
        "--no-session-persistence",
    ):
        assert switch in command, switch
    # no settings file of the user either: `--safe-mode` keeps its permission rules (with real
    # `claude`, a `Read` rule on the folder above the memory let the inquiry read `secrets.txt`)
    assert _value(command, "--setting-sources") == ""
    # explicitly the mode `default`, never a mode from the computer's settings
    assert _value(command, "--permission-mode") == "default"
    # no write permission, no further folders
    for switch in ("--allowedTools", "--add-dir", "--mcp-config"):
        assert switch not in command, switch
    text = " ".join(command).lower()
    assert "bypass" not in text and "dangerously" not in text and "acceptedits" not in text


def test_no_path_in_the_command_line(round_):
    """The memory is the work folder, no switch names a path."""
    command = call.command("claude", round_, INQUIRY, defaults.model(round_, INQUIRY))
    assert str(round_.start.memory) not in command
    for part in command[1:]:
        assert not any(char in part for char in "/\\:"), part


def test_work_folder_is_the_memory(round_):
    assert call.work_dir(round_, INQUIRY, None) == round_.start.memory


def test_prompt_cache_stays_on():
    """Like the dossier session, the inquiry works with tools over several steps."""
    assert call.environment(INQUIRY) == {}


def test_via_stand_in_program_in_the_memory(round_, replace):
    """Started in the memory, job via stdin, answer as text; in the work folder of the computer no
    folder of running sessions comes into being."""
    replace.preset(replace_program.Answer(stdout=tests.answer('{"text": "Im Ordner 1001."}')))
    run = call.launch(round_, _job("Frage X"), dossier_id=None)
    assert run.answer == domain.AiAnswer(text='{"text": "Im Ordner 1001."}')
    assert run.result_type is Erg.OK
    assert run.model_choice == defaults.ModelChoice("sonnet", "medium")
    [transcript] = replace.calls()
    assert Path(transcript["work_dir"]) == round_.start.memory
    assert transcript["job"] == "Frage X"
    assert "Frage X" not in " ".join(transcript["arguments"])
    assert _value(transcript["arguments"], "--tools") == call.TOOL_READ
    assert not (round_.start.work_dir / "running").exists()


def test_dossier_is_not_needed(round_, replace):
    """The inquiry belongs to no dossier; one that is passed in does not change the work folder."""
    assert call.work_dir(round_, INQUIRY, "a1b2c3d4e5f6") == round_.start.memory


# --- Deadline -------------------------------------------------------------------------------


def test_deadline_from_the_passed_settings(locations, replace, monkeypatch):
    """The deadline comes from the caller: `ai.deadline_s` of the settings it passes applies."""
    locations.config_change({"ai": {"deadline_s": 180}})
    state = _round(locations)
    place = places.with_write(monkeypatch, "vbkb.base.processes.run_with_deadline")
    replace.preset(replace_program.Answer(stdout=tests.answer()))
    call.launch(state, _job(), dossier_id=None)
    assert place.calls[0].kwargs["deadline_s"] == 180
    ledger.close(ledger.open_ledger(state.start.log_folder))


def test_timeout_is_job_error(locations, replace):
    """Deadline exceeded: an error of this job (the caller says "zu komplex")."""
    locations.config_change({"ai": {"deadline_s": 1}})
    state = _round(locations)
    replace.preset(replace_program.Answer(stdout=tests.answer(), stuck_s=20))
    run = call.launch(state, _job(), dossier_id=None)
    assert run.answer.error_type is Type.JOB
    assert run.result_type is Erg.TIMEOUT
    ledger.close(ledger.open_ledger(state.start.log_folder))


# --- Failure picture ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stdout", "stderr"),
    [
        ("", "irgendein Fehler"),
        ("Fehlermeldung auf stdout", ""),
        ("", ""),
    ],
)
def test_nonzero_return_code_means_unreachable(round_, replace, stdout, stderr):
    """A return code not 0 without an
    answer is environment (unreachable), never an empty answer."""
    replace.preset(replace_program.Answer(stdout=stdout, stderr=stderr, return_value=3))
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer.error_type is Type.ENVIRONMENT
    assert run.answer.text is None
    assert run.result_type is Erg.ERROR


def test_error_message_shows_return_code_and_output(round_, replace):
    """The reason names return code
    and output, also from stdout."""
    replace.preset(
        replace_program.Answer(
            stdout="Meldung auf stdout", stderr="Meldung auf stderr", return_value=2
        )
    )
    run = call.launch(round_, _job(), dossier_id=None)
    assert "Rückgabe 2" in run.answer.reason
    assert "Meldung auf stdout" in run.answer.reason
    assert "Meldung auf stderr" in run.answer.reason


def test_expired_login_is_environment(round_, replace):
    output_text = tests.init() + tests.EXPIRE_REAL
    replace.preset(replace_program.Answer(stdout=output_text, return_value=1))
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer.error_type is Type.ENVIRONMENT and run.result_type is Erg.LOGOUT


def test_missing_program_is_environment(round_, replace):
    replace.missing()
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer.error_type is Type.ENVIRONMENT


def test_empty_answer_is_not_an_error(round_, replace):
    """If the AI was reachable but had nothing to say, it is an empty answer."""
    replace.preset(replace_program.Answer(stdout=tests.result("")))
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer == domain.AiAnswer(text="") and run.result_type is Erg.OK


# --- Connector names no channel; gate -------------------------------------------------------


def test_connector_names_no_channel():
    """No word "fragen", "mail", "telegram" (or "messenger") in the connector."""
    pattern = re.compile(r"\b(fragen|mail|telegram|messenger)\b", re.IGNORECASE)
    for file in sorted(MODULE_FOLDER.rglob("*.py")):
        hit = pattern.findall(file.read_text(encoding="utf-8"))
        assert not hit, f"{file.name}: {hit}"


def test_gate_applies_to_the_answer_of_the_package(tmp_path):
    """`tasks.ai_call` is released for `addons.questions.answer`, not for other modules of the
    package."""
    import_check._addon(
        tmp_path,
        {
            "vbkb/tasks/ai_call.py": '"""Startet die KI."""\n',
            "vbkb/addons/questions/answer.py": '"""Holt eine Antwort."""\n\n'
            "from vbkb.tasks import ai_call\n",
            "vbkb/addons/questions/watcher.py": '"""Wacht über einen Kanal."""\n\n'
            "from vbkb.tasks import ai_call\n",
        },
    )
    release = {
        "addons.questions.answer": frozenset({"tasks.ai_call"}),
        "addons.questions.watcher": frozenset({"tasks.ai_call"}),
    }
    violations = import_check.check(tmp_path, release=release)
    assert import_check._locations(violations, "gate") == ["vbkb/addons/questions/watcher.py"]
    assert "addons.questions.answer" in import_check.ONLY_FROM[import_check.AI_CALL]
