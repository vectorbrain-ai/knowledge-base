"""Check of the Claude connector for the overall check: whether the AI will soon stop running
and whether the write protection of the dossier session holds. Only reads, never starts `claude`.

- **Program missing** (fault): `ai_claude.program` is found neither as a path nor in the search
  path — the same search as at the start (`processes.program_find`), so not one session starts.

- **Login missing** (fault): neither the environment variable `CLAUDE_CODE_OAUTH_TOKEN` (this is
  how `claude setup-token` logs the computer in — under Windows with `setx`, under Linux in
  `~/.config/environment.d/` for the systemd user manager) nor the login file `.credentials.json`
  in the Claude folder of the user (`ai_claude.folder`). What is seen is the environment of this
  process. The default locations depend on the system (`DEFAULTS_BY_SYSTEM`).
- **Login about to expire** (warning, in less than `ai_claude.token_early_warning_days`) or **has
  expired** (fault) — calculated from `defaults.token_state` out of `ai_claude.token_create`;
  an entered day that is none is a warning, an empty one means "no early warning".
- **Write protection lifted** (fault, with file and rule): the dossier session may write only
  in its working copy (`call.ALLOWED_DOSSIER`). It starts without the settings files of the user
  (`call.WITHOUT_USER_SETTINGS`), so rules the admin gives his own Claude there do not count;
  only the Claude settings of the computer (`ai_claude.computer_settings`) still apply. A
  permission rule for a writing tool there that covers the memory lifts the protection.
  Covers means: without a path (the tool everywhere), or an absolute path
  (`//c/…`, `~/…`) that hits the memory, a folder above it (alone or with a pattern that reaches
  it), or something inside it. A relative path applies from the folder of the session and never
  hits it. Upper and lower case count the same — better warned once too often than a gap
  overlooked.

The texts are here, not in the core: they name Claude's own things (commands, files, rules).
"""

import fnmatch
import os
import re
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

from vbkb import domain
from vbkb.addons.ai_claude import defaults, wording
from vbkb.base import clock, files, processes, rel_path_text

FOLDER = f"{defaults.ADDON}.folder"
COMPUTER_SETTINGS = f"{defaults.ADDON}.computer_settings"
LOGIN_FILE = ".credentials.json"
WRITE_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
# Where Claude keeps its things, per system (keys of `processes.DEFAULTS_BY_SYSTEM`); the own
# system takes its row, the config reference of every system is generated from here.
DEFAULTS_BY_SYSTEM: Mapping[str, Mapping[str, str]] = {
    "windows": {
        FOLDER: "%USERPROFILE%/.claude",
        COMPUTER_SETTINGS: "%ProgramFiles%/ClaudeCode/managed-settings.json",
    },
    "linux": {
        FOLDER: "%HOME%/.claude",
        COMPUTER_SETTINGS: "/etc/claude-code/managed-settings.json",
    },
}
# How a new login token is adopted: the text of the check per system.
_NEW_LOGIN = {"windows": "ai_claude.check.new_login", "linux": "ai_claude.check.new_login_linux"}
SETTINGS: tuple[domain.AddonSettings, ...] = tuple(
    domain.AddonSettings(
        key=key,
        type="path",
        default=DEFAULTS_BY_SYSTEM[processes.SYSTEM][key],
        by_system={system: row[key] for system, row in DEFAULTS_BY_SYSTEM.items()},
    )
    for key in (FOLDER, COMPUTER_SETTINGS)
)

_RULE = re.compile(r"(?P<tool>[\w-]+)(?:\((?P<rel_path>.*)\))?\Z", re.DOTALL)
_PATTERN_CHAR = re.compile(r"[*?\[]")


def check(settings) -> tuple[domain.CheckFinding, ...]:
    """The check notices of the connector in a fixed order: login, expiry, write protection."""
    folder = Path(settings.value(FOLDER))
    return (
        *_program(settings),
        *_login(settings, folder),
        *_flow(settings),
        *_write_protect(settings, folder),
    )


def _finding(text: str, severity: domain.Severity) -> domain.CheckFinding:
    return domain.CheckFinding(text=text, severity=severity)


def _new_login(settings) -> str:
    account = settings.value(defaults.LOGIN_ACCOUNT)
    return wording.text(
        _NEW_LOGIN[processes.SYSTEM],
        account=wording.text("ai_claude.check.new_login_account", account=account)
        if account
        else "",
        setting=defaults.TOKEN_CREATE,
    )


# --- Program and login -----------------------------------------------------------------------


def _program(settings) -> Iterator[domain.CheckFinding]:
    configured = settings.value(defaults.PROGRAM)
    if processes.program_find(configured) is None:
        yield _finding(
            wording.text(
                "ai_claude.check.program_missing", program=configured, setting=defaults.PROGRAM
            ),
            domain.Severity.FAULT,
        )


