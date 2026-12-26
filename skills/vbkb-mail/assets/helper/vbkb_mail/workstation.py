"""Finds what the settings leave open: `setup.json`, the AI program and its model."""

import dataclasses
import json
import os
import re
import shutil
from pathlib import Path

from .settings import Settings

_WINDOWS = os.name == "nt"
_CLAUDE_MODEL = "sonnet"
# Where the installers put the programs, below the home folder.
_USUAL_PLACES = {"claude": ".local/bin/claude", "opencode": ".opencode/bin/opencode"}
# The later file wins, as in opencode itself.
_OPENCODE_FILES = ("opencode.json", "opencode.jsonc")

# The vbkb block in the rules file of the AI. The scan machine's block has another heading.
_CONFIG_FOLDER = re.compile(
    r"^# vbkb — workstation[ \t]*$.*?^My settings are in the config folder:\s*(\S[^\n]*)$",
    re.MULTILINE | re.DOTALL,
)

_STRING = r'("(?:\\.|[^"\\])*")'
_COMMENT = re.compile(_STRING + r"|//[^\n]*|/\*.*?\*/", re.DOTALL)
_LAST_COMMA = re.compile(_STRING + r"|,(?=\s*[}\]])")


def complete(settings: Settings) -> Settings:
    """Fills every empty field with what is found here; what is not found stays empty."""
    setup = settings.setup or find_setup()
    ai = settings.ai or _find_ai(setup)
    return dataclasses.replace(
        settings,
        setup=setup,
        ai=ai,
        ai_program=settings.ai_program or find_program(ai),
        ai_model=settings.ai_model or find_model(ai),
    )


def find_program(ai: str) -> str:
    """The full path of `claude` or `opencode`, "" if not found."""
    found = shutil.which(ai)
    if found:
        # `PATH` may contain relative folders.
        return os.path.abspath(found)
    usual = _user_folder() / (_USUAL_PLACES[ai] + (".exe" if _WINDOWS else ""))
    return str(usual) if os.path.isfile(usual) else ""


def find_setup() -> str:
    """The full path of the workstation's `setup.json`, "" if not found."""
    for rules in (_user_folder() / ".claude" / "CLAUDE.md", _opencode_folder() / "AGENTS.md"):
        try:
            block = _CONFIG_FOLDER.search(rules.read_text("utf-8-sig"))
        except (OSError, ValueError):
            continue
        if block:
            setup = Path(block[1].strip(" \t`\"'")) / "setup.json"
            if setup.is_absolute() and os.path.isfile(setup):
                return str(setup)
    return ""


def read_setup(path: str) -> object:
    """The content of `setup.json`; `OSError`, `ValueError` or `RecursionError` if unreadable."""
    # `utf-8-sig`: an editor may have saved the file with a BOM.
    return json.loads(Path(path).read_bytes().decode("utf-8-sig"))


def find_model(ai: str) -> str:
    """The model to use, "" if opencode has none configured."""
    if ai == "claude":
        return _CLAUDE_MODEL
    model = opencode_config().get("model")
    return model if isinstance(model, str) else ""


def opencode_config() -> dict:
    """The user's global opencode configuration, `{}` if there is none or it is unreadable."""
    merged = {}
    for name in _OPENCODE_FILES:
        try:
            text = (_opencode_folder() / name).read_text("utf-8-sig")
            content = json.loads(_without_comments(text))
        except FileNotFoundError:
            continue
        except (OSError, ValueError, RecursionError):
            return {}
        if not isinstance(content, dict):
            return {}
        for key, value in content.items():
            both = isinstance(value, dict) and isinstance(merged.get(key), dict)
            merged[key] = merged[key] | value if both else value
    return merged


def _find_ai(setup: str) -> str:
    """The AI `setup.json` names, even if its program is missing; else what is installed."""
    try:
        content = read_setup(setup)
    except (OSError, ValueError, RecursionError):
        content = None
    named = content.get("ai_agent") if isinstance(content, dict) else None
    if named in ("claude", "opencode"):
        return named
    if not find_program("claude") and find_program("opencode"):
        return "opencode"
    return "claude"


def _user_folder() -> Path:
    # Unlike `Path.home()` this does not fail without a home folder.
    return Path(os.path.expanduser("~"))


def _opencode_folder() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else _user_folder() / ".config") / "opencode"


def _without_comments(text: str) -> str:
    """JSONC as JSON: no comments, no comma before a closing bracket."""
    for pattern in (_COMMENT, _LAST_COMMA):
        text = pattern.sub(lambda hit: hit[1] or "", text)
    return text
