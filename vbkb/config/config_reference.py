"""Generates the config reference: every setting with default and explanation, from the registry.

All wordings (header, types, limits, explanations of the core) come from the core catalog in
the configured language; the catalog is passed in (`core(texts)`), the config does not import
the render layer. The explanations of an add-on are in its catalog as `config.<key>`; only an
add-on without a catalog brings them along.

The config reference is itself a valid config: under every key stands its default, next to it
in the comment key `_<name>` type, limits or allowed words and the explanation. The fields of
the object lists are under `_parts`, per part. It is never maintained by hand; the shipped one
lies next to this module and must be byte-identical to the generated one.

The core reference is the same on every computer: only the core, never add-ons or connectors
of the local config, because settings are made per company, not in the program. Every add-on
under `vbkb\\addons` — also a connector or a quota calculator — gets its own one with only
its keys, shipped in its folder (`addons`, `place`). So does every add-on in a further folder on
the search path of `vbkb.addons` (`VBKB_ADDON_PATHS`, `features.addon_paths`): its reference
goes into its own folder there.

Some defaults differ per system (`machine.tar`, `machine.soffice`), so the core reference is
shipped once per system, both generated on every system: `config_reference.json` for Windows
and `config_reference_linux.json` next to it (`SYSTEM_FILE_NAMES`). The same holds for an add-on
with a system-dependent default (`AddonSettings.by_system`): its Linux
reference lies next to the one for Windows, and only where the two differ (`shipped_addons`).
A hidden setting of an add-on (`AddonSettings.hidden`) is checked like the others but left out of
its reference; the core settings have no such mark.
Into a target folder only the one of the own system goes, under the usual name.

The overview (`overview`) is the same content as one Markdown page for reading before
installing: a table per section of the core, the fields of the parts and a table per add-on,
built from the generated slips of both systems; a default that differs per system shows both.
It is shipped as `docs/configuration.md` (`OVERVIEW`) and, like the slips, never edited by hand.
It names only the add-ons under `vbkb\\addons`, never those of a further folder.

The page of the customization (`customization`) is the opposite view: not the defaults but how
this installation is set — the running add-ons and every setting that differs from its default,
with value and explanation. A private setting (blocklists, lists of who may ask) stands there
as set, without its value. The run writes it into memory (`tasks.web_output`).
"""

import dataclasses
import json
import os
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import catalog, files, processes
from vbkb.config import load, module_directory, registry

FILE_NAME = "config_reference.json"
SHIP = Path(__file__).with_name(FILE_NAME)
# Shipped name of the core reference per system (keys of `processes.DEFAULTS_BY_SYSTEM`).
SYSTEM_FILE_NAMES: Mapping[str, str] = {
    "windows": FILE_NAME,
    "linux": "config_reference_linux.json",
}
SYSTEMS: tuple[str, ...] = tuple(processes.DEFAULTS_BY_SYSTEM)
HEADER = "_config_reference"
PARTS = "_parts"
# The parts of the explanations in the core catalog that stand there as placeholders and have texts
# of their own (`config_reference.hint.<name>`): `setup_again` and `setup_again_mode`, that the
# setup has to run again after a change (the settings of `time_rule.WAKE_KEYS`), and `weekdays`,
# which number is which day. Always filled in here; the admin interface leaves them out, because it
# says the first once per section and shows weekdays as buttons.
HINTS = ("setup_again", "setup_again_mode", "weekdays")
# The shipped add-ons: every folder with `__init__.py` under `vbkb\addons`, loaded as at the
# extension point (`module_directory`). Their services are only named, nothing is created.
PACKAGES = Path(__file__).resolve().parent.parent / "addons"
OVERVIEW_NAME = "configuration.md"
OVERVIEW = PACKAGES.parent.parent / "docs" / OVERVIEW_NAME


