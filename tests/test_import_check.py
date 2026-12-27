"""Import check: layer rules, gates and cleanliness of the base code, read from the source text.

The check reads every file under `vbkb/` as a syntax tree and reports every violation with its
location and a hint on how to do it right: layers and gates (S1–S17) and the cleanliness of the base
code (G1–G20). The bad examples build a small package in the temp folder and show that the check
finds the violation; the counter-checks show that it lets permitted code through.
"""

import ast
import io
import re
import subprocess
import sys
import textwrap
import tokenize
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from tests.environment import private_addons

CODE_FOLDER = Path(__file__).resolve().parent.parent
# Add-ons of extra folders (`VBKB_ADDON_PATHS`) are checked with the real code.
EXTRA_FOLDERS = private_addons.addon_folders()[1:]
ADDON = "vbkb"
THIS_FILE = "tests/test_import_check.py"

# --- Layers ---------------------------------------------------------------------------------

LAYERS = (
    "base",
    "domain",
    "config",
    "storage",
    "rules",
    "render",
    "tasks",
    "flows",
    "cli",
    "addons",
)
CORE_LAYERS = LAYERS[:-1]
UNDER_FLOWS = LAYERS[: LAYERS.index("flows")]
MAY_USE: dict[str, frozenset[str]] = {
    "base": frozenset(),
    "domain": frozenset({"base"}),
    "config": frozenset({"base", "domain"}),
    "storage": frozenset({"base", "domain", "config"}),
    "rules": frozenset({"base", "domain", "config"}),
    "render": frozenset({"base", "domain", "config", "rules"}),
    "tasks": frozenset(LAYERS[:6]),
    "flows": frozenset(LAYERS[:7]),
    "cli": frozenset(LAYERS[:8]),
}

# --- Add-ons: what each one may use -----------------------------------------------------

# What an add-on may use from the core (or from another add-on); keys and values are short,
# without `vbkb.`. An entry is added when the add-on is built and names only real modules
# (otherwise the rule would silently check nothing after a rename).
ADDON_RELEASE: dict[str, frozenset[str]] = {
    # The Claude connector: terms of the extension point, read running sessions (the own
    # dossier) and the working copy (size of the excerpt); the log for a size that could not be
    # measured.
    "addons.ai_claude": frozenset(
        {"domain", "storage.working_copy", "storage.ai_ledger", "base.log"}
    ),
    "addons.ai_claude.call": frozenset(
        {"domain", "storage.working_copy", "storage.ai_ledger", "base.processes"}
    ),
    # Its check for the overall check: read Claude settings, the date of the login; the own
    # system for the default locations and the way to log in (`processes.SYSTEM`).
    "addons.ai_claude.check": frozenset(
        {"domain", "base.files", "base.rel_path_text", "base.clock", "base.processes"}
    ),
    # Its defaults; the own system for the default of the program (`processes.SYSTEM`).
    "addons.ai_claude.defaults": frozenset({"domain", "base.processes"}),
    # Its texts: the catalog of the display texts per language.
    "addons.ai_claude.wording": frozenset({"base.catalog"}),
    # The opencode connector: terms of the extension point, read running sessions (the own
    # dossier) and the working copy (size of the excerpt); the log for a size not measured.
    "addons.ai_opencode": frozenset(
        {"domain", "storage.working_copy", "storage.ai_ledger", "base.log"}
    ),
    # Its call: start and observe the program, the folders of the session (working copy,
    # running sessions); the log for providers of the user that could not be taken over.
    "addons.ai_opencode.call": frozenset(
        {"domain", "storage.working_copy", "storage.ai_ledger", "base.processes", "base.log"}
    ),
    # Its check for the overall check: the program in the search path and the own system (where
    # the central configuration lies, `processes.SYSTEM`).
    "addons.ai_opencode.check": frozenset({"domain", "base.processes"}),
    # Its setup questions for `vbkb ai-agent`: read the config like `vbkb set` (module directory
    # for the keys), write only what changed.
    "addons.ai_opencode.questions": frozenset(
        {"domain", "config.load", "config.module_directory", "config.write"}
    ),
    # Its defaults; the own system for the default of the program (`processes.SYSTEM`).
    "addons.ai_opencode.defaults": frozenset({"domain", "base.processes"}),
    # Its texts: the catalog of the display texts per language.
    "addons.ai_opencode.wording": frozenset({"base.catalog"}),
    # The quota calculator `brake`: terms of the extension point, its command at the module
    # directory, the time of the round, running sessions (their number and the own category).
    "addons.quota_brake": frozenset(
        {"domain", "config.module_directory", "base.clock", "storage.ai_ledger"}
    ),
    # Its rules and state: the state file in the working folder (written atomically under a short
    # lock), times of the file, a warning when it is unreadable, the quiet window of the round.
    "addons.quota_brake.brake": frozenset(
        {"domain", "base.files", "base.locks", "base.clock", "base.log", "rules.time_rule"}
    ),
    # Its command `vbkb ai-quota`: read the config like `vbkb set` (usual location, module
    # directory for the keys), write only what changed; the warning comes from the core.
    "addons.quota_brake.command": frozenset(
        {
            "domain",
            "config.load",
            "config.locations",
            "config.module_directory",
            "config.write",
            "render.wording",
        }
    ),
    # Its defaults: the three settings.
    "addons.quota_brake.defaults": frozenset({"domain"}),
    # Its texts: the catalog of the display texts per language.
    "addons.quota_brake.wording": frozenset({"base.catalog"}),
    # The quota calculator `budget`: terms of the extension point, its command at the module
    # directory, the time of the round; for its levels when the next day starts.
    "addons.quota_budget": frozenset(
        {"domain", "config.module_directory", "base.clock", "rules.time_rule"}
    ),
    # Its rules and state: the state file in the working folder (written atomically under a short
    # lock), a warning when it is unreadable, the time window and the day of the round.
    "addons.quota_budget.budget": frozenset(
        {"domain", "base.files", "base.locks", "base.log", "rules.time_rule"}
    ),
    # Its command `vbkb ai-quota`: read the config like `vbkb set` (usual location, module
    # directory for the keys), write only what changed; the warning comes from the core.
    "addons.quota_budget.command": frozenset(
        {
            "domain",
            "config.load",
            "config.locations",
            "config.module_directory",
            "config.write",
            "render.wording",
        }
    ),
    # Its defaults: the four settings.
    "addons.quota_budget.defaults": frozenset({"domain"}),
    # Its texts: the catalog of the display texts per language.
    "addons.quota_budget.wording": frozenset({"base.catalog"}),
    # Questions from on the road, shared part: terms of the extension point (key, check).
    "addons.questions": frozenset({"domain"}),
    # The state: read pointers as rows of its package table, the deadline from the attempts via
    # the counting rule, remembered answer and watch list atomically in the state folder, the time.
    "addons.questions.state": frozenset(
        {"domain", "storage.ledger", "base.files", "base.clock", "rules.tally_rule"}
    ),
    # The answer AI: the AI through the gate (task type `inquiry`), failure classes, the clock for
    # "too complex", the lines of the answer.
    "addons.questions.answer": frozenset(
        {"domain", "tasks.ai_call", "base.clock", "rules.answer_lines"}
    ),
    # The watcher: one attempt of the package kind per message, its log, the time of the run; as
    # a service through the core helper of the tick, the config read like a round (module
    # directory, usual location, location of the secrets file), the ledger with package kinds and
    # tables; files from a channel it puts whole or not at all into the intermediate folder; the
    # machine held awake while fetched messages are answered (energy saving mode).
    "addons.questions.watcher": frozenset(
        {
            "domain",
            "storage.ledger",
            "flows.daemon_run",
            "config.settings",
            "config.secret_store",
            "config.module_directory",
            "config.locations",
            "tasks.attempt",
            "base.files",
            "base.log",
            "base.clock",
            "base.processes",
        }
    ),
    # Its texts: the catalog of the display texts per language.
    "addons.questions.wording": frozenset({"base.catalog"}),
    # Sending originals: files only read through the file store, the volumes from the
    # locations, what is blocked from the name rule (the checker of reading in), foreign paths
    # through `rel_path_text`, `fragen_versand` in the ledger (checksum, log.
    "addons.questions.send": frozenset(
        {
            "storage.file_store",
            "storage.ledger",
            "config.locations",
            "rules.name_rule",
            "base.log",
            "base.checksum",
            "base.rel_path_text",
            "base.clock",
        }
    ),
    # Questions by mail: terms of the extension point, `questions` for `NEED`, package kind and
    # table; for the check read the read pointer from the ledger.
    "addons.mail": frozenset(
        {"domain", "storage.ledger", "addons.questions", "addons.questions.state"}
    ),
    # The channel: interface, latch and input of `questions`; answers through the mail dispatch of
    # the core, passwords and secret code from the secrets, its log, the time of arrival.
    "addons.mail.channel": frozenset(
        {
            "domain",
            "storage.mail_dispatch",
            "config.secret_store",
            "base.log",
            "base.clock",
            "addons.questions.channel",
            "addons.questions.latch",
            "addons.questions.watcher",
        }
    ),
    # Its texts: the catalog of the display texts per language.
    "addons.mail.wording": frozenset({"base.catalog"}),
    # The mailbox: IMAP from the standard library; failure class environment, its log.
    "addons.mail.imap_mailbox": frozenset({"domain", "base.log"}),
    # The service: the watcher of `questions` through the core helper of the tick, its log.
    "addons.mail.daemon": frozenset({"flows.daemon_run", "base.log", "addons.questions.watcher"}),
    # The commands: read the config like a round, take the lock of the service, create the
    # read pointer through the watcher and read it in the ledger.
    "addons.mail.cli": frozenset(
        {
            "domain",
            "storage.ledger",
            "config.settings",
            "config.secret_store",
            "config.module_directory",
            "config.locations",
            "base.log",
            "base.locks",
            "addons.questions.state",
            "addons.questions.watcher",
        }
    ),
    # Questions by Telegram: like mail — terms of the extension point, `questions` for `NEED`,
    # package kind and table; for the check read the read pointer from the ledger.
    "addons.telegram": frozenset(
        {"domain", "storage.ledger", "addons.questions", "addons.questions.state"}
    ),
    # The channel: interface, latch and input of `questions`; the bot's key from the
    # secrets, its log, the send time as a time value.
    "addons.telegram.channel": frozenset(
        {
            "domain",
            "config.secret_store",
            "base.log",
            "base.clock",
            "addons.questions.channel",
            "addons.questions.latch",
            "addons.questions.watcher",
        }
    ),
    # The bot: HTTP from the standard library; failure class environment, error text without key.
    "addons.telegram.bot": frozenset({"domain", "base.log"}),
    # Its texts: the catalog of the display texts per language.
    "addons.telegram.wording": frozenset({"base.catalog"}),
    # The speech recognition: failure class environment, error text of the library; `faster_whisper`
    # loads it itself only when needed.
    "addons.telegram.language": frozenset({"domain", "base.log"}),
    # The service: the watcher of `questions` through the core helper of the tick, its log.
    "addons.telegram.daemon": frozenset(
        {"flows.daemon_run", "base.log", "addons.questions.watcher"}
    ),
    # The commands: read the config like a round and change the list through `config.write`
    # (enable), take the lock of the service, create the read pointer through the watcher,
    # watch list and read pointer through the state, the identifier through the latch.
    "addons.telegram.cli": frozenset(
        {
            "domain",
            "storage.ledger",
            "config.settings",
            "config.secret_store",
            "config.module_directory",
            "config.locations",
            "config.write",
            "base.log",
            "base.locks",
            "addons.questions.latch",
            "addons.questions.state",
            "addons.questions.watcher",
        }
    ),
    # Mobile upload: terms of the extension point, `questions` for `NEED`.
    "addons.mobile_upload": frozenset({"domain", "addons.questions"}),
    # Its texts: the catalog of the display texts per language.
    "addons.mobile_upload.wording": frozenset({"base.catalog"}),
    # The names: the package kind as a term.
    "addons.mobile_upload.key": frozenset({"domain"}),
    # The intake: check and store folders only through the file store, the upload as an attempt
    # of the package kind (read the ledger for the upper limit), the name of the folder listing for
    # the job, checksum, clock and log; from `questions` the AI (`answer`), the comparison of the
    # identifier (`latch`), foreign paths and volumes as for sending originals; the lines of the
    # answer.
    "addons.mobile_upload.intake": frozenset(
        {
            "domain",
            "storage.file_store",
            "storage.ledger",
            "storage.web_folder",
            "tasks.attempt",
            "rules.answer_lines",
            "base.log",
            "base.checksum",
            "base.clock",
            "addons.questions",
            "addons.questions.answer",
            "addons.questions.latch",
            "addons.questions.send",
        }
    ),
    # The undo: read and remove only through the file store, the uploads from the
    # ledger, the volume of a target from the locations, the clock; identifier through the latch.
    "addons.mobile_upload.undo": frozenset(
        {
            "storage.file_store",
            "storage.ledger",
            "config.locations",
            "base.clock",
            "addons.questions.latch",
        }
    ),
    # The command: read the config like a round and enter the lock through `config.write`,
    # open the ledger with package kinds, log and time value; identifier through the
    # latch.
    "addons.mobile_upload.cli": frozenset(
        {
            "domain",
            "storage.ledger",
            "config.settings",
            "config.module_directory",
            "config.locations",
            "config.write",
            "base.log",
            "base.clock",
            "addons.questions.latch",
        }
    ),
} | private_addons.ADDON_RELEASE

# Order inside an add-on, top first; import only downwards.
ADDON_ORDER: dict[str, tuple[tuple[str, ...], ...]] = {
    # `channel` (interface, latch d) uses `latch` for the identifier; the watcher uses both.
    # `send` gives the watcher the attachments (`channel.Attachment`) and notes the choice in state.
    "questions": (
        ("administration",),
        ("watcher",),
        ("send",),
        ("channel",),
        ("answer", "latch", "state"),
    ),
    # Commands and service use the channel, the channel the mailbox; texts at the very bottom.
    "mail": (("cli", "daemon"), ("channel",), ("mailbox",), ("wording",)),
    # As with mail: commands and service use the channel, the channel bot and speech recognition;
    # texts at the very bottom.
    "telegram": (("cli", "daemon"), ("channel",), ("bot", "language"), ("wording",)),
    # The command uses the undo, the undo the uploads of the intake, the intake the
    # check of the file; names and texts at the very bottom.
    "mobile_upload": (
        ("cli",),
        ("undo",),
        ("intake",),
        ("file_check",),
        ("key", "wording"),
    ),
}

# Modules that must also run without the core (copy next to the server script): stdlib only.
ONLY_STANDARD: frozenset[str] = frozenset()

# Methods that exactly one module defines (the only way, e.g. to send); method -> module.
GATE_METHODS: dict[str, str] = {
    # Latch d: answers only to an identifier of the list, only through the channel interface.
    "answer": "addons.questions.channel",
}

# --- Gates ----------------------------------------------------------------------------------

LEDGER = "storage.ledger"
FILE_STORE = "storage.file_store"
HUMAN_TASK = "storage.human_task"
MANIFEST = "storage.manifest"
AI_CALL = "tasks.ai_call"
MODULE_DIRECTORY = "config.module_directory"
# Writing into the file store: only these functions plus the private helpers they call,
# only create exclusively, rename and remove — and called only by the mobile upload.
FILE_STORE_WRITE = frozenset({"store", "remove"})
FILE_STORE_SPELLINGS = frozenset({"os.rename", "os.unlink"})
FILE_STORE_WRITER = "addons.mobile_upload"

ONLY_FROM: dict[str, frozenset[str]] = {
    # `case_read` only for `EXTENSION_BEGINNING` (extensions with a text reader for the series
    # rule); reading goes solely through the read pipeline. `overall_check` only for
    # `EXTENSION_FULL` (report extensions of the deep scan without a reader).
    "tasks.reader": frozenset({"tasks.read_pipeline", "tasks.case_read", "tasks.overall_check"}),
    # The page arises only in the gate, always whole from the parts.
    "render.case_page": frozenset({"tasks.dossier_publish"}),
    AI_CALL: frozenset({"tasks.ai_session", "addons.questions.answer"})
    | private_addons.ONLY_FROM.get(AI_CALL, frozenset()),
    # Alert only through a dispatch route: only the mail dispatch knows SMTP, and only
    # the alert calls it — and the mail channel for its answers.
    "storage.mail_dispatch": frozenset({"tasks.alert", "addons.mail.channel"}),
}
AI_MODULES = frozenset(
    {
        "tasks.ai_session",
        "tasks.ai_call",
        "tasks.task_list",
        "tasks.quota",
        "tasks.circuit_breakers",
        "tasks.dossier_session",
        "tasks.document_ai",
        "tasks.key_facts",
        "tasks.parties_ai",
        "tasks.calibration",
        "flows.ai_round",
    }
)
INGEST = frozenset({"flows.run", "tasks.case_read"})
NEVER_FROM: tuple[tuple[frozenset[str], frozenset[str], str], ...] = (
    (INGEST, AI_MODULES, "ai_in_ingest"),
    (INGEST, frozenset({"rules.reconcile_rule"}), "gate"),
    (
        frozenset({"flows.reconcile"}),
        frozenset({"base.locks", "base.files"}),
        "gate",
    ),
    (
        frozenset({FILE_STORE}),
        frozenset({"base.files", "base.locks"}),
        "file_store",
    ),
    (
        frozenset({"rules", "render"}),
        frozenset(
            {
                "config.settings",
                "config.load",
                "base.files",
                "base.locks",
                "base.processes",
                "base.log",
            }
        ),
        "a_and_output",
    ),
)
LEDGER_WRITER = (
    frozenset(
        {
            "tasks.attempt",
            "tasks.faults",
            "tasks.alert",
            # One system event per refill order that is through.
            "tasks.dossier_refill",
            "flows.run",
            # Requests: "again" per request and runs in the system log like the run.
            "flows.requests",
            "flows.deep_scan_trace",
            "storage.ai_ledger",
            "storage.ai_cache",
            "storage.channel_storage",
            # Read pointers of the questions from on the road: rows of `<kanal>_lesezeiger`.
            "addons.questions.state",
            # Sent originals as rows of the table `fragen_versand`.
            "addons.questions.send",
        }
    )
    | private_addons.LEDGER_WRITER
)
HUMAN_FILES = frozenset({"_Notes.md", "further.md"})
IDENTIFIER_READER = frozenset({"tasks.dossier_assignment", "flows.reconcile"})
NUMBER_PLACES = {"rules.key_rule": 1, "storage.dossier_key": 1}
CONFIG_CHANGES = frozenset({"config.write", "config.secret_store"})
FILE_NAME_ALLOWED_IN = frozenset({"storage", "config", "addons"})
FOLDER_LIST_ALLOWED_IN = frozenset({"storage", "config", "addons"})

