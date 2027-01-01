"""Dates in the text of a document: which days and months it names, and which of them it supports.

The forms and the month names come from the config; only ISO is fixed here. Without a file, AI or
ledger: text and values in, dates out.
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


def _date_pattern(names: Iterable[str], date_patterns: Iterable[str]) -> list[re.Pattern[str]]:
    """ISO and the date forms of the config; `{month_name}` in a form becomes the names and
    abbreviations of the months (longest first)."""
    words = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    month_names = f"(?:{words or '(?!)'})"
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
    months: Sequence[str],
    date_patterns: Sequence[str],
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
    document (`core`) all do."""
    find = find_data(
        text,
        months,
        date_patterns,
        year_from=year_from,
        year_until=year_until,
    )
    data = list(dict.fromkeys([*find, *extra]))
    fields: list[date] = []
    if read_day is not None and change is not None:
        nearby = timedelta(days=date_field_days)
        fields = [d for d in data if abs(d - read_day) <= nearby and d > change]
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
    allowed = frozenset(row if row else data)
    return Marks(
        allowed=allowed,
        months=frozenset([*facts, *((d.year, d.month) for d in allowed)]),
        date_fields=tuple(fields),
        timeline=row,
    )
