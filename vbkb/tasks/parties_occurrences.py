"""Occurrences for the parties: postal codes with place and mail addresses in the read text, each
with its surroundings, plus the header data of the mails.

The text of all passed files is searched (the whole stock of the case, not just the new part),
except the company's own work. Hits whose surroundings touch in a file become one excerpt with
all anchors. The same block in several files (such as the address block from many plan headers)
becomes one occurrence: it names the first file, counts all instances and lists the other files
as further places, with the newest date. A block is the same if the lines of the hits and the
two lines before each (usually name and street) are the same.

The mail headers (sender, subject, date) come from the fields of the mails, oldest first. An
empty list means "searched, nothing found"; if the building block is off, there is nothing
(`None`).
"""

import dataclasses
import re
from collections.abc import Iterable
from datetime import date, datetime

from vbkb import domain
from vbkb.config import settings
from vbkb.rules import document_rule
from vbkb.storage import manifest

MAIL = "mail"
POSTAL_CODE = "postal_code"

# Part before the @: at most 64 characters, no whitespace, so it cannot run across a paragraph.
MAIL_EXPRESSION = r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63})+"
_MAIL_ADDRESS = re.compile(MAIL_EXPRESSION)
# Place name after the postal code: one capitalized word with a cap, never across a line.
_LOCATION_NAME = r"[ \t]+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]{1,40}"
_WHITESPACE = re.compile(r"\s+")
_LINE_BEFOREHAND = 2

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Values:
    """What the search needs from the config.

    `context_char`: surroundings before and after a hit. `postal_code_pattern`: the postal code as
    a regular expression; empty means "no postal code anchor". `without_own_tasks` switches off the
    exclusion of own work if false.
    """

    enabled: bool
    context_char: int
    postal_code_pattern: str
    mail_extensions: tuple[str, ...]
    own_tasks_folder: str
    own_tasks_files: str
    own_tasks_extensions: tuple[str, ...]
    without_own_tasks: bool = True


def values(
    round_: settings.Settings, *, enabled: bool, context_char: int, postal_code_pattern: str
) -> Values:
    """The values of the round; switch, surroundings and postal code pattern of the building block
    come from the caller."""
    return Values(
        enabled=enabled,
        context_char=context_char,
        postal_code_pattern=postal_code_pattern,
        mail_extensions=tuple(round_.value("read.mail_extensions")),
        own_tasks_folder=round_.value("read.own_tasks_folder"),
        own_tasks_files=round_.value("read.own_tasks_files"),
        own_tasks_extensions=tuple(round_.value("read.own_tasks_extensions")),
    )


def find(
    files: Iterable[tuple[domain.ManifestEntry, str | None]], *, values: Values
) -> manifest.Occurrences | None:
    """Occurrences and mail headers over the files (manifest entry, read text or `None`),
    independent of their order; `None` if the building block is off."""
    if not values.enabled:
        return None
    char = values.context_char
    if type(char) is not int or char < 0:
        raise ValueError(f"Context of an occurrence must be a number from 0: {char!r}")
    pattern = _pattern(values.postal_code_pattern)
    mail_extensions = {e.strip().lstrip(".").casefold() for e in values.mail_extensions}
    blocks: dict[tuple[str, ...], _Block] = {}
    mail_headers: list[manifest.MailHeader] = []
    for entry, text in sorted(files, key=lambda pair: pair[0].rel_path):
        if values.without_own_tasks and document_rule.own_tasks(
            entry.rel_path,
            folder=values.own_tasks_folder,
            files=values.own_tasks_files,
            extensions=values.own_tasks_extensions,
        ):
            continue
        is_mail = entry.extension.lstrip(".").casefold() in mail_extensions
        if is_mail:
            mail_headers.append(
                manifest.MailHeader(
                    rel_path=entry.rel_path,
                    sender=entry.sender,
                    subject=entry.subject,
                    date=entry.date_mail,
                )
            )
        if not text:
            continue
        date = _date(entry, is_mail)
        for excerpt in _excerpts(text, pattern, char):
            block = blocks.get(excerpt.key)
            if block is None:
                blocks[excerpt.key] = _Block(entry, excerpt, date)
            else:
                block.additionally(entry.rel_path, date)
    mail_headers.sort(
        key=lambda header: (header.date is None, header.date or datetime.min, header.rel_path)
    )
    return manifest.Occurrences(
        occurrences=tuple(block.occurrence() for block in blocks.values()),
        mail_header_data=tuple(mail_headers),
    )


