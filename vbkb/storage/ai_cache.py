"""The AI cache: keywords and facts per document, stored by checksum in the ledger.

Owner of the tables `keyword` and `fact` (`docs/ai/data-and-storage.md`); written and read
via `ledger`. Per checksum the last appended line applies; old lines stay.
The task list loads the cache as a whole (`keywords_load`, `facts_load`); the steps on the
documents and key facts of a dossier name its checksums. An empty ledger is an empty cache.

The content of the columns `keywords` and `facts` is JSON; a line that cannot be read like
that is never skipped or corrected but is a `ValueError` with the checksum.
"""

import dataclasses
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from vbkb.storage import ledger

CHECKSUM = re.compile(r"[0-9a-f]{64}")

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Keywords:
    """The keywords of a content. `without`: none were found (the question counts as
    asked and is not repeated)."""

    checksum: str
    keywords: tuple[str, ...]
    without: bool
    model: str
    date: datetime


@_fixed
class Facts:
    """The facts of a content (JSON object), plus the job version it was asked with,
    whether the full text was the basis and whether the total was looked up again."""

    checksum: str
    facts: dict[str, Any]
    job: str
    full: bool
    total_look_up: bool
    model: str
    date: datetime


# --- Keywords --------------------------------------------------------------------------------


def keywords_load(
    book: ledger.Ledger, checksums: Iterable[str] | None = None
) -> dict[str, Keywords]:
    """Per checksum the last line, in the order in which it was written; `checksums`: only
    these (`None` = all)."""
    return {
        line.checksum: Keywords(
            checksum=line.checksum,
            keywords=_list(line),
            without=line.without,
            model=line.model,
            date=line.date,
        )
        for line in ledger.keyword_lines(book, checksums)
    }


def keywords_save(
    book: ledger.Ledger,
    *,
    checksum: str,
    keywords: Sequence[str],
    model: str,
    without: bool | None = None,
) -> Keywords:
    """Appends the keywords of a content; they replace earlier ones for the same checksum.

    `without` is, if not given, yes exactly when the list is empty. A checksum that is not one,
    a keyword that is not a non-empty text, or a `without` contradicting the list is a
    `ValueError`; nothing is written then.
    """
    _checksum(checksum)
    if isinstance(keywords, str) or not all(isinstance(word, str) and word for word in keywords):
        raise ValueError(f"Keywords must be a list of non-empty texts: {keywords!r}")
    items = tuple(keywords)
    if without is None:
        without = not items
    if without and items:
        raise ValueError(f'"no keywords" combined with keywords: {items!r}')
    line = ledger.keyword_enter(
        book,
        checksum=checksum,
        keywords=json.dumps(list(items), ensure_ascii=False),
        without=without,
        model=model,
    )
    return Keywords(checksum=checksum, keywords=items, without=without, model=model, date=line.date)


def _list(line: ledger.KeywordLine) -> tuple[str, ...]:
    try:
        value = json.loads(line.keywords)
    except json.JSONDecodeError as error:
        raise ValueError(f"Keywords for {line.checksum} are not JSON") from error
    if not isinstance(value, list) or not all(isinstance(word, str) for word in value):
        raise ValueError(f"Keywords for {line.checksum} are not a list of texts")
    return tuple(value)


# --- Facts -----------------------------------------------------------------------------------


def facts_load(book: ledger.Ledger, checksums: Iterable[str] | None = None) -> dict[str, Facts]:
    """Per checksum the last line, in the order in which it was written; `checksums`: only
    these (`None` = all)."""
    return {
        line.checksum: Facts(
            checksum=line.checksum,
            facts=_object(line),
            job=line.job,
            full=line.full,
            total_look_up=line.total_look_up,
            model=line.model,
            date=line.date,
        )
        for line in ledger.fact_lines(book, checksums)
    }


def facts_save(
    book: ledger.Ledger,
    *,
    checksum: str,
    facts: Mapping[str, Any],
    job: str,
    full: bool,
    total_look_up: bool,
    model: str,
) -> Facts:
    """Appends the facts of a content; they replace earlier ones for the same checksum.

    A checksum that is not one, facts that are not a JSON object, or an empty
    job is a `ValueError`; nothing is written then.
    """
    _checksum(checksum)
    if not isinstance(facts, Mapping):
        raise ValueError(f"Facts must be an object, not {type(facts).__name__}")
    try:
        text = json.dumps(dict(facts), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Facts cannot be written as JSON: {error}") from error
    line = ledger.fact_enter(
        book,
        checksum=checksum,
        facts=text,
        job=job,
        full=full,
        total_look_up=total_look_up,
        model=model,
    )
    return Facts(
        checksum=checksum,
        facts=json.loads(text),
        job=job,
        full=full,
        total_look_up=total_look_up,
        model=model,
        date=line.date,
    )


def _object(line: ledger.FactLine) -> dict[str, Any]:
    try:
        value = json.loads(line.facts)
    except json.JSONDecodeError as error:
        raise ValueError(f"Facts for {line.checksum} are not JSON") from error
    if not isinstance(value, dict):
        raise ValueError(f"Facts for {line.checksum} are not an object")
    return value


def _checksum(value: object) -> None:
    if not isinstance(value, str) or CHECKSUM.fullmatch(value) is None:
        raise ValueError(f"not a checksum: {value!r}"[:200])
