import json

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import ai_claude
from vbkb_mail.formats import MailError

SCHEMA = {"type": "object", "properties": {"sure": {"type": "boolean"}}}


class Run:
    def __init__(self, output, errors=""):
        self.result = (output if isinstance(output, str) else json.dumps(output), errors)

    def __call__(self, command, prompt):
        self.command, self.prompt = command, prompt
        return self.result


def _answer(run, tmp_path, program="claude", readable=()):
    return ai_claude.answer(
        run, program, "sonnet", "The task", SCHEMA, tmp_path, tmp_path, list(readable)
    )


def test_call_can_only_read(tmp_path):
    run = Run({"structured_output": {"sure": True}})
    assert _answer(run, tmp_path, readable=["/memory", "/project"]) == {"sure": True}
    command = run.command
    assert command[:2] == ["claude", "-p"]
    assert command[command.index("--model") + 1] == "sonnet"
    assert command[command.index("--tools") + 1] == "Read,Glob,Grep"
    assert command[command.index("--setting-sources") + 1] == ""
    assert command[command.index("--permission-prompts") + 1] == "none"
    assert {
        "--restricted",
        "--safe-mode",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
    } <= set(command)
    assert json.loads(command[command.index("--json-schema") + 1]) == SCHEMA
    assert command[command.index("--add-dir") + 1 :] == ["/memory", "/project"]
    assert run.prompt == "The task"


def test_nothing_readable(tmp_path):
    run = Run({"structured_output": {}})
    _answer(run, tmp_path)
    assert "--add-dir" not in run.command


@pytest.mark.parametrize("program", ["claude.cmd", "CLAUDE.CMD", "claude.bat"])
def test_batch_file_gets_the_schema_in_the_prompt(tmp_path, program):
    run = Run({"result": '{"sure": true}'})
    assert _answer(run, tmp_path, program) == '{"sure": true}'
    assert not [part for part in run.command if '"' in part]
    assert run.prompt.startswith("The task\n")
    assert run.prompt.endswith(json.dumps(SCHEMA))


@pytest.mark.parametrize(
    ("output", "errors", "reason"),
    [
        ({"is_error": True, "result": "You've hit your limit"}, "", "You've hit your limit"),
        ({"is_error": True, "result": "x" * 400}, "", "x" * 300),
        ({"is_error": True, "subtype": "error_max_turns"}, "", "error_max_turns"),
        ("", "unknown option '--restricted'\n", "unknown option '--restricted'"),
        ("Not logged in", "", "Not logged in"),
        ('{"result": "bro', "", '{"result": "bro'),
        ("[1]", "", "[1]"),
        ("", "", "no answer"),
    ],
)
def test_failure_carries_the_message_of_the_program(tmp_path, output, errors, reason):
    with pytest.raises(MailError) as caught:
        _answer(Run(output, errors), tmp_path)
    assert (caught.value.code, caught.value.values) == ("ai_failed", {"reason": reason})


def test_warning_on_the_error_output_does_no_harm(tmp_path):
    run = Run({"structured_output": {"sure": True}}, "warning: update available")
    assert _answer(run, tmp_path) == {"sure": True}
