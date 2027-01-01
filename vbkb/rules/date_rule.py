"""Dates in the text of a document: which days and months it names, and which of them it supports.

The forms, the month names and the words of a period come from the config; only ISO and the dashes
of a period are fixed here. Without a file, AI or ledger: text and values in, dates out.
"""

import dataclasses
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta

from vbkb.config import registry

YEAR_FROM = 1990
YEAR_UNTIL = 2049
ABBREVIATION_LENGTH = 3

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


def month_numbers(months: Sequence[str]) -> dict[str, int]:
    """Per name and abbreviation of a month (lowercase) its number."""
    names: dict[str, int] = {}
    for number, month in enumerate(months, start=1):
        if month.strip():
            for name in (month.strip(), month.strip()[:ABBREVIATION_LENGTH]):
                names.setdefault(name.casefold(), number)
    return names


# ISO stays fixed in the code, free of any language; the other forms come from the config.
ISO = re.compile(r"(?<![\d.\-])(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?![\d\-])")


# The dashes of a period belong to no language either. None after a line break: that is a list.
_DASH = r"[^\S\r\n]*[\-–—]\s*"
# What stands directly behind the number of a day: a dot or an ending such as "th".
_DAY_ENDING = r"(?:\.|[^\W\d_]{1,3})"
# The start of a period begins neither within a number or word nor behind one of these signs.
_START_FREE = r"(?<![\w.,:/\-–—])"
_START_MAX_CHAR = 200


def _any_of(names: Iterable[str]) -> str:
    """The names as an expression, the longest first; without names it finds nothing."""
    words = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    return f"(?:{words or '(?!)'})"


