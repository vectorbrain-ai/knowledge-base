"""Document index `_Document_Index.md`: one heading per folder, one line per file, series
as
one line.

Pure: file lines, series, keywords, facts and the values of the config come as values. Equal
inputs give the same text, also in another order.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import Any, Protocol

from vbkb import domain
from vbkb.base import clock, rel_path_text
from vbkb.render import wording
from vbkb.rules import document_rule

# The texts of the index come from the catalog (`document_index.*`); data values (tags, state, type,
# date, keywords, remarks) stand as they are.
# Keyword on every generated sheet: a data format in the memory, English in every language.
AUTOMATIC_TAG = "automatic"


def stem_folder() -> str:
    """The name of the heading for files directly in the case folder (also in the inventory)."""
    return wording.text("document_index.stem_folder")


class Period(Protocol):
    @property
    def from_(self) -> date: ...

    @property
    def until(self) -> date: ...


class Series(Protocol):
    """A series, as the manifest keeps it (`manifest.Series`); `rel_path` is its folder."""

    @property
    def rel_path(self) -> str: ...

    @property
    def count(self) -> int: ...

    @property
    def pattern(self) -> str: ...

    @property
    def period(self) -> Period: ...

    @property
    def without_text(self) -> bool: ...

    @property
    def remark(self) -> str | None: ...


def create(
    *,
    number: str | None,
    folder_name: str,
    with_dossier: bool,
    state: datetime,
    files: Iterable[domain.ManifestEntry],
    series_list: Iterable[Series],
    with_text: Collection[str],
    keywords: Mapping[str, Sequence[str]],
    facts: Mapping[str, Mapping[str, Any]],
    phases: Sequence[Mapping[str, Any]],
    group_starting_at: int,
    group_names: int,
    tag: str,
    loose: Collection[str] = (),
) -> str:
    """The text of `_Document_Index.md`.

    `files`: all file lines of the manifest (series members and archive contents that also
    lie
    loose or in another archive are missing from the index: `document_rule.tally`); `loose`:
    checksums of loose files without result in this read; `with_text`: checksums with
    readable
    text; `keywords`: per checksum the keywords, an empty list means "the AI found none",
    if it is missing, it is still open; `facts`: per checksum the stored facts, only for the
    number of documents without any in the header; if they are missing, the document was not
    asked and does not count. `with_dossier`: link to `[[_Project]]` (free folders
    have no dossier).
    """
    folder: dict[str, _Folder] = {}
    figure = dict.fromkeys(
        ("files", "with", "ai_without", "open", "without_facts", "without_text"), 0
    )
    for file in document_rule.tally(files, loose):
        if file.series is not None:
            continue
        rel_path, name = _folder_and_name(file)
        entry = folder.setdefault(rel_path, _Folder())
        figure["files"] += 1
        if file.checksum not in with_text:
            figure["without_text"] += 1
            entry.without_text.append((name, file))
            continue
        keyword = keywords.get(file.checksum)
        if keyword is None:
            figure["open"] += 1
        elif keyword:
            figure["with"] += 1
        else:
            figure["ai_without"] += 1
        was_read = facts.get(file.checksum)
        # Left out by the AI (`{}`) or answered without a find (every field empty)
        if was_read is not None and not any(was_read.values()):
            figure["without_facts"] += 1
        entry.with_text.append((name, _line(name, file, keyword, phases)))
    series_list = list(series_list)
    for series in series_list:
        folder.setdefault(series.rel_path, _Folder()).series_list.append(series)

    tags = [*([tag] if tag else []), "document_index", AUTOMATIC_TAG]
    title = " — ".join(part for part in (number, folder_name) if part)
    text = wording.text
    header = [
        "---",
        "tags: [" + ", ".join(tags) + "]",
        "---",
        "# " + text("document_index.title", title=title),
    ]
    if with_dossier:
        header.append("[[_Project]]")
    figures = [
        text("document_index.figure.files", count=figure["files"]),
        text("document_index.figure.series_list", count=len(series_list)),
        text("document_index.figure.with", count=figure["with"]),
    ]
    if figure["ai_without"]:
        figures.append(text("document_index.figure.ai_without", count=figure["ai_without"]))
    figures.append(text("document_index.figure.open", count=figure["open"]))
    if figure["without_facts"]:
        figures.append(text("document_index.figure.without_facts", count=figure["without_facts"]))
    figures.append(text("document_index.figure.without_text", count=figure["without_text"]))
    header += [
        "",
        text("document_index.hint"),
        text("document_index.state", time=clock.time_fact(state)),
        " · ".join(figures),
    ]
    blocks = ["\n".join(header)]
    for rel_path in sorted(folder, key=_folder_key):
        lines = folder[rel_path].lines(group_starting_at, group_names)
        blocks.append(f"## {rel_path or stem_folder()}\n" + "\n".join(lines))
    return "\n\n".join(blocks) + "\n"


class _Folder:
    """The lines of a folder, collected; ordered only when output."""

    def __init__(self) -> None:
        self.with_text: list[tuple[str, str]] = []
        self.without_text: list[tuple[str, domain.ManifestEntry]] = []
        self.series_list: list[Series] = []

    def lines(self, group_starting_at: int, group_names: int) -> list[str]:
        """Files with text, then single ones without text, then collective lines per extension,
        then series;
        within by name (case irrelevant)."""
        lines = [line for _, line in sorted(self.with_text, key=lambda z: _key(z[0]))]
        groups: dict[str, list[str]] = {}
        for name, file in self.without_text:
            if file.remark is None and file.extension:
                groups.setdefault(file.extension.casefold(), []).append(name)
        groups = {
            e: n for e, n in groups.items() if group_starting_at > 0 and len(n) >= group_starting_at
        }
        grouped = {name for names in groups.values() for name in names}
        single = []
        for name, file in self.without_text:
            if file.remark is not None or name not in grouped:
                remark = f" · {file.remark}" if file.remark else ""
                without_text = wording.text("document_index.without_text")
                single.append((name, f"- {name} — {without_text}{remark}"))
        lines += [line for _, line in sorted(single, key=lambda z: _key(z[0]))]
        for extension in sorted(groups):
            names = sorted(groups[extension])
            shown = ", ".join(names[:group_names])
            if len(names) > group_names:
                shown = wording.text("document_index.group_more", names=shown)
            group = wording.text(
                "document_index.group", count=len(names), extension=extension, names=shown
            )
            lines.append(f"- {group}")
        for series in sorted(self.series_list, key=lambda s: (_key(s.pattern), s.count)):
            lines.append(series_line(series))
        return lines


def series_line(series: Series) -> str:
    """`- Series: <pattern> — <n> files · <from> – <to>`, plus "without text" and the remark."""
    files = "document_index.file" if series.count == 1 else "document_index.files"
    parts = [
        wording.text(files, count=series.count),
        f"{series.period.from_.isoformat()} – {series.period.until.isoformat()}",
    ]
    if series.without_text:
        parts.append(wording.text("document_index.without_text"))
    if series.remark:
        parts.append(series.remark)
    series_name = wording.text("document_index.series", pattern=series.pattern)
    return f"- {series_name} — " + " · ".join(parts)


def _line(
    name: str,
    file: domain.ManifestEntry,
    keyword: Sequence[str] | None,
    phases: Sequence[Mapping[str, Any]],
) -> str:
    parts = [file.kind, document_rule.date_sent_or_file(file).date().isoformat()]
    phase = document_rule.phase(file.rel_path, phases)
    if phase:
        parts.append(phase)
    if keyword is not None:
        parts.append(
            ", ".join(keyword) if keyword else wording.text("document_index.without_keywords")
        )
    if file.remark:
        parts.append(file.remark)
    return f"- {name} — " + " · ".join(parts)


def _folder_and_name(file: domain.ManifestEntry) -> tuple[str, str]:
    """Folder of the heading and displayed name (always only the file name). An archive content
    stands under `<archive> › <folder in the archive>`, directly in the archive at the
    folder of the archive."""
    if file.archive is None:
        return file.rel_path.rpartition("/")[0], file.name
    archive, _, inside = file.rel_path.rpartition(rel_path_text.ARCHIVE_SEPARATOR)
    folder_inside, _, name = inside.rpartition("/")
    if folder_inside:
        return f"{archive}{rel_path_text.ARCHIVE_SEPARATOR}{folder_inside}", name
    return archive.rpartition("/")[0], name


def _key(text: str) -> tuple[str, str]:
    return text.casefold(), text


def _folder_key(rel_path: str) -> tuple[bool, str, str]:
    return (rel_path != "", *_key(rel_path))
