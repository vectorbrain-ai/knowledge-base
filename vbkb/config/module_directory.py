"""Module directory: which add-ons are switched on and which AI connector and quota calculator
are chosen, loaded by name and passed on explicitly (extension point).

**Choice in the config:** `features.addons` names the add-ons, `ai.connector` the connector,
`ai.quota` the quota calculator. An add-on is the module `vbkb.addons.<name>`, a connector
`vbkb.addons.ai_<name>` (with `CONNECTOR`), a calculator `vbkb.addons.quota_<name>` (with
`CALCULATOR`); names under `ai_` and `quota_` therefore belong only to connectors and
calculators. What an add-on brings is
found under fixed names in its module, each optional: `ADDON_TYPES` (`domain.AddonType`),
`TABLES` (`domain.AddonTable`), `SETTINGS` (`domain.AddonSettings`),
`daemons(work_dir)` (the `domain.Daemon` for the tick), `check(round, secrets)`
(check messages for the overall check; `secrets` is the location of the secrets file or none)
and `COMMANDS` (command name → pair of function and help text; the function gets the arguments
after the name like a core command and returns the return value), `NEED` (names of the add-ons
it requires), `ATTACHMENTS` (the function that accepts incoming attachments), `SECRETS` (secret
name → key of its purpose in the catalog; read by the admin interface, which sets them
without showing them), `WORDING` (the `Catalog` of its display texts, keys begin with
`<addon>.`; without it none) and `ADMIN_PAGE` (`domain.AdminPage`, the layout of its settings in
the admin interface; its text keys: `config.admin_shape`). Every entry
belongs to the add-on itself (`addon` = its name). A command name is lowercase, with digits
and `-`; it may belong neither to a core command (`CORE_COMMAND`) nor to an add-on already
accepted. At most one add-on accepts attachments; the directory hands out its function.

**Connector and calculator put together:** the connector starts sessions, the calculator
decides whether one may start and keeps the quota. The directory hands the rest of the core
only the composed connector (`compose`): `may_launch`, `display`, `levels`, `refusal` and
`agents` of the calculator, `launch` of the connector followed by `record` of the calculator,
`check` of both.
Without a connector the calculator is not loaded. If there is a connector but the calculator is
empty, not loadable or does not fit, the AI is switched off, with a message.

**Commands of the calculator:** the calculator brings its commands in
`QuotaCalculator.commands` (already as `AddonCommand`, `addon` = its package name
`quota_<name>`). `Directory.commands` lists them before those of the add-ons, so the entry finds
them the same way. The calculator is checked like an add-on against what is already accepted
(keys, tables, command names, catalog): a core command name means "AI switched off" (with a
message), an add-on bringing a name the calculator already has drops out like the second of two
add-ons.

**Dependency:** If an add-on from `NEED` is missing in `features.addons` or is itself not
running, the dependent one does not run either — check message "Paket mail braucht das Paket
fragen, das nicht eingeschaltet ist" (or "…, das nicht läuft"). The order in `features.addons`
does not matter for this: if an add-on drops out, the reconciliation is computed again from
the start without it.

**Passing on, without state:** `read` reads the config of a round together with the keys of the
connector and of all switched-on add-ons and returns the `Directory` with it; the flows pass
add-on types and tables to `ledger.open`, the daemons to `tick`. It is read anew for each
round; there is no registration list in the process.

**Further add-on folders:** `features.addon_paths` lists absolute folders in which add-on
packages are searched besides the shipped ones (`OWN_FOLDER`). Before loading, the directory sets
the search path of `vbkb.addons` to the own folder followed by the valid folders, in the order of
the config and each once; a module keeps its name `vbkb.addons.<name>` wherever it lies. An entry
that is relative (it would depend on the working folder of the process) or names no folder is
not used and becomes a check message (severe fault). A package name from `features.addons`,
`ai.connector` or `ai.quota` that lies in more than one folder of the search path is counted
before importing: exactly this package is not loaded, the check message names every place. A
folder dropped from the setting leaves the search path in the next round, and what was loaded
from it is forgotten, so it no longer runs.

**All connectors for the choice:** `connectors` lists every folder `ai_<name>` in the folders of
the search path and loads each connector only for this question (`vbkb ai-agent`); one that does not
load or does not fit stays in the list with its reason and cannot be chosen.

**Everything in the add-on folders:** `offers` lists every add-on, connector and calculator in
the folders of the search path with what it brings, whether the config switches it on or not, for
the admin interface; one that does not load or does not fit stays in the list with its reason.

**Admin page:** an add-on with settings but without a page gets the simple one
(`admin_shape.fallback`). So does one whose page is wrong (`admin_shape.problems`, in every
language of its catalog), with a line in the log; a wrong page never stops an add-on. Connector and
calculator bring theirs as `admin_page`. All of this happens only in `offers`: reading a round
passes a page on unchecked and says nothing about it.

**An add-on that does not run does not hold up the others:** not loadable, an entry malformed,
the daemon list raises, a key, a table name or a command name does not fit what is already
registered — then exactly this add-on drops out, the reason goes to the log and, as a check
message (severe fault), into the directory, for the overall check. A connector that is not
loadable or brings invalid keys means "AI switched off", likewise with a message; if
`ai.connector` is empty, the AI is off without a message.
"""