def _date_pattern(names: Iterable[str], date_patterns: Iterable[str]) -> list[re.Pattern[str]]:
    """ISO and the date forms of the config; `{month_name}` in a form becomes the names and
    abbreviations of the months (longest first)."""
    month_names = _any_of(names)
    return [
        ISO,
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


def range_starts(
    text: str,
    months: Sequence[str],
    date_patterns: Sequence[str],
    range_words: Sequence[str],
    *,
    year_from: int = YEAR_FROM,
    year_until: int = YEAR_UNTIL,
) -> tuple[date, ...]:
    """The starts of periods that name their year only at the end ("D.M.-D.M.YYYY", "15 to 17
    March 2026"), in the order of the text, each day once.

    Directly before a whole date in a form of the config (`find_data`) there must be a dash or one
    of `range_words` (literal, whole words, any case) and before it a day, with or without a month.
    The start is read in the form of its end, so day and month have the same order. Without a month
    it has that of the end. The year is that of the end, or the one before if the month of the
    start is later in the year. A start behind its end does not count."""
    find: dict[date, None] = {}
    names = month_numbers(months)
    words = [r"\s+".join(map(re.escape, word.split())) for word in range_words if word.strip()]
    link = rf"(?:{_DASH}|\s*(?<!\w)(?:{'|'.join(words) or '(?!)'})\s+)"
    for hit in _date_hits(names, date_patterns, text):
        end = date_of_hit(hit.groupdict(), names, year_from=year_from, year_until=year_until)
        if end is None or hit.re is ISO:
            continue
        for whole in _start_as_date(text, hit, _any_of(names), link):
            start = hit.re.fullmatch(whole)
            if start is None:
                continue
            for year in (end.year, end.year - 1):
                found = start.groupdict() | {"year": f"{year:04d}"}
                day = date_of_hit(found, names, year_from=year_from, year_until=year_until)
                if day is not None and (day.month > end.month) == (year < end.year) and day <= end:
                    find.setdefault(day, None)
    return tuple(find)


def _start_as_date(text: str, hit: re.Match, month_names: str, link: str) -> list[str]:
    """What may be the start of a period before its end `hit`, completed with the rest of the end
    to a whole date; whether it is one, the form of the end decides."""
    month = "month_name" if hit.groupdict().get("month_name") else "month"
    day_first = hit.start("day") < hit.start(month)
    first, second = ("day", month) if day_first else (month, "day")
    between = text[hit.end(first) : hit.start(second)]
    rest = text[hit.end(second) : hit.end()]
    number = r"\d{1,2}"
    beginning = max(0, hit.start() - _START_MAX_CHAR)

    def before(start: str, behind: str = "") -> str:
        pattern = rf"{_START_FREE}(?P<start>{start}){behind}{link}\Z"
        found = re.compile(pattern, re.IGNORECASE).search(text, beginning, hit.start())
        return found["start"] if found else ""

    if not day_first:
        # "March 15-17, 2026": the start stands within the hit.
        within = re.compile(rf"(?P<start>\D*{number}{_DAY_ENDING}?){link}", re.IGNORECASE)
        rest = re.sub(r"^[^\W\d_]{1,3}", "", rest)
        if found := within.fullmatch(text, hit.end(month), hit.start("day")):
            return [text[hit.start() : hit.end(month)] + found["start"] + rest]
    if month == "month":
        # With dots the last one belongs to the start: "D.M." is one, a number such as "2.3" is not.
        dot = r"\." if day_first and rest.startswith(".") else ""
        start = before(number + re.escape(between) + number, dot)
    elif day_first:
        start = before(rf"{number}\D{{0,20}}?{month_names}", r"\.?")
    else:
        start = before(rf"{month_names}\D{{1,20}}?{number}{_DAY_ENDING}?")
    whole = [start + rest] if start else []
    if day_first:
        ending = r"\." if between.startswith(".") else f"{_DAY_ENDING}?"
        if start := before(number + ending):
            month_on = re.sub(f"^{_DAY_ENDING}", "", between) + text[hit.start(month) : hit.end()]
            whole.append(start + month_on)
    return whole


def _month_pattern(names: Iterable[str]) -> re.Pattern[str]:
    return re.compile(
        rf"(?<![\w.])(?P<wm>{_any_of(names)})\b\.?\s+(?P<wj>\d{{4}})(?!\d)"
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
    months: Sequence[str],
    date_patterns: Sequence[str],
    range_words: Sequence[str],
    year_from: int,
    year_until: int,
    timeline_starting_at: int,
    date_field_days: int,
    read_day: date | None,
    change: date | None,
    extra: Iterable[date] = (),
    core: bool = False,
) -> Marks:
    """The dates of a document: from the text, plus `extra` (send date, name of a mail).

    Without a read day there is no check for date fields; a date at most `date_field_days`
    from the read day, newer than the last change of the file, is a date field. From
    `timeline_starting_at` different dates only the earliest and the latest count; in a core
    document (`core`) all do. The starts of periods (`range_starts`) do not add to this number
    and do not count in a timeline."""
    find = find_data(
        text,
        months,
        date_patterns,
        year_from=year_from,
        year_until=year_until,
    )
    data = list(dict.fromkeys([*find, *extra]))

    def is_field(day: date) -> bool:
        if read_day is None or change is None:
            return False
        return abs(day - read_day) <= timedelta(days=date_field_days) and day > change

    fields = [d for d in data if is_field(d)]
    data = [d for d in data if d not in fields]
    facts = find_months(
        text,
        months,
        date_patterns,
        year_from=year_from,
        year_until=year_until,
    )
    timeline = not core and len(data) >= timeline_starting_at
    row = (min(data), max(data)) if timeline else None
    if row is None:
        starts = range_starts(
            text,
            months,
            date_patterns,
            range_words,
            year_from=year_from,
            year_until=year_until,
        )
        fields += [d for d in starts if is_field(d) and d not in fields]
        data += [d for d in starts if d not in fields]
    allowed = frozenset(row if row else data)
    return Marks(
        allowed=allowed,
        months=frozenset([*facts, *((d.year, d.month) for d in allowed)]),
        date_fields=tuple(fields),
        timeline=row,
    )
