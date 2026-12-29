"""Defaults of the Claude connector: its settings, model and effort per task type, the program
and the state of the login (token).

Besides the steps of the core and the "hello" there is the neutral task type `check` for
add-ons: judge a foreign text without tools, with its own model and its own effort.

Equally neutral is the task type `inquiry` for add-ons: answer a question from the memory,
read-only (read tools in the memory, run nothing, write nothing, no
network). Own model and own effort, no own deadline — the deadline is
`ai.deadline_s` of the settings that the caller passes in.

How much of the subscription may be used is not the connector's business: that is the quota
calculator of `ai.quota` with its own settings.

The keys are under `ai_claude.*` and come into the registry through the extension point, only
if this connector is chosen. Model and effort apply per task type; refill and the
"hello" run with the model of the initial fill. An unknown task type is a
programming error; a model is never guessed.
"""

import dataclasses
from datetime import date, timedelta

from vbkb import domain
from vbkb.base import processes

NAME = "claude"
ADDON = "ai_claude"

# Task types: the steps of the AI in the core (`domain.AiStep`) and the "hello".
INITIAL_FILL = "initial_fill"
UPDATE = "update"
REFILL = "refill"
KEY_FACTS = "key_facts"
DOCUMENTS = "documents"
PARTIES = "parties"
FINDINGS = "findings"
CALIBRATION = "calibration"
HELLO = "hello"
# Task type for add-ons: judge a foreign text without tools (no dossier, no step)
CHECK = "check"
# Task type for add-ons: answer a question from the memory, read-only (no dossier)
INQUIRY = "inquiry"

LARGE = "opus"
MEDIUM_MODEL = "sonnet"
SMALL = "claude-haiku-5-5"
UP = "high"
MEDIUM_EFFORT = "medium"
LOW = "low"

# Task type with its own model → (model, effort) as default: per task type the cheapest setting
# that gave a correct result on three test cases (`tools/model_choice`); a company overrides it in
# its customisation. The parties were measured again with answers in lines (two cases, three runs
# each): the small model left out roles, the medium one did not. The filter of the contradictions
# has not been measured.
_DEFAULTS: dict[str, tuple[str, str]] = {
    INITIAL_FILL: (MEDIUM_MODEL, LOW),
    UPDATE: (LARGE, UP),
    KEY_FACTS: (MEDIUM_MODEL, MEDIUM_EFFORT),
    PARTIES: (MEDIUM_MODEL, MEDIUM_EFFORT),
    FINDINGS: (MEDIUM_MODEL, LOW),
    CALIBRATION: (MEDIUM_MODEL, MEDIUM_EFFORT),
    DOCUMENTS: (SMALL, LOW),
    CHECK: (LARGE, MEDIUM_EFFORT),
    INQUIRY: (MEDIUM_MODEL, MEDIUM_EFFORT),
}
# Task type → task type whose setting applies
SETTING_FROM: dict[str, str] = {
    **{kind: kind for kind in _DEFAULTS},
    REFILL: INITIAL_FILL,
    HELLO: INITIAL_FILL,
}
# Task types that work with read tools in the working copy of a dossier and in the memory
WITH_TOOL = frozenset({INITIAL_FILL, UPDATE, REFILL})
# Task types that work with read tools in the memory and write nothing
ONLY_READ = frozenset({INQUIRY})

TOKEN_CREATE = f"{ADDON}.token_create"
TOKEN_VALID_DAYS = f"{ADDON}.token_valid_days"
TOKEN_EARLY_WARNING_DAYS = f"{ADDON}.token_early_warning_days"
LOGIN_ACCOUNT = f"{ADDON}.login_account"
# The program `claude`, per system (keys of `processes.DEFAULTS_BY_SYSTEM`): under Linux the
# installer puts it in `~/.local/bin`, which is not in the search path of a systemd user service.
PROGRAM = f"{ADDON}.program"
PROGRAM_BY_SYSTEM = {"windows": "claude", "linux": "%HOME%/.local/bin/claude"}


def model_key(task_type: str) -> str:
    return f"{ADDON}.{task_type}.model"


def effort_key(task_type: str) -> str:
    return f"{ADDON}.{task_type}.effort"


SETTINGS: tuple[domain.AddonSettings, ...] = (
    *(
        setting
        for kind, (model, effort) in _DEFAULTS.items()
        for setting in (
            domain.AddonSettings(
                key=model_key(kind),
                type="text",
                default=model,
            ),
            domain.AddonSettings(
                key=effort_key(kind),
                type="text",
                default=effort,
            ),
        )
    ),
    domain.AddonSettings(
        key=TOKEN_CREATE,
        type="text",
        default="",
    ),
    domain.AddonSettings(
        key=TOKEN_VALID_DAYS,
        type="figure",
        default=365,
        smallest=1,
    ),
    domain.AddonSettings(
        key=TOKEN_EARLY_WARNING_DAYS,
        type="figure",
        default=30,
        smallest=0,
    ),
    domain.AddonSettings(
        key=LOGIN_ACCOUNT,
        type="text",
        default="",
        private=True,
    ),
    domain.AddonSettings(
        key=PROGRAM,
        type="path",
        default=PROGRAM_BY_SYSTEM[processes.SYSTEM],
        by_system=PROGRAM_BY_SYSTEM,
    ),
)


@dataclasses.dataclass(frozen=True)
class ModelChoice:
    """What a session runs with."""

    model: str
    effort: str


def model(settings, task_type: str) -> ModelChoice:
    """Model and effort of the task type from the settings of the round; an unknown
    task type is `ValueError`."""
    kind = SETTING_FROM.get(task_type)
    if kind is None:
        raise ValueError(f"unknown task type for the Claude connector: {task_type!r}")
    return ModelChoice(
        model=settings.value(model_key(kind)),
        effort=settings.value(effort_key(kind)),
    )


@dataclasses.dataclass(frozen=True)
class TokenState:
    """Until when the login is valid and whether a warning is already due."""

    valid_until: date
    warning: bool


def token_state(settings, today: date) -> TokenState | None:
    """From the day of the login: valid until (day of the login plus validity) and whether the
    early warning already applies. Without a day or with a day that is none: `None`."""
    text = (settings.value(TOKEN_CREATE) or "").strip()
    try:
        create = date.fromisoformat(text)
    except ValueError:
        return None
    if len(text) != len("JJJJ-MM-TT"):
        return None
    valid_until = create + timedelta(days=settings.value(TOKEN_VALID_DAYS))
    early_warning = timedelta(days=settings.value(TOKEN_EARLY_WARNING_DAYS))
    return TokenState(valid_until=valid_until, warning=today >= valid_until - early_warning)