import dataclasses
import importlib
import os
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import catalog, clock, files, log
from vbkb.config import admin_shape, load, registry, secret_store, settings

ENABLED = "features.addons"
ADDON_PATHS = "features.addon_paths"
# Environment of a daemon: the valid folders of `features.addon_paths`, separated by `os.pathsep`;
# `vbkb.addons` reads it on import (set by the tick).
PATHS_VARIABLE = "VBKB_ADDON_PATHS"
ADDONS_PACKAGE = "vbkb.addons"
CONNECTOR_PREFIX = "ai_"
QUOTA_PREFIX = "quota_"
NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
# Fixed names in the add-on module and the type every entry must have.
SUPPLY: dict[str, type] = {
    "ADDON_TYPES": domain.AddonType,
    "TABLES": domain.AddonTable,
    "SETTINGS": domain.AddonSettings,
}
DAEMONS = "daemons"
CHECK = "check"
COMMANDS = "COMMANDS"
NEED = "NEED"
ATTACHMENTS = "ATTACHMENTS"
SECRETS = "SECRETS"
WORDING = "WORDING"
ADMIN_PAGE = "ADMIN_PAGE"
COMMAND_NAME = re.compile(r"[a-z][a-z0-9-]*\Z")
# The core commands (table in `vbkb.cli`, which lies above this layer); an add-on
# must not bring any of them.
CORE_COMMAND = frozenset(
    {
        "run",
        "service",
        "ai-run",
        "reconcile",
        "structure",
        "permissions",
        "check",
        "set",
        "value",
        "wake-times",
        "config-reference",
        "test-mail",
        "calibration",
        "docs",
        "ai-agent",
        "admin",
    }
)
# Where the shipped add-ons lie: always first in the search path of `vbkb.addons`.
OWN_FOLDER = Path(__file__).resolve().parent.parent / "addons"
# Where the shipped connectors lie: one folder `ai_<name>` each (listed by `connectors` together
# with those in the further folders of the search path).
CONNECTOR_FOLDER = OWN_FOLDER

Load = Callable[[str], domain.AiConnector | None]
QuotaLoad = Callable[[str], domain.QuotaCalculator | None]
Check = Callable[[Any, Path | None], Sequence[domain.CheckFinding]]

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class AddonCommand:
    """A command `vbkb <name>` that an add-on brings: the function gets the arguments after the
    name and returns the return value. `help` is the short text in the command list: for an
    add-on with a catalog (`wording`) its key `<addon>.cli.<command>.help`, resolved in the
    configured language; without a catalog the fixed text."""

    name: str
    addon: str
    function: Callable[[list[str]], int]
    help: str
    wording: catalog.Catalog | None = None


@_fixed
class Addon:
    """A loaded add-on and what it brings to the extension point. `admin_page` is what stands in
    the module, unchecked; the checked one is in its `Offer`."""

    name: str
    addon_types: tuple[domain.AddonType, ...] = ()
    tables: tuple[domain.AddonTable, ...] = ()
    settings: tuple[domain.AddonSettings, ...] = ()
    daemons: tuple[domain.Daemon, ...] = ()
    check: Check | None = None
    commands: tuple[AddonCommand, ...] = ()
    need: tuple[str, ...] = ()
    attachments: Callable[..., Any] | None = None
    secrets: tuple[tuple[str, str], ...] = ()
    wording: catalog.Catalog | None = None
    admin_page: domain.AdminPage | None = None


@_fixed
class ConnectorOffer:
    """A connector in the choice of `vbkb ai-agent`: its name (the value of `ai.connector`), the
    loaded connector, or none and the reason why it cannot be chosen."""

    name: str
    connector: domain.AiConnector | None = None
    reason: str | None = None


@_fixed
class Offer:
    """What lies in an add-on folder, switched on or not, and what it brings (`offers`).

    `kind` is "addon", "connector" or "calculator"; `name` the value that chooses it in
    `features.addons`, `ai.connector` or `ai.quota`. `reason` says why it cannot be loaded; it
    then brings nothing. `admin_page` is empty only if there are no settings to show. `quota` is
    the calculator a connector recommends (a value of `ai.quota`), empty for none.
    """

    name: str
    kind: str
    settings: tuple[domain.AddonSettings, ...]
    secrets: tuple[tuple[str, str], ...]
    wording: catalog.Catalog | None
    need: tuple[str, ...]
    commands: tuple[AddonCommand, ...]
    admin_page: domain.AdminPage | None
    reason: str = ""
    quota: str = ""


