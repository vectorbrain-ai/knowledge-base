"""Document rules: what a single file of the case is — phase, core document, own work,
log or image — and how many documents a case counts.

Pure: paths (in the case, `/` or `\\`), dates and lists of the config come as values. Comparison
ignores case and Unicode form.
"""

import dataclasses
import re
from collections.abc import Collection, Iterable, Mapping
from datetime import datetime
from typing import Any

from vbkb import domain
from vbkb.base import rel_path_text

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)
_REL_PATH_SEPARATOR = re.compile(r"[\\/]+")

# The beginning of a text, as far as it goes to the AI and into the comparison of a series.
BEGINNING_CHAR = 4000


@_fixed
class CoreDocument:
    """A core document: `date` is the send date of a mail, otherwise the file date; `term` is the
    first term of the list that hits it, `rank` its place in the list."""

    rel_path: str
    checksum: str
    date: datetime
    term: str
    rank: int


def date_sent_or_file(entry: domain.ManifestEntry) -> datetime:
    """What counts as the date of a document: of a mail the send date, otherwise the file date."""
    return entry.date_mail or entry.date


# --- Phase ----------------------------------------------------------------------------------


def phase(rel_path: str, phases: Iterable[Mapping[str, Any]]) -> str | None:
    """Abbreviation of the first phase (in the order of the list) of which a word part stands
    in the path — without word boundaries, so also in the middle of a name and for everything
    under a folder with this word. Without a hit nothing."""
    rel_path = rel_path_text.comparable(rel_path)
    for entry in phases:
        abbreviation = entry["abbreviation"].strip()
        words = rel_path_text.comparable_words(entry["words"])
        if abbreviation and any(word in rel_path for word in words):
            return abbreviation
    return None


# --- Core documents -------------------------------------------------------------------------


def has_text(text: str | None) -> bool:
    """Whether a read text contains anything (more than whitespace)."""
    return bool(text and text.strip())


def texts(files: Iterable[domain.ManifestEntry]) -> set[str]:
    """The checksums whose content has text. An unreadable loose file stays "without text", even
    if the same content was read at another location (in an archive)."""
    files = list(files)
    return {file.checksum for file in files if file.with_text} - {
        file.checksum
        for file in files
        if file.archive is None and file.text_source is None and file.series is None
    }


def documents(files: Iterable[domain.ManifestEntry]) -> tuple[domain.ManifestEntry, ...]:
    """The documents the AI works with: counted (`tally`), with text, without series members, the
    first per content."""
    once: dict[str, domain.ManifestEntry] = {}
    for file in _with_text(files):
        once.setdefault(file.checksum, file)
    return tuple(once.values())


def core_documents(
    files: Iterable[domain.ManifestEntry], terms: Iterable[str]
) -> tuple[CoreDocument, ...]:
    """The core documents of a case in rank order: by the order of the terms, within it the newest
    first. A term hits in the file name or in the name of the direct folder. Not counted files
    (`tally`), those without text and series members are never a core document; files with equal
    content count once (the first in the rank order)."""
    items = rel_path_text.comparable_words(terms)
    find: list[CoreDocument] = []
    for file in _with_text(files):
        locations = rel_path_text.comparable_all(_members(file.rel_path)[-2:])
        rank = next(
            (
                place
                for place, word in enumerate(items)
                if any(word in location for location in locations)
            ),
            None,
        )
        if rank is not None:
            find.append(
                CoreDocument(
                    rel_path=file.rel_path,
                    checksum=file.checksum,
                    date=date_sent_or_file(file),
                    term=items[rank],
                    rank=rank,
                )
            )
    find.sort(key=lambda core: core.rel_path)
    find.sort(key=lambda core: core.date, reverse=True)
    find.sort(key=lambda core: core.rank)
    once: dict[str, CoreDocument] = {}
    for core in find:
        once.setdefault(core.checksum, core)
    return tuple(once.values())