OTHER_DATABASES = frozenset({"dbm", "shelve", "sqlalchemy", "duckdb", "apsw", "peewee"})
SEVERITY_LIBRARIES = frozenset({"faster_whisper"})
A_OUTPUT_LIBRARIES = frozenset(
    {
        "os",
        "shutil",
        "glob",
        "tempfile",
        "io",
        "socket",
        "urllib",
        "http",
        "smtplib",
        "imaplib",
        "poplib",
        "ssl",
        "subprocess",
        "time",
        "sqlite3",
        "requests",
    }
)
A_OUTPUT_METHODS = frozenset(
    {
        "read_text",
        "read_bytes",
        "write_text",
        "write_bytes",
        "iterdir",
        "rglob",
        "mkdir",
        "unlink",
        "touch",
        "exists",
        "is_file",
        "is_dir",
        "stat",
    }
)
WRITE_FUNCTIONS = frozenset(
    {
        "os.remove",
        "os.unlink",
        "os.rename",
        "os.renames",
        "os.replace",
        "os.makedirs",
        "os.mkdir",
        "os.rmdir",
        "os.removedirs",
        "os.truncate",
        "os.link",
        "os.symlink",
        "os.chmod",
        "shutil.move",
        "shutil.copy",
        "shutil.copy2",
        "shutil.copyfile",
        "shutil.copytree",
        "shutil.rmtree",
    }
)
WRITE_METHODS = frozenset(
    {
        "write_text",
        "write_bytes",
        "write",
        "writelines",
        "unlink",
        "rmdir",
        "touch",
        "mkdir",
        "rename",
        "truncate",
        "symlink_to",
        "hardlink_to",
        "chmod",
    }
)
LIST_FUNCTIONS = frozenset(
    {"os.listdir", "os.scandir", "os.walk", "os.fwalk", "glob.glob", "glob.iglob"}
)
LIST_METHODS = frozenset({"iterdir", "glob", "rglob", "walk"})
MAILBOX_CHANGE = frozenset({"store", "expunge", "move", "delete", "create", "rename"})
ENVIRONMENT_READ = frozenset(
    {
        "os.getenv",
        "os.getenvb",
        "os.environ.get",
        "os.environ.setdefault",
        "os.environ.pop",
        "os.putenv",
        "os.unsetenv",
    }
)
ENVIRONMENT_ALLOWED = frozenset(
    {
        "UV",
        "SYSTEMROOT",
        "USERPROFILE",
        "COMPUTERNAME",
        "USERNAME",
        "VBKB_LOG_FILE",
        # The lock of a package service, set by the tick (`flows.daemon_run`).
        "VBKB_DAEMON_LOCK",
        # Location of the tick's config, only for its services (`flows.daemon_run`).
        "VBKB_DAEMON_CONFIG",
        # Further add-on folders of a daemon, set by the tick, read on import (`addons`).
        "VBKB_ADDON_PATHS",
        # The login of the AI of the Claude connector (`addons.ai_claude.check`).
        "CLAUDE_CODE_OAUTH_TOKEN",
    }
)
CASE_TYPES = frozenset({"Angebot", "Projekt"})

SQL = re.compile(
    r"^\s*(select\b.+\bfrom\b|insert\s+into\b|update\s+\w+\s+set\b|delete\s+from\b"
    r"|create\s+(table|index|view)\b|drop\s+table\b|alter\s+table\b|pragma\s+\w+)",
    re.IGNORECASE | re.DOTALL,
)
SQL_WRITES = re.compile(
    r"\binsert\s+into\b|\bupdate\s+\w+\s+set\b|\bdelete\s+from\b|\breplace\s+into\b",
    re.IGNORECASE,
)
CLAUDE = re.compile(r"^claude(\.exe|\.cmd)?(\s|$)", re.IGNORECASE)
FILE_NAME = re.compile(
    r"^[\w\-]+(?:\.[\w\-]+)*\.(?:md|json|jsonl|sqlite|html|js|lock|log|txt|gz|bak|tmp)$"
)
COMPANY_VALUES = re.compile(r"^config(\..+)?\.json$")
ADDON_LIST = re.compile(r"\bpip\s+install\b|\buv\s+(?:add|pip)\b", re.IGNORECASE)
OLD_WORDS = re.compile(
    r"migr|convert|legacy|old_?format|adopt|takeover|version"
    r"|wandl|umstieg|uebernahm|übernahm|konvert|altbestand|alt_?format|altes_format",
    re.IGNORECASE,
)
WRITE_NAME = re.compile(
    r"(^|_)(write|delete|remove|change|modify|move|rename|copy|create|replace)",
    re.IGNORECASE,
)
CHANGE_NAME = re.compile(r"(^|_)(delete|remove|change|modify)", re.IGNORECASE)
MAILBOX_NAME = re.compile(
    r"(^|_)(delete|move|store|expunge|copy|mark|flag|create)",
    re.IGNORECASE,
)
CHRONICLE = (
    re.compile(r"\b\d{4}-\d{2}-\d{2}\b"),
    re.compile(r"\b\d{1,2}\.\d{1,2}\.\d{4}\b"),
    re.compile(r"\betappe", re.IGNORECASE),
    re.compile(r"\bbauplan", re.IGNORECASE),
    re.compile(r"\breview", re.IGNORECASE),
    re.compile(r"\bbefund", re.IGNORECASE),
    re.compile(r"\baufgabe\s+\d", re.IGNORECASE),
    re.compile(r"\bstage\s+\d", re.IGNORECASE),
    re.compile(r"\bbuild[\s_-]?plan", re.IGNORECASE),
    re.compile(r"\bfindings?\b", re.IGNORECASE),
    re.compile(r"\btask\s+\d", re.IGNORECASE),
    re.compile(r"\bdecisions?\s+\d", re.IGNORECASE),
    re.compile(r"entscheidungen-im-bau", re.IGNORECASE),
)

# --- Layout of the code folder (G7) ----------------------------------------------------------

# The repository is code folder and workshop at once; these entries belong to the workshop.
# `.git` as a file: the pointer of a git worktree (feature branches are built in one).
DEVELOPMENT_FILES = frozenset(
    {"uv.lock", ".gitignore", ".gitattributes", ".git", "CLAUDE.md", "entscheidungen-im-bau.md"}
)
# `lauf`: locations of local test runs (memory, work folder, log, config), never checked in.
DEVELOPMENT_FOLDER = frozenset({"tests", "bericht", "plan", "tools", "lauf"})
DOCS_FILES: frozenset[str] = frozenset(
    {
        "docs/LIESMICH.md",
        "docs/configuration.md",
        "docs/tinkerers-guide.md",
        "docs/new-language.md",
        "docs/memory-interface.md",
        "docs/setup-vbkb.md",
        "docs/setup-vbkb.de.md",
        "docs/setup-vbkb.es.md",
        "docs/setup-mail.md",
        "docs/setup-telegram.md",
        "docs/user-guide.de.md",
        "docs/user-guide-mail.de.md",
        "docs/user-guide-telegram.de.md",
        "docs/user-guide-mail-assistant.de.md",
        "docs/user-guide.en.md",
        "docs/user-guide-mail.en.md",
        "docs/user-guide-telegram.en.md",
        "docs/user-guide-mail-assistant.en.md",
        "docs/user-guide.es.md",
        "docs/user-guide-mail.es.md",
        "docs/user-guide-telegram.es.md",
        "docs/user-guide-mail-assistant.es.md",
    }
)
# Docs for people also ship as PDF: next to its Markdown source (same name, `.pdf`), and the
# drawings, which exist only as PDF (generated outside the repository).
DOCS_DRAWINGS: frozenset[str] = frozenset(
    f"docs/{name}.{lang}.pdf"
    for name in ("gedaechtnisse", "unterwegs")
    for lang in ("de", "en", "es")
)
# The developer docs (Claude doc): any Markdown file here, checked against the code tree (G8).
DEVELOPER_DOCS = "docs/ai/"
# Shipped with the code folder besides commands and README: licence, demo data and the skills
# for the AI agent (`skills`, copied to the memory by the setup).
SHIPPED_FILES = frozenset({"COPYING", "COPYING.LESSER", "AI-DISCLOSURE.md"})
SHIPPED_FOLDER = frozenset({"demo", "skills"})
# Endings of file names the developer docs name as data (locks, logs, pages), not as code.
DATA_SUFFIXES = frozenset(
    {"lock", "log", "json", "js", "html", "md", "txt", "bin", "ps1", "sh", "cmd", "sqlite", "pdf"}
)

# --- Exceptions with count and reason --------------------------------------------------------

# (kind, file) -> (count, reason). The count holds exactly: fewer hits turn the check red
# (adjust or strike the entry), more hits are all reported.
EXCEPTIONS: dict[tuple[str, str], tuple[int, str]] = {
    ("catch", "vbkb/base/log.py"): (
        1,
        "`nebenprodukt`: Ein gescheitertes Nebenprodukt kostet nie den Vorgang; "
        "es wird gefangen, als Warnung protokolliert und gemerkt. Basisausnahmen "
        "gehen durch.",
    ),
    ("environment", "vbkb/base/variables.py"): (
        1,
        "`expand`: löst `%NAME%` in Texten der Anpassung auf; "
        "der Name steht in der Anpassung, nicht im Code — wie zuvor `os.path.expandvars`, das "
        "dieselben Variablen las, nur für diese Prüfung unsichtbar. Einzige Stelle mit offenem "
        "Namen.",
    ),
    ("load_open", "vbkb/base/catalog.py"): (
        1,
        "`_language_file`: Die Sprachen stehen nirgends als Liste, sondern sind die Sprachdateien "
        "`<code>.py`, die im Paket eines Teils liegen: "
        "eine neue Sprache ist nur eine Datei. Geladen wird nur, was `pkgutil` im "
        "Ordner des genannten Pakets als Sprachdatei findet (Kern `CORE`, Pakete ihr `texts`).",
    ),
    ("load_open", "vbkb/tasks/reader.py"): (
        1,
        "`_bibliothek`: Die Lesebibliotheken (pypdfium2, docx, openpyxl, xlrd, olefile) werden "
        "erst beim Lesen geladen, an einer Stelle, damit „lässt sich nicht laden“ überall Umgebung "
        "ist und halb geladene Module wieder verschwinden. Die Namen sind feste Texte im Leser.",
    ),
    ("catch", "vbkb/tasks/read_pipeline.py"): (
        1,
        "`_Werk.versucht`: Eine nicht lesbare Datei fehlt einzeln, der Rest wird gelesen. "
        "Jeder Fehler beim Lesen einer Datei wird in `attempt` eingetragen, "
        "als Umgebung, Zeitüberschreitung oder Fehler der Datei eingeordnet und "
        "als Ergebnis zurückgegeben. Basisausnahmen (Absturz, `LaufUnmoeglich`) gehen durch.",
    ),
    ("catch", "vbkb/tasks/circuit_breakers.py"): (
        1,
        "`geschuetzt`: Scheitert die Rechnung des Kontingentrechners im Anschluss, startet eine "
        "Anforderung trotzdem, Pflege und Archive warten, und die Störung "
        "„Kontingentrechner gestört“ ist offen. "
        "Basisausnahmen gehen durch.",
    ),
    ("catch", "vbkb/tasks/alert.py"): (
        1,
        "`_fremd`: Prüfung und Anzeige des KI-Anschlusses sind fremder Code; scheitert die "
        "Prüfung, laufen die anderen Anlässe weiter und die offene Störung des Anschlusses bleibt "
        "(nicht geprüft ist nicht vorbei), eine kaputte Anzeige fehlt nur in der "
        "Mail. Der Grund geht ins Protokoll; Basisausnahmen gehen durch.",
    ),
    ("catch", "vbkb/tasks/overall_check.py"): (
        1,
        "`_ai`: Die Prüfung des KI-Anschlusses ist fremder Code; scheitert sie, ist das eine "
        "Prüfmeldung („Prüfung nicht möglich“), und die übrigen Prüfungen bleiben (wie ein Paket, "
        "das nicht lädt). Basisausnahmen gehen durch.",
    ),
    ("catch", "vbkb/tasks/ai_session.py"): (
        1,
        "`execute`: Ein Programmfehler in der Sitzung schreibt die Folge der Notbremse 2 fort "
        "und geht unverändert an den Aufrufer (`raise`); nichts wird geschluckt.",
    ),
    ("catch", "vbkb/tasks/dossier_refill.py"): (
        1,
        "`work`: Eine Akte, an der etwas scheitert, wird protokolliert und ausgelassen, die "
        "anderen laufen weiter; sonst käme keine Runde an ihr vorbei, und die KI stünde jede "
        "Nacht still. Ein nicht lesbares Logbuch und Basisausnahmen gehen durch.",
    ),
    ("file_name", "vbkb/tasks/dossier_publish.py"): (
        2,
        "`NAMEN`: Startseite und Aktivität sind die Ziele der Rückverweise einer Webseite der "
        "Akte; `web_folder` schreibt jede Seite unter dem Namen, den man ihm gibt, und kein "
        "Ablage-Modul besitzt diese beiden Namen. Hier stehen sie einmal, `webausgabe` benutzt "
        "sie von hier.",
    ),
    ("file_name", "vbkb/tasks/web_output.py"): (
        1,
        "`KI_SEITE`: Die Seite „KI-Kontingent“ schreibt `web_folder` unter dem "
        "Namen, den man ihm gibt, wie die Listen; nur die Webausgabe schreibt sie und gibt ihren "
        "Namen der Karte der Startseite mit.",
    ),
    ("file_name", "vbkb/flows/run.py"): (
        1,
        "`EINLESE_SPERRE`: Die Sperrdateien unter `laufend\\` haben noch kein Ablage-Modul "
        "(`locks` ist eine Fundament-Schicht ohne Dateinamen); bis "
        "es eines gibt, kennt nur der Lauf den Namen der Einlese-Sperre.",
    ),
    ("file_name", "vbkb/flows/deep_scan_trace.py"): (
        1,
        "`TIEFENSCAN_SPERRE`: wie `EINLESE_SPERRE` im Lauf — die Sperrdateien unter `laufend\\` "
        "haben noch kein Ablage-Modul; nur die Tiefenscan-Spur kennt den Namen ihrer Sperre.",
    ),
    ("file_name", "vbkb/flows/service.py"): (
        2,
        "`DAUERBETRIEB_SPERRE` und `PROTOKOLL`: die Sperre unter `laufend\\` wie `EINLESE_SPERRE` "
        "im Lauf, und das Protokoll des Prozesses im Log-Ordner (wie `_<name>.log` der Dienste "
        "im Takt) — keines hat ein Ablage-Modul; nur der Dauerbetrieb kennt die beiden Namen.",
    ),
    ("file_name", "vbkb/flows/ai_round.py"): (
        2,
        "`KI_SPERRE` und `PROTOKOLL`: die Sperre `laufend\\ki.lock` des KI-Prozesses und sein "
        "Protokoll `_ai.log` — wie beim Dauerbetrieb hat keines ein Ablage-Modul; "
        "nur die KI-Runde kennt die beiden Namen.",
    ),
    ("foreign_unterstrich", "vbkb/flows/ai_round.py"): (
        1,
        "`features`: Der Schlüssel des Ortsfelds der gespeicherten Angaben ist Teil des "
        "Datenformats und steht privat in `angabenliste`; `document_ai` "
        "braucht ihn als `Werte.ort`. `angabenliste` ist hier nicht zu ändern — ein öffentlicher "
        "Name dort löst diesen Eintrag ab.",
    ),
    ("identifier", "vbkb/flows/run.py"): (
        1,
        "`_neu`: reicht die Kennung eines Server-Ordners (`datenserver.Ordner`) an "
        "`aktenzuordnung.Ordner` weiter, ohne sie zu lesen oder zu vergleichen; die Karte kennt "
        "sie nicht. `run` liest die Karten nur für die Auswahl des Polls (Weg, Ordnerzeit, "
        "jüngste Datei).",
    ),
    ("forwarding", "vbkb/render/wording/__init__.py"): (
        3,
        "`languages`, `use`, `language`: Die Sprachdatei des Kerns reicht die Sprachwahl aus "
        "`base.catalog` weiter, damit Aufrufer nur `wording` kennen.",
    ),
    ("forwarding", "vbkb/addons/mail/__init__.py"): (
        1,
        "`WORDING`: Das Paket gibt seinen Katalog `wording.CATALOG` an der Einhängestelle unter "
        "dem festen Namen mit; die Module des Pakets lesen ihn aus `wording`.",
    ),
    ("forwarding", "vbkb/addons/telegram/__init__.py"): (
        1,
        "`WORDING`: Das Paket gibt seinen Katalog `wording.CATALOG` an der Einhängestelle unter "
        "dem festen Namen mit; die Module des Pakets lesen ihn aus `wording`.",
    ),
    ("forwarding", "vbkb/addons/questions/__init__.py"): (
        1,
        "`WORDING`: Das Paket gibt seinen Katalog `wording.CATALOG` an der Einhängestelle unter "
        "dem festen Namen mit; die Module des Pakets lesen ihn aus `wording`.",
    ),
    ("forwarding", "vbkb/addons/mobile_upload/__init__.py"): (
        1,
        "`WORDING`: Das Paket gibt seinen Katalog `wording.CATALOG` an der Einhängestelle unter "
        "dem festen Namen mit; die Module des Pakets lesen ihn aus `wording`.",
    ),
    ("forwarding", "vbkb/cli/__init__.py"): (
        1,
        "`ki_anschluss`: Den Anschluss lädt das Modulverzeichnis; der Name im Einstieg bleibt, "
        "weil `tests/test_ai_connector_load.py` ihn ruft.",
    ),
    ("catch", "vbkb/cli/__init__.py"): (
        1,
        "`_versuchen`: Befehle ohne eigenen Ablauf (`check`, `set`, `value`, `test-mail`, "
        "`calibration`) rufen Gesamtprüfung, Schreiben und Arbeitsgänge unmittelbar; ist ihre "
        "Arbeit unmöglich (Anpassung fehlt oder kaputt), wird `LaufUnmoeglich` an dieser einen "
        "Stelle über den Abläufen zu Ausgabe und Rückgabewert, statt als Traceback zu enden.",
    ),
    ("legacy", "vbkb/cli/admin/pages.py"): (
        4,
        "`PAGES`: Die Seiten nennen die Einstellungen beim Schlüssel; vier heißen nach ruhenden "
        "Vorgängen (`times.legacy_window_start`, `times.legacy_window_end`, "
        "`times.legacy_rest_days`, `ai.legacy_prepare`). Kein Wandler und kein altes Format.",
    ),
    ("catch", "vbkb/cli/admin/overview.py"): (
        1,
        "`_attempt`: every part of the overview stands on its own; whatever keeps one from being "
        "read (config broken, ledger locked, memory gone, a calculator that raises) is the reason "
        "shown in its place, and the other parts still appear. Nothing lies above it that could "
        "report `RunImpossible`: the page is the output.",
    ),
    ("catch", "vbkb/cli/admin/logic.py"): (
        2,
        "`_attempt`: a config that cannot be read or a missing location is the reason the page "
        "shows; nothing lies above it that could report `RunImpossible`. `_foreign`: an add-on "
        "that is switched off and has a wrong value in the config, or a badly built page, must "
        "not keep the other pages from appearing.",
    ),
    ("catch", "vbkb/cli/admin/server.py"): (
        2,
        "`_Request._run`: whatever fails behind a request is an answer with its reason, never a "
        "traceback and never a request without an answer; nothing lies above it that could report "
        "`RunImpossible`. `Server._basis`: a config that cannot be read is a state like any other, "
        "the overview itself says why.",
    ),
    ("file_name", "vbkb/cli/admin/server.py"): (
        3,
        "`FILES`: `index.html`, `app.js` and `editor.js` lie next to the module in the "
        "program and are only read; they are neither memory nor state, so no module of the storage "
        "owns them.",
    ),
    ("legacy", "vbkb/cli/admin/logic.py"): (
        4,
        "`ARCHIVE` and `Admin.plan`: four settings are named after resting cases "
        "(`ai.legacy_prepare`, `times.legacy_window_start`, `times.legacy_window_end`, "
        "`times.legacy_rest_days`). No converter and no old format.",
    ),
    ("addon_load", "vbkb/config/module_directory.py"): (
        2,
        "`_modul`: Das Modulverzeichnis lädt die eingeschalteten Pakete als `vbkb.module.<name>` "
        "und den gewählten Anschluss als `vbkb.module.ki_<name>`, an dieser "
        "einen Stelle; kein anderes Kernmodul lädt aus `vbkb.addons`. `_package` lädt das Paket "
        "`vbkb.addons` selbst, um dessen Suchpfad aus `features.addon_paths` zu setzen.",
    ),
    ("catch", "vbkb/config/module_directory.py"): (
        1,
        "`_versuchen`: Ein Paket oder Anschluss, das nicht ladbar ist, dessen Einträge oder "
        "Dienstliste werfen, hält die anderen nicht auf; der Grund geht ins Protokoll und als "
        "Prüfmeldung ins Verzeichnis. Basisausnahmen gehen durch.",
    ),
    ("claude", "vbkb/addons/ai_claude/texts/de.py"): (
        2,
        "`ai_claude.agent_label` und `admin.page.ai_claude.title`: die Beschriftung des "
        "Anschlusses in der Auswahl von `vbkb ai-agent` und in der Admin-Oberfläche beginnt mit "
        "dem Produktnamen „Claude Code“; sie startet nichts.",
    ),
    ("claude", "vbkb/addons/ai_claude/texts/en.py"): (
        2,
        "`ai_claude.agent_label` und `admin.page.ai_claude.title`: die Beschriftung des "
        "Anschlusses in der Auswahl von `vbkb ai-agent` und in der Admin-Oberfläche beginnt mit "
        "dem Produktnamen „Claude Code“; sie startet nichts.",
    ),
    ("claude", "vbkb/addons/ai_claude/texts/en_gb.py"): (
        2,
        "`ai_claude.agent_label` und `admin.page.ai_claude.title`: die Beschriftung des "
        "Anschlusses in der Auswahl von `vbkb ai-agent` und in der Admin-Oberfläche beginnt mit "
        "dem Produktnamen „Claude Code“; sie startet nichts.",
    ),
    ("claude", "vbkb/addons/ai_claude/texts/es.py"): (
        2,
        "`ai_claude.agent_label` und `admin.page.ai_claude.title`: die Beschriftung des "
        "Anschlusses in der Auswahl von `vbkb ai-agent` und in der Admin-Oberfläche beginnt mit "
        "dem Produktnamen „Claude Code“; sie startet nichts.",
    ),
    ("claude", "vbkb/addons/ai_claude/defaults.py"): (
        2,
        "`NAME`: der Name des Anschlusses, wie ihn `ai.connector` wählt und der Verbrauch nennt. "
        "`PROGRAM_BY_SYSTEM`: die Windows-Vorgabe von `ai_claude.program` — der Claude-Anschluss "
        "startet `claude` (in `call`); alles Claude-Eigene steht "
        "in ihm, nicht in `tasks.ai_call`.",
    ),
    ("mailbox", "vbkb/addons/mail/channel.py"): (
        1,
        "`Mailkanal.neueste_marke`: der Name kommt aus der Kanal-Schnittstelle "
        "`questions.channel`; "
        "„Marke“ ist der Lesezeiger, nicht Markieren — die Methode sucht nur die höchste UID und "
        "ihre Eingangszeit.",
    ),
}