@_fixed
class Directory:
    """The chosen connector, put together with the calculator (empty: AI switched off), the
    chosen quota calculator, the loaded add-ons and the check messages about everything that
    does not run."""

    connector: domain.AiConnector | None = None
    calculator: domain.QuotaCalculator | None = None
    addons: tuple[Addon, ...] = ()
    findings: tuple[domain.CheckFinding, ...] = ()

    def _own(self, field: str) -> tuple:
        """What connector and calculator bring under `field`, in this order."""
        return tuple(
            entry
            for part in (self.connector, self.calculator)
            if part is not None
            for entry in getattr(part, field, ())
        )

    @property
    def addon_types(self) -> tuple[domain.AddonType, ...]:
        return tuple(kind for addon in self.addons for kind in addon.addon_types)

    @property
    def tables(self) -> tuple[domain.AddonTable, ...]:
        """The tables of the connector and the calculator, then those of the add-ons."""
        return (*self._own("tables"), *(table for addon in self.addons for table in addon.tables))

    @property
    def settings(self) -> tuple[domain.AddonSettings, ...]:
        """The keys of the connector and the calculator, then those of the add-ons."""
        return (*self._own("settings"), *(e for addon in self.addons for e in addon.settings))

    @property
    def daemons(self) -> tuple[domain.Daemon, ...]:
        return tuple(daemon for addon in self.addons for daemon in addon.daemons)

    @property
    def commands(self) -> tuple[AddonCommand, ...]:
        """The commands of the chosen calculator, then those of the add-ons in their order — the
        entry looks a name up here (see the docstring of `vbkb.cli`)."""
        own = self.calculator.commands if self.calculator is not None else ()
        return (*own, *(command for addon in self.addons for command in addon.commands))

    @property
    def attachments(self) -> Callable[..., Any] | None:
        """The function of the (single) add-on that accepts incoming attachments, or none."""
        return next((p.attachments for p in self.addons if p.attachments is not None), None)


# --- Reading a round --------------------------------------------------------------------------


def read(
    start: settings.Start,
    *,
    ai_load: Load | None = None,
    quota_load: QuotaLoad | None = None,
) -> tuple[settings.Settings, Directory]:
    """The config of a round with the keys of the chosen connector, calculator and of all
    switched-on add-ons, plus the directory. `ai_load` loads the connector for the name in
    `ai.connector` (default: `connector`), `quota_load` the calculator for the name in
    `ai.quota` (default: `calculator`). The choice is read beforehand silently; warnings of
    the config come only once, from the actual reading. The language of the config is set
    first (`catalog.use`), so the add-ons are checked against the language the round speaks."""
    upfront = load.load(start.config).values
    catalog.use(upfront["language"])
    directory_ = directory(
        upfront[ENABLED],
        upfront["ai.connector"],
        upfront["ai.quota"],
        start.work_dir,
        ai_load=ai_load or connector,
        quota_load=quota_load or calculator,
        addon_paths=upfront[ADDON_PATHS],
    )
    return settings.for_round(start, addons=directory_.settings), directory_


def for_round(
    start: settings.Start,
    *,
    ai_load: Load | None = None,
    quota_load: QuotaLoad | None = None,
) -> settings.Settings:
    """Like `settings.round`, with the keys of the add-ons, the connector and the calculator."""
    return read(start, ai_load=ai_load, quota_load=quota_load)[0]


# --- Directory --------------------------------------------------------------------------------


def directory(
    enabled: Iterable[str],
    ai_name: str,
    quota_name: str,
    work_dir: Path,
    *,
    ai_load: Load | None = None,
    quota_load: QuotaLoad | None = None,
    addon_paths: Sequence[str] | None = None,
) -> Directory:
    """Loads the connector, the calculator (only with a connector) and the switched-on add-ons
    (each only once, in the given order); each is checked against what is already accepted and
    against its dependencies. A connector without a fitting calculator means "AI switched off".
    If an add-on drops out, the reconciliation starts again from the beginning without it — so an
    add-on that needs a later dropped-out one drops out too. `addon_paths` (the value of
    `features.addon_paths`) first sets the search path of `vbkb.addons` and finds package names
    lying in two folders; none leaves the search path as it is."""
    findings: list[domain.CheckFinding] = []
    names = tuple(dict.fromkeys(enabled))
    twins: dict[str, str] = {}
    if addon_paths is not None:
        folders, reasons = addon_folders(addon_paths)
        _search(folders)
        for reason in reasons:
            _log.warning("%s", reason)
            findings.append(_finding(reason))
        chosen = (
            *names,
            *((CONNECTOR_PREFIX + ai_name,) if ai_name else ()),
            *((QUOTA_PREFIX + quota_name,) if quota_name else ()),
        )
        twins = _twins(chosen, (OWN_FOLDER, *folders))
    choose = _twin_or(
        twins,
        CONNECTOR_PREFIX + ai_name,
        findings,
        lambda: _checked_connector(ai_name, ai_load or connector, findings),
    )
    quota = None
    if choose is not None:
        quota = _twin_or(
            twins,
            QUOTA_PREFIX + quota_name,
            findings,
            lambda: _checked_calculator(quota_name, quota_load or calculator, choose, findings),
        )
        if quota is None:
            choose = None
    joined = Directory(
        connector=None if choose is None or quota is None else compose(choose, quota),
        calculator=quota,
    )
    loaded = {
        name: twins[name] if name in twins else _addon(name, Path(work_dir)) for name in names
    }
    outage: set[str] = set()
    while True:
        accept = joined
        for name in names:
            if name in outage:
                continue
            text = _outage(name, loaded[name], names, outage, accept)
            if text is not None:
                _log.warning("%s — not started", text)
                findings.append(_finding(text))
                outage.add(name)
                break
            accept = dataclasses.replace(accept, addons=(*accept.addons, loaded[name]))
        else:
            return dataclasses.replace(accept, findings=tuple(findings))


