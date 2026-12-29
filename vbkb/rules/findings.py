"""Contradictions and unclear places in the documents of a dossier, each with its evidence.

An entry is recognized by its values and a shared document, not by its wording. In doubt it is a
new one: an entry shown twice is quickly settled, one that is lost misleads.

Nothing here removes an entry from the list.

People settle an entry with a line in the notes that begins with its id in brackets (`Kind`). That
line is stored nowhere else: whether an entry is open is computed from list and notes (`state`).

Pure: the content of the file is passed in and returned.
"""

import dataclasses
import enum
import json
import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from datetime import date, datetime
from typing import Any, Protocol, TypeVar

from vbkb.base import checksum
from vbkb.rules import facts_list

CONTRADICTION = "contradiction"
UNCLEAR = "unclear"

_COUNT_PLACES = {CONTRADICTION: 2, UNCLEAR: 1}
_ID_LENGTH = 6
# At least one letter: digits alone in brackets are a case number.
_ID = re.compile(rf"(?=[0-9]*[a-f])[0-9a-f]{{{_ID_LENGTH}}}")
_MARK = re.compile(rf"\s*\[({_ID.pattern})([-?]?)\]\s*")
# The AI also translates the word before the number: "Dokument 5", "Nr. 5", "n.º 5", "#5".
_DOCUMENT_NUMBER = re.compile(r"(?:[^\W\d_]+(?:\s+|[.°]º?\s*)|[#№]\s*)?([0-9]{1,6})")
_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}", re.ASCII)
_DAY = re.compile(r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})", re.ASCII)
_CURRENCY = re.compile(r"€|eur", re.IGNORECASE)
_AMOUNT = re.compile(r"\d+\.\d{2}")
# "1,200" is a thousand in English, and `amount_normal` would read 1.20.
_ENGLISH_THOUSANDS = re.compile(r",\d{3}")
_NUMBER = re.compile(r"(?:(?<!\S)[-−])?\d+(?:[.,]\d+)*")

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Place:
    """Where a value stands; `checksum` and `date` of the document may be empty."""

    checksum: str
    rel_path: str
    date: str
    value: str = ""


@_fixed
class Resolved:
    """The document that speaks about an entry: as `resolved` it is later and makes clear what
    applies, as `touched` that is not certain and the entry stays open."""

    rel_path: str
    reason: str
    on: str


@_fixed
class Judgement:
    """What the company's filter text says; `checksum` is the one of that text."""

    show: bool
    reason: str
    checksum: str


@_fixed
class Finding:
    """`id` is empty until `insert` gives one; `also` holds the ids under which others reported the
    same. An entry without document and value of every place cannot be made (`ValueError`)."""

    id: str = ""
    also: tuple[str, ...] = ()
    kind: str
    subject: str
    places: tuple[Place, ...]
    what: str
    found_by: str
    found_on: str
    resolved: Resolved | None = None
    touched: Resolved | None = None
    filter: Judgement | None = None

    def __post_init__(self) -> None:
        if len(self.places) != _COUNT_PLACES.get(self.kind):
            raise ValueError(f"not a finding: {self.kind!r} with {len(self.places)} places")
        if not all(place.rel_path and place.value.strip() for place in self.places):
            raise ValueError("not a finding: a place without document or value")


_Addition = TypeVar("_Addition", Resolved, Judgement)


# --- Reading and writing ------------------------------------------------------------------------


def load(data: Any) -> tuple[Finding, ...]:
    """The entries of the file content (`None`: no file). An unusable one is left out; an unusable
    addition (resolved, touched, judgement, further id) is dropped and the entry stays open."""
    entries = data.get("findings") if isinstance(data, dict) else None
    if not isinstance(entries, list | tuple):
        return ()
    return tuple(item for entry in entries if (item := _finding(entry)) is not None)


def dump(items: Iterable[Finding]) -> dict[str, Any]:
    return {"findings": [dataclasses.asdict(item) for item in items]}


