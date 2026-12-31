"""Check of the Claude connector for the overall check: whether the AI will soon stop running.
Only reads, never starts `claude`.

- **Program missing** (fault): `ai_claude.program` is found neither as a path nor in the search
  path — the same search as at the start (`processes.program_find`), so not one session starts.

- **Login missing** (fault): neither the environment variable `CLAUDE_CODE_OAUTH_TOKEN` (this is
  how `claude setup-token` logs the computer in — under Windows with `setx`, under Linux in
  `~/.config/environment.d/` for the systemd user manager) nor the login file `.credentials.json`
  in the Claude folder of the user (`ai_claude.folder`). What is seen is the environment of this
  process. The default location depends on the system (`DEFAULTS_BY_SYSTEM`).
- **Login about to expire** (warning, in less than `ai_claude.token_early_warning_days`) or **has
  expired** (fault) — calculated from `defaults.token_state` out of `ai_claude.token_create`;
  an entered day that is none is a warning, an empty one means "no early warning".

Permission rules in the settings of Claude are not checked: no session of the connector has a
writing tool (`call.TOOL_READ`), so no rule can let it write. Whether the program itself can
write into the memory is found by the start check of the core.

The texts are here, not in the core: they name Claude's own things (commands, files).
"""

import os
from collections.abc import Iterator, Mapping
from pathlib import Path

from vbkb import domain
from vbkb.addons.ai_claude import defaults, wording
from vbkb.base import clock, processes

FOLDER = f"{defaults.ADDON}.folder"
LOGIN_FILE = ".credentials.json"
SESSIONS = "projects"  # The records of all sessions, a folder per working folder.
# Where Claude keeps its things, per system (keys of `processes.DEFAULTS_BY_SYSTEM`); the own
# system takes its row, the config reference of every system is generated from here.
DEFAULTS_BY_SYSTEM: Mapping[str, Mapping[str, str]] = {
    "windows": {FOLDER: "%USERPROFILE%/.claude"},
    "linux": {FOLDER: "%HOME%/.claude"},
}
# How a new login token is adopted: the text of the check per system.
_NEW_LOGIN = {"windows": "ai_claude.check.new_login", "linux": "ai_claude.check.new_login_linux"}
SETTINGS: tuple[domain.AddonSettings, ...] = (
    domain.AddonSettings(
        key=FOLDER,
        type="path",
        default=DEFAULTS_BY_SYSTEM[processes.SYSTEM][FOLDER],
        by_system={system: row[FOLDER] for system, row in DEFAULTS_BY_SYSTEM.items()},
    ),
)


def check(settings) -> tuple[domain.CheckFinding, ...]:
    """The check notices of the connector in a fixed order: program, login, expiry."""
    folder = Path(settings.value(FOLDER))
    return (
        *_program(settings),
        *_login(settings, folder),
        *_flow(settings),
    )


def session_folders(settings) -> tuple[Path, ...]:
    """Where `claude` keeps the records of its sessions."""
    return (Path(settings.value(FOLDER)) / SESSIONS,)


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