def addon_folders(paths: Sequence[str]) -> tuple[tuple[Path, ...], tuple[str, ...]]:
    """The valid folders of `features.addon_paths`, resolved, in their order and each once (the
    own folder is never among them), and the reasons for the invalid entries: a relative path or
    one that names no folder."""
    seen = {OWN_FOLDER}
    folders: list[Path] = []
    reasons: list[str] = []
    for entry in paths:
        path = Path(entry)
        if not path.is_absolute():
            reasons.append(_core_text("check.addon_path_relative", path=entry))
            continue
        if not path.is_dir():
            reasons.append(_core_text("check.addon_path_missing", path=entry))
            continue
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            folders.append(resolved)
    return tuple(folders), tuple(reasons)


def addon_docs(folders: Sequence[Path]) -> dict[str, Path]:
    """The `docs` folder of every package in `folders` that has one, by package name. Folders
    that do not exist are skipped silently; with the same name in two folders the first wins
    (the order of `features.addon_paths`). Nothing is loaded, only the file system is looked at."""
    found: dict[str, Path] = {}
    for folder in folders:
        if not os.path.isdir(files.long(folder)):
            continue
        for package in sorted(folder.iterdir()):
            docs_folder = package / "docs"
            if (
                package.name not in found
                and os.path.isfile(files.long(package / "__init__.py"))
                and os.path.isdir(files.long(docs_folder))
            ):
                found[package.name] = docs_folder
    return found


def _search(folders: Sequence[Path]) -> None:
    """Sets the search path of `vbkb.addons` to the own folder and `folders`. What was loaded
    from a folder that leaves the search path is forgotten, so it is not found any more."""
    package = _package()
    path = [str(OWN_FOLDER), *(str(folder) for folder in folders)]
    if list(package.__path__) == path:
        return
    gone = {Path(entry).resolve() for entry in package.__path__} - {OWN_FOLDER, *folders}
    package.__path__ = path
    importlib.invalidate_caches()
    for key, module in list(sys.modules.items()):
        file = getattr(module, "__file__", None)
        if key.startswith(f"{ADDONS_PACKAGE}.") and file is not None:
            place = Path(file).resolve()
            if any(place.is_relative_to(folder) for folder in gone):
                del sys.modules[key]


def extra_folders() -> tuple[Path, ...]:
    """The folders of the search path of `vbkb.addons` besides the own one, in their order."""
    package = _package()
    return tuple(
        folder
        for folder in dict.fromkeys(Path(entry).resolve() for entry in package.__path__)
        if folder != OWN_FOLDER
    )


def _twins(names: Iterable[str], search: Sequence[Path]) -> dict[str, str]:
    """For every package name lying in more than one folder of `search`: the check message
    naming all places."""
    twins = {}
    for name in dict.fromkeys(names):
        if not NAME.match(name):
            continue
        places = [folder / name for folder in search if (folder / name).is_dir()]
        if len(places) > 1:
            twins[name] = _twin_text(name, places)
    return twins


def _twin_text(name: str, places: Sequence[Path]) -> str:
    return _core_text("check.addon_twice", name=name, places=", ".join(map(str, places)))


def _twin_or(
    twins: Mapping[str, str],
    package: str,
    messages: list[domain.CheckFinding],
    load_: Callable[[], Any],
) -> Any:
    """None and the check message if the connector or calculator `package` lies in two folders,
    otherwise what `load_` returns."""
    if package not in twins:
        return load_()
    _log.warning("AI disabled: %s", twins[package])
    messages.append(_finding(twins[package]))
    return None


def _checked_connector(
    name: str, ai_load: Load, messages: list[domain.CheckFinding]
) -> domain.AiConnector | None:
    """The connector for `name`, checked on its own; if it cannot be loaded or does not fit,
    none and a check message in `messages` (empty name: none without a message)."""
    choose = ai_load(name)
    if choose is None:
        if name:
            messages.append(
                _finding(
                    f"AI connector {name} cannot be loaded — the AI is disabled (reason in the log)"
                )
            )
        return None
    reason = _contradiction(choose.settings, choose.tables, Directory(), new_wording=choose.wording)
    if reason is not None:
        _log.warning("AI disabled: connector %s does not fit (%s)", choose.name, reason)
        messages.append(
            _finding(f"AI connector {name} does not fit ({reason}) — the AI is disabled")
        )
        return None
    return choose


def _checked_calculator(
    name: str,
    quota_load: QuotaLoad,
    choose: domain.AiConnector | None,
    messages: list[domain.CheckFinding],
) -> domain.QuotaCalculator | None:
    """The calculator for `name`, checked like an add-on against the connector `choose`; if it is
    empty, cannot be loaded or does not fit, none and a check message in `messages`."""
    quota = quota_load(name)
    if quota is None:
        messages.append(
            _finding(
                _core_text("check.quota_unloadable", name=name)
                if name
                else _core_text("check.quota_missing")
            )
        )
        return None
    reason = _contradiction(
        quota.settings,
        quota.tables,
        Directory(connector=choose),
        new_commands=quota.commands,
        new_wording=quota.wording,
    )
    if reason is not None:
        _log.warning("AI disabled: quota calculator %s does not fit (%s)", quota.name, reason)
        messages.append(_finding(_core_text("check.quota_unfit", name=name, reason=reason)))
        return None
    return quota


