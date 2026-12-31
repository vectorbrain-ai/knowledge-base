"""Layer 2 — terms: shared data types and the three error classes, without behavior.

Every data type is built fixed (immutable, creatable only with field names): a mistyped field
name fails at once, and whoever has checked a value later sees the same one. Without slots,
because `frozen` with `slots` under Python 3.12 raises `TypeError` instead of `AttributeError`
when a foreign name is written. Fixed value lists are texts, so that they go unchanged into the
ledger and into files.
"""

import dataclasses
import enum
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb.base import catalog

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)

# How many AI sessions run side by side at most, whatever the quota calculator says.
AGENTS_AT_MOST = 20
BYTE_PER_KB = 1024
# In the working copy of a dossier session: the folder of the whole texts of the core documents,
# and the file of the one with this number (two digits, from 100 on three).
CORE_TEXTS = "core_texts"
CORE_TEXT = CORE_TEXTS + "/{:02d}.txt"

# --- Error classes ----------------------------------------------------------------------------


class RunImpossible(BaseException):
    """The run cannot continue (file store, memory, disk, network, setup).

    Derived from `BaseException`, so that no `except Exception` below it (a byproduct, a catch
    per unit) swallows it: only the flows catch it, report and end.
    """


class Environment(Exception):
    """A unit failed because of the machine, not of itself (locked, missing, network gone, program
    or library missing). Never counts as an attempt; the unit comes up again."""


class UnitError(Exception):
    """The unit itself does not succeed (broken file, unusable answer). Counts as an
    attempt; after two unsuccessful ones it is given up."""


class Timeout(UnitError):
    """The work on the unit has exceeded its deadline. Counts like an error of the unit
    and is never "not reachable", otherwise it would block endlessly and cost anew every time."""


# --- Fixed value lists ------------------------------------------------------------------------


class Result(enum.StrEnum):
    """Result of an attempt; empty means open or aborted."""

    OK = "ok"
    ERROR = "error"
    TIMEOUT = "timeout"
    ENVIRONMENT = "environment"


class AttemptType(enum.StrEnum):
    """What an attempt works on; each type has one unit."""

    READ = "read"
    CASE = "case"
    AI = "ai"


class AiStep(enum.StrEnum):
    """Work step of the AI on a dossier."""

    INITIAL_FILL = "initial_fill"
    UPDATE = "update"
    REFILL = "refill"
    KEY_FACTS = "key_facts"
    DOCUMENTS = "documents"
    PARTIES = "parties"
    FINDINGS = "findings"
    CALIBRATION = "calibration"


class Process(enum.StrEnum):
    """Process that writes a system event."""

    SERVICE = "service"
    AI = "ai"
    RECONCILE = "reconcile"
    HAND = "hand"


class Event(enum.StrEnum):
    """Type of a system event."""

    RUN_BEGIN = "run_begin"
    RUN_FINISH = "run_finish"
    FAULT_DETECT = "fault_detect"
    FAULT_CHANGE = "fault_change"
    FAULT_PAST = "fault_past"
    DOSSIER_REFILL = "dossier_refill"  # a refill order is through; `text` names it


class FaultTrigger(enum.StrEnum):
    """Trigger of a fault; at most one is open per trigger."""

    PRECHECK = "precheck"
    LOGOUT = "logout"
    HALTED = "halted"
    AI_FROM = "ai_from"
    QUOTA = "quota"
    CONNECTOR = "connector"  # the AI connector reports a fault via `check`
    ROUND = "round"
    ENCRYPTION = "encryption"
    MAIL = "mail"  # the alert could not send a due mail
    DAEMON = "daemon"  # the daemon of an add-on crashed or hangs (one for all)


class MailType(enum.StrEnum):
    """Type of a mail of the alert: the first one about a fault, a reminder while it persists,
    or the all-clear when it is over."""

    NEW = "new"
    REMINDER = "reminder"
    ALL_CLEAR = "all_clear"


class Severity(enum.StrEnum):
    """Severity of a check message: a hint, a warning (something will soon stop running)
    or a fault (something does not run now)."""

    HINT = "hint"
    WARNING = "warning"
    FAULT = "fault"


class RequestType(enum.StrEnum):
    """Deep scan request ("read this case now") or dossier request ("bring the dossier up to
    date")."""

    DEEP_SCAN = "deep_scan"
    HUB = "hub"


class Weight(enum.StrEnum):
    """Weight of a message of the check program."""

    IMPORTANT = "important"
    HINT = "hint"


