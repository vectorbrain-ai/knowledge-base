"""Full-text sheets (analyses) in the dossier: `<dossier>\\<subfolder>\\Analysis_<file with
extension>.md`.

A file `a/b/x.pdf` of the case has its analysis in `<dossier>\\a\\b\\Analysis_x.pdf.md`
(extension stays), the content `c/y.pdf` of an archive `a/b/x.zip` in
`<dossier>\\a\\b\\Analysis_x.zip › c › y.pdf.md`.
The header carries `type: deep_scan`, the source, type and
origin of the text, the time of reading and the checksum of the source file. For an
unreadable
file a placeholder with `reason:` in the header stands instead of the full text; this
module is
given its sentence with the note. Writing is atomic and always whole; it does not create
folders (the subfolders of the dossier belong to `dossier_sheets`).

Only what has a header with `type: deep_scan` is replaced or deleted: analyses created by hand,
files without a header or in another character set and everything else in the dossier stay.
"""

import contextlib
import errno
import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb.base import clock, files, log, rel_path_text
from vbkb.storage import dossier_sheets

TYPE = "deep_scan"
PREFIX = "Analysis_"
EXTENSION = ".md"
REASONS = ("environment", "crashed", "timeout", "error")
_NAME = re.compile(rf"{PREFIX}(.+)\.md", re.DOTALL)
_SCANNED_AT = re.compile(r"^scanned_at: .*$", re.MULTILINE)
_APOSTROPHE = re.compile(r"`+")
_EXCEPT = frozenset({"_Parts"})

_log = log.logger(__name__)


@dataclass(frozen=True)
class Analysis:
    """An existing analysis of the program: path of the source file in the case and location
    of the file; from its header the checksum of the source file and, only for a placeholder,
    the reason."""

    rel_path: str
    path: Path
    source_hash: str | None = field(default=None, compare=False)
    reason: str | None = field(default=None, compare=False)


def path(dossier_folder: Path, rel_path: str) -> Path:
    """Location of the analysis for the file `rel_path` of the case, for the content of an archive
    or a mail next to that of its container; an invalid path is `ValueError`. A name that had to
    be cleaned or cut carries a piece of checksum and so stays different from others. Two files
    share an analysis only if their names differ in nothing but `/` and the separator
    (`a.zip › b.zip/c.pdf`, `a.zip › b.zip › c.pdf`) or, on Windows, in case."""
    outer, separator, inside = rel_path.partition(rel_path_text.ARCHIVE_SEPARATOR)
    subfolder, slash, file = outer.rpartition("/")
    if file in ("", ".", ".."):
        raise ValueError(f"not a file of the case: {rel_path!r}")
    folder = dossier_sheets.unit(dossier_folder, subfolder) if slash else Path(dossier_folder)
    name = f"{PREFIX}{file}{separator}{inside.replace('/', separator)}{EXTENSION}"
    return folder / rel_path_text.own_name(name, rel_path, EXTENSION)


def write(
    dossier_folder: Path,
    *,
    title: str,
    source_label: str,
    full_text_heading: str,
    rel_path: str,
    kind: str,
    text_source: str,
    truncated: bool,
    scanned_at: datetime,
    source_hash: str,
    full_text: str,
    warning: str | None = None,
    case_page: bool = True,
) -> bool:
    """Writes the analysis with full text; an existing one (also a placeholder) is replaced
    completely, or stays untouched (`False`) if only the time of reading would change. A sheet of
    a person under this name stays too (`False`), with a warning in the log. `warning` stands as a
    callout before the full text. `case_page`: whether the link to the case page is there (not for
    a free folder)."""
    header = [
        ("type", TYPE),
        ("source", _text(rel_path)),
        ("kind", kind),
        ("text_source", text_source),
        ("truncated", "true" if truncated else "false"),
        ("scanned_at", clock.time_fact(scanned_at)),
        ("source_hash", source_hash),
        ("tags", "[company, deep_scan]"),
    ]
    fence = "`" * max(3, _longest_apostrophe_run(full_text) + 1)
    section = [f"## {full_text_heading}", "", fence, full_text, fence]
    location = path(dossier_folder, rel_path)
    text = _sheet(header, title, source_label, warning, section, case_page)
    return _store(location, _old_text(location), text)


def placeholder_write(
    dossier_folder: Path,
    *,
    title: str,
    source_label: str,
    rel_path: str,
    kind: str | None,
    scanned_at: datetime,
    source_hash: str,
    reason: str,
    sentence: str,
    case_page: bool = True,
) -> bool:
    """Writes the placeholder for an unreadable file; `sentence` is the whole text below it,
    `case_page` as for `write`.

    The existing file stays untouched (`False`) if only the time of reading would change, or if
    it is an analysis with full text of the same content or, as for `write`, one of a person.
    """
    if reason not in REASONS:
        raise ValueError(f"not a placeholder reason: {reason!r}")
    header = [("type", TYPE), ("source", _text(rel_path))]
    if kind is not None:
        header.append(("kind", kind))
    header += [
        ("reason", reason),
        ("scanned_at", clock.time_fact(scanned_at)),
        ("source_hash", source_hash),
        ("tags", "[company, deep_scan]"),
    ]
    location = path(dossier_folder, rel_path)
    old = _old_text(location)
    present = _header(old) or {}
    same_content = present.get("type") == TYPE and present.get("source_hash") == source_hash
    if same_content and "reason" not in present:
        return False
    return _store(location, old, _sheet(header, title, source_label, None, [sentence], case_page))


