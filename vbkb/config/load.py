"""Loads the config strictly: file together with base, every key checked against the registry.

If the file or its base is missing, one of them is broken (empty, no JSON object, not UTF-8,
locked) or a value has the wrong type (also an invalid expression, a word that is not
allowed), the run is impossible: `RunImpossible` names the file and every wrong key. There
is no last-read state and no silent defaults. Unknown keys have no effect and come back as a
warning; keys with `_` in front are comments. A missing value takes its default; a default that
depends on the language comes from `DEFAULTS` of the configured language
(`registry.default_value`) and is checked like a value of the company; missing there, the run is
impossible.

The base (`"base": "<file>"`) is loaded first, a name without path applies next to the
config; exactly one level. Objects are mixed key by key, lists replace those of the base
completely, the mixed state is checked. At the end the supplemented terms
(`supplement.read.<list>`) are appended to their list, duplicates (case-insensitive) once;
`supplement=False` leaves the lists as they stand, for whoever shows or writes them; likewise
`expand=False` the paths, with their `%NAME%`.
"""

import datetime
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import files, log, variables
from vbkb.config import registry

BASE = "base"
SUPPLEMENT = "supplement."

_EXPECTED = {
    registry.Type.TEXT: "text",
    registry.Type.PATH: "path as text",
    registry.Type.FIGURE: "whole number",
    registry.Type.DECIMAL: "number",
    registry.Type.SWITCH: "true or false",
    registry.Type.ITEMS: "list of texts",
    registry.Type.PATTERN: "regular expression as text",
    registry.Type.SELECTION: "text",
    registry.Type.OBJECT: "list of objects",
    registry.Type.FIGURE_LIST: "list of whole numbers",
    registry.Type.DAY: "day (YYYY-MM-DD) as text",
    registry.Type.DATA_LIST: "list of days (YYYY-MM-DD)",
    registry.Type.DATE_PATTERNS: "list of regular expressions as texts",
}


@dataclass(frozen=True)
class Loaded:
    """Valid values per dotted key (JSON-like: lists, objects) and the warnings."""

    values: dict[str, Any]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class Check:
    """A checked value, with defaults for missing fields; on errors `value` is unusable."""

    value: Any
    error: tuple[str, ...]
    warnings: tuple[str, ...]


def load(
    file: str | os.PathLike[str],
    *,
    addons: Iterable[domain.AddonSettings] = (),
    supplement: bool = True,
    expand: bool = True,
) -> Loaded:
    """Reads the config together with its base; every key of the registry then has a value.

    `addons`: the keys brought along by switched-on add-ons and the chosen AI connector; they
    are checked like those of the core. Keys of add-ons not passed are unknown.
    `supplement=False`: `read.<list>` without the supplemented terms; those stay available under
    `supplement.read.<list>`.
    `expand=False`: paths as they are written, environment variables (`%NAME%`) not resolved.
    """
    file = Path(file)
    raw = _read(file, "The config is missing", "The config is not readable")
    return evaluate(file, raw, addons=addons, supplement=supplement, expand=expand)


def evaluate(
    file: Path,
    raw: Mapping[str, Any],
    *,
    addons: Iterable[domain.AddonSettings] = (),
    supplement: bool = True,
    expand: bool = True,
) -> Loaded:
    """Like `load`, but with `raw` as the content of `file`, for example before it is written.

    The base is read from disk; `raw` stays unchanged.
    """
    entries = registry.entries(addons)
    raw = dict(raw)
    warnings: list[str] = []
    origin = str(file)
    base_name = raw.pop(BASE, "")
    if not isinstance(base_name, str):
        raise domain.RunImpossible(
            f"Invalid values in config {file}: {BASE}: wrong type (expected text)"
        )
    if base_name:
        base_file = _base_location(file, base_name)
        base = _read(base_file, "The base config is missing", "The base config is not readable")
        if BASE in base:
            del base[BASE]
            warnings.append(f"{BASE} in the base {base_file} is ignored (there is only one level)")
        raw = _mix(base, raw)
        origin = f"{file} with base {base_file}"
    values: dict[str, Any] = {}
    error: list[str] = []
    _section(raw, "", values, error, warnings, entries, expand)
    language = values.get("language", entries["language"].default)
    for name, entry in entries.items():
        if name in values or (entry.language_defaults and error):
            continue
        try:
            default = registry.default_value(name, entry, language)
        except LookupError as missing:
            error.append(str(missing))
            continue
        values[name] = _value(name, entry, default, error, warnings, expand)
    if error:
        raise domain.RunImpossible(
            f"Invalid values in config {origin}: "
            + "; ".join(error)
            + " — correct them and verify with `vbkb check`."
        )
    if supplement:
        _supplement(values)
    return Loaded(values=values, warnings=tuple(warnings))


