"""Layer 9 — entry `vbkb <command> [arguments]`: choose command, output, return value.

Uses layers 1–8. Started via `vbkb.cmd` → `python -m vbkb.cli`. Every entry of the command
table names its target, the preamble arguments and a help text. Every command reads the config
together with the keys of the chosen AI connector and of the switched-on add-ons (module
directory).

A name the table does not know is passed on by the entry to the switched-on add-ons (`COMMANDS`
at the extension point): which those are is told by the config from `--config` or from the
usual location; the function of the add-on gets the arguments unchanged. `vbkb` without a
command names the commands of the switched-on add-ons under a heading of their own; if the
config at the usual location is not readable, only those of the core.

Commands with a flow of their own (`run`, `service`, `ai-run`, `reconcile`, `structure`,
`permissions`) get "impossible" as a result from there. The others call tasks and the config
directly; if their work is impossible (config missing or broken, a location not reachable),
`_attempt` catches that at one place and turns it into output and return value.
"""

import argparse
import contextlib
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple, TypeVar

from vbkb import domain
from vbkb.base import log
from vbkb.cli import settings_change
from vbkb.cli.admin import logic, server
from vbkb.config import config_reference, load, locations, module_directory, settings, write
from vbkb.flows import ai_round, permissions, reconcile, run, service, structure_check
from vbkb.render import refill_text, wording
from vbkb.rules import refill_order, time_rule
from vbkb.storage import ledger, manifest
from vbkb.tasks import alert, calibration, docs, overall_check, start_check


class Command(NamedTuple):
    """A command of the core. `help` is the key of its short text in the command list (catalog,
    configured language); the help of the command itself is in English in the code."""

    target: Callable[[list[str]], int]
    preamble: tuple[str, ...]
    help: str


HELP_SWITCH = ("--help", "-h")
SEVERITY = {
    domain.Severity.HINT: "cli.severity.hint",
    domain.Severity.WARNING: "cli.severity.warning",
    domain.Severity.FAULT: "cli.severity.fault",
}
# The weekdays in the output of `vbkb wake-times` (index as in `time_rule.wake_times`). The setup
# scripts read them: always English, never from the language file.
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
HELP_HELP = "show this help"
CONFIG_HELP = (
    "the config at this place instead of the one in the configuration folder next to the program"
)

_T = TypeVar("_T")


# --- Common -------------------------------------------------------------------------------


def _start_part() -> None:
    """Before anything else: output into the log file if the starter names one, then the log."""
    log.from_environment()
    log.setup()


def _arguments(prog: str, description: str) -> argparse.ArgumentParser:
    """Arguments of a command; `--help` also as `-h`, also behind other arguments.
    The help does not read the config and so does not know the language: English in the code."""
    reader = argparse.ArgumentParser(prog=prog, description=description, add_help=False)
    reader.add_argument(*HELP_SWITCH, action="help", help=HELP_HELP)
    return reader


def _execute(reader: argparse.ArgumentParser, arguments: list[str]) -> argparse.Namespace | int:
    """Evaluates the arguments; on help (0) or argument error (2) the return value."""
    try:
        return reader.parse_args(arguments)
    except SystemExit as end:
        return end.code if isinstance(end.code, int) else 2


def _argument_error(reader: argparse.ArgumentParser, text: str) -> int:
    """An argument error that `argparse` does not recognize itself: return value 2 and wording as
    there — English, because it occurs before the config is read."""
    print(f"{reader.format_usage()}{reader.prog}: error: {text}", file=sys.stderr)
    return 2


def _config_argument(reader: argparse.ArgumentParser) -> None:
    reader.add_argument("--config", metavar="FILE", help=CONFIG_HELP)


def _config(values: argparse.Namespace) -> tuple[Path, bool]:
    """The location of the config and whether it was named explicitly; incidentally sets its
    language for the output of the command (not readable: the language stays)."""
    if values.config is not None:
        config, explicit = Path(values.config).absolute(), True
    else:
        config, explicit = locations.config_default(), False
    _use_language(config)
    return config, explicit


def _notice(config: Path, explicit: bool, impossible: bool, notice: str) -> str:
    """If the config is missing at the usual location, the way back; else the flow's message."""
    if impossible and not explicit and not config.is_file():
        return rel_path_back(config)
    return notice


def _attempt(tasks: Callable[[], _T]) -> tuple[_T | None, str | None]:
    """The work of a command without a flow of its own: its result, or — if impossible — no
    result and the sentence for it. The only place in the entry that catches `RunImpossible`;
    everything else passes out unchanged."""
    try:
        return tasks(), None
    except domain.RunImpossible as error:
        return None, run.impossible_text(error)


def _directory(config: Path) -> module_directory.Directory:
    """The switched-on add-ons, the chosen connector and calculator according to the config."""
    upfront = load.load(config).values
    return module_directory.directory(
        upfront[module_directory.ENABLED],
        upfront["ai.connector"],
        upfront["ai.quota"],
        Path(upfront["machine.work_dir"]),
        ai_load=ai_connector,
        addon_paths=upfront[module_directory.ADDON_PATHS],
    )


def _loaded(config: Path) -> tuple[load.Loaded, module_directory.Directory]:
    """The config with the keys of the chosen connector and of the switched-on add-ons, without
    forming the locations — for commands that only need values."""
    directory = _directory(config)
    return load.load(config, addons=directory.settings), directory