class AiCategory(enum.StrEnum):
    """Category of an AI session: a request takes precedence over maintenance and legacy."""

    REQUEST = "request"
    MAINTENANCE = "maintenance"
    LEGACY = "legacy"


class AiErrorType(enum.StrEnum):
    """Why an AI connector did not answer a job.

    `environment`: on the machine, in the network or at the login — never counts as an attempt;
    `job`: this job did not succeed (also a timeout) — counts as an attempt; `quota`: the
    provider currently accepts nothing — never counts, the round waits.
    """

    ENVIRONMENT = "environment"
    JOB = "job"
    QUOTA = "quota"


# --- Data types -------------------------------------------------------------------------------


@_fixed
class Case:
    """A folder on the file store that is read as a whole; it does not yet know the dossier.

    `number` is empty for a folder without a number; `folder_name` is the way under the root of
    its type, `folder_path` the full path.
    """

    type: str
    number: str | None
    folder_name: str
    folder_path: Path


@_fixed
class Attachment:
    """Attachment of a mail as the mail names it; with building block `archives` its content is
    read as a file of its own."""

    name: str
    checksum: str


@_fixed
class ManifestEntry:
    """A file in the manifest, also a series member; without text (that is in the text cache).
    `with_text`: a text was read and contains more than whitespace. Fields that only some files
    have are empty until they are set."""

    rel_path: str
    name: str
    extension: str
    date: datetime
    size: int
    checksum: str
    kind: str
    phase_hint: str | None = None
    text_source: str | None = None
    with_text: bool = False
    truncated: bool = False
    warning: str | None = None
    remark: str | None = None
    series: str | None = None
    archive: str | None = None
    subject: str | None = None
    sender: str | None = None
    date_mail: datetime | None = None
    attachments: tuple[Attachment, ...] = ()


@_fixed
class AttemptFile:
    """Unit of an attempt of type `read`: the content of a file."""

    rel_path: str
    checksum: str


@_fixed
class AttemptCase:
    """Unit of an attempt of type `case`: a whole case."""

    folder_name: str
    state: str


@_fixed
class AttemptAi:
    """Unit of an attempt of type `ai`: a work step over certain inputs."""

    step: AiStep
    inputs: str


@_fixed
class AddonType:
    """An attempt type that an add-on (above the core) registers at the extension point.

    It gets its own table `addon_<name>` in the ledger with one column per field of its
    unit. `with_dossier`: whether an attempt of this type belongs to a dossier. Without registered
    add-on types the core runs completely.
    """

    name: str
    addon: str
    fields: tuple[str, ...]
    with_dossier: bool = False


@_fixed
class Daemon:
    """A daemon that an add-on (above the core) registers at the extension point: the tick of the
    service starts it at most once per tick as a process of its own.

    `name`: lowercase, digits, `_`; names its log `_<name>.log` in the log folder. `module`:
    the Python module that runs in the fresh process (`python -m <module>`); `extra_addon`: what
    it additionally needs for this at start via `uv`. `lock`: the lock file that a running
    iteration holds — as long as it is held, no second one starts. The daemon is passed
    explicitly; without daemons the tick starts nothing.
    """

    name: str
    addon: str
    module: str
    extra_addon: tuple[str, ...] = ()
    lock: Path | None = None


@_fixed
class AddonTable:
    """A table of its own that an add-on or an AI connector registers at the extension point,
    without it being an attempt type (such as the consumption of a connector).

    In the ledger it is called `addon_<name>`: `id` from the one sequence and per column a text
    that may be empty. It is passed explicitly when the ledger is opened.
    """

    name: str
    addon: str
    columns: tuple[str, ...]


@_fixed
class AddonLine:
    """A line of an add-on table: its `id` from the sequence and per column the value as a pair
    `(column, value)`, in the order of the columns; empty is `None`."""

    id: int
    values: tuple[tuple[str, str | None], ...]