def newest_open(
    files: Iterable[domain.ManifestEntry], terms: Iterable[str], base: Collection[str]
) -> str | None:
    """Day (ISO) of the newest core document whose checksum is not in the base."""
    cores = core_documents(files, terms)
    days = (core.date.date().isoformat() for core in cores if core.checksum not in base)
    return max(days, default=None)


def _with_text(files: Iterable[domain.ManifestEntry]) -> list[domain.ManifestEntry]:
    files = list(files)
    with_text = texts(files)
    return [f for f in tally(files) if f.series is None and f.checksum in with_text]


# --- Own work -------------------------------------------------------------------------------


def own_tasks(rel_path: str, *, folder: str, files: str, extensions: Iterable[str]) -> bool:
    """Whether a file is own work of the company (not read for the parties): under
    a folder whose name begins with `folder` (also deeply nested), a file name
    that begins with `files`, or an extension from `extensions`. Empty values never hit."""
    *folder_members, name = rel_path_text.comparable_all(_members(rel_path))
    folder = rel_path_text.comparable(folder.strip())
    files = rel_path_text.comparable(files.strip())
    extension = name.rpartition(".")[2] if "." in name else ""
    return (
        (bool(folder) and any(member.startswith(folder) for member in folder_members))
        or (bool(files) and name.startswith(files))
        or (
            bool(extension)
            and extension in {e.lstrip(".") for e in rel_path_text.comparable_words(extensions)}
        )
    )


# --- Logs and images ------------------------------------------------------------------------


def is_log(rel_path: str, words: Iterable[str]) -> bool:
    """Does the file lie under a folder whose name contains one of the word parts (also further
    up in the path)?"""
    folder = rel_path_text.comparable_all(_members(rel_path)[:-1])
    return any(
        word in member for word in rel_path_text.comparable_words(words) for member in folder
    )


def is_image(rel_path: str, names: Iterable[str]) -> bool:
    """Does the file lie under a folder whose name is exactly one of the names (whole segment,
    not part of a name)?"""
    folder = rel_path_text.comparable_all(_members(rel_path)[:-1])
    return any(name in folder for name in rel_path_text.comparable_words(names))


# --- Number of documents --------------------------------------------------------------------


def outer(rel_path: str) -> str:
    """The file on the server; for the content of an archive or a mail its outermost container."""
    return rel_path.partition(rel_path_text.ARCHIVE_SEPARATOR)[0]


def tally(
    entries: Iterable[domain.ManifestEntry], loose: Collection[str] = ()
) -> list[domain.ManifestEntry]:
    """The files that count as a document and (series members only as a series) appear in the
    document index, in the order of the input: everything loose in the case and, of each content
    that does not lie loose, one copy from an archive — the least nested, then the first
    in the path, also in the same archive (golden master). `loose`: checksums of
    loose files that stayed without result in this read (they lie in the case all the same)."""
    entries = list(entries)
    location: dict[str, str | None] = dict.fromkeys(loose)
    location.update((e.checksum, None) for e in entries if e.archive is None)
    contents = [e for e in entries if e.archive is not None and e.checksum not in location]
    for entry in sorted(contents, key=_archive_rank):
        location.setdefault(entry.checksum, entry.rel_path)
    return [e for e in entries if e.archive is None or location[e.checksum] == e.rel_path]


def count_documents(entries: Iterable[domain.ManifestEntry], loose: Collection[str] = ()) -> int:
    """Number of documents of a case: single files, all series members and the
    archive contents that appear in the index (`tally`)."""
    return len(tally(entries, loose))


def _archive_rank(entry: domain.ManifestEntry) -> tuple[int, str, str]:
    nested = entry.rel_path.count(rel_path_text.ARCHIVE_SEPARATOR)
    return nested, entry.rel_path.casefold(), entry.rel_path


# --- Helpers --------------------------------------------------------------------------------


def _members(rel_path: str) -> list[str]:
    return [member for member in _REL_PATH_SEPARATOR.split(rel_path) if member]