def core(texts: catalog.Catalog, *, system: str = processes.SYSTEM) -> str:
    """The config reference in the configured language: all keys of the core with the defaults
    of `system` (default: the own one) and the fields of every part, no add-ons. `texts` is the
    core catalog (`render.wording.CORE`); it is passed in because the config does not import the
    render layer."""
    slip: dict[str, Any] = {HEADER: texts.text("config_reference.header_core")}
    entries = registry.for_system(system)
    _key(slip, entries, texts, lambda name: explanation(name, texts))
    slip[PARTS] = {
        part: {
            field: _explanation(
                e, texts, explanation(f"part.{part}.{field}", texts), with_default=True
            )
            for field, e in fields.items()
        }
        for part, fields in registry.PARTS.items()
    }
    return _text(slip)


def addon(
    name: str,
    settings: Iterable[domain.AddonSettings],
    texts: catalog.Catalog,
    own_texts: catalog.Catalog | None = None,
    *,
    system: str = processes.SYSTEM,
) -> str:
    """The config reference of an add-on: only its keys with the defaults of `system` (default:
    the own one; a key with `by_system` takes its value there), checked as in the registry. Types
    and limits come from the core catalog `texts`, the explanations from the catalog of the add-on
    `own_texts`; without a catalog the add-on brings them along."""
    settings = tuple(
        dataclasses.replace(e, default=e.by_system[system]) if system in e.by_system else e
        for e in settings
    )
    full = settings
    settings = tuple(e for e in settings if not e.hidden)
    all_ = registry.entries(full)
    own = {e.key: all_[e.key] for e in settings}
    told = _told(settings, own_texts)
    slip: dict[str, Any] = {HEADER: texts.text("config_reference.header_addon", name=name)}
    _key(slip, own, texts, told.__getitem__)
    return _text(slip)


def explanation(key: str, texts: catalog.Catalog) -> str:
    """The explanation of a setting of the core (field of a part: `part.<part>.<field>`) in the
    configured language, complete with its `HINTS`; a missing key is a `KeyError`."""
    hints = {hint: texts.text(f"config_reference.hint.{hint}") for hint in HINTS}
    return texts.text(f"config.{key}", **hints)


def _told(
    settings: Iterable[domain.AddonSettings], own_texts: catalog.Catalog | None
) -> dict[str, str]:
    """The explanation per key of an add-on: from its catalog (`config.<key>`), otherwise the
    one brought along — the exception for an add-on without a catalog."""
    if own_texts is None:
        return {e.key: e.explanation for e in settings}
    return {e.key: own_texts.text(f"config.{e.key}") for e in settings}


def addon_names() -> tuple[str, ...]:
    """The names of all add-ons including connectors (`ai_…`) on the search path of
    `vbkb.addons` (shipped and further folders), sorted — regardless of what a config switches
    on."""
    return tuple(sorted(_homes()))


def _homes() -> dict[str, Path]:
    """Every add-on on the search path of `vbkb.addons` → the folder it lies in; a name in two
    folders counts in the first (`vbkb check` reports it)."""
    homes: dict[str, Path] = {}
    for folder in (PACKAGES, *module_directory.extra_folders()):
        if not folder.is_dir():
            continue
        for package in sorted(folder.iterdir()):
            if (package / "__init__.py").is_file():
                homes.setdefault(package.name, folder)
    return homes


def shipped_addons(texts: catalog.Catalog) -> tuple[dict[Path, str], tuple[str, ...]]:
    """The config references of the shipped add-ons at their shipped places (`place`): the one
    for Windows for every add-on, the one of another system only where it differs from it (only
    then is a default of the add-on system-dependent). Plus the messages as in `addons`."""
    windows, outages = addons(texts, system="windows")
    slips = {place(name): text for name, text in windows.items()}
    for system in SYSTEMS:
        if system == "windows":
            continue
        own, _ = addons(texts, system=system)
        slips |= {
            place(name, system=system): text
            for name, text in own.items()
            if text != windows.get(name)
        }
    return slips, outages