@_fixed
class AddonSettings:
    """A key of the config that an add-on or AI connector brings.

    `key` dotted in a section of its own (never in one of the core); `type` a type of the
    registry; plus default and optionally the allowed words of a selection and the limits of a
    number (`smallest`, `largest`, both inclusive); `also_allowed` names single values outside
    the limits that are valid all the same. An object list (`type` "object") names in
    `fields` the fields of an entry, each again an `AddonSettings` with the field name as `key`
    (lowercase, without dot; no object list in it). The registry accepts it only if it is passed in.

    The explanation is in the catalog of the add-on as `config.<key>` (field:
    `config.<key>.<field>`).
    `explanation` stays empty — except for an add-on without a catalog (no language file), which
    brings it itself here.

    A default that differs per system lies in `by_system` (system as in
    `processes.DEFAULTS_BY_SYSTEM` → default); `default` is then the one of the own system. Only
    the config reference of another system reads `by_system`.

    A default that depends on the language is not in `default` (None) but in `DEFAULTS` of the
    add-on's language files; `language_defaults` names their package (`vbkb.addons.<x>.texts`).

    `hidden` marks a setting that counts like any other (check, `vbkb set`, `vbkb value`) and
    only is missing in the config reference.

    `private` marks a setting whose value never goes onto the page of the customization in
    memory (`_Customization.md`): a blocklist or a list of who may ask. The page names it as
    set, without the value; on a field of an object list it hides only that field.
    """

    key: str
    type: str
    default: Any
    explanation: str = ""
    selection: tuple[str, ...] = ()
    smallest: float | None = None
    largest: float | None = None
    also_allowed: tuple[float, ...] = ()
    fields: tuple["AddonSettings", ...] = ()
    # Compared, but not hashed (a mapping has no hash); `key` and `default` carry the hash.
    by_system: Mapping[str, Any] = dataclasses.field(default_factory=dict, hash=False)
    language_defaults: str = ""
    hidden: bool = False
    private: bool = False


@_fixed
class AdminField:
    """A setting on a page of the admin interface: its `key` in the config. `advanced`: only
    with the advanced view; `read_only`: shown, never changed there; `suggestions`: usual words
    for a free text, any other text stays allowed; `long`: a free text of several sentences, with
    a field of several lines. Type, limits and default are not repeated here, they come from the
    registry."""

    key: str
    advanced: bool = False
    read_only: bool = False
    suggestions: tuple[str, ...] = ()
    long: bool = False


@_fixed
class AdminSection:
    """A section of an admin page: its fields in the order shown.

    `condition` is a pair `(key, value)`: the section only counts while the setting has that
    value (for a list: contains it). `rows` and `columns` together make a table; its fields then
    stand row by row. `widget` names a view of its own ("mode", "week_plan", "waking",
    "connector", "quota", "modules", "actions", "senders", "dossier_editor"), empty is none;
    "week_plan" shows only the plan of the week, "waking" the same plan and, in continuous
    operation, above it the hint that waking only happens in energy saving mode; "actions" has the
    buttons to check the connection of a channel and to create its read pointer, "senders" lists
    who wrote without being allowed to (`AdminPage.senders`). `secrets`: names of passwords and
    keys that are entered here, shown behind the fields; their values stand only in the secrets
    file.
    """

    name: str
    fields: tuple[AdminField, ...] = ()
    advanced: bool = False
    condition: tuple[str, Any] | None = None
    rows: tuple[str, ...] = ()
    columns: tuple[str, ...] = ()
    widget: str = ""
    secrets: tuple[str, ...] = ()


@_fixed
class AdminPage:
    """A page of the admin interface, from the core or from an add-on; pure layout.

    `group` is the part of the navigation, `order` the place in it. With `into` the page is none
    of its own: its sections go to that core page, those of an AI connector or a quota calculator
    directly behind the section with the selection, and `group` stays empty. The texts are in the
    catalog (keys: `config.admin_shape`); `texts` is only for an add-on without one.

    `senders`: only for an add-on that remembers who wrote without being on its list; gets the log
    folder and returns them, newest first, each with `identifier`, `name` and `last` (time fact).
    """

    name: str
    group: str = ""
    order: int = 0
    sections: tuple[AdminSection, ...] = ()
    into: str = ""
    # Compared, but not hashed (a mapping has no hash).
    texts: Mapping[str, str] = dataclasses.field(default_factory=dict, hash=False)
    senders: Callable[[Path], Sequence[Any]] | None = None


@_fixed
class AiRelease:
    """Answer of an AI connector to "may a session start?".

    Yes, or no with reason and the time from which it works again; without a time the round
    asks again after the recheck deadline of the config.
    """

    allowed: bool
    until: datetime | None = None
    reason: str | None = None


@_fixed
class AiJob:
    """A job for the AI: plain text (or JSON as text) and the task type by which a connector
    picks its model, for instance.

    `dossier_id` (empty for work without a dossier), `category` and `size_kb` (the text in KB) are
    filled in by the gate (`tasks.ai_call`); connector and quota calculator read them here."""

    task_type: str
    text: str
    dossier_id: str | None = None
    category: AiCategory | None = None
    size_kb: int | None = None


