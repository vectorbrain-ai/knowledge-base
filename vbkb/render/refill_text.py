"""Refill text: what a change of the settings means for the finished dossiers, in everyday language.

Turns `refill_order.Consequences` into sentences in the set language, for `vbkb set` and for the
admin interface alike. The lines stand in three groups: what the AI writes anew and what uses quota
(`QUOTA`), what works without AI (`FREE`), and what stays until a person orders the refill
(`KEEP`).

If a part is written in every finished dossier, only its decisive reason is explained: the others
no longer matter there. Otherwise every reason has its own line.
"""

import dataclasses

from vbkb.render import wording
from vbkb.rules import refill_order, shape_change

QUOTA = "quota"
FREE = "free"
KEEP = "keep"

_EVERYWHERE = (
    shape_change.Reason.NEW_PART,
    shape_change.Reason.FIRST_FACTS,
    shape_change.Reason.WITH_FACTS,
)
_KEEPS = (
    shape_change.Reason.INSTRUCTION,
    shape_change.Reason.VALUE_LIST,
    shape_change.Reason.SOURCE,
)
# In some dossiers the AI writes the part by itself, in the others it stays.
_PARTLY = (shape_change.Reason.TYPE_UNFIT, shape_change.Reason.TERMS_REMOVED)


@dataclasses.dataclass(frozen=True)
class Group:
    """Lines that belong together under a title."""

    kind: str
    title: str
    lines: tuple[str, ...]


def groups(consequences: refill_order.Consequences) -> tuple[Group, ...]:
    """The groups that have lines, in fixed order; one line per reason with all its parts."""
    parts: dict[str, dict[str, list[str]]] = {QUOTA: {}, FREE: {}, KEEP: {}}
    for entry in consequences.entries:
        for reason in _explained(entry):
            key = "page" if entry.part == shape_change.WHOLE_PAGE else reason.value
            parts[_kind(reason)].setdefault(key, []).append(name(entry))
    return tuple(
        Group(
            kind=kind,
            title=wording.text(f"refill.group.{kind}"),
            lines=tuple(
                wording.text(
                    "refill.line", parts=", ".join(names), text=wording.text(f"refill.reason.{key}")
                )
                for key, names in lines.items()
            ),
        )
        for kind, lines in parts.items()
        if lines
    )


def notes(consequences: refill_order.Consequences) -> tuple[str, ...]:
    """What applies to the change as a whole, and the parts with an earlier order."""
    entries = consequences.entries
    keys = []
    if consequences.reads_documents:
        keys.append("reads_documents")
    if consequences.facts_together and any(entry.all_facts for entry in entries):
        keys.append("facts_together")
    if any(entry.verdict is shape_change.Verdict.REFILL for entry in entries):
        keys.append("emptied")
    if not entries:
        keys.append("nothing")
    if consequences.error:
        keys.append("invalid")
    result = [wording.text(f"refill.note.{key}") for key in keys]
    waiting = [name(entry) for entry in entries if entry.part in consequences.waiting]
    if waiting:
        result.append(wording.text("refill.note.waiting", parts=", ".join(waiting)))
    return tuple(result)


def staying(consequences: refill_order.Consequences) -> tuple[str, ...]:
    """The parts that stay in finished dossiers, at least in some, until a person orders the
    refill."""
    return tuple(
        entry.part
        for entry in consequences.entries
        if any(reason in (*_KEEPS, *_PARTLY) for reason in _explained(entry))
    )


def name(entry: shape_change.Entry) -> str:
    """A part as staff know it: the title of its section with the file name."""
    if entry.part == shape_change.WHOLE_PAGE:
        return wording.text("refill.part.page")
    if entry.part == shape_change.HEADER:
        return wording.text("refill.part.header")
    if not entry.title.strip():
        return entry.part
    return wording.text("refill.part.snippet", title=entry.title, part=entry.part)


def _explained(entry: shape_change.Entry) -> tuple[shape_change.Reason, ...]:
    if entry.verdict is shape_change.Verdict.REFILL or entry.reasons[0] in _EVERYWHERE:
        return entry.reasons[:1]
    return entry.reasons


def _kind(reason: shape_change.Reason) -> str:
    if reason in _KEEPS:
        return KEEP
    return FREE if reason.verdict is shape_change.Verdict.DISPLAY else QUOTA
