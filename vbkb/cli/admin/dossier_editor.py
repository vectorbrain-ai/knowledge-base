"""What the editor of the dossier in the admin interface needs besides the settings: the rules of
the page shape, the search patterns fixed in the program and the templates of the set language; and
which dates the program reads (`read_dates`)."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from vbkb.config import dossier_templates, page_shape, registry
from vbkb.rules import date_rule
from vbkb.tasks import parties_occurrences

# Stands in the whole pattern for the postal code of the config.
POSTAL_CODE_MARK = "{postal_code}"


def data(language: str) -> dict[str, Any]:
    """`rules` (what `page_shape` allows; `program_fields` are the header fields the program writes
    itself), `patterns` (regular expressions of Python; `postal_code`
    and the date forms with the mark the page fills in) and `templates`."""
    return {
        "rules": {
            "types": list(page_shape.FIELD_TYPE),
            "header_types": list(page_shape.HEADER_TYPE),
            "sources": list(page_shape.SOURCES),
            "with_snippets": list(page_shape.WITH_SNIPPETS),
            "blocks": list(page_shape.BLOCKS),
            "reserved": list(page_shape.RESERVED),
            "program_fields": list(page_shape.PROGRAM_FIELDS),
        },
        "patterns": {
            "address": parties_occurrences.MAIL_EXPRESSION,
            "postal_code": parties_occurrences.postal_code_expression(POSTAL_CODE_MARK),
            "postal_code_mark": POSTAL_CODE_MARK,
            "month_mark": registry.MONTH_NAME,
            "month_abbreviation": date_rule.ABBREVIATION_LENGTH,
        },
        "templates": dossier_templates.of_language(language),
    }


def read_dates(hits: Iterable[Mapping[str, str]], months: Sequence[str]) -> dict[str, Any]:
    """For trying out a date form: `dates` holds per hit (its groups) the day the program reads
    (YYYY-MM-DD) or None if the hit is no date for it; `years` the first and last year that count.
    The page searches itself, so an unfavourable pattern never stops the server."""
    names = date_rule.month_numbers(months)
    return {
        "ok": True,
        "dates": [_date(hit, names) for hit in hits],
        "years": [date_rule.YEAR_FROM, date_rule.YEAR_UNTIL],
    }


def _date(hit: Mapping[str, str], names: Mapping[str, int]) -> str | None:
    try:
        day = date_rule.date_of_hit(hit, names)
    except (KeyError, ValueError, OverflowError):  # a part is missing, no number or too large
        return None
    return day.isoformat() if day else None