@_fixed
class AiLimit:
    """A limit of the AI as the connector reports it after a session.

    `name`: free, chosen by the connector (for instance `5h`, `week`); `used`: the share used
    in percent (0–100) or none if unknown; `reset`: when the limit starts afresh, or none;
    `rejected`: whether the provider refuses further sessions under this limit; `length`: the
    duration of its window.
    """

    name: str
    used: float | None
    reset: datetime | None
    rejected: bool
    length: timedelta


@_fixed
class AiAnswer:
    """Result of a started job: the answer text or an error type with reason —
    exactly one of the two.

    Besides, what the connector learnt about the session, for the quota calculator: the
    `limits` it reported, the `model` that answered, the size sent (`sent_kb`), the `cost` of the
    session in dollars and the `calculated_cost`; each empty if unknown. `calculated_cost` is an
    amount in dollars that the provider only calculates and nobody pays, such as that of a
    session covered by a subscription; then `cost` stays empty. The core passes them on unread.
    """

    text: str | None = None
    error_type: AiErrorType | None = None
    reason: str | None = None
    limits: tuple[AiLimit, ...] = ()
    model: str | None = None
    sent_kb: int | None = None
    cost: float | None = None
    calculated_cost: float | None = None


@_fixed
class CheckFinding:
    """A check message, for instance of the AI connector or of the module directory: a sentence
    for humans and its severity. The overall check lines it up like one of its own."""

    text: str
    severity: Severity


@_fixed
class Console:
    """The console of a command that asks: `ask(prompt)` → the typed line (raises `EOFError` at
    the end of the input), `say(text)` → one line of output."""

    ask: Callable[[str], str]
    say: Callable[[str], Any]


@_fixed
class QuotaLevel:
    """A level of the quota as a number, for a bar: `label` for humans, `percent` used (0 is empty,
    100 full; may be more), `legacy_mark` the percent at which legacy stops (empty: none) and
    `until` when the level starts again at 0 (empty: unknown)."""

    label: str
    percent: float
    legacy_mark: float | None = None
    until: datetime | None = None


@_fixed
class AiConnector:
    """An AI connector above the core, chosen via `ai.connector` and passed explicitly.

    `name`: the value of `ai.connector`. The calls first get the settings of the round:
    `launch(settings, job)` → `AiAnswer`, with the limits the provider reported;
    `check(settings)` → check messages for the overall check (for instance: the AI will soon
    stop running). Without `check` the connector has nothing to report, like an empty list.
    `may_launch(settings, category, size, task_type)` → `AiRelease` (size in KB text),
    `display(settings)` → text (filled freely, the core passes it on unread) and
    `agents(settings)` → number (see `QuotaCalculator`) come from the quota calculator: a
    connector brings none of them itself. The module directory puts the two together and hands
    the rest of the core only connectors with `may_launch` and `display` set. `levels` and
    `refusal` come from the calculator too, if it has them.
    `tables` and `settings`: what it brings to the extension point, `wording` the catalog of
    its display texts (keys begin with its add-on name) or none; its label in the choice of
    `vbkb ai-agent` is the key `<add-on name>.agent_label` there (without it: the name).
    `quota`: the quota calculator it recommends (a value of `ai.quota`), empty for none.
    `questions(config_path, console)` → return value: its own setup questions, asked by
    `vbkb ai-agent` after the choice — Enter keeps a value, a wrong input asks again, only what
    changed is written (reason "vbkb ai-agent"); 0 done, otherwise nothing or not all written.
    Without it the connector asks nothing.
    `admin_page`: the layout of its settings in the admin interface; without it they get a
    simple page.
    `session_folders(settings)` → the folders in which the program of the AI keeps the records of
    its sessions: they hold whole texts, so the permissions check looks at who may open them.
    Without it the check says that it does not know them.
    """

    name: str
    launch: Callable[[Any, AiJob], AiAnswer]
    may_launch: Callable[[Any, AiCategory, int, str | None], AiRelease] | None = None
    display: Callable[[Any], str] | None = None
    check: Callable[[Any], Sequence[CheckFinding]] | None = None
    tables: tuple[AddonTable, ...] = ()
    settings: tuple[AddonSettings, ...] = ()
    wording: catalog.Catalog | None = None
    quota: str = ""
    questions: Callable[[Path, Console], int] | None = None
    admin_page: AdminPage | None = None
    levels: Callable[[Any], tuple[QuotaLevel, ...]] | None = None
    refusal: Callable[[Any], str] | None = None
    agents: Callable[[Any], int] | None = None
    session_folders: Callable[[Any], tuple[Path, ...]] | None = None


