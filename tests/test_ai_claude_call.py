"""Tests for `addons.ai_claude.call`: start `claude` and translate the answer.

Against the stand-in program of the test environment (never a real `claude`), outputs in the
form of the recording. Cases: tool profiles and command line (no tools, model from the config;
the dossier session works locally and writes into the memory only by permission; permission mode
instead of bypass; the bundle call switches the prompt cache off, the dossier session does not),
job via stdin (also long),
deadline, start failures, timeout, login, limit and other errors.
"""

import os
import types
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from tests import ai_claude_tests as tests
from tests.environment import locations as test_locations
from tests.environment import places, replace_program
from vbkb import domain
from vbkb.addons.ai_claude import call, defaults, output
from vbkb.base import catalog, processes
from vbkb.config import settings
from vbkb.storage import ledger, working_copy

DOSSIER = "a1b2c3d4e5f6"
Type = domain.AiErrorType
Erg = call.ResultType


def _job(task_type="documents", text="Lies die Unterlagen.") -> domain.AiJob:
    return domain.AiJob(task_type=task_type, text=text)


@pytest.fixture
def locations(tmp_path):
    return test_locations.fresh_locations(tmp_path / "locations", example=False)


def _round(locations):
    start = settings.start(locations.config)
    return settings.for_round(start, addons=defaults.SETTINGS)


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


def _answer(stdout="", stderr="", return_value=0, **further) -> replace_program.Answer:
    return replace_program.Answer(
        stdout=stdout, stderr=stderr, return_value=return_value, **further
    )


# --- Command line and tool profile -----------------------------------------------------------


def test_without_tools_with_model_from_config(round_, replace):
    """Without tools and MCP servers, in the folder of the running sessions, model and effort from
    the config, job via stdin."""
    replace.preset(_answer(tests.answer("ok")))
    run = call.launch(round_, _job("documents", "Auftrag X"), dossier_id=None)
    assert run.answer == domain.AiAnswer(text="ok") and run.result_type is Erg.OK
    [transcript] = replace.calls()
    arguments = transcript["arguments"]
    assert arguments[:4] == ["-p", "--output-format", "stream-json", "--verbose"]
    assert _value(arguments, "--model") == "claude-haiku-5-5"
    assert _value(arguments, "--effort") == "low"
    assert _value(arguments, "--tools") == ""
    assert "--strict-mcp-config" in arguments and "--add-dir" not in arguments
    assert "Auftrag X" not in " ".join(arguments) and transcript["job"] == "Auftrag X"
    folder = round_.start.work_dir / "running" / "ai"
    assert Path(transcript["work_dir"]) == folder
    assert not any(folder.iterdir())


def test_dossier_session_is_local_and_memory_only_by_permission(round_, replace):
    """The dossier session runs in its working copy; the memory only through `--add-dir`."""
    copy = working_copy.folder(round_.start.work_dir, DOSSIER)
    copy.mkdir(parents=True)
    replace.preset(_answer(tests.answer("finished"), files={"header.json": "{}"}))
    run = call.launch(round_, _job("initial_fill"), dossier_id=DOSSIER)
    assert run.answer.text == "finished"
    [transcript] = replace.calls()
    arguments = transcript["arguments"]
    assert Path(transcript["work_dir"]) == copy and (copy / "header.json").is_file()
    assert _value(arguments, "--add-dir") == str(round_.start.memory)
    assert _value(arguments, "--tools") == call.TOOL_DOSSIER
    assert (_value(arguments, "--model"), _value(arguments, "--effort")) == ("sonnet", "low")


@pytest.mark.parametrize("task_type", sorted(defaults.SETTING_FROM))
def test_dangerous_mode_is_never_used(round_, task_type):
    command = call.command("claude", round_, task_type, defaults.model(round_, task_type))
    text = " ".join(command).lower()
    assert "bypass" not in text and "dangerously" not in text


def test_parties_and_calibration_without_tools_with_sonnet(round_):
    for task_type in ("parties", "calibration", "key_facts", "hello"):
        command = call.command("claude", round_, task_type, defaults.model(round_, task_type))
        assert _value(command, "--tools") == ""
    command = call.command("claude", round_, "calibration", defaults.model(round_, "calibration"))
    assert (_value(command, "--model"), _value(command, "--effort")) == ("sonnet", "medium")