HINTS: dict[str, str] = {
    "layer": "Abhängigkeiten nur nach unten; was ein tieferes Modul von oben "
    "braucht, bekommt es übergeben.",
    "ring": "Innerhalb einer Schicht nur gerichtet benutzen; Gemeinsames in ein drittes Modul "
    "ziehen oder den Wert übergeben.",
    "without_layer": "Jede Datei liegt im Ordner ihrer Schicht (`vbkb/<schicht>/…`); direkt im "
    "Wurzelpaket liegt nur `__init__.py`.",
    "addon_import": "Der Kern importiert nie aus `vbkb.addons`, auch nicht im Startteil oder "
    "in einer Funktion; Zusatzmodule findet `module_directory` über das Dateisystem.",
    "addon_release": "Ein Zusatzmodul benutzt nur, was in `ADDON_RELEASE` für es steht.",
    "addon_order": "Innerhalb des Zusatzmoduls gilt `ADDON_ORDER`: nur nach unten importieren.",
    "import_mitten": "Importe stehen oben in der Datei vor dem ersten Code, nie in einer Funktion, "
    "einer Klasse oder einem Block.",
    "from_import": "Eigenen Code als Modul importieren (`from vbkb.x import modul`) und "
    "`modul.name` schreiben, damit man sieht, wer was benutzt.",
    "foreign_unterstrich": "Namen mit Unterstrich gehören ihrem Modul; was ein anderes Modul "
    "braucht, wird öffentlich.",
    "forwarding": "Keinen fremden Namen unter eigenem Namen weiterreichen; wer ihn braucht, "
    "ruft `modul.name` selbst.",
    "load_own_code": "Eigenen Code normal importieren, nie über einen Namen als Text laden.",
    "load_open": "Laden über einen erst zur Laufzeit bekannten Namen nur mit Eintrag samt Grund "
    "in AUSNAHMEN.",
    "addon_load": "Der Kern lädt von einem Zusatzmodul nur `vbkb.module.<name>.register`, und "
    "nur in `config.module_directory`.",
    "ausnahme_unnoetig": "Den Eintrag in der Liste an die Treffer anpassen oder streichen, damit "
    "die Liste nicht vermodert.",
    "list_entry_unecht": "Die Listen der Prüfung nennen nur echte Module; den Eintrag an den "
    "Namen im Baum anpassen.",
    "main_call": '`main` ist nur Startteil und wird nur aus `if __name__ == "__main__":` '
    "gerufen; die Arbeit liegt in einer normal benannten Funktion.",
    "command_importiert": "Befehle startet man als eigenen Prozess; außerhalb von `vbkb.cli` "
    "importiert sie niemand.",
    "start_part_foreign": "Einen Startteil (`def main`, `__main__`-Block) haben nur `cli` und "
    "Zusatzmodule für ihre Dienste.",
    "only_standard": "Dieses Modul muss ohne den Kern laufen: nur Standardbibliothek, keine "
    "relativen und keine eigenen Importe.",
    "datenbank": "SQL und `sqlite3` stehen nur in `storage.ledger`; eine andere Datenbank gibt "
    "es nicht.",
    "condition": "Es gibt keinen Zustandsspeicher; was ist, wird aus Logbuch und Platte gerechnet.",
    "claude": "`claude` startet nur `tasks.ai_call`, die Schleuse für Frist, Werkzeugprofil "
    "und Verbrauch.",
    "gate": "Diese Schleuse benutzen nur die vorgesehenen Module; den Weg über die "
    "Schleuse führen.",
    "ai_in_ingest": "Das Einlesen kennt die KI nicht: `run` und `case_read` laden keinen "
    "KI-Arbeitsgang und nicht `ai_round`.",
    "ledger_write": "Ins Logbuch schreiben nur `attempt`, `faults`, `alert`, "
    "`run` und die Besitzer seiner Tabellen in der Ablage.",
    "catch": "Unterhalb der Abläufe wird nicht breit gefangen; `LaufUnmoeglich` fängt nur "
    "`vbkb.flows` (melden, enden).",
    "file_store": "Den Datenserver öffnet nur `storage.file_store`, lesend; schreibend nur für "
    "die Ablage von unterwegs: `store` und `remove` (nur exklusiv anlegen, umbenennen, "
    "entfernen), gerufen nur von `addons.mobile_upload`.",
    "folder_lists": "Ordner listet nur die Ablage (je Dateifamilie ein Modul), den Datenserver "
    "nur `storage.file_store`.",
    "human_task": "`_Notes.md` und `further.md` kennt nur `storage.human_task`, und "
    "der schreibt sie nie (nur die Vorlage exklusiv anlegen).",
    "file_name": "Dateinamen kennt nur ihr Besitzer in der Ablage: ein Modul je Datei.",
    "a_and_output": "Regeln und Darstellung sind rein: keine Datei, keine Uhr, kein Netz, "
    "keine Einstellung; Werte kommen übergeben.",
    "term_behavior": "Begriffe enthalten nur Datentypen und Fehlerklassen, kein Verhalten.",
    "legacy": "Keine Wandler, Versionszweige oder Übernahmebefehle: jedes Format gibt es "
    "genau einmal.",
    "config_change": "Einstellungen ändern sich nur über `config.write`, Geheimnisse "
    "nur über `config.geheimnisse`.",
    "mailbox": "Der Postfachleser ändert das Postfach nie: kein Löschen, Verschieben, Anlegen, "
    "Kopieren oder Markieren.",
    "gate_method": "Den einzigen Weg (z. B. zum Versand) definiert nur sein Modul; keine "
    "Unterklasse ersetzt ihn.",
    "severity_library": "Schwere Bibliotheken erst bei Bedarf laden "
    "(`importlib.import_module` mit festem Namen), nie beim Import des Moduls.",
    "environment": "Einstellungen kommen aus der Anpassung; Umgebungsvariablen nur die festen in "
    "UMGEBUNG_ERLAUBT, die ganze Umgebung weiterreichen ist erlaubt.",
    "gateway": "Die Firmen-Datenbank ist Sache eines Firmenmoduls; der Grundcode nennt sie nicht.",
    "structure": "Oben im Code-Ordner nur Befehle, `pyproject.toml`, `.python-version` und README; "
    "im Wurzelpaket nur die Schichtordner; `vbkb/__init__.py` ohne Code; Doku nur im festen Satz.",
    "docs": "Die Entwickler-Doku nennt nur Namen, die es im Code gibt, und mindestens 50 davon.",
    "company_own": "Firmenwerte (`config.json`, `anpassung.<x>.json`, `firmen/`) liegen im "
    "Konfigurationsordner, nie im Code-Ordner.",
    "addon_list": "Bibliotheken stehen nur in `pyproject.toml`; keine zweite Liste und kein "
    "Einbau von Hand.",
    "case_type": "Die Vorgangsarten kommen aus der Anpassung; „Angebot“ und „Projekt“ stehen "
    "nicht im Code.",
    "number_as_key": "Schlüssel ist die Akten-ID; nur die eine Stelle in "
    "`key_rule`/`dossier_key` und gelistete Anzeigestellen kennen die Nummer.",
    "identifier": "Die Ordnerkennung steht nur im Schlüssel der Akte; die Karte kennt sie nicht, "
    "lesen dürfen sie nur `dossier_assignment` und `reconcile`.",
    "addon_name": "Zusatzmodule werden nie beim Namen genannt; ihre Namen kommen nur aus dem "
    "Dateisystem.",
    "print": "Ausgabe nur in `cli` (und im Startteil eines Zusatzmoduls); sonst über das "
    "Protokoll.",
    "chronicle": "Kommentare und Docstrings sagen, warum der Code heute so ist, nicht wann oder in "
    "welchem Arbeitsschritt er entstand.",
    "without_header": "Jede Datei beginnt mit einem Docstring, der ihre Aufgabe in einem Satz "
    "sagt.",
    "ruff_format": "Die Datei mit `ruff format` schreiben lassen.",
}


# --- Data model -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Violation:
    type: str
    file: str
    line: int
    text: str

    def __str__(self) -> str:
        return f"{self.file}:{self.line}: [{self.type}] {self.text} — {HINTS[self.type]}"


def _violation(kind: str, file: str, line: int, text: str) -> Violation:
    if kind not in HINTS:
        raise KeyError(f"Verstoßart ohne Hinweis: {kind}")
    return Violation(kind, file, line, text)


@dataclass(frozen=True)
class Import:
    target: str
    name: str | None
    line: int
    top: bool
    relative: bool


@dataclass
class Module:
    name: str
    rel: str
    source: str
    tree: ast.Module
    imports: list[Import] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)

    @property
    def parts(self) -> list[str]:
        return self.name.split(".")

    @property
    def short(self) -> str:
        return self.name[len(ADDON) + 1 :]

    @property
    def layer(self) -> str | None:
        return self.parts[1] if len(self.parts) > 1 else None

    @property
    def addon(self) -> str | None:
        return self.parts[2] if self.layer == "addons" and len(self.parts) > 2 else None

    @property
    def addon_beginning(self) -> bool:
        return self.rel.endswith("/__init__.py")


@dataclass
class Code:
    root: Path
    modules: dict[str, Module]
    release: Mapping[str, frozenset[str]]
    only_standard: frozenset[str]
    gate_methods: Mapping[str, str]
    # Extra add-on folders (`VBKB_ADDON_PATHS`); their add-ons count as `vbkb.addons.<name>`.
    extra: tuple[Path, ...] = ()

    def own(self, dotted: str) -> tuple[str | None, str]:
        parts = dotted.split(".")
        for end in range(len(parts), 0, -1):
            candidate = ".".join(parts[:end])
            if candidate in self.modules:
                return candidate, ".".join(parts[end:])
        return None, ""

    def paid_addons(self) -> list[str]:
        folders = [self.root / ADDON / "addons", *self.extra]
        return sorted(
            {
                p.name
                for folder in folders
                if folder.is_dir()
                for p in folder.iterdir()
                if p.is_dir() and p.name != "__pycache__"
            }
        )


# --- Reading --------------------------------------------------------------------------------


def _is_docstring(instruction: ast.stmt) -> bool:
    return (
        isinstance(instruction, ast.Expr)
        and isinstance(instruction.value, ast.Constant)
        and isinstance(instruction.value.value, str)
    )


def _is_start_block(instruction: ast.AST) -> bool:
    if not isinstance(instruction, ast.If) or not isinstance(instruction.test, ast.Compare):
        return False
    test = instruction.test
    return (
        isinstance(test.left, ast.Name)
        and test.left.id == "__name__"
        and len(test.comparators) == 1
        and isinstance(test.comparators[0], ast.Constant)
        and test.comparators[0].value == "__main__"
    )


def _private(name: str) -> bool:
    return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


def _match(target_short: str, module_short: str) -> bool:
    return target_short == module_short or target_short.startswith(module_short + ".")


def _source_fits(module: Module, sources: frozenset[str]) -> bool:
    return module.layer in sources or module.short in sources


def _code_read(
    root: Path,
    release: Mapping[str, frozenset[str]],
    only_standard: frozenset[str],
    gate_methods: Mapping[str, str],
    extra: Sequence[Path] = (),
) -> Code:
    """The modules under `root` and, as `vbkb.addons.<name>`, the add-ons of the `extra` folders;
    those carry the place they would have in the code folder (`vbkb/addons/<name>/…`)."""
    modules: dict[str, Module] = {}
    addon = root / ADDON
    files = [(root, p) for p in sorted(addon.rglob("*.py"))] if addon.is_dir() else []
    for folder in extra:
        files += [(folder, p) for p in sorted(folder.rglob("*.py"))]
    for base, file in files:
        if "__pycache__" in file.parts:
            continue
        rel = file.relative_to(base).as_posix()
        if base != root:
            rel = f"{ADDON}/addons/{rel}"
        parts = rel[: -len(".py")].split("/")
        if parts[-1] == "__init__":
            parts = parts[:-1]
        source = file.read_text(encoding="utf-8")
        name = ".".join(parts)
        modules[name] = Module(name, rel, source, ast.parse(source, filename=rel))
    code = Code(root, modules, release, only_standard, gate_methods, tuple(extra))
    for module in modules.values():
        _import_read(code, module)
    return code


def _import_read(code: Code, module: Module) -> None:
    top: set[int] = set()
    for number, instruction in enumerate(module.tree.body):
        if number == 0 and _is_docstring(instruction):
            continue
        if not isinstance(instruction, (ast.Import, ast.ImportFrom)):
            break
        top.add(id(instruction))
    addon = module.name if module.addon_beginning else module.name.rpartition(".")[0]
    for nodes in ast.walk(module.tree):
        if isinstance(nodes, ast.Import):
            for alias in nodes.names:
                module.imports.append(
                    Import(alias.name, None, nodes.lineno, id(nodes) in top, False)
                )
                header = alias.name.split(".")[0]
                module.names[alias.asname or header] = alias.name if alias.asname else header
        elif isinstance(nodes, ast.ImportFrom):
            if nodes.level:
                base_parts = addon.split(".")
                base_parts = base_parts[: len(base_parts) - (nodes.level - 1)]
                base = ".".join(base_parts + ([nodes.module] if nodes.module else []))
            else:
                base = nodes.module or ""
            for alias in nodes.names:
                full = f"{base}.{alias.name}"
                module.names[alias.asname or alias.name] = full
                is_module = full in code.modules or (code.root / Path(*full.split("."))).is_dir()
                module.imports.append(
                    Import(
                        full if is_module else base,
                        None if is_module else alias.name,
                        nodes.lineno,
                        id(nodes) in top,
                        bool(nodes.level),
                    )
                )


def _chain(nodes: ast.AST) -> str | None:
    parts = []
    while isinstance(nodes, ast.Attribute):
        parts.append(nodes.attr)
        nodes = nodes.value
    if isinstance(nodes, ast.Name):
        parts.append(nodes.id)
        return ".".join(reversed(parts))
    return None


def _resolved(module: Module, nodes: ast.AST) -> str | None:
    chain = _chain(nodes)
    if chain is None:
        return None
    header, _, remainder = chain.partition(".")
    target = module.names.get(header)
    if target is None:
        return None
    return f"{target}.{remainder}" if remainder else target


def _built_in(module: Module, nodes: ast.AST, name: str) -> bool:
    return isinstance(nodes, ast.Name) and nodes.id == name and name not in module.names


