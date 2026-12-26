"""Asks opencode: how it is called and what its output means.

The output is one JSON object per line: per step `step_start`, `text` and `tool_use`, then
`step_finish` with the reason (`stop` at the end of the answer). `retry` means that opencode wants
to try again, possibly only after minutes; `error` ends the run.
"""

import json
import os
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from . import ai_form, workstation
from .formats import MailError

AGENT = "vbkb-mail"
CLEANUP_S = 10

_DENY_ALL = {"action": "*", "resource": "*", "effect": "deny"}
# A limit or no connection: waiting for the next try would only use up the deadline.
_HOPELESS = ("provider.rate-limit", "provider.free-limit", "provider.transport")
_LIMIT_STATUS = (402, 429)
# These would outvote the configuration of the run, or the Git project of `_make_git_project`.
_REMOVED = (
    "OPENCODE_CONFIG_CONTENT",
    "OPENCODE_CLI_CONFIG_CONTENT",
    "OPENCODE_CONFIG_DIR",
    "GIT_DIR",
    "GIT_WORK_TREE",
)
# Reasons of a step that do not mean a cut-off answer.
_NOT_CUT_OFF = (None, "", "stop", "tool-calls", "error", "unknown")


def answer(
    run: Callable[..., tuple[str, str]],
    program: str,
    model: str,
    prompt: str,
    schema: dict,
    work: Path,
    private: Path,
    readable: list[str],
) -> str:
    """The answer, not yet checked. `run` starts a command in the working folder `work`."""
    if not model:
        raise MailError("ai_no_model")
    _make_git_project(work)
    # It can hold login data of the user, so it lies where the AI cannot read.
    config = private / "opencode.json"
    config.write_text(json.dumps(_config(readable)), encoding="utf-8")
    (private / "config").mkdir()
    environment = _environment(config, private / "config")
    # Our own ID, so that the session can be deleted even if the run ends before its first line.
    session = f"ses_{uuid.uuid4().hex}"
    # fmt: off
    command = [
        program, "run", "--standalone", "--format", "json", "--model", model, "--agent", AGENT,
        # With a title given, opencode does not ask the AI for one.
        "--session", session, "--title", AGENT,
    ]
    # fmt: on
    try:
        output, errors = run(
            command, ai_form.with_schema(prompt, schema), environment, enough=_is_hopeless
        )
    finally:
        # First what Thunderbird must not leave behind if it ends the helper meanwhile.
        shutil.rmtree(work / "attachments", ignore_errors=True)
        _delete_session(run, program, session, config, environment)
    return _read(output, errors)


def _make_git_project(work: Path) -> None:
    """opencode lets the AI read the whole Git or Mercurial project around its working folder,
    whatever the rules say. The folder for temporary files can lie in one, for example in a home
    folder kept in Git. So the working folder is a project of its own; Git accepts no less.
    In a Git project opencode also keeps copies of the files, the attachments of the mail among
    them; `_config` turns that off."""
    for name in ("objects", "refs"):
        (work / ".git" / name).mkdir(parents=True)
    (work / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")


def _config(readable: list[str]) -> dict:
    """The user's providers, and one agent that can only read. The last matching rule wins; never
    `ask`, the run would hang."""
    user = workstation.opencode_config()
    rules = [_DENY_ALL]
    rules += [_rule(action, "*", "allow") for action in ("read", "glob", "grep")]
    rules.append(_rule("external_directory", "*", "deny"))
    for folder in readable:
        rules.append(_rule("external_directory", folder, "allow"))
        rules.append(_rule("external_directory", os.path.join(folder, "*"), "allow"))
    return {
        "$schema": "https://opencode.ai/config.json",
        **{key: user[key] for key in ("provider", "providers") if key in user},
        # Else copies of the attachments stay in the user profile, see `_make_git_project`.
        "snapshots": False,
        "permissions": [_DENY_ALL],
        "agents": {AGENT: {"description": "vbkb mail", "mode": "primary", "permissions": rules}},
    }


def _rule(action: str, resource: str, effect: str) -> dict:
    return {"action": action, "resource": resource, "effect": effect}


def _environment(config: Path, config_home: Path) -> dict[str, str]:
    environment = os.environ | {
        "OPENCODE_CONFIG": str(config),
        # Keeps rules, plugins and permissions of the user out; the login data lie elsewhere.
        "XDG_CONFIG_HOME": str(config_home),
        "OPENCODE_DISABLE_CLAUDE_CODE": "1",
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
    }
    for name in _REMOVED:
        environment.pop(name, None)
    return environment


def _delete_session(
    run: Callable[..., tuple[str, str]],
    program: str,
    session: str,
    config: Path,
    environment: dict[str, str],
) -> None:
    """opencode keeps every session, with the text of the mail. A failure has no consequence."""
    try:
        config.unlink()
        run(
            [program, "--standalone", "session", "delete", session],
            environment=environment | {"OPENCODE_CONFIG": ""},
            cleanup_s=CLEANUP_S,
        )
    except (OSError, MailError):
        pass


def _read(output: str, errors: str) -> str:
    """The text of the last step. If a step with text was cut off, opencode lets the AI go on, and
    the last step holds only the rest."""
    answer = cut_off = in_pieces = None
    parts: list[str] = []
    for line in output.split("\n"):
        event = _event(line)
        kind = event.get("type")
        part = event.get("part")
        if not isinstance(part, dict):
            part = {}
        if kind == "error" or _is_hopeless(line):
            raise MailError("ai_failed", reason=_message(event.get("error")))
        if kind == "step_start":
            answer, cut_off, parts = None, None, []
        elif kind == "text" and isinstance(part.get("text"), str):
            parts.append(part["text"])
        elif kind == "step_finish":
            reason = part.get("reason")
            if reason == "stop":
                answer = "".join(parts)
            elif reason not in _NOT_CUT_OFF:
                cut_off = reason
                in_pieces = in_pieces or (reason if parts else None)
    if cut_off or in_pieces:
        raise MailError(
            "ai_failed", reason=ai_form.short(f"answer cut off: {cut_off or in_pieces}")
        )
    if answer is None:
        raise MailError("ai_failed", reason=ai_form.short(errors) or "no answer")
    return answer


def _event(line: str | bytes) -> dict:
    try:
        event = json.loads(line)
    except (ValueError, RecursionError):
        return {}
    return event if isinstance(event, dict) else {}


def _is_hopeless(line: str | bytes) -> bool:
    event = _event(line)
    error = event.get("error")
    if event.get("type") != "retry" or not isinstance(error, dict):
        return False
    return error.get("type") in _HOPELESS or error.get("status") in _LIMIT_STATUS


def _message(error: object) -> str:
    if not isinstance(error, dict):
        return "unknown error"
    text = error.get("message") or error.get("type") or "unknown error"
    status = error.get("status")
    return ai_form.short(f"{status} {text}" if status else str(text))
