"""Writes values and learned terms into a config: checked, all or nothing.

The only way in which the program changes settings. Beforehand every value is checked against
the registry (type, limits, allowed words, every field of an object list); if even one is
wrong, nothing is written. Then the file is read strictly, with its base: if it is broken or
its base is missing, nothing is written; if the file itself is missing, it is created (its
folder never). What already has the effective value, also from the base, is not written. Paths
are compared as they are written: `%NAME%` instead of the same fixed path is a change.

Writing always goes to the named file, never to its base: first the backup `<file>.bak` (the
state before this change), then the whole file atomically; `base`, comments and unknown keys
stay. A key can also be taken out of the file (`set_values(remove=)`); then the base or the
default applies again. Then, per change, one line in the change log next to the file: time,
`<file>:<key>`, value, reason (separated by tabs). Learned terms go separately under
`supplement.read.<list>`, one line per term. In test mode everything is checked and computed,
but nothing is written. `changes` reads the change log back, newest first.

`restore` puts back whole files from a backup (`config.backup`), all or none, with the same
backup file and the same lines in the change log; the log itself is never put back.
"""

import contextlib
import dataclasses
import json
import os
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files, log
from vbkb.config import load, registry

CHANGE_LOG = "config_changes.log"
BACKUP = ".bak"
READ = "read."

_LINE_SEPARATOR = re.compile(r"[\t\r\n]+")


@dataclasses.dataclass(frozen=True)
class Change:
    """A line of the change log: when, which key, its new value and the reason. `value` is the text
    of the log: JSON for a set value, the bare term for a learned one."""

    time: datetime
    key: str
    value: str
    reason: str


def set_values(
    file: str | os.PathLike[str],
    values: Mapping[str, Any],
    reason: str,
    *,
    addons: Iterable[domain.AddonSettings] = (),
    remove: Iterable[str] = (),
    test: bool = False,
    follow_up: Callable[
        [Mapping[str, Any], Mapping[str, Any], Mapping[str, Any]], Mapping[str, Any]
    ]
    | None = None,
    before_writing: Callable[[Mapping[str, Any]], bool] | None = None,
) -> dict[str, Any]:
    """Sets the values (dotted key → value as in the JSON) in the config `file` and takes the
    keys in `remove` out of it, both in one write.

    For a removed key the base or the default applies again; empty sections stay, a key that is
    not in the file is skipped. Term lists are compared and returned without their supplement.
    `follow_up` names further values that this change brings along, set in the same write: it gets
    the values that apply before and afterwards and the new content of the file, also in test mode,
    but only if something changes.
    `before_writing` gets the whole new content of the file immediately before it is written, only
    if there is something to write; if it says no, nothing is written and nothing changed.

    Returns what changed (empty: nothing), for a removed key the value that applies afterwards.
    A key that the registry plus `addons` does not know is `KeyError`; a wrong value, an empty
    reason or a key in both `values` and `remove` `ValueError`; a broken file, a missing base or
    a config that would be invalid after the removal `RunImpossible`. In all cases nothing is
    written.
    """
    _reason_check(reason)
    if isinstance(remove, str):
        raise ValueError("remove: a list of keys, not a text")
    remove = tuple(dict.fromkeys(remove))
    if not values and not remove:
        raise ValueError("no value to set")
    twice = [name for name in remove if name in values]
    if twice:
        raise ValueError(f"both to set and to remove: {', '.join(twice)}")
    entries = registry.entries(addons)
    unknown = [name for name in (*values, *remove) if name not in entries]
    if unknown:
        raise KeyError(f"not in the config register: {', '.join(unknown)}")
    _value_check(values, entries)
    file = Path(file)
    raw, applicable = _read(file, entries, addons, supplement=False)
    new = {
        name: value
        for name, value in values.items()
        if load.value_check(name, entries[name], value, expand=False).value != applicable[name]
    }
    _set_all(raw, new)
    removed = [name for name in remove if _remove(raw, name)]
    if removed:
        afterwards = load.evaluate(file, raw, addons=addons, supplement=False, expand=False).values
        new |= {name: afterwards[name] for name in removed}
    if new and follow_up is not None:
        afterwards = load.evaluate(file, raw, addons=addons, supplement=False, expand=False).values
        more = follow_up(applicable, afterwards, raw)
        _value_check(more, entries)
        _set_all(raw, more)
        new |= more
    lines = [(name, _json_line(value), reason) for name, value in new.items()]
    if new and not test:
        if before_writing is not None and not before_writing(raw):
            return {}
        _write(file, raw, lines)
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
        _set_all(raw, values)
        _write(file, raw, lines)
    return add