def _docstring_nodes(tree: ast.AST) -> set[int]:
    find = set()
    for nodes in ast.walk(tree):
        if (
            isinstance(nodes, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and nodes.body
            and _is_docstring(nodes.body[0])
        ):
            find.add(id(nodes.body[0].value))
    return find


def _strings(
    tree: ast.AST, *, with_fstring_split: bool = False, with_docstrings: bool = True
) -> Iterator[ast.Constant]:
    omitted: set[int] = set()
    if not with_fstring_split:
        for nodes in ast.walk(tree):
            if isinstance(nodes, ast.JoinedStr):
                omitted.update(id(part) for part in nodes.values)
    if not with_docstrings:
        omitted |= _docstring_nodes(tree)
    for nodes in ast.walk(tree):
        if (
            isinstance(nodes, ast.Constant)
            and isinstance(nodes.value, str)
            and id(nodes) not in omitted
        ):
            yield nodes


def _with_context(tree: ast.Module) -> Iterator[tuple[ast.AST, str | None, bool]]:
    """Every node with its enclosing function (`Class.method`) and whether in the start part."""

    def go(nodes: ast.AST, function: str | None, start_block: bool):
        for child in ast.iter_child_nodes(nodes):
            name, block = function, start_block
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = child.name if function is None else f"{function}.{child.name}"
            if nodes is tree and _is_start_block(child):
                block = True
            yield child, name, block
            yield from go(child, name, block)

    yield from go(tree, None, False)


def _public_functions(tree: ast.Module) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    for nodes in ast.walk(tree):
        if isinstance(nodes, (ast.FunctionDef, ast.AsyncFunctionDef)) and not nodes.name.startswith(
            "_"
        ):
            yield nodes


def _line(source: str, place: int) -> int:
    return source.count("\n", 0, place) + 1


# --- Checks: imports -------------------------------------------------------------------------


def _check_imports(code: Code) -> list[Violation]:
    violations: list[Violation] = []
    for module in code.modules.values():
        for imp in module.imports:
            violations += _a_import(code, module, imp)
    return violations


def _a_import(code: Code, module: Module, imp: Import) -> list[Violation]:
    violations: list[Violation] = []

    def notify(kind: str, text: str) -> None:
        violations.append(_violation(kind, module.rel, imp.line, text))

    parts = imp.target.split(".") + ([imp.name] if imp.name else [])
    displayed = ".".join(parts)
    if not imp.top:
        notify("import_mitten", f"Import von `{displayed}` steht nicht oben in der Datei")
    if "condition" in parts:
        notify("condition", f"Import von `{displayed}`")
    if parts[0] == "sqlite3" and module.short != LEDGER:
        notify("datenbank", f"`{displayed}` außerhalb von `{LEDGER}`")
    if parts[0] in OTHER_DATABASES:
        notify("datenbank", f"Datenbank `{displayed}`")
    if parts[0] in SEVERITY_LIBRARIES:
        notify("severity_library", f"`{displayed}` wird beim Import geladen")
    if module.layer in ("rules", "render") and parts[0] in A_OUTPUT_LIBRARIES:
        notify("a_and_output", f"`{displayed}` in der Schicht {module.layer}")
    own = parts[0] == ADDON
    if module.short in code.only_standard and (
        imp.relative or own or parts[0] not in sys.stdlib_module_names
    ):
        notify("only_standard", f"`{module.short}` importiert `{displayed}`")
    if not own:
        return violations
    if imp.name is not None:
        notify("from_import", f"`from {imp.target} import {imp.name}`")
        if _private(imp.name):
            notify("foreign_unterstrich", f"`{displayed}`")
    target_short = imp.target[len(ADDON) + 1 :]
    if not target_short:
        return violations
    target_layer = target_short.split(".")[0]
    if target_layer == "cli" and module.layer != "cli":
        notify("command_importiert", f"`{module.short}` importiert `{target_short}`")
    if module.layer == "addons":
        _addon_import(code, module, target_short, notify)
    elif module.layer in CORE_LAYERS:
        if target_layer == "addons":
            notify("addon_import", f"`{module.short}` importiert `{target_short}`")
        elif target_layer != module.layer and target_layer not in MAY_USE[module.layer]:
            notify(
                "layer",
                f"`{module.short}` ({module.layer}) benutzt `{target_short}` ({target_layer})",
            )
    for gate, allowed in ONLY_FROM.items():
        if _match(target_short, gate) and module.short != gate and module.short not in allowed:
            notify(
                "gate",
                f"`{module.short}` benutzt `{gate}`; erlaubt nur für " + ", ".join(sorted(allowed)),
            )
    for sources, targets, kind in NEVER_FROM:
        if _source_fits(module, sources) and any(_match(target_short, z) for z in targets):
            violations.append(
                _violation(kind, module.rel, imp.line, f"`{module.short}` benutzt `{target_short}`")
            )
    return violations


def _addon_import(code: Code, module: Module, target_short: str, notify) -> None:
    target_parts = target_short.split(".")
    release = any(_match(target_short, e) for e in code.release.get(module.short, ()))
    if target_parts[0] != "addons":
        if not release:
            notify("addon_release", f"`{module.short}` benutzt `{target_short}` ohne Freigabe")
        return
    if len(target_parts) < 2:
        return
    if target_parts[1] != module.addon:
        if not release:
            notify("addon_release", f"`{module.short}` benutzt `{target_short}` ohne Freigabe")
        return
    levels = ADDON_ORDER.get(target_parts[1], ())

    def level(part: str | None) -> int | None:
        return next((i for i, group in enumerate(levels) if part in group), None)

    from_ = level(module.parts[3] if len(module.parts) > 3 else None)
    to = level(target_parts[2] if len(target_parts) > 2 else None)
    if from_ is not None and to is not None and to < from_:
        notify("addon_order", f"`{module.short}` greift nach oben auf `{target_short}`")


def _check_rings(code: Code) -> list[Violation]:
    edges: dict[str, set[str]] = defaultdict(set)
    for module in code.modules.values():
        for imp in module.imports:
            if imp.target in code.modules and imp.target != module.name:
                edges[module.name].add(imp.target)
    index: dict[str, int] = {}
    depth: dict[str, int] = {}
    stack: list[str] = []
    rings: list[list[str]] = []

    def visits(nodes: str) -> None:
        index[nodes] = depth[nodes] = len(index)
        stack.append(nodes)
        for neighbor in sorted(edges.get(nodes, ())):
            if neighbor not in index:
                visits(neighbor)
                depth[nodes] = min(depth[nodes], depth[neighbor])
            elif neighbor in stack:
                depth[nodes] = min(depth[nodes], index[neighbor])
        if depth[nodes] == index[nodes]:
            group = []
            while True:
                top = stack.pop()
                group.append(top)
                if top == nodes:
                    break
            if len(group) > 1:
                rings.append(sorted(group))

    for nodes in sorted(edges):
        if nodes not in index:
            visits(nodes)
    return [
        _violation("ring", code.modules[ring[0]].rel, 0, "Ring: " + " ↔ ".join(ring))
        for ring in rings
    ]


# --- Checks: content of the modules ----------------------------------------------------------


def _check_modules(code: Code) -> list[Violation]:
    ledger = code.modules.get(f"{ADDON}.{LEDGER}")
    write = _ledger_write_functions(ledger) if ledger else set()
    paid_addons = code.paid_addons()
    violations: list[Violation] = []
    for module in code.modules.values():
        violations += _check_start_part(module)
        violations += _check_name_accesses(code, module)
        violations += _check_load(module)
        violations += _check_strings(module)
        violations += _check_environment(module)
        violations += _check_catch(module)
        violations += _check_pure(module)
        violations += _check_folder_lists(module)
        violations += _check_write(module)
        violations += _check_file_store_writer(module)
        violations += _check_ledger_write(module, write)
        violations += _check_identifier(module)
        violations += _check_number(module)
        violations += _check_gate_methods(code, module)
        violations += _check_addon_names(module, paid_addons)
    return violations


def _check_start_part(module: Module) -> list[Violation]:
    violations = []
    addon = module.layer == "addons"
    for nodes, function, start_block in _with_context(module.tree):
        if not isinstance(nodes, ast.Call):
            continue
        location = function or "<Modul>"
        if isinstance(nodes.func, ast.Name):
            name = nodes.func.id
        elif isinstance(nodes.func, ast.Attribute):
            name = nodes.func.attr
        else:
            name = None
        if name == "main" and not start_block:
            violations.append(
                _violation("main_call", module.rel, nodes.lineno, f"`main` gerufen in `{location}`")
            )
        if _built_in(module, nodes.func, "print"):
            in_start = start_block or (function or "").split(".")[0] == "main"
            if not (module.layer == "cli" or (addon and in_start)):
                violations.append(
                    _violation("print", module.rel, nodes.lineno, f"`print` in `{location}`")
                )
    if module.layer in CORE_LAYERS and module.layer != "cli":
        for instruction in module.tree.body:
            is_main = isinstance(instruction, (ast.FunctionDef, ast.AsyncFunctionDef))
            if (is_main and instruction.name == "main") or _is_start_block(instruction):
                violations.append(
                    _violation(
                        "start_part_foreign",
                        module.rel,
                        instruction.lineno,
                        f"Startteil in `{module.short}`",
                    )
                )
    if module.layer == "domain":
        for nodes in ast.walk(module.tree):
            if isinstance(nodes, (ast.FunctionDef, ast.AsyncFunctionDef)) and not (
                nodes.name.startswith("__") and nodes.name.endswith("__")
            ):
                violations.append(
                    _violation(
                        "term_behavior", module.rel, nodes.lineno, f"Funktion `{nodes.name}`"
                    )
                )
    return violations


def _check_name_accesses(code: Code, module: Module) -> list[Violation]:
    violations = []
    for nodes in ast.walk(module.tree):
        if isinstance(nodes, ast.Attribute) and _private(nodes.attr):
            target = _resolved(module, nodes.value)
            if target and target.split(".")[0] == ADDON:
                own, remainder = code.own(target)
                if own and not remainder and own != module.name:
                    violations.append(
                        _violation(
                            "foreign_unterstrich",
                            module.rel,
                            nodes.lineno,
                            f"`{own}.{nodes.attr}`",
                        )
                    )
    for instruction in module.tree.body:
        value = instruction.value if isinstance(instruction, (ast.Assign, ast.AnnAssign)) else None
        if isinstance(value, ast.Attribute):
            target = _resolved(module, value)
            if target and target.split(".")[0] == ADDON:
                own, remainder = code.own(target)
                if own and remainder and own != module.name:
                    violations.append(
                        _violation(
                            "forwarding",
                            module.rel,
                            instruction.lineno,
                            f"Abkürzung auf `{target}`",
                        )
                    )
        if isinstance(instruction, (ast.FunctionDef, ast.AsyncFunctionDef)):
            target = _passthrough(code, module, instruction)
            if target:
                violations.append(
                    _violation(
                        "forwarding",
                        module.rel,
                        instruction.lineno,
                        f"`{instruction.name}` reicht nur an `{target}` weiter",
                    )
                )
    return violations


def _passthrough(
    code: Code, module: Module, function: ast.FunctionDef | ast.AsyncFunctionDef
) -> str | None:
    trunk = function.body[1:] if _is_docstring(function.body[0]) else function.body
    if len(trunk) != 1 or not isinstance(trunk[0], (ast.Return, ast.Expr)):
        return None
    call = trunk[0].value
    if not isinstance(call, ast.Call):
        return None
    target = _resolved(module, call.func)
    if not target or target.split(".")[0] != ADDON:
        return None
    own, remainder = code.own(target)
    if not own or not remainder or own == module.name:
        return None
    parameter = function.args
    expected = [
        ast.dump(ast.Name(p.arg, ast.Load())) for p in parameter.posonlyargs + parameter.args
    ]
    if parameter.vararg:
        expected.append(
            ast.dump(ast.Starred(ast.Name(parameter.vararg.arg, ast.Load()), ast.Load()))
        )
    if [ast.dump(a) for a in call.args] != expected:
        return None
    word_expected = {(p.arg, p.arg) for p in parameter.kwonlyargs}
    if parameter.kwarg:
        word_expected.add((None, parameter.kwarg.arg))
    words = set()
    for word in call.keywords:
        if not isinstance(word.value, ast.Name):
            return None
        words.add((word.arg, word.value.id))
    return target if words == word_expected else None


def _pattern(nodes: ast.AST) -> str:
    if isinstance(nodes, ast.Constant) and isinstance(nodes.value, str):
        return nodes.value
    if isinstance(nodes, ast.JoinedStr):
        return "".join(
            t.value if isinstance(t, ast.Constant) and isinstance(t.value, str) else "{}"
            for t in nodes.values
        )
    if isinstance(nodes, ast.BinOp) and isinstance(nodes.op, ast.Add):
        return _pattern(nodes.left) + _pattern(nodes.right)
    return "{}"


def _check_load(module: Module) -> list[Violation]:
    violations = []
    purchase = f"{ADDON}.addons."
    for nodes in ast.walk(module.tree):
        if not isinstance(nodes, ast.Call):
            continue
        load = _resolved(module, nodes.func) == "importlib.import_module" or _built_in(
            module, nodes.func, "__import__"
        )
        if not load:
            continue
        argument = nodes.args[0] if nodes.args else None
        for word in nodes.keywords:
            if word.arg == "name":
                argument = word.value
        pattern = _pattern(argument) if argument is not None else "{}"
        open_ = "{}" in pattern
        text = f"lädt `{pattern}`"
        own = pattern == ADDON or pattern.startswith(ADDON + ".") or pattern.startswith(".")
        registry = pattern == f"{purchase}{{}}.registry" and module.short == MODULE_DIRECTORY
        if pattern.startswith(purchase) or pattern == f"{ADDON}.addons":
            if module.layer == "addons" and open_:
                violations.append(_violation("load_open", module.rel, nodes.lineno, text))
            elif module.layer == "addons":
                violations.append(_violation("load_own_code", module.rel, nodes.lineno, text))
            elif not registry:
                violations.append(_violation("addon_load", module.rel, nodes.lineno, text))
        elif own:
            violations.append(_violation("load_own_code", module.rel, nodes.lineno, text))
        elif open_:
            violations.append(_violation("load_open", module.rel, nodes.lineno, text))
    return violations


def _check_strings(module: Module) -> list[Violation]:
    violations = []
    if module.short != LEDGER:
        for nodes in _strings(module.tree, with_fstring_split=True):
            if SQL.match(nodes.value):
                violations.append(
                    _violation("datenbank", module.rel, nodes.lineno, "SQL außerhalb des Logbuchs")
                )
    if module.short != AI_CALL:
        for nodes in _strings(module.tree, with_docstrings=False):
            if CLAUDE.match(nodes.value.strip()):
                violations.append(
                    _violation("claude", module.rel, nodes.lineno, f"`{nodes.value.strip()}`")
                )
    for nodes in _strings(module.tree):
        if nodes.value.strip() in CASE_TYPES:
            violations.append(
                _violation("case_type", module.rel, nodes.lineno, f"„{nodes.value.strip()}“")
            )
    for hit in re.finditer(r"condition\.sqlite", module.source):
        violations.append(
            _violation(
                "condition", module.rel, _line(module.source, hit.start()), "`condition.sqlite`"
            )
        )
    if module.layer in ("storage", "cli"):
        for nodes in ast.walk(module.tree):
            if isinstance(nodes, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if OLD_WORDS.search(nodes.name):
                    violations.append(
                        _violation("legacy", module.rel, nodes.lineno, f"`{nodes.name}`")
                    )
        if OLD_WORDS.search(module.parts[-1]):
            violations.append(_violation("legacy", module.rel, 0, f"Modul `{module.short}`"))
    if module.layer == "cli":
        for nodes in _strings(module.tree, with_docstrings=False):
            if OLD_WORDS.search(nodes.value):
                violations.append(
                    _violation("legacy", module.rel, nodes.lineno, f"„{nodes.value}“")
                )
    return violations


def _check_environment(module: Module) -> list[Violation]:
    violations = []
    for nodes in ast.walk(module.tree):
        key: ast.AST | None = None
        if isinstance(nodes, ast.Subscript) and _resolved(module, nodes.value) == "os.environ":
            key = nodes.slice
        elif isinstance(nodes, ast.Call) and _resolved(module, nodes.func) in ENVIRONMENT_READ:
            key = nodes.args[0] if nodes.args else ast.Constant(None)
        elif (
            isinstance(nodes, ast.Compare)
            and any(isinstance(o, (ast.In, ast.NotIn)) for o in nodes.ops)
            and any(_resolved(module, c) == "os.environ" for c in nodes.comparators)
        ):
            key = nodes.left
        else:
            continue
        name = key.value if isinstance(key, ast.Constant) and isinstance(key.value, str) else None
        if name is None or name.upper() not in ENVIRONMENT_ALLOWED:
            violations.append(
                _violation(
                    "environment",
                    module.rel,
                    nodes.lineno,
                    f"Umgebungsvariable `{name or '<offen>'}`",
                )
            )
    return violations


def _check_catch(module: Module) -> list[Violation]:
    violations = []
    if module.layer not in CORE_LAYERS:
        return violations
    for nodes in ast.walk(module.tree):
        if not isinstance(nodes, ast.ExceptHandler):
            continue
        if nodes.type is None:
            kinds = []
        elif isinstance(nodes.type, ast.Tuple):
            kinds = nodes.type.elts
        else:
            kinds = [nodes.type]
        names = {(_chain(t) or "").rpartition(".")[2] for t in kinds}
        if "RunImpossible" in names and module.layer != "flows":
            violations.append(
                _violation("catch", module.rel, nodes.lineno, "fängt `LaufUnmoeglich`")
            )
        wide = nodes.type is None or names & {"Exception", "BaseException"}
        if module.layer in UNDER_FLOWS and wide:
            violations.append(_violation("catch", module.rel, nodes.lineno, "fängt alles"))
    return violations


def _check_pure(module: Module) -> list[Violation]:
    violations = []
    if module.layer not in ("rules", "render"):
        return violations
    for nodes in ast.walk(module.tree):
        if not isinstance(nodes, ast.Call):
            continue
        target = _resolved(module, nodes.func) or ""
        fake_clock = target.startswith("datetime.") and target.rpartition(".")[2] in (
            "now",
            "today",
            "utcnow",
        )
        method = (
            isinstance(nodes.func, ast.Attribute)
            and not target
            and nodes.func.attr in A_OUTPUT_METHODS
        )
        if fake_clock or method or _built_in(module, nodes.func, "open"):
            text = target or _chain(nodes.func) or "Aufruf"
            violations.append(_violation("a_and_output", module.rel, nodes.lineno, f"`{text}`"))
    return violations


def _check_folder_lists(module: Module) -> list[Violation]:
    violations = []
    if module.layer in FOLDER_LIST_ALLOWED_IN:
        return violations
    for nodes in ast.walk(module.tree):
        if not isinstance(nodes, ast.Call):
            continue
        target = _resolved(module, nodes.func)
        method = isinstance(nodes.func, ast.Attribute) and nodes.func.attr in LIST_METHODS
        if target in LIST_FUNCTIONS or (target is None and method):
            text = target or _chain(nodes.func) or "Aufruf"
            violations.append(_violation("folder_lists", module.rel, nodes.lineno, f"`{text}`"))
    return violations


def _write_calls(module: Module) -> Iterator[tuple[ast.Call, str, bool]]:
    """Writing file accesses: (node, description, create exclusively only)."""
    for nodes in ast.walk(module.tree):
        if not isinstance(nodes, ast.Call):
            continue
        target = _resolved(module, nodes.func)
        if target in WRITE_FUNCTIONS:
            yield nodes, target, False
            continue
        method = nodes.func.attr if isinstance(nodes.func, ast.Attribute) else None
        if target is None and method in WRITE_METHODS:
            yield nodes, f".{method}()", False
            continue
        mode = None
        if _built_in(module, nodes.func, "open"):
            mode = nodes.args[1] if len(nodes.args) > 1 else None
        elif target is None and method == "open":
            mode = nodes.args[0] if nodes.args else None
        else:
            continue
        for word in nodes.keywords:
            if word.arg == "mode":
                mode = word.value
        if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
            if set(mode.value) & set("wax+"):
                yield nodes, f"open(…, {mode.value!r})", set(mode.value) <= set("xbt")


def _file_store_write_places(tree: ast.Module) -> set[int]:
    """Nodes in `FILE_STORE_WRITE` and in the private functions that call them (also through other
    private ones) — only there may the file store write."""
    functions = {
        instruction.name: instruction
        for instruction in tree.body
        if isinstance(instruction, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    open_ = [name for name in FILE_STORE_WRITE if name in functions]
    reachable: set[str] = set()
    while open_:
        name = open_.pop()
        if name in reachable:
            continue
        reachable.add(name)
        for nodes in ast.walk(functions[name]):
            if (
                isinstance(nodes, ast.Call)
                and isinstance(nodes.func, ast.Name)
                and nodes.func.id.startswith("_")
                and nodes.func.id in functions
            ):
                open_.append(nodes.func.id)
    return {id(nodes) for name in reachable for nodes in ast.walk(functions[name])}


def _check_file_store_writer(module: Module) -> list[Violation]:
    violations = []
    short = module.short
    if short == FILE_STORE_WRITER or short.startswith(f"{FILE_STORE_WRITER}."):
        return violations
    for nodes in ast.walk(module.tree):
        if not isinstance(nodes, (ast.Attribute, ast.Name)):
            continue
        base, _, name = (_resolved(module, nodes) or "").rpartition(".")
        if base == f"{ADDON}.{FILE_STORE}" and name in FILE_STORE_WRITE:
            violations.append(
                _violation("file_store", module.rel, nodes.lineno, f"`{FILE_STORE}.{name}`")
            )
    return violations


def _check_write(module: Module) -> list[Violation]:
    violations = []
    if module.short == FILE_STORE:
        may = _file_store_write_places(module.tree)
        for nodes, text, exclusive in _write_calls(module):
            if (exclusive or text in FILE_STORE_SPELLINGS) and id(nodes) in may:
                continue
            violations.append(
                _violation("file_store", module.rel, nodes.lineno, f"schreibt: {text}")
            )
        for function in _public_functions(module.tree):
            if WRITE_NAME.search(function.name) and function.name not in FILE_STORE_WRITE:
                violations.append(
                    _violation("file_store", module.rel, function.lineno, f"`{function.name}`")
                )
    if module.short == HUMAN_TASK:
        for nodes, text, exclusive in _write_calls(module):
            if not exclusive:
                violations.append(
                    _violation("human_task", module.rel, nodes.lineno, f"schreibt: {text}")
                )
        for function in _public_functions(module.tree):
            name = function.name
            if WRITE_NAME.search(name) and not re.search(r"(^|_)create", name, re.IGNORECASE):
                violations.append(
                    _violation("human_task", module.rel, function.lineno, f"`{name}`")
                )
    if module.layer == "config" and module.short not in CONFIG_CHANGES:
        for function in _public_functions(module.tree):
            if CHANGE_NAME.search(function.name):
                violations.append(
                    _violation("config_change", module.rel, function.lineno, f"`{function.name}`")
                )
    if module.addon == "mail":
        for nodes in ast.walk(module.tree):
            if (
                isinstance(nodes, ast.Call)
                and isinstance(nodes.func, ast.Attribute)
                and nodes.func.attr in MAILBOX_CHANGE
            ):
                violations.append(
                    _violation("mailbox", module.rel, nodes.lineno, f"`.{nodes.func.attr}()`")
                )
        for function in _public_functions(module.tree):
            if MAILBOX_NAME.search(function.name):
                violations.append(
                    _violation("mailbox", module.rel, function.lineno, f"`{function.name}`")
                )
    return violations


def _ledger_write_functions(ledger: Module) -> set[str]:
    functions = {
        f.name: f
        for f in ledger.tree.body
        if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    write = {
        name
        for name, f in functions.items()
        if any(SQL_WRITES.search(k.value) for k in _strings(f, with_fstring_split=True))
    }
    change = True
    while change:
        change = False
        for name, f in functions.items():
            if name in write:
                continue
            called = {
                k.func.id
                for k in ast.walk(f)
                if isinstance(k, ast.Call) and isinstance(k.func, ast.Name)
            }
            if called & write:
                write.add(name)
                change = True
    return {name for name in write if not name.startswith("_")}


def _check_ledger_write(module: Module, write: set[str]) -> list[Violation]:
    violations = []
    if module.short == LEDGER or module.short in LEDGER_WRITER or not write:
        return violations
    for nodes in ast.walk(module.tree):
        if isinstance(nodes, ast.Call):
            target = _resolved(module, nodes.func) or ""
            base, _, name = target.rpartition(".")
            if base == f"{ADDON}.{LEDGER}" and name in write:
                violations.append(
                    _violation("ledger_write", module.rel, nodes.lineno, f"`{LEDGER}.{name}`")
                )
    return violations


def _field_accesses(tree: ast.AST, field: str) -> Iterator[tuple[ast.AST, ast.AST]]:
    """Accesses to a field: (node, expression, accessed on)."""
    for nodes in ast.walk(tree):
        if (
            isinstance(nodes, ast.Subscript)
            and isinstance(nodes.slice, ast.Constant)
            and nodes.slice.value == field
        ):
            yield nodes, nodes.value
        elif (
            isinstance(nodes, ast.Call)
            and isinstance(nodes.func, ast.Attribute)
            and nodes.func.attr == "get"
            and nodes.args
            and isinstance(nodes.args[0], ast.Constant)
            and nodes.args[0].value == field
        ):
            yield nodes, nodes.func.value
        elif isinstance(nodes, ast.Attribute) and nodes.attr == field:
            yield nodes, nodes.value


def _check_identifier(module: Module) -> list[Violation]:
    violations = []
    manifest = f"{ADDON}.{MANIFEST}"
    if module.short == MANIFEST:
        for nodes in _strings(module.tree, with_docstrings=False):
            if nodes.value == "identifier":
                violations.append(
                    _violation(
                        "identifier", module.rel, nodes.lineno, "die Karte nennt `identifier`"
                    )
                )
        for nodes, _ in _field_accesses(module.tree, "identifier"):
            if isinstance(nodes, ast.Attribute):
                violations.append(
                    _violation(
                        "identifier", module.rel, nodes.lineno, "die Karte nennt `identifier`"
                    )
                )
        return violations
    knows_manifest = any(_match(imp.target, manifest) for imp in module.imports)
    for nodes, expression in _field_accesses(module.tree, "identifier"):
        from_manifest = any(
            (_resolved(module, k) or "").startswith(manifest)
            for k in ast.walk(expression)
            if isinstance(k, (ast.Name, ast.Attribute))
        )
        if from_manifest:
            violations.append(
                _violation("identifier", module.rel, nodes.lineno, "Kennung aus der Karte gelesen")
            )
        elif knows_manifest and module.short not in IDENTIFIER_READER:
            violations.append(
                _violation(
                    "identifier", module.rel, nodes.lineno, f"`{module.short}` liest `identifier`"
                )
            )
    return violations


def _refers(nodes: ast.AST, field: str) -> bool:
    if isinstance(nodes, ast.Name):
        return nodes.id == field
    return any(k is nodes for k, _ in _field_accesses(nodes, field))


def _check_number(module: Module) -> list[Violation]:
    hit = [
        nodes
        for nodes in ast.walk(module.tree)
        if isinstance(nodes, ast.BoolOp)
        and isinstance(nodes.op, ast.Or)
        and any(_refers(w, "dossier_id") for w in nodes.values)
        and any(_refers(w, "number") for w in nodes.values)
    ]
    hit.sort(key=lambda k: k.lineno)
    allowed = NUMBER_PLACES.get(module.short, 0)
    return [
        _violation("number_as_key", module.rel, k.lineno, "Akten-ID mit der Nummer als Ersatz")
        for k in hit[allowed:]
    ]


def _check_gate_methods(code: Code, module: Module) -> list[Violation]:
    violations = []
    for category in ast.walk(module.tree):
        if not isinstance(category, ast.ClassDef):
            continue
        for instruction in category.body:
            if not isinstance(instruction, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            owner = code.gate_methods.get(instruction.name)
            if owner is not None and owner != module.short:
                violations.append(
                    _violation(
                        "gate_method",
                        module.rel,
                        instruction.lineno,
                        f"`{category.name}.{instruction.name}` ersetzt den Weg aus `{owner}`",
                    )
                )
    return violations


def _check_addon_names(module: Module, paid_addons: list[str]) -> list[Violation]:
    violations = []
    for name in paid_addons:
        if name == module.addon:
            continue
        path = re.compile(rf"addons[./\\]+{re.escape(name)}\b")
        exact_allowed = name == "mail" and module.layer != "addons"
        for nodes in _strings(module.tree):
            exact = nodes.value.strip() == name and not exact_allowed
            if exact or path.search(nodes.value):
                violations.append(
                    _violation("addon_name", module.rel, nodes.lineno, f"nennt `{name}`")
                )
    return violations


def _check_file_names(code: Code) -> list[Violation]:
    occurrence_locations: dict[str, list[tuple[Module, int]]] = defaultdict(list)
    for module in code.modules.values():
        for nodes in _strings(module.tree, with_docstrings=False):
            if FILE_NAME.match(nodes.value):
                occurrence_locations[nodes.value].append((module, nodes.lineno))
    violations = []
    for name, locations in sorted(occurrence_locations.items()):
        modules = {m.name for m, _ in locations}
        only_config = all(code.modules[m].layer == "config" for m in modules)
        for module, line in locations:
            if name in HUMAN_FILES and module.short != HUMAN_TASK:
                violations.append(_violation("human_task", module.rel, line, f"`{name}`"))
            elif module.layer not in FILE_NAME_ALLOWED_IN:
                violations.append(
                    _violation("file_name", module.rel, line, f"`{name}` außerhalb der Ablage")
                )
            elif len(modules) > 1 and not only_config:
                other = ", ".join(sorted(m for m in modules if m != module.name))
                violations.append(
                    _violation("file_name", module.rel, line, f"`{name}` steht auch in {other}")
                )
    return violations


def _check_headers(code: Code) -> list[Violation]:
    violations = []
    for module in code.modules.values():
        if module.addon_beginning and not module.source.strip():
            continue
        first_one = module.tree.body[0] if module.tree.body else None
        if first_one is None or not _is_docstring(first_one):
            violations.append(
                _violation("without_header", module.rel, 1, "kein Docstring am Anfang")
            )
            continue
        text = first_one.value.value.strip()
        if len(text.split()) < 2 or not re.search(r"[.!?]", text):
            violations.append(_violation("without_header", module.rel, 1, "der Kopf ist kein Satz"))
    return violations


def _check_lists(code: Code) -> list[Violation]:
    def real(short: str) -> bool:
        return f"{ADDON}.{short}" in code.modules

    violations = []
    for source, targets in sorted(code.release.items()):
        for name in [source, *sorted(targets)]:
            if not real(name):
                violations.append(
                    _violation("list_entry_unecht", THIS_FILE, 0, f"Freigabe nennt `{name}`")
                )
    for name in sorted(code.only_standard):
        if not real(name) or name.split(".")[0] not in CORE_LAYERS:
            violations.append(
                _violation("list_entry_unecht", THIS_FILE, 0, f"NUR_STANDARD nennt `{name}`")
            )
    for method, owner in sorted(code.gate_methods.items()):
        module = code.modules.get(f"{ADDON}.{owner}")
        defined = module is not None and any(
            isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef)) and k.name == method
            for k in ast.walk(module.tree)
        )
        if not defined:
            violations.append(
                _violation(
                    "list_entry_unecht",
                    THIS_FILE,
                    0,
                    f"SCHLEUSEN_METHODEN: `{owner}` definiert `{method}` nicht",
                )
            )
    return violations


# --- Checks: files of the code folder --------------------------------------------------------


def _ship(root: Path) -> Iterator[Path]:
    """Files that are shipped with the code folder (without the workshop)."""
    for entry in sorted(root.iterdir()):
        if entry.is_file() and entry.name not in DEVELOPMENT_FILES:
            yield entry
    for folder in (ADDON, "docs"):
        base = root / folder
        if base.is_dir():
            for file in sorted(base.rglob("*")):
                if file.is_file() and "__pycache__" not in file.parts:
                    yield file


def _check_structure(root: Path) -> list[Violation]:
    violations = []
    for entry in sorted(root.iterdir()):
        name = entry.name
        if entry.is_dir():
            allowed = name in {
                ADDON,
                "docs",
                "__pycache__",
            } | DEVELOPMENT_FOLDER | SHIPPED_FOLDER or name.startswith(".")
        else:
            allowed = (
                name.endswith((".cmd", ".ps1", ".sh"))
                or name in ("pyproject.toml", ".python-version")
                or name in SHIPPED_FILES
                or name.lower().startswith("readme")
                or name in DEVELOPMENT_FILES
            )
        if not allowed:
            violations.append(
                _violation("structure", name, 0, "gehört nicht oben in den Code-Ordner")
            )
    addon = root / ADDON
    if addon.is_dir():
        for entry in sorted(addon.iterdir()):
            if entry.name in ("__init__.py", "__pycache__"):
                continue
            if not (entry.is_dir() and entry.name in LAYERS):
                violations.append(
                    _violation(
                        "without_layer",
                        f"{ADDON}/{entry.name}",
                        0,
                        "liegt in keinem Schichtordner",
                    )
                )
        beginning = addon / "__init__.py"
        if beginning.is_file():
            tree = ast.parse(beginning.read_text(encoding="utf-8"))
            if any(not (i == 0 and _is_docstring(a)) for i, a in enumerate(tree.body)):
                violations.append(
                    _violation("structure", f"{ADDON}/__init__.py", 0, "Paketanfang enthält Code")
                )
    docs = root / "docs"
    if docs.is_dir():
        for file in sorted(p for p in docs.rglob("*") if p.is_file()):
            rel = file.relative_to(root).as_posix()
            developer = rel.startswith(DEVELOPER_DOCS) and file.suffix == ".md"
            pdf = file.suffix == ".pdf" and (rel[:-4] + ".md" in DOCS_FILES or rel in DOCS_DRAWINGS)
            if rel not in DOCS_FILES and not developer and not pdf:
                violations.append(_violation("structure", rel, 0, "nicht im festen Satz der Doku"))
    return violations


def _check_files(root: Path, code: Code) -> list[Violation]:
    violations = []
    paid_addons = code.paid_addons()
    for file in _ship(root):
        rel = file.relative_to(root).as_posix()
        if COMPANY_VALUES.match(file.name) and file.name != "config_reference.json":
            violations.append(_violation("company_own", rel, 0, "Firmenwerte im Code-Ordner"))
        if re.match(r"^requirements.*\.txt$", file.name, re.IGNORECASE):
            violations.append(_violation("addon_list", rel, 0, "zweite Paketliste"))
        text = file.read_text(encoding="utf-8", errors="replace")
        for hit in re.finditer(r"gateway", text, re.IGNORECASE):
            violations.append(
                _violation("gateway", rel, _line(text, hit.start()), "nennt „gateway“")
            )
        if file.suffix in (".py", ".cmd", ".ps1", ".sh") or file.name.lower().startswith("readme"):
            for hit in ADDON_LIST.finditer(text):
                violations.append(
                    _violation("addon_list", rel, _line(text, hit.start()), f"„{hit[0]}“")
                )
        if file.parent == root and file.suffix in (".cmd", ".ps1", ".sh"):
            for name in paid_addons:
                pattern = (
                    rf"addons[./\\]+{re.escape(name)}\b"
                    if name == "mail"
                    else rf"\b{re.escape(name)}\b"
                )
                for hit in re.finditer(pattern, text, re.IGNORECASE):
                    violations.append(
                        _violation("addon_name", rel, _line(text, hit.start()), f"nennt `{name}`")
                    )
        if rel.startswith(DEVELOPER_DOCS) and file.suffix == ".md":
            for notice in _docs_check(text, _tree_names(code)):
                violations.append(_violation("docs", rel, 0, notice))
    for folder in (root / ADDON, root / "docs"):
        if folder.is_dir():
            for under in folder.rglob("company"):
                if under.is_dir():
                    rel = under.relative_to(root).as_posix()
                    violations.append(_violation("company_own", rel, 0, "Ordner `company`"))
    return violations


def _tree_names(code: Code) -> set[str]:
    names: set[str] = set()
    for module in code.modules.values():
        last = module.parts[-1]
        names |= {module.name, module.short, last, module.rel, module.rel.split("/")[-1]}
        steps = module.rel.split("/")
        names |= {"/".join(steps[i:]) for i in range(len(steps))}
        for nodes in ast.walk(module.tree):
            if isinstance(nodes, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names |= {
                    nodes.name,
                    f"{module.short}.{nodes.name}",
                    f"{module.name}.{nodes.name}",
                    f"{last}.{nodes.name}",
                }
            if isinstance(nodes, ast.ClassDef):
                for member in nodes.body:
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        names |= {
                            f"{nodes.name}.{member.name}",
                            f"{last}.{nodes.name}.{member.name}",
                        }
            if (
                isinstance(nodes, ast.Constant)
                and isinstance(nodes.value, str)
                and re.fullmatch(r"[\w.]+", nodes.value)
            ):
                # keys built in pieces: `f"{ADDON}.token_create"`, prefix `features.alert.smtp`
                links = nodes.value.strip(".").split(".")
                names |= {".".join(links[:i]) for i in range(1, len(links))}
                names.add(nodes.value.strip("."))
            if isinstance(nodes, ast.Name):
                names.add(nodes.id)
            elif isinstance(nodes, ast.Attribute):
                names.add(nodes.attr)
            elif isinstance(nodes, ast.alias):
                names.add(nodes.asname or nodes.name)
            elif isinstance(nodes, ast.arg):
                names.add(nodes.arg)
            elif isinstance(nodes, ast.Assign) and nodes in module.tree.body:
                for target in nodes.targets:
                    if isinstance(target, ast.Name):
                        names.add(f"{last}.{target.id}")
        names |= {k.value for k in _strings(module.tree, with_docstrings=False)}
    return names


def _docs_check(text: str, tree_names: set[str]) -> list[str]:
    # Only code references count: a module file (`flows/run.py`) or a dotted chain of identifiers
    # (`run.sweep`, `vbkb.cli.main`, a setting key). File names in the memory and paths with
    # placeholders are data, not code.
    names = set()
    for n in re.findall(r"`([^`\s]+)`", text):
        n = n.removesuffix("()").replace("\\", "/")
        if re.fullmatch(r"[\w/]+\.py", n):
            names.add(n)
        elif (
            re.fullmatch(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)+", n)
            and n.rsplit(".", 1)[1] not in DATA_SUFFIXES
            and not re.fullmatch(r"[DMY.]+", n)
        ):
            names.add(n)
    # A chain counts as known when it is known whole or each of its links is a name of the
    # code (enum member, field, setting key under its add-on).
    unknown = sorted(
        n
        for n in names - tree_names
        if n.endswith(".py") or not all(p in tree_names for p in n.split("."))
    )
    notices = [f"`{n}` gibt es nicht im Code" for n in unknown]
    if len(names) < 50:
        notices.append(f"nennt nur {len(names)} Namen (mindestens 50)")
    return notices


def _comment_and_docstrings(file: Path) -> Iterator[tuple[int, str]]:
    text = file.read_text(encoding="utf-8", errors="replace")
    if file.suffix == ".py":
        for char in tokenize.generate_tokens(io.StringIO(text).readline):
            if char.type == tokenize.COMMENT:
                yield char.start[0], char.string
        tree = ast.parse(text)
        for nodes in ast.walk(tree):
            if (
                isinstance(nodes, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                and nodes.body
                and _is_docstring(nodes.body[0])
            ):
                yield nodes.body[0].lineno, nodes.body[0].value.value
    elif file.suffix == ".cmd":
        for number, line in enumerate(text.splitlines(), 1):
            small = line.strip().lower()
            if small == "rem" or small.startswith(("rem ", "rem\t", "::")):
                yield number, line
    else:
        for number, line in enumerate(text.splitlines(), 1):
            if "#" in line:
                yield number, line.split("#", 1)[1]


def _check_chronicle(root: Path) -> list[Violation]:
    files: list[Path] = []
    for folder in (ADDON, "tests"):
        base = root / folder
        if base.is_dir():
            files += [p for p in sorted(base.rglob("*.py")) if "__pycache__" not in p.parts]
    files += [
        p
        for p in sorted(root.iterdir())
        if p.is_file() and (p.suffix in (".cmd", ".ps1", ".sh") or p.name == "pyproject.toml")
    ]
    violations = []
    for file in files:
        rel = file.relative_to(root).as_posix()
        for line, text in _comment_and_docstrings(file):
            for pattern in CHRONICLE:
                for hit in pattern.finditer(text):
                    violations.append(_violation("chronicle", rel, line, f"„{hit[0]}“"))
    return violations


# --- Total ----------------------------------------------------------------------------------


def _exception_apply(
    violations: list[Violation], exceptions: Mapping[tuple[str, str], tuple[int, str]]
) -> list[Violation]:
    groups: dict[tuple[str, str], list[Violation]] = defaultdict(list)
    for violation in violations:
        groups[(violation.type, violation.file)].append(violation)
    remaining = []
    for key, items in groups.items():
        if key not in exceptions:
            remaining += items
            continue
        count = exceptions[key][0]
        if len(items) > count:
            remaining += items
        elif len(items) < count:
            remaining.append(
                _violation(
                    "ausnahme_unnoetig",
                    key[1],
                    0,
                    f"Liste erlaubt {count}× `{key[0]}`, gefunden {len(items)}",
                )
            )
    for (kind, file), (count, _) in exceptions.items():
        if (kind, file) not in groups:
            remaining.append(
                _violation(
                    "ausnahme_unnoetig", file, 0, f"Liste erlaubt {count}× `{kind}`, gefunden 0"
                )
            )
    return remaining


def check(
    root: Path,
    *,
    release: Mapping[str, frozenset[str]] = ADDON_RELEASE,
    only_standard: frozenset[str] = ONLY_STANDARD,
    gate_methods: Mapping[str, str] = GATE_METHODS,
    exceptions: Mapping[tuple[str, str], tuple[int, str]] | None = None,
    extra: Sequence[Path] = (),
) -> list[Violation]:
    code = _code_read(root, release, only_standard, gate_methods, extra)
    violations = (
        _check_imports(code)
        + _check_rings(code)
        + _check_modules(code)
        + _check_file_names(code)
        + _check_headers(code)
        + _check_lists(code)
        + _check_structure(root)
        + _check_files(root, code)
        + _check_chronicle(root)
    )
    return _exception_apply(violations, exceptions or {})


# --- Helpers for the bad examples ------------------------------------------------------------


def _addon(root: Path, files: dict[str, str]) -> Path:
    """Create a small package; missing package starts get a head."""
    for rel_path, text in files.items():
        file = root / rel_path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    addon = root / ADDON
    addon.mkdir(exist_ok=True)
    for folder in [addon, *(p for p in addon.rglob("*") if p.is_dir())]:
        beginning = folder / "__init__.py"
        if not beginning.exists():
            beginning.write_text('"""Paketanfang der Probe."""\n', encoding="utf-8")
    return root


def _from(violations: list[Violation], kind: str) -> list[Violation]:
    return [v for v in violations if v.type == kind]


def _locations(violations: list[Violation], kind: str) -> list[str]:
    return sorted(v.file for v in violations if v.type == kind)


def _ruff(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "ruff", *arguments],
        cwd=CODE_FOLDER,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


# === The real code ==========================================================================


def test_no_new_violations():
    """S1–S16, G1–G20 and the gates together on the real code; every violation with a hint."""
    exceptions = {k: w for k, w in EXCEPTIONS.items() if k[0] != "ruff_format"}
    violations = check(CODE_FOLDER, exceptions=exceptions, extra=EXTRA_FOLDERS)
    assert not violations, "\n" + "\n".join(map(str, violations))


def test_every_module_has_a_layer():
    """S3 on the real code."""
    assert _from(_check_structure(CODE_FOLDER), "without_layer") == []


def test_only_commands_at_the_top():
    """G7 on the real code."""
    assert _check_structure(CODE_FOLDER) == []


def test_add_on_contract_names_all_layers():
    """S4/S16: the contract "the core never imports `vbkb.addons`" holds for every core layer."""
    folder = {
        p.name for p in (CODE_FOLDER / ADDON).iterdir() if p.is_dir() and p.name != "__pycache__"
    }
    assert set(CORE_LAYERS) == folder - {"addons"}
    assert set(MAY_USE) == set(CORE_LAYERS)
    assert all("addons" not in allowed for allowed in MAY_USE.values())


def test_lists_name_only_real_modules():
    """S16: release, standard-library list and gate methods name only real modules."""
    code = _code_read(CODE_FOLDER, ADDON_RELEASE, ONLY_STANDARD, GATE_METHODS, EXTRA_FOLDERS)
    assert _check_lists(code) == []


def test_every_violation_kind_has_a_hint():
    """S16: for every kind of violation and every contract there is a hint, none unused."""
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    use = {
        k.args[0].value
        for k in ast.walk(tree)
        if isinstance(k, ast.Call)
        and isinstance(k.func, ast.Name)
        and k.func.id in ("_violation", "notify")
        and k.args
        and isinstance(k.args[0], ast.Constant)
    }
    use |= {kind for _, _, kind in NEVER_FROM}
    assert use == set(HINTS)
    for kind, hint in HINTS.items():
        assert len(hint.split()) >= 6, kind
    assert str(_violation("ring", "a.py", 3, "x")).endswith(HINTS["ring"])


def test_ruff_finds_import_in_function(tmp_path):
    """S7: ruff reports an import in a function (PLC0415)."""
    test = tmp_path / "test.py"
    test.write_text('"""Probe."""\n\n\ndef f():\n    import json\n\n    return json\n', "utf-8")
    result = _ruff(
        "check",
        "--no-cache",
        "--config",
        str(CODE_FOLDER / "pyproject.toml"),
        "--extend-select",
        "PLC0415",
        str(test),
    )
    assert result.returncode == 1, result.stderr
    assert "PLC0415" in result.stdout


def test_ruff_clean():
    """S7/S17: `ruff check` over all the code, plus imports only at the top (PLC0415)."""
    result = _ruff("check", "--no-cache", "--extend-select", "PLC0415", ".")
    assert result.returncode == 0, result.stdout + result.stderr


def test_ruff_format_clean():
    """S17: every Python file looks the way `ruff format` writes it."""
    result = _ruff("format", "--check", "--no-cache", ".")
    assert result.returncode in (0, 1), result.stderr
    files = set(re.findall(r"^Would reformat: (.+?)\s*$", result.stdout, re.MULTILINE))
    files |= set(re.findall(r"^\s*--> (.+?):\d+:\d+\s*$", result.stdout, re.MULTILINE))
    assert files or result.returncode == 0, result.stdout
    violations = [
        _violation("ruff_format", Path(d).as_posix(), 0, "anders als `ruff format` sie schreibt")
        for d in sorted(files)
    ]
    exceptions = {k: w for k, w in EXCEPTIONS.items() if k[0] == "ruff_format"}
    remainder = _exception_apply(violations, exceptions)
    assert not remainder, "\n" + "\n".join(map(str, remainder))


# === Layers (S1–S16) ======================================================================


def test_finds_reach_upwards(tmp_path):
    """S1: an import into a higher or not permitted layer is reported."""
    _addon(
        tmp_path,
        {
            "vbkb/storage/dossier.py": '"""Liest Akten."""\n\nfrom vbkb.tasks import case\n',
            "vbkb/tasks/case.py": '"""Bearbeitet einen Vorgang."""\n',
            "vbkb/rules/rule.py": '"""Entscheidet etwas."""\n\nfrom vbkb.storage import dossier\n',
            "vbkb/render/page.py": '"""Erzeugt Seiten."""\n\nfrom vbkb.rules import rule\n',
            "vbkb/tasks/good.py": '"""Benutzt nach unten."""\n\nfrom vbkb.storage import dossier\n',
        },
    )
    assert _locations(check(tmp_path), "layer") == ["vbkb/rules/rule.py", "vbkb/storage/dossier.py"]


def test_finds_cycle_within_a_layer(tmp_path):
    """S2: two modules of the same layer that import each other form a cycle."""
    _addon(
        tmp_path,
        {
            "vbkb/rules/a.py": '"""Regel a."""\n\nfrom vbkb.rules import b\n',
            "vbkb/rules/b.py": '"""Regel b."""\n\nfrom vbkb.rules import a\n',
            "vbkb/rules/c.py": '"""Regel c."""\n\nfrom vbkb.rules import a\n',
        },
    )
    rings = _from(check(tmp_path), "ring")
    assert len(rings) == 1
    assert "vbkb.rules.a" in rings[0].text and "vbkb.rules.b" in rings[0].text
    assert "vbkb.rules.c" not in rings[0].text


def test_file_without_layer_folder_is_flagged(tmp_path):
    """S3: a module directly in the root package or in a foreign folder is flagged."""
    _addon(
        tmp_path,
        {
            "vbkb/loose.py": '"""Liegt lose."""\n',
            "vbkb/misc/x.py": '"""Liegt woanders."""\n',
            "vbkb/rules/good.py": '"""Liegt richtig."""\n',
        },
    )
    assert _locations(check(tmp_path), "without_layer") == ["vbkb/loose.py", "vbkb/misc"]


def test_finds_add_on_import_also_in_start_part_and_in_function(tmp_path):
    """S4: every import of `vbkb.addons` by the core is reported, also in the start part."""
    _addon(
        tmp_path,
        {
            "vbkb/addons/questions/watcher.py": '"""Wacht über einen Kanal."""\n',
            "vbkb/flows/tick.py": '"""Hält den Takt."""\n\nimport vbkb.addons.questions.watcher\n',
            "vbkb/cli/start.py": """
                \"\"\"Startet etwas.\"\"\"


                def main():
                    from vbkb.addons.questions import watcher

                    return watcher


                if __name__ == "__main__":
                    import vbkb.addons
                """,
            "vbkb/tasks/walk.py": """
                \"\"\"Arbeitet.\"\"\"


                def machen():
                    import vbkb.addons.questions
                """,
        },
    )
    assert _locations(check(tmp_path), "addon_import") == [
        "vbkb/cli/start.py",
        "vbkb/cli/start.py",
        "vbkb/flows/tick.py",
        "vbkb/tasks/walk.py",
    ]


def test_finds_add_on_reaching_beyond_its_release(tmp_path):
    """S5: an add-on uses from the core only what is released for it."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/ai_call.py": '"""Startet die KI."""\n',
            "vbkb/tasks/read_pipeline.py": '"""Liest Dateien."""\n',
            "vbkb/config/settings.py": '"""Gibt Werte heraus."""\n',
            "vbkb/addons/questions/answer.py": """
                \"\"\"Holt eine Antwort.\"\"\"

                from vbkb.config import settings
                from vbkb.tasks import ai_call, read_pipeline
                """,
        },
    )
    release = {"addons.questions.answer": frozenset({"tasks.ai_call", "config.settings"})}
    hit = _from(check(tmp_path, release=release), "addon_release")
    assert len(hit) == 1 and "tasks.read_pipeline" in hit[0].text


def test_finds_package_start_that_loads_foreign_code_late(tmp_path):
    """S5: also inside a function of its package start an add-on loads nothing foreign."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/read_pipeline.py": '"""Liest Dateien."""\n',
            "vbkb/addons/questions/__init__.py": """
                \"\"\"Paketanfang des Kaufmoduls.\"\"\"


                def load():
                    from vbkb.tasks import read_pipeline

                    return read_pipeline
                """,
        },
    )
    violations = check(tmp_path)
    assert _locations(violations, "addon_release") == ["vbkb/addons/questions/__init__.py"]
    assert _locations(violations, "import_mitten") == ["vbkb/addons/questions/__init__.py"]


def test_finds_reach_upwards_in_questions(tmp_path):
    """S6: in the add-on `questions`, administration over watcher over answer/latch/state holds."""
    _addon(
        tmp_path,
        {
            "vbkb/addons/questions/state.py": '"""Führt den Stand."""\n\n'
            "from vbkb.addons.questions import watcher\n",
            "vbkb/addons/questions/watcher.py": '"""Wacht über einen Kanal."""\n\n'
            "from vbkb.addons.questions import state, administration\n",
            "vbkb/addons/questions/administration.py": '"""Bietet die Bedienseite."""\n\n'
            "from vbkb.addons.questions import watcher\n",
        },
    )
    hit = _from(check(tmp_path), "addon_order")
    assert sorted((v.file, v.text.rpartition("`addons.questions.")[2]) for v in hit) == [
        ("vbkb/addons/questions/state.py", "watcher`"),
        ("vbkb/addons/questions/watcher.py", "administration`"),
    ]


def test_finds_import_in_the_middle_of_the_file(tmp_path):
    """S7: imports stand at the top, not after the first code and not in a function."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/mitten.py": '"""Arbeitet."""\n\nLIMIT = 3\n\nimport json\n',
            "vbkb/tasks/function.py": '"""Arbeitet."""\n\n\ndef f():\n    import json\n\n'
            "    return json\n",
            "vbkb/tasks/good.py": '"""Arbeitet."""\n\nimport json\nimport sys\n\n'
            "VALUE = (json, sys)\n",
        },
    )
    assert _locations(check(tmp_path), "import_mitten") == [
        "vbkb/tasks/function.py",
        "vbkb/tasks/mitten.py",
    ]


def test_finds_import_in_class_body(tmp_path):
    """S7: no import in the class body either."""
    _addon(
        tmp_path,
        {"vbkb/tasks/category.py": '"""Arbeitet."""\n\n\nclass Gang:\n    import json\n'},
    )
    assert _locations(check(tmp_path), "import_mitten") == ["vbkb/tasks/category.py"]


def test_finds_own_import_in_and_after_a_block(tmp_path):
    """S7: an import in the `if` block and one after changing `os.environ` are "in the middle"."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/block.py": """
                \"\"\"Arbeitet.\"\"\"

                import sys

                if sys.platform == "win32":
                    import json
                """,
            "vbkb/tasks/environment.py": """
                \"\"\"Arbeitet.\"\"\"

                import os

                os.environ["UV"] = "1"
                import json
                """,
        },
    )
    assert _locations(check(tmp_path), "import_mitten") == [
        "vbkb/tasks/block.py",
        "vbkb/tasks/environment.py",
    ]


def test_finds_from_import(tmp_path):
    """S8: import own code as a module, never a name from it."""
    _addon(
        tmp_path,
        {
            "vbkb/rules/b.py": '"""Regel b."""\n\n\ndef f():\n    return 1\n',
            "vbkb/rules/a.py": '"""Regel a."""\n\nfrom vbkb.rules.b import f\n\nVALUE = f\n',
            "vbkb/rules/c.py": '"""Regel c."""\n\nfrom vbkb.rules import b\n\n\ndef g():\n'
            "    return b.f() + 1\n",
        },
    )
    assert _locations(check(tmp_path), "from_import") == ["vbkb/rules/a.py"]


def test_finds_foreign_underscore(tmp_path):
    """S9: a module uses no underscore name of another module."""
    _addon(
        tmp_path,
        {
            "vbkb/rules/b.py": '"""Regel b."""\n\n\ndef _intern():\n    return 1\n',
            "vbkb/rules/a.py": """
                \"\"\"Regel a.\"\"\"

                from vbkb.rules import b


                def f():
                    return b._intern() + 1
                """,
        },
    )
    assert _locations(check(tmp_path), "foreign_unterstrich") == ["vbkb/rules/a.py"]


def test_dunder_is_not_an_underscore(tmp_path):
    """S9 (counter-check): `__file__` and other dunder names are not a foreign underscore."""
    _addon(
        tmp_path,
        {
            "vbkb/rules/b.py": '"""Regel b."""\n',
            "vbkb/rules/a.py": """
                \"\"\"Regel a.\"\"\"

                from vbkb.rules import b


                def _eigenes():
                    return (b.__file__, b.__name__)


                def f():
                    return _eigenes()
                """,
        },
    )
    assert _from(check(tmp_path), "foreign_unterstrich") == []


def test_finds_alias_for_foreign_name(tmp_path):
    """S10: no foreign name under an own name (`G = b.f`)."""
    _addon(
        tmp_path,
        {
            "vbkb/rules/b.py": '"""Regel b."""\n\n\ndef f():\n    return 1\n',
            "vbkb/rules/a.py": '"""Regel a."""\n\nfrom vbkb.rules import b\n\nG = b.f\n',
        },
    )
    assert _locations(check(tmp_path), "forwarding") == ["vbkb/rules/a.py"]


def test_finds_pass_through(tmp_path):
    """S10: no function that merely calls a foreign one with the same parameters."""
    _addon(
        tmp_path,
        {
            "vbkb/rules/b.py": '"""Regel b."""\n\n\ndef f(x, *, y=0):\n    return x + y\n',
            "vbkb/rules/a.py": """
                \"\"\"Regel a.\"\"\"

                from vbkb.rules import b


                def g(x, *, y):
                    \"\"\"Reicht weiter.\"\"\"
                    return b.f(x, y=y)
                """,
        },
    )
    hit = _from(check(tmp_path), "forwarding")
    assert len(hit) == 1 and "`g`" in hit[0].text


def test_wrapper_with_fixed_value_is_no_forwarding(tmp_path):
    """S10 (counter-check): an added fixed value or a further processed result is permitted."""
    _addon(
        tmp_path,
        {
            "vbkb/rules/b.py": '"""Regel b."""\n\n\ndef f(x, y=0):\n    return x + y\n',
            "vbkb/rules/a.py": """
                \"\"\"Regel a.\"\"\"

                from vbkb.rules import b


                def mit_festem_wert(x):
                    return b.f(x, 3)


                def weiterverarbeitet(x):
                    return b.f(x) + 1
                """,
        },
    )
    assert _from(check(tmp_path), "forwarding") == []


def test_finds_loading_of_own_code(tmp_path):
    """S11: own code is never loaded as text through a name."""
    _addon(
        tmp_path,
        {
            "vbkb/rules/b.py": '"""Regel b."""\n',
            "vbkb/tasks/a.py": """
                \"\"\"Arbeitet.\"\"\"

                import importlib


                def load():
                    return (importlib.import_module("vbkb.rules.b"), __import__("vbkb.rules"))
                """,
        },
    )
    assert _locations(check(tmp_path), "load_own_code") == ["vbkb/tasks/a.py"] * 2


def test_finds_loading_via_open_name(tmp_path):
    """S11: loading through a name known only at run time only with an entry in the list."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/reader.py": """
                \"\"\"Holt Text aus einer Datei.\"\"\"

                import importlib


                def library(name):
                    return importlib.import_module(name)
                """,
        },
    )
    assert _locations(check(tmp_path), "load_open") == ["vbkb/tasks/reader.py"]
    exceptions = {("load_open", "vbkb/tasks/reader.py"): (1, "Fremde Bibliothek bei Bedarf.")}
    violations = check(tmp_path, exceptions=exceptions)
    assert _from(violations, "load_open") == [] and _from(violations, "ausnahme_unnoetig") == []


def test_loading_add_on_registry_and_foreign_code_is_permitted(tmp_path):
    """S11 (counter-check): `module_directory` loads the registry; a fixed foreign name is fine."""
    _addon(
        tmp_path,
        {
            "vbkb/config/module_directory.py": """
                \"\"\"Findet installierte Kaufmodule.\"\"\"

                import importlib


                def registry(name):
                    return importlib.import_module(f"vbkb.addons.{name}.registry")


                def language():
                    return importlib.import_module("faster_whisper")
                """,
        },
    )
    violations = check(tmp_path)
    for kind in ("load_open", "load_own_code", "addon_load"):
        assert _from(violations, kind) == [], kind


def test_finds_core_that_loads_add_on_internals(tmp_path):
    """S11: the core loads only the registry of an add-on, never internals or the package start."""
    _addon(
        tmp_path,
        {
            "vbkb/config/module_directory.py": """
                \"\"\"Findet installierte Kaufmodule.\"\"\"

                import importlib


                def watcher(name):
                    return importlib.import_module(f"vbkb.addons.{name}.watcher")


                def beginning(name):
                    return importlib.import_module("vbkb.addons." + name)
                """,
            "vbkb/flows/tick.py": """
                \"\"\"Hält den Takt.\"\"\"

                import importlib


                def registry(name):
                    return importlib.import_module(f"vbkb.addons.{name}.registry")
                """,
        },
    )
    assert _locations(check(tmp_path), "addon_load") == [
        "vbkb/config/module_directory.py",
        "vbkb/config/module_directory.py",
        "vbkb/flows/tick.py",
    ]


def test_finds_unnecessary_entry_in_the_exception_list(tmp_path):
    """S16: an entry that nobody needs any more or that permits too much turns red."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/reader.py": '"""Holt Text aus einer Datei."""\n',
            "vbkb/cli/display.py": '"""Zeigt etwas."""\n\nprint("a")\n',
        },
    )
    exceptions = {
        ("load_open", "vbkb/tasks/reader.py"): (1, "Fremde Bibliothek bei Bedarf."),
        ("chronicle", "vbkb/cli/display.py"): (2, "Datum ist ein Datenwert."),
    }
    assert _locations(check(tmp_path, exceptions=exceptions), "ausnahme_unnoetig") == [
        "vbkb/cli/display.py",
        "vbkb/tasks/reader.py",
    ]