def _finding(data: Any) -> Finding | None:
    if not isinstance(data, dict) or not _ID.fullmatch(_text(data, "id")):
        return None
    places, also = data.get("places"), data.get("also")
    if not isinstance(places, list | tuple) or not all(isinstance(p, dict) for p in places):
        return None
    if not isinstance(also, list | tuple):
        also = ()
    words = ("id", "kind", "subject", "what", "found_by", "found_on")
    try:
        return Finding(
            **{field: _text(data, field) for field in words},
            also=tuple(i for i in also if isinstance(i, str) and _ID.fullmatch(i)),
            places=tuple(
                Place(**{f.name: _text(place, f.name) for f in dataclasses.fields(Place)})
                for place in places
            ),
            resolved=_addition(Resolved, data.get("resolved")),
            touched=_addition(Resolved, data.get("touched")),
            filter=_addition(Judgement, data.get("filter")),
        )
    except ValueError:
        return None


def _text(data: dict[str, Any], field: str) -> str:
    value = data.get(field)
    return value if isinstance(value, str) else ""


def _addition(shape: type[_Addition], data: Any) -> _Addition | None:
    """Only complete, every field of its type."""
    fields = dataclasses.fields(shape)
    if not isinstance(data, dict) or any(type(data.get(f.name)) is not f.type for f in fields):
        return None
    return shape(**{f.name: data[f.name] for f in fields})


# --- Insert and resolve --------------------------------------------------------------------------


def insert(items: Iterable[Finding], new: Iterable[Finding]) -> tuple[Finding, ...]:
    """The list with the new entries. One already there stays as it is, but is open again, notes
    the other id and takes over a judgement brought along.

    An id brought along stays unless another entry has it: a line in the notes would settle
    both."""
    result = list(items)
    for item in new:
        taken = {id_ for known in result for id_ in (known.id, *known.also)}
        brought = dict.fromkeys((item.id, *item.also))
        own = [id_ for id_ in brought if _ID.fullmatch(id_) and id_ not in taken]
        at = next((n for n, known in enumerate(result) if _same(known, item)), None)
        if at is None:
            id_ = item.id if item.id in own else _new_id(item, taken.union(own))
            also = tuple(other for other in own if other != id_)
            result.append(dataclasses.replace(item, id=id_, also=also))
        else:
            known = result[at]
            result[at] = dataclasses.replace(
                known,
                also=(*known.also, *own),
                resolved=None,
                filter=item.filter or known.filter,
            )
    return tuple(result)


def resolve(
    items: Iterable[Finding], resolved: Iterable[tuple[str, Resolved]]
) -> tuple[Finding, ...]:
    """The list with what later documents resolve, by any id of the entry. An unknown id changes
    nothing, and an entry already resolved keeps its reason."""
    result = list(items)
    for id_, how in resolved:
        for n, item in enumerate(result):
            if item.resolved is None and id_ in (item.id, *item.also):
                result[n] = dataclasses.replace(item, resolved=how)
    return tuple(result)


def touch(items: Iterable[Finding], touched: Iterable[tuple[str, Resolved]]) -> tuple[Finding, ...]:
    """The list with the documents that speak about an entry without resolving it, by any id of the
    entry. The same document named again changes nothing, another one replaces it."""
    result = list(items)
    for id_, how in touched:
        for n, item in enumerate(result):
            named = item.touched.rel_path if item.touched else ""
            if named != how.rel_path and id_ in (item.id, *item.also):
                result[n] = dataclasses.replace(item, touched=how)
    return tuple(result)


# --- Recognizing ----------------------------------------------------------------------------------


def _same(first: Finding, second: Finding) -> bool:
    return (
        first.kind == second.kind
        and any(_same_document(a, b) for a in first.places for b in second.places)
        and _subject(first) == _subject(second)
        and sorted(_value(p) for p in first.places) == sorted(_value(p) for p in second.places)
    )


