"""What people write on the dossier: read, never overwrite; create templates only exclusively.

`_Notes.md` and `_Parts\\further.md` belong to the staff. The program only reads them; it may
create only the note template of a new dossier and the placeholder `_Folder.md` per
subfolder, and only if the file is missing — an existing one stays byte for byte as it is.

The notes become entries: each line `- YYYY-MM-DD HH:MM <who>: <text>` in the open block and
in the block of changes taken over is a change, the remaining lines of a block together are one
note without a date, each heading `## YYYY-MM-DD` is a day note. The caller passes the names of
the blocks and the end mark in its language (`Blocks`); only these are recognised. The checksum
of an entry depends only on its content, not on the block: whoever moves a change to the block
taken over does not turn it into a new entry.
"""

import dataclasses
import re
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from vbkb.base import checksum, clock, files
from vbkb.storage import dossier_parts

NOTES = "_Notes.md"
FURTHER = "further.md"
PLACEHOLDER = "_Folder.md"

CHANGE = "change"
DAY_NOTE = "day_note"
NOTE = "note"

_HEADING = re.compile(r"(#{1,2})\s+(.*?)\s*")
# The time with ":" or "." (Finnish Windows writes 14.05).
_LINE = re.compile(r"-\s+(\d{4}-\d{2}-\d{2} \d{2}[:.]\d{2})\s+([^:]+?)\s*:\s+(.+?)\s*")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_ENUMERATE = re.compile(r"^[-*]\s+")

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Blocks:
    """The headings of the blocks in `_Notes.md` and the end mark, in the caller's language.

    `open` is the block of open changes, `adopt` the block of changes taken over, `end` the line
    that closes the open block.
    """

    open: str
    adopt: str
    end: str


@_fixed
class Entry:
    """An entry from the notes.

    `type` is `change`, `day_note` or `note`. Only a change has `time` and `author`; `date` is its
    day or the day of the day note, empty for a note. `adopt` says whether the entry is in the
    block of changes taken over.
    """

    type: str
    time: datetime | None
    date: date | None
    author: str | None
    text: str
    adopt: bool
    checksum: str


@_fixed
class NoteDocument:
    """An entry as a pseudo-document for keywords and facts (without file time)."""

    rel_path: str
    checksum: str
    text: str


# --- read -------------------------------------------------------------------------------------


def note_read(dossier: Path, blocks: Blocks) -> tuple[Entry, ...]:
    """The entries from `_Notes.md` in the order of the file; without the file none.

    Only the blocks named in `blocks` are recognised. A file that is not readable is an
    `OSError`, never "empty".
    """
    text = files.read_human_text(Path(dossier) / NOTES)
    if text is None:
        return ()
    return tuple(_split(text, blocks))


def further_read(dossier: Path) -> str | None:
    """The free text of the people under `_Parts\\further.md`; `None` if it does not exist."""
    return files.read_human_text(dossier_parts.parts_folder(dossier) / FURTHER)


def as_documents(entries: Iterable[Entry]) -> tuple[NoteDocument, ...]:
    """The entries as pseudo-documents, one per checksum (the first one counts)."""
    documents: dict[str, NoteDocument] = {}
    for entry in entries:
        if entry.checksum not in documents:
            documents[entry.checksum] = NoteDocument(
                rel_path=_rel_path(entry), checksum=entry.checksum, text=entry.text
            )
    return tuple(documents.values())


def _rel_path(entry: Entry) -> str:
    if entry.type == CHANGE and entry.time is not None:
        return f"{NOTES} (change {entry.time:%Y-%m-%d %H:%M}, {entry.author})"
    if entry.type == DAY_NOTE and entry.date is not None:
        return f"{NOTES} (day note {entry.date:%Y-%m-%d})"
    return f"{NOTES} (note without date)"


def _split(text: str, blocks: Blocks) -> list[Entry]:
    entries: list[Entry] = []
    block: str | None = None  # blocks.open, blocks.adopt or None
    free_form: list[str] = []
    day: date | None = None
    day_line: list[str] = []

    def finalize() -> None:
        nonlocal block, day
        if free_form:
            entries.append(_note("\n".join(free_form), block == blocks.adopt))
            free_form.clear()
        if day is not None:
            content = "\n".join(day_line).strip()
            if content:
                entries.append(_day_note(day, content))
            day_line.clear()
        block, day = None, None

    for line in text.split("\n"):
        heading = _HEADING.fullmatch(line)
        if heading is not None:
            finalize()
            if len(heading.group(1)) == 2:
                title = heading.group(2)
                if title in (blocks.open, blocks.adopt):
                    block = title
                else:
                    day = _day(title)
            continue
        if day is not None:
            day_line.append(line)
            continue
        if block is None:
            continue
        content = line.strip()
        if content == blocks.end:
            finalize()
            continue
        if not content:
            continue
        change = _change(content, block == blocks.adopt)
        if change is not None:
            entries.append(change)
        else:
            free_form.append(_ENUMERATE.sub("", content, count=1))
    finalize()
    return entries


def _change(line: str, adopt: bool) -> Entry | None:
    hit = _LINE.fullmatch(line)
    if hit is None:
        return None
    try:
        moment = datetime.strptime(hit.group(1).replace(".", ":"), "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    author, text = hit.group(2), hit.group(3)
    return Entry(
        type=CHANGE,
        time=moment,
        date=moment.date(),
        author=author,
        text=text,
        adopt=adopt,
        checksum=_total(CHANGE, clock.time_fact(moment), author, text),
    )


def _day_note(day: date, text: str) -> Entry:
    return Entry(
        type=DAY_NOTE,
        time=None,
        date=day,
        author=None,
        text=text,
        adopt=False,
        checksum=_total(DAY_NOTE, day.isoformat(), "", text),
    )


def _note(text: str, adopt: bool) -> Entry:
    return Entry(
        type=NOTE,
        time=None,
        date=None,
        author=None,
        text=text,
        adopt=adopt,
        checksum=_total(NOTE, "", "", text),
    )


def _day(title: str) -> date | None:
    if not _DAY.fullmatch(title):
        return None
    try:
        return date.fromisoformat(title)
    except ValueError:
        return None


def _total(kind: str, when: str, who: str, text: str) -> str:
    return checksum.from_bytes(
        "\n".join((kind, when, who, text)).encode("utf-8", "backslashreplace")
    )


# --- create templates exclusively -------------------------------------------------------------


def template_create(dossier: Path, number: str | None, name: str | None, word: str) -> bool:
    """Creates `_Notes.md` of a new dossier if it is missing; an existing one stays (`False`).
    `word` is the word for "notes" the caller took from its language."""
    title = " ".join(part for part in (number, name) if part)
    return files.create(Path(dossier) / NOTES, f"# {word} – {title}\n[[_Project]]\n")


def placeholder_content(text: str) -> str:
    """The content of `_Folder.md` for the placeholder text the caller took from its language."""
    return text + "\n"


def placeholder_create(folder: Path, text: str) -> bool:
    """Creates `_Folder.md` with the placeholder text of the caller in a subfolder of the dossier
    if it is missing (otherwise `False`)."""
    return files.create(Path(folder) / PLACEHOLDER, placeholder_content(text))