# Command lines of the recording (`_logs\golden_master\aufzeichnung\ki\…\aufruf.json`, field
# `argumente`), taken over word for word.
RECORDED_WITHOUT_TOOLS = [  # 20261210-190506-908109-20900
    "-p",
    "--model",
    "claude-haiku-5-5",
    "--effort",
    "medium",
    "--output-format",
    "stream-json",
    "--verbose",
    "--tools",
    "",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--safe-mode",
    "--no-session-persistence",
]
RECORDED_MEMORY = r"C:\Users\worker\vbkb\memory"
RECORDED_DOSSIER_SESSION = [  # 20261211-005927-390855-7924
    "-p",
    "--model",
    "sonnet",
    "--effort",
    "medium",
    "--output-format",
    "stream-json",
    "--verbose",
    "--permission-mode",
    "acceptEdits",
    "--add-dir",
    RECORDED_MEMORY,
    "--disallowedTools",
    "Edit(//c/Users/worker/vbkb/memory/**)",
]
# Head of the command line in the new build (order fixed by the test above), without program.
HEADER = 8


def test_without_tools_switches_as_recorded(round_):
    """Without tools: the same switches as in the recording, word for word — plus
    `--disable-slash-commands`, `--safe-mode`, `--no-session-persistence`."""
    choice = defaults.ModelChoice(model="claude-haiku-5-5", effort="medium")
    command = call.command("claude", round_, "documents", choice)
    assert command[0] == "claude"
    assert sorted(command[1:]) == sorted(RECORDED_WITHOUT_TOOLS)
    assert command[1 + HEADER :] == RECORDED_WITHOUT_TOOLS[HEADER:]


def test_without_tools_via_stand_in_program(round_, replace):
    replace.preset(_answer(tests.answer("ok")))
    call.launch(round_, _job("documents"), dossier_id=None)
    [transcript] = replace.calls()
    assert transcript["arguments"][HEADER:] == RECORDED_WITHOUT_TOOLS[HEADER:]


# Write permission of the dossier session, relative to the work folder (the working copy). On
# purpose different from the recording (`--permission-mode acceptEdits` and a ban for the
# memory): without asking (`-p`) `claude` refuses any other
# write, but only with the explicit mode `default`; with "auto" from the computer's settings
# the AI wrote into the memory in the trial run.
ALLOWED_DOSSIER = ["--permission-mode", "default", "--allowedTools", "Edit(./**)"]
# Nothing from the user profile and no settings file of the user:
# with real `claude`, `--safe-mode` alone kept the permission rules of `~/.claude/settings.json`
# (memory written, `secrets.txt` read); only `--setting-sources ""` dropped them.
WITHOUT_USER_SETTINGS = ["--safe-mode", "--setting-sources", ""]


def _dossier_command(memory) -> list[str]:
    state = types.SimpleNamespace(start=types.SimpleNamespace(memory=memory))
    choice = defaults.ModelChoice(model="sonnet", effort="medium")
    return call.command("claude", state, "initial_fill", choice)


def test_dossier_session_allows_only_the_working_copy():
    """Dossier session: head and read permission for the memory as recorded, in front of them the
    stricter switches of the new build (also nothing from the user profile); instead of permission
    mode and write ban for the memory only the write permission for the working copy."""
    command = _dossier_command(PureWindowsPath(RECORDED_MEMORY))
    assert command[1 + HEADER :] == [
        "--tools",
        call.TOOL_DOSSIER,
        "--strict-mcp-config",
        *WITHOUT_USER_SETTINGS,
        "--add-dir",
        RECORDED_MEMORY,
        *ALLOWED_DOSSIER,
    ]
    assert sorted(command[1:]) == sorted(
        [
            *RECORDED_DOSSIER_SESSION[:HEADER],
            "--tools",
            call.TOOL_DOSSIER,
            "--strict-mcp-config",
            *WITHOUT_USER_SETTINGS,
            "--add-dir",
            RECORDED_MEMORY,
            *ALLOWED_DOSSIER,
        ]
    )
    assert "acceptEdits" not in command and "--disallowedTools" not in command


