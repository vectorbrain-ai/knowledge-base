"""Refill order: which orders in `dossier.refill` a change of the settings brings along, and what it
means for the finished dossiers.

`of_change` compares the values of the settings before and afterwards with `shape_change`;
`entered` puts the orders into the list, `without` takes those of removed parts out. The admin
interface and `vbkb set` both use this, so the same change has the same consequences in both.

An invalid shape is compared too, since one change in two commands (first the page, then its value
lists) can pass through one: without that, neither command would enter what the change needs. While
the shape is invalid, no order is carried out.

Pure: knows neither the config file nor the clock, and no texts for people.
"""

import dataclasses
from collections.abc import Collection, Mapping, Sequence
from typing import Any

from vbkb.config import page_shape
from vbkb.rules import shape_change

SETTING = "dossier.refill"
# The settings whose change has consequences for the finished dossiers here.
KEYS = frozenset({page_shape.PAGE, page_shape.HEADER, page_shape.VALUE_LISTS, SETTING})

_FACTS = "facts"
_EVERYWHERE = (shape_change.Reason.NEW_PART, shape_change.Reason.FIRST_FACTS)


@dataclasses.dataclass(frozen=True, kw_only=True)
class Consequences:
    """What a change means for the finished dossiers.

    `entries`: the judgment per part. `orders`: the parts that need an order the change does not
    hold yet. `reads_documents`: with the first snippet of source "facts" the AI also begins to
    read the facts of all documents. `facts_together`: there are several such snippets, and the AI
    always writes them together. `waiting`: affected parts for which an earlier order is already in
    the list and no new one is added; whether it is done is only known to the ledger. `removed`:
    the parts the change takes out of the dossier, so that their orders go too; none while the new
    shape is invalid, since the next command may bring them back. `error`: why the new shape is
    invalid."""

    entries: tuple[shape_change.Entry, ...]
    orders: tuple[str, ...]
    reads_documents: bool
    facts_together: bool
    waiting: tuple[str, ...]
    removed: tuple[str, ...]
    error: tuple[str, ...]


def of_change(before: Mapping[str, Any], after: Mapping[str, Any]) -> Consequences:
    """The consequences of a change from the values of all settings `before` to those `after`."""
    old, new = page_shape.of_values(before), page_shape.of_values(after)
    known = {(order["part"], order["mark"]) for order in before[SETTING]}
    ordered = {o["part"] for o in after[SETTING] if (o["part"], o["mark"]) not in known}
    entries = shape_change.judge(
        _comparable(old), _comparable(new), misc=after["dossier.misc"], ordered=ordered
    )
    facts = new.snippet(_FACTS)
    entries = _facts_along(entries or (), {snippet.part for snippet in facts})
    orders = tuple(part for part in shape_change.orders(entries) if part not in ordered)
    # As written: an order in another case is never carried out.
    earlier = {order["part"] for order in after[SETTING]} - ordered - {*orders}
    return Consequences(
        entries=entries,
        orders=orders,
        reads_documents=bool(facts) and not old.snippet(_FACTS),
        facts_together=len(facts) > 1,
        waiting=tuple(e.part for e in entries if e.part in earlier and _refillable(e, new)),
        removed=_removed(entries, old, new),
        error=new.error,
    )


def entered(
    orders: Sequence[Mapping[str, Any]], parts: Sequence[str], mark: str
) -> list[Mapping[str, Any]]:
    """The list `orders` with one order per part under `mark`. It takes the place of earlier orders
    for this part (case does not matter), so the list does not grow; the others stay as they are,
    also those that are done: without them their part would get new attempts."""
    result = list(orders)
    for part in parts:
        places = [n for n, o in enumerate(result) if _same(o.get("part", ""), part)]
        new = {"part": part, "mark": mark}
        if places:
            result[places[0]] = new
            result = [o for n, o in enumerate(result) if n not in places[1:]]
        else:
            result.append(new)
    return result


def without(orders: Sequence[Mapping[str, Any]], parts: Collection[str]) -> list[Mapping[str, Any]]:
    """The list `orders` without those for these parts (case does not matter); the others stay as
    they are, also those that are done or name a part that never existed."""
    return [o for o in orders if not any(_same(o.get("part", ""), part) for part in parts)]


# --- Helpers --------------------------------------------------------------------------------


def _same(one: str, other: str) -> bool:
    return one.casefold() == other.casefold()


def _removed(
    entries: Sequence[shape_change.Entry], old: page_shape.PageShape, new: page_shape.PageShape
) -> tuple[str, ...]:
    if not new.valid:
        return ()
    snippets = tuple(e.part for e in entries if shape_change.Reason.PART_REMOVED in e.reasons)
    header = old.header_fields and not new.header_fields
    return (*snippets, shape_change.HEADER) if header else snippets


def _refillable(entry: shape_change.Entry, new: page_shape.PageShape) -> bool:
    """Whether an order for this part can be carried out in the new shape."""
    if entry.part == shape_change.HEADER:
        return bool(new.header_fields)
    return (
        entry.part != shape_change.WHOLE_PAGE
        and shape_change.Reason.PART_REMOVED not in entry.reasons
    )


def _comparable(shape: page_shape.PageShape) -> page_shape.PageShape:
    """The shape as `judge` can compare it even if it is invalid, so that a mistake corrected by the
    next command neither loses an order nor brings one along that nobody needs:

    - A section with snippets and an unknown source counts as "ai".
    - Of several snippets with the same file name the first one counts.
    - Snippets with an empty or reserved file name do not count.

    A snippet with a wrong file name cannot be matched with the one that is meant. It counts as
    removed, and as new once the name is corrected; a field added along with the mistake then gets
    no order. An inadmissible name (a space, for instance) is compared like any other."""
    if shape.valid:
        return shape
    seen = {"", *page_shape.RESERVED}
    sections = []
    for section in shape.sections:
        if section.snippet and section.source not in page_shape.SOURCES:
            section = dataclasses.replace(section, source="ai")
        if section.source in page_shape.WITH_SNIPPETS:
            own = []
            for snippet in section.snippet:
                name = snippet.part.casefold()
                if name not in seen:
                    seen.add(name)
                    own.append(snippet)
            section = dataclasses.replace(section, snippet=tuple(own))
        sections.append(section)
    return dataclasses.replace(shape, sections=tuple(sections), error=())


def _facts_along(
    entries: Sequence[shape_change.Entry], facts: Collection[str]
) -> tuple[shape_change.Entry, ...]:
    """If a part with source "facts" is written in every dossier, those of which only the display
    changes are written along too."""
    if not any(
        entry.all_facts
        and (entry.verdict is shape_change.Verdict.REFILL or entry.reasons[0] in _EVERYWHERE)
        for entry in entries
    ):
        return tuple(entries)
    return tuple(
        dataclasses.replace(
            entry,
            verdict=shape_change.Verdict.FILLS_ITSELF,
            reasons=(shape_change.Reason.WITH_FACTS, *entry.reasons),
            all_facts=True,
        )
        if entry.verdict is shape_change.Verdict.DISPLAY and entry.part in facts
        else entry
        for entry in entries
    )
