import json
import os
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import ai_opencode, workstation
from vbkb_mail.formats import MailError

SCHEMA = {"type": "object", "properties": {"sure": {"type": "boolean"}}}
DENY_ALL = {"action": "*", "resource": "*", "effect": "deny"}


def _lines(*events):
    return "".join(json.dumps(event) + "\n" for event in events)


def _text(text):
    return {"type": "text", "part": {"text": text}}


def _finish(reason):
    return {"type": "step_finish", "part": {"reason": reason}}


START = {"type": "step_start", "part": {}}
GOOD = _lines(START, _text('{"sure": '), _text("true}"), _finish("stop"))
LIMIT = {
    "type": "retry",
    "error": {"type": "provider.rate-limit", "status": 429, "message": "Free usage limit reached"},
}


class Run:
    """Stands in for `ai_run._run`; keeps every call and the configuration at that moment."""

    def __init__(self, output=GOOD, errors="", fails=None, delete_fails=None):
        self.output, self.errors = output, errors
        self.fails, self.delete_fails = fails, delete_fails
        self.calls = []

    def __call__(self, command, prompt="", environment=None, enough=None, cleanup_s=None):
        file = environment["OPENCODE_CONFIG"]
        config = json.loads(Path(file).read_text("utf-8")) if file else None
        self.calls.append((command, prompt, environment, config, cleanup_s))
        if cleanup_s is not None:
            folder = Path(environment["XDG_CONFIG_HOME"]).parents[1]
            self.left = [*folder.glob("private/*.json"), *folder.glob("work/attachments")]
            if self.delete_fails:
                raise self.delete_fails
            return "", ""
        if self.fails:
            raise self.fails
        return self.output, self.errors


@pytest.fixture(autouse=True)
def user_config(monkeypatch):
    config = {"provider": {"local": {"options": {"apiKey": "k"}}}, "model": "local/m", "mcp": {}}
    monkeypatch.setattr(workstation, "opencode_config", lambda: config)


def _answer(run, tmp_path, model="local/m", readable=()):
    work, private = tmp_path / "work", tmp_path / "private"
    (work / "attachments").mkdir(parents=True)
    private.mkdir()
    return ai_opencode.answer(run, "opencode", model, "Task", SCHEMA, work, private, list(readable))


def _reason(run, tmp_path):
    with pytest.raises(MailError) as caught:
        _answer(run, tmp_path)
    assert caught.value.code == "ai_failed"
    return caught.value.values["reason"]


def test_call(tmp_path):
    run = Run()
    assert _answer(run, tmp_path) == '{"sure": true}'
    command, prompt, *_ = run.calls[0]
    assert command[:5] == ["opencode", "run", "--standalone", "--format", "json"]
    assert command[command.index("--model") + 1] == "local/m"
    assert command[command.index("--agent") + 1] == "vbkb-mail"
    assert prompt.startswith("Task\n")
    assert prompt.endswith(json.dumps(SCHEMA))


def test_configuration_can_only_read(tmp_path):
    run = Run()
    _answer(run, tmp_path, readable=["/memory"])
    config = run.calls[0][3]
    assert config.keys() == {"$schema", "provider", "snapshots", "permissions", "agents"}
    # The working folder is a Git project: opencode would keep copies of the attachments.
    assert config["snapshots"] is False
    assert config["provider"] == {"local": {"options": {"apiKey": "k"}}}
    assert config["permissions"] == [DENY_ALL]
    assert list(config["agents"]) == ["vbkb-mail"]
    rules = config["agents"]["vbkb-mail"]["permissions"]
    assert rules[0] == DENY_ALL
    assert [(r["action"], r["resource"], r["effect"]) for r in rules[1:]] == [
        ("read", "*", "allow"),
        ("glob", "*", "allow"),
        ("grep", "*", "allow"),
        ("external_directory", "*", "deny"),
        ("external_directory", "/memory", "allow"),
        ("external_directory", os.path.join("/memory", "*"), "allow"),
    ]