def alone(package: str) -> tuple[domain.AiConnector | domain.QuotaCalculator | None, str | None]:
    """A connector (`ai_<name>`) or quota calculator (`quota_<name>`) loaded by its package name
    and checked on its own, without its counterpart — for the config reference and the
    catalogs of all packages. Returns it, or none and the check message."""
    messages: list[domain.CheckFinding] = []
    if package.startswith(QUOTA_PREFIX):
        found = _checked_calculator(package.removeprefix(QUOTA_PREFIX), calculator, None, messages)
    else:
        found = _checked_connector(package.removeprefix(CONNECTOR_PREFIX), connector, messages)
    return found, (messages[0].text if messages else None)


def compose(
    connector_: domain.AiConnector, calculator_: domain.QuotaCalculator
) -> domain.AiConnector:
    """The connector as the rest of the core gets it: `may_launch`, `display`, `levels`, `refusal`
    and `agents` of the calculator; `launch` notes the time, starts the session at the connector and
    then hands the answer to `record` of the calculator — if `record` raises, a warning goes to the
    log and the answer still comes back; `check` brings the messages of both."""

    def launch(settings_: Any, job: domain.AiJob) -> domain.AiAnswer:
        begin = clock.now()
        answer = connector_.launch(settings_, job)
        _, reason = _attempt(lambda: calculator_.record(settings_, job, answer, begin))
        if reason is not None:
            _log.warning(
                "Quota calculator %s could not record the session (%s)", calculator_.name, reason
            )
        return answer

    def check(settings_: Any) -> list[domain.CheckFinding]:
        return [
            *(connector_.check(settings_) if connector_.check is not None else ()),
            *(calculator_.check(settings_) if calculator_.check is not None else ()),
        ]

    return dataclasses.replace(
        connector_,
        may_launch=calculator_.may_launch,
        display=calculator_.display,
        levels=calculator_.levels,
        refusal=calculator_.refusal,
        agents=calculator_.agents,
        launch=launch,
        check=check,
    )


def _outage(
    name: str,
    addon: Addon | str,
    names: Sequence[str],
    outage: set[str],
    accept: Directory,
) -> str | None:
    """The check message saying why this add-on does not run, or none."""
    if isinstance(addon, str):
        return f"Add-on {name} is not running: {addon}"
    for need in addon.need:
        if need not in names:
            return f"Add-on {name} needs the add-on {need}, which is not switched on"
        if need in outage:
            return f"Add-on {name} needs the add-on {need}, which is not running"
    reason = _contradiction(
        addon.settings,
        addon.tables,
        accept,
        addon.addon_types,
        addon.commands,
        addon.attachments,
        new_wording=addon.wording,
    )
    return None if reason is None else f"Add-on {name} is not running: {reason}"


def _finding(text: str) -> domain.CheckFinding:
    return domain.CheckFinding(text=text, severity=domain.Severity.FAULT)


def _core_text(key: str, **values: Any) -> str:
    """A check text in the set language, from the core catalog read by its package name
    (`catalog.CORE`, as `self_check` does), since the config does not import the render layer."""
    return catalog.Catalog.of_package(catalog.CORE).text(key, **values)


def _contradiction(
    new_settings: Iterable[domain.AddonSettings],
    new_tables: Iterable[domain.AddonTable],
    accept: Directory,
    new_addon_types: Iterable[domain.AddonType] = (),
    new_commands: Iterable[AddonCommand] = (),
    new_attachments: Callable[..., Any] | None = None,
    *,
    new_wording: catalog.Catalog | None = None,
) -> str | None:
    """Why the new one does not fit what is already accepted: a catalog without a language file
    for the set language, a key the registry does not accept (also duplicate or without
    explanation, see `registry.explained` with the catalog `new_wording`), a name already taken
    in the ledger, a command that already exists in the core, in the chosen calculator or in an
    accepted add-on, or the
    acceptance of attachments, which an accepted add-on already offers."""
    if new_wording is not None and catalog.language() not in new_wording.per_language:
        return _core_text("check.no_language_file", language=catalog.language())
    try:
        registry.entries((*accept.settings, *new_settings))
        registry.explained(new_settings, new_wording)
    except ValueError as error:
        return str(error)
    allocate = {t.name for t in accept.tables} | {a.name for a in accept.addon_types}
    for new in (*new_addon_types, *new_tables):
        if new.name in allocate:
            return f"Name {new.name!r} is already taken in the ledger"
        allocate.add(new.name)
    commands = {command.name: command.addon for command in accept.commands}
    for command in new_commands:
        if command.name in CORE_COMMAND:
            return f"Command {command.name!r} already belongs to the core"
        if command.name in commands:
            return (
                f"Command {command.name!r} already belongs to the add-on {commands[command.name]}"
            )
    if new_attachments is not None:
        for addon in accept.addons:
            if addon.attachments is not None:
                return f"{ATTACHMENTS}: the add-on {addon.name} already accepts attachments"
    return None


