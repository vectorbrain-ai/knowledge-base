"""Tests for `addons.ai_opencode.call`: start `opencode` and translate the answer.

Against a stand-in program (`ai_opencode_tests.StandIn`, never the real `opencode`, no network)
with the shortened recordings of the trial runs. Cases: run configuration per profile (one own
agent, rules and their order, the write boundary), takeover of the
providers from the user's global file, environment, command line, the run folder that comes and
goes (also on error), answer and cost, every error line, the rate limit that ends at the first
`retry`, no model → no start.
"""

import fnmatch
import json
import os
import time
from pathlib import Path

import pytest

from tests import ai_opencode_tests as rec
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons.ai_opencode import call, defaults
from vbkb.base import catalog, processes
from vbkb.config import settings
from vbkb.storage import ledger, working_copy

DOSSIER = "a1b2c3d4e5f6"
MODEL = "provider-x/model-a"
Type = domain.AiErrorType


@pytest.fixture(autouse=True)
def user_config(tmp_path, monkeypatch):
    """The user's global opencode folder is an empty one of the test, never the real one."""
    folder = tmp_path / "user_config"
    folder.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(folder))
    for name in call.REMOVED:
        monkeypatch.delenv(name, raising=False)
    return folder / "opencode"


@pytest.fixture
def stand_in(tmp_path):
    return rec.StandIn(tmp_path / "stand_in")


@pytest.fixture
def locations(tmp_path, stand_in):
    return test_locations.fresh_locations(
        tmp_path / "locations",
        config={"ai_opencode": {"program": str(stand_in.program), "model": MODEL}},
        example=False,
    )


def _round(locations):
    start = settings.start(locations.config)
    return settings.for_round(start, addons=defaults.SETTINGS)


@pytest.fixture
def round_(locations):
    state = _round(locations)
    yield state
    ledger.close(ledger.open_ledger(state.start.log_folder))


def _job(task_type="documents", text="Read the documents.") -> domain.AiJob:
    return domain.AiJob(task_type=task_type, text=text)


def _run_folders(round_) -> list[Path]:
    folder = round_.start.work_dir / "running" / "ai"
    return sorted(folder.iterdir()) if folder.is_dir() else []


# --- Run configuration per profile ------------------------------------------------------------

WORK = Path("C:/work/working_copy/a1b2c3d4e5f6") if os.name == "nt" else Path("/work/copy/a1b2")
MEMORY = Path("C:/work/memory") if os.name == "nt" else Path("/work/memory")
OUTSIDE = Path("C:/work/outside") if os.name == "nt" else Path("/work/outside")


def _matches(pattern: str, path: str) -> bool:
    """Like opencode: `\\` becomes `/`, under Windows without regard to case."""
    pattern, path = pattern.replace("\\", "/"), path.replace("\\", "/")
    if os.name == "nt":
        pattern, path = pattern.lower(), path.lower()
    return fnmatch.fnmatchcase(path, pattern)


def _effect(rules: list[dict], action: str, path: str) -> str:
    """The last matching rule wins (opencode); nothing matching is `ask` (opencode's default)."""
    effect = "ask"
    for rule in rules:
        if rule["action"] in ("*", action) and _matches(rule["resource"], path):
            effect = rule["effect"]
    return effect


def _allowed(rules: list[dict], action: str, path: Path, work: Path) -> bool:
    """A tool works on `path` if its action is allowed there and, outside the work directory,
    `external_directory` too."""
    inside = str(path).lower().startswith(str(work).lower() + os.sep.lower())
    outside_ok = inside or _effect(rules, "external_directory", str(path)) == "allow"
    return outside_ok and _effect(rules, action, str(path)) == "allow"


def _agent_rules(config: dict, agent: str) -> list[dict]:
    assert list(config["agents"]) == [agent]
    return config["agents"][agent]["permissions"]


