"""Writes values and learned terms into a config: checked, all or nothing.

The only way in which the program changes settings. Beforehand every value is checked against
the registry (type, limits, allowed words, every field of an object list); if even one is
wrong, nothing is written. Then the file is read strictly, with its base: if it is broken or
its base is missing, nothing is written; if the file itself is missing, it is created (its
folder never). What already has the effective value, also from the base, is not written.

Writing always goes to the named file, never to its base: first the backup `<file>.bak` (the
state before this change), then the whole file atomically; `base`, comments and unknown keys
stay. Then, per change, one line in the change log next to the file: time, `<file>:<key>`,
value, reason (separated by tabs). Learned terms go separately under
`supplement.read.<list>`, one line per term. In test mode everything is checked and computed,
but nothing is written.
"""

import json
import os
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files, log
from vbkb.config import load, registry

CHANGE_LOG = "config_changes.log"
BACKUP = ".bak"
READ = "read."

_LINE_SEPARATOR = re.compile(r"[\t\r\n]+")


def set_values(
    file: str | os.PathLike[str],
    values: Mapping[str, Any],
    reason: str,
    *,
    addons: Iterable[domain.AddonSettings] = (),
    test: bool = False,
) -> dict[str, Any]:
    """Sets the values (dotted key → value as in the JSON) in the config `file`.

    Returns what changed (empty: everything already had this value). A key that the registry
    plus `addons` does not know is `KeyError`; a wrong value or an empty reason `ValueError`;
    a broken file or missing base `RunImpossible`. In all cases nothing is written.
    """
    _reason_check(reason)
    if not values:
        raise ValueError("no value to set")
    entries = registry.entries(addons)
    unknown = [name for name in values if name not in entries]
    if unknown:
        raise KeyError(f"not in the config register: {', '.join(unknown)}")
    _value_check(values, entries)
    file = Path(file)
    raw, applicable = _read(file, entries, addons)
    new = {
        name: value
        for name, value in values.items()
        if load.value_check(name, entries[name], value).value != applicable[name]
    }
    lines = [(name, _json_line(value), reason) for name, value in new.items()]
    if new and not test:
        _write(file, raw, new, lines)
    return new


def term_add(
    file: str | os.PathLike[str],
    new: Mapping[str, Iterable[str]],
    reason: str,
    *,
    addons: Iterable[domain.AddonSettings] = (),
    test: bool = False,
) -> dict[str, list[str]]:
    """Appends terms to term lists under `read`, separately under `supplement.read.<list>`.

    `new`: list (`read.<list>`) → terms. What is already in the effective list (case does not
    matter, also from base and supplement) is not added. Returns per list the terms added (empty:
    nothing new, nothing written). Another list, a term that is not a text, or an empty reason is
    `ValueError`.
    """
    _reason_check(reason)
    entries = registry.entries(addons)
    wrong = [name for name in new if not _is_term_list(name, entries)]
    if wrong:
        raise ValueError(f"not a term list under `read`: {', '.join(wrong)}")
    term_lists: dict[str, list[str]] = {}
    for name, items in new.items():
        if isinstance(items, str):
            raise ValueError(f"{name}: a list of terms, not a text")
        term_lists[name] = list(items)
        if not all(isinstance(b, str) and b.strip() for b in term_lists[name]):
            raise ValueError(f"{name}: only terms as non-empty texts")
    file = Path(file)
    raw, applicable = _read(file, entries, addons)
    add: dict[str, list[str]] = {}
    values: dict[str, list[str]] = {}
    lines: list[tuple[str, str, str]] = []
    for name, items in term_lists.items():
        supplement = load.SUPPLEMENT + name
        known = {term.casefold() for term in (*applicable[name], *applicable[supplement])}
        for term in items:
            if term.casefold() in known:
                continue
            known.add(term.casefold())
            add.setdefault(name, []).append(term)
            values.setdefault(supplement, list(applicable[supplement])).append(term)
            lines.append((supplement, term, reason))
    if values and not test:
        _write(file, raw, values, lines)
    return add


# --- Checking ---------------------------------------------------------------------------------


def _reason_check(reason: str) -> None:
    if not reason.strip():
        raise ValueError("Reason missing — nothing written")


def _value_check(values: Mapping[str, Any], entries: Mapping[str, registry.Entry]) -> None:
    error = [
        text
        for name, value in values.items()
        for text in load.value_check(name, entries[name], value).error
    ]
    if error:
        raise ValueError("; ".join(error))


def _is_term_list(name: str, entries: Mapping[str, registry.Entry]) -> bool:
    entry = entries.get(name)
    return (
        name.startswith(READ)
        and entry is not None
        and entry.type is registry.Type.ITEMS
        and load.SUPPLEMENT + name in entries
    )


# --- Reading ----------------------------------------------------------------------------------


def _read(
    file: Path,
    entries: Mapping[str, registry.Entry],
    addons: Iterable[domain.AddonSettings],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The file as it stands (empty if missing), and the effective values with the base; a missing
    file has the defaults."""
    try:
        raw = files.read_json(file)
    except OSError as error:
        raise domain.RunImpossible(
            f"The config is not readable: {file} ({log.error_text(error)}) — nothing written"
        ) from error
    if raw is None:
        if not file.parent.is_dir():
            raise domain.RunImpossible(
                f"The config folder is missing: {file.parent} (for {file}) — nothing "
                "written; the folder is never created."
            )
        language = entries["language"].default
        return {}, {
            name: load.value_check(name, entry, registry.default_value(name, entry, language)).value
            for name, entry in entries.items()
        }
    if not isinstance(raw, dict):
        raise domain.RunImpossible(
            f"The config is not readable: {file} (not a JSON object) — nothing written"
        )
    return raw, load.load(file, addons=addons).values


# --- Writing ----------------------------------------------------------------------------------


def _write(
    file: Path,
    raw: dict[str, Any],
    values: Mapping[str, Any],
    lines: Iterable[tuple[str, str, str]],
) -> None:
    old = files.read_bytes(file)
    for name, value in values.items():
        _set(raw, name, value)
    if old is not None:
        files.write_bytes(file.with_name(file.name + BACKUP), old)
    files.write_json(file, raw)
    _log(file, lines)


def _set(raw: dict[str, Any], name: str, value: Any) -> None:
    *sections, last = name.split(".")
    place = raw
    for section in sections:
        place = place.setdefault(section, {})
    place[last] = value


def _log(file: Path, lines: Iterable[tuple[str, str, str]]) -> None:
    log = file.with_name(CHANGE_LOG)
    now = clock.time_fact(clock.now())
    new = "".join(
        f"{now}\t{file.name}:{name}\t{_a_line(value)}\t{_a_line(reason)}\n"
        for name, value, reason in lines
    )
    so_far = files.read_bytes(log) or b""
    files.write_bytes(log, so_far + new.encode("utf-8"))


def _json_line(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _a_line(text: str) -> str:
    """Tab and line break separate columns and lines; in the text they become spaces."""
    return _LINE_SEPARATOR.sub(" ", text).strip()