def restore(
    file: str | os.PathLike[str],
    content: Mapping[str, bytes],
    values: Mapping[str, Any],
    reason: str,
    *,
    before_writing: Callable[[], bool] | None = None,
) -> bool:
    """Replaces the config `file` and the files beside it by `content` (name → data), which must
    hold the config itself. Whether the program runs with it, the caller has checked.

    Each file is replaced atomically and only if it differs, the config last: until then the old
    one applies, and it is never missing. A file that `content` does not name stays. `values` are
    the settings that get another value by this, for the change log. `before_writing` is asked
    immediately before the first file; if it says no, nothing is written.

    `False`: nothing was written. If it fails on the way, what was already replaced is put back and
    the error raised; whether that worked too, only the files say. A file that was not there before
    then stays, since nothing here ever deletes one; without its config it has no effect."""
    _reason_check(reason)
    file = Path(file)

    def is_config(name: str) -> bool:
        return os.path.normcase(name) == os.path.normcase(file.name)

    if not any(map(is_config, content)):
        raise ValueError(f"the content holds no {file.name}")
    old = {name: files.read_bytes(file.with_name(name)) for name in sorted(content, key=is_config)}
    different = [name for name, data in old.items() if data != content[name]]
    if not different or (before_writing is not None and not before_writing()):
        return False
    finished = False
    try:
        for name in different:
            _replace(file.with_name(name), old[name], content[name])
        if values:
            _log(file, [(name, _json_line(value), reason) for name, value in values.items()])
        finished = True
    finally:
        if not finished:
            for name in reversed(different):
                _put_back(file.with_name(name), old[name])
    return True


def changes(file: str | os.PathLike[str], at_most: int) -> tuple[Change, ...]:
    """The last changes of the config `file` from the change log next to it, newest first, at most
    `at_most`. Without a log none; a line that is not whole or belongs to another config in the
    same folder is skipped. `OSError` if the log cannot be read."""
    file = Path(file)
    data = files.read_bytes(file.with_name(CHANGE_LOG)) or b""
    found: list[Change] = []
    for line in reversed(data.split(b"\n")):
        if len(found) >= at_most:
            break
        change = _change(line, file.name)
        if change is not None:
            found.append(change)
    return tuple(found)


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
    *,
    supplement: bool = True,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The file as it stands (empty if missing), and the effective values with the base; a missing
    file has the defaults. `supplement` as in `load.load`; paths as they are written."""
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
            name: load.value_check(
                name, entry, registry.default_value(name, entry, language), expand=False
            ).value
            for name, entry in entries.items()
        }
    if not isinstance(raw, dict):
        raise domain.RunImpossible(
            f"The config is not readable: {file} (not a JSON object) — nothing written"
        )
    return raw, load.load(file, addons=addons, supplement=supplement, expand=False).values


# --- Writing ----------------------------------------------------------------------------------


def _write(
    file: Path,
    raw: dict[str, Any],
    lines: Iterable[tuple[str, str, str]],
) -> None:
    _keep(file, files.read_bytes(file))
    files.write_json(file, raw)
    _log(file, lines)


def _keep(file: Path, old: bytes | None) -> None:
    """The state before a change goes into the backup file; without one there is nothing to keep."""
    if old is not None:
        files.write_bytes(file.with_name(file.name + BACKUP), old)


def _replace(file: Path, old: bytes | None, new: bytes) -> None:
    _keep(file, old)
    files.write_bytes(file, new)


def _put_back(file: Path, old: bytes | None) -> None:
    """Best effort: one file that cannot be put back must not keep the others from it."""
    with contextlib.suppress(OSError):
        if old is not None and files.read_bytes(file) != old:
            files.write_bytes(file, old)


def _set_all(raw: dict[str, Any], values: Mapping[str, Any]) -> None:
    for name, value in values.items():
        _set(raw, name, value)


def _set(raw: dict[str, Any], name: str, value: Any) -> None:
    """Writes the key nested and takes out its other spellings, which could otherwise win."""
    *sections, last = name.split(".")
    place = raw
    for section in sections:
        place = place.setdefault(section, {})
    place[last] = value
    for other, key in spellings(raw, name):
        if other is not place:
            del other[key]


def _remove(raw: dict[str, Any], name: str) -> bool:
    """Takes the key out in every spelling, sections stay; `False` if it is not in there."""
    found = spellings(raw, name)
    for place, key in found:
        del place[key]
    return bool(found)


def spellings(place: dict[str, Any], name: str) -> list[tuple[dict[str, Any], str]]:
    """Where the key stands, as `load` reads it: nested, dotted (`"a.b": 1`) or partly dotted."""
    found = []
    for key, value in place.items():
        if key == name:
            found.append((place, key))
        elif name.startswith(key + ".") and isinstance(value, dict):
            found += spellings(value, name.removeprefix(key + "."))
    return found


def _log(file: Path, lines: Iterable[tuple[str, str, str]]) -> None:
    log = file.with_name(CHANGE_LOG)
    now = clock.time_fact(clock.now())
    new = "".join(
        f"{now}\t{file.name}:{name}\t{_a_line(value)}\t{_a_line(reason)}\n"
        for name, value, reason in lines
    )
    so_far = files.read_bytes(log) or b""
    files.write_bytes(log, so_far + new.encode("utf-8"))


def _change(line: bytes, file_name: str) -> Change | None:
    """The line as `_log` writes it, or none if it is broken or names another file."""
    try:
        time, place, value, reason = line.decode("utf-8").split("\t")
        moment = clock.time_fact_read(time)
    except ValueError:
        return None
    name, _, key = place.rpartition(":")
    if not key or os.path.normcase(name) != os.path.normcase(file_name):
        return None
    return Change(time=moment, key=key, value=value, reason=reason)


def _json_line(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _a_line(text: str) -> str:
    """Tab and line break separate columns and lines; in the text they become spaces."""
    return _LINE_SEPARATOR.sub(" ", text).strip()