def _display(value: Any) -> str:
    """A value of the config in one line: text as it is, everything else as JSON."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=_json_raw)


def _json_raw(value: Any) -> Any:
    """Immutable defaults for JSON: mappings as object, everything else as list."""
    if isinstance(value, Mapping):
        return dict(value)
    return list(value)


def _check(config: Path, explicit: bool) -> int:
    """The overall check of the config, as `vbkb check` shows it: the all-clear (0) or one line per
    message with its severity and the count at the end (1); impossible is also 1."""
    notices, impossible = _attempt(lambda: overall_check.check(config, ai_load=ai_connector))
    if impossible is not None:
        print(_notice(config, explicit, True, impossible))
        return 1
    if not notices:
        print(wording.text("cli.check.ok", config=config))
        return 0
    for notice in notices:
        print(f"{wording.text(SEVERITY[notice.severity])}: {notice.text}")
    print(wording.text("cli.check.count", count=len(notices), config=config))
    return 1


def run_from_hand(arguments: list[str]) -> int:
    """`vbkb run --case <no> | --sweep | --poll`: ingest by hand; 0 means read or run through,
    1 not read, occupied or impossible, 2 argument error."""
    _start_part()
    reader = _arguments("vbkb run", "Ingest by hand on the scan computer.")
    what = reader.add_mutually_exclusive_group(required=True)
    what.add_argument(
        "--case",
        metavar="NO",
        help="read exactly this case: number, folder name or dossier ID; always, even if unchanged",
    )
    what.add_argument(
        "--sweep",
        action="store_true",
        help="all cases: read what changed, clean up what is excluded, folder index",
    )
    what.add_argument("--poll", action="store_true", help="read new, changed and active cases")
    reader.add_argument(
        "--all",
        dest="all",
        action="store_true",
        help="only with --sweep: read every case, also unchanged ones",
    )
    reader.add_argument(
        "--one",
        action="store_true",
        help="only with --sweep or --poll: read only the next pending case",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    if values.all and not values.sweep:
        return _argument_error(reader, "--all only works with --sweep")
    if values.one and values.case is not None:
        return _argument_error(reader, "--one only works with --sweep or --poll")
    config, explicit = _config(values)
    if values.case is None:
        return _sweep_or_poll(values, config, explicit)
    result = run.case(config, values.case)
    impossible = result.outcome is run.Outcome.IMPOSSIBLE
    print(_notice(config, explicit, impossible, result.notice))
    if result.error:
        print(result.error, end="")
    return 0 if result.outcome is run.Outcome.WAS_READ else 1


def _sweep_or_poll(values: argparse.Namespace, config: Path, explicit: bool) -> int:
    if values.sweep:
        result = run.sweep(config, all_=values.all, one=values.one)
    else:
        result = run.poll(config, one=values.one)
    impossible = result.outcome is run.Outcome.IMPOSSIBLE
    print(_notice(config, explicit, impossible, result.notice))
    for line in (*result.failed, *result.overlooked):
        print(f"  {line}")
    if result.error:
        print(result.error, end="")
    return 0 if result.outcome is run.Outcome.FINISHED else 1


# --- vbkb service --------------------------------------------------------------------------


def service_launch(arguments: list[str]) -> int:
    """`vbkb service`: round after round until the process ends. 0 means: ran or is already running
    (this start then ends harmlessly); 1: the start was impossible."""
    _start_part()
    reader = _arguments(
        "vbkb service",
        "Service of the scan computer: requests, ingest and heartbeat, round after round, until "
        "the process ends. It is started from outside (setup).",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    config, explicit = _config(values)
    result = service.launch(config, load=ai_connector)
    impossible = result.outcome is service.Outcome.IMPOSSIBLE
    print(_notice(config, explicit, impossible, result.notice))
    return 1 if impossible else 0


# --- vbkb ai-run ---------------------------------------------------------------------------


def ai_run(arguments: list[str]) -> int:
    """`vbkb ai-run [--once | --quota-report | --ai-reenable]`: the AI process, one round, the
    report without a round, or the switched-off AI on again. 0 means: ran, is already running
    (this start then ends harmlessly) or output; 1: the config is missing; 2: argument error."""
    _start_part()
    reader = _arguments(
        "vbkb ai-run",
        "AI process of the scan computer: the AI work on the dossiers, round after round, until "
        "the process ends. It is started from outside (setup).",
    )
    what = reader.add_mutually_exclusive_group()
    what.add_argument("--once", action="store_true", help="exactly one round, then stop")
    what.add_argument(
        "--quota-report",
        action="store_true",
        help="show the AI usage with forecast, without a round; changes nothing",
    )
    what.add_argument(
        "--ai-reenable",
        action="store_true",
        help="switch the AI back on after it was switched off (three dossiers failed in a row)",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    config, explicit = _config(values)
    if values.quota_report or values.ai_reenable:
        output = (
            ai_round.quota_report(config, load=ai_connector)
            if values.quota_report
            else ai_round.ai_reenable(config)
        )
        print(_notice(config, explicit, not output.possible, output.text))
        return 0 if output.possible else 1
    result = ai_round.launch(config, load=ai_connector, once=values.once)
    impossible = result.outcome is ai_round.Outcome.IMPOSSIBLE
    print(_notice(config, explicit, impossible, result.notice))
    return 1 if impossible else 0


# --- vbkb reconcile ------------------------------------------------------------------------


def reconcile_launch(arguments: list[str]) -> int:
    """`vbkb reconcile`: the nightly reconcile, full every night, together with `vbkb check`. 0
    means: report written (even if something could not be checked; that is in the report);
    1: impossible or failed; 2: argument error."""
    _start_part()
    reader = _arguments(
        "vbkb reconcile",
        "Nightly reconcile: server folders against dossiers and everything `vbkb check` reports; "
        "writes the report and the file for the start page, changes nothing else. It is started "
        "from outside (setup).",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    config, explicit = _config(values)
    result = reconcile.running(config, load=ai_connector)
    impossible = result.outcome is reconcile.Outcome.IMPOSSIBLE
    print(_notice(config, explicit, impossible, result.notice))
    return 0 if result.outcome is reconcile.Outcome.FINISHED else 1


# --- vbkb structure ------------------------------------------------------------------------


def structure_launch(arguments: list[str]) -> int:
    """`vbkb structure [--report FILE | --when-due]`: the structure test before the first reading
    in, or by its interval. 0 means: the test ran, whatever it found, or is not due; 1:
    impossible, with `--when-due` also a volume out of reach or a full report that could not be
    written; 2: argument error."""
    # Not `_start_part`: the output names folders and must never go into a log file.
    log.setup()
    reader = _arguments(
        "vbkb structure",
        "Structure test, before the first reading in or after a change to the filing: tells from "
        "the names of folders and files what would be missing or be read wrongly. Reads only "
        "names, changes nothing on the file server and writes only the full report.",
    )
    reader.add_argument(
        "--report",
        metavar="FILE",
        help="write the full report (JSON) to this new file instead of the folder `structure` in "
        "the work folder",
    )
    reader.add_argument(
        "--when-due",
        action="store_true",
        help="only if the check is switched on in the config and its interval has passed since "
        "the newest report in the work folder; prints one line without names from the data "
        "sources; for the daily task",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    if values.when_due and values.report is not None:
        # A report elsewhere does not count for the due date: the test would run every day.
        return _argument_error(reader, "--when-due does not go together with --report")
    config, explicit = _config(values)
    report = Path(values.report).absolute() if values.report is not None else None
    result = structure_check.running(config, report, when_due=values.when_due)
    impossible = result.outcome is structure_check.Outcome.IMPOSSIBLE
    _print_names(_notice(config, explicit, impossible, result.notice))
    return 1 if impossible else 0


# --- vbkb permissions ----------------------------------------------------------------------


def permissions_launch(arguments: list[str]) -> int:
    """`vbkb permissions [--when-due] [--config FILE …]`: the permissions check over the areas of
    these configs. 0 means: the check ran, whatever it found, or is not due; 1: impossible, with
    `--when-due` also a volume out of reach or a report that could not be stored; 2: argument
    error."""
    # Not `_start_part`: the output names folders and accounts and must never go into a log file.
    log.setup()
    reader = _arguments(
        "vbkb permissions",
        "Permissions check: whether the scan user gets everywhere, whether every folder is read "
        "into the right memory, and whether a memory is open only to those who may open the "
        "original. Changes nothing and writes only its report into the log folder of the first "
        "config.",
    )
    reader.add_argument(
        "--when-due",
        action="store_true",
        help="only if the check is switched on in one of the configs and its interval has passed "
        "since the newest report; prints one line without names from the areas; for the daily task",
    )
    reader.add_argument(
        "--config",
        metavar="FILE",
        action="append",
        help=f"{CONFIG_HELP}; repeat it for every area, all of them are compared",
    )
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    explicit = values.config is not None
    configs = [Path(file).absolute() for file in values.config or (locations.config_default(),)]
    # The first line of the output is the number of violations: log lines go to the error output.
    with contextlib.redirect_stdout(sys.stderr):
        result = permissions.running(configs, when_due=values.when_due, ai_load=ai_connector)
    impossible = result.outcome is permissions.Outcome.IMPOSSIBLE
    _print_names(_notice(configs[0], explicit, impossible, result.notice))
    return 1 if impossible else 0


def _print_names(text: str) -> None:
    """Prints text with names of any kind: what the character set of the output does not know
    (cp1252 has no arrow) becomes `?` instead of an error."""
    charset = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(text.encode(charset, "replace").decode(charset))


# --- vbkb check ----------------------------------------------------------------------------


def config_check(arguments: list[str]) -> int:
    """`vbkb check [FILE]`: everything the overall check reports about this computer. 0 means in
    order; 1: messages, or the config is missing or not readable; 2: argument error."""
    _start_part()
    reader = _arguments(
        "vbkb check",
        "Checks the config with its add-ons and AI connector, programs, places and exclusions on "
        "this computer; changes nothing.",
    )
    reader.add_argument(
        "config",
        nargs="?",
        metavar="FILE",
        help="this config instead of the one in the configuration folder next to the program",
    )
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    config, explicit = _config(values)
    return _check(config, explicit)


# --- vbkb set ------------------------------------------------------------------------------


def value_set(arguments: list[str]) -> int:
    """`vbkb set <key> <value> --reason "…"`: sets a value of the config of this computer, then
    the check as `vbkb check`; after a change to the wake plan, the sentence that the setup has to
    run again; after a change to the structure of the dossier, what it means for the finished
    dossiers. 0/1 as there; 2: nothing written (key unknown, value wrong, reason
    missing, file broken) or argument error.

    `--preview` instead of `--reason` says the same beforehand: nothing written, no check, 0."""
    _start_part()
    reader = _arguments(
        "vbkb set",
        "Sets a value of the config: checked against the registry first, nothing invalid is ever "
        "written; backup .bak, a line with the reason in the change log, then the check like "
        "`vbkb check`.",
    )
    reader.add_argument("key", metavar="KEY", help="as in the config reference")
    source = reader.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "value",
        metavar="VALUE",
        nargs="?",
        help='read as JSON (5, true, ["a","b"]), otherwise as text',
    )
    source.add_argument(
        "--value-file",
        metavar="FILE",
        help="the value from this UTF-8 file instead of VALUE, read the same way; for lists and "
        "objects, so no shell changes quotes, < or >",
    )
    reader.add_argument("--reason", help="who wanted it and why (required except with --preview)")
    reader.add_argument(
        "--preview",
        action="store_true",
        help="write nothing, only say what the change means for the finished dossiers: what the "
        "AI writes anew, what works without AI, what stays",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    if values.reason is None and not values.preview:
        return _argument_error(reader, "the following arguments are required: --reason")
    config, explicit = _config(values)
    text = values.value
    if values.value_file is not None:
        try:
            text = Path(values.value_file).read_text(encoding="utf-8-sig").rstrip("\r\n")
        except (OSError, UnicodeDecodeError) as error:
            reason = wording.text(
                "cli.set.value_file_unreadable", file=values.value_file, error=error
            )
            print(wording.text("cli.set.nothing_written", reason=reason), file=sys.stderr)
            return 2
    value = _value_from_command_line(text)
    try:
        change, impossible = _attempt(
            lambda: _set(config, values.key, value, values.reason, preview=values.preview)
        )
    except (KeyError, ValueError) as error:
        reason = error.args[0] if error.args else type(error).__name__
        print(wording.text("cli.set.nothing_written", reason=reason), file=sys.stderr)
        return 2
    if change is None:
        text = _notice(config, explicit, True, impossible or "")
        print(wording.text("cli.set.nothing_written", reason=text), file=sys.stderr)
        return 2
    key, shown = values.key, _display(value)
    if not change.new:
        print(wording.text("cli.set.unchanged", setting=key, value=shown))
    elif values.preview:
        print(wording.text("cli.set.preview", setting=key, value=shown))
    else:
        print(wording.text("cli.set.done", setting=key, value=shown))
        if key in time_rule.WAKE_KEYS:
            print(wording.text("cli.set.setup_again"))
    if change.consequences is not None:
        _consequences(change, change.consequences, preview=values.preview)
    if values.preview:
        for error in change.consequences.error if change.consequences is not None else ():
            print(f"- {error}")
        return 0
    return _check(config, explicit)


def _consequences(
    change: settings_change.Change, consequences: refill_order.Consequences, *, preview: bool
) -> None:
    """What a change means for the finished dossiers, and how to order the refill of what stays.
    The value for that only after the change: that of a preview would bring other marks along, and
    its orders would be new ones."""
    for group in refill_text.groups(consequences):
        print(group.title)
        for line in group.lines:
            print(f"- {line}")
    if consequences.orders:
        print(wording.text("cli.set.orders", parts=", ".join(consequences.orders)))
    staying = refill_text.staying(consequences)
    if staying and preview:
        print(wording.text("cli.set.refill_later"))
    elif staying:
        value = refill_order.entered(change.refill, staying, settings_change.mark())
        print(wording.text("cli.set.refill_how", value=_display(value)))
    for note in refill_text.notes(consequences):
        print(note)


def _value_from_command_line(text: str) -> Any:
    """Read as JSON (number, switch, list, object, text in `"`), otherwise the text itself."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _set(
    config: Path, key: str, value: Any, reason: str | None, *, preview: bool
) -> settings_change.Change:
    """Sets the value, checked against the registry together with the keys of the add-ons that the
    config already switches on; if the file is still missing, there are none. With `preview`
    nothing is written, and it needs no reason."""
    addons = _loaded(config)[1].settings if config.is_file() else ()
    return settings_change.set_values(
        config,
        {key: value},
        "preview" if preview else reason or "",
        addons=addons,
        test=preview,
    )


