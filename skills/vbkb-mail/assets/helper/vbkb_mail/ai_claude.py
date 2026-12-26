"""Asks Claude Code: how it is called and what its output means."""

import json
from collections.abc import Callable
from pathlib import Path

from . import ai_form
from .formats import MailError


def answer(
    run: Callable[..., tuple[str, str]],
    program: str,
    model: str,
    prompt: str,
    schema: dict,
    work: Path,
    private: Path,
    readable: list[str],
) -> str | dict:
    """The answer, not yet checked. `run` starts a command in the working folder `work`."""
    # fmt: off
    command = [
        program, "-p", "--output-format", "json", "--model", model, "--effort", "low",
        # Read only, no shell, no network, no settings or rules of the user, no trace afterwards.
        "--tools", "Read,Glob,Grep", "--restricted", "--safe-mode", "--setting-sources", "",
        "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
        "--permission-prompts", "none",
    ]
    # fmt: on
    if ai_form.is_batch(program):
        prompt = ai_form.with_schema(prompt, schema)
    else:
        command += ["--json-schema", json.dumps(schema)]
    if readable:
        command += ["--add-dir", *readable]
    return _read(*run(command, prompt))


def _read(output: str, errors: str) -> str | dict:
    try:
        result = json.loads(output)
    except (ValueError, RecursionError):
        result = None
    if not isinstance(result, dict):
        reason = ai_form.short(errors) or ai_form.short(output) or "no answer"
        raise MailError("ai_failed", reason=reason)
    text = result.get("result")
    if not isinstance(text, str):
        text = ""
    if result.get("is_error"):
        reason = ai_form.short(text or str(result.get("subtype") or "unknown error"))
        raise MailError("ai_failed", reason=reason)
    structured = result.get("structured_output")
    return structured if isinstance(structured, dict) else text
