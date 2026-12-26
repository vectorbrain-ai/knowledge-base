"""Shape change: what a change of `dossier.page`, `dossier.header_fields` or the value lists means
for the finished dossiers.

`judge` compares two shapes of `config.page_shape` and delivers one entry per part of the dossier
that is affected (a snippet, the header as `HEADER`, the page itself as `WHOLE_PAGE`), with the
strongest verdict and all reasons. The verdicts follow from how a finished dossier is refilled: a
part is written anew if it is missing or no longer fits its fields (`page_shape.missing`). A field
that is merely new does not make a part missing, so it needs an order (`dossier.refill`).

A changed type fills itself only if no value of the old type can fit the new one (text, list,
period and entries are written differently in the file). Between types written alike (text, case,
date, value) old values can stay valid, so that needs an order.

The AI writes all parts with source "facts" together. If one of them is written anew in every
dossier, the others are too, also those that would otherwise stay (`Reason.WITH_FACTS`).

A part for which a person orders the refill in the same change (`ordered`) is written anew too.

Names of parts that differ only in case are the same part, as in `config.page_shape`: where the
file system ignores case, the old file is still found and nothing would be filled by itself.

Pure: knows neither the config file nor the dossiers, and no texts for people.
"""

import dataclasses
import enum
from collections.abc import Collection, Iterator, Mapping, Sequence

from vbkb.config import page_shape

HEADER = "header"  # Name of the header in the entries, like its file in the dossier.
WHOLE_PAGE = ""  # Name in the entry about the page itself; it has no title either.

_FACTS = "facts"
# How the values of a type are written in the file; types not named here are single texts.
_WRITTEN = {"texts": "list", "values": "list", "period": "period", "entries": "entries"}
_WITH_TERMS = ("value", "values")

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Verdict(enum.StrEnum):
    """What happens to a part in the finished dossiers; the weakest first."""

    DISPLAY = "display"  # Only the page is rebuilt, without AI.
    KEEP = "keep"  # The content stays until a person orders the refill.
    FILLS_ITSELF = "fills_itself"  # The AI writes the part without an order.
    REFILL = "refill"  # The AI has to write the part anew, an order is needed.


class Reason(enum.StrEnum):
    """Why a part has its verdict."""

    ORDER = "order"
    TITLE = "title"
    CAPTION = "caption"
    IN_HEADER = "in_header"
    FIELD_REMOVED = "field_removed"
    PART_REMOVED = "part_removed"
    INSTRUCTION = "instruction"
    VALUE_LIST = "value_list"
    # Dossiers that hold a term no longer allowed are refilled without an order, the others stay.
    TERMS_REMOVED = "terms_removed"
    SOURCE = "source"
    NEW_PART = "new_part"
    FIRST_FACTS = "first_facts"
    WITH_FACTS = "with_facts"  # Another part with source "facts" is written in every dossier.
    # Only dossiers in which the field was filled; where it was empty, the part stays.
    TYPE_UNFIT = "type_unfit"
    TYPE = "type"
    FIELD_NEW = "field_new"
    FIELD_MOVED = "field_moved"
    ORDERED = "ordered"  # A person orders the refill in the same change.

    @property
    def verdict(self) -> Verdict:
        return _VERDICT.get(self, Verdict.DISPLAY)


_VERDICT = {
    Reason.INSTRUCTION: Verdict.KEEP,
    Reason.VALUE_LIST: Verdict.KEEP,
    Reason.TERMS_REMOVED: Verdict.KEEP,
    Reason.SOURCE: Verdict.KEEP,
    Reason.NEW_PART: Verdict.FILLS_ITSELF,
    Reason.FIRST_FACTS: Verdict.FILLS_ITSELF,
    Reason.WITH_FACTS: Verdict.FILLS_ITSELF,
    Reason.TYPE_UNFIT: Verdict.FILLS_ITSELF,
    Reason.TYPE: Verdict.REFILL,
    Reason.FIELD_NEW: Verdict.REFILL,
    Reason.FIELD_MOVED: Verdict.REFILL,
    Reason.ORDERED: Verdict.REFILL,
}
_WEIGHT = {verdict: weight for weight, verdict in enumerate(Verdict)}
# Reasons why the AI writes a part in every finished dossier without an order.
_NEW_EVERYWHERE = (Reason.NEW_PART, Reason.FIRST_FACTS)
_RANK = {reason: rank for rank, reason in enumerate(Reason)}