def value_check(name: str, entry: registry.Entry, value: Any, *, expand: bool = True) -> Check:
    """Checks a value against its entry; object lists field by field, missing fields with their
    default. Paths come back with resolved environment variables (`%NAME%`), with `expand=False`
    as written."""
    error: list[str] = []
    warnings: list[str] = []
    result = _value(name, entry, value, error, warnings, expand)
    return Check(value=result, error=tuple(error), warnings=tuple(warnings))


# --- File and base ---------------------------------------------------------------------------


def _read(path: Path, missing: str, broken: str) -> dict[str, Any]:
    try:
        value = files.read_json(path)
    except OSError as error:
        raise domain.RunImpossible(f"{broken}: {path} ({log.error_text(error)})") from error
    if value is None:
        raise domain.RunImpossible(f"{missing}: {path}")
    if not isinstance(value, dict):
        raise domain.RunImpossible(f"{broken}: {path} (not a JSON object)")
    return value


def base_file(file: Path) -> Path | None:
    """The base the config names, where `load` looks for it; none without one or if the config is
    not readable. Whether the base itself is there and usable, only `load` says."""
    try:
        raw = files.read_json(file)
    except OSError:
        return None
    name = raw.get(BASE) if isinstance(raw, dict) else None
    return _base_location(file, name) if name and isinstance(name, str) else None


def _base_location(file: Path, name: str) -> Path:
    """A name without path applies next to the config, never in the current folder or at code."""
    path = Path(variables.expand(name))
    return path if path.is_absolute() else file.parent / path


def _mix(base: dict[str, Any], top: dict[str, Any]) -> dict[str, Any]:
    """Objects key by key, everything else (also lists) replaces."""
    result = dict(base)
    for key, value in top.items():
        old = result.get(key)
        if isinstance(old, dict) and isinstance(value, dict):
            result[key] = _mix(old, value)
        else:
            result[key] = value
    return result


# --- Checking --------------------------------------------------------------------------------


def _is_section(name: str, entries: Mapping[str, registry.Entry]) -> bool:
    return any(key.startswith(name + ".") for key in entries)


def _section(
    raw: Mapping[str, Any],
    prefix: str,
    values: dict[str, Any],
    error: list[str],
    warnings: list[str],
    entries: Mapping[str, registry.Entry],
    expand: bool,
) -> None:
    for key, value in raw.items():
        if key.startswith("_"):
            continue
        name = prefix + key
        entry = entries.get(name)
        if entry is not None:
            values[name] = _value(name, entry, value, error, warnings, expand)
        elif _is_section(name, entries):
            if isinstance(value, Mapping):
                _section(value, name + ".", values, error, warnings, entries, expand)
            else:
                error.append(f"{name}: wrong type (expected a section with keys)")
        else:
            warnings.append(f"unknown key: {name} (has no effect)")


def _value(
    name: str,
    entry: registry.Entry,
    value: Any,
    error: list[str],
    warnings: list[str],
    expand: bool,
) -> Any:
    kind = entry.type
    if kind in (
        registry.Type.TEXT,
        registry.Type.PATH,
        registry.Type.PATTERN,
        registry.Type.SELECTION,
        registry.Type.DAY,
    ):
        if not isinstance(value, str):
            return _wrong(name, kind, value, error)
        if kind is registry.Type.PATH:
            return variables.expand(value) if expand else value
        if kind is registry.Type.PATTERN and value:
            try:
                re.compile(value)
            except re.error as reason:
                error.append(f"{name}: invalid regular expression ({reason})")
        if kind is registry.Type.SELECTION and value not in entry.selection:
            allowed = ", ".join(entry.selection)
            error.append(f"{name}: “{value}” is not allowed (allowed: {allowed})")
        if kind is registry.Type.DAY and value and not _is_day(value):
            error.append(_no_day(name, value))
        return value
    if kind is registry.Type.FIGURE:
        if isinstance(value, bool) or not isinstance(value, int):
            return _wrong(name, kind, value, error)
        _limits(name, entry, value, error)
        return value
    if kind is registry.Type.DECIMAL:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return _wrong(name, kind, value, error)
        _limits(name, entry, value, error)
        return float(value)
    if kind is registry.Type.FIGURE_LIST:
        if not isinstance(value, (list, tuple)) or not all(
            isinstance(z, int) and not isinstance(z, bool) for z in value
        ):
            return _wrong(name, kind, value, error)
        for figure in value:
            _limits(name, entry, figure, error)
        return list(value)
    if kind is registry.Type.DATA_LIST:
        if not isinstance(value, (list, tuple)) or not all(isinstance(t, str) for t in value):
            return _wrong(name, kind, value, error)
        for day in value:
            if not _is_day(day):
                error.append(_no_day(name, day))
        return list(value)
    if kind is registry.Type.SWITCH:
        if not isinstance(value, bool):
            return _wrong(name, kind, value, error)
        return value
    if kind is registry.Type.ITEMS:
        if not isinstance(value, (list, tuple)) or not all(isinstance(t, str) for t in value):
            return _wrong(name, kind, value, error)
        return list(value)
    if kind is registry.Type.DATE_PATTERNS:
        if not isinstance(value, (list, tuple)) or not all(isinstance(t, str) for t in value):
            return _wrong(name, kind, value, error)
        for number, pattern in enumerate(value):
            reason = _date_pattern_error(pattern)
            if reason:
                error.append(f"{name}[{number}]: {reason}")
        return list(value)
    return _object(name, entry, value, error, warnings, expand)