def test_dossier_session_via_stand_in_program_allows_only_the_working_copy(round_, replace):
    copy = working_copy.folder(round_.start.work_dir, DOSSIER)
    copy.mkdir(parents=True)
    replace.preset(_answer(tests.answer("finished")))
    call.launch(round_, _job("update"), dossier_id=DOSSIER)
    [transcript] = replace.calls()
    assert transcript["arguments"][-4:] == ALLOWED_DOSSIER
    assert "--disallowedTools" not in transcript["arguments"]


@pytest.mark.parametrize(
    "path",
    [
        PureWindowsPath(RECORDED_MEMORY),
        PureWindowsPath(r"D:\Ablage\Gedächtnis"),
        PureWindowsPath(r"\\server\freigabe\gedaechtnis"),
        PurePosixPath("/home/firma/gedaechtnis"),
    ],
)
def test_no_volume_and_no_memory_path_except_the_read_permission(path):
    """The memory appears only as the value of `--add-dir` in the command line, exactly as it is
    entered; no rule names a path, no drive letter is converted — whether volume, network path
    or POSIX."""
    command = _dossier_command(path)
    place = command.index("--add-dir")
    assert command[place + 1] == str(path)
    remainder = command[:place] + command[place + 2 :]
    assert remainder[-1] == "Edit(./**)"
    for part in remainder[:-1]:
        assert not any(char in part for char in "/\\:"), part
    assert not hasattr(call, "lock_path") and not hasattr(call, "_VOLUME")


def test_prompt_cache_off_without_tools_on_in_dossier_session(round_, replace):
    """Toolless calls switch the prompt cache off, the dossier session does not; the own
    environment stays untouched."""
    assert call.environment("documents") == {"DISABLE_PROMPT_CACHING": "1"}
    assert call.environment("initial_fill") == {}
    beforehand = dict(os.environ)
    replace.preset(_answer(tests.answer()))
    call.launch(round_, _job("documents"), dossier_id=None)
    assert dict(os.environ) == beforehand


def test_dossier_session_without_dossier_is_a_programming_error(round_, replace):
    with pytest.raises(ValueError, match="needs a dossier"):
        call.launch(round_, _job("update"), dossier_id=None)
    assert replace.calls() == []


def test_unknown_task_type_starts_nothing(round_, replace):
    with pytest.raises(ValueError, match="unknown task type"):
        call.launch(round_, _job("not-a-task"), dossier_id=None)
    assert replace.calls() == []


def test_long_job_arrives_whole_via_stdin(round_, replace):
    """Jobs over 32,767 characters (limit of the Windows command line) arrive in full."""
    text = "Ä" + "x" * 40_000 + "Ende"
    replace.preset(_answer(tests.answer()))
    call.launch(round_, _job(text=text), dossier_id=None)
    [transcript] = replace.calls()
    assert transcript["job"] == text
    assert sum(len(a) for a in transcript["arguments"]) < 1000


# --- Deadline and start failures -------------------------------------------------------------


def test_deadline_from_ai_deadline_s(round_, replace, monkeypatch):
    place = places.with_write(monkeypatch, "vbkb.base.processes.run_with_deadline")
    replace.preset(_answer(tests.answer()))
    call.launch(round_, _job(), dossier_id=None)
    assert place.calls[0].kwargs["deadline_s"] == 7200


def test_timeout_is_job_error_without_windows(locations, replace):
    """A session over its deadline is an error of this job, not a fault of the environment, and
    leaves no windows behind; the whole process tree ends."""
    locations.config_change({"ai": {"deadline_s": 1}})
    round_ = _round(locations)
    replace.preset(_answer(tests.answer(), stuck_s=20))
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer.error_type is Type.JOB
    assert run.result_type is Erg.TIMEOUT and run.window == {}
    assert "1 s" in run.answer.reason
    ledger.close(ledger.open_ledger(round_.start.log_folder))


