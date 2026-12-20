"""Start `claude` and translate its answer into the three error types of the core.

It is started through `base.processes` with the deadline `ai.deadline_s` over the whole process
tree; the job goes through standard input, never into the command line. Three tool profiles:

- **Dossier session** (initial fill, update, refill): read and write tools, work directory is
  the working copy of the dossier; the memory is readable via `--add-dir`. Writing is allowed
  only relative to the work directory (`--allowedTools Edit(./**)`, applies to every writing
  tool); `claude` rejects everything else without asking (`-p`) — no matter how the memory is
  entered (drive, network path). Explicitly the permission mode `default`, never the bypass
  mode. Nothing from the user profile and no settings file of the user
  (`WITHOUT_USER_SETTINGS`): the permissions the admin gives his own Claude do not apply here.
- **Read-only** (task type `inquiry` for add-ons: answer a question from the memory):
  read tools only (`Read,Glob,Grep` — run nothing, write nothing, no network), work directory
  is the memory itself, no path in the command line. No MCP servers, no slash commands,
  nothing from the user profile and no settings file of the user (`WITHOUT_USER_SETTINGS`), no
  session log, explicitly the permission mode `default`. The
  prompt cache stays on as in the dossier session (several steps with tools). The deadline is
  `ai.deadline_s` of the settings passed in; the inquiry has none of its own.
- **Without tools** (everything else, also the check of a foreign text for an add-on,
  task type `check`): no tools, no MCP servers, no slash commands,
  nothing from the user profile (`--safe-mode`), no session log, without prompt cache, in
  a folder without project instruction (the folder of the running sessions).

The switches follow the recording (`aufruf.json`), with deliberate deviations.

Translation: answer → text. Login expired or missing, overload, no or unreadable
answer, start error → `environment` (never counts). Limit of the subscription → `quota`. An
error that the AI itself reports, and a timeout after the AI has already worked →
`job`. The reason (`AiAnswer.reason`) is the explanation for the human (fault "AI
stopped", notice board) and comes from the catalog of the add-on in the configured language;
the program's message in it stays as it came.
"""

import dataclasses
import enum
import re
from pathlib import Path

from vbkb import domain
from vbkb.addons.ai_claude import defaults, output, wording
from vbkb.base import processes
from vbkb.storage import ai_ledger, working_copy

TOOL_DOSSIER = "Read,Write,Edit,Glob,Grep"
ALLOWED_DOSSIER = "Edit(./**)"
TOOL_READ = "Read,Glob,Grep"
# For every session with tools: nothing from the user profile (CLAUDE.md, hooks, skills) and no
# settings file of the user, project or folder. `--safe-mode` alone keeps the permission rules of
# `~/.claude/settings.json`; in a trial run with real `claude` they let the dossier session
# write into the memory and read `secrets.txt` next to the code folder. The settings of the computer
# (`managed-settings.json`) still apply; `check` looks at them.
WITHOUT_USER_SETTINGS = ("--safe-mode", "--setting-sources", "")
REASON_LENGTH = 300

_LOGIN = re.compile(
    r"\b401\b|authenticat|oauth\b.{0,40}expired|session expired|token (has )?expired"
    r"|not logged in|/login\b|invalid api key",
    re.IGNORECASE | re.DOTALL,
)
_LIMIT = re.compile(
    r"\b429\b|hit your limit|usage limit|5-hour limit|five.hour limit|weekly limit"
    r"|limit reached|rate limit",
    re.IGNORECASE,
)
_OVERLOAD = re.compile(r"\b529\b|overloaded", re.IGNORECASE)
# Network errors are the environment, never an attempt.
_NETWORK = re.compile(
    r"connection error|connection (refused|reset|closed)|request timed out|network error"
    r"|\bE(CONNREFUSED|CONNRESET|TIMEDOUT|NOTFOUND|AI_AGAIN|NETUNREACH|HOSTUNREACH)\b"
    r"|getaddrinfo|fetch failed|socket hang up",
    re.IGNORECASE,
)


class ResultType(enum.StrEnum):
    """How a session stands in the consumption."""

    OK = "ok"
    ERROR = "error"
    LIMIT = "limit"
    LOGOUT = "logout"
    TIMEOUT = "timeout"


@dataclasses.dataclass(frozen=True)
class Run:
    """A run of `claude`: the answer for the core, the type in the consumption, the model and the
    measured windows (empty if no measurement came)."""

    answer: domain.AiAnswer
    result_type: ResultType
    model_choice: defaults.ModelChoice
    window: dict[str, output.Window]


def with_tool(task_type: str) -> bool:
    return task_type in defaults.WITH_TOOL


def only_read(task_type: str) -> bool:
    return task_type in defaults.ONLY_READ


def command(
    program: str, settings, task_type: str, model_choice: defaults.ModelChoice
) -> list[str]:
    """The command line without the job."""
    parts = [
        program,
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        model_choice.model,
        "--effort",
        model_choice.effort,
    ]
    if with_tool(task_type):
        return [
            *parts,
            "--tools",
            TOOL_DOSSIER,
            "--strict-mcp-config",
            *WITHOUT_USER_SETTINGS,
            "--add-dir",
            str(settings.start.memory),
            # explicitly: otherwise the mode from the computer's settings applies (e.g. "auto"),
            # and that allows writing in the memory
            "--permission-mode",
            "default",
            "--allowedTools",
            ALLOWED_DOSSIER,
        ]
    if only_read(task_type):
        return [
            *parts,
            "--tools",
            TOOL_READ,
            "--strict-mcp-config",
            "--disable-slash-commands",
            *WITHOUT_USER_SETTINGS,
            "--no-session-persistence",
            # explicitly, as in the dossier session: never a mode from the settings of the
            # computer
            "--permission-mode",
            "default",
        ]
    return [
        *parts,
        "--tools",
        "",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--safe-mode",
        "--no-session-persistence",
    ]


