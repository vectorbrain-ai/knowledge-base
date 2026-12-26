"""Settings change: sets values of the config together with the refill orders they need.

The one way for `vbkb set` and the admin interface: both enter the same orders in `dossier.refill`
(`rules.refill_order`) in the same write, take out those of removed parts and say the same about
them (`render.refill_text`).
"""

import dataclasses
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock
from vbkb.config import write
from vbkb.render import refill_text
from vbkb.rules import refill_order


@dataclasses.dataclass(frozen=True, kw_only=True)
class Change:
    """`new`: what changed, with the orders entered and taken out. `consequences`: what
    this means for the finished dossiers, `None` if the change does not concern them. `refill`:
    `dossier.refill` afterwards."""

    new: dict[str, Any]
    consequences: refill_order.Consequences | None
    refill: list[Mapping[str, Any]]


def set_values(
    config: Path,
    values: Mapping[str, Any],
    reason: str,
    *,
    addons: Iterable[domain.AddonSettings] = (),
    remove: Iterable[str] = (),
    test: bool = False,
    before_writing: Callable[[Mapping[str, Any]], bool] | None = None,
) -> Change:
    """Like `write.set_values`, with the refill orders the change needs and without those of the
    parts it removes; with `test` everything is calculated and nothing written."""
    remove = tuple(remove)
    found: refill_order.Consequences | None = None
    refill: list[Mapping[str, Any]] = []

    def follow_up(
        before: Mapping[str, Any], after: Mapping[str, Any], raw: Mapping[str, Any]
    ) -> dict[str, Any]:
        nonlocal found, refill
        found = refill_order.of_change(before, after)
        # As written in the file, so that comments in other entries stay.
        written = write.spellings(dict(raw), refill_order.SETTING)
        refill = list(written[-1][0][written[-1][1]] if written else after[refill_order.SETTING])
        kept = refill_order.without(refill, found.removed) if found.removed else refill
        if not found.orders and len(kept) == len(refill):
            return {}
        refill = refill_order.entered(kept, found.orders, mark())
        return {refill_order.SETTING: refill}

    new = write.set_values(
        config,
        values,
        reason,
        addons=addons,
        remove=remove,
        test=test,
        follow_up=follow_up if refill_order.KEYS & {*values, *remove} else None,
        before_writing=before_writing,
    )
    return Change(new=new, consequences=found, refill=refill)


def mark() -> str:
    """The mark of a new order: date and time."""
    return clock.time_fact(clock.now())


def as_data(consequences: refill_order.Consequences) -> dict[str, Any]:
    """The consequences with their sentences, only with values JSON knows. Each of the `parts` also
    has its own `groups` and `notes`, as if only this part were affected."""
    return {
        **_sentences(consequences),
        "parts": [
            {
                "part": entry.part,
                "name": refill_text.name(entry),
                "verdict": entry.verdict.value,
                "reasons": [reason.value for reason in entry.reasons],
                "all_facts": entry.all_facts,
                **_sentences(
                    dataclasses.replace(
                        consequences,
                        entries=(entry,),
                        reads_documents=consequences.reads_documents and entry.all_facts,
                    )
                ),
            }
            for entry in consequences.entries
        ],
        "orders": list(consequences.orders),
        "staying": list(refill_text.staying(consequences)),
        "error": list(consequences.error),
    }


def _sentences(consequences: refill_order.Consequences) -> dict[str, Any]:
    return {
        "groups": [
            {"kind": group.kind, "title": group.title, "lines": list(group.lines)}
            for group in refill_text.groups(consequences)
        ],
        "notes": list(refill_text.notes(consequences)),
    }