def _same_document(first: Place, second: Place) -> bool:
    return first.rel_path == second.rel_path or (
        bool(first.checksum) and first.checksum == second.checksum
    )


def _new_id(item: Finding, taken: Collection[str]) -> str:
    pairs = sorted((place.checksum or place.rel_path, _value(place)) for place in item.places)
    total = checksum.from_bytes(json.dumps([pairs, _subject(item)]).encode("ascii"))
    parts = (total[n : n + _ID_LENGTH] for n in range(0, len(total), _ID_LENGTH))
    return next(part for part in parts if _ID.fullmatch(part) and part not in taken)


def _subject(item: Finding) -> str:
    """The subject as far as it distinguishes: amounts and dates speak for themselves, a "3" does
    not."""
    if all(_amount_or_date(place.value) for place in item.places):
        return ""
    return _plain(item.subject)


def _value(place: Place) -> str:
    return _amount_or_date(place.value) or _plain(place.value)


def _amount_or_date(value: str) -> str:
    """The value in its uniform notation; empty if it is neither for certain."""
    text = value.strip()
    if day := _DAY.fullmatch(text):
        text = f"{day[3]}-{day[2]:0>2}-{day[1]:0>2}"
    if _ISO_DAY.fullmatch(text):
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return ""
    if _CURRENCY.search(text) and not _ENGLISH_THOUSANDS.search(text):
        amount = facts_list.amount_normal(text)
        return amount if _AMOUNT.fullmatch(amount) else ""
    return ""