@pytest.mark.parametrize(
    ("part_output", "error_type"),
    [
        (None, Type.JOB),
        (b"", Type.ENVIRONMENT),
        (tests.init().encode(), Type.ENVIRONMENT),
        ((tests.init() + tests.window()).encode(), Type.ENVIRONMENT),
        ((tests.init() + tests.assistant("lese …")).encode(), Type.JOB),
    ],
)
def test_timeout_notes_whether_output_had_already_come(part_output, error_type):
    """If the AI had already answered, it counts; if only the start line came, it is the
    environment. Without known partial output it counts."""
    assert call.error_type_near_deadline(part_output) is error_type


def test_missing_program_is_environment(round_, replace):
    replace.missing()
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer.error_type is Type.ENVIRONMENT and "nicht gefunden" in run.answer.reason
    assert run.result_type is Erg.ERROR


def test_start_failure_is_environment(round_, replace, monkeypatch):
    """If the start fails (command line too long, program gone), the AI is not reachable."""
    places.feed(
        monkeypatch,
        "vbkb.base.processes.run_with_deadline",
        error=OSError(206, "Der Dateiname oder die Erweiterung ist zu lang"),
    )
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer.error_type is Type.ENVIRONMENT and "gescheitert" in run.answer.reason


# --- Translating the answer ------------------------------------------------------------------


def _classify(stdout="", stderr="", return_value=0, account=""):
    return call.classify(
        output.read(stdout),
        return_value=return_value,
        raw=stdout,
        error_output=stderr,
        account=account,
    )


def test_good_answer_and_empty_answer():
    assert _classify(tests.answer("Text")) == (domain.AiAnswer(text="Text"), Erg.OK)
    assert _classify(tests.result("")) == (domain.AiAnswer(text=""), Erg.OK)


@pytest.mark.parametrize(
    "output_text",
    [
        tests.result('Failed to authenticate. API Error: 401 {"x":1}', error=True, status=401),
        tests.result("OAuth session expired", error=True),
        tests.result("Not logged in · Please run /login", error=True),
        tests.EXPIRE_REAL,
    ],
)
def test_expired_login_is_environment(output_text):
    """401, "OAuth session expired", "Not logged in" — also with an empty status on the text."""
    answer, kind = _classify(tests.init() + output_text, return_value=1)
    assert answer.error_type is Type.ENVIRONMENT and kind is Erg.LOGOUT
    assert answer.reason.startswith("Anmeldung der KI abgelaufen")


def test_login_names_the_account():
    answer, _ = _classify(tests.EXPIRE_REAL, account="ki@firma.example")
    assert "ki@firma.example" in answer.reason


def test_reasons_come_in_the_configured_language():
    """The reason is the explanation for the human (fault "KI angehalten"): English under `en`;
    the message of the program stays as it came."""
    catalog.use("en")
    login, _ = _classify(tests.EXPIRE_REAL, account="ki@firma.example")
    no_answer, _ = _classify("", stderr="kaputt", return_value=1)
    without_text, _ = _classify(tests.result("", error=True))
    assert login.reason.startswith("AI login expired (account ki@firma.example): ")
    assert no_answer.reason == "no answer (exit code 1): kaputt"
    assert without_text.reason == "error without text"


def test_missing_program_in_english(round_, replace):
    catalog.use("en")
    replace.missing()
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer.reason == f"Program {round_.value(defaults.PROGRAM)} not found"


def test_program_from_the_config(tmp_path):
    """The program is the one of `ai_claude.program` — a full path is started even when its
    folder is not in the search path (Linux service: `~/.local/bin`); the stand-in is not put
    on the search path here."""
    program = replace_program.ReplaceProgram(tmp_path / "replace")
    program.preset(_answer(tests.answer("ok")))
    locations = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"ai_claude": {"program": str(program.program)}},
        example=False,
    )
    round_ = _round(locations)
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer == domain.AiAnswer(text="ok")
    assert len(program.calls()) == 1
    ledger.close(ledger.open_ledger(round_.start.log_folder))


def test_login_error_also_without_result_line():
    answer, kind = _classify("", stderr="Invalid API key · Please run /login", return_value=1)
    assert answer.error_type is Type.ENVIRONMENT and kind is Erg.LOGOUT


