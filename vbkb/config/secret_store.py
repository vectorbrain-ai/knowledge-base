"""Secrets: read and set passwords and keys from the secrets file, never show them.

The secrets file lies outside the configuration folder; its location is named by the config
(`machine.secrets_file`). It is never backed up, never reported and never written by the
calibration. Format: per line `NAME=value`, UTF-8 (with or without BOM); `#` at the start is a
comment, blank lines and lines without `=` do not count. Spaces at the edge and exactly one
pair of equal quotation marks around the value are dropped; if a name appears several times,
the first line holds. An empty value is no value.

If the file or a name is missing, the secret has no value; what then happens is decided by the
part that needs it. If it needs it unconditionally (`required`), that is a setup gap
(`RunImpossible`). If the file is not saved in UTF-8 or cannot be read, no secret can be read
from it; the check (`missing`) reports this as text, it does not abort.
No text of this module — error, message, log — ever names a value.
"""

import dataclasses
import os
import re
from collections.abc import Mapping
from pathlib import Path

from vbkb import domain
from vbkb.base import files, log
from vbkb.config import settings

KEY = "machine.secrets_file"
NAME = re.compile(r"[A-Z][A-Z0-9_]*")

_BOM = "﻿"
_QUOTATION_MARK = ('"', "'")
_LINE_END = re.compile(r"\r\n|\n|\r")

_log = log.logger(__name__)

File = str | os.PathLike[str] | None


def location(round_: settings.Settings) -> Path | None:
    """Location of the secrets file per config; none if none is entered. A path without drive
    or root is a setup gap (it would depend on the current folder)."""
    text = round_.value(KEY)
    if not text:
        return None
    path = Path(text)
    if not path.is_absolute():
        raise domain.RunImpossible(
            f"{KEY} in the config ({round_.start.config}) is not a full "
            f"path: “{text}” — enter it with a drive or root and verify with `vbkb check`."
        )
    return path


def value(file: File, name: str) -> str | None:
    """Value of the secret; none if no file is entered or present, the name is missing or its value
    is empty."""
    return _values(file).get(name)


def is_set(file: File, name: str) -> bool:
    """Whether the secret has a non-empty value — without giving out the value."""
    return value(file, name) is not None


def required(file: File, name: str, for_what: str) -> str:
    """Value of a secret without which the part cannot run; if it is missing, the run is impossible.
    The error (English in the code) names name, location and purpose, never a value."""
    find = value(file, name)
    if find is None:
        raise domain.RunImpossible(missing_error(Missing(name, for_what, _path(file))))
    return find


@dataclasses.dataclass(frozen=True)
class Missing:
    """A missing secret for the check: name, what it is for, location (none if no secrets file is
    entered). The caller builds the display from its catalog — the layer `config` loads none."""

    name: str
    for_what: str
    file: Path | None


def missing(file: File, names: Mapping[str, str]) -> tuple[Missing | str, ...]:
    """What the check lacks: per missing secret (name → purpose) one `Missing`, in the order of
    `names`. If the file is not UTF-8, only this one error text (English in the code, a technical
    reason). Does not abort for this."""
    if not names:
        return ()
    text = _text(file)
    if isinstance(text, _Defect):
        return (text.notice,)
    present = _read(text)
    return tuple(
        Missing(name, for_what, _path(file))
        for name, for_what in names.items()
        if name not in present
    )


