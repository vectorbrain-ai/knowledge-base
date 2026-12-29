"""Defaults of the opencode connector: its settings, the model per task type and the program.

The task types are those of the Claude connector, with the same names: the steps of the AI in
the core, the "hello", and for add-ons `check` (judge a foreign text without tools) and
`inquiry` (answer a question from the memory, read-only). Refill and "hello" run with the
setting of the initial fill.

The model is written as opencode names it (`provider/model`). `ai_opencode.model` applies to all
task types, `ai_opencode.<task type>.model` overrides it for one; every default is empty — a
model is never guessed, and without one no session starts (`call`).

The keys are under `ai_opencode.*` and come into the registry through the extension point, only
if this connector is chosen. An unknown task type is a programming error.
"""

from vbkb import domain
from vbkb.base import processes

NAME = "opencode"
ADDON = "ai_opencode"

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

# Task types with a setting of their own
OWN_SETTING = (
    INITIAL_FILL,
    UPDATE,
    KEY_FACTS,
    PARTIES,
    FINDINGS,
    CALIBRATION,
    DOCUMENTS,
    CHECK,
    INQUIRY,
)
# Task type → task type whose setting applies
SETTING_FROM: dict[str, str] = {
    **{kind: kind for kind in OWN_SETTING},
    REFILL: INITIAL_FILL,
    HELLO: INITIAL_FILL,
}
# Task types that work with read tools in the working copy of a dossier and in the memory
WITH_TOOL = frozenset({INITIAL_FILL, UPDATE, REFILL})
# Task types that work with read tools in the memory and write nothing
ONLY_READ = frozenset({INQUIRY})

# The model for all task types
MODEL = f"{ADDON}.model"
# The program `opencode`, per system (keys of `processes.DEFAULTS_BY_SYSTEM`): under Linux the
# official installer puts it in `~/.opencode/bin`, which is not in the search path of a service.
PROGRAM = f"{ADDON}.program"
PROGRAM_BY_SYSTEM = {"windows": "opencode", "linux": "%HOME%/.opencode/bin/opencode"}


def model_key(task_type: str) -> str:
    return f"{ADDON}.{task_type}.model"


SETTINGS: tuple[domain.AddonSettings, ...] = (
    domain.AddonSettings(key=MODEL, type="text", default=""),
    *(domain.AddonSettings(key=model_key(kind), type="text", default="") for kind in OWN_SETTING),
    domain.AddonSettings(
        key=PROGRAM,
        type="path",
        default=PROGRAM_BY_SYSTEM[processes.SYSTEM],
        by_system=PROGRAM_BY_SYSTEM,
    ),
)


def model(settings, task_type: str) -> str:
    """The model of the task type: its own setting, else the one for all; empty if neither is
    entered. An unknown task type is `ValueError`."""
    kind = SETTING_FROM.get(task_type)
    if kind is None:
        raise ValueError(f"unknown task type for the opencode connector: {task_type!r}")
    own = (settings.value(model_key(kind)) or "").strip()
    return own or (settings.value(MODEL) or "").strip()
