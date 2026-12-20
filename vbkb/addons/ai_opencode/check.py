"""Check of the opencode connector for the overall check: whether a session can start at all and
whether something outside the connector can lift the write boundary of the sessions. Only
reads, never starts `opencode`.

In this order:

- **Program missing** (fault): `ai_opencode.program` is found neither as a path nor in the
  search path — the same search as at the start (`processes.program_find`).
- **No model** (fault): a task type has neither its own model nor the one for all
  (`defaults.model`); without one no session of it starts.
- **Free model** (warning): a model entered with `-free` in its name (also the free ones of the
  provider `opencode/…`) sends the data to a third-party server — the same hint as in the setup
  questions (`ai_opencode.free_hint`).
- **Central configuration** (fault if it sets `permission`/`permissions`/`agent`/`agents`,
  otherwise warning; unreadable also a warning): opencode loads it after the configuration of
  the session, so it overrides it. Under Windows `%ProgramData%\\opencode\\opencode.json(c)` and
  the registry value `Config` under `HKLM\\SOFTWARE\\Policies\\opencode` (read only here, in
  `registry_config`), under Linux the folder `/etc/opencode/`.
- **Overriding variables** (warning): `OPENCODE_CONFIG_CONTENT` or `OPENCODE_CONFIG_DIR` set in
  this environment. The session clears them; elsewhere they still override.
- **File of the user unreadable** (warning): the global configuration of the user exists but
  cannot be read — its provider entries are not taken over (`call.user_providers`).
- **Skills in `~/.agents/skills/`** (warning): opencode loads them in every session, no switch
  and no own configuration folder keeps them away.

What it does not check: the merged rules at the real program (`opencode debug agents`) —
version 2. The places come in as parameters (`notices`), so tests pass invented ones.
"""

import json
import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.ai_opencode import call, defaults, wording
from vbkb.base import processes

FREE_MARK = "-free"
RULE_KEYS = ("permission", "permissions", "agent", "agents")
OVERRIDING = ("OPENCODE_CONFIG_CONTENT", "OPENCODE_CONFIG_DIR")
LINUX_MANAGED = Path("/etc/opencode")
REGISTRY_KEY = "SOFTWARE\\Policies\\opencode"
REGISTRY_VALUE = "Config"
REGISTRY_PLACE = f"HKLM\\{REGISTRY_KEY} ({REGISTRY_VALUE})"


def check(settings) -> tuple[domain.CheckFinding, ...]:
    """The check notices of the connector with the places of this computer."""
    return notices(
        settings,
        environ=os.environ,
        home=Path.home(),
        registry=registry_config,
        system=processes.SYSTEM,
        linux_folder=LINUX_MANAGED,
    )


def notices(
    settings,
    *,
    environ: Mapping[str, str],
    home: Path,
    registry: Callable[[], str | None],
    system: str,
    linux_folder: Path,
) -> tuple[domain.CheckFinding, ...]:
    """The check notices in the order of the module docstring, with the given places."""
    return (
        *_program(settings),
        *_model(settings),
        *_free(settings),
        *_managed(environ, registry, system, linux_folder),
        *_variables(environ),
        *_user_file(environ, home),
        *_skills(home),
    )


def registry_config() -> str | None:
    """The registry value of the central configuration (Windows only), or none."""
    return processes.machine_registry(REGISTRY_KEY, REGISTRY_VALUE)


def _finding(text: str, severity: domain.Severity) -> domain.CheckFinding:
    return domain.CheckFinding(text=text, severity=severity)


# --- Program and model -----------------------------------------------------------------------


def _program(settings) -> Iterator[domain.CheckFinding]:
    configured = settings.value(defaults.PROGRAM)
    if processes.program_find(configured) is None:
        yield _finding(
            wording.text(
                "ai_opencode.check.program_missing", program=configured, setting=defaults.PROGRAM
            ),
            domain.Severity.FAULT,
        )


def _model(settings) -> Iterator[domain.CheckFinding]:
    missing = [kind for kind in defaults.OWN_SETTING if not defaults.model(settings, kind)]
    if not missing:
        return
    if len(missing) == len(defaults.OWN_SETTING):
        text = wording.text("ai_opencode.check.no_model_all", setting=defaults.MODEL)
    else:
        text = wording.text(
            "ai_opencode.check.no_model", task_types=", ".join(missing), setting=defaults.MODEL
        )
    yield _finding(text, domain.Severity.FAULT)


def _free(settings) -> Iterator[domain.CheckFinding]:
    used = dict.fromkeys(defaults.model(settings, kind) for kind in defaults.OWN_SETTING)
    free = [model for model in used if FREE_MARK in model.casefold()]
    if free:
        yield _finding(
            wording.text(
                "ai_opencode.check.free_model",
                models=", ".join(free),
                hint=wording.text("ai_opencode.free_hint"),
            ),
            domain.Severity.WARNING,
        )


# --- Central configuration -------------------------------------------------------------------


def _managed(
    environ: Mapping[str, str],
    registry: Callable[[], str | None],
    system: str,
    linux_folder: Path,
) -> Iterator[domain.CheckFinding]:
    if system == "windows":
        program_data = environ.get("ProgramData") or environ.get("PROGRAMDATA")
        if program_data:
            yield from _files(Path(program_data) / "opencode", folder_counts=False)
        value = registry()
        if value is not None:
            yield _judged(REGISTRY_PLACE, _content(value))
    else:
        yield from _files(linux_folder, folder_counts=True)


def _files(folder: Path, *, folder_counts: bool) -> Iterator[domain.CheckFinding]:
    """The central files in the folder; under Linux the folder alone already counts."""
    present = [folder / name for name in call.GLOBAL_FILES if (folder / name).is_file()]
    for file in present:
        try:
            text = file.read_text(encoding="utf-8")
        except OSError:
            yield _judged(str(file), None)
            continue
        yield _judged(str(file), _content(text))
    if not present and folder_counts and folder.is_dir():
        yield _judged(str(folder), {})


def _content(text: str) -> Any:
    """The configuration as JSON(C); none if it cannot be read."""
    try:
        return json.loads(call.without_comments(text))
    except ValueError:
        return None


def _judged(place: str, content: Any) -> domain.CheckFinding:
    if isinstance(content, dict) and any(key in content for key in RULE_KEYS):
        return _finding(
            wording.text("ai_opencode.check.managed_rules", place=place), domain.Severity.FAULT
        )
    return _finding(wording.text("ai_opencode.check.managed", place=place), domain.Severity.WARNING)


# --- Environment, file of the user, skills ---------------------------------------------------


def _variables(environ: Mapping[str, str]) -> Iterator[domain.CheckFinding]:
    found: Sequence[str] = [name for name in OVERRIDING if environ.get(name)]
    if found:
        yield _finding(
            wording.text("ai_opencode.check.environment", variables=", ".join(found)),
            domain.Severity.WARNING,
        )


def _user_file(environ: Mapping[str, str], home: Path) -> Iterator[domain.CheckFinding]:
    _, reason = call.user_providers(environ, home)
    if reason is not None:
        yield _finding(
            wording.text("ai_opencode.check.user_file_unreadable", reason=reason),
            domain.Severity.WARNING,
        )


def _skills(home: Path) -> Iterator[domain.CheckFinding]:
    folder = home / ".agents" / "skills"
    if folder.is_dir():
        yield _finding(
            wording.text("ai_opencode.check.agents_skills", folder=folder),
            domain.Severity.WARNING,
        )
