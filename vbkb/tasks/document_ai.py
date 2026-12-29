"""Documents: keywords and facts per document, stored by checksum.

One run on a case:

1. Read manifest, state of the dossier, notes and, for the documents and notes of this case only,
   the AI store. Without manifest, dossier or state there is a result with an error and nothing
   else (no index, no page). A notes file that is not readable aborts the run before anything is
   stored.
2. What is open for a document (`document_rule.documents`) or a note is decided by
   `task_list.open_questions`, the same rule as in the work list; notes are never open for
   keywords. Old facts stay until the new ones are stored.
3. Text: the whole text from the text cache; the body of a mail is in it. The job carries an
   excerpt, and the bundles are measured by it.
4. Bundles per type of question (both, keywords only, facts only, notes) at the limits of the
   config; per bundle one session through `ai_session`. The AI answers in lines
   (`rules.answer_lines`); an unreadable line drops out alone and is only counted in the log. If
   documents are missing in the answer or it broke off in the last one, it is asked once more;
   if they are missing again, they count as "without", but facts of an earlier reading stay and
   only get the new version of the job. If the second answer breaks off before the
   last document, what is readable is stored, but it is a failed attempt and the rest stays open.
   An unusable answer leaves only its bundle open; a halt (circuit breaker, refusal, AI switched
   off) ends the run, what was stored stays.
5. Look-up of the quote total: a document of a type from `total_from` without an amount and
   without a mark is asked about amounts with more of its text — due after the store,
   also without new documents; never after a halt. The answer comes in lines and is asked for
   once more by the same rules as in 4. What stays open then is on the task list
   again (`task_list.look_up_due`, the one rule for both). An item without documents is this
   point alone: the open documents may be given up and get no bundle.
6. Then document index and web page of the dossier anew, both from the store.

Dates of the facts count only if they stand in the text of the document itself (in the excerpt,
as send date or in the name of a mail): a date that the AI writes itself or takes from another
document is discarded and counted. A date close to the read day that is newer than the
file is a date field of a template and no date; of a timeline only the first and the last
count, except in a core document. Terms outside the lists of the config are dropped.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import checksum, log
from vbkb.config import registry, settings
from vbkb.render import ai_jobs
from vbkb.rules import answer_lines, document_rule, facts_list, findings, word_places
from vbkb.storage import (
    ai_cache,
    dossier_parts,
    human_task,
    ledger,
    manifest,
    text_cache,
)
from vbkb.tasks import ai_session, dossier_assignment, dossier_publish, task_list

TASK_TYPE = str(domain.AiStep.DOCUMENTS)
YEAR_FROM = 1990
YEAR_UNTIL = 2049
ABBREVIATION_LENGTH = 3
SEPARATOR = " … "
# Room for from, subject and date of a mail before its excerpt.
HEADER_CHAR = 500
# Characters on both sides of a keyword in a document that is no core document. Fixed: in its small
# room, longer surroundings find less.
OTHER_WINDOW_CHAR = 200
# Stands in `job` of stored facts instead of the edition of the excerpt if only the earliest and
# the latest date counted: as a core document the content is read again.
ONLY_FIRST_AND_LAST = "dates"
WITHOUT_MANIFEST = "case manifest missing"
WITHOUT_DOSSIER = "case without dossier"
WITHOUT_STATE = "dossier state missing or invalid"

_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
_MONTH = re.compile(r"\d{4}-(?:0[1-9]|1[0-2])")

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Values:
    """The values of the features `keywords` and `facts`, passed in by the
    caller. `location` is the key of the location field of the stored facts.
    Keywords, month names, date forms and the types for the total depend on the language: they
    come from the loaded config (`features.facts.*`); empty here = none.
    `core_room`: the room for the places of the keywords in a core document
    (`task_list.core_room`); `passages_char`: what they have together in any other document."""

    location: str
    bundle_max_documents: int = 30
    bundle_max_char: int = 80_000
    extract_char: int = 2000
    keyword: ai_jobs.KeywordValue = ai_jobs.KeywordValue()
    lists: ai_jobs.Lists = ai_jobs.Lists()
    case: str = registry.ENTRIES["features.facts.case"].default
    reference: str = ""
    hints: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    months: tuple[str, ...] = ()
    date_patterns: tuple[str, ...] = ()
    year_from: int = YEAR_FROM
    year_until: int = YEAR_UNTIL
    timeline_starting_at: int = 15
    beginning_char: int = 2000
    core_room: word_places.Room = word_places.Room(
        before=registry.ENTRIES["features.facts.core_passage_before_char"].default,
        after=registry.ENTRIES["features.facts.core_passage_after_char"].default,
        at_most=registry.ENTRIES["features.facts.core_passages_char"].default,
    )
    passages_char: int = registry.ENTRIES["features.facts.passages_char"].default
    end_char: int = 600
    date_field_days: int = 5
    total_from: tuple[str, ...] = ()
    look_up_max_char: int = 60_000

    @property
    def other_room(self) -> word_places.Room:
        """The room in a document that is no core document."""
        return word_places.Room(
            before=OTHER_WINDOW_CHAR, after=OTHER_WINDOW_CHAR, at_most=self.passages_char
        )

    @property
    def core_edition(self) -> str:
        """The edition of the keywords for core documents, for the task list and the reading."""
        return word_places.edition(self.keywords, self.core_room)

    @property
    def extract_at_most(self) -> int:
        """The length that an excerpt for facts has at most (including separators)."""
        room = max(self.core_room.at_most, self.passages_char)
        return self.beginning_char + room + self.end_char + len(SEPARATOR)

    def facts_value(self) -> ai_jobs.FactsValue:
        """The values of the facts part in the job; its version is also computed from them."""
        return ai_jobs.FactsValue(
            location=self.location,
            lists=self.lists,
            case=self.case,
            reference=self.reference,
            hints=self.hints,
        )


@_fixed
class Result:
    """How a run ended; on an error all counters are 0, no halt, no page.

    `documents`: entries (documents and notes) that should be asked; `bundle`: bundles that were
    called (in the dry run: built); `char`: text of the entries; `already`: entries whose
    questions are already answered; `discard`: dates and terms that fell out of answers."""

    error: str | None = None
    halt: bool = False
    documents: int = 0
    bundle: int = 0
    char: int = 0
    keywords: int = 0
    facts: int = 0
    already: int = 0
    discard: int = 0
    date_fields: int = 0
    look_up: int = 0
    page: bool = False


# --- Dates in the text -----------------------------------------------------------------------


def month_numbers(months: Sequence[str]) -> dict[str, int]:
    """Per name and abbreviation of a month (lowercase) its number."""
    names: dict[str, int] = {}
    for number, month in enumerate(months, start=1):
        if month.strip():
            for name in (month.strip(), month.strip()[:ABBREVIATION_LENGTH]):
                names.setdefault(name.casefold(), number)
    return names


# ISO stays fixed in the code, free of any language; the other forms come from the config.
_ISO = re.compile(r"(?<![\d.\-])(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?![\d\-])")


def _date_pattern(names: Iterable[str], date_patterns: Iterable[str]) -> list[re.Pattern[str]]:
    """ISO and the date forms of the config; `{month_name}` in a form becomes the names and
    abbreviations of the months (longest first)."""
    words = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    month_names = f"(?:{words or '(?!)'})"
    return [
        _ISO,
        *(
            re.compile(p.replace(registry.MONTH_NAME, month_names), re.IGNORECASE)
            for p in date_patterns
        ),
    ]


def _date_hits(names: Iterable[str], date_patterns: Iterable[str], text: str) -> list[re.Match]:
    """The hits of all forms in the order of the text; of overlapping hits the one that starts
    first (on equal start the longer one) counts."""
    hits = [
        hit for pattern in _date_pattern(names, date_patterns) for hit in pattern.finditer(text)
    ]
    hits.sort(key=lambda hit: (hit.start(), -hit.end()))
    result: list[re.Match] = []
    for hit in hits:
        if not result or hit.start() >= result[-1].end():
            result.append(hit)
    return result


def find_data(
    text: str,
    months: Sequence[str],
    date_patterns: Sequence[str],
    *,
    year_from: int = YEAR_FROM,
    year_until: int = YEAR_UNTIL,
) -> tuple[date, ...]:
    """The dates in the text in the order of first occurrence, each day once: YYYY-MM-DD and the
    forms of the config (`features.facts.date_patterns`, month names and their abbreviations
    from `features.facts.months`). Years outside `year_from` to `year_until` and impossible days
    do not count. A two-digit year lies in the 21st century if it is at most `year_until` there,
    otherwise in the 20th."""
    find: dict[date, None] = {}
    names = month_numbers(months)
    for hit in _date_hits(names, date_patterns, text):
        day = date_of_hit(hit.groupdict(), names, year_from=year_from, year_until=year_until)
        if day is not None:
            find.setdefault(day, None)
    return tuple(find)


def date_of_hit(
    found: Mapping[str, str | None],
    names: Mapping[str, int],
    *,
    year_from: int = YEAR_FROM,
    year_until: int = YEAR_UNTIL,
) -> date | None:
    """The date a hit of a date form stands for, None if it does not count (rules: `find_data`).
    `found`: the groups of the hit; `names`: `month_numbers`. A day, month or year that is no
    number is an error."""
    year, day = int(found["year"]), int(found["day"])
    if found.get("month_name"):
        month = names.get(found["month_name"].casefold())
        if month is None:
            return None
    else:
        month = int(found["month"])
    if len(found["year"]) == 2:
        year += 2000 if 2000 + year <= year_until else 1900
    if not year_from <= year <= year_until:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _month_pattern(names: Iterable[str]) -> re.Pattern[str]:
    words = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    return re.compile(
        rf"(?<![\w.])(?P<wm>{words or '(?!)'})\b\.?\s+(?P<wj>\d{{4}})(?!\d)"
        r"|(?<![\d./])(?P<m>\d{1,2})[./](?P<j>\d{4})(?!\d)(?![./]\d)",
        re.IGNORECASE,
    )


def find_months(
    text: str,
    months: Sequence[str],
    date_patterns: Sequence[str],
    *,
    year_from: int = YEAR_FROM,
    year_until: int = YEAR_UNTIL,
) -> tuple[tuple[int, int], ...]:
    """The month specifications in the text as (year, month), in the order of first occurrence, each
    month once: "month YYYY" (names and abbreviations from the config), MM/YYYY and MM.YYYY.
    Whatever is part of a whole day (`find_data`) does not count here; years outside
    `year_from` to `year_until` and months other than 1 to 12 do not count."""
    names = month_numbers(months)
    days = [t.span() for t in _date_hits(names, date_patterns, text)]
    find: dict[tuple[int, int], None] = {}
    for hit in _month_pattern(names).finditer(text):
        beginning, end = hit.span()
        if any(beginning < until and from_ < end for from_, until in days):
            continue
        if hit["wm"]:
            year, month = int(hit["wj"]), names[hit["wm"].casefold()]
        else:
            year, month = int(hit["j"]), int(hit["m"])
        if year_from <= year <= year_until and 1 <= month <= 12:
            find.setdefault((year, month), None)
    return tuple(find)


@_fixed
class Marks:
    """The dates that a document supports (`allowed`), those discarded as a date field and whether
    it is a timeline (then only first and last date). `months`: the supported months as
    (year, month) — the month specifications in the text and the months of the days in `allowed`."""

    allowed: frozenset[date]
    months: frozenset[tuple[int, int]] = frozenset()
    date_fields: tuple[date, ...] = ()
    timeline: tuple[date, date] | None = None


def marks(
    text: str,
    *,
    values: Values,
    read_day: date | None,
    change: date | None,
    extra: Iterable[date] = (),
    core: bool = False,
) -> Marks:
    """The dates of a document: from the text, plus `extra` (send date, name of a mail).

    Without a read day there is no check for date fields; a date at most `date_field_days`
    from the read day, newer than the last change of the file, is a date field. From
    `timeline_starting_at` different dates only the earliest and the latest count; in a core
    document (`core`) all do."""
    find = find_data(
        text,
        values.months,
        values.date_patterns,
        year_from=values.year_from,
        year_until=values.year_until,
    )
    data = list(dict.fromkeys([*find, *extra]))
    fields: list[date] = []
    if read_day is not None and change is not None:
        nearby = timedelta(days=values.date_field_days)
        fields = [d for d in data if abs(d - read_day) <= nearby and d > change]
        data = [d for d in data if d not in fields]
    facts = find_months(
        text,
        values.months,
        values.date_patterns,
        year_from=values.year_from,
        year_until=values.year_until,
    )
    timeline = not core and len(data) >= values.timeline_starting_at
    row = (min(data), max(data)) if timeline else None
    allowed = frozenset(row if row else data)
    return Marks(
        allowed=allowed,
        months=frozenset([*facts, *((d.year, d.month) for d in allowed)]),
        date_fields=tuple(fields),
        timeline=row,
    )


# --- Excerpt ---------------------------------------------------------------------------------


@_fixed
class Excerpt:
    """What of a text goes into the job for the facts. `edition`: that of the keywords and their
    room (`word_places.edition`) if the text was too long to go whole, also if none of them was
    found; empty for a whole text."""

    text: str
    edition: str


def extract(text: str, values: Values, *, core: bool) -> Excerpt:
    """The excerpt for the facts: a short text whole, a long one as beginning, places around
    the keywords (in the room for a core document or for any other) and end, hard truncated,
    but not within a number."""
    beginning, end = values.beginning_char, values.end_char
    room = values.core_room if core else values.other_room
    if len(text) <= beginning + room.at_most + end:
        return Excerpt(text=text, edition="")
    # The places begin and end at the same cuts: a number there can still come with a keyword.
    beginning, _ = word_places.number_at(text, beginning)
    _, until = word_places.number_at(text, len(text) - end)
    places = word_places.find(
        text,
        values.keywords,
        room,
        from_=beginning,
        until=until,
        separator=len(SEPARATOR),
    )
    pieces = (text[place.from_ : place.until] for place in places)
    return Excerpt(
        text=SEPARATOR.join([text[:beginning], *pieces, text[until:]]),
        edition=word_places.edition(values.keywords, room),
    )


# --- Reading the answer ----------------------------------------------------------------------


@_fixed
class _Answered:
    """An answer in lines, per checksum of the job. `content` holds the data of the documents that
    count as answered; the others were omitted. `broke_off`: the second answer ended before the
    last document or left nothing readable of it, so the omitted ones may just not have been
    reached."""

    content: Mapping[str, Mapping[str, Any]]
    broke_off: bool

    def complete(self) -> None:
        """`domain.UnitError` if the answer broke off; to be called once the content is stored."""
        if self.broke_off:
            raise domain.UnitError("no usable answer: it broke off before the end")


def _answered(text: str, job: ai_jobs.BundleJob, *, again: bool, what: str) -> _Answered:
    """Reads the answer to a job; `again` is the second question, `what` names it in the log.

    The document in which the first answer broke off counts as omitted and is asked again as a
    whole; the second time what is readable of it counts."""
    count = len(job.checksums)
    answer = answer_lines.read(text, job.fields, count=count)
    if answer.unreadable:
        _log.warning(
            "[AI] %s: %d unreadable line(s) in the answer discarded.", what, answer.unreadable
        )
    reached = count in answer.cut_off | set(answer.entries)
    nothing = any(not answer.entries.get(number) for number in answer.cut_off)
    broke_off = again and bool(answer.cut_off) and (nothing or not reached)
    content = {}
    for number, data in answer.entries.items():
        # Cut off right after the head, nothing is known about the document
        if number in answer.cut_off and (not again or (broke_off and not data)):
            continue
        content[job.checksums[number - 1]] = data
    return _Answered(content=content, broke_off=broke_off)


def keywords_check(value: Any, at_most: int) -> list[str] | None:
    """The keywords of an answer: texts without empty and duplicate ones (case-insensitive), at most
    as many as allowed; `None` if it is not a list."""
    if not isinstance(value, list):
        return None
    seen: set[str] = set()
    items: list[str] = []
    for word in value:
        if not isinstance(word, str) or not word.strip():
            continue
        key = word.strip().casefold()
        if key in seen:
            continue
        seen.add(key)
        items.append(word.strip())
    return items[:at_most]


@dataclasses.dataclass
class _Counter:
    discard: int = 0


def facts_check(
    value: Any,
    *,
    values: Values,
    allowed: frozenset[date],
    months: frozenset[tuple[int, int]] = frozenset(),
    note: bool = False,
    counter: _Counter | None = None,
) -> dict[str, Any] | None:
    """The facts of an answer in the form of the stored facts; `None` if it is not an object.
    Dates count only from `allowed`, for appointments also a month (YYYY-MM) from `months`;
    terms only from the lists; what drops out is counted by `counter`. `revokes` applies only to
    notes."""
    if not isinstance(value, Mapping):
        return None
    counter = counter if counter is not None else _Counter()
    lists = values.lists

    def check_date(field: Any, *, month_allowed: bool = False) -> str | None:
        """A date from `allowed` as YYYY-MM-DD, with `month_allowed` also a month from
        `months` as YYYY-MM; empty stays empty; otherwise `None` (discarded)."""
        if field in (None, ""):
            return ""
        text = field.strip() if isinstance(field, str) else ""
        if _ISO.fullmatch(text):
            try:
                day = date.fromisoformat(text)
            except ValueError:
                day = None
            if day is not None and day in allowed:
                return day.isoformat()
        elif month_allowed and _MONTH.fullmatch(text):
            if (int(text[:4]), int(text[5:])) in months:
                return text
        counter.discard += 1
        return None

    def term(items: tuple[str, ...] | None, field: Any) -> str | None:
        if not isinstance(field, str) or not field.strip():
            return None
        if items is None:
            return field.strip()
        for allowed in items:
            if facts_list.normal(allowed) == facts_list.normal(field):
                return allowed
        counter.discard += 1
        return None

    result: dict[str, Any] = {}
    kind = value.get("document_type")
    result["document_type"] = term(lists.document_type, kind) or ""
    result["document_date"] = check_date(value.get("document_date")) or ""
    if values.reference.strip() and isinstance(value.get("reference"), str):
        result["reference"] = value["reference"].strip()
    appointments = []
    for appointment in _objects(value.get("appointments")):
        appointment_type = term(lists.appointment_types, appointment.get("type"))
        from_ = check_date(appointment.get("from"), month_allowed=True)
        until = check_date(appointment.get("until"), month_allowed=True)
        if appointment_type is None or from_ is None or until is None or not (from_ or until):
            continue
        appointments.append(
            {
                "type": appointment_type,
                "from": from_,
                "until": until,
                "change": _yes_no(appointment.get("change")),
                "what": _text(appointment.get("what")),
            }
        )
    result["appointments"] = appointments
    parties = []
    for party in _objects(value.get("parties")):
        role = term(lists.roles, party.get("role"))
        name = _text(party.get("name"))
        if role is None or not name:
            continue
        postal_address = _text(party.get("postal_address"))
        parties.append({"role": role, "name": name, "postal_address": postal_address})
    result["parties"] = parties
    location = value.get(values.location)
    if isinstance(location, Mapping):
        fields = {f: _text(location.get(f)) for f in ("street", "postal_code", "location")}
        if any(fields.values()):
            result[values.location] = fields
    result["numbers"] = [
        {"type": _text(n.get("type")), "value": _text(n.get("value"))}
        for n in _objects(value.get("numbers"))
        if _text(n.get("value"))
    ]
    result["amounts"] = amount_check(value.get("amounts"), values, counter)
    result["criteria"] = [
        {"type": _text(b.get("type")), "value": _text(b.get("value"))}
        for b in _objects(value.get("criteria"))
        if _text(b.get("value"))
    ]
    result["performance"] = _text(value.get("performance"))
    if note:
        revokes = []
        for revoke in _objects(value.get("revokes")):
            group = _text(revoke.get("group"))
            if group not in facts_list.GROUPS:
                counter.discard += 1
                continue
            content = revoke.get("value")
            if group == "appointment" and content not in (None, ""):
                content = check_date(content, month_allowed=True)
                if content is None:
                    continue
            revokes.append(
                {"group": group, "type": _text(revoke.get("type")), "value": _text(content)}
            )
        if revokes:
            result["revokes"] = revokes
    return result


def amount_check(
    value: Any, values: Values, counter: _Counter | None = None
) -> list[dict[str, Any]]:
    """Amounts with a type from the list of the config and a value; invented types are dropped."""
    counter = counter if counter is not None else _Counter()
    result = []
    for amount in _objects(value):
        kind = _text(amount.get("type"))
        items = values.lists.amount_type
        if items is not None:
            hit = [b for b in items if facts_list.normal(b) == facts_list.normal(kind)]
            if not hit:
                counter.discard += 1
                continue
            kind = hit[0]
        if not _text(amount.get("value")):
            continue
        result.append(
            {"type": kind, "value": _text(amount.get("value")), "net": _yes_no(amount.get("net"))}
        )
    return result


def _objects(value: Any) -> list[Mapping[str, Any]]:
    return [e for e in value if isinstance(e, Mapping)] if isinstance(value, list) else []


def _text(value: Any) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return " ".join(value.split()) if isinstance(value, str) else ""


def _yes_no(value: Any) -> str:
    if value is True or (
        isinstance(value, str) and value.strip().casefold() in ("yes", "ja", "true")
    ):
        return "yes"
    return "no"


# --- Open items ------------------------------------------------------------------------------


def text_read(work_dir: Path, total: str) -> text_cache.Entry | None:
    """The entry of the content in the text cache; `None` without text."""
    entry = text_cache.read(work_dir, total)
    return entry if entry is not None and document_rule.has_text(entry.text) else None


# --- Run -------------------------------------------------------------------------------------


@_fixed
class _Entry:
    """A document or note entry that is asked; `excerpt`: what of its text goes into the job for
    the facts, if they are asked; `earlier`: its facts from an earlier reading; `core`: whether it
    is a core document."""

    total: str
    rel_path: str
    kind: str
    date: datetime | date | None
    text: text_cache.Entry | None
    note: bool
    keyword: bool
    excerpt: Excerpt | None
    earlier: ai_cache.Facts | None
    core: bool
    change: date | None = None
    sender: str | None = None
    subject: str | None = None
    date_mail: datetime | None = None

    @property
    def facts(self) -> bool:
        return self.excerpt is not None


@dataclasses.dataclass
class _Run:
    """What a run needs and counts."""

    round: settings.Settings
    book: ledger.Ledger
    connector: domain.AiConnector | None
    dossier_id: str
    category: domain.AiCategory
    run: str
    names: Callable[[str], str]
    values: Values
    inputs: str
    read_day: date
    version: str
    counter: _Counter = dataclasses.field(default_factory=_Counter)
    keywords: int = 0
    facts: int = 0
    bundle: int = 0
    look_up: int = 0
    date_fields: int = 0
    halt: bool = False

    @property
    def model(self) -> str:
        return self.connector.name if self.connector is not None else ""


def execute(
    round_: settings.Settings,
    book: ledger.Ledger,
    connector: domain.AiConnector | None,
    item: task_list.Item,
    *,
    run: str,
    names: Callable[[str], str],
    values: Values,
    switch: task_list.Switch,
) -> Result:
    """The step documents for an item of the work list; another step is a
    `ValueError`. An item without documents is only the look-up of totals."""
    if item.end is not None or item.step is not domain.AiStep.DOCUMENTS:
        raise ValueError(f"not a documents step: {item.step!r}")
    return edit(
        round_,
        book,
        connector,
        dossier_id=item.dossier_id,
        category=item.category,
        run=run,
        names=names,
        values=values,
        facts=switch.facts,
        inputs=item.inputs,
        only_look_up=not item.documents,
    )


def edit(
    round_: settings.Settings,
    book: ledger.Ledger,
    connector: domain.AiConnector | None,
    *,
    dossier_id: str,
    category: domain.AiCategory,
    run: str,
    names: Callable[[str], str],
    values: Values,
    facts: bool,
    max_bundle: int | None = None,
    dry: bool = False,
    inputs: str | None = None,
    only_look_up: bool = False,
) -> Result:
    """Keywords and facts of the open documents and notes of a case.

    `facts`: whether the run asks facts (otherwise only keywords); `max_bundle`:
    at most this many bundles; `dry`: only count, without AI and without writing.
    `inputs`: the state of the step for the count (otherwise from the open entries);
    `only_look_up`: leave the open entries alone (they may be given up), only the look-up."""
    case = manifest.read(round_.start.work_dir, dossier_id)
    if case is None:
        return Result(error=WITHOUT_MANIFEST)
    folder = (
        dossier_assignment.dossier_folder(round_, case.header.type, case.header.dossier)
        if case.header.dossier is not None
        else None
    )
    if folder is None:
        return Result(error=WITHOUT_DOSSIER)
    today = dossier_parts.read(folder, [dossier_parts.FINDINGS])
    if today.state is None:
        return Result(error=WITHOUT_STATE)
    listed = findings.load(today.parts[dossier_parts.FINDINGS])
    notes = human_task.note_read(folder, dossier_publish.notes_blocks()) if facts else ()
    # Only the own case: the store of the whole company is large
    own = {line.checksum for line in case.files} | {note.checksum for note in notes}
    cache_keywords = ai_cache.keywords_load(book, own)
    cache_facts = ai_cache.facts_load(book, own) if facts else {}
    version = ai_jobs.version(values.facts_value())
    work_dir = round_.start.work_dir

    entries, already = _open_ones(
        work_dir,
        case,
        notes,
        listed,
        cache_keywords=cache_keywords,
        cache_facts=cache_facts,
        facts=facts,
        version=version,
        core_terms=round_.value("read.core_documents"),
        values=values,
    )
    if only_look_up:
        entries = []
    groups = _groups(entries, values)
    bundle = [(kind, b) for kind, items in groups for b in items]
    char = sum(len(d.text) for _, b in bundle for d in b)
    if dry:
        return Result(documents=len(entries), bundle=len(bundle), char=char, already=already)

    state_inputs = inputs or task_list_total(e.total for e in entries)
    condition = _Run(
        round=round_,
        book=book,
        connector=connector,
        dossier_id=dossier_id,
        category=category,
        run=run,
        names=names,
        values=values,
        inputs=state_inputs,
        read_day=case.header.was_read.date(),
        version=version,
    )
    to_total = {e.total: e for e in entries}
    unit = domain.AttemptAi(step=domain.AiStep.DOCUMENTS, inputs=state_inputs)
    if ai_session.tally(book, dossier_id=dossier_id, unit=unit, run=run).unsuccessful:
        # The second attempt begins at the end: a bad first bundle does not hold up the others
        bundle.reverse()
    for kind, items in bundle:
        if max_bundle is not None and condition.bundle >= max_bundle:
            break
        _bundle_questions(condition, kind, [to_total[d.checksum] for d in items], items)
        if condition.halt:
            break
    if facts and not condition.halt:
        _look_up(condition, case)

    keyword_now = ai_cache.keywords_load(book, own)
    facts_now = ai_cache.facts_load(book, own) if facts else {}
    dossier_publish.document_index_write(
        round_, folder, case, keywords=keyword_now, facts=facts_now
    )
    value_page = dossier_publish.values(round_)
    page = dossier_publish.web_page(folder, dossier_id=dossier_id, values=value_page)
    return Result(
        halt=condition.halt,
        documents=len(entries),
        bundle=condition.bundle,
        char=char,
        keywords=condition.keywords,
        facts=condition.facts,
        already=already,
        discard=condition.counter.discard,
        date_fields=condition.date_fields,
        look_up=condition.look_up,
        page=page,
    )


def task_list_total(parts: Iterable[str]) -> str:
    """The state of a step as in the work list: checksum over the sorted inputs."""
    return checksum.from_bytes("\n".join(sorted(parts)).encode("utf-8", "backslashreplace"))


def _open_ones(
    work_dir: Path,
    case: manifest.Manifest,
    notes: Sequence[human_task.Entry],
    listed: Iterable[findings.Finding],
    *,
    cache_keywords: Mapping[str, ai_cache.Keywords],
    cache_facts: Mapping[str, ai_cache.Facts],
    facts: bool,
    version: str,
    core_terms: Iterable[str],
    values: Values,
) -> tuple[list[_Entry], int]:
    """The open entries and the number of the already answered ones."""
    cores = {core.checksum for core in document_rule.core_documents(case.files, core_terms)}
    words = values.core_edition

    def open_questions(total: str, *, core: bool) -> tuple[bool, bool]:
        return task_list.open_questions(
            total,
            keywords=cache_keywords,
            facts=cache_facts,
            with_facts=facts,
            edition=version,
            words=words,
            core=core,
        )

    entries: list[_Entry] = []
    already = 0
    for line in document_rule.documents(case.files):
        total = line.checksum
        core = total in cores
        need_keywords, need_facts = open_questions(total, core=core)
        if not (need_keywords or need_facts):
            already += 1
            continue
        text = text_read(work_dir, total)
        if text is None:
            continue
        entries.append(
            _Entry(
                total=total,
                rel_path=line.rel_path,
                kind=line.kind,
                date=line.date_mail or line.date,
                text=text,
                note=False,
                keyword=need_keywords,
                excerpt=extract(text.text, values, core=core) if need_facts else None,
                earlier=cache_facts.get(total),
                core=core,
                change=line.date.date(),
                sender=text.sender or line.sender,
                subject=text.subject or line.subject,
                date_mail=text.date_mail or line.date_mail,
            )
        )
    if facts:
        for note in human_task.as_documents(findings.facts_of(notes, listed)):
            _, need_facts = open_questions(note.checksum, core=False)
            if not need_facts:
                already += 1
                continue
            if not note.text.strip():
                continue
            header = next(e for e in notes if e.checksum == note.checksum)
            entries.append(
                _Entry(
                    total=note.checksum,
                    rel_path=note.rel_path,
                    kind="note",
                    date=header.time or header.date,
                    text=None,
                    note=True,
                    keyword=False,
                    excerpt=extract(findings.without_mark(note.text), values, core=False),
                    earlier=cache_facts.get(note.checksum),
                    core=False,
                )
            )
    return entries, already


# --- Bundles ---------------------------------------------------------------------------------

_BOTH = "both"
_KEYWORDS = "keywords"
_FACTS = "facts"
_NOTES = "notes"


def _groups(
    entries: Sequence[_Entry], values: Values
) -> list[tuple[str, list[list[ai_jobs.Document]]]]:
    """The bundles per type of question, in a fixed order."""
    types: dict[str, list[ai_jobs.Document]] = {
        _BOTH: [],
        _KEYWORDS: [],
        _FACTS: [],
        _NOTES: [],
    }
    for entry in entries:
        if entry.note:
            kind = _NOTES
        elif entry.keyword and entry.facts:
            kind = _BOTH
        elif entry.keyword:
            kind = _KEYWORDS
        else:
            kind = _FACTS
        types[kind].append(_document(entry, values))
    return [
        (
            kind,
            ai_jobs.bundle(
                items,
                max_documents=values.bundle_max_documents,
                max_char=values.bundle_max_char,
            ),
        )
        for kind, items in types.items()
        if items
    ]


def _document(entry: _Entry, values: Values) -> ai_jobs.Document:
    if entry.excerpt is not None:
        text = entry.excerpt.text
    else:
        # So that the bundles are measured by what is sent. One character more: a blank at the cut
        # would otherwise be stripped as the end of the text.
        text = ai_jobs.fold(entry.text.text)[: values.extract_char + 1]
    date = entry.date
    day = date.date() if isinstance(date, datetime) else date
    mail = None
    if entry.date_mail is not None or entry.sender or entry.subject:
        mail = ai_jobs.MailField(
            from_=entry.sender or "",
            subject=entry.subject or "",
            date=entry.date_mail.date().isoformat() if entry.date_mail else "",
        )
    return ai_jobs.Document(
        checksum=entry.total,
        rel_path=entry.rel_path,
        kind=entry.kind,
        date=day.isoformat() if day else "",
        text=text,
        mail=mail,
        change=entry.change,
    )


def _mark_from(condition: _Run, entry: _Entry, document: ai_jobs.Document) -> Marks:
    extra: list[date] = []
    if entry.date_mail is not None:
        extra.append(entry.date_mail.date())
        values = condition.values
        extra += find_data(
            entry.rel_path.rsplit("/", 1)[-1],
            values.months,
            values.date_patterns,
            year_from=values.year_from,
            year_until=values.year_until,
        )
    return marks(
        document.text,
        values=condition.values,
        read_day=None if entry.note else condition.read_day,
        change=entry.change,
        extra=extra,
        core=entry.core,
    )


def _bundle_questions(
    condition: _Run,
    kind: str,
    entries: list[_Entry],
    documents: list[ai_jobs.Document],
) -> None:
    """Ask a bundle, ask for missing entries once more, then "without"."""
    missing = _questions(condition, kind, entries, documents)
    if missing is None or not missing or condition.halt:
        return
    to = {e.total: e for e in entries}
    left_out = {d.checksum: d for d in documents if d.checksum in missing}
    again = _questions(
        condition,
        kind,
        [to[s] for s in missing],
        list(left_out.values()),
        parts=missing,
    )
    if again is None or condition.halt:
        return
    kept = 0
    for total, parts in again.items():
        entry = to[total]
        if _KEYWORDS in parts:
            ai_cache.keywords_save(
                condition.book, checksum=total, keywords=[], model=condition.model
            )
            condition.keywords += 1
        if _FACTS in parts:
            _facts_save(condition, entry, None, _mark_from(condition, entry, left_out[total]))
            kept += bool(entry.earlier and entry.earlier.facts)
    if kept:
        _log.warning("[AI] Documents: %d left out twice, earlier facts kept.", kept)


def _questions(
    condition: _Run,
    kind: str,
    entries: list[_Entry],
    documents: list[ai_jobs.Document],
    *,
    parts: Mapping[str, set[str]] | None = None,
) -> dict[str, set[str]] | None:
    """One session for a bundle; what is good in the answer is stored. With `parts` it is the
    follow-up question about them. Result: per checksum the parts (keywords, facts) that were
    missing in the answer; `None` if the session did not succeed (then the bundle stays open)."""
    values = condition.values
    with_keywords = kind in (_BOTH, _KEYWORDS)
    with_facts = kind != _KEYWORDS
    if parts is not None:
        with_keywords = with_keywords and any(_KEYWORDS in t for t in parts.values())
        with_facts = with_facts and any(_FACTS in t for t in parts.values())
    condition.bundle += 1
    job = ai_jobs.document_job(
        documents,
        keywords=values.keyword if with_keywords else None,
        facts=(values.facts_value() if with_facts else None),
        company=ai_jobs.Company(
            name=condition.round.value("company.name"), tag=condition.round.value("company.tag")
        ),
        extract_char=values.extract_at_most + HEADER_CHAR if with_facts else values.extract_char,
        read_day=condition.read_day,
        date_field_days=values.date_field_days,
        notes=kind == _NOTES,
    )
    to_total = {e.total: e for e in entries}
    allowed = {d.checksum: _mark_from(condition, to_total[d.checksum], d) for d in documents}

    def evaluate(text: str) -> dict[str, set[str]]:
        answer = _answered(text, job, again=parts is not None, what="Documents")
        missing: dict[str, set[str]] = {}
        for total in job.checksums:
            entry = to_total[total]
            if parts is not None:
                question = set(parts[total])
            else:
                question = _question(entry, with_keywords, with_facts)
            content = answer.content.get(total)
            open_ = set()
            if _KEYWORDS in question:
                words = content.get("keywords") if content is not None else None
                items = keywords_check(words, values.keyword.max_keywords)
                if items is None:
                    open_.add(_KEYWORDS)
                else:
                    ai_cache.keywords_save(
                        condition.book, checksum=total, keywords=items, model=condition.model
                    )
                    condition.keywords += 1
            if _FACTS in question:
                was_read = facts_check(
                    content,
                    values=values,
                    allowed=allowed[total].allowed,
                    months=allowed[total].months,
                    note=entry.note,
                    counter=condition.counter,
                )
                if was_read is None:
                    open_.add(_FACTS)
                else:
                    _facts_save(condition, entry, was_read, allowed[total])
            if open_:
                missing[total] = open_
        condition.date_fields += sum(len(m.date_fields) for m in allowed.values())
        answer.complete()
        return missing

    session = ai_session.execute(
        condition.round,
        condition.book,
        condition.connector,
        dossier_id=condition.dossier_id,
        step=domain.AiStep.DOCUMENTS,
        inputs=condition.inputs,
        category=condition.category,
        run=condition.run,
        job=lambda: domain.AiJob(task_type=TASK_TYPE, text=job.text),
        evaluate=evaluate,
        names=condition.names,
    )
    if session.round_end:
        condition.halt = True
    if session.result is not domain.Result.OK:
        _log.warning("[AI] Documents: batch stays open (%s).", session.result.value)
        return None
    return session.value


def _question(entry: _Entry, with_keywords: bool, with_facts: bool) -> set[str]:
    question = set()
    if with_keywords and entry.keyword:
        question.add(_KEYWORDS)
    if with_facts and entry.facts:
        question.add(_FACTS)
    return question


def _facts_save(
    condition: _Run, entry: _Entry, facts: Mapping[str, Any] | None, dates: Marks
) -> None:
    """Stores the facts with the version of the job and the edition of the excerpt, or
    `ONLY_FIRST_AND_LAST` if `dates` is a timeline (never in a core document). `facts` is `None`:
    the AI left the entry out; as its text is the same, the earlier facts stay, if there are any."""
    earlier = entry.earlier if facts is None else None
    chosen_by = ONLY_FIRST_AND_LAST if dates.timeline else entry.excerpt.edition
    ai_cache.facts_save(
        condition.book,
        checksum=entry.total,
        facts=earlier.facts if earlier else facts or {},
        job=task_list.facts_job(condition.version, chosen_by),
        total_look_up=earlier.total_look_up if earlier else False,
        model=earlier.model if earlier else condition.model,
    )
    condition.facts += 1


# --- Look-up of the quote total --------------------------------------------------------------


def look_up_job(documents: Sequence[ai_jobs.Document], values: Values) -> ai_jobs.BundleJob:
    """The job of the look-up: amounts from the text of each document, the answer in lines. Each
    checksum may occur only once (`ai_jobs.bundle`)."""
    types = values.lists.amount_type
    fields = (ai_jobs.AMOUNT_FIELD,)
    lines = [
        "# Read amounts",
        "",
        "No amount was found in the following documents. Read the amounts from the text, "
        "above all the total. Enter only what is written there; invent nothing.",
        "",
        "Amount types: " + (("only " + ", ".join(types)) if types is not None else "free"),
        "",
        *answer_lines.section(fields, count=len(documents)),
        ai_jobs.language_line(),
        "",
        f"## Entries ({len(documents)})",
        "",
    ]
    for number, document in enumerate(documents, start=1):
        lines += [
            f"### Entry {number}",
            f"Path: {document.rel_path}",
            "",
            document.text,
            "",
        ]
    return ai_jobs.BundleJob(
        text="\n".join(lines).rstrip("\n") + "\n",
        version="",
        date_fields=0,
        fields=fields,
        checksums=tuple(d.checksum for d in documents),
    )


def _look_up(condition: _Run, case: manifest.Manifest) -> None:
    """The due look-ups of the case, bundled; failed twice at the same state:
    none."""
    values = condition.values
    cache = ai_cache.facts_load(condition.book, {line.checksum for line in case.files})
    work_dir = condition.round.start.work_dir
    due = task_list.look_up_due(case, cache, values.total_from)
    if not due:
        return
    inputs = task_list.look_up_inputs(line.checksum for line in due)
    tally = ai_session.tally(
        condition.book,
        dossier_id=condition.dossier_id,
        unit=domain.AttemptAi(step=domain.AiStep.DOCUMENTS, inputs=inputs),
    )
    if tally.abandon:
        return
    documents = []
    for line in due:
        text = text_read(work_dir, line.checksum)
        if text is None:
            continue
        until, _ = word_places.number_at(text.text, values.look_up_max_char)
        documents.append(
            ai_jobs.Document(
                checksum=line.checksum,
                rel_path=line.rel_path,
                kind=line.kind,
                date="",
                text=text.text[:until],
            )
        )
    for bundle in ai_jobs.bundle(
        documents, max_documents=values.bundle_max_documents, max_char=values.bundle_max_char
    ):
        _look_up_bundle(condition, bundle, cache, inputs)
        if condition.halt:
            return


def _look_up_bundle(
    condition: _Run,
    bundle: list[ai_jobs.Document],
    cache: Mapping[str, ai_cache.Facts],
    inputs: str,
) -> None:
    """Ask a bundle, ask for missing documents once more, then "asked, no amount"."""
    missing = _look_up_questions(condition, bundle, cache, inputs)
    if not missing or condition.halt:
        return
    again = [d for d in bundle if d.checksum in missing]
    missing = _look_up_questions(condition, again, cache, inputs, again=True)
    if missing is None or condition.halt:
        return
    for total in missing:
        _look_up_save(condition, total, cache[total], [])


def _look_up_save(
    condition: _Run, total: str, old: ai_cache.Facts, amounts: list[dict[str, Any]]
) -> None:
    """Stores a document as looked up; the amounts that it already had stay."""
    so_far = _objects(old.facts.get("amounts"))
    ai_cache.facts_save(
        condition.book,
        checksum=total,
        facts={**old.facts, "amounts": [*so_far, *amounts]},
        job=old.job,
        total_look_up=True,
        model=condition.model,
    )
    condition.look_up += 1


def _look_up_questions(
    condition: _Run,
    bundle: list[ai_jobs.Document],
    cache: Mapping[str, ai_cache.Facts],
    inputs: str,
    *,
    again: bool = False,
) -> set[str] | None:
    """One session for a bundle; the documents in the answer are stored. Result: the checksums that
    were missing in it, nothing of them is stored; `None` if the session did not succeed."""
    job = look_up_job(bundle, condition.values)

    def evaluate(text: str) -> set[str]:
        answer = _answered(text, job, again=again, what="Look-up")
        for total, content in answer.content.items():
            amounts = amount_check(content.get("amounts"), condition.values, condition.counter)
            _look_up_save(condition, total, cache[total], amounts)
        answer.complete()
        return set(job.checksums) - set(answer.content)

    condition.bundle += 1
    session = ai_session.execute(
        condition.round,
        condition.book,
        condition.connector,
        dossier_id=condition.dossier_id,
        step=domain.AiStep.DOCUMENTS,
        inputs=inputs,
        category=condition.category,
        run=condition.run,
        job=lambda: domain.AiJob(task_type=TASK_TYPE, text=job.text),
        evaluate=evaluate,
        names=condition.names,
    )
    if session.round_end:
        condition.halt = True
    if session.result is not domain.Result.OK:
        _log.warning("[AI] Look-up stays open (%s).", session.result.value)
        return None
    return session.value