def connectors() -> tuple[ConnectorOffer, ...]:
    """Every connector folder `ai_<name>` in `CONNECTOR_FOLDER` and the further folders of the
    search path, sorted by name, each loaded and checked on its own as for the module directory.
    One that cannot be loaded, offers no connector, does not fit or lies in more than one folder
    has no connector but the reason; nothing crashes."""
    places: dict[str, list[Path]] = {}
    for folder in (CONNECTOR_FOLDER, *extra_folders()):
        if not folder.is_dir():
            continue
        for p in folder.iterdir():
            if p.is_dir() and p.name.startswith(CONNECTOR_PREFIX):
                places.setdefault(p.name, []).append(p)
    return tuple(
        _offer(folder.removeprefix(CONNECTOR_PREFIX))
        if len(places[folder]) == 1
        else ConnectorOffer(
            name=folder.removeprefix(CONNECTOR_PREFIX),
            reason=_twin_text(folder, places[folder]),
        )
        for folder in sorted(places)
    )


def _offer(name: str) -> ConnectorOffer:
    if not NAME.match(name):
        return ConnectorOffer(name=name, reason="not the name of a connector")
    find, reason = _brought(CONNECTOR_PREFIX + name, "CONNECTOR", domain.AiConnector)
    return ConnectorOffer(name=name, connector=find, reason=reason)


def _brought(short: str, field: str, kind: type) -> tuple[Any, str | None]:
    """The connector or calculator under `field` in `vbkb.addons.<short>`, checked on its own, or
    none and the reason."""
    find, reason = _attempt(lambda: getattr(_module(short), field, None))
    if reason is not None:
        return None, reason
    if not isinstance(find, kind):
        return None, f"vbkb.addons.{short} offers no {field}"
    unfit, failed = _attempt(
        lambda: _contradiction(
            find.settings,
            find.tables,
            Directory(),
            new_commands=getattr(find, "commands", ()),
            new_wording=find.wording,
        )
    )
    reason = failed or unfit
    return (find, None) if reason is None else (None, reason)


def offers(work_dir: Path) -> tuple[Offer, ...]:
    """Every package in `OWN_FOLDER` and the further folders of the search path, sorted by its
    folder name, each loaded and checked on its own, whatever the config switches on. One that
    cannot be loaded, does not fit or lies in more than one folder has only the reason; nothing
    crashes. A folder that cannot be listed counts as empty, with a line in the log. Whether two of
    them get along is decided only when both are switched on."""
    search = (OWN_FOLDER, *extra_folders())
    packages = sorted({name for folder in search for name in _packages_in(folder)})
    twins = _twins(packages, search)
    return tuple(_any_offer(package, twins.get(package), Path(work_dir)) for package in packages)


def _packages_in(folder: Path) -> set[str]:
    """The names of the packages in an add-on folder; none if it cannot be listed."""
    try:
        return {place.name for place in folder.iterdir() if (place / "__init__.py").is_file()}
    except OSError as error:
        _log.warning("Add-on folder %s cannot be listed (%s)", folder, log.error_text(error))
        return set()


def _any_offer(package: str, twin: str | None, work_dir: Path) -> Offer:
    """The offer of one package; `twin` is the message if it lies in more than one folder."""
    if package.startswith(CONNECTOR_PREFIX):
        kind, name = "connector", package.removeprefix(CONNECTOR_PREFIX)
    elif package.startswith(QUOTA_PREFIX):
        kind, name = "calculator", package.removeprefix(QUOTA_PREFIX)
    else:
        kind, name = "addon", package
    find, reason = None, twin
    if reason is None and not NAME.match(name):
        reason = f"not an add-on name: {package!r} (lowercase, digits, _)"
    if reason is None:
        try:
            if kind == "connector":
                find, reason = _brought(package, "CONNECTOR", domain.AiConnector)
            elif kind == "calculator":
                find, reason = _brought(package, "CALCULATOR", domain.QuotaCalculator)
            else:
                find, reason = _addon_alone(package, work_dir)
        except SystemExit as end:  # a switched-off package must not end the admin interface
            reason = f"vbkb.addons.{package} cannot be loaded (SystemExit: {end.code})"
    if reason is not None:
        return Offer(
            name=name,
            kind=kind,
            settings=(),
            secrets=(),
            wording=None,
            need=(),
            commands=(),
            admin_page=None,
            reason=reason,
        )
    return Offer(
        name=name,
        kind=kind,
        settings=find.settings,
        secrets=getattr(find, "secrets", ()),
        wording=find.wording,
        need=getattr(find, "need", ()),
        commands=getattr(find, "commands", ()),
        admin_page=_admin_page(package, find.admin_page, find.settings, find.wording),
        quota=getattr(find, "quota", ""),
    )


def _addon_alone(name: str, work_dir: Path) -> tuple[Addon | None, str | None]:
    """The add-on checked on its own, without what it needs, or none and the reason."""
    addon, reason = _attempt(lambda: _addon(name, work_dir))
    if reason is None and isinstance(addon, str):
        reason = addon
    if reason is None:
        unfit, failed = _attempt(
            lambda: _contradiction(
                addon.settings,
                addon.tables,
                Directory(),
                addon.addon_types,
                addon.commands,
                new_wording=addon.wording,
            )
        )
        reason = failed or unfit
    return (addon, None) if reason is None else (None, reason)


# --- Loading by name --------------------------------------------------------------------------