@_fixed
class Entry:
    """The judgment about one part: its name, the title of its section (empty for the header and
    the page), the verdict and the reasons, the decisive ones first. `all_facts`: if the AI writes
    this part anew, it writes all parts with source "facts" anew."""

    part: str
    title: str
    verdict: Verdict
    reasons: tuple[Reason, ...]
    all_facts: bool = False


@_fixed
class _Part:
    """A snippet with the source of its section."""

    snippet: page_shape.Snippet
    source: str


@_fixed
class _Compare:
    """Both shapes, and the field names that are gone from a place (part and field above)."""

    old: page_shape.PageShape
    new: page_shape.PageShape
    gone: frozenset[str]


def judge(
    old: page_shape.PageShape,
    new: page_shape.PageShape,
    *,
    misc: str,
    ordered: Collection[str] = (),
) -> tuple[Entry, ...] | None:
    """The affected parts in the order of the new page, then the header, the page itself and the
    removed parts; empty if nothing changes for finished dossiers. `None` if one of the shapes is
    invalid: then there is no judgment.

    `misc` is the name of the field that every snippet gets by itself (`dossier.misc`); switched
    on, it does not count as a new field. Whether updates rewrite a part (`update`) changes
    nothing in finished dossiers and is not named. `ordered` are the parts whose refill a person
    orders in the same change, written as in the new shape; a new part is written without that.
    """
    if not (old.valid and new.valid):
        return None
    before, now = _parts(old), _parts(new)
    places = _places(new)
    gone = frozenset(place[-1] for place in _places(old) - places)
    compare = _Compare(old=old, new=new, gone=gone)
    first_facts = not old.snippet(_FACTS)
    reasons = {
        name: _part_reasons(before[name], part, compare, first_facts=first_facts, misc=misc)
        if name in before
        else {Reason.NEW_PART}
        for name, part in now.items()
    }
    for name, part in now.items():
        if name in before and part.snippet.part in ordered:
            reasons[name].add(Reason.ORDERED)
    _write_facts_along([reasons[name] for name, part in now.items() if part.source == _FACTS])
    entries = [
        _entry(part.snippet, reasons[name], facts=part.source == _FACTS)
        for name, part in now.items()
    ]
    header = _field_reasons(old.header_fields, new.header_fields, compare)
    if new.header_fields and HEADER in ordered:
        header.add(Reason.ORDERED)
    entries.append(_entry(HEADER, header))
    kept = before.keys() & now.keys()
    if _layout(old, kept) != _layout(new, kept):
        entries.append(_entry(WHOLE_PAGE, {Reason.ORDER}))
    for name, part in before.items():
        if name not in now:
            entries.append(_entry(part.snippet, {Reason.PART_REMOVED}))
    return tuple(entry for entry in entries if entry is not None)


def orders(entries: Sequence[Entry]) -> tuple[str, ...]:
    """The parts that need an order in `dossier.refill`."""
    return tuple(entry.part for entry in entries if entry.verdict is Verdict.REFILL)


# --- Helpers --------------------------------------------------------------------------------


def _write_facts_along(facts: Sequence[set[Reason]]) -> None:
    """Adds `WITH_FACTS` to the reasons of the facts parts that are only written because another
    one is written in every dossier. Parts of which only the display changes stay as they are."""
    everywhere = [
        any(r in _NEW_EVERYWHERE or r.verdict is Verdict.REFILL for r in reasons)
        for reasons in facts
    ]
    if any(everywhere):
        for itself, reasons in zip(everywhere, facts, strict=True):
            if not itself and any(r.verdict is not Verdict.DISPLAY for r in reasons):
                reasons.add(Reason.WITH_FACTS)


def _entry(
    part: page_shape.Snippet | str, reasons: set[Reason], *, facts: bool = False
) -> Entry | None:
    if not reasons:
        return None
    ordered = sorted(reasons, key=lambda reason: (-_WEIGHT[reason.verdict], _RANK[reason]))
    verdict = ordered[0].verdict
    return Entry(
        part=part if isinstance(part, str) else part.part,
        title="" if isinstance(part, str) else part.section,
        verdict=verdict,
        reasons=tuple(ordered),
        all_facts=facts and verdict is not Verdict.DISPLAY,
    )