def test_finds_call_of_foreign_main(tmp_path):
    """S12: nobody calls the `main` of another module; a program is started as a process."""
    _addon(
        tmp_path,
        {
            "vbkb/cli/a.py": '"""Befehl a."""\n\n\ndef main():\n    return 0\n',
            "vbkb/cli/b.py": """
                \"\"\"Befehl b.\"\"\"

                from vbkb.cli import a


                def run():
                    return a.main()
                """,
        },
    )
    assert _locations(check(tmp_path), "main_call") == ["vbkb/cli/b.py"]


def test_finds_call_of_own_main(tmp_path):
    """S12: the module itself does not call its `main` from another function either."""
    _addon(
        tmp_path,
        {
            "vbkb/cli/c.py": """
                \"\"\"Befehl c.\"\"\"


                def main():
                    return 0


                def tasks():
                    return main()
                """,
        },
    )
    assert _locations(check(tmp_path), "main_call") == ["vbkb/cli/c.py"]


def test_start_block_may_call_main(tmp_path):
    """S12 (counter-check): only the block `if __name__ == "__main__":` calls `main`."""
    _addon(
        tmp_path,
        {
            "vbkb/cli/d.py": """
                \"\"\"Befehl d.\"\"\"


                def main():
                    return 0


                if __name__ == "__main__":
                    raise SystemExit(main())
                """,
        },
    )
    assert _from(check(tmp_path), "main_call") == []


