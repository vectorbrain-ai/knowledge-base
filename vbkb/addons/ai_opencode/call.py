"""Start `opencode` and translate its answer into the three error types of the core.

Command: `opencode run --standalone --format json --model <m> --agent <agent>`, the job through
standard input (UTF-8), never into the command line. `--standalone` gives every run its own
server that ends with it (otherwise a background service keeps the configuration of its first
start). It is started through `base.processes.run_observed` with the deadline `ai.deadline_s`
over the whole process tree; the observer only decides on the stop (`output.observe`), the
answer is read from the whole output.

**The run configuration.** Every run gets its own folder under `<work_dir>\\running\\ai\\` with
`opencode.json` (`OPENCODE_CONFIG`) and an empty folder `config\\` (`XDG_CONFIG_HOME`); both go
after the run, also on error or stop. The own `XDG_CONFIG_HOME` keeps the user's global
configuration away — its permission rules per agent would otherwise outvote ours, its
`AGENTS.md`, `skills`, `instructions`, plugins and MCP servers would come into every run. The
home folder stays untouched: the login data of opencode lie under it. From the user's global
file only the providers (`provider`, `providers`) come along unchanged, so a local model keeps
working. The configuration has exactly one own agent of the profile; on top only "deny
everything"; the last matching rule wins; never `ask` (the run would hang), never `skills` or
`instructions`. Three profiles, as in the Claude connector:

- **Dossier session** (`vbkb-file`, initial fill, update, refill): work directory is the
  working copy; only read/glob/grep, there and in the memory; everything else outside the work
  directory refused. The answer of the session is its last message, it writes no file.
- **Read-only** (`vbkb-inquiry`, task type `inquiry`): work directory is the memory; only
  read/glob/grep, nothing outside.
- **Without tools** (`vbkb-plain`, everything else): everything refused, work directory is the
  folder of the running sessions.

**Translation**, from the events, never from the exit code: answer → text and cost. The first
`retry` with a rate limit or payment required → stop, `quota`; an `error` of the free limit or
with status 429 or 402 → `quota`; the first `retry` because the provider is unreachable → stop,
`environment`; an `error` of the route, transport or login (401/403) → `environment`; another
`error` after the AI has worked → `job`, before → `environment`; deadline → `job`; the last step
ended by itself, but not with `stop` (e.g. a length limit) → `job`; no answer, also because the
output broke off (`output`) → `environment`. No model entered → `environment` without starting
anything. The reason comes from the catalog of the add-on, at most `REASON_LENGTH` characters;
the program's message in it stays as it came.
"""

import json
import os
import re
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.ai_opencode import defaults, output, wording
from vbkb.base import log, processes
from vbkb.storage import ai_ledger, working_copy

REASON_LENGTH = 300
AGENT_FILE = "vbkb-file"
AGENT_INQUIRY = "vbkb-inquiry"
AGENT_PLAIN = "vbkb-plain"
CONFIG_FILE = "opencode.json"
CONFIG_FOLDER = "config"
RUN_PREFIX = "opencode-"
# Keys of the user's global file that come into the run
PROVIDER_KEYS = ("provider", "providers")
# The global files of opencode, in the order it reads them (the later one wins)
GLOBAL_FILES = ("opencode.json", "opencode.jsonc")
# Variables that would outvote the run configuration; `base.processes` can only change a
# variable, not remove it, so they are set empty (opencode treats empty as not set).
REMOVED = ("OPENCODE_CONFIG_CONTENT", "OPENCODE_CLI_CONFIG_CONTENT", "OPENCODE_CONFIG_DIR")
FREE_LIMIT = "provider.free-limit"
NO_ROUTE = "provider.no-route"
LOGIN_STATUS = frozenset({401, 403})
QUOTA_STATUS = frozenset({429, output.PAYMENT})

_DENY_ALL = {"action": "*", "resource": "*", "effect": "deny"}
_DESCRIPTION = {
    AGENT_FILE: "vbkb file job",
    AGENT_INQUIRY: "vbkb inquiry",
    AGENT_PLAIN: "vbkb plain answer",
}
# Comments, then commas at the end of JSONC; strings are kept as they are.
_STRING = r'("(?:\\.|[^"\\])*")'
_COMMENT = re.compile(_STRING + r"|//[^\n]*|/\*.*?\*/", re.DOTALL)
_COMMA = re.compile(_STRING + r"|,(?=\s*[}\]])")
_log = log.logger(__name__)


def with_tool(task_type: str) -> bool:
    return task_type in defaults.WITH_TOOL


def only_read(task_type: str) -> bool:
    return task_type in defaults.ONLY_READ


def agent(task_type: str) -> str:
    """The own agent of the task type; an unknown task type is `ValueError`."""
    if task_type not in defaults.SETTING_FROM:
        raise ValueError(f"unknown task type for the opencode connector: {task_type!r}")
    if with_tool(task_type):
        return AGENT_FILE
    if only_read(task_type):
        return AGENT_INQUIRY
    return AGENT_PLAIN


