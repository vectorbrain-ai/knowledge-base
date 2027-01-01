"""Overall check: everything that `vbkb check` (and the reconcile at night) reports about this
machine.

`check` loads the config together with the keys of the chosen AI connector and of the enabled
add-ons and returns check messages (`terms.CheckFinding`) in a fixed order:

1. self-check of the config (contradictions, required values, unknown keys);
2. alert on: its required values and its password in the secrets file (never the value);
3. configured programs that do not exist on this machine, and missing languages of the text
   recognition;
4. paths of the locations that are not complete; otherwise the start check (memory, work and
   log folder, ledger, volumes) and entries in `exclude` that match no folder
   — entries of an unreachable volume do not count; volumes lying in one another; volumes with
   the same name;
5. add-ons and connector that do not run (module directory, each add-on on its own);
6. the check of the AI connector (`check`), whose messages are queued like its own;
   if it fails, that is one message, the other checks remain;
7. the check of every enabled add-on (`check` at the extension point, with the round and
   the location of the secrets file), in the order of the add-ons, queued the same way; if it
   fails, that is a fault, the other add-ons are checked anyway. A disabled add-on
   is not checked.

What merely does not look as intended is a warning; what does not run now (location not
reachable, add-on not loadable) is a fault; the connector brings its severity itself. If the
config itself is not readable (missing, empty, broken, a value of the wrong type), there is
nothing to check: `RunImpossible` with exactly this one message — the caller makes the output
from it.

The check changes nothing in config, secrets or memory. The start check does what it does in
every round: it creates a missing work folder, opens the ledger (it comes into being the first
time) and checks with a write probe that disappears again at once.
"""

import os
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import log, processes, rel_path_text
from vbkb.config import (
    load,
    locations,
    module_directory,
    secret_store,
    self_check,
    settings,
)
from vbkb.render import wording
from vbkb.rules import area_overlap, name_rule
from vbkb.storage import file_store, own_folders
from vbkb.tasks import alert, start_check

# Programs of the config → what is missing on this machine without them
PROGRAMS: dict[str, str] = {
    "machine.tesseract": "text recognition of scanned pages",
    "machine.pdftotext": "text from PDFs",
    "machine.soffice": "text from old Word files",
    "machine.tar": "archives",
}
OCR = "machine.tesseract"
LANGUAGE_DATA = "machine.tessdata"
LANGUAGE = "read.ocr_language"
DEADLINE = "read.deadline_text_s"
LANGUAGE_LIST = "--list-langs"
LANGUAGE_DATA_SWITCH = "--tessdata-dir"

EXCHANGE = "machine.exchange"
VOLUMES = "machine.volumes"
SOURCES = "storage.sources"
BLOCKLIST = "storage.blocklist"

ALERT_REQUIRED = (
    f"{alert.SECTION}.recipient",
    f"{alert.SMTP}.host",
    f"{alert.SMTP}.user",
)

_LANGUAGE_CODE = re.compile(r"[\w-]+")

Findings = Iterator[domain.CheckFinding]


def check(
    config: Path,
    *,
    ai_load: module_directory.Load | None = None,
    programs: Mapping[str, str] = PROGRAMS,
) -> tuple[domain.CheckFinding, ...]:
    """The check messages for this config; empty = in order.

    `ai_load` loads the connector for the name from `ai.connector` (default: like every process);
    `programs`: the programs that are checked, with what is missing without them — without
    the text recognition in it its language list is not queried either.
    """
    upfront = load.load(config).values
    directory = module_directory.directory(
        upfront[module_directory.ENABLED],
        upfront["ai.connector"],
        upfront["ai.quota"],
        Path(upfront["machine.work_dir"]),
        ai_load=ai_load,
        addon_paths=upfront[module_directory.ADDON_PATHS],
    )
    loaded = load.load(config, addons=directory.settings)
    values = loaded.values
    round_ = round_unchecked(Path(config), loaded)
    return (
        *self_check.check(loaded),
        *_warnings(_alert(values)),
        *_warnings(_programs(values, programs)),
        *_warnings(_languages(values, programs)),
        *_locations(round_),
        *directory.findings,
        *_ai(round_, directory.connector),
        *_addons(round_, directory.addons),
    )