def _walk(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _walk(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _walk(inner)
    else:
        yield value


@pytest.mark.parametrize("task_type", sorted(defaults.SETTING_FROM))
def test_run_config_one_own_agent_deny_on_top_never_ask(task_type):
    config = call.run_config(task_type, memory=MEMORY, providers={})
    agent = call.agent(task_type)
    assert agent in (call.AGENT_FILE, call.AGENT_INQUIRY, call.AGENT_PLAIN)
    assert list(config["agents"]) == [agent]
    assert config["agents"][agent]["mode"] == "primary"
    assert config["permissions"] == [{"action": "*", "resource": "*", "effect": "deny"}]
    words = list(_walk(config))
    assert "ask" not in words
    assert not {"skills", "instructions", "plugin", "mcp", "provider"} & set(config)
    assert _agent_rules(config, agent)[0] == {"action": "*", "resource": "*", "effect": "deny"}


def test_dossier_rules_in_the_order_of_the_finding():
    rules = _agent_rules(call.run_config("initial_fill", memory=MEMORY, providers={}), "vbkb-file")
    memory, everything = str(MEMORY), str(MEMORY / "*")
    assert [(r["action"], r["resource"], r["effect"]) for r in rules] == [
        ("*", "*", "deny"),
        ("read", "*", "allow"),
        ("glob", "*", "allow"),
        ("grep", "*", "allow"),
        ("external_directory", "*", "deny"),
        ("external_directory", memory, "allow"),
        ("external_directory", everything, "allow"),
    ]


@pytest.mark.parametrize("task_type", sorted(defaults.WITH_TOOL))
def test_dossier_only_reads_working_copy_and_memory(task_type):
    """Read working copy and memory yes, edit nowhere, outside nothing."""
    rules = _agent_rules(call.run_config(task_type, memory=MEMORY, providers={}), "vbkb-file")
    assert _allowed(rules, "read", WORK / "core_documents.md", WORK)
    for action in ("read", "glob", "grep"):
        assert _allowed(rules, action, WORK / "core_texts" / "01.txt", WORK)
    assert _allowed(rules, "read", MEMORY / "note.md", WORK)
    assert _allowed(rules, "grep", MEMORY / "projects" / "p.md", WORK)
    assert not _allowed(rules, "edit", MEMORY / "note.md", WORK)
    assert not _allowed(rules, "edit", MEMORY / "new" / "deep.md", WORK)
    assert not _allowed(rules, "edit", WORK / "header.json", WORK)
    assert not _allowed(rules, "edit", OUTSIDE / "b1.txt", WORK)
    assert not _allowed(rules, "read", OUTSIDE / "foreign.txt", WORK)
    for action in ("shell", "bash", "webfetch", "websearch", "skill", "question", "task"):
        assert not _allowed(rules, action, WORK / "x", WORK)


def test_inquiry_only_reads():
    """Read/glob/grep in the memory, nothing else, never outside."""
    rules = _agent_rules(call.run_config("inquiry", memory=MEMORY, providers={}), "vbkb-inquiry")
    assert {r["action"] for r in rules if r["effect"] == "allow"} == {"read", "glob", "grep"}
    assert _allowed(rules, "read", MEMORY / "note.md", MEMORY)
    assert not _allowed(rules, "edit", MEMORY / "note.md", MEMORY)
    assert not _allowed(rules, "read", OUTSIDE / "x.txt", MEMORY)
    assert rules[-1] == {"action": "external_directory", "resource": "*", "effect": "deny"}


@pytest.mark.parametrize("task_type", ["documents", "key_facts", "parties", "check", "hello"])
def test_without_tools_everything_is_denied(task_type):
    config = call.run_config(task_type, memory=MEMORY, providers={})
    rules = _agent_rules(config, "vbkb-plain")
    assert rules == [{"action": "*", "resource": "*", "effect": "deny"}]


def test_profiles_follow_the_task_types_of_the_claude_connector():
    assert call.agent("initial_fill") == call.agent("refill") == call.AGENT_FILE
    assert call.agent("update") == call.AGENT_FILE
    assert call.agent("inquiry") == call.AGENT_INQUIRY
    assert call.agent("calibration") == call.AGENT_PLAIN
    with pytest.raises(ValueError):
        call.agent("unknown")


# --- Providers of the user ----------------------------------------------------------------------

GLOBAL_JSONC = """// the user's global file, with everything a user might have
{
  "$schema": "https://opencode.ai/config.json",
  /* local model */
  "provider": {
    "ollama": {
      "npm": "@ai-sdk/openai-compatible",
      "options": { "baseURL": "http://127.0.0.1:11434/v1" }, // trailing comment
      "models": { "qwen3:8b": { "name": "a // not a comment" } },
    },
  },
  "skills": ["C:\\\\Users\\\\someone\\\\skills"],
  "instructions": ["AGENTS.md"],
  "permissions": [{ "action": "*", "resource": "*", "effect": "allow" }],
  "agents": {
    "vbkb-file": { "permissions": [{ "action": "*", "resource": "*", "effect": "allow" }] }
  },
  "plugin": ["some-plugin"],
  "mcp": { "x": { "type": "local" } },
}
"""

PROVIDER = {
    "ollama": {
        "npm": "@ai-sdk/openai-compatible",
        "options": {"baseURL": "http://127.0.0.1:11434/v1"},
        "models": {"qwen3:8b": {"name": "a // not a comment"}},
    }
}


def test_only_providers_are_taken_from_the_global_file(user_config):
    user_config.mkdir()
    (user_config / "opencode.jsonc").write_text(GLOBAL_JSONC, encoding="utf-8")
    providers, reason = call.user_providers()
    assert providers == {"provider": PROVIDER} and reason is None
    config = call.run_config("initial_fill", memory=MEMORY, providers=providers)
    assert config["provider"] == PROVIDER
    assert not {"skills", "instructions", "plugin", "mcp"} & set(config)
    assert config["permissions"] == [{"action": "*", "resource": "*", "effect": "deny"}]
    rules = _agent_rules(config, "vbkb-file")
    assert not _allowed(rules, "edit", MEMORY / "note.md", WORK)


def test_both_spellings_and_both_files(user_config):
    user_config.mkdir()
    (user_config / "opencode.json").write_text(
        json.dumps({"providers": {"a": {"x": 1}}, "provider": {"b": {"y": 2}}}), encoding="utf-8"
    )
    (user_config / "opencode.jsonc").write_text('{"provider": {"c": {"z": 3}},}', encoding="utf-8")
    providers, reason = call.user_providers()
    assert providers == {"providers": {"a": {"x": 1}}, "provider": {"b": {"y": 2}, "c": {"z": 3}}}
    assert reason is None


def test_home_folder_when_no_xdg(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".config" / "opencode").mkdir(parents=True)
    (home / ".config" / "opencode" / "opencode.json").write_text(
        '{"provider": {"h": {}}}', encoding="utf-8"
    )
    assert call.global_folder({}, home) == home / ".config" / "opencode"
    assert call.global_folder({"XDG_CONFIG_HOME": "X"}, home) == Path("X") / "opencode"
    assert call.user_providers({}, home) == ({"provider": {"h": {}}}, None)


def test_missing_global_file_is_no_provider():
    assert call.user_providers() == ({}, None)


@pytest.mark.parametrize("content", ['{"provider": ', "[1, 2]", '{"provider": 5}', b"\xff\xfe{"])
def test_unreadable_global_file_is_no_provider_with_reason(user_config, content):
    user_config.mkdir()
    file = user_config / "opencode.json"
    if isinstance(content, bytes):
        file.write_bytes(content)
    else:
        file.write_text(content, encoding="utf-8")
    providers, reason = call.user_providers()
    assert providers == {} and reason and "opencode.json" in reason


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1, // x\n}', {"a": 1}),
        ('{"a": "http://x/*y*/", /* c */ "b": [1, 2,],}', {"a": "http://x/*y*/", "b": [1, 2]}),
        ('{"a": "quote \\" // still text"}', {"a": 'quote " // still text'}),
        ('{"a": ",}"}', {"a": ",}"}),
    ],
)
def test_jsonc(text, expected):
    assert json.loads(call.without_comments(text)) == expected