def command(program: str, model: str, task_type: str) -> list[str]:
    """The command line without the job."""
    return [
        program,
        "run",
        "--standalone",
        "--format",
        "json",
        "--model",
        model,
        "--agent",
        agent(task_type),
    ]


def _rule(action: str, resource: str, effect: str) -> dict[str, str]:
    return {"action": action, "resource": resource, "effect": effect}


def rules(task_type: str, memory: Path) -> list[dict[str, str]]:
    """The permission rules of the agent of the task type, in their order (the last matching one
    wins). Paths absolute; `*` at the end also covers everything below."""
    name = agent(task_type)
    if name == AGENT_PLAIN:
        return [dict(_DENY_ALL)]
    reading = [_rule(action, "*", "allow") for action in ("read", "glob", "grep")]
    if name == AGENT_INQUIRY:
        return [dict(_DENY_ALL), *reading, _rule("external_directory", "*", "deny")]
    folder = os.path.abspath(memory)
    below = os.path.join(folder, "*")
    return [
        dict(_DENY_ALL),
        *reading,
        _rule("external_directory", "*", "deny"),
        _rule("external_directory", folder, "allow"),
        _rule("external_directory", below, "allow"),
    ]


def run_config(task_type: str, *, memory: Path, providers: Mapping[str, Any]) -> dict[str, Any]:
    """The configuration of a run: the providers of the user, on top "deny everything", and
    exactly one own agent with the rules of the profile."""
    name = agent(task_type)
    return {
        "$schema": "https://opencode.ai/config.json",
        **{key: providers[key] for key in PROVIDER_KEYS if key in providers},
        "permissions": [dict(_DENY_ALL)],
        "agents": {
            name: {
                "description": _DESCRIPTION[name],
                "mode": "primary",
                "permissions": rules(task_type, memory),
            }
        },
    }


# --- Providers of the user ---------------------------------------------------------------------


def global_folder(environ: Mapping[str, str] | None = None, home: Path | None = None) -> Path:
    """The global configuration folder of opencode: `$XDG_CONFIG_HOME/opencode`, else
    `~/.config/opencode`."""
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / "opencode"
    return (Path.home() if home is None else home) / ".config" / "opencode"


def without_comments(text: str) -> str:
    """JSONC as JSON: comments and commas before `}`/`]` removed, strings untouched."""
    return _COMMA.sub(_string_only, _COMMENT.sub(_string_only, text))


def _string_only(hit: re.Match[str]) -> str:
    return hit.group(1) or ""


def user_providers(
    environ: Mapping[str, str] | None = None, home: Path | None = None
) -> tuple[dict[str, Any], str | None]:
    """The providers from the user's global files (`provider`/`providers`, unchanged; the later
    file adds and wins per provider) and the reason if a file could not be read — then no
    provider comes along. A missing file is no provider and no reason."""
    folder = global_folder(environ, home)
    found: dict[str, Any] = {}
    for name in GLOBAL_FILES:
        file = folder / name
        try:
            content = json.loads(without_comments(file.read_text(encoding="utf-8")))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as error:
            return {}, f"{file}: {error}"
        if not isinstance(content, dict):
            return {}, f"{file}: not a JSON object"
        for key in PROVIDER_KEYS:
            if key not in content:
                continue
            if not isinstance(content[key], dict):
                return {}, f"{file}: {key} is not an object"
            found[key] = {**found.get(key, {}), **content[key]}
    return found, None


# --- Run ----------------------------------------------------------------------------------------


def work_dir(settings, task_type: str, dossier_id: str | None) -> Path:
    """Where the session runs: the working copy of the dossier, the memory (read-only) or the
    folder of the running sessions. A dossier session without a dossier is `ValueError`."""
    if only_read(task_type):
        return settings.start.memory
    if with_tool(task_type):
        if dossier_id is None:
            raise ValueError(f"session {task_type!r} with tools needs a dossier")
        return working_copy.folder(settings.start.work_dir, dossier_id)
    return running_folder(settings)


def running_folder(settings) -> Path:
    return Path(settings.start.work_dir) / ai_ledger.RUNNING / ai_ledger.SUBFOLDER


def environment(run_folder: Path) -> dict[str, str | None]:
    """What the environment of the child process changes; home and data folder stay."""
    return {
        "OPENCODE_CONFIG": str(run_folder / CONFIG_FILE),
        "XDG_CONFIG_HOME": str(run_folder / CONFIG_FOLDER),
        "OPENCODE_DISABLE_CLAUDE_CODE": "1",
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        **{name: "" for name in REMOVED},
    }