def addons(
    texts: catalog.Catalog, *, system: str = processes.SYSTEM
) -> tuple[dict[str, str], tuple[str, ...]]:
    """The config reference of every shipped add-on (name → text, in the configured language,
    with the defaults of `system`), plus, for every add-on that does not load, the message with
    the reason. Loading goes via the
    module directory as at the extension point: the add-ons together, every connector and every
    quota calculator on its own via its name; a failed add-on is missing in the references, not
    in the messages."""
    prefix = (module_directory.CONNECTOR_PREFIX, module_directory.QUOTA_PREFIX)
    names = addon_names()
    owners: dict[str, tuple[tuple[domain.AddonSettings, ...], catalog.Catalog | None]] = {}
    outages: list[str] = []
    plain = [name for name in names if not name.startswith(prefix)]
    found = module_directory.directory(plain, "", "", PACKAGES, ai_load=lambda name: None)
    for addon_ in found.addons:
        owners[addon_.name] = (addon_.settings, addon_.wording)
    outages.extend(finding.text for finding in found.findings)
    for name in names:
        if not name.startswith(prefix):
            continue
        part, reason = module_directory.alone(name)
        if part is not None:
            owners[name] = (part.settings, part.wording)
        if reason is not None:
            outages.append(reason)
    slips = {
        name: addon(name, settings, texts, own_texts, system=system)
        for name, (settings, own_texts) in sorted(owners.items())
    }
    return slips, tuple(outages)


def place(
    name: str | None = None,
    folder: str | os.PathLike[str] | None = None,
    *,
    system: str = "windows",
) -> Path:
    """Where a config reference belongs — `name` is the add-on, without the core. Without `folder`
    at the shipped location under the name of `system` in `SYSTEM_FILE_NAMES` (Windows:
    `FILE_NAME`): the core reference next to this module, that of an add-on in its folder; with
    `folder` everything goes there under the usual name, an add-on as
    `config_reference.<addon>.json`. An add-on of a further folder on the search path of
    `vbkb.addons` gets it in its folder there."""
    if folder is None:
        if name is None:
            return SHIP.with_name(SYSTEM_FILE_NAMES[system])
        home = _homes().get(name, PACKAGES)
        if home != PACKAGES:
            return home / name / SYSTEM_FILE_NAMES[system]
        return SHIP.parent.parent / "addons" / name / SYSTEM_FILE_NAMES[system]
    own = FILE_NAME if name is None else f"{Path(FILE_NAME).stem}.{name}.json"
    return Path(folder) / own


def overview(texts: catalog.Catalog) -> tuple[str, tuple[str, ...]]:
    """The overview page in the configured language (core, fields of the parts, every shipped
    add-on under `vbkb\\addons`, none of a further folder), plus the messages of the add-ons that
    do not load, as in `addons`."""
    shipped = {name for name, home in _homes().items() if home == PACKAGES}
    cores = {system: json.loads(core(texts, system=system)) for system in SYSTEMS}
    per_addon: dict[str, dict[str, Any]] = {}
    outages: tuple[str, ...] = ()
    for system in SYSTEMS:
        slips, found = addons(texts, system=system)
        outages = outages or found
        for name, text in slips.items():
            if name in shipped:
                per_addon.setdefault(name, {})[system] = json.loads(text)
    head = (
        texts.text("config_reference.overview.key"),
        texts.text("config_reference.overview.default"),
        texts.text("config_reference.overview.explanation"),
    )
    lines = [
        f"# {texts.text('config_reference.overview.title')}",
        "",
        texts.text("config_reference.overview.intro"),
        "",
        f"## {texts.text('config_reference.overview.core')}",
    ]
    sections: dict[str, list[tuple[str, str, str]]] = {}
    for row in _rows(cores, texts):
        sections.setdefault(row[0].split(".")[0], []).append(row)
    for section, rows in sections.items():
        lines += ["", f"### `{section}`", "", *_table(head, rows)]
    field = (texts.text("config_reference.overview.field"), head[2])
    lines += ["", f"## {texts.text('config_reference.overview.parts')}"]
    for part, fields in cores[SYSTEMS[0]][PARTS].items():
        rows = [(f"{part}.{name}", "", told) for name, told in fields.items()]
        lines += ["", f"### `{part}`", "", *_table(field, rows, default=False)]
    for name, slips in sorted(per_addon.items()):
        lines += [
            "",
            f"## {texts.text('config_reference.overview.addon', name=name)}",
            "",
            texts.text("config_reference.overview.addon_note"),
            "",
            *_table(head, _rows(slips, texts)),
        ]
    return "\n".join(lines) + "\n", outages