def _plain(text: str) -> str:
    """`facts_list.normal` plus what it loses and what makes a difference: letters of other scripts
    and the numbers with sign and separators ("1,5" is not "15")."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    other = "".join(char for char in decomposed if char.isalnum() and not char.isascii())
    return "|".join((facts_list.normal(text), other, *_NUMBER.findall(text)))


# --- Settling in the notes ------------------------------------------------------------------------


class Kind(enum.StrEnum):
    """What a line of the notes says about the entry whose id it begins with; the value is the sign
    behind the id."""

    APPLIES = ""
    NONE = "-"
    REOPENED = "?"


class State(enum.StrEnum):
    """Where an entry stands; only an open or reopened one is to be shown."""

    REOPENED = "reopened"
    SETTLED = "settled"
    RESOLVED = "resolved"
    FILTERED = "filtered"
    OPEN = "open"


class Note(Protocol):
    """An entry of the notes; only a dated correction has a `time`."""

    @property
    def time(self) -> datetime | None: ...
    @property
    def text(self) -> str: ...
    @property
    def checksum(self) -> str: ...


_Note = TypeVar("_Note", bound=Note)


def mark(text: str) -> tuple[str, Kind] | None:
    """The id at the beginning of a line and what the line says about it."""
    hit = _MARK.match(text)
    return (hit[1], Kind(hit[2])) if hit else None


def without_mark(text: str) -> str:
    """The text as it goes into a job: there the id could be taken for a case number."""
    hit = _MARK.match(text)
    return text[hit.end() :] if hit else text


@_fixed
class _Line:
    """`rank`: the higher one applies — the later one, in the same minute the reopening one, then
    the one further up, where new lines are written."""

    rank: tuple[datetime, bool, int]
    kind: Kind
    checksum: str


@_fixed
class Marks:
    """The line that applies per id, the same for all ids of an entry; those before it are
    superseded."""

    latest: Mapping[str, _Line]

    def as_fact(self, note: Note) -> bool:
        """Whether the line is a source of facts. One that is not counts as read."""
        return self._counts(note, Kind.APPLIES)

    def as_correction(self, note: Note) -> bool:
        """Whether the text sections are to be written with the line."""
        return self._counts(note, Kind.APPLIES, Kind.REOPENED)

    def _counts(self, note: Note, *kinds: Kind) -> bool:
        marked = _dated_mark(note)
        if marked is None:
            return True
        id_, kind = marked
        applies = self.latest[id_].checksum == note.checksum
        return applies and kind in kinds and bool(without_mark(note.text))


def marks(notes: Iterable[Note], items: Iterable[Finding]) -> Marks:
    """`items`: the list of the dossier. An id that is not in it (still in the inbox, list lost)
    counts for itself; taken for plain text, "it is none" would become a fact."""
    latest: dict[str, _Line] = {}
    for position, note in enumerate(notes):
        if (marked := _dated_mark(note)) is None:
            continue
        id_, kind = marked
        rank = (note.time, kind is Kind.REOPENED, -position)
        if id_ not in latest or rank > latest[id_].rank:
            latest[id_] = _Line(rank=rank, kind=kind, checksum=note.checksum)
    for item in items:
        ids = (item.id, *item.also)
        if lines := [latest[id_] for id_ in ids if id_ in latest]:
            latest |= dict.fromkeys(ids, max(lines, key=lambda line: line.rank))
    return Marks(latest=latest)


def facts_of(notes: Iterable[_Note], items: Iterable[Finding]) -> tuple[_Note, ...]:
    """The notes that are a source of facts (`Marks.as_fact`)."""
    notes = tuple(notes)
    known = marks(notes, items)
    return tuple(note for note in notes if known.as_fact(note))


def state(item: Finding, marks: Marks, checksum: str) -> State:
    """The state of an entry under the filter text of this checksum (`filter_checksum`). What
    people wrote goes before what documents and filter say."""
    if latest := marks.latest.get(item.id):
        return State.REOPENED if latest.kind is Kind.REOPENED else State.SETTLED
    if item.resolved is not None:
        return State.RESOLVED
    if judged_by(item, checksum) and not item.filter.show:
        return State.FILTERED
    return State.OPEN


@_fixed
class View:
    """What the page of the dossier shows; `further` counts the other entries."""

    shown: tuple[Finding, ...]
    further: int


def view(items: Iterable[Finding], marks: Marks, checksum: str) -> View:
    items = tuple(items)
    shown = tuple(
        item for item in items if state(item, marks, checksum) in (State.OPEN, State.REOPENED)
    )
    return View(shown=shown, further=len(items) - len(shown))


def _dated_mark(note: Note) -> tuple[str, Kind] | None:
    return mark(note.text) if note.time is not None else None


# --- Answer of an AI -----------------------------------------------------------------------------


@_fixed
class Known:
    """What a job shows of an entry already there, so that the AI reports only new ones."""

    id: str
    subject: str
    places: tuple[Place, ...]
    open: bool


@_fixed
class Accepted:
    """What an answer brings for `insert`, `resolve` and `touch`; `dropped` counts the lines left
    out."""

    new: tuple[Finding, ...] = ()
    resolved: tuple[tuple[str, Resolved], ...] = ()
    touched: tuple[tuple[str, Resolved], ...] = ()
    dropped: int = 0


def known(items: Iterable[Finding], marks: Marks) -> tuple[Known, ...]:
    """The entries for a job: the open ones first, in each half the newest first. One the filter
    hides is open here, a new document can still resolve it."""
    newest = sorted(reversed(tuple(items)), key=lambda item: item.found_on, reverse=True)
    entries = [
        Known(
            id=item.id,
            subject=item.subject,
            places=item.places,
            open=state(item, marks, "") in (State.OPEN, State.REOPENED),
        )
        for item in newest
    ]
    return tuple(sorted(entries, key=lambda entry: not entry.open))


def accept(
    data: Mapping[str, Any],
    documents: Mapping[int, Place],
    *,
    known: Iterable[Known] = (),
    found_by: str,
    day: str,
) -> Accepted:
    """The content of the answer block (`ai_jobs.finding_head`) with the documents behind their
    numbers; `documents` holds a place without value per number, `known` what the job showed.

    A line without evidence is dropped alone: a number the job did not assign, no value, twice the
    same value in one document, an id the job did not name, no reason, a document about an entry
    that is itself one of its places.

    What the AI calls resolved only is if the document is newer than every place for certain; in
    doubt the entry stays open and names the document (`touched`)."""
    reported = [
        _reported(kind, line, documents, found_by=found_by, day=day)
        for kind in _COUNT_PLACES
        for line in data.get(kind, ())
    ]
    entries = {entry.id: entry for entry in known}
    dropped = reported.count(None)
    resolved, touched = [], []
    for name in ("resolved", "touched"):
        for line in data.get(name, ()):
            about = _about(line, documents, entries)
            if about is None:
                dropped += 1
                continue
            entry, document = about
            how = Resolved(rel_path=document.rel_path, reason=line["reason"], on=day)
            clear = name == "resolved" and _newer(document, entry.places)
            (resolved if clear else touched).append((entry.id, how))
    return Accepted(
        new=tuple(item for item in reported if item is not None),
        resolved=tuple(resolved),
        touched=tuple(touched),
        dropped=dropped,
    )


def _reported(
    kind: str, line: Mapping[str, str], documents: Mapping[int, Place], *, found_by: str, day: str
) -> Finding | None:
    places = []
    for n in range(1, _COUNT_PLACES[kind] + 1):
        document = _document(line[f"number_{n}"], documents)
        if document is None:
            return None
        places.append(dataclasses.replace(document, value=line[f"value_{n}"]))
    different = {
        dataclasses.replace(place, value=_amount_or_date(place.value) or place.value.casefold())
        for place in places
    }
    if len(different) < len(places):
        return None
    try:
        return Finding(
            kind=kind,
            subject=line["subject"],
            places=tuple(places),
            what=line["what"],
            found_by=found_by,
            found_on=day,
        )
    except ValueError:
        return None


def _about(
    line: Mapping[str, str], documents: Mapping[int, Place], known: Mapping[str, Known]
) -> tuple[Known, Place] | None:
    """The entry and the document about it that a line names."""
    entry = known.get(line["id"].strip("[]` "))
    document = _document(line["number"], documents)
    if entry is None or document is None or not line["reason"]:
        return None
    if any(_same_document(document, place) for place in entry.places):
        return None
    return entry, document


def _newer(document: Place, places: Iterable[Place]) -> bool:
    """Whether the document is newer than all places for certain; a missing date says nothing."""
    return all(place.date and place.date < document.date for place in places)


def _document(number: str, documents: Mapping[int, Place]) -> Place | None:
    hit = _DOCUMENT_NUMBER.fullmatch(number.strip())
    return documents.get(int(hit[1])) if hit else None


# --- Filter text ----------------------------------------------------------------------------------


def filter_checksum(text: str) -> str:
    """The checksum under which a judgement holds; empty for an empty filter text."""
    text = text.strip()
    return checksum.from_bytes(text.encode("utf-8")) if text else ""


def judged_by(item: Finding, checksum: str) -> bool:
    """Whether the judgement of the entry is one by the filter text of this checksum
    (`filter_checksum`); no other one counts, and without a filter text none."""
    return bool(checksum) and item.filter is not None and item.filter.checksum == checksum


def to_judge(items: Iterable[Finding], marks: Marks, checksum: str) -> tuple[Finding, ...]:
    """The open entries without a judgement by the filter text of this checksum; without a filter
    text none."""
    if not checksum:
        return ()
    return tuple(
        item
        for item in items
        if state(item, marks, checksum) is State.OPEN and not judged_by(item, checksum)
    )


def judge(items: Iterable[Finding], judgements: Mapping[str, Judgement]) -> tuple[Finding, ...]:
    """The list with new judgements, by the id of the entry; an unknown id changes nothing."""
    return tuple(
        dataclasses.replace(item, filter=judgements.get(item.id, item.filter)) for item in items
    )
