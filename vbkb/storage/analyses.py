"""Analyses of the deep scan in the dossier: `<dossier>\\<subfolder>\\Analysis_<file with
extension>.md`.

A file `a/b/x.pdf` of the case has its analysis in `<dossier>\\a\\b\\Analysis_x.pdf.md`
(extension
stays, the name is not cleaned). The header carries `type: deep_scan`, the source, type
and
origin of the text, the time of the scan and the checksum of the source file. For an
unreadable
file a placeholder with `reason:` in the header stands instead of the full text; this
module is
given its sentence with the note. Writing is atomic and always whole; it does not create
folders (the subfolders of the dossier belong to `dossier_sheets`).

Only what has a header with `type: deep_scan` is deleted: analyses created by hand,
files
without a header and everything else in the dossier are unknown to this module.
"""

import contextlib
import errno
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb.base import clock, files
from vbkb.storage import dossier_sheets

TYPE = "deep_scan"
PREFIX = "Analysis_"
EXTENSION = ".md"
REASONS = ("environment", "crashed", "timeout", "error")
_NAME = re.compile(rf"{PREFIX}(.+)\.md", re.DOTALL)
_SCANNED_AT = re.compile(r"^scanned_at: .*$", re.MULTILINE)
_APOSTROPHE = re.compile(r"`+")
_EXCEPT = frozenset({"_Parts"})


@dataclass(frozen=True)
class Analysis:
    """An existing analysis of the deep scan: path of the source file in the case and location
    of the file."""

    rel_path: str
    path: Path


def path(dossier_folder: Path, rel_path: str) -> Path:
    """Location of the analysis for the file `rel_path` of the case; an invalid path is
    `ValueError`."""
    file = dossier_sheets.unit(dossier_folder, rel_path)
    return file.parent / f"{PREFIX}{file.name}{EXTENSION}"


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
) -> None:
    """Writes the analysis with full text completely anew; an existing one (also a
    placeholder) is
    replaced. A warning stands as a callout before the full text. `case_page`: whether the
    link to
    the case page is there (not for a free folder)."""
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
    _store(
        dossier_folder,
        rel_path,
        _sheet(header, title, source_label, warning, section, case_page),
    )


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

    If header (except the time) and text are equal to the existing file, it stays
    untouched (`False`): a placeholder is not rewritten every round.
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
    text = _sheet(header, title, source_label, None, [sentence], case_page)
    location = path(dossier_folder, rel_path)
    old = files.read_text(location)
    if old is not None and _without_moment(old) == _without_moment(text):
        return False
    files.write_text(location, text)
    return True


def header_read(dossier_folder: Path, rel_path: str) -> dict[str, Any] | None:
    """The fields in the header of the analysis for `rel_path`; `None` without a file, `{}`
    without a header.

    Values: `"…"` as text without quotes, `true`/`false` as a truth value, `[a, b]` as a
    list,
    everything else as text. An unreadable file is an `OSError`, never "empty".
    """
    return _header(files.read_text(path(dossier_folder, rel_path)))


def existing_one(dossier_folder: Path, *, skipped: list[Path] | None = None) -> list[Analysis]:
    """All analyses of the deep scan in the dossier (without `_Parts`), ordered by location.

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
                    find.append(Analysis(rel_path=source, path=file))
    return find


def delete(dossier_folder: Path, rel_path: str) -> bool:
    """Deletes the analysis for `rel_path` if it carries `type: deep_scan`; otherwise `False`."""
    header = header_read(dossier_folder, rel_path)
    if not header or header.get("type") != TYPE:
        return False
    try:
        os.remove(files.long(path(dossier_folder, rel_path)))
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


def _store(dossier_folder: Path, rel_path: str, text: str) -> None:
    files.write_text(path(dossier_folder, rel_path), text)


def _text(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _longest_apostrophe_run(text: str) -> int:
    return max((len(run) for run in _APOSTROPHE.findall(text)), default=0)


def _without_moment(text: str) -> str:
    return _SCANNED_AT.sub("scanned_at: ", text)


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