def _limits(name: str, entry: registry.Entry, figure: float, error: list[str]) -> None:
    if figure in entry.also_allowed:
        return
    smallest, largest = entry.smallest, entry.largest
    if (smallest is not None and figure < smallest) or (largest is not None and figure > largest):
        if smallest is not None and largest is not None:
            allowed = f"from {smallest:g} to {largest:g}"
        elif smallest is not None:
            allowed = f"at least {smallest:g}"
        else:
            allowed = f"at most {largest:g}"
        if entry.also_allowed:
            allowed += " or " + ", ".join(f"{value:g}" for value in entry.also_allowed)
        error.append(f"{name}: {figure:g} is not possible (allowed: {allowed})")


def _date_pattern_error(pattern: str) -> str:
    """Why a date form is unusable (empty = usable): it must compile with the month names filled
    in and have the groups `day`, `year` and either `month` or `month_name`."""
    try:
        groups = set(re.compile(pattern.replace(registry.MONTH_NAME, "(?:x)")).groupindex)
    except re.error as reason:
        return f"invalid regular expression ({reason})"
    if not {"day", "year"} <= groups or len(groups & {"month", "month_name"}) != 1:
        return "needs the groups day, year and either month or month_name"
    return ""


def _no_day(name: str, text: str) -> str:
    return f"{name}: “{text}” is not a day in the form YYYY-MM-DD"


def _is_day(text: str) -> bool:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _object(
    name: str,
    entry: registry.Entry,
    value: Any,
    error: list[str],
    warnings: list[str],
    expand: bool,
) -> Any:
    if not isinstance(value, (list, tuple)):
        return _wrong(name, entry.type, value, error)
    fields = registry.fields(entry)
    result = []
    for number, object_ in enumerate(value):
        location = f"{name}[{number}]"
        if not isinstance(object_, Mapping):
            error.append(f"{location}: wrong type (expected an object)")
            continue
        was_read = {}
        for field, field_value in object_.items():
            if field.startswith("_"):
                continue
            field_entry = fields.get(field)
            if field_entry is None:
                warnings.append(f"unknown key: {location}.{field} (has no effect)")
            else:
                was_read[field] = _value(
                    f"{location}.{field}", field_entry, field_value, error, warnings, expand
                )
        result.append(
            {
                field: was_read[field]
                if field in was_read
                else _value(f"{location}.{field}", e, e.default, error, warnings, expand)
                for field, e in fields.items()
            }
        )
    return result


def _wrong(name: str, kind: registry.Type, value: Any, error: list[str]) -> None:
    error.append(f"{name}: wrong type (expected {_EXPECTED[kind]}, found: {_json_type(value)})")
    return None


def _json_type(value: Any) -> str:
    if isinstance(value, bool):
        return "true/false"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, (list, tuple)):
        return "list"
    if isinstance(value, Mapping):
        return "object"
    return "null"


# --- Supplemented terms ----------------------------------------------------------------------


def _supplement(values: dict[str, Any]) -> None:
    for name in registry.ENTRIES:
        if not name.startswith(SUPPLEMENT):
            continue
        items = values[name.removeprefix(SUPPLEMENT)]
        seen = {term.casefold() for term in items}
        for term in values[name]:
            if term.casefold() not in seen:
                items.append(term)
                seen.add(term.casefold())