def _rows(
    slips: Mapping[str, Mapping[str, Any]], texts: catalog.Catalog
) -> list[tuple[str, str, str]]:
    """Key, default (both where the systems differ) and explanation of every setting of the slips
    per system, in the order of the first one."""
    rows = []
    first, *others = SYSTEMS
    for key, explanation_, value in _leaves(slips[first]):
        cell = _cell_value(value)
        values = {s: _value_at(slips[s], key) for s in others if s in slips}
        if any(v != value for v in values.values()):
            cell = texts.text(
                "config_reference.overview.per_system",
                windows=cell,
                linux=_cell_value(values.get("linux", value)),
            )
        rows.append((key, cell, explanation_))
    return rows


def _leaves(slip: Mapping[str, Any], prefix: str = ""):
    """Every setting of a slip as (key, explanation, default); comment keys and the parts left
    out."""
    for name, value in slip.items():
        if name.startswith("_"):
            continue
        key = f"{prefix}{name}"
        if f"_{name}" in slip:
            yield key, slip[f"_{name}"], value
        elif isinstance(value, Mapping):
            yield from _leaves(value, f"{key}.")


def _value_at(slip: Mapping[str, Any], key: str) -> Any:
    place: Any = slip
    for part in key.split("."):
        place = place[part]
    return place


def _cell_value(value: Any) -> str:
    return "`" + json.dumps(value, ensure_ascii=False).replace("`", "'") + "`"


def _table(
    head: tuple[str, ...], rows: Iterable[tuple[str, str, str]], *, default: bool = True
) -> list[str]:
    """A Markdown table; the key in code marks, `|` and line breaks made safe in every cell."""
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for key, value, told in rows:
        cells = [f"`{key}`", value, told] if default else [f"`{key}`", told]
        safe = [c.replace("|", "\\|").replace("\n", " ") for c in cells]
        lines.append("| " + " | ".join(safe) + " |")
    return lines


def customization(
    value: Callable[[str], Any],
    texts: catalog.Catalog,
    *,
    running: Iterable[tuple[str, Iterable[domain.AddonSettings], catalog.Catalog | None]] = (),
) -> str:
    """The page of the customization of this installation (`_Customization.md` in memory), in
    the configured language: the running add-ons by name, then every setting whose value
    differs from its default, with value and explanation.

    `value` gives the value of a key of the round (`KeyError` if the round does not have it);
    `texts` is the core catalog; `running` names each running add-on, connector and quota
    calculator with its settings and its catalog (none: it brings its explanations). A
    private setting (`registry.Entry.private`) stands as set without its value, a private
    field of an object list is hidden in every entry; a hidden add-on setting stays out, as in
    the reference. Value and default are compared as the loader normalizes them (`_loaded`).
    Without date or time: the page changes only with the customization."""
    parts = tuple((name, tuple(settings), own) for name, settings, own in running)
    added = tuple(e for _, settings, _ in parts for e in settings)
    hidden = {e.key for e in added if e.hidden}
    told: dict[str, str] = {}
    for _, settings, own in parts:
        told |= _told(settings, own)
    language = value("language")
    not_shown = texts.text("config_reference.customization.not_shown")
    rows = []
    for name, entry in registry.entries(added).items():
        if name in hidden:
            continue
        try:
            current = _raw(value(name))
        except KeyError:
            continue
        if _loaded(name, entry, current) == _loaded(
            name, entry, registry.default_value(name, entry, language)
        ):
            continue
        cell = not_shown if entry.private else _cell_value(_masked(entry, current, not_shown))
        rows.append((name, cell, told[name] if name in told else explanation(name, texts)))
    lines = [
        f"# {texts.text('config_reference.customization.title')}",
        "",
        texts.text("config_reference.customization.intro"),
        "",
        f"## {texts.text('config_reference.customization.addons')}",
        "",
        *(
            [f"- `{name}`" for name, _, _ in parts]
            or [texts.text("config_reference.customization.no_addons")]
        ),
        "",
        f"## {texts.text('config_reference.customization.settings')}",
        "",
    ]
    if rows:
        head = (
            texts.text("config_reference.overview.key"),
            texts.text("config_reference.customization.value"),
            texts.text("config_reference.overview.explanation"),
        )
        lines += _table(head, rows)
    else:
        lines.append(texts.text("config_reference.customization.no_settings"))
    return "\n".join(lines) + "\n"