# --- Excerpts of a file ------------------------------------------------------------------------


@_fixed
class _Hit:
    beginning: int
    end: int
    anchor: str


@_fixed
class _Excerpt:
    text: str
    anchor: tuple[str, ...]
    key: tuple[str, ...]


def postal_code_expression(postal_code_pattern: str) -> str:
    """What is searched for a postal code: the pattern of the config, no digit before or after it,
    then the name of a place."""
    return rf"(?<!\d)(?:{postal_code_pattern})(?!\d){_LOCATION_NAME}"


def _pattern(postal_code_pattern: str) -> re.Pattern[str] | None:
    if not postal_code_pattern.strip():
        return None
    return re.compile(postal_code_expression(postal_code_pattern))


def _hit(text: str, postal_code: re.Pattern[str] | None) -> list[_Hit]:
    hit = [
        _Hit(beginning=t.start(), end=t.end(), anchor=MAIL) for t in _MAIL_ADDRESS.finditer(text)
    ]
    if postal_code is not None:
        hit += [
            _Hit(beginning=t.start(), end=t.end(), anchor=POSTAL_CODE)
            for t in postal_code.finditer(text)
        ]
    return sorted(hit, key=lambda t: (t.beginning, t.end))


def _excerpts(text: str, postal_code: re.Pattern[str] | None, char: int) -> list[_Excerpt]:
    """One excerpt per group of hits whose surroundings touch."""
    groups: list[list[_Hit]] = []
    for hit in _hit(text, postal_code):
        if groups and hit.beginning - char <= groups[-1][-1].end + char:
            groups[-1].append(hit)
        else:
            groups.append([hit])
    excerpts = []
    for group in groups:
        beginning = max(0, group[0].beginning - char)
        end = max(t.end for t in group) + char
        excerpts.append(
            _Excerpt(
                text=text[beginning:end].strip(),
                anchor=tuple(sorted({t.anchor for t in group})),
                key=tuple(sorted({_core(text, t) for t in group})),
            )
        )
    return excerpts


def _core(text: str, hit: _Hit) -> str:
    """The line of the hit and the two non-empty lines before it, ignoring differences in
    whitespace and case: by this the same block is recognized in other files."""
    line_beginning = text.rfind("\n", 0, hit.beginning) + 1
    line_end = text.find("\n", hit.end)
    line = text[line_beginning : len(text) if line_end < 0 else line_end]
    beforehand = [z for z in text[:line_beginning].split("\n") if z.strip()][-_LINE_BEFOREHAND:]
    return "\n".join(_WHITESPACE.sub(" ", z).strip().casefold() for z in (*beforehand, line))


def _date(entry: domain.ManifestEntry, is_mail: bool) -> date:
    if is_mail and entry.date_mail is not None:
        return entry.date_mail.date()
    return entry.date.date()


# --- Merging across files ----------------------------------------------------------------------


class _Block:
    """A block as it was found first, with all further instances."""

    def __init__(self, entry: domain.ManifestEntry, excerpt: _Excerpt, date: date):
        self.entry = entry
        self.excerpt = excerpt
        self.date = date
        self.count = 1
        self.further: list[str] = []

    def additionally(self, rel_path: str, date: date) -> None:
        self.count += 1
        self.date = max(self.date, date)
        if rel_path != self.entry.rel_path and rel_path not in self.further:
            self.further.append(rel_path)

    def occurrence(self) -> manifest.Occurrence:
        return manifest.Occurrence(
            rel_path=self.entry.rel_path,
            name=self.entry.name,
            date=self.date,
            anchor=self.excerpt.anchor,
            text=self.excerpt.text,
            count=self.count,
            further_occurrence_locations=tuple(self.further),
        )