def test_finds_own_function_calling_main_in_an_add_on(tmp_path):
    """S12: in an add-on too, a function that calls `main` is reported."""
    _addon(
        tmp_path,
        {
            "vbkb/addons/questions/daemon.py": """
                \"\"\"Dienst des Kaufmoduls.\"\"\"


                def main():
                    return 0


                def los():
                    return main()
                """,
        },
    )
    assert _locations(check(tmp_path), "main_call") == ["vbkb/addons/questions/daemon.py"]


def test_finds_command_that_is_imported(tmp_path):
    """S12: outside `cli` nobody imports a command, not even an add-on."""
    _addon(
        tmp_path,
        {
            "vbkb/cli/a.py": '"""Befehl a."""\n',
            "vbkb/flows/run.py": '"""Führt einen Lauf."""\n\nfrom vbkb.cli import a\n',
            "vbkb/addons/questions/x.py": '"""Teil des Kaufmoduls."""\n\nfrom vbkb.cli import a\n',
        },
    )
    assert _locations(check(tmp_path), "command_importiert") == [
        "vbkb/addons/questions/x.py",
        "vbkb/flows/run.py",
    ]


def test_finds_start_part_outside_cli(tmp_path):
    """S12: only `cli` and add-ons have a start part."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/walk.py": '"""Arbeitet."""\n\n\ndef main():\n    return 0\n',
            "vbkb/flows/run.py": """
                \"\"\"Führt einen Lauf.\"\"\"

                VALUE = 0

                if __name__ == "__main__":
                    raise SystemExit(VALUE)
                """,
        },
    )
    assert _locations(check(tmp_path), "start_part_foreign") == [
        "vbkb/flows/run.py",
        "vbkb/tasks/walk.py",
    ]


def test_start_part_in_the_commands_and_in_an_add_on_is_permitted(tmp_path):
    """S12 (counter-check): a clean start part in `cli` and in an add-on is no violation."""
    start_part = """
        \"\"\"Startet etwas.\"\"\"


        def main():
            print("finished")
            return 0


        if __name__ == "__main__":
            raise SystemExit(main())
        """
    _addon(tmp_path, {"vbkb/cli/s.py": start_part, "vbkb/addons/questions/daemon.py": start_part})
    violations = check(tmp_path)
    for kind in ("start_part_foreign", "main_call", "print"):
        assert _from(violations, kind) == [], kind


def test_finds_core_import_in_a_standard_only_module(tmp_path):
    """S15: a module that must run without the core binds only the standard library."""
    _addon(
        tmp_path,
        {
            "vbkb/domain/kinds.py": '"""Datentypen."""\n',
            "vbkb/rules/channel_help.py": """
                \"\"\"Hilft dem Kanal ohne den Kern.\"\"\"

                import json

                import requests

                from vbkb.domain import kinds


                def neighbor():
                    from . import kinds as t

                    return (json, requests, kinds, t)
                """,
        },
    )
    hit = _from(check(tmp_path, only_standard=frozenset({"rules.channel_help"})), "only_standard")
    assert len(hit) == 3


def test_release_and_lists_name_real_modules(tmp_path):
    """S16: every entry of the release and of the standard-library list is a real module."""
    _addon(tmp_path, {"vbkb/tasks/ai_call.py": '"""Startet die KI."""\n'})
    violations = check(
        tmp_path,
        release={"addons.questions.answer": frozenset({"tasks.ai_call", "tasks.gives_it_not"})},
        only_standard=frozenset({"rules.gives_it_not"}),
        gate_methods={"answer": "addons.questions.channel"},
    )
    texts = [v.text for v in _from(violations, "list_entry_unecht")]
    assert len(texts) == 4
    assert not any("tasks.ai_call" in t for t in texts)


def test_addons_of_extra_folders_are_checked_like_own_ones(tmp_path):
    """An add-on from an extra folder (`VBKB_ADDON_PATHS`) is read as `vbkb.addons.<name>`: the
    release may name it, its modules go through the same checks, and the core may not name it."""
    root = _addon(tmp_path / "code", {"vbkb/tasks/ai_call.py": '"""Startet die KI."""\n'})
    extra = tmp_path / "extra"
    (extra / "extra_demo").mkdir(parents=True)
    (extra / "extra_demo" / "__init__.py").write_text('"""Probe add-on."""\n', encoding="utf-8")
    (extra / "extra_demo" / "bare.py").write_text("X = 1\n", encoding="utf-8")
    (root / "vbkb" / "tasks" / "names.py").write_text(
        '"""Nennt ein Paket."""\n\nWHERE = "addons/extra_demo"\n', encoding="utf-8"
    )
    lists = {
        "release": {"addons.extra_demo": frozenset({"tasks.ai_call"})},
        "only_standard": frozenset(),
        "gate_methods": {},
    }

    without = check(root, **lists)
    violations = check(root, **lists, extra=(extra,))

    assert "Freigabe nennt `addons.extra_demo`" in [v.text for v in without]
    assert _from(violations, "list_entry_unecht") == []
    assert _locations(violations, "without_header") == ["vbkb/addons/extra_demo/bare.py"]
    assert _locations(violations, "addon_name") == ["vbkb/tasks/names.py"]


# === Gates ================================================================================


def test_watcher_allows_sqlite3_only_in_ledger(tmp_path):
    """G12: `sqlite3` only in `storage.ledger`; no other database, no SQL outside."""
    _addon(
        tmp_path,
        {
            "vbkb/storage/ledger.py": '"""Hängt Zeilen an."""\n\nimport sqlite3\n\n'
            'ABFRAGE = "SELECT id FROM attempt"\nVERBINDUNG = sqlite3\n',
            "vbkb/storage/manifest.py": '"""Liest Karten."""\n\nimport sqlite3\n',
            "vbkb/rules/rule.py": '"""Entscheidet."""\n\nfrom sqlite3 import connect\n',
            "vbkb/storage/text_cache.py": '"""Merkt Text."""\n\nimport shelve\n',
            "vbkb/tasks/walk.py": '"""Arbeitet."""\n\nABFRAGE = "SELECT id FROM attempt"\n',
        },
    )
    assert _locations(check(tmp_path), "datenbank") == [
        "vbkb/rules/rule.py",
        "vbkb/storage/manifest.py",
        "vbkb/storage/text_cache.py",
        "vbkb/tasks/walk.py",
    ]


def test_watcher_blocks_condition_in_ledger_too(tmp_path):
    """G12: in `ledger` too `condition` is forbidden, as an import and as `condition.sqlite`."""
    _addon(
        tmp_path,
        {
            "vbkb/storage/ledger.py": '"""Hängt Zeilen an."""\n\nimport condition\n\n'
            "# früher lag hier condition.sqlite\n",
        },
    )
    assert _locations(check(tmp_path), "condition") == ["vbkb/storage/ledger.py"] * 2


def test_watcher_blocks_condition_in_package_form(tmp_path):
    """G12: `from <p> import condition`, `from <p>.condition import x`, `import <p>.condition`."""
    _addon(
        tmp_path,
        {
            "vbkb/storage/condition.py": '"""Wäre ein Zustandsspeicher."""\n',
            "vbkb/storage/ledger.py": '"""Hängt Zeilen an."""\n\nfrom vbkb.storage import '
            "condition\n",
            "vbkb/storage/manifest.py": '"""Liest Karten."""\n\nfrom vbkb.storage.condition import '
            "x\n",
            "vbkb/tasks/walk.py": '"""Arbeitet."""\n\nimport vbkb.storage.condition\n',
        },
    )
    assert _locations(check(tmp_path), "condition") == [
        "vbkb/storage/ledger.py",
        "vbkb/storage/manifest.py",
        "vbkb/tasks/walk.py",
    ]


def test_finds_claude_outside_ai_call(tmp_path):
    """Gate: `claude` is started only by `tasks.ai_call`, not even by an add-on."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/ai_call.py": '"""Startet die KI."""\n\nCOMMAND = ["claude", "-p"]\n',
            "vbkb/tasks/different.py": '"""Arbeitet."""\n\nCOMMAND = ["claude", "-p"]\n',
            "vbkb/addons/questions/answer.py": '"""Holt Antworten."""\n\nPROGRAM = "claude.exe"\n',
            "vbkb/tasks/text.py": '"""claude wird hier nur erwähnt."""\n',
        },
    )
    assert _locations(check(tmp_path), "claude") == [
        "vbkb/addons/questions/answer.py",
        "vbkb/tasks/different.py",
    ]


