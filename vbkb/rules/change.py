"""Change: whether a case must be read again, what changed between two states
and which contents lie twice in the case.

A case is due if its manifest is missing, the folder has changed (other path, other
folder time, a file added, gone, with another date or another size) or the imprint of
the
rating in the manifest differs from the current config. If the manifest holds a file
without
result, it is due only in the sweep (a missing program not in every poll).

Pure: the values of the manifest and the file list of the file store are passed in; the
rule
knows neither manifest nor file store.
"""

import dataclasses
import enum
import json
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any, Protocol

from vbkb import domain
from vbkb.base import checksum, rel_path_text
from vbkb.config import registry
from vbkb.rules import series_rule

# The lists under `read.` that the imprint names (learned terms are already in them).
READ_LIST = tuple(
    key.removeprefix("read.")
    for key, entry in registry.ENTRIES.items()
    if key.startswith("read.") and entry.type is registry.Type.ITEMS
)

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Reason(enum.StrEnum):
    """Why a case is due."""

    MANIFEST_MISSING = "manifest_missing"
    FOLDER_CHANGE = "folder_change"
    RATING_DEVIATES = "rating_deviates"
    WITHOUT_RESULT = "without_result"

    @property
    def only_in_sweep(self) -> bool:
        """A file without result alone makes the case due only in the sweep."""
        return self is Reason.WITHOUT_RESULT


class FileImage(Protocol):
    """A file as the file store lists it: path in the case, date, size."""

    @property
    def rel_path(self) -> str: ...

    @property
    def date(self) -> datetime: ...

    @property
    def size(self) -> int: ...


@_fixed
class ManifestState:
    """What the manifest says about the last read: path, folder time, file lines, paths without
    result and imprint of the rating."""

    folder_name: str
    folder_time: datetime
    files: tuple[domain.ManifestEntry, ...]
    without_result: tuple[str, ...]
    rating: Mapping[str, Any]


@_fixed
class Compare:
    """What differs between two states, by path: `new` added, `rel_path` gone,
    `replace` with other content (checksum)."""

    new: tuple[str, ...]
    rel_path: tuple[str, ...]
    replace: tuple[str, ...]


@_fixed
class Duplicate:
    """A content at several places of the case (loose, in the archive or as mail attachment)."""

    checksum: str
    rel_paths: tuple[str, ...]


# --- Due ------------------------------------------------------------------------------------


def due(
    *,
    folder_name: str,
    folder_time: datetime,
    files: Iterable[FileImage],
    manifest: ManifestState | None,
    rating: Mapping[str, Any],
) -> Reason | None:
    """Why the case must be read now, or nothing if it is unchanged.

    `folder_name`, `folder_time` and `files` are the state on the file store, `rating`
    the imprint of the current config (`rating`). Equal means exactly equal, also in
    case. Contents of archives are not on the file store and do not count.
    """
    if manifest is None:
        return Reason.MANIFEST_MISSING
    now = {file.rel_path: (file.date, file.size) for file in files}
    beforehand = {e.rel_path: (e.date, e.size) for e in manifest.files if e.archive is None}
    without = set(manifest.without_result)
    equal = (
        manifest.folder_name == folder_name
        and manifest.folder_time == folder_time
        and set(now) == set(beforehand) | without
        and all(now[rel_path] == state for rel_path, state in beforehand.items())
    )
    if not equal:
        return Reason.FOLDER_CHANGE
    if _simply(manifest.rating) != _simply(rating):
        return Reason.RATING_DEVIATES
    if without:
        return Reason.WITHOUT_RESULT
    return None


# --- Imprint of the rating ------------------------------------------------------------------


def rating(value: Callable[[str], Any]) -> dict[str, Any]:
    """The imprint of the rating from the config (`value` like `Settings.value`), in the
    form of the manifest: core document terms, archives on/off, the lists under `read.`, the
    checksum of the page shape (`dossier.page` with `dossier.header_fields`) and a checksum over
    everything. Only the checksum also counts the switch and the version of the series rule and
    the page limit of the text recognition: the fields of the manifest stay. Without header
    fields the page shape is the checksum of `dossier.page` alone, as in the manifests from
    before the header fields counted."""
    page, header = value("dossier.page"), value("dossier.header_fields")
    parts: dict[str, Any] = {
        "core_document_terms": list(value("read.core_documents")),
        "archives": bool(value("features.archives.enabled")),
        "read": {name: list(value(f"read.{name}")) for name in READ_LIST},
        "page_shape": _checksum({"page": page, "header_fields": header} if header else page),
    }
    series = {"enabled": value("read.series_enabled"), "version": series_rule.VERSION}
    further = {"series": series, "ocr_pages": value("read.ocr_pages")}
    return {**parts, "checksum": _checksum({**parts, **further})}


# --- Comparison and duplicates --------------------------------------------------------------


def compare(old: Iterable[domain.ManifestEntry], new: Iterable[domain.ManifestEntry]) -> Compare:
    """Compares two states by path; merely stored (same content) is not replaced."""
    beforehand = {entry.rel_path: entry.checksum for entry in old}
    now = {entry.rel_path: entry.checksum for entry in new}
    return Compare(
        new=tuple(rel_path for rel_path in now if rel_path not in beforehand),
        rel_path=tuple(rel_path for rel_path in beforehand if rel_path not in now),
        replace=tuple(
            rel_path
            for rel_path in now
            if rel_path in beforehand and beforehand[rel_path] != now[rel_path]
        ),
    )


def duplicates(entries: Iterable[domain.ManifestEntry]) -> tuple[Duplicate, ...]:
    """Contents that lie in more than one place — loose, as archive content or as
    mail attachment (`<mail> › <name>`); paths in the order of the entries."""
    groups: dict[str, list[str]] = {}
    for entry in entries:
        groups.setdefault(entry.checksum, []).append(entry.rel_path)
        for attachment in entry.attachments:
            rel_path = f"{entry.rel_path}{rel_path_text.ARCHIVE_SEPARATOR}{attachment.name}"
            groups.setdefault(attachment.checksum, []).append(rel_path)
    return tuple(
        Duplicate(checksum=total, rel_paths=tuple(dict.fromkeys(rel_paths)))
        for total, rel_paths in groups.items()
        if len(set(rel_paths)) > 1
    )


# --- Helpers --------------------------------------------------------------------------------


def _simply(value: Any) -> Any:
    """Mappings as `dict`, sequences as list, also nested — for comparison and JSON."""
    if isinstance(value, Mapping):
        return {key: _simply(content) for key, content in value.items()}
    if isinstance(value, (list, tuple)):
        return [_simply(content) for content in value]
    return value


def _checksum(value: Any) -> str:
    text = json.dumps(_simply(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return checksum.from_bytes(text.encode("utf-8"))