def test_environment_keeps_the_settings_of_the_user_out(tmp_path, monkeypatch):
    removed = ["OPENCODE_CONFIG_CONTENT", "OPENCODE_CLI_CONFIG_CONTENT", "OPENCODE_CONFIG_DIR"]
    # These two would make another folder the project that opencode may read.
    removed += ["GIT_DIR", "GIT_WORK_TREE"]
    for name in removed:
        monkeypatch.setenv(name, "x")
    run = Run()
    _answer(run, tmp_path)
    environment = run.calls[0][2]
    assert Path(environment["OPENCODE_CONFIG"]).parent == tmp_path / "private"
    assert environment["XDG_CONFIG_HOME"] == str(tmp_path / "private" / "config")
    assert (tmp_path / "private" / "config").is_dir()
    for name in ("CLAUDE_CODE", "PROJECT_CONFIG", "AUTOUPDATE"):
        assert environment["OPENCODE_DISABLE_" + name] == "1"
    for name in removed:
        assert name not in environment
    assert "PATH" in environment


@pytest.mark.parametrize("fails", [None, MailError("ai_cancelled"), MailError("ai_timeout")])
def test_session_is_deleted_after_every_run(tmp_path, fails):
    run = Run(fails=fails)
    if fails:
        with pytest.raises(MailError, match=fails.code):
            _answer(run, tmp_path)
    else:
        _answer(run, tmp_path)
    first, second = run.calls
    session = first[0][first[0].index("--session") + 1]
    assert session.startswith("ses_")
    assert second[0] == ["opencode", "--standalone", "session", "delete", session]
    assert second[4] == 10
    # The login data and the copies are gone before Thunderbird can end the helper.
    assert run.left == []


@pytest.mark.parametrize("error", [MailError("ai_timeout"), OSError("gone")])
def test_failed_delete_has_no_consequence(tmp_path, error):
    assert _answer(Run(delete_fails=error), tmp_path) == '{"sure": true}'


def test_every_run_has_its_own_session(tmp_path):
    ids = set()
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
        run = Run()
        _answer(run, tmp_path / name)
        ids.add(run.calls[1][0][-1])
    assert len(ids) == 2


def test_no_model(tmp_path):
    run = Run()
    with pytest.raises(MailError, match="ai_no_model"):
        _answer(run, tmp_path, model="")
    assert run.calls == []


def test_only_the_last_step_is_the_answer(tmp_path):
    steps = _lines(START, _text("Let me look."), _finish("tool-calls"))
    assert _answer(Run(steps + "no json\n" + GOOD), tmp_path) == '{"sure": true}'


def test_line_separator_inside_a_text(tmp_path):
    event = json.dumps(_text("a\u2028b"), ensure_ascii=False)
    output = _lines(START) + event + "\n" + _lines(_finish("stop"))
    assert _answer(Run(output), tmp_path) == "a\u2028b"


@pytest.mark.parametrize(
    ("output", "errors", "reason"),
    [
        (_lines(START, _text("{"), _finish("length")), "", "answer cut off: length"),
        # opencode lets the AI go on after a cut: the last step is only the rest.
        (_lines(START, _text("{"), _finish("length")) + GOOD, "", "answer cut off: length"),
        (_lines(START, _text("{")), "", "no answer"),
        (_lines(START, _text("Wait."), _finish("tool-calls")), "", "no answer"),
        ("", "\x1b[91mError:\x1b[0m bad agent", "Error: bad agent"),
        (_lines(LIMIT), "", "429 Free usage limit reached"),
        (_lines({"type": "error", "error": {"message": "x" * 400}}), "", "x" * 300),
        (
            _lines({"type": "error", "error": {"type": "provider.no-route"}}),
            "",
            "provider.no-route",
        ),
        (_lines({"type": "error"}), "", "unknown error"),
    ],
)
def test_failure_carries_the_message_of_the_program(tmp_path, output, errors, reason):
    assert _reason(Run(output, errors), tmp_path) == reason


def test_cut_without_text_does_not_spoil_the_answer(tmp_path):
    assert _answer(Run(_lines(START, _finish("length")) + GOOD), tmp_path) == '{"sure": true}'


@pytest.mark.parametrize(
    ("error", "hopeless"),
    [
        (LIMIT["error"], True),
        ({"type": "provider.transport"}, True),
        ({"type": "provider.free-limit"}, True),
        ({"type": "other", "status": 402}, True),
        ({"type": "provider.overloaded", "status": 529}, False),
        ("text", False),
        ({"type": ["list"], "status": {}}, False),
    ],
)
def test_which_retry_ends_the_run(error, hopeless):
    line = json.dumps({"type": "retry", "error": error}).encode()
    assert ai_opencode._is_hopeless(line) is hopeless