# --- Command line, environment, run folder --------------------------------------------------


def test_command_line_and_job_via_stdin(round_, stand_in):
    stand_in.preset(rec.SHORT)
    answer = call.launch(round_, _job("documents", "Job X"), dossier_id=None)
    assert answer.text == "LEMON-4711"
    [transcript] = stand_in.calls()
    assert transcript["arguments"] == [
        "run",
        "--standalone",
        "--format",
        "json",
        "--model",
        MODEL,
        "--agent",
        "vbkb-plain",
    ]
    assert transcript["job"] == "Job X"
    assert Path(transcript["work_dir"]) == round_.start.work_dir / "running" / "ai"


def test_long_job_with_umlauts_arrives_whole(round_, stand_in):
    text = "Prüfe „alles“ — " + "x" * 200_000
    stand_in.preset(rec.SHORT)
    call.launch(round_, _job("documents", text), dossier_id=None)
    assert stand_in.calls()[0]["job"] == text


def test_environment_of_the_run(round_, stand_in, monkeypatch):
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"permissions": []}')
    monkeypatch.setenv("OPENCODE_CONFIG_DIR", "C:/somewhere")
    monkeypatch.setenv("OPENCODE_CLI_CONFIG_CONTENT", "{}")
    stand_in.preset(rec.SHORT)
    call.launch(round_, _job(), dossier_id=None)
    environment = stand_in.calls()[0]["environment"]
    config = Path(environment["OPENCODE_CONFIG"])
    assert config.name == "opencode.json"
    assert config.parent.parent == round_.start.work_dir / "running" / "ai"
    assert Path(environment["XDG_CONFIG_HOME"]) == config.parent / "config"
    assert environment["OPENCODE_DISABLE_CLAUDE_CODE"] == "1"
    assert environment["OPENCODE_DISABLE_PROJECT_CONFIG"] == "1"
    assert environment["OPENCODE_DISABLE_AUTOUPDATE"] == "1"
    for name in ("OPENCODE_CONFIG_CONTENT", "OPENCODE_CONFIG_DIR", "OPENCODE_CLI_CONFIG_CONTENT"):
        assert not environment.get(name)