def test_reader_and_ai_call_only_from_the_intended_modules(tmp_path):
    """`reader` only through `read_pipeline`, `ai_call` only through the intended
    modules."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/reader.py": '"""Holt Text."""\n',
            "vbkb/tasks/ai_call.py": '"""Startet die KI."""\n',
            "vbkb/tasks/read_pipeline.py": (
                '"""Liest Dateien."""\n\nfrom vbkb.tasks import reader\n'
            ),
            "vbkb/tasks/deep_scan.py": '"""Liest tief."""\n\nfrom vbkb.tasks import reader\n',
            "vbkb/tasks/ai_session.py": '"""Führt eine KI-Einheit."""\n\n'
            "from vbkb.tasks import ai_call\n",
            "vbkb/tasks/dossier_session.py": '"""Befüllt die Akte."""\n\n'
            "from vbkb.tasks import ai_call\n",
        },
    )
    assert _locations(check(tmp_path), "gate") == [
        "vbkb/tasks/deep_scan.py",
        "vbkb/tasks/dossier_session.py",
    ]


def test_search_finds_ai_imports(tmp_path):
    """G13: `run` and `case_read` load no AI, in both spellings, even late."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/ai_session.py": '"""Führt eine KI-Einheit."""\n',
            "vbkb/tasks/quota.py": (
                '"""Fragt das Kontingent."""\n\n\ndef free():\n    return True\n'
            ),
            "vbkb/rules/reconcile_rule.py": '"""Prüft das Ordnerbild."""\n',
            "vbkb/flows/run.py": """
                \"\"\"Führt einen Lauf.\"\"\"

                from vbkb.tasks import ai_session
                from vbkb.rules import reconcile_rule
                """,
            "vbkb/tasks/case_read.py": """
                \"\"\"Liest einen Vorgang.\"\"\"


                def read():
                    from vbkb.tasks.quota import free

                    return free()
                """,
        },
    )
    violations = check(tmp_path)
    assert _locations(violations, "ai_in_ingest") == [
        "vbkb/flows/run.py",
        "vbkb/tasks/case_read.py",
    ]
    assert _locations(violations, "gate") == ["vbkb/flows/run.py"]


def test_reconcile_takes_no_lock_and_does_not_write_itself(tmp_path):
    """`reconcile` uses neither `locks` nor `files`."""
    _addon(
        tmp_path,
        {
            "vbkb/base/locks.py": '"""Hält Sperren."""\n',
            "vbkb/base/files.py": '"""Liest und schreibt Dateien."""\n',
            "vbkb/flows/reconcile.py": '"""Vergleicht nachts."""\n\n'
            "from vbkb.base import files, locks\n",
        },
    )
    assert _locations(check(tmp_path), "gate") == ["vbkb/flows/reconcile.py"] * 2


def test_finds_ledger_writing_outside_the_writers(tmp_path):
    """Only the intended modules write to the ledger; anybody may read."""
    _addon(
        tmp_path,
        {
            "vbkb/storage/ledger.py": """
                \"\"\"Hängt Zeilen an und liefert sie.\"\"\"


                def anhaengen(connection, line):
                    _einfuegen(connection, line)


                def _einfuegen(connection, line):
                    connection.execute("INSERT INTO attempt VALUES (?)", (line,))


                def lines(connection):
                    return connection.execute("SELECT * FROM attempt").fetchall()
                """,
            "vbkb/tasks/attempt.py": """
                \"\"\"Umklammert eine Einheit.\"\"\"

                from vbkb.storage import ledger


                def beginnen(connection):
                    ledger.anhaengen(connection, "read")
                    return ledger.lines(connection)
                """,
            "vbkb/tasks/circuit_breakers.py": """
                \"\"\"Leitet KI-Störungen ab.\"\"\"

                from vbkb.storage import ledger


                def bremsen(connection):
                    ledger.anhaengen(connection, "bremse")
                    return ledger.lines(connection)
                """,
        },
    )
    hit = _from(check(tmp_path), "ledger_write")
    assert [(v.file, v.text) for v in hit] == [
        ("vbkb/tasks/circuit_breakers.py", "`storage.ledger.anhaengen`")
    ]


def test_file_store_has_no_write_function(tmp_path):
    """`file_store` only opens for reading and has no write function."""
    _addon(
        tmp_path,
        {
            "vbkb/base/files.py": '"""Liest und schreibt Dateien."""\n',
            "vbkb/storage/file_store.py": """
                \"\"\"Listet und öffnet den Datenserver nur lesend.\"\"\"

                import os

                from vbkb.base import files


                def open(path):
                    return open(path, "rb")


                def store(path, text):
                    path.write_text(text)


                def delete(path):
                    os.remove(path)
                """,
        },
    )
    texts = sorted(v.text for v in _from(check(tmp_path), "file_store"))
    assert texts == [
        "`delete`",
        "`storage.file_store` benutzt `base.files`",
        "schreibt: .write_text()",
        "schreibt: os.remove",
    ]


def test_file_store_writes_only_in_store_and_remove(tmp_path):
    """Writing happens only in `store`/`remove` and the private helpers they call — and only
    create exclusively, rename, remove."""
    _addon(
        tmp_path,
        {
            "vbkb/storage/file_store.py": """
                \"\"\"Listet den Datenserver und legt für die Ablage von unterwegs ab.\"\"\"

                import os
                import shutil


                def store(source, target):
                    _kopieren(source, target)
                    os.rename(target, target)
                    shutil.copy(source, target)


                def remove(path, to):
                    with open(to, "xb") as stream:
                        stream.flush()
                    os.unlink(path)


                def _kopieren(source, target):
                    with open(target, mode="xb"):
                        pass


                def _foreign(path):
                    os.unlink(path)


                def open(path):
                    with open(path, "xb"):
                        pass
                    return open(path, "rb")
                """,
        },
    )
    hit = _from(check(tmp_path), "file_store")
    assert sorted((v.line, v.text) for v in hit) == [
        (10, "schreibt: shutil.copy"),
        (25, "schreibt: os.unlink"),
        (29, "schreibt: open(…, 'xb')"),
    ]