def _login(settings, folder: Path) -> Iterator[domain.CheckFinding]:
    if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip():
        return
    if (folder / LOGIN_FILE).is_file():
        return
    yield _finding(
        wording.text(
            "ai_claude.check.login_missing",
            file=folder / LOGIN_FILE,
            new_login=_new_login(settings),
        ),
        domain.Severity.FAULT,
    )


def _flow(settings) -> Iterator[domain.CheckFinding]:
    today = clock.now().date()
    state = defaults.token_state(settings, today)
    if state is None:
        text = (settings.value(defaults.TOKEN_CREATE) or "").strip()
        if text:
            yield _finding(
                wording.text(
                    "ai_claude.check.day_invalid", setting=defaults.TOKEN_CREATE, text=text
                ),
                domain.Severity.WARNING,
            )
        return
    until = state.valid_until.isoformat()
    if today >= state.valid_until:
        yield _finding(
            wording.text(
                "ai_claude.check.login_expired", until=until, new_login=_new_login(settings)
            ),
            domain.Severity.FAULT,
        )
    elif state.warning:
        days = (state.valid_until - today).days
        yield _finding(
            wording.text(
                "ai_claude.check.login_expires",
                until=until,
                days=days,
                new_login=_new_login(settings),
            ),
            domain.Severity.WARNING,
        )


# --- Write protection of the dossier session -------------------------------------------------


def _write_protect(settings, folder: Path) -> Iterator[domain.CheckFinding]:
    memory = settings.start.memory
    if not memory.is_absolute():
        return
    computer = settings.value(COMPUTER_SETTINGS).strip()
    if not computer:
        return
    file = Path(computer)
    try:
        content = files.read_json(file)
    except OSError as error:
        yield _finding(
            wording.text("ai_claude.check.settings_unreadable", file=file, error=error),
            domain.Severity.WARNING,
        )
        return
    for rule in _allowed(content):
        if covers(rule, memory, home=folder.parent):
            yield _finding(
                wording.text(
                    "ai_claude.check.rule_allows_write", file=file, rule=rule, memory=memory
                ),
                domain.Severity.FAULT,
            )


def _allowed(content: Any) -> list[str]:
    """The permission rules (`permissions.allow`); what does not look like that does not count."""
    permission = content.get("permissions") if isinstance(content, dict) else None
    rules = permission.get("allow") if isinstance(permission, dict) else None
    if not isinstance(rules, list):
        return []
    return [rule for rule in rules if isinstance(rule, str)]


def covers(rule: str, memory: Path, *, home: Path) -> bool:
    """Whether the permission rule allows a writing tool in the memory."""
    hit = _RULE.match(rule.strip())
    if hit is None or hit["tool"] not in WRITE_TOOLS:
        return False
    rel_path = (hit["rel_path"] or "").strip()
    if not rel_path:
        return True
    if rel_path.startswith("//"):
        pattern = rel_path[1:]
    elif rel_path.startswith("~/"):
        pattern = _posix(home) + rel_path[1:]
    else:
        return False
    return _match(_members(pattern), _members(_posix(memory)))


def _posix(path: Path) -> str:
    """The path as Claude compares it: `C:\\a\\b` as `/c/a/b`."""
    volume = rel_path_text.volume(path)
    shape = rel_path_text.with_slash(path)
    if len(volume) == 2 and volume.endswith(":"):
        return "/".join(["", volume[0], *[member for member in shape[2:].split("/") if member]])
    return PurePosixPath(shape).as_posix()


def _members(rel_path: str) -> list[str]:
    return [member.casefold() for member in rel_path.split("/") if member]


def _match(pattern: Sequence[str], memory: Sequence[str]) -> bool:
    """Whether the pattern hits the memory or something inside it: the fixed beginning (up to the
    first pattern character) lies in the memory, or it lies above it and the rest can reach
    into it."""
    fixed = 0
    while fixed < len(pattern) and not _PATTERN_CHAR.search(pattern[fixed]):
        fixed += 1
    shared = min(fixed, len(memory))
    if list(pattern[:shared]) != list(memory[:shared]):
        return False
    if fixed >= len(memory):
        return True
    return _suffices_into(pattern[fixed:], memory[fixed:])


def _suffices_into(remainder: Sequence[str], memory: Sequence[str]) -> bool:
    """Whether the rest of the pattern reaches the memory: once it is used up on a folder at or
    above the memory, the rule covers that folder and everything in it."""
    if not remainder:
        return True
    if "**" in remainder[0]:
        return True
    if not memory:
        return True
    if not fnmatch.fnmatchcase(memory[0], remainder[0]):
        return False
    return _suffices_into(remainder[1:], memory[1:])