def round_unchecked(config: Path, loaded: load.Loaded) -> settings.Settings:
    """The settings as a round would see them; the locations as they are entered, unchecked:
    memory, work and log folder may be missing."""
    values = loaded.values
    start = settings.Start(
        config=config,
        **{name.removeprefix("machine."): Path(values[name]) for name in settings.LOCATIONS},
    )
    return settings.Settings(start=start, _values=values)


def _finding(text: str, severity: domain.Severity) -> domain.CheckFinding:
    return domain.CheckFinding(text=text, severity=severity)


def _warnings(texts: Iterable[str]) -> Findings:
    for text in texts:
        yield _finding(text, domain.Severity.WARNING)


# --- Alert -----------------------------------------------------------------------------------


def _alert(values: Mapping[str, Any]) -> Iterator[str]:
    """If the alert is on: recipient, server and login name, then the password."""
    if not values[f"{alert.SECTION}.enabled"]:
        return
    for name in ALERT_REQUIRED:
        value = values[name]
        if not (value.strip() if isinstance(value, str) else value):
            yield wording.text("check.required_missing", name=name)
    text = values[secret_store.KEY]
    if text and not Path(text).is_absolute():
        yield wording.text("check.path_incomplete", name=secret_store.KEY, text=text)
        return
    file = Path(text) if text else None
    for_what = wording.text("secret.for_what_alert")
    for found in secret_store.missing(file, {alert.PASSWORD: for_what}):
        yield _secret_text(found)


def _secret_text(found: secret_store.Missing | str) -> str:
    """The display of a missing secret in the configured language; the error text of an unreadable
    secrets file (English, technical) stays as it is."""
    if isinstance(found, str):
        return found
    if found.file is None:
        return wording.text(
            "secret.missing_without_file",
            name=found.name,
            for_what=found.for_what,
            setting=secret_store.KEY,
        )
    return wording.text("secret.missing", name=found.name, for_what=found.for_what, file=found.file)


# --- Programs and text recognition -----------------------------------------------------------


def _programs(values: Mapping[str, Any], programs: Mapping[str, str]) -> Iterator[str]:
    """For each configured program that does not exist, a message; configured empty is silent."""
    for name, purpose in programs.items():
        value = values[name]
        if processes.configured(value) and processes.program_find(value) is None:
            yield f"Program not found: {name} ({value}) — without it, this is missing: {purpose}"


def _languages(values: Mapping[str, Any], programs: Mapping[str, str]) -> Iterator[str]:
    """The languages from `read.ocr_language` that the text recognition does not know — each once.
    Only if the text recognition is checked and exists."""
    if OCR not in programs:
        return
    program = processes.program_find(values[OCR])
    if program is None:
        return
    command = [program]
    if values[LANGUAGE_DATA].strip():
        command += [LANGUAGE_DATA_SWITCH, values[LANGUAGE_DATA].strip()]
    command.append(LANGUAGE_LIST)
    try:
        result = processes.run_with_deadline(command, deadline_s=values[DEADLINE])
    except (OSError, processes.Timeout) as error:
        yield _not_check(log.error_text(error))
        return
    output = result.output.decode("utf-8", "replace")
    error_output = result.error_output.decode("utf-8", "replace")
    if result.return_value != 0:
        reason = " ".join(error_output.split()) or f"exit code {result.return_value}"
        yield _not_check(reason)
        return
    known = {
        line.strip()
        for line in (output + "\n" + error_output).splitlines()
        if _LANGUAGE_CODE.fullmatch(line.strip())
    }
    desired = dict.fromkeys(part.strip() for part in values[LANGUAGE].split("+") if part.strip())
    missing = [language for language in desired if language not in known]
    if missing:
        yield (
            f"{LANGUAGE}: text recognition does not know {', '.join(missing)} — install the "
            f"language data ({LANGUAGE_DATA}) or remove the language from {LANGUAGE}"
        )


def _not_check(reason: str) -> str:
    return (
        f"{LANGUAGE}: cannot be checked, the language list of text recognition is "
        f"unreadable ({reason})"
    )