def connector(name: str) -> domain.AiConnector | None:
    """The AI connector named by `ai.connector`, loaded as `vbkb.addons.ai_<name>` (there as
    `CONNECTOR`), for explicit passing on. Empty or not loadable means "AI switched off": no
    connector, the reason goes to the log, nothing crashes."""
    if not name:
        _log.info("AI disabled: ai.connector is empty")
        return None
    if not NAME.match(name):
        _log.warning("AI disabled: ai.connector “%s” is not the name of a connector", name)
        return None
    short = CONNECTOR_PREFIX + name
    find, reason = _attempt(lambda: getattr(_module(short), "CONNECTOR", None))
    if reason is not None:
        _log.warning("AI disabled: connector vbkb.addons.%s cannot be loaded (%s)", short, reason)
        return None
    if not isinstance(find, domain.AiConnector):
        _log.warning("AI disabled: vbkb.addons.%s offers no connector as CONNECTOR", short)
        return None
    return find


def calculator(name: str) -> domain.QuotaCalculator | None:
    """The quota calculator named by `ai.quota`, loaded as `vbkb.addons.quota_<name>` (there as
    `CALCULATOR`), like `connector`. Empty or not loadable: none, the reason goes to the log,
    nothing crashes (the module directory then switches the AI off)."""
    if not name:
        _log.info("AI disabled: ai.quota is empty")
        return None
    if not NAME.match(name):
        _log.warning("AI disabled: ai.quota “%s” is not the name of a quota calculator", name)
        return None
    short = QUOTA_PREFIX + name
    find, reason = _attempt(lambda: getattr(_module(short), "CALCULATOR", None))
    if reason is not None:
        _log.warning(
            "AI disabled: quota calculator vbkb.addons.%s cannot be loaded (%s)", short, reason
        )
        return None
    if not isinstance(find, domain.QuotaCalculator):
        _log.warning("AI disabled: vbkb.addons.%s offers no quota calculator as CALCULATOR", short)
        return None
    return find


def _addon(name: str, work_dir: Path) -> Addon | str:
    """The add-on `vbkb.addons.<name>` with everything it brings, or the reason why it does not
    run."""
    if not NAME.match(name) or name.startswith((CONNECTOR_PREFIX, QUOTA_PREFIX)):
        return (
            f"not an add-on name: {name!r} (lowercase, digits, _; not {CONNECTOR_PREFIX}… or "
            f"{QUOTA_PREFIX}…, those are AI connectors and quota calculators)"
        )
    raw, reason = _attempt(lambda: _supply(_module(name)))
    if reason is not None:
        return f"vbkb.addons.{name} cannot be loaded ({reason})"
    values: dict[str, tuple] = {}
    for field, kind in SUPPLY.items():
        values[field] = _entries(raw[field])
        reason = _malformed(field, values[field], kind, name)
        if reason is not None:
            return reason
    items = raw[DAEMONS]
    daemons: tuple = ()
    if items is not None:
        if not callable(items):
            return f"{DAEMONS} is not a function"
        was_read, reason = _attempt(lambda: _entries(items(work_dir)))
        if reason is not None:
            return f"daemons could not be determined ({reason})"
        reason = _malformed(DAEMONS, was_read, domain.Daemon, name)
        if reason is not None:
            return reason
        daemons = was_read
    check = raw[CHECK]
    if check is not None and not callable(check):
        return f"{CHECK} is not a function"
    wording = raw[WORDING]
    if wording is not None and not isinstance(wording, catalog.Catalog):
        return f"{WORDING} is not a catalog"
    commands = _commands(raw[COMMANDS], name, wording)
    if isinstance(commands, str):
        return commands
    need = _entries(raw[NEED])
    if need is None or not all(
        isinstance(n, str) and NAME.match(n) and not n.startswith((CONNECTOR_PREFIX, QUOTA_PREFIX))
        for n in need
    ):
        return f"{NEED} is not a list of add-on names: {raw[NEED]!r}"
    attachments = raw[ATTACHMENTS]
    if attachments is not None and not callable(attachments):
        return f"{ATTACHMENTS} is not a function"
    secrets = _secrets(raw[SECRETS], wording)
    if isinstance(secrets, str):
        return secrets
    return Addon(
        name=name,
        addon_types=values["ADDON_TYPES"],
        tables=values["TABLES"],
        settings=values["SETTINGS"],
        daemons=daemons,
        check=check,
        commands=commands,
        need=need,
        attachments=attachments,
        secrets=secrets,
        wording=wording,
        admin_page=raw[ADMIN_PAGE],
    )


def _supply(module: Any) -> dict[str, Any]:
    """The fixed names of the add-on module; a missing one is empty."""
    raw = {field: getattr(module, field, ()) for field in SUPPLY}
    raw[DAEMONS] = getattr(module, DAEMONS, None)
    raw[CHECK] = getattr(module, CHECK, None)
    raw[COMMANDS] = getattr(module, COMMANDS, {})
    raw[NEED] = getattr(module, NEED, ())
    raw[ATTACHMENTS] = getattr(module, ATTACHMENTS, None)
    raw[SECRETS] = getattr(module, SECRETS, {})
    raw[WORDING] = getattr(module, WORDING, None)
    raw[ADMIN_PAGE] = getattr(module, ADMIN_PAGE, None)
    return raw