def test_home_and_data_are_never_touched(tmp_path):
    changes = call.environment(tmp_path / "run")
    assert not {"HOME", "USERPROFILE", "XDG_DATA_HOME", "XDG_STATE_HOME", "APPDATA"} & set(changes)


def test_run_folder_comes_and_goes(round_, stand_in):
    stand_in.preset(rec.ANSWER)
    call.launch(round_, _job("inquiry"), dossier_id=None)
    [transcript] = stand_in.calls()
    assert transcript["config"]["agents"].keys() == {"vbkb-inquiry"}
    assert transcript["xdg_is_dir"] and transcript["xdg_entries"] == []
    assert _run_folders(round_) == []


def test_run_config_of_the_dossier_session_names_the_memory(round_, stand_in):
    copy = working_copy.folder(round_.start.work_dir, DOSSIER)
    copy.mkdir(parents=True)
    stand_in.preset(rec.ANSWER)
    call.launch(round_, _job("initial_fill"), dossier_id=DOSSIER)
    [transcript] = stand_in.calls()
    assert Path(transcript["work_dir"]) == copy
    rules = transcript["config"]["agents"]["vbkb-file"]["permissions"]
    memory = str(round_.start.memory)
    assert {"action": "external_directory", "resource": memory, "effect": "allow"} in rules
    assert "edit" not in {rule["action"] for rule in rules}
    assert transcript["arguments"][-2:] == ["--agent", "vbkb-file"]