def set_value(file: File, name: str, new: str) -> None:
    """Sets a secret: replaces only its (first) line or appends it; creates file and folder if
    needed. Comments, line endings, BOM and other secrets stay, also the permission list of the
    file; no backup copy. Spaces at the edge are dropped.

    Invalid name, empty value or a line break in the value: `ValueError`, the file stays.
    """
    if file is None:
        raise domain.RunImpossible(
            f"No secrets file is set in the config ({KEY}) — enter the location of a "
            "file outside the configuration folder there."
        )
    if not NAME.fullmatch(name):
        raise ValueError(
            f"Invalid secret name: “{name}” (allowed: capital letters, digits "
            "and _, starting with a letter)"
        )
    value_new = new.strip(" \t")
    if "\n" in value_new or "\r" in value_new:
        raise ValueError(f"The value for {name} contains a line break; not set.")
    if not value_new.strip():
        raise ValueError(f"The value for {name} is empty; not set.")
    path = Path(file)
    text = _text(path)
    if isinstance(text, _Defect):
        raise domain.RunImpossible(text.notice)
    bom = text.startswith(_BOM)
    lines = _lines(text.removeprefix(_BOM))
    end = next((e for _, e in lines if e), "\n")
    new_line = f"{name}={_quoted(value_new)}"
    place = next((i for i, (content, _) in enumerate(lines) if _name(content) == name), None)
    if place is None:
        if lines and not lines[-1][1]:
            lines[-1] = (lines[-1][0], end)
        lines.append((new_line, end))
    else:
        lines[place] = (new_line, lines[place][1])
    content = (_BOM if bom else "") + "".join(z + e for z, e in lines)
    os.makedirs(files.long(path.parent), exist_ok=True)
    files.write_text(path, content, permission_keep=True)
    _log.info("Secret %s changed (%s)", name, path)


# --- Reading ----------------------------------------------------------------------------------


class _Defect:
    """The file cannot be used (not UTF-8, not readable); carries the message for it."""

    def __init__(self, notice: str) -> None:
        self.notice = notice


def _text(file: File) -> str | _Defect:
    """Content of the file with BOM; empty if none is entered or present."""
    if file is None:
        return ""
    path = Path(file)
    try:
        data = files.read_bytes(path)
    except OSError as error:
        return _Defect(f"The secrets file is not readable: {path} ({log.error_text(error)})")
    if data is None:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return _Defect(
            f"The secrets file {path} is not saved as UTF-8 — save it as UTF-8 "
            '(in the editor: "Save as", encoding UTF-8); until then no secret can be read '
            "from it."
        )


def _values(file: File) -> dict[str, str]:
    text = _text(file)
    if isinstance(text, _Defect):
        raise domain.RunImpossible(text.notice)
    return _read(text)


def _read(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    seen: set[str] = set()
    for content, _ in _lines(text.removeprefix(_BOM)):
        name = _name(content)
        if name is None or name in seen:
            continue
        seen.add(name)
        find = _unquoted(content.partition("=")[2].strip())
        if find:
            values[name] = find
    return values


def _name(content: str) -> str | None:
    """Name of a line; none for a blank line, a comment or a line without `=`."""
    line = content.strip()
    if not line or line.startswith("#") or "=" not in line:
        return None
    return line.partition("=")[0].strip()


def _lines(text: str) -> list[tuple[str, str]]:
    """Lines as (content, line ending); the last has no ending if the file ends without one."""
    lines = []
    beginning = 0
    for hit in _LINE_END.finditer(text):
        lines.append((text[beginning : hit.start()], hit.group()))
        beginning = hit.end()
    if beginning < len(text):
        lines.append((text[beginning:], ""))
    return lines


def _unquoted(text: str) -> str:
    if len(text) >= 2 and text[0] == text[-1] and text[0] in _QUOTATION_MARK:
        return text[1:-1]
    return text


def _quoted(text: str) -> str:
    """A value that begins or ends with a quotation mark goes into a pair of `"`, so that reading
    returns exactly it."""
    if text.startswith(_QUOTATION_MARK) or text.endswith(_QUOTATION_MARK):
        return f'"{text}"'
    return text


def _path(file: File) -> Path | None:
    return None if file is None else Path(file)


def missing_error(missing: Missing) -> str:
    """The error text of a missing secret — English in the code: what `required` raises and what a
    caller inserts as technical reason (mail sending: entirely English in the reason)."""
    if missing.file is None:
        return (
            f"Secret {missing.name} is missing ({missing.for_what}): no secrets file is set in "
            f"the config ({KEY})."
        )
    return (
        f"Secret {missing.name} is missing from the secrets file {missing.file} "
        f"({missing.for_what}) — add the line `{missing.name}=…` there."
    )