def _parts(shape: page_shape.PageShape) -> dict[str, _Part]:
    """The snippets in page order by name (`casefold`); snippets left over in other sections do
    not count."""
    return {
        snippet.part.casefold(): _Part(snippet=snippet, source=section.source)
        for section in shape.sections
        if section.source in page_shape.WITH_SNIPPETS
        for snippet in section.snippet
    }


def _places(shape: page_shape.PageShape) -> set[tuple[str, str, str]]:
    """Every field with its place: part, field above (or empty) and name."""

    def of(part: str, fields: Sequence[page_shape.Field]) -> Iterator[tuple[str, str, str]]:
        for field in fields:
            yield part, "", field.name
            for under in field.subfields:
                yield part, field.name, under.name

    result = set(of(HEADER, shape.header_fields))
    for name, part in _parts(shape).items():
        result.update(of(name, part.snippet.fields))
    return result


def _layout(shape: page_shape.PageShape, kept: set[str]) -> list[tuple[object, ...]]:
    """What the page itself shows: the order of the kept parts, the fixed texts and program blocks
    and the place of the links."""
    result: list[tuple[object, ...]] = []
    for section in shape.sections:
        if section.source in page_shape.WITH_SNIPPETS:
            names = tuple(n for s in section.snippet if (n := s.part.casefold()) in kept)
            if names:
                result.append((names, section.links))
        else:
            content = section.script if section.source == "script" else section.text
            result.append((section.source, section.title, content, section.links))
    return result


def _part_reasons(
    old: _Part, new: _Part, compare: _Compare, *, first_facts: bool, misc: str
) -> set[Reason]:
    reasons = _field_reasons(old.snippet.fields, new.snippet.fields, compare, misc=misc)
    if old.snippet.section != new.snippet.section:
        reasons.add(Reason.TITLE)
    if old.snippet.instruction.strip() != new.snippet.instruction.strip():
        reasons.add(Reason.INSTRUCTION)
    if old.source != new.source:
        # The content still fits and stays. Only the first facts part of all makes the key facts
        # due everywhere, because no dossier holds a fingerprint of its facts yet.
        first = new.source == _FACTS and first_facts
        reasons.add(Reason.FIRST_FACTS if first else Reason.SOURCE)
    return reasons


def _field_reasons(
    old: Sequence[page_shape.Field],
    new: Sequence[page_shape.Field],
    compare: _Compare,
    *,
    misc: str = "",
) -> set[Reason]:
    """The reasons from one level of fields and the subfields below it."""
    before = {field.name: field for field in old}
    now = {field.name: field for field in new}
    reasons: set[Reason] = set()
    for name, field in now.items():
        if name in before:
            reasons |= _one_field(before[name], field, compare)
        elif not misc or name != misc:
            reasons.add(Reason.FIELD_MOVED if name in compare.gone else Reason.FIELD_NEW)
    if before.keys() - now.keys():
        reasons.add(Reason.FIELD_REMOVED)
    if [name for name in before if name in now] != [name for name in now if name in before]:
        reasons.add(Reason.ORDER)
    return reasons


def _one_field(old: page_shape.Field, new: page_shape.Field, compare: _Compare) -> set[Reason]:
    reasons: set[Reason] = set()
    if old.caption != new.caption:
        reasons.add(Reason.CAPTION)
    if old.header != new.header:
        reasons.add(Reason.IN_HEADER)
    if old.instruction.strip() != new.instruction.strip():
        reasons.add(Reason.INSTRUCTION)
    if old.type != new.type:
        alike = _WRITTEN.get(old.type) == _WRITTEN.get(new.type)
        reasons.add(Reason.TYPE if alike else Reason.TYPE_UNFIT)
        return reasons
    if new.type in _WITH_TERMS:
        before = _terms(old, compare.old.value_lists)
        now = _terms(new, compare.new.value_lists)
        if before - now:
            reasons.add(Reason.TERMS_REMOVED)
        elif before != now:
            reasons.add(Reason.VALUE_LIST)
    return reasons | _field_reasons(old.subfields, new.subfields, compare)


def _terms(field: page_shape.Field, value_lists: Mapping[str, Sequence[str]]) -> set[str]:
    return set(value_lists.get(field.value_list, ()))