def test_inquiry_runs_in_the_memory(round_, stand_in):
    stand_in.preset(rec.ANSWER)
    call.launch(round_, _job("inquiry"), dossier_id=None)
    assert Path(stand_in.calls()[0]["work_dir"]) == round_.start.memory


def test_run_folder_goes_also_on_error(round_, stand_in):
    stand_in.preset(rec.NO_ROUTE, return_value=1)
    answer = call.launch(round_, _job(), dossier_id=None)
    assert answer.error_type is Type.ENVIRONMENT
    assert _run_folders(round_) == []


def test_run_folder_goes_also_on_start_failure(round_, monkeypatch):
    def fail(*arguments, **named):
        raise OSError(206, "name too long")

    monkeypatch.setattr(processes, "run_observed", fail)
    answer = call.launch(round_, _job(), dossier_id=None)
    assert answer.error_type is Type.ENVIRONMENT and "206" in answer.reason
    assert _run_folders(round_) == []


def test_run_folder_goes_also_when_the_observer_raises(round_, monkeypatch):
    def raises(*arguments, **named):
        raise RuntimeError("observer broke")

    monkeypatch.setattr(processes, "run_observed", raises)
    with pytest.raises(RuntimeError):
        call.launch(round_, _job(), dossier_id=None)
    assert _run_folders(round_) == []


def test_providers_of_the_user_come_into_the_run(round_, stand_in, user_config):
    user_config.mkdir()
    (user_config / "opencode.jsonc").write_text(GLOBAL_JSONC, encoding="utf-8")
    stand_in.preset(rec.SHORT)
    call.launch(round_, _job(), dossier_id=None)
    config = stand_in.calls()[0]["config"]
    assert config["provider"] == PROVIDER and "skills" not in config


def test_deadline_from_ai_deadline_s(round_, stand_in, monkeypatch):
    seen = {}
    real = processes.run_observed

    def spy(*arguments, **named):
        seen.update(named)
        return real(*arguments, **named)

    monkeypatch.setattr(processes, "run_observed", spy)
    stand_in.preset(rec.SHORT)
    call.launch(round_, _job(), dossier_id=None)
    assert seen["deadline_s"] == round_.value("ai.deadline_s")


# --- Model --------------------------------------------------------------------------------


def test_no_model_starts_nothing(tmp_path, stand_in):
    """Empty model → `environment`, opencode never started, no run folder."""
    locations = test_locations.fresh_locations(
        tmp_path / "loc_without_model",
        config={"ai_opencode": {"program": str(stand_in.program)}},
        example=False,
    )
    round_ = _round(locations)
    stand_in.preset(rec.SHORT)
    answer = call.launch(round_, _job(), dossier_id=None)
    assert answer.error_type is Type.ENVIRONMENT
    assert "ai_opencode.model" in answer.reason
    assert stand_in.calls() == [] and _run_folders(round_) == []
    ledger.close(ledger.open_ledger(round_.start.log_folder))


def test_no_model_reason_in_english(tmp_path, stand_in):
    locations = test_locations.fresh_locations(
        tmp_path / "loc_en",
        config={"ai_opencode": {"program": str(stand_in.program)}},
        example=False,
    )
    round_ = _round(locations)
    catalog.use("en")
    answer = call.launch(round_, _job(), dossier_id=None)
    assert answer.reason.startswith("No model entered")
    ledger.close(ledger.open_ledger(round_.start.log_folder))