def work_dir(settings, task_type: str, dossier_id: str | None) -> Path:
    """Where the session runs: the working copy of the dossier (created by the dossier session), the
    memory (read-only) or the folder of the running sessions. A dossier session without a
    dossier is `ValueError`."""
    if only_read(task_type):
        return settings.start.memory
    folder = settings.start.work_dir
    if with_tool(task_type):
        if dossier_id is None:
            raise ValueError(f"session {task_type!r} with tools needs a dossier")
        return working_copy.folder(folder, dossier_id)
    return folder / ai_ledger.RUNNING / ai_ledger.SUBFOLDER


def environment(task_type: str) -> dict[str, str | None]:
    """What the environment of the child process changes; its own stays untouched."""
    if with_tool(task_type) or only_read(task_type):
        return {}
    return {"DISABLE_PROMPT_CACHING": "1"}


def launch(settings, job: domain.AiJob, *, dossier_id: str | None) -> Run:
    """Starts `claude` for the job and translates what comes back."""
    model_choice = defaults.model(settings, job.task_type)
    folder = work_dir(settings, job.task_type, dossier_id)
    configured = settings.value(defaults.PROGRAM)
    program = processes.program_find(configured)
    if program is None:
        return _without_output(
            model_choice,
            domain.AiErrorType.ENVIRONMENT,
            wording.text("ai_claude.reason.program_missing", program=configured),
        )
    if not with_tool(job.task_type) and not only_read(job.task_type):
        folder.mkdir(parents=True, exist_ok=True)
    try:
        result = processes.run_with_deadline(
            command(program, settings, job.task_type, model_choice),
            deadline_s=settings.value("ai.deadline_s"),
            input_=job.text,
            work_dir=folder,
            environment=environment(job.task_type),
        )
    except processes.Timeout as error:
        return _without_output(
            model_choice, error_type_near_deadline(None), str(error), ResultType.TIMEOUT
        )
    except OSError as error:
        return _without_output(
            model_choice,
            domain.AiErrorType.ENVIRONMENT,
            wording.text("ai_claude.reason.start_failed", program=configured, reason=error),
        )
    text = result.output.decode("utf-8", errors="replace")
    error_output = result.error_output.decode("utf-8", errors="replace")
    was_read = output.read(text)
    answer, kind = classify(
        was_read,
        return_value=result.return_value,
        raw=text,
        error_output=error_output,
        account=settings.value(defaults.LOGIN_ACCOUNT),
    )
    return Run(answer=answer, result_type=kind, model_choice=model_choice, window=was_read.window)


def classify(
    was_read: output.Output,
    *,
    return_value: int,
    raw: str,
    error_output: str,
    account: str = "",
) -> tuple[domain.AiAnswer, ResultType]:
    """Translates a read output into answer or error type, with the type in the consumption."""
    result = was_read.result
    if result is not None and not result.error:
        return domain.AiAnswer(text=result.text), ResultType.OK
    if result is not None:
        status = "" if result.status is None else f"{result.status} "
        notice = f"{status}{result.text}".strip()
    else:
        notice = f"{raw}\n{error_output}".strip()
    kind = domain.AiErrorType
    if _LOGIN.search(notice):
        near = wording.text("ai_claude.reason.login_account", account=account) if account else ""
        reason = wording.text("ai_claude.reason.login_expired", account=near, notice=notice)
        return _error(kind.ENVIRONMENT, reason), ResultType.LOGOUT
    if _LIMIT.search(notice) or any(f.reject for f in was_read.window.values()):
        reason = wording.text("ai_claude.reason.limit", notice=notice)
        return _error(kind.QUOTA, reason), ResultType.LIMIT
    if _OVERLOAD.search(notice):
        reason = wording.text("ai_claude.reason.overload", notice=notice)
        return _error(kind.ENVIRONMENT, reason), ResultType.ERROR
    if _NETWORK.search(notice):
        reason = wording.text(
            "ai_claude.reason.no_answer_notice", return_value=return_value, notice=notice
        )
        return _error(kind.ENVIRONMENT, reason), ResultType.ERROR
    if result is not None:
        reason = notice or wording.text("ai_claude.reason.without_text")
        return _error(kind.JOB, reason), ResultType.ERROR
    key = "ai_claude.reason.no_answer_notice" if notice else "ai_claude.reason.no_answer"
    reason = wording.text(key, return_value=return_value, notice=notice)
    return _error(kind.ENVIRONMENT, reason), ResultType.ERROR


def error_type_near_deadline(part_output: bytes | None) -> domain.AiErrorType:
    """Error type of a timeout: if the AI had already answered by the deadline, it is the
    job (counts); if only the start line came, it is the environment (never counts). If the
    partial output is unknown, it counts — otherwise an oversized session would start over
    every round."""
    if part_output is not None and not output.has_work(
        part_output.decode("utf-8", errors="replace")
    ):
        return domain.AiErrorType.ENVIRONMENT
    return domain.AiErrorType.JOB


def _error(error_type: domain.AiErrorType, reason: str) -> domain.AiAnswer:
    return domain.AiAnswer(error_type=error_type, reason=reason[:REASON_LENGTH])


def _without_output(
    model_choice: defaults.ModelChoice,
    error_type: domain.AiErrorType,
    reason: str,
    kind: ResultType = ResultType.ERROR,
) -> Run:
    return Run(
        answer=_error(error_type, reason), result_type=kind, model_choice=model_choice, window={}
    )