@_fixed
class QuotaCalculator:
    """A quota calculator above the core, chosen via `ai.quota` and put together with the AI
    connector by the module directory: it decides whether a session may start and keeps the
    quota.

    `name`: the value of `ai.quota`. The calls first get the settings of the round:
    `may_launch(settings, category, size, task_type)` → `AiRelease` (size in KB text;
    `task_type` is that of the job, `None` if the question is for no particular session);
    `record(settings, job, answer, begin)` → nothing, after every session with the answer of the
    connector and the time the session began (the calculator remembers what it needs);
    `display(settings)` → text, filled freely, which the core passes on unread;
    `levels(settings)` → `QuotaLevel`s, the levels as numbers for the bars of the admin interface;
    without it, or if it returns none, only the text of `display` stands there;
    `refusal(settings)` → the sentence that stands above the bars while the provider declines every
    session (for a calculator with a budget of its own: while that is used up), empty if nothing is
    declined; without it the admin interface does not know and leaves the text of `display` open.
    Like `levels` it only reads and waits only briefly;
    `check(settings)` → check messages for the overall check, optional like the connector's.
    `tables` and `settings`: what it brings to the extension point, `wording` the catalog of its
    display texts (keys begin with its package name `quota_<name>`) or none. `commands`: the
    commands `vbkb <name>` it brings, of the same type as those of an add-on
    (`config.module_directory.AddonCommand`, which lies above this layer, hence `Any` here);
    the module directory lists them before those of the add-ons and checks their names alike.
    `admin_page`: like the connector's.
    `agents(settings)` → how many sessions may run side by side now, optional; without it one.
    The core holds the number between 1 and `AGENTS_AT_MOST`.
    """

    name: str
    may_launch: Callable[[Any, AiCategory, int, str | None], AiRelease]
    record: Callable[[Any, AiJob, AiAnswer, datetime], None]
    display: Callable[[Any], str]
    check: Callable[[Any], Sequence[CheckFinding]] | None = None
    tables: tuple[AddonTable, ...] = ()
    settings: tuple[AddonSettings, ...] = ()
    wording: catalog.Catalog | None = None
    commands: tuple[Any, ...] = ()
    admin_page: AdminPage | None = None
    levels: Callable[[Any], tuple[QuotaLevel, ...]] | None = None
    refusal: Callable[[Any], str] | None = None
    agents: Callable[[Any], int] | None = None


@_fixed
class AttemptAddon:
    """Unit of an attempt of an add-on type: per field of the add-on type a text, as pairs
    `(field, value)`; read, they come in the order of the fields."""

    values: tuple[tuple[str, str], ...]


@_fixed
class Attempt:
    """An attempt at a unit, as it stands in the ledger.

    Exists before the work; `end`, `result` and `reason` are empty until the result has been added
    exactly once. `dossier_id` is empty only for add-on types without `with_dossier`.
    `type` is a type of the core or the name of an add-on type.
    """

    id: int
    type: AttemptType | str
    dossier_id: str | None
    run: str
    beginning: datetime
    unit: AttemptFile | AttemptCase | AttemptAi | AttemptAddon
    end: datetime | None = None
    result: Result | None = None
    reason: str | None = None


@_fixed
class OnceMore:
    """A person or a request gives every unit of the dossier two new attempts."""

    id: int
    dossier_id: str
    time: datetime
    who: str
    request: str | None = None


@_fixed
class SystemEvent:
    """Start and end of a run, a step of a fault or a refill order that is through, as in the
    system log."""

    id: int
    time: datetime
    process: Process
    event: Event
    trigger: FaultTrigger | None = None
    run: str | None = None
    run_type: str | None = None
    text: str | None = None


@_fixed
class Fault:
    """An open fault: its trigger, since when it exists and its error text."""

    trigger: FaultTrigger
    since: datetime
    text: str


@_fixed
class Finding:
    """A message of the check program with a fixed identifier (`NL-xx`) at a topic.

    Two messages are equal if they have the same `identifier`, `type` and `topic`; `since` is the
    day on which it was first reported.
    """

    identifier: str
    weight: Weight
    type: str
    topic: str
    extra: str
    since: date


@_fixed
class Request:
    """A job of a workplace in the inbox; every request is called "once more".

    `case` is number, folder name or dossier ID. A broken job counts only with its file name as
    `case`, without machine, time and workplace.

    `previous_receipt`: when an earlier request with the same file name was last acknowledged
    (clock of the scan machine), otherwise none; only `once_more` lines written after that
    belong to this request. Not stored, but determined when reading from `_erledigt`.
    """

    file: str
    type: RequestType
    case: str
    computer: str | None = None
    time: datetime | None = None
    workplace: str | None = None
    previous_receipt: datetime | None = None