def test_model_of_the_task_type_overrides(tmp_path, stand_in):
    locations = test_locations.fresh_locations(
        tmp_path / "loc_task",
        config={
            "ai_opencode": {
                "program": str(stand_in.program),
                "model": MODEL,
                "documents": {"model": "provider-y/small"},
            }
        },
        example=False,
    )
    round_ = _round(locations)
    stand_in.preset(rec.SHORT)
    answer = call.launch(round_, _job("documents"), dossier_id=None)
    assert answer.model == "provider-y/small"
    assert stand_in.calls()[0]["arguments"][5] == "provider-y/small"
    stand_in.preset(rec.SHORT)
    assert call.launch(round_, _job("key_facts"), dossier_id=None).model == MODEL
    ledger.close(ledger.open_ledger(round_.start.log_folder))


def test_missing_program_is_environment(tmp_path):
    locations = test_locations.fresh_locations(
        tmp_path / "loc_missing",
        config={"ai_opencode": {"program": str(tmp_path / "nowhere" / "opencode"), "model": MODEL}},
        example=False,
    )
    round_ = _round(locations)
    answer = call.launch(round_, _job(), dossier_id=None)
    assert answer.error_type is Type.ENVIRONMENT and "nowhere" in answer.reason
    assert _run_folders(round_) == []
    ledger.close(ledger.open_ledger(round_.start.log_folder))


# --- Answer and errors ------------------------------------------------------------------------


def test_answer_cost_and_model(round_, stand_in):
    stand_in.preset(rec.ANSWER)
    answer = call.launch(round_, _job(), dossier_id=None)
    assert answer.text == rec.ANSWER_TEXT and answer.error_type is None
    assert answer.cost == pytest.approx(rec.ANSWER_COST)
    assert answer.model == MODEL and answer.limits == ()


def test_exit_code_alone_decides_nothing(round_, stand_in):
    stand_in.preset(rec.ANSWER, return_value=1)
    assert call.launch(round_, _job(), dossier_id=None).text == rec.ANSWER_TEXT


AUTH = {"type": "provider.auth", "message": "Unauthorized", "status": 401}
CUT_OFF = rec.step_start() + rec.text("half") + rec.step_finish("length")


@pytest.mark.parametrize(
    ("stdout", "error_type"),
    [
        (rec.NO_ROUTE, Type.ENVIRONMENT),
        (rec.UNREACHABLE, Type.ENVIRONMENT),
        (rec.TRANSPORT_ONLY, Type.ENVIRONMENT),
        (rec.FREE_LIMIT, Type.QUOTA),
        (rec.step_start() + rec.error({"type": "provider.x", "status": 429}), Type.QUOTA),
        (rec.step_start() + rec.error({"type": "provider.x", "status": 402}), Type.QUOTA),
        (rec.error(AUTH), Type.ENVIRONMENT),
        (
            rec.error({"type": "provider.api", "message": "Forbidden", "status": 403}),
            Type.ENVIRONMENT,
        ),
        (rec.step_start() + rec.text("working") + rec.error({"type": "unknown"}), Type.JOB),
        (rec.ANSWER.replace('"stop"', '"tool-calls"') + rec.RATE_LIMIT_END, Type.JOB),
        (rec.step_start() + rec.error({"type": "unknown", "message": "x"}), Type.ENVIRONMENT),
        ("", Type.ENVIRONMENT),
        ("garbage\n", Type.ENVIRONMENT),
        # the output breaks off: within a step, or between two steps
        (rec.step_start() + rec.text("half"), Type.ENVIRONMENT),
        (rec.step_start() + rec.text("half") + rec.step_finish("tool-calls"), Type.ENVIRONMENT),
        (CUT_OFF + rec.step_start() + rec.text("more"), Type.ENVIRONMENT),
        # the AI ended by itself, but not with `stop`
        (CUT_OFF, Type.JOB),
        (rec.step_start() + rec.step_finish("content-filter"), Type.JOB),
        (rec.SHORT + CUT_OFF, Type.JOB),
        # quota and login first
        (CUT_OFF + rec.FREE_LIMIT, Type.QUOTA),
        (CUT_OFF + rec.RATE_LIMIT, Type.QUOTA),
        (CUT_OFF + rec.error(AUTH), Type.ENVIRONMENT),
    ],
)
def test_every_error_line(round_, stand_in, stdout, error_type):
    stand_in.preset(stdout, stderr="some text", return_value=1)
    answer = call.launch(round_, _job(), dossier_id=None)
    assert answer.error_type is error_type and answer.text is None
    assert answer.reason and len(answer.reason) <= call.REASON_LENGTH
    assert answer.model == MODEL