def header_read(dossier_folder: Path, rel_path: str) -> dict[str, Any] | None:
    """The fields in the header of the analysis for `rel_path`; `None` without a file, `{}`
    without a header.

    Values: `"…"` as text without quotes, `true`/`false` as a truth value, `[a, b]` as a
    list,
    everything else as text. An unreadable file is an `OSError`, never "empty".
    """
    return _header(files.read_text(path(dossier_folder, rel_path)))


def existing_one(dossier_folder: Path, *, skipped: list[Path] | None = None) -> list[Analysis]:
    """All analyses of the program in the dossier (without `_Parts`), ordered by location.

    Listed is only what has `type: deep_scan` and a source in the header and lies exactly
    at the
    location that this source yields; everything else does not belong to this module.

    An unreadable file is an `OSError`. With `skipped`, a file that alone is unreadable (other
    character set, locked) goes into that list instead; every other error still goes out.
    """
    find = []
    for file in sorted(_files(Path(dossier_folder))):
        if not _NAME.fullmatch(file.name):
            continue
        try:
            header = _header(files.read_text(file))
        except OSError as error:
            if skipped is None or not (
                isinstance(error, PermissionError) or error.errno == errno.EILSEQ
            ):
                raise
            skipped.append(file)
            continue
        source = None if header is None else header.get("source")
        if header and header.get("type") == TYPE and isinstance(source, str):
            with contextlib.suppress(ValueError):
                if path(dossier_folder, source) == file:
                    find.append(
                        Analysis(
                            rel_path=source,
                            path=file,
                            source_hash=header.get("source_hash"),
                            reason=header.get("reason"),
                        )
                    )
    return find


def delete(dossier_folder: Path, rel_path: str) -> bool:
    """Deletes the analysis for `rel_path` if it carries `type: deep_scan`; otherwise `False`."""
    location = path(dossier_folder, rel_path)
    header = _header(_old_text(location))
    if not header or header.get("type") != TYPE:
        return False
    try:
        os.remove(files.long(location))
    except FileNotFoundError:
        return False
    return True


# --- Layout and header ----------------------------------------------------------------------


def _sheet(
    header: list[tuple[str, str]],
    title: str,
    source_label: str,
    warning: str | None,
    section: list[str],
    case_page: bool = True,
) -> str:
    source = source_label + (" · [[_Project]]" if case_page else "")
    lines = ["---", *(f"{field}: {value}" for field, value in header), "---", ""]
    lines += [f"# {title}", "", source, ""]
    if warning:
        lines += [f"> [!warning] {warning}", ""]
    return "\n".join([*lines, *section]) + "\n"


def _old_text(location: Path) -> str | None:
    """The existing file; empty if it is in another character set: the program writes only UTF-8,
    so it counts as one of a person. Locked is an `OSError`."""
    try:
        return files.read_text(location)
    except files.Unreadable as error:
        if error.errno != errno.EILSEQ:
            raise
        return ""


def _store(location: Path, old: str | None, text: str) -> bool:
    if old is not None and _header(old).get("type") != TYPE:
        _log.warning("%s is not from the program and stays; no full text is stored there", location)
        return False
    text = text.encode("utf-8", "backslashreplace").decode()  # a lone surrogate as in the file
    if old is not None and _without_moment(old) == _without_moment(text):
        return False
    files.write_text(location, text)
    return True


def _text(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _longest_apostrophe_run(text: str) -> int:
    return max((len(run) for run in _APOSTROPHE.findall(text)), default=0)


def _without_moment(text: str) -> str:
    return _SCANNED_AT.sub("scanned_at: ", text, count=1)  # the full text may hold such a line


def _files(folder: Path) -> list[Path]:
    try:
        with os.scandir(files.long(folder)) as entries:
            items = [(e.name, e.is_dir()) for e in entries]
    except FileNotFoundError:
        return []
    find = []
    for name, is_folder in items:
        if not is_folder:
            find.append(folder / name)
        elif name not in _EXCEPT:
            find += _files(folder / name)
    return find


def _header(text: str | None) -> dict[str, Any] | None:
    if text is None:
        return None
    lines = text.split("\n")
    if not lines or lines[0].rstrip() != "---":
        return {}
    header: dict[str, Any] = {}
    for line in lines[1:]:
        if line.rstrip() == "---":
            return header
        name, separator, value = line.partition(":")
        if separator and name.strip() and not line[:1].isspace():
            header[name.strip()] = _value(value.strip())
    return {}


def _value(text: str) -> Any:
    if len(text) >= 2 and text[0] == text[-1] == '"':
        try:
            return json.loads(text)
        except ValueError:
            return text[1:-1]
    if text in ("true", "false"):
        return text == "true"
    if text.startswith("[") and text.endswith("]"):
        return [part.strip() for part in text[1:-1].split(",") if part.strip()]
    return text