def launch(settings, job: domain.AiJob, *, dossier_id: str | None) -> domain.AiAnswer:
    """Starts `opencode` for the job and translates what comes back; the answer carries the
    model and the cost."""
    model = defaults.model(settings, job.task_type)
    folder = work_dir(settings, job.task_type, dossier_id)
    if not model:
        reason = wording.text("ai_opencode.reason.no_model", setting=defaults.MODEL)
        return _error(domain.AiErrorType.ENVIRONMENT, reason, None)
    configured = settings.value(defaults.PROGRAM)
    program = processes.program_find(configured)
    if program is None:
        reason = wording.text("ai_opencode.reason.program_missing", program=configured)
        return _error(domain.AiErrorType.ENVIRONMENT, reason, model)
    providers, unreadable = user_providers()
    if unreadable is not None:
        _log.warning("Providers of the user not taken over: %s", unreadable)
    running = running_folder(settings)
    try:
        running.mkdir(parents=True, exist_ok=True)
        run_folder = Path(tempfile.mkdtemp(prefix=RUN_PREFIX, dir=running))
    except OSError as error:
        reason = wording.text("ai_opencode.reason.start_failed", program=configured, reason=error)
        return _error(domain.AiErrorType.ENVIRONMENT, reason, model)
    deadline_s = settings.value("ai.deadline_s")
    try:
        (run_folder / CONFIG_FOLDER).mkdir()
        config = run_config(job.task_type, memory=settings.start.memory, providers=providers)
        (run_folder / CONFIG_FILE).write_text(
            json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        result = processes.run_observed(
            command(program, model, job.task_type),
            deadline_s=deadline_s,
            observer=output.observe,
            input_=job.text,
            work_dir=folder,
            environment=environment(run_folder),
        )
    except OSError as error:
        reason = wording.text("ai_opencode.reason.start_failed", program=configured, reason=error)
        return _error(domain.AiErrorType.ENVIRONMENT, reason, model)
    finally:
        _remove(run_folder)
    return classify(
        output.read(result.output.decode("utf-8", errors="replace")),
        model=model,
        return_value=result.return_value,
        timed_out=result.timed_out,
        deadline_s=deadline_s,
        error_output=result.error_output.decode("utf-8", errors="replace"),
    )


def classify(
    was_read: output.Output,
    *,
    model: str | None,
    return_value: int | None,
    timed_out: bool,
    deadline_s: float,
    error_output: str = "",
) -> domain.AiAnswer:
    """Translates a read output into answer or error type."""
    kind = domain.AiErrorType
    cost = was_read.cost
    if was_read.retry is not None:
        notice = output.notice(was_read.retry)
        if output.retry_decision(was_read.retry) == output.QUOTA:
            reason = wording.text("ai_opencode.reason.limit", notice=notice)
            return _error(kind.QUOTA, reason, model, cost)
        reason = wording.text("ai_opencode.reason.unreachable", notice=notice)
        return _error(kind.ENVIRONMENT, reason, model, cost)
    if was_read.error is not None:
        return _from_error(was_read.error, was_read.work, model, cost)
    if timed_out:
        reason = wording.text("ai_opencode.reason.deadline", deadline_s=f"{deadline_s:g}")
        return _error(kind.JOB, reason, model, cost)
    if was_read.text is not None:
        return domain.AiAnswer(text=was_read.text, model=model, cost=cost)
    if was_read.cut_off is not None:
        reason = wording.text("ai_opencode.reason.cut_off", word=was_read.cut_off)
        return _error(kind.JOB, reason, model, cost)
    notice = error_output.strip()
    key = "ai_opencode.reason.no_answer_notice" if notice else "ai_opencode.reason.no_answer"
    reason = wording.text(key, return_value=return_value, notice=notice)
    return _error(kind.ENVIRONMENT, reason, model, cost)


def _from_error(
    error: dict[str, Any], work: bool, model: str | None, cost: float | None
) -> domain.AiAnswer:
    kind = domain.AiErrorType
    notice = output.notice(error)
    error_type = error.get("type")
    status = output.status(error)
    if error_type == FREE_LIMIT or status in QUOTA_STATUS:
        reason = wording.text("ai_opencode.reason.limit", notice=notice)
        return _error(kind.QUOTA, reason, model, cost)
    if status in LOGIN_STATUS:
        reason = wording.text("ai_opencode.reason.login", notice=notice)
        return _error(kind.ENVIRONMENT, reason, model, cost)
    if error_type == NO_ROUTE:
        reason = wording.text("ai_opencode.reason.no_route", notice=notice)
        return _error(kind.ENVIRONMENT, reason, model, cost)
    if error_type == output.TRANSPORT:
        reason = wording.text("ai_opencode.reason.unreachable", notice=notice)
        return _error(kind.ENVIRONMENT, reason, model, cost)
    reason = wording.text("ai_opencode.reason.error", notice=notice or str(error_type or ""))
    return _error(kind.JOB if work else kind.ENVIRONMENT, reason, model, cost)


def _error(
    error_type: domain.AiErrorType, reason: str, model: str | None, cost: float | None = None
) -> domain.AiAnswer:
    return domain.AiAnswer(
        error_type=error_type, reason=reason[:REASON_LENGTH], model=model or None, cost=cost
    )


def _remove(run_folder: Path) -> None:
    """Removes the folder of the run; what stays is only logged (the next run takes a new one)."""
    shutil.rmtree(run_folder, ignore_errors=True)
    if run_folder.exists():
        _log.warning("Folder of the AI run not removed: %s", run_folder)