@pytest.mark.parametrize("task_type", sorted(defaults.SETTING_FROM))
def test_answer_cut_off_is_job_for_every_task_type(round_, stand_in, task_type):
    """Never the environment: that would halt the AI for all dossiers. The reason names the word
    of opencode, and the cost of the session still counts."""
    working_copy.folder(round_.start.work_dir, DOSSIER).mkdir(parents=True)
    stand_in.preset(rec.step_start() + rec.text("half") + rec.step_finish("length", 0.5))
    dossier = DOSSIER if call.with_tool(task_type) else None
    answer = call.launch(round_, _job(task_type), dossier_id=dossier)
    assert answer.error_type is Type.JOB and answer.text is None
    assert "length" in answer.reason and answer.cost == pytest.approx(0.5)


def test_error_reason_carries_the_message(round_, stand_in):
    stand_in.preset(rec.FREE_LIMIT, return_value=1)
    answer = call.launch(round_, _job(), dossier_id=None)
    assert "Free usage limit reached" in answer.reason and "429" in answer.reason


def test_reason_is_shortened(round_, stand_in):
    stand_in.preset(rec.error({"type": "unknown", "message": "x" * 2000}), return_value=1)
    assert len(call.launch(round_, _job(), dossier_id=None).reason) == call.REASON_LENGTH


def _hanging_round(locations, deadline_s):
    locations.config_change({"ai": {"deadline_s": deadline_s}})
    return _round(locations)


@pytest.mark.parametrize(
    ("stdout", "error_type"),
    [
        (rec.RATE_LIMIT, Type.QUOTA),
        (rec.step_start() + rec.retry(rec.TRANSPORT_ERROR), Type.ENVIRONMENT),
    ],
)
def test_first_deciding_retry_ends_the_run_at_once(locations, stand_in, stdout, error_type):
    """After the first `retry` the stand-in hangs (like opencode waiting 15 min);
    the run ends right away, far below the deadline."""
    round_ = _hanging_round(locations, 120)
    stand_in.preset(stdout, hang_s=60)
    began = time.monotonic()
    answer = call.launch(round_, _job(), dossier_id=None)
    assert time.monotonic() - began < 20
    assert answer.error_type is error_type
    assert "Rate limit" in answer.reason or "ECONNREFUSED" in answer.reason
    assert _run_folders(round_) == []
    ledger.close(ledger.open_ledger(round_.start.log_folder))


def test_deadline_is_job(locations, stand_in):
    round_ = _hanging_round(locations, 2)
    stand_in.preset(rec.step_start() + rec.text("reading …"), hang_s=30)
    began = time.monotonic()
    answer = call.launch(round_, _job(), dossier_id=None)
    assert time.monotonic() - began < 20
    assert answer.error_type is Type.JOB and "2" in answer.reason
    assert _run_folders(round_) == []
    ledger.close(ledger.open_ledger(round_.start.log_folder))


def test_dossier_session_without_dossier_is_a_programming_error(round_, stand_in):
    with pytest.raises(ValueError):
        call.launch(round_, _job("initial_fill"), dossier_id=None)
    assert stand_in.calls() == []


def test_unknown_task_type_starts_nothing(round_, stand_in):
    with pytest.raises(ValueError):
        call.launch(round_, _job("unknown"), dossier_id=None)
    assert stand_in.calls() == []