def _admin_page(
    package: str,
    page: Any,
    own: tuple[domain.AddonSettings, ...],
    wording: catalog.Catalog | None,
) -> domain.AdminPage | None:
    """The page that `package` brings for its settings `own`. Without one, or with a wrong one
    (a line in the log with the first problem), the simple page; none if there are no settings
    to show."""
    if page is not None:
        wrong, failed = _attempt(lambda: _page_problems(page, own, wording))
        if not failed and not wrong:
            return page
        first, others = (failed, 0) if failed else (wrong[0], len(wrong) - 1)
        _log.warning(
            "vbkb.addons.%s: %s is wrong, a simple page is shown instead (%s%s)",
            package,
            ADMIN_PAGE,
            first,
            f"; {others} more" if others else "",
        )
    if not own:
        return None
    return _attempt(lambda: admin_shape.fallback(package, own))[0]


def _page_problems(
    page: Any, own: tuple[domain.AddonSettings, ...], wording: catalog.Catalog | None
) -> list[str]:
    """What is wrong with the page, for each language of the catalog; a badly built page may
    raise."""
    if not isinstance(page, domain.AdminPage):
        return [f"{type(page).__name__} instead of AdminPage"]
    if wording is None:
        return list(admin_shape.problems([page], own, {}))
    return [
        f"{language}: {problem}"
        for language, texts in wording.per_language.items()
        for problem in admin_shape.problems([page], own, texts)
    ]


def _secrets(raw: Any, wording: catalog.Catalog | None) -> tuple[tuple[str, str], ...] | str:
    """The secrets from `SECRETS` (name → key of its purpose in the catalog), or the reason why
    they are malformed. A name is written like in the secrets file; the key must be present in
    every language of the catalog, so without a catalog there are no secrets."""
    if not isinstance(raw, Mapping):
        return f"{SECRETS} is not a mapping of secret name to text key"
    pairs = []
    for name, key in raw.items():
        if not isinstance(name, str) or not secret_store.NAME.fullmatch(name):
            return f"{SECRETS}: not a secret name: {name!r} (capital letters, digits, _)"
        if not isinstance(key, str) or wording is None:
            return f"{SECRETS}: {name} needs a text key in {WORDING}"
        missing = [lang for lang in wording.per_language if key not in wording.keys(lang)]
        if missing:
            return f"{SECRETS}: {name}: key {key!r} missing in {WORDING} ({', '.join(missing)})"
        pairs.append((name, key))
    return tuple(pairs)


def _commands(
    raw: Any, name: str, wording: catalog.Catalog | None
) -> tuple[AddonCommand, ...] | str:
    """The commands from `COMMANDS` (name → pair of function and short text), or the reason why
    they are malformed. If the add-on brings a catalog, the short text is its key; it must be
    present in every language the catalog brings (that the set one is among them is checked when
    the add-on is accepted)."""
    if not isinstance(raw, Mapping):
        return f"{COMMANDS} is not a mapping of name to function and help text"
    commands = []
    for command_name, entry in raw.items():
        if not isinstance(command_name, str) or not COMMAND_NAME.match(command_name):
            return f"{COMMANDS}: not a command name: {command_name!r} (lowercase, digits, -)"
        pair = _entries(entry)
        if (
            pair is None
            or len(pair) != 2
            or not callable(pair[0])
            or not isinstance(pair[1], str)
            or not pair[1].strip()
        ):
            return f"{COMMANDS}: {command_name} needs a pair of function and help text"
        if wording is not None:
            missing = [lang for lang in wording.per_language if pair[1] not in wording.keys(lang)]
            if missing:
                return (
                    f"{COMMANDS}: {command_name}: help key {pair[1]!r} missing in {WORDING} "
                    f"({', '.join(missing)})"
                )
        commands.append(
            AddonCommand(
                name=command_name, addon=name, function=pair[0], help=pair[1], wording=wording
            )
        )
    return tuple(commands)


def _entries(value: Any) -> tuple | None:
    """A list or a tuple as a tuple; anything else (also a text) is not a list."""
    return tuple(value) if isinstance(value, (list, tuple)) else None


def _malformed(field: str, entries: tuple | None, kind: type, name: str) -> str | None:
    if entries is None:
        return f"{field} is not a list"
    for entry in entries:
        if not isinstance(entry, kind):
            return f"{field} contains {entry!r}, not a {kind.__name__}"
        owner = getattr(entry, "addon", name)  # Keys carry their add-on in the section
        if owner != name:
            return f"{field} contains an entry of the add-on {owner!r}"
    return None


def _module(short: str) -> Any:
    """The module `vbkb.addons.<short>` — with `_package` the only place where the core loads
    from there."""
    return importlib.import_module(f"vbkb.addons.{short}")


def _package() -> Any:
    """The package `vbkb.addons` itself, whose search path the directory sets."""
    return importlib.import_module("vbkb.addons")


def _attempt(tasks: Callable[[], Any]) -> tuple[Any, str | None]:
    """Run foreign code of an add-on, connector or calculator (load, read, daemon list, record):
    the result, or on an error none and "<error type>: <text>". Base exceptions pass through."""
    try:
        return tasks(), None
    except Exception as error:
        return None, f"{type(error).__name__}: {log.error_text(error)}"