def test_store_and_remove_only_for_the_mobile_upload(tmp_path):
    """`store` and `remove` are called only by `addons.mobile_upload.*`; reading stays free."""
    file_store = '''
        """Listet den Datenserver und legt für die Ablage von unterwegs ab."""


        def store(source, target):
            return target


        def remove(path, to):
            return to


        def open(path):
            return path
        '''
    user = '''
        """Nutzt den Datenserver."""

        from vbkb.storage import file_store
        from vbkb.storage.file_store import remove


        def tun(path):
            file_store.open_file(path)
            file_store.store(path, path)
            return remove(path, path)
        '''
    _addon(
        tmp_path,
        {
            "vbkb/storage/file_store.py": file_store,
            "vbkb/addons/mobile_upload/__init__.py": '"""Ablage von unterwegs."""\n',
            "vbkb/addons/mobile_upload/storage.py": user,
            "vbkb/addons/questions/__init__.py": '"""Fragen."""\n',
            "vbkb/addons/questions/send.py": user,
            "vbkb/tasks/engine.py": user,
        },
    )
    hit = _from(check(tmp_path), "file_store")
    assert sorted((v.file, v.text) for v in hit) == [
        ("vbkb/addons/questions/send.py", "`storage.file_store.remove`"),
        ("vbkb/addons/questions/send.py", "`storage.file_store.store`"),
        ("vbkb/tasks/engine.py", "`storage.file_store.remove`"),
        ("vbkb/tasks/engine.py", "`storage.file_store.store`"),
    ]


def test_folder_listing_only_for_the_storage(tmp_path):
    """File store only through the storage: listing folders only for storage, config and add-ons."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/walk.py": """
                \"\"\"Arbeitet.\"\"\"

                import os


                def items(path):
                    return (os.listdir(path), list(path.iterdir()))
                """,
            "vbkb/storage/file_store.py": """
                \"\"\"Listet den Datenserver.\"\"\"

                import os


                def items(path):
                    return list(os.scandir(path))
                """,
        },
    )
    assert _locations(check(tmp_path), "folder_lists") == ["vbkb/tasks/walk.py"] * 2


def test_human_task_does_not_write_the_human_files(tmp_path):
    """Only `human_task` knows the two human files, and it never writes."""
    _addon(
        tmp_path,
        {
            "vbkb/storage/human_task.py": """
                \"\"\"Liest die Notizen der Menschen.\"\"\"

                NOTES = "_Notes.md"


                def template_create(path):
                    open(path, "x").close()


                def write_notes(path, text):
                    path.write_text(text)
                """,
            "vbkb/storage/dossier_parts.py": '"""Schreibt Teile."""\n\nEXTRA = "further.md"\n',
        },
    )
    assert _locations(check(tmp_path), "human_task") == [
        "vbkb/storage/dossier_parts.py",
        "vbkb/storage/human_task.py",
        "vbkb/storage/human_task.py",
    ]


def test_file_names_only_at_the_owner(tmp_path):
    """Only the storage knows file names, and every file has a module there."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/walk.py": '"""Arbeitet."""\n\nNAME = "inventory.md"\n',
            "vbkb/storage/a.py": '"""Ablage a."""\n\nNAME = "state.json"\n',
            "vbkb/storage/b.py": '"""Ablage b."""\n\nNAME = "state.json"\n',
            "vbkb/storage/c.py": '"""Ablage c."""\n\nNAME = "header.json"\n',
            "vbkb/config/load.py": '"""Lädt."""\n\nNAME = "config.json"\n',
            "vbkb/config/write.py": '"""Schreibt."""\n\nNAME = "config.json"\n',
        },
    )
    assert _locations(check(tmp_path), "file_name") == [
        "vbkb/storage/a.py",
        "vbkb/storage/b.py",
        "vbkb/tasks/walk.py",
    ]


def test_rules_and_render_without_input_and_output(tmp_path):
    """Rules and render without file, clock, network and own setting."""
    _addon(
        tmp_path,
        {
            "vbkb/config/settings.py": '"""Gibt Werte heraus."""\n',
            "vbkb/rules/time_rule.py": """
                \"\"\"Entscheidet das Ruhefenster.\"\"\"

                import datetime
                import os

                from vbkb.config import settings


                def jetzt_ruhig():
                    return (datetime.datetime.now(), os.sep, settings, open("x"))
                """,
            "vbkb/render/page.py": """
                \"\"\"Erzeugt eine Seite.\"\"\"


                def page(path):
                    return path.read_text()
                """,
            "vbkb/rules/good.py": """
                \"\"\"Entscheidet rein.\"\"\"

                import datetime


                def quiet(time, limit):
                    return time.hour < limit and isinstance(time, datetime.datetime)
                """,
        },
    )
    assert _locations(check(tmp_path), "a_and_output") == [
        "vbkb/render/page.py",
        "vbkb/rules/time_rule.py",
        "vbkb/rules/time_rule.py",
        "vbkb/rules/time_rule.py",
        "vbkb/rules/time_rule.py",
    ]


def test_domain_without_behaviour(tmp_path):
    """The domain contains only data types and failure classes."""
    _addon(
        tmp_path,
        {
            "vbkb/domain/kinds.py": """
                \"\"\"Datentypen und Fehlerklassen.\"\"\"

                from dataclasses import dataclass


                class RunImpossible(Exception):
                    def __str__(self):
                        return "Lauf unmöglich"


                @dataclass
                class Case:
                    number: str

                    def check(self):
                        return bool(self.number)


                def help():
                    return 1
                """,
        },
    )
    assert _locations(check(tmp_path), "term_behavior") == ["vbkb/domain/kinds.py"] * 2


def test_catching_only_in_the_flows(tmp_path):
    """`RunImpossible` is caught only by `flows`; below the flows nothing broad."""
    attempt = '"""{header}"""\n\n\ndef f():\n    try:\n        return 1\n    except {catch}:\n'
    attempt += "        return 0\n"
    _addon(
        tmp_path,
        {
            "vbkb/storage/a.py": attempt.format(header="Ablage a.", catch="RunImpossible"),
            "vbkb/tasks/b.py": attempt.format(header="Arbeit b.", catch="Exception"),
            "vbkb/tasks/c.py": attempt.format(header="Arbeit c.", catch="(OSError, BaseException)"),
            "vbkb/base/d.py": attempt.format(header="Fundament d.", catch="FileNotFoundError"),
            "vbkb/flows/e.py": attempt.format(header="Ablauf e.", catch="domain.RunImpossible"),
            "vbkb/cli/f.py": attempt.format(header="Befehl f.", catch="RunImpossible"),
        },
    )
    assert _locations(check(tmp_path), "catch") == [
        "vbkb/cli/f.py",
        "vbkb/storage/a.py",
        "vbkb/tasks/b.py",
        "vbkb/tasks/c.py",
    ]


def test_no_converter_and_no_takeover_command(tmp_path):
    """No converters or version branches in the storage, no takeover command."""
    _addon(
        tmp_path,
        {
            "vbkb/storage/manifest.py": """
                \"\"\"Liest Karten.\"\"\"


                def read_old_format():
                    return None


                def read_version():
                    return None
                """,
            "vbkb/cli/list.py": '"""Befehlsliste."""\n\nCOMMANDS = {"adopt": None}\n',
            "vbkb/tasks/walk.py": '"""Arbeitet."""\n\n\ndef convert():\n    return None\n',
        },
    )
    assert _locations(check(tmp_path), "legacy") == [
        "vbkb/cli/list.py",
        "vbkb/storage/manifest.py",
        "vbkb/storage/manifest.py",
    ]


def test_config_without_delete_or_change_function(tmp_path):
    """Config: values change only through `write`; otherwise no delete or change function."""
    _addon(
        tmp_path,
        {
            "vbkb/config/settings.py": '"""Gibt Werte heraus."""\n\n\n'
            "def delete_value(name):\n    return name\n",
            "vbkb/config/write.py": '"""Ändert Werte geprüft."""\n\n\n'
            "def change_value(name):\n    return name\n",
        },
    )
    assert _locations(check(tmp_path), "config_change") == ["vbkb/config/settings.py"]


def test_mailbox_without_write_methods(tmp_path):
    """Add-on `mail`: the mailbox reader does not change the mailbox."""
    _addon(
        tmp_path,
        {
            "vbkb/addons/mail/channel.py": """
                \"\"\"Holt Mails nur lesend.\"\"\"


                class Mailbox:
                    def fetch(self, connection):
                        return connection.fetch("1", "(RFC822)")

                    def delete(self, connection):
                        connection.store("1", "+FLAGS", "\\\\Deleted")
                """,
        },
    )
    assert _locations(check(tmp_path), "mailbox") == ["vbkb/addons/mail/channel.py"] * 2


def test_gate_method_is_not_overridden(tmp_path):
    """Add-on `questions`: no subclass replaces the only way to send."""
    _addon(
        tmp_path,
        {
            "vbkb/addons/questions/channel.py": """
                \"\"\"Kanal-Schnittstelle.\"\"\"


                class Channel:
                    def answer(self, text):
                        return text
                """,
            "vbkb/addons/mail/channel.py": """
                \"\"\"Mail-Kanal.\"\"\"

                from vbkb.addons.questions import channel


                class MailKanal(channel.Channel):
                    def answer(self, text):
                        return text
                """,
        },
    )
    violations = check(tmp_path, gate_methods={"answer": "addons.questions.channel"})
    assert _locations(violations, "gate_method") == ["vbkb/addons/mail/channel.py"]


def test_heavy_library_only_when_needed(tmp_path):
    """Add-on `messenger`: the speech recognition is loaded only when needed."""
    _addon(
        tmp_path,
        {
            "vbkb/addons/messenger/language.py": (
                '"""Erkennt Sprache."""\n\nimport faster_whisper\n'
            ),
            "vbkb/addons/messenger/faul.py": """
                \"\"\"Erkennt Sprache bei Bedarf.\"\"\"

                import importlib


                def model():
                    return importlib.import_module("faster_whisper")
                """,
        },
    )
    assert _locations(check(tmp_path), "severity_library") == ["vbkb/addons/messenger/language.py"]


# === Cleanliness of the base code (G1–G20) =================================================


def test_search_finds_a_forbidden_access(tmp_path):
    """G1: environment variables that are not permitted are found; `UV` and the whole env not."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/walk.py": """
                \"\"\"Arbeitet.\"\"\"

                import os
                import subprocess


                def run(name):
                    location = os.environ["VBKB_ANPASSUNG"]
                    home = os.getenv("HOME")
                    open = os.environ.get(name)
                    uv = os.environ.get("UV")
                    present = "USERNAME" in os.environ
                    subprocess.run(["x"], env=os.environ.copy())
                    return (location, home, open, uv, present, dict(os.environ))
                """,
        },
    )
    texts = sorted(v.text for v in _from(check(tmp_path), "environment"))
    assert texts == [
        "Umgebungsvariable `<offen>`",
        "Umgebungsvariable `HOME`",
        "Umgebungsvariable `VBKB_ANPASSUNG`",
    ]


def test_base_code_names_no_gateway(tmp_path):
    """G2: no "gateway" in the shipped files; the workshop may name it."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/walk.py": '"""Arbeitet."""\n\n# fragt das Gateway\n',
            "tests/test_x.py": '"""Probe."""\n\n# gateway\n',
        },
    )
    violations = check(tmp_path)
    assert _locations(violations, "gateway") == ["vbkb/tasks/walk.py"]


def test_layout_finds_foreign_items_in_the_code_folder(tmp_path):
    """G7: at the top only commands, `pyproject.toml`, `.python-version`, README; empty package
    start; docs fixed."""
    _addon(
        tmp_path,
        {
            "vbkb/__init__.py": '"""Paket."""\n\nX = 1\n',
            "notizen.txt": "x\n",
            "docs/new.md": "x\n",
            "README.md": "x\n",
            "vbkb.cmd": "@echo off\n",
            "vbkb.sh": "#!/bin/sh\n",
            "pyproject.toml": "[project]\n",
            ".python-version": "3.12\n",
        },
    )
    assert _locations(check(tmp_path), "structure") == [
        "docs/new.md",
        "notizen.txt",
        "vbkb/__init__.py",
    ]


def test_docs_name_only_names_from_the_tree():
    """G8: the developer docs name only names from the code, and at least 50."""
    code = _code_read(CODE_FOLDER, ADDON_RELEASE, ONLY_STANDARD, GATE_METHODS)
    names = _tree_names(code)
    assert "cli.main" in names and "vbkb/cli/__init__.py" in names
    notices = _docs_check("`cli.main()` ruft `vbkb.gives_it_not` auf.", names)
    assert notices == [
        "`vbkb.gives_it_not` gibt es nicht im Code",
        "nennt nur 2 Namen (mindestens 50)",
    ]
    assert not (CODE_FOLDER / "docs").exists() or _from(check(CODE_FOLDER), "docs") == []


def test_code_folder_without_company_specifics(tmp_path):
    """G9 and a package list: no company values, no `firmen/`, no second package list."""
    _addon(
        tmp_path,
        {
            "config.json": "{}\n",
            "config_reference.json": "{}\n",
            "vbkb/config/config.mail.json": "{}\n",
            "vbkb/storage/company/x.py": '"""Firmencode."""\n',
            "requirements.txt": "requests\n",
            "vbkb/cli/help.py": '"""Hilft."""\n\n# vorher: pip install requests\n',
        },
    )
    violations = check(tmp_path)
    assert _locations(violations, "company_own") == [
        "config.json",
        "vbkb/config/config.mail.json",
        "vbkb/storage/company",
    ]
    assert _locations(violations, "addon_list") == ["requirements.txt", "vbkb/cli/help.py"]


def test_search_finds_a_fixed_case_type(tmp_path):
    """G10: exactly "Angebot" or "Projekt", also as a docstring; no f-string, no "Projekte"."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/walk.py": """
                \"\"\"Arbeitet.\"\"\"

                TYPE = "Angebot"


                def f(x):
                    \"\"\"Projekt\"\"\"
                    return (f"{x}Projekt", "Projekte")
                """,
        },
    )
    assert _locations(check(tmp_path), "case_type") == ["vbkb/tasks/walk.py"] * 2


def test_watcher_finds_a_smuggled_number_as_key(tmp_path):
    """G14: a new place with the number as substitute key and a second permitted one."""
    two_places = """
        \"\"\"Ordnet Ordner zu.\"\"\"


        def key(entry):
            return entry["dossier_id"] or entry["number"]


        def once_more(entry):
            return entry.get("dossier_id") or entry.number
        """
    _addon(
        tmp_path,
        {
            "vbkb/rules/key_rule.py": two_places,
            "vbkb/tasks/new.py": '"""Arbeitet."""\n\n\ndef f(dossier_id, number):\n'
            "    return dossier_id or number\n",
        },
    )
    hit = _from(check(tmp_path), "number_as_key")
    assert sorted((v.file, v.line) for v in hit) == [
        ("vbkb/rules/key_rule.py", 9),
        ("vbkb/tasks/new.py", 5),
    ]


def test_watcher_finds_the_identifier_from_the_manifest(tmp_path):
    """G15: the manifest knows no folder identifier; nobody reads one from it."""
    _addon(
        tmp_path,
        {
            "vbkb/storage/manifest.py": '"""Liest Karten."""\n\nHEADER = ("dossier_id", '
            '"identifier")\n\n\n'
            "def header(path):\n    return {}\n",
            "vbkb/tasks/dossier_assignment.py": """
                \"\"\"Ordnet Ordner Akten zu.\"\"\"

                from vbkb.storage import manifest


                def assign(path, key):
                    return (manifest.header(path)["identifier"], key.get("identifier"))
                """,
            "vbkb/tasks/foreign.py": """
                \"\"\"Arbeitet.\"\"\"

                from vbkb.storage import manifest


                def f(path, key):
                    return (manifest.header(path), key["identifier"])
                """,
        },
    )
    assert _locations(check(tmp_path), "identifier") == [
        "vbkb/storage/manifest.py",
        "vbkb/tasks/dossier_assignment.py",
        "vbkb/tasks/foreign.py",
    ]


def test_search_finds_an_add_on_by_name(tmp_path):
    """G16: hits in import, string and `.cmd`; "mail" as a document field is permitted."""
    _addon(
        tmp_path,
        {
            "vbkb/addons/questions/administration.py": (
                '"""Bedienseite."""\n\nKANAELE = ("mail",)\n'
            ),
            "vbkb/addons/mail/registry.py": '"""Register des Kanals."""\n',
            "vbkb/config/directory.py": """
                \"\"\"Findet Module.\"\"\"

                NAME = "questions"
                PATH = "vbkb/addons/mail/registry.py"
                FELD = "mail"
                """,
            "vbkb/flows/tick.py": '"""Hält den Takt."""\n\nimport vbkb.addons.questions\n',
            "vbkb_questions.cmd": "@echo off\ncall vbkb.cmd questions\n",
        },
    )
    violations = check(tmp_path)
    assert _locations(violations, "addon_name") == [
        "vbkb/addons/questions/administration.py",
        "vbkb/config/directory.py",
        "vbkb/config/directory.py",
        "vbkb_questions.cmd",
    ]
    assert _locations(violations, "addon_import") == ["vbkb/flows/tick.py"]


def test_search_finds_a_new_print(tmp_path):
    """G18: `print` in a method is found with file and function, outside not."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/walk.py": '"""Arbeitet."""\n\n\nclass Gang:\n    def zeige(self):\n'
            '        print("x")\n',
            "vbkb/addons/questions/daemon.py": '"""Dienst."""\n\n\ndef help():\n    print("x")\n',
            "vbkb/cli/display.py": '"""Zeigt."""\n\n\ndef display():\n    print("x")\n',
            "tests/test_x.py": 'print("x")\n',
        },
    )
    hit = _from(check(tmp_path), "print")
    assert sorted((v.file, v.text) for v in hit) == [
        ("vbkb/addons/questions/daemon.py", "`print` in `help`"),
        ("vbkb/tasks/walk.py", "`print` in `Gang.zeige`"),
    ]


def test_search_finds_chronicle(tmp_path):
    """G19: chronicle in Python, `.cmd` and `.ps1`; not outside `vbkb` and `tests`."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/walk.py": '"""Erzeugt am 2026-12-08."""\n\n# Aufgabe 3: Rest\n'
            'TEXT = "Bauplan"\n',
            "tests/test_x.py": '"""Probe."""\n\n# aus dem Review\n',
            "tests/test_y.py": '"""Probe (Decisions 6b, 8c)."""\n',
            "vbkb/tasks/stop.py": '"""Hält an."""\n\n# see `Entscheidungen-im-Bau.md`\n',
            "vbkb.cmd": "@echo off\nrem Befund 4\n",
            "vbkb_ai.ps1": "# Etappe 2\n",
            "tools/x.py": '"""Werkzeug."""\n\n# Review, decision 3\n',
        },
    )
    assert _locations(check(tmp_path), "chronicle") == [
        "tests/test_x.py",
        "tests/test_y.py",
        "vbkb.cmd",
        "vbkb/tasks/stop.py",
        "vbkb/tasks/walk.py",
        "vbkb/tasks/walk.py",
        "vbkb_ai.ps1",
    ]


def test_search_finds_modules_without_head(tmp_path):
    """G20: a comment instead of a head, a single word and a docstring in the wrong place."""
    _addon(
        tmp_path,
        {
            "vbkb/tasks/__init__.py": "",
            "vbkb/tasks/a.py": "# Arbeitet.\nX = 1\n",
            "vbkb/tasks/b.py": '"""Arbeit"""\n',
            "vbkb/tasks/c.py": 'import json\n\n"""Arbeitet spät."""\nX = json\n',
            "vbkb/tasks/d.py": '"""Arbeitet richtig."""\n',
        },
    )
    assert _locations(check(tmp_path), "without_header") == [
        "vbkb/tasks/a.py",
        "vbkb/tasks/b.py",
        "vbkb/tasks/c.py",
    ]