# --- Locations -------------------------------------------------------------------------------


def _locations(round_: settings.Settings) -> Findings:
    """First the paths; if all are complete, the start check, the exclusions, volumes lying in the
    memory or in one another and volumes with the same name."""
    values = {name: round_.value(name) for name in (*settings.LOCATIONS, EXCHANGE, VOLUMES)}
    incomplete = list(_incomplete_paths(values))
    yield from _warnings(incomplete)
    empty = any(not values[name].strip() for name in settings.LOCATIONS) or any(
        not entry["path"].strip() for entry in values[VOLUMES]
    )
    if incomplete or empty:
        return  # the self-check reports empty required values; without locations nothing to check
    location = locations.compose(round_)
    for line in start_check.check(location):
        yield _finding(line, domain.Severity.FAULT)
    yield from _warnings(_excludes(round_.value(SOURCES), values[VOLUMES]))
    yield from _warnings(_in_memory(location, values[VOLUMES]))
    yield from _warnings(
        _nested(round_.value(SOURCES), values[VOLUMES], round_.value(BLOCKLIST), location)
    )
    yield from _warnings(_same_label(round_.value(SOURCES), values[VOLUMES]))


def _incomplete_paths(values: Mapping[str, Any]) -> Iterator[str]:
    names = [(name, values[name]) for name in (*settings.LOCATIONS, EXCHANGE)]
    names += [(f"{VOLUMES}[{i}].path", e["path"]) for i, e in enumerate(values[VOLUMES])]
    for name, text in names:
        if text.strip() and not Path(text).is_absolute():
            yield wording.text("check.path_incomplete", name=name, text=text)


def _excludes(
    sources: Iterable[Mapping[str, Any]], volumes: Iterable[Mapping[str, Any]]
) -> Iterator[str]:
    """For each entry in `exclude` that matches a folder on no reachable volume of its type, a
    message; if none is reachable, the check is silent."""
    volumes = list(volumes)
    for source in sources:
        kind = source["type"]
        roots = [Path(entry["path"]) for entry in volumes if entry["type"] == kind]
        for entry in source["exclude"]:
            members = name_rule.exclude_members(entry)
            if not members:
                continue
            find = [_gives_it(root, members) for root in roots]
            if False in find and True not in find:
                yield f"Exclusion without a folder: {kind} {entry} — matches no folder"


def _in_memory(
    location: locations.Locations, volumes: Iterable[Mapping[str, Any]]
) -> Iterator[str]:
    """For each volume that is the memory or lies in it, a message: only the other way round, with
    the memory in the volume, the program can leave the memory out."""
    for entry in volumes:
        if own_folders.lies_in(Path(entry["path"]), location.memory):
            yield wording.text(
                "check.volume_in_memory",
                type=entry["type"],
                path=entry["path"],
                memory=location.memory,
            )


def _nested(
    sources: Iterable[name_rule.Source],
    volumes: Iterable[Mapping[str, Any]],
    blocklist: Sequence[name_rule.Source],
    location: locations.Locations,
) -> Iterator[str]:
    """For each volume lying in another one that reads it too (neither excluded nor locked
    there), a message. Compares the paths as text, without asking the server."""
    # `flows.structure_check._forbidden` and `tasks.permissions_check.in_a_memory` also recognize a
    # folder under another name. Kept apart: that needs the server, and here it is not asked.
    sources = list(sources)
    read = [
        (entry["type"], entry["path"], Path(os.path.normcase(os.path.abspath(entry["path"]))))
        for entry in volumes
        if name_rule.source_from(sources, entry["type"]) is not None
    ]
    for inner, inner_path, inside in read:
        for outer, outer_path, root in read:
            if inside == root or not inside.is_relative_to(root):
                continue
            way = [area_overlap.Step(inside.relative_to(root).as_posix())]
            own = own_folders.own_by_path(location, outer, Path(outer_path))
            if area_overlap.kept_out(outer, way, sources, [*blocklist, *own]):
                continue
            yield wording.text(
                "check.volume_in_volume",
                inner=inner,
                inner_path=inner_path,
                outer=outer,
                outer_path=outer_path,
            )