@pytest.mark.parametrize(
    "notice",
    [
        "Claude AI usage limit reached|1796929200",
        "You've hit your limit · resets 3pm",
        "5-hour limit reached ∙ resets 3pm",
        "API Error: 429 rate_limit_error",
    ],
)
def test_limit_is_quota_and_not_a_login_error(notice):
    answer, kind = _classify(tests.init() + tests.result(notice, error=True), return_value=1)
    assert answer.error_type is Type.QUOTA and kind is Erg.LIMIT


def test_rejected_window_is_quota():
    window = tests.window(reject="five_hour")
    text = tests.init() + window + tests.result("Fehler", error=True)
    answer, kind = _classify(text, return_value=1)
    assert answer.error_type is Type.QUOTA and kind is Erg.LIMIT


def test_limit_message_only_on_stderr():
    """If only a limit message arrives on stderr instead of JSON, the limit is still recognised."""
    answer, kind = _classify("", stderr="You've hit your limit · resets 3pm", return_value=1)
    assert answer.error_type is Type.QUOTA and kind is Erg.LIMIT


def test_overload_is_environment():
    notice = 'API Error: 529 {"type":"overloaded_error"}'
    answer, kind = _classify(tests.result(notice, error=True, status=529), return_value=1)
    assert answer.error_type is Type.ENVIRONMENT and kind is Erg.ERROR


@pytest.mark.parametrize(
    "notice",
    [
        "API Error: Connection error.",
        "API Error: Request timed out.",
        "getaddrinfo ENOTFOUND api.anthropic.com",
        "connect ECONNREFUSED 127.0.0.1:443",
        "read ECONNRESET",
        "fetch failed",
        "socket hang up",
    ],
)
def test_network_error_in_result_line_is_environment(notice):
    """A network error that `claude` reports in its result line is the environment:
    it does not count as an attempt."""
    answer, kind = _classify(tests.init() + tests.result(notice, error=True), return_value=1)
    assert answer.error_type is Type.ENVIRONMENT and kind is Erg.ERROR
    assert notice in answer.reason


def test_ai_error_is_job_error():
    """A 500 or another error that the AI reports itself does not stop anything."""
    notice = 'API Error: 500 {"type":"api_error"}'
    answer, kind = _classify(tests.result(notice, error=True, status=500), return_value=1)
    assert answer == domain.AiAnswer(error_type=Type.JOB, reason=f"500 {notice}")
    assert kind is Erg.ERROR


@pytest.mark.parametrize(
    ("stdout", "stderr", "return_value"),
    [
        ("", "", 0),
        ("broken{", "", 0),
        (tests.init(), "", 0),
        ("Fehlermeldung auf stdout", "", 1),
    ],
)
def test_no_or_unreadable_answer_is_environment(stdout, stderr, return_value):
    """Without a result line there is no answer: environment, never an empty answer; the message
    names return code and output."""
    answer, kind = _classify(stdout, stderr, return_value)
    assert answer.error_type is Type.ENVIRONMENT and kind is Erg.ERROR
    assert f"Rückgabe {return_value}" in answer.reason
    if stdout.startswith("Fehler"):
        assert "Fehlermeldung auf stdout" in answer.reason


def test_reason_is_shortened():
    answer, _ = _classify(tests.result("x" * 5000, error=True))
    assert len(answer.reason) == call.REASON_LENGTH


def test_measured_windows_come_along(round_, replace):
    replace.preset(_answer(tests.answer("ok", state_5h=0.25)))
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.window["5h"].state == 25.0 and run.window["week"].state == 70.0


def test_nonzero_return_code_with_answer_from_the_recording(round_, replace):
    """The run through the stand-in program translates like `classify`."""
    replace.preset(_answer(tests.init() + tests.EXPIRE_REAL, return_value=1))
    run = call.launch(round_, _job(), dossier_id=None)
    assert run.answer.error_type is Type.ENVIRONMENT and run.result_type is Erg.LOGOUT
    assert processes.program_find("claude") is not None


def _value(arguments: list[str], switch: str) -> str:
    return arguments[arguments.index(switch) + 1]