def _loaded(name: str, entry: registry.Entry, content: Any) -> Any:
    """A value as the loader gives it to the round (`load.value_check`): the fields of an
    object list filled in, `%NAME%` in paths resolved — so a default compares like a value."""
    return _raw(load.value_check(name, entry, _raw(content)).value)


def _masked(entry: registry.Entry, current: Any, not_shown: str) -> Any:
    """The value of an object list with every set private field replaced by `not_shown`."""
    if entry.type != registry.Type.OBJECT:
        return current
    private = {
        name: _raw(field.default) for name, field in registry.fields(entry).items() if field.private
    }
    if not private:
        return current
    return [
        {
            name: not_shown if name in private and content != private[name] else content
            for name, content in item.items()
        }
        for item in current
    ]


def store(location: str | os.PathLike[str], text: str) -> Path:
    """Writes a config reference atomically to the location (`place`) and returns it."""
    location = Path(location)
    files.write_text(location, text)
    return location


def _key(
    slip: dict[str, Any],
    entries: Mapping[str, registry.Entry],
    texts: catalog.Catalog,
    told: Callable[[str], str],
) -> None:
    for name, entry in entries.items():
        *sections, last = name.split(".")
        place = slip
        for section in sections:
            place = place.setdefault(section, {})
        place["_" + last] = _explanation(entry, texts, told(name), with_default=False)
        # A default from the language file: that of the language of the slip (`language` there
        # keeps its default), so that the slip stays a valid config with the defaults.
        language = registry.ENTRIES["language"].default
        place[last] = _raw(registry.default_value(name, entry, language))


def _explanation(
    entry: registry.Entry, texts: catalog.Catalog, told: str, *, with_default: bool
) -> str:
    kind = texts.text(f"config_reference.type.{entry.type.value}")
    extra = _extra(entry, texts)
    if extra:
        kind = f"{kind} ({extra})"
    if with_default:
        value = json.dumps(_raw(entry.default), ensure_ascii=False)
        kind = texts.text("config_reference.with_default", type=kind, value=value)
    return f"{kind}. {told}"


def _extra(entry: registry.Entry, texts: catalog.Catalog) -> str:
    if entry.selection:
        return texts.text("config_reference.allowed", words=", ".join(entry.selection))
    if entry.part is not None:
        return texts.text("config_reference.fields_under", place=f"{PARTS}.{entry.part}")
    limits = _limits(entry, texts)
    if limits and entry.also_allowed:
        values = ", ".join(f"{value:g}" for value in entry.also_allowed)
        return texts.text("config_reference.or_also", limits=limits, values=values)
    return limits


def _limits(entry: registry.Entry, texts: catalog.Catalog) -> str:
    smallest, largest = entry.smallest, entry.largest
    if smallest is not None and largest is not None:
        return texts.text("config_reference.from_to", smallest=smallest, largest=largest)
    if smallest is not None:
        return texts.text("config_reference.at_least", smallest=smallest)
    if largest is not None:
        return texts.text("config_reference.at_most", largest=largest)
    return ""


def _raw(value: Any) -> Any:
    """The immutable default as a JSON value: tuples become lists, mappings objects."""
    if isinstance(value, Mapping):
        return {key: _raw(content) for key, content in value.items()}
    if isinstance(value, (list, tuple)):
        return [_raw(content) for content in value]
    return value


def _text(slip: Mapping[str, Any]) -> str:
    return json.dumps(slip, ensure_ascii=False, indent=2) + "\n"