def _same_label(
    sources: Sequence[name_rule.Source], volumes: Iterable[Mapping[str, Any]]
) -> Iterator[str]:
    """For each volume called like an earlier one, a message, also if no folder is there twice yet:
    the first one would stay unread without a word."""
    given = [
        locations.Volume(type=entry["type"], path=Path(entry["path"]), name=entry["name"])
        for entry in volumes
    ]
    for same in name_rule.same_label(given, sources):
        yield wording.text(
            "check.volume_same_name",
            first=same.others[0].path,
            second=same.volume.path,
            name=name_rule.volume_label(same.volume),
        )


def _gives_it(root: Path, members: tuple[str, ...]) -> bool | None:
    """Whether under the root a folder matches the members (`*` for exactly one name, `**` for any
    number of levels, case-insensitive); the search goes to the first hit, with `**` and no hit
    over the whole tree. Not readable means: unknown — except when descending via `**`: there an
    unreadable folder is skipped, otherwise the check would be silent on every server with a locked
    folder somewhere."""
    try:
        return _search(file_store.subfolder(root), members)
    except domain.Environment:
        return None


def _beneath(path: Path) -> tuple[file_store.Folder, ...]:
    """The folders under `path` when descending via `**`; not readable means here: nothing below."""
    try:
        return file_store.subfolder(path)
    except domain.Environment:
        return ()


def _search(children: Iterable[file_store.Folder], members: tuple[str, ...]) -> bool:
    """Whether among these folders one matches the (non-empty) members; each folder is listed at
    most once per search step."""
    header, remainder = members[0], members[1:]
    if header == name_rule.DOUBLE_STAR:
        if not remainder:
            return True
        for under in children:
            depth = _beneath(under.path)
            # `**` without level: the next member here; with level: `**` one level deeper
            if name_rule.member_fits(remainder[0], rel_path_text.comparable(under.name)) and (
                not remainder[1:] or _search(depth, remainder[1:])
            ):
                return True
            if _search(depth, members):
                return True
        return False
    return any(
        name_rule.member_fits(header, rel_path_text.comparable(under.name))
        and (not remainder or _search(file_store.subfolder(under.path), remainder))
        for under in children
    )


# --- AI connector ----------------------------------------------------------------------------


def _ai(round_: settings.Settings, connector: domain.AiConnector | None) -> Findings:
    """The messages of the connector as it delivers them; its check is foreign code."""
    if connector is None or connector.check is None:
        return
    check = connector.check
    yield from _foreign("check.connector_not_possible", connector.name, lambda: check(round_))


# --- Add-ons ---------------------------------------------------------------------------------


def _addons(round_: settings.Settings, addons: Iterable[module_directory.Addon]) -> Findings:
    """The messages of every add-on with its own check. The add-on gets the location of the
    secrets file as entered (none if none is entered)."""
    text = round_.value(secret_store.KEY)
    file = Path(text) if text else None
    for addon in addons:
        check = addon.check
        if check is not None:
            yield from _foreign(
                "check.addon_not_possible", addon.name, lambda p=check: p(round_, file)
            )


def _foreign(key: str, name: str, check: Callable[[], Iterable[domain.CheckFinding]]) -> Findings:
    """The messages of a foreign check (connector, add-on) as it delivers them. If it fails
    or delivers something other than check messages, that is a fault "<who>: Prüfung nicht
    möglich (…)" (catalog key `key`, display), and the other checks remain. The reason in it
    is technical and English (error text). Base exceptions pass through."""
    try:
        notify = tuple(check())
    except Exception as error:
        yield _not_possible(key, name, f"{type(error).__name__}: {log.error_text(error)}")
        return
    foreign = [b for b in notify if not isinstance(b, domain.CheckFinding)]
    if foreign:
        yield _not_possible(key, name, f"not a check finding: {foreign[0]!r}")
        return
    yield from notify


def _not_possible(key: str, name: str, reason: str) -> domain.CheckFinding:
    return _finding(wording.text(key, name=name, reason=reason), domain.Severity.FAULT)