# --- vbkb value ----------------------------------------------------------------------------


def value_display(arguments: list[str]) -> int:
    """`vbkb value <key>`: exactly one line with the value. 0 means output; 1: the config is missing
    or not readable; 2: unknown key or argument error."""
    _start_part()
    reader = _arguments(
        "vbkb value",
        "Shows a value of the config, exactly one line: text as it is, otherwise JSON.",
    )
    reader.add_argument("key", metavar="KEY", help="as in the config reference")
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    # The standard output carries only the value (the start files read it), the log of the
    # reading goes to the error output.
    with contextlib.redirect_stdout(sys.stderr):
        config, explicit = _config(values)
        loaded, impossible = _attempt(lambda: _loaded(config)[0])
    if loaded is None:
        print(_notice(config, explicit, True, impossible or ""), file=sys.stderr)
        return 1
    if values.key not in loaded.values:
        print(wording.text("cli.value.not_in_registry", setting=values.key), file=sys.stderr)
        return 2
    print(_display(loaded.values[values.key]))
    return 0


# --- vbkb wake-times -----------------------------------------------------------------------


def wake_times_display(arguments: list[str]) -> int:
    """`vbkb wake-times`: the wake plan for the setup, one line per weekday with wake times:
    `Mon 04:00 08:00 …`. No wake plan (continuous operation, never wake): nothing, and the reason
    as the last line of the error output. 0 means calculated, also without a wake plan; 1: the
    config is missing or not readable; 2: argument error."""
    _start_part()
    reader = _arguments(
        "vbkb wake-times",
        "Shows when the computer is to be woken in energy saving mode, for the setup: one line per "
        "weekday with wake times, for example `Mon 04:00 08:00`. Without wake times the standard "
        "output stays empty and the reason is on the error output.",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    # As with `vbkb value`: the standard output carries only the result.
    with contextlib.redirect_stdout(sys.stderr):
        config, explicit = _config(values)
        loaded, impossible = _attempt(lambda: _loaded(config)[0])
    if loaded is None:
        print(_notice(config, explicit, True, impossible or ""), file=sys.stderr)
        return 1
    value = loaded.values.__getitem__
    if not time_rule.energy_saving(time_rule.quiet_rest(value)):
        print(wording.text("cli.wake_times.continuous"), file=sys.stderr)
        return 0
    week = time_rule.wake_times(time_rule.wake_from(value))
    if not any(week):
        print(wording.text("cli.wake_times.never"), file=sys.stderr)
        return 0
    for day, hours in zip(WEEKDAYS, week, strict=True):
        if hours:
            print(day, *(f"{hour:02d}:00" for hour in hours))
    return 0


# --- vbkb config-reference -----------------------------------------------------------------


def config_reference_create(arguments: list[str]) -> int:
    """`vbkb config-reference [TARGET]`: regenerates the config reference of the core and those of
    all existing add-ons, and the overview page `configuration.md`, in the language of the config
    — which add-ons it switches on does not matter. Without TARGET to the shipped locations, the
    core one for every system; with TARGET everything into this folder, the core one only for the
    own system.
    0 means written; 1: not writable (for instance the folder is missing) or an add-on does not
    load; 2: argument error."""
    _start_part()
    reader = _arguments(
        "vbkb config-reference",
        "Creates the config reference again: every key with default and explanation, from the "
        "registry — one for the core and one for every add-on in the program, whatever the "
        "config switches on. Only needed after a change to the program.",
    )
    reader.add_argument(
        "target",
        nargs="?",
        metavar="TARGET",
        help="all into this folder (add-ons as config_reference.<add-on>.json) instead of the "
        "shipped places in the program",
    )
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    # Only after the arguments: the help reads no config. Only the language comes from the
    # config at the usual location; without a readable one it stays.
    _use_language(_config_from(arguments))
    folder = Path(values.target).absolute() if values.target is not None else None
    if folder is None:
        cores = [
            (config_reference.place(system=s), config_reference.core(wording.CORE, system=s))
            for s in config_reference.SYSTEMS
        ]
        shipped, outages = config_reference.shipped_addons(wording.CORE)
        own = list(shipped.items())
        overview = config_reference.OVERVIEW
    else:
        cores = [(config_reference.place(folder=folder), config_reference.core(wording.CORE))]
        slips, outages = config_reference.addons(wording.CORE)
        own = [(config_reference.place(name, folder), text) for name, text in slips.items()]
        overview = folder / config_reference.OVERVIEW_NAME
    # The overview page from the same slips; its messages are those of the add-ons above.
    own.append((overview, config_reference.overview(wording.CORE)[0]))
    for location, text in (*cores, *own):
        try:
            config_reference.store(location, text)
        except OSError as error:
            reason = log.error_text(error)
            print(
                wording.text(
                    "cli.config_reference.not_written", folder=location.parent, reason=reason
                ),
                file=sys.stderr,
            )
            return 1
        print(wording.text("cli.config_reference.written", location=location))
    for outage in outages:
        print(wording.text("cli.config_reference.not_loaded", reason=outage), file=sys.stderr)
    return 1 if outages else 0


# --- vbkb test-mail ------------------------------------------------------------------------


def test_mail_send(arguments: list[str]) -> int:
    """`vbkb test-mail`: the test mail of the alert, even if it is off. 0 means sent; 1: not sent
    or the config is missing; 2: argument error."""
    _start_part()
    reader = _arguments(
        "vbkb test-mail",
        "Sends the test mail of the alert to all recipients, even if the alert is switched off: "
        "whether sending works and when which fault is reported.",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    config, explicit = _config(values)
    round_, impossible = _attempt(
        lambda: module_directory.for_round(settings.start(config), ai_load=ai_connector)
    )
    if round_ is None:
        print(_notice(config, explicit, True, impossible or ""))
        return 1
    try:
        alert.test_mail(round_)
    except domain.Environment as error:
        print(wording.text("cli.test_mail.not_sent", reason=log.error_text(error)))
        return 1
    recipient = ", ".join(round_.value(f"{alert.SECTION}.recipient"))
    print(wording.text("cli.test_mail.sent", recipient=recipient))
    return 0


# --- vbkb docs -----------------------------------------------------------------------------


def docs_store(arguments: list[str]) -> int:
    """`vbkb docs`: puts the docs of the program, and those of the hung-in modules found in the
    valid folders of `features.addon_paths`, into the fixed folder in the memory and replaces it
    completely. 0 means stored; 1: impossible (config, memory or docs missing); 2: argument
    error."""
    _start_part()
    reader = _arguments(
        "vbkb docs",
        "Puts the docs of the program into the fixed folder at the root of the memory; an "
        "existing one is replaced completely. Called by setup and add-on update.",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    config, explicit = _config(values)
    target, impossible = _attempt(
        lambda: docs.store(
            settings.start(config).memory,
            mount_folders=module_directory.addon_folders(
                load.load(config).values[module_directory.ADDON_PATHS]
            )[0],
        )
    )
    if target is None:
        print(_notice(config, explicit, True, impossible or ""))
        return 1
    print(wording.text("cli.docs.stored", target=target))
    return 0


# --- vbkb calibration ----------------------------------------------------------------------


def calibration_launch(arguments: list[str]) -> int:
    """`vbkb calibration --case <no> [--dry]`: the AI suggests terms for the term lists; the valid
    ones go into the config under `supplement.read.<list>`. 0 means ran; 1: case unknown or not
    read, AI off or failed, impossible; 2: argument error."""
    _start_part()
    reader = _arguments(
        "vbkb calibration",
        "Calibration: the AI looks at the sorting result of a read case and suggests terms that "
        "are missing from the term lists. The program adds them, never the AI.",
    )
    reader.add_argument(
        "--case", required=True, metavar="NO", help="number, folder name or dossier ID"
    )
    reader.add_argument("--dry", action="store_true", help="only show the suggestions")
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    config, explicit = _config(values)
    return_value, impossible = _attempt(lambda: _calibration(config, values.case, dry=values.dry))
    if return_value is None:
        print(_notice(config, explicit, True, impossible or ""))
        return 1
    return return_value


def _calibration(config: Path, search: str, *, dry: bool) -> int:
    start = settings.start(config)
    round_, directory = module_directory.read(start, ai_load=ai_connector)
    dossier_id, folder_name, why_not = _read_result_case(round_, search)
    if dossier_id is None:
        print(why_not)
        return 1
    if directory.connector is None:
        print(wording.text("cli.calibration.ai_off"))
        return 1
    result = calibration.execute(
        round_,
        ledger.open_ledger(start.log_folder, tables=directory.tables),
        directory.connector,
        dossier_id=dossier_id,
        run=run.run_identifier(calibration.TASK_TYPE),
        names=lambda _: folder_name,
    )
    if result.error is not None:
        print(wording.text("cli.calibration.failed", error=result.error))
        return 1
    duplicate = wording.text("calibration.duplicate")
    for proposal in result.valid:
        print(wording.text("cli.calibration.valid", items=proposal.items, term=proposal.term))
    for proposal in result.duplicates:
        print(
            wording.text(
                "cli.calibration.reject", items=proposal.items, term=proposal.term, reason=duplicate
            )
        )
    for reject in result.reject:
        print(
            wording.text(
                "cli.calibration.reject", items=reject.items, term=reject.term, reason=reject.reason
            )
        )
    if dry:
        print(wording.text("cli.calibration.dry"))
        return 0
    new: dict[str, list[str]] = {}
    for proposal in result.valid:
        new.setdefault(calibration.READ + proposal.items, []).append(proposal.term)
    add: dict[str, list[str]] = {}
    if new:
        add = write.term_add(config, new, result.trigger, addons=directory.settings)
    count = sum(len(items) for items in add.values())
    place = f"{load.SUPPLEMENT}{calibration.READ}…"
    print(wording.text("cli.calibration.added", count=count, place=place))
    return 0


def _read_result_case(round_: settings.Settings, search: str) -> tuple[str | None, str, str]:
    """Dossier ID and folder name of the case for `search`, searched as with `vbkb run --case`,
    only if it is read (its manifest is there); otherwise no dossier ID and the sentence why not."""
    location = locations.compose(round_)
    start_check.require(location)
    hit = run.find(round_, location, search)
    if not hit:
        return None, "", wording.text("request.gives_it_not", number=search)
    if len(hit) > 1:
        names = ", ".join(candidate.case.folder_name for candidate in hit)
        return None, "", wording.text("cli.calibration.several_folders", search=search, names=names)
    case = hit[0].case
    for dossier_id, entry in manifest.stock(location.work_dir).items():
        if entry.header.type == case.type and entry.header.folder_name == case.folder_name:
            return dossier_id, case.folder_name, ""
    return None, "", wording.text("calibration.without_manifest")


# --- vbkb ai-agent -------------------------------------------------------------------------

AGENT_REASON = "vbkb ai-agent"
AGENT_LABEL = "agent_label"


def ai_agent(
    arguments: list[str],
    *,
    ask: Callable[[str], str] = input,
    console: Callable[[], bool] | None = None,
    say: Callable[[str], Any] = print,
) -> int:
    """`vbkb ai-agent [--show] [--config FILE]`: which AI agent fills the dossiers.

    Lists the shipped connectors (`module_directory.connectors`; one that does not load stands
    there with its reason and cannot be chosen) and asks for one, the set `ai.connector` as the
    suggestion: Enter keeps it, a wrong input asks again (name or number of the list). On a
    change `ai.connector` and — if the chosen one recommends a calculator — `ai.quota` are
    written through `write.set_values` (reason "vbkb ai-agent"). Then the own questions of the
    chosen connector, also without a change. `--show`, or no console on stdin: the list and
    the set agent only. 0 done (or the return value of the connector's questions), 1 nothing
    written, 2 argument error. Input, console check and output are parameters for tests."""
    _start_part()
    reader = _arguments(
        "vbkb ai-agent",
        "Choose the AI agent that fills the dossiers; then its own setup questions.",
    )
    reader.add_argument(
        "--show", action="store_true", help="only show the agents and the one set, ask nothing"
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    config, _ = _config(values)
    loaded, impossible = _attempt(lambda: _loaded(config))
    if loaded is None:
        say(wording.text("cli.ai_agent.nothing_written", reason=impossible or ""))
        return 1
    current = loaded[0].values
    set_name = current["ai.connector"]
    offers = module_directory.connectors()
    say(wording.text("cli.ai_agent.list"))
    for number, offer in enumerate(offers, start=1):
        if offer.connector is None:
            say(
                wording.text(
                    "cli.ai_agent.unavailable", number=number, name=offer.name, reason=offer.reason
                )
            )
        else:
            say(
                wording.text(
                    "cli.ai_agent.entry", number=number, name=offer.name, label=agent_label(offer)
                )
            )
    if values.show or not (console or _console)():
        say(wording.text("cli.ai_agent.current", name=set_name))
        return 0
    choice = _agent_choice(offers, set_name, ask, say)
    changed = {}
    if choice is not None and choice.name != set_name:
        changed["ai.connector"] = choice.name
        if choice.connector is not None and choice.connector.quota:
            changed["ai.quota"] = choice.connector.quota
    if changed:
        try:
            _, impossible = _attempt(
                lambda: write.set_values(config, changed, AGENT_REASON, addons=loaded[1].settings)
            )
        except (KeyError, ValueError) as error:
            impossible = error.args[0] if error.args else type(error).__name__
        if impossible is not None:
            say(wording.text("cli.ai_agent.nothing_written", reason=impossible))
            return 1
        shown = ", ".join(f"{key} = {value}" for key, value in changed.items())
        say(wording.text("cli.ai_agent.written", values=shown))
    else:
        say(wording.text("cli.ai_agent.unchanged"))
    if choice is None or choice.connector is None or choice.connector.questions is None:
        return 0
    return choice.connector.questions(config, domain.Console(ask=ask, say=say))


def agent_label(offer: module_directory.ConnectorOffer) -> str:
    """The label of a connector in the choice: `<add-on>.agent_label` from its catalog in the set
    language, otherwise its name."""
    found = offer.connector
    key = f"{module_directory.CONNECTOR_PREFIX}{offer.name}.{AGENT_LABEL}"
    if found is None or found.wording is None:
        return offer.name
    label = _attempt_text(lambda: found.wording.text(key))
    return label if label is not None else offer.name


def _attempt_text(text: Callable[[], str]) -> str | None:
    try:
        return text()
    except KeyError:
        return None


def _console() -> bool:
    """Whether stdin is a console (`sys.stdin.isatty`, looked up at the call)."""
    return sys.stdin is not None and sys.stdin.isatty()


def _agent_choice(
    offers: Sequence[module_directory.ConnectorOffer],
    set_name: str,
    ask: Callable[[str], str],
    say: Callable[[str], Any],
) -> module_directory.ConnectorOffer | None:
    """The chosen connector; Enter (or the end of the input) keeps the set one — as it is, also
    if it is not in the list (then none). A name or number that cannot be chosen asks again."""
    choosable = [offer for offer in offers if offer.connector is not None]
    by_number = {str(number): offer for number, offer in enumerate(offers, start=1)}
    prompt = f"{wording.text('cli.ai_agent.ask')} [{set_name}]: "
    while True:
        try:
            text = ask(prompt).strip()
        except EOFError:
            text = ""
        if not text:
            return next((offer for offer in choosable if offer.name == set_name), None)
        offer = by_number.get(text) or next((o for o in offers if o.name == text), None)
        if offer is not None and offer.connector is not None:
            return offer
        names = ", ".join(offer.name for offer in choosable)
        say(wording.text("cli.ai_agent.invalid", names=names))


# --- vbkb admin ----------------------------------------------------------------------------


def admin_launch(arguments: list[str]) -> int:
    """`vbkb admin [--no-browser] [--port N]`: the admin interface in the browser, until it is
    closed. 0 after closing; 1 if there is no config; 2 on an argument error or if the port cannot
    be used. With an unusable config it starts too: the page shows the reason, and the language and
    the time without use are those that can still be read."""
    _start_part()
    reader = _arguments(
        "vbkb admin",
        "Admin interface in the browser, reachable only on this computer: overview, settings, "
        "passwords. Not a service: it runs until the button on the page, Ctrl+C here or the time "
        f"without use ({server.IDLE}). From another computer: start it with --no-browser "
        "--port 8765 and forward the port over SSH (ssh -L 8765:127.0.0.1:8765 ...).",
    )
    reader.add_argument(
        "--no-browser", action="store_true", help="do not open a browser, only show the address"
    )
    reader.add_argument(
        "--port",
        type=int,
        metavar="N",
        default=0,
        help="listen on this port (default: a free one); for forwarding over SSH",
    )
    _config_argument(reader)
    values = _execute(reader, arguments)
    if isinstance(values, int):
        return values
    config, explicit = _config(values)
    _, impossible = _attempt(lambda: module_directory.read(settings.start(config)))
    if impossible is not None:
        if not config.is_file():
            print(_notice(config, explicit, True, impossible))
            return 1
        wording.use(logic.readable(config, "language"))
        print(impossible, flush=True)
    minutes = logic.readable(config, server.IDLE)
    try:
        page = server.Server(config, values.port, idle_min=minutes)
    except (OSError, OverflowError) as error:
        return _argument_error(
            reader, f"port {values.port} cannot be used: {log.error_text(error)}"
        )
    print(wording.text("cli.admin.running", address=page.address), flush=True)
    print(wording.text("cli.admin.end_hint", minutes=minutes), flush=True)
    server.run(page, browser=not values.no_browser)
    return 0


# --- Load AI connector --------------------------------------------------------------------


def ai_connector(name: str) -> domain.AiConnector | None:
    """The AI connector that `ai.connector` names; loaded by the module directory
    (`module_directory.connector`), the entry only passes it on. Empty or not loadable means
    "AI switched off"."""
    return module_directory.connector(name)


# --- Way back if the config is missing ----------------------------------------------------


def rel_path_back(config: Path) -> str:
    """The case "config is missing" at the usual location, plus the way back: rename a renamed
    configuration folder back, otherwise fetch the shipped state back via the setup route. Which
    tool takes the setup route, the program does not know."""
    configuration = config.parent.parent
    call = wording.text("cli.config_missing.call", configuration=configuration)
    if configuration.is_dir():
        return wording.text(
            "cli.config_missing.folder_there",
            config=config,
            configuration=configuration,
            inside=config.relative_to(configuration),
            call=call,
        )
    return wording.text(
        "cli.config_missing.folder_missing",
        config=config,
        configuration=configuration,
        work_dir=configuration.parent,
        name=locations.CONFIGURATION,
        call=call,
    )


# --- Command table ------------------------------------------------------------------------

COMMANDS: dict[str, Command] = {
    "run": Command(target=run_from_hand, preamble=(), help="cli.run.help"),
    "service": Command(target=service_launch, preamble=(), help="cli.service.help"),
    "ai-run": Command(target=ai_run, preamble=(), help="cli.ai_run.help"),
    "reconcile": Command(target=reconcile_launch, preamble=(), help="cli.reconcile.help"),
    "structure": Command(target=structure_launch, preamble=(), help="cli.structure.help"),
    "permissions": Command(target=permissions_launch, preamble=(), help="cli.permissions.help"),
    "check": Command(target=config_check, preamble=(), help="cli.check.help"),
    "set": Command(target=value_set, preamble=(), help="cli.set.help"),
    "value": Command(target=value_display, preamble=(), help="cli.value.help"),
    "wake-times": Command(target=wake_times_display, preamble=(), help="cli.wake_times.help"),
    "config-reference": Command(
        target=config_reference_create, preamble=(), help="cli.config_reference.help"
    ),
    "test-mail": Command(target=test_mail_send, preamble=(), help="cli.test_mail.help"),
    "calibration": Command(target=calibration_launch, preamble=(), help="cli.calibration.help"),
    "docs": Command(target=docs_store, preamble=(), help="cli.docs.help"),
    "ai-agent": Command(target=ai_agent, preamble=(), help="cli.ai_agent.help"),
    "admin": Command(target=admin_launch, preamble=(), help="cli.admin.help"),
}


CONFIG_SWITCH = "--config"


def _list(entries: Sequence[tuple[str, str]]) -> list[str]:
    width = max((len(name) for name, _ in entries), default=0)
    return [f"  {name.ljust(width)}  {help_}" for name, help_ in entries]


def command_list(addons: Sequence[module_directory.AddonCommand] = ()) -> str:
    """The commands of the core, below them under a heading of their own those of the switched-on
    add-ons — in the configured language."""
    lines = [wording.text("cli.list.header")]
    lines += _list([(name, wording.text(command.help)) for name, command in COMMANDS.items()])
    if addons:
        lines += ["", wording.text("cli.list.addons"), *_list([(b.name, _help(b)) for b in addons])]
    return "\n".join(lines)


def _help(command: module_directory.AddonCommand) -> str:
    """The short text of an add-on command: from the catalog of the add-on in the configured
    language, without a catalog the fixed text."""
    return command.wording.text(command.help) if command.wording is not None else command.help


def _config_from(arguments: Sequence[str]) -> Path:
    """The config that a command of an add-on names (`--config FILE` or `--config=FILE`),
    otherwise the one at the usual location — only to find the add-ons."""
    for place, argument in enumerate(arguments):
        if argument == CONFIG_SWITCH and place + 1 < len(arguments):
            return Path(arguments[place + 1]).absolute()
        if argument.startswith(f"{CONFIG_SWITCH}="):
            return Path(argument.partition("=")[2]).absolute()
    return locations.config_default()


def _addon_commands(config: Path) -> tuple[tuple[module_directory.AddonCommand, ...], str | None]:
    """The commands of the switched-on add-ons according to the config, or none and the reason why
    the config is not readable."""
    directory, impossible = _attempt(lambda: _directory(config))
    return (directory.commands if directory is not None else ()), impossible


def _use_language(config: Path) -> None:
    """Sets the language of the config; if it is not readable, the language stays."""
    loaded = _attempt(lambda: load.load(config))[0]
    if loaded is not None:
        wording.use(loaded.values["language"])


def main(argv: Sequence[str]) -> int:
    # The commands of the core set the language themselves (`_config` after evaluating the
    # arguments, `settings.start`, `config-reference`); their help does not read the config and
    # stays English. The command list and the commands of the add-ons set it here.
    if not argv or argv[0] in HELP_SWITCH:
        # The standard output carries only the list, the log of the reading goes to the error
        # output.
        with contextlib.redirect_stdout(sys.stderr):
            _use_language(locations.config_default())
            addons = _addon_commands(locations.config_default())[0]
        print(command_list(addons))
        return 0
    name, *remainder = argv
    command = COMMANDS.get(name)
    if command is not None:
        return command.target([*command.preamble, *remainder])
    _start_part()
    _use_language(_config_from(remainder))
    addons, impossible = _addon_commands(_config_from(remainder))
    for addon_command in addons:
        if addon_command.name == name:
            return addon_command.function(list(remainder))
    print(wording.text("cli.unknown_command", name=name), file=sys.stderr)
    if impossible is not None:
        print(wording.text("cli.addon_commands_unknown", reason=impossible), file=sys.stderr)
    return 2
