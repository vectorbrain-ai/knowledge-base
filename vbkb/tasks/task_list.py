"""Task list: what the AI round is to do now, item by item in order of precedence.

Every round recomputes the list from inbox, manifests, dossiers, notes, AI cache and ledger;
there is no queue and no memo list.

**Levels and categories**:

1. Dossier requests in order of arrival, plus the documents of the cases whose deep scan
   a staff member requested and which finished at most `FRESH` ago — category
   `request`, by day and by night. A deep scan in advance (full text) raises nothing.
2. at night: documents and key facts of active cases, updates, parties — category
   `maintenance`. An update is always level 2; a note that is not yet read or not yet
   incorporated into the key facts raises documents and key facts of its dossier to level 2,
   even if the case rests.
3. at night: refill missing or invalid AI parts — category `maintenance`.
4. at night: initial fills — category `legacy`, so they go through the same brake as the
   legacy, but before it; that of a resting case only with `ai.legacy_prepare`.
5. at night, only with `ai.legacy_prepare`: documents and key facts of resting cases —
   category `legacy`.

Within a level first come all documents, then all key facts, updates,
initial fills, refills, parties; within these the most recently changed case first.

**Dossier request**: it waits until a read of the case has succeeded after its
`once_more` line; cases that do not exist or are not unambiguous are acknowledged by the
service, they have no `once_more` line and are skipped. Then it is a sequence of
what is due on the dossier (documents, key facts, initial fill or update,
refill); only the last item carries `last`. Nothing due: a single item `End.PREPARE`,
a case without documents: `End.EMPTY`, an abandoned step (any but parties): `End.NOT_POSSIBLE`.

**Corrections** from the open block of the notes (`notes_blocks`) make the key facts due as soon
as they are read and younger than the read position in the state (`change_until`), and the text
sections as long as no initial fill or update has succeeded that began after them —
the dossier session then rewrites all AI parts with the correction (`parts`).

A step that has failed twice at its state (`inputs`) does not come any more until the state
changes or "nochmal" is said; one that was already tried in this run, only in the next
round. A dossier whose parts are not readable or whose state is missing or invalid is
skipped with a line in the log. The switches of the building blocks keywords, key facts and
parties and the rules of the facts list are passed by the caller (`Switch`).

A document or a note is open for facts as long as it has no facts or its facts were read with
another version of the facts job (`ai_jobs.version` over the facts value in the
`Switch`, computed once per list). A note of another version raises nothing.
"""

import dataclasses
import enum
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import checksum, log
from vbkb.config import locations, page_shape, settings
from vbkb.render import ai_jobs, wording
from vbkb.rules import document_rule, facts_list, tally_rule, time_rule
from vbkb.storage import (
    ai_cache,
    dossier_parts,
    human_task,
    inbox,
    ledger,
    manifest,
    text_cache,
)
from vbkb.tasks import circuit_breakers, dossier_assignment

# How long a requested deep scan raises its documents to level 1.
FRESH = timedelta(days=3)
# Run type of the trace that serves deep scan requests (`flow.deep_scan_trace`).
RUN_TYPE_DEEP_SCAN = "deep_scan"

_RANK = {
    domain.AiStep.DOCUMENTS: 0,
    domain.AiStep.KEY_FACTS: 1,
    domain.AiStep.UPDATE: 2,
    domain.AiStep.INITIAL_FILL: 3,
    domain.AiStep.REFILL: 4,
    domain.AiStep.PARTIES: 5,
}
_TEXT_SESSION = frozenset({domain.AiStep.INITIAL_FILL, domain.AiStep.UPDATE})

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Level(enum.IntEnum):
    """The level of an item; smaller comes sooner."""

    REQUEST = 1
    MAINTENANCE = 2
    REFILL = 3
    INITIAL_FILL = 4
    LEGACY = 5


CATEGORY = {
    Level.REQUEST: domain.AiCategory.REQUEST,
    Level.MAINTENANCE: domain.AiCategory.MAINTENANCE,
    Level.REFILL: domain.AiCategory.MAINTENANCE,
    # The initial fill goes through the brake like the legacy, but first.
    Level.INITIAL_FILL: domain.AiCategory.LEGACY,
    Level.LEGACY: domain.AiCategory.LEGACY,
}


class End(enum.StrEnum):
    """An item of a request without session: what its staff member is told."""

    PREPARE = "prepare"
    EMPTY = "empty"
    NOT_POSSIBLE = "not_possible"


DOSSIER_NOT_READABLE = "dossier not readable"
"""Reason for „nicht möglich“ when the dossier of a request cannot be read."""


@_fixed
class Switch:
    """The building blocks the task list knows: keywords, key facts, parties; plus the rules of the
    facts list — the same with which the key facts write the fingerprint, otherwise the dossier
    would be due again after every succeeded session. `facts_value`: the values with which the
    documents read their facts; without them the version does not count."""

    keywords: bool = False
    facts: bool = False
    parties: bool = False
    rules: facts_list.Rules = facts_list.Rules()
    facts_value: ai_jobs.FactsValue | None = None


@_fixed
class Item:
    """A step on a dossier, or (with `end`) the answer to a request without session.

    `inputs` is the state of the step for the tally (checksum over its inputs).
    `documents`: open documents and notes (checksums); `core_documents`: the core documents
    that are not in the base; `parts`: the AI parts the session writes;
    `corrections`: checksums of the corrections that are not yet incorporated;
    `only_advance`: the key facts only advance the read position of the corrections, without AI.
    """

    dossier_id: str
    dossier: Path
    name: str
    level: Level
    category: domain.AiCategory
    step: domain.AiStep | None = None
    inputs: str = ""
    documents: tuple[str, ...] = ()
    core_documents: tuple[str, ...] = ()
    parts: tuple[str, ...] = ()
    corrections: tuple[str, ...] = ()
    only_advance: bool = False
    change: datetime | None = None
    request: domain.Request | None = None
    last: bool = False
    end: End | None = None
    reason: str | None = None


@_fixed
class List:
    """The items in order; `night`: whether levels 2 to 4 were on; `wait`: number of
    dossier requests in the inbox (also those still waiting for the read);
    `skipped`: dossiers that could not be read."""

    item: tuple[Item, ...]
    night: bool
    wait: int = 0
    skipped: tuple[str, ...] = ()


# --- Build the list ----------------------------------------------------------------------------


def build(
    round_: settings.Settings,
    book: ledger.Ledger,
    *,
    now: datetime,
    switch: Switch,
    run: str | None = None,
) -> List:
    """The task list of this round; `run` is the run of the round (per step of a dossier at most
    one attempt per run)."""
    context = _Context.load(round_, book, switch=switch, run=run)
    night = time_rule.in_quiet_window(now, _rest(round_))
    stock = manifest.stock(round_.start.work_dir)
    requests = inbox.requests(locations.compose(round_).inbox, domain.RequestType.HUB)
    item: list[Item] = []
    allocate: set[tuple[str, domain.AiStep | None]] = set()
    skipped: list[str] = []

    faulty: set[str] = set()

    def dossier_read(dossier_id: str) -> _Dossier | None:
        try:
            dossier = _dossier_read(round_, context, stock.get(dossier_id), dossier_id)
        except domain.Environment:
            faulty.add(dossier_id)
            dossier = None
        if dossier is None and dossier_id not in skipped:
            skipped.append(dossier_id)
        return dossier

    serve: set[str] = set()
    for request in requests:
        dossier_id = context.book.ready(request)
        if dossier_id is None or dossier_id in serve:
            continue
        serve.add(dossier_id)
        dossier = dossier_read(dossier_id)
        if dossier_id in faulty:
            continue  # Environment: the request waits until the next round
        if dossier is not None:
            item += _sequence(dossier, context, request)
        else:
            item.append(_not_readable(round_, stock.get(dossier_id), dossier_id, request))
    allocate |= {(p.dossier_id, p.step) for p in item}

    for dossier_id in context.book.fresh_depth_scanned(now - FRESH):
        if dossier_id in serve or dossier_id not in stock:
            continue
        dossier = dossier_read(dossier_id)
        if dossier is None:
            continue
        for step in _due(dossier, context):
            if step.step is domain.AiStep.DOCUMENTS and context.may(dossier.dossier_id, step):
                item.append(_item(dossier, step, Level.REQUEST))
                allocate.add((dossier_id, step.step))

    if night:
        item += _night_items(
            round_,
            context,
            stock,
            now=now,
            serve=serve,
            allocate=allocate,
            dossier_read=dossier_read,
        )
    return List(
        item=tuple(item),
        night=night,
        wait=len(requests),
        skipped=tuple(skipped),
    )


def _night_items(
    round_: settings.Settings,
    context: "_Context",
    stock: Mapping[str, manifest.StockEntry],
    *,
    now: datetime,
    serve: set[str],
    allocate: set[tuple[str, domain.AiStep | None]],
    dossier_read: Callable[[str], "_Dossier | None"],
) -> list[Item]:
    """The items of levels 2 to 5 (at night), sorted; without the dossiers in `serve` and the
    steps in `allocate`. A resting case only with `ai.legacy_prepare` (initial fill unless
    raised, legacy always)."""
    at_night: list[Item] = []
    active_days = round_.value("times.active_days")
    legacy = round_.value("ai.legacy_prepare")
    for dossier_id, entry in stock.items():
        if dossier_id in serve or entry.header.dossier is None:
            continue
        dossier = dossier_read(dossier_id)
        if dossier is None:
            continue
        active = time_rule.is_active(dossier.change, now, active_days)
        for step in _due(dossier, context):
            if (dossier_id, step.step) in allocate or not context.may(dossier_id, step):
                continue
            level = _level(step, active)
            dormant = level is Level.LEGACY or (
                level is Level.INITIAL_FILL and not (active or step.raised)
            )
            if dormant and not legacy:
                continue
            at_night.append(_item(dossier, step, level))
    return sorted(at_night, key=_order)


def initial_fills(round_: settings.Settings, book: ledger.Ledger, *, now: datetime) -> int:
    """How many initial fills the task list would plan at night (level 4, same rule as
    `build`), at any time of day: without dossiers without documents, given-up ones and
    resting ones without `ai.legacy_prepare`. Dossier requests are not taken off. For the
    AI page: does an initial fill wait for the brake?"""
    context = _Context.load(round_, book, switch=Switch(), run=None)
    stock = manifest.stock(round_.start.work_dir)

    def dossier_read(dossier_id: str) -> "_Dossier | None":
        try:
            return _dossier_read(round_, context, stock.get(dossier_id), dossier_id)
        except domain.Environment:
            return None

    items = _night_items(
        round_,
        context,
        stock,
        now=now,
        serve=set(),
        allocate=set(),
        dossier_read=dossier_read,
    )
    return sum(1 for i in items if i.step is domain.AiStep.INITIAL_FILL)


def still_open(
    round_: settings.Settings,
    book: ledger.Ledger,
    item: Item,
    *,
    switch: Switch,
    run: str | None = None,
) -> Item | None:
    """Checks the one dossier of the item freshly before the session: the item with the state of
    now, or `None` if its step is no longer due (for example done through a request),
    abandoned or already tried in this run. The last item of a request then
    becomes the end item (`_end_instead_nothing`). An item without session (`end`) stays.
    An initial fill can become an update and vice versa."""
    if item.end is not None or item.step is None:
        return item
    context = _Context.load(round_, book, switch=switch, run=run)
    entry = manifest.stock(round_.start.work_dir).get(item.dossier_id)
    try:
        dossier = _dossier_read(round_, context, entry, item.dossier_id)
    except domain.Environment:
        return None  # Environment: the request stays and comes again in the next round
    if dossier is None:
        return _end_instead_nothing(item, End.NOT_POSSIBLE, DOSSIER_NOT_READABLE)
    equal = _TEXT_SESSION if item.step in _TEXT_SESSION else {item.step}
    for step in _due(dossier, context, provisional=False):
        if step.step in equal and context.may(dossier.dossier_id, step):
            new = _item(dossier, step, _level_again(item, step))
            return dataclasses.replace(new, request=item.request, last=item.last)
    return _end_instead_nothing(item, End.PREPARE)


def _end_instead_nothing(item: Item, kind: End, reason: str | None = None) -> Item | None:
    """If the last item of a request drops out, it ends anyway: as in `_sequence` `End.PREPARE` if
    nothing is due any more; `End.NOT_POSSIBLE` for an unreadable dossier. Any other item simply
    drops out."""
    if item.request is None or not item.last:
        return None
    return dataclasses.replace(
        item,
        step=None,
        inputs="",
        documents=(),
        core_documents=(),
        parts=(),
        corrections=(),
        only_advance=False,
        end=kind,
        reason=reason,
    )


def given_up(
    round_: settings.Settings,
    book: ledger.Ledger,
    item: Item,
    *,
    switch: Switch,
    run: str | None = None,
) -> str | None:
    """The reason of a given-up step (any but parties) of the dossier of `item`, else `None` —
    asked after the last item of a request succeeded: an earlier item given up in the same run
    must not end as "prepared". Dossier not readable or environment: `None`, as before."""
    context = _Context.load(round_, book, switch=switch, run=run)
    entry = manifest.stock(round_.start.work_dir).get(item.dossier_id)
    try:
        dossier = _dossier_read(round_, context, entry, item.dossier_id)
    except domain.Environment:
        return None
    if dossier is None:
        return None
    for step in _due(dossier, context, provisional=False):
        if step.step is domain.AiStep.PARTIES:
            continue
        tally = context.tally(dossier.dossier_id, step)
        if tally.abandon:
            return tally.failures[-1].reason
    return None


def _not_readable(
    round_: settings.Settings,
    entry: manifest.StockEntry | None,
    dossier_id: str,
    request: domain.Request,
) -> Item:
    """The end item of a request whose dossier is not readable already when building:
    `End.NOT_POSSIBLE`, reason `DOSSIER_NOT_READABLE`."""
    folder = None
    if entry is not None and entry.header.dossier is not None:
        folder = dossier_assignment.dossier_folder(round_, entry.header.type, entry.header.dossier)
    return Item(
        dossier_id=dossier_id,
        dossier=folder if folder is not None else round_.start.work_dir,
        name=entry.header.dossier if entry is not None and entry.header.dossier else dossier_id,
        level=Level.REQUEST,
        category=CATEGORY[Level.REQUEST],
        request=request,
        last=True,
        end=End.NOT_POSSIBLE,
        reason=DOSSIER_NOT_READABLE,
    )


# --- Request -----------------------------------------------------------------------------------


def _sequence(dossier: "_Dossier", context: "_Context", request: domain.Request) -> list[Item]:
    """The items of a dossier request; the last carries `last`."""
    level = Level.REQUEST

    def end(kind: End, reason: str | None = None) -> list[Item]:
        return [_item(dossier, None, level, request=request, end=kind, reason=reason, last=True)]

    if dossier.count == 0:
        return end(End.EMPTY)
    sequence: list[Item] = []
    for step in _due(dossier, context):
        if step.step is domain.AiStep.PARTIES:
            continue
        tally = context.tally(dossier.dossier_id, step)
        session = step.step in circuit_breakers.DOSSIER_SESSION
        if tally.abandon:
            return end(End.NOT_POSSIBLE, tally.failures[-1].reason)
        if context.in_this_run(dossier.dossier_id, step):
            if session:
                return []
            continue
        sequence.append(_item(dossier, step, level, request=request))
    if not sequence:
        return end(End.PREPARE)
    sequence[-1] = dataclasses.replace(sequence[-1], last=True)
    return sequence


# --- What is due on a dossier ------------------------------------------------------------------


@_fixed
class _Step:
    """A due step of a dossier before it gets a level; `raised`: a note raises
    it to level 2."""

    step: domain.AiStep
    inputs: str
    documents: tuple[str, ...] = ()
    core_documents: tuple[str, ...] = ()
    parts: tuple[str, ...] = ()
    corrections: tuple[str, ...] = ()
    only_advance: bool = False
    raised: bool = False


@_fixed
class _Dossier:
    """What the task list needs from a dossier and its case.

    `documents`: the counted documents without series members that have text; `cores`: checksums
    of the core documents with text in order of precedence; `count`: number of documents of the
    case; `occurrences`: imprint of the occurrences of the manifest (without search `None`);
    `correction_since`: start of the last succeeded initial fill or update according to the
    ledger.
    """

    dossier_id: str
    folder: Path
    name: str
    change: datetime | None
    state: Mapping[str, Any]
    parts: Mapping[str, Any]
    documents: tuple[document_rule.Document, ...]
    cores: tuple[str, ...]
    count: int
    notes: tuple[human_task.Entry, ...]
    occurrences: str | None
    deep_scan: bool
    correction_since: datetime | None


def _due(dossier: _Dossier, context: "_Context", *, provisional: bool = True) -> list[_Step]:
    """The due steps of the dossier in the order of a sequence; `provisional`: also the
    key facts, which can become due only after open facts have been read."""
    switch, shape = context.switch, context.shape
    state = dossier.state
    filled = dossier_parts.is_filled(state)
    steps: list[_Step] = []
    if dossier.count == 0:
        return steps

    # Documents: keywords (only with deep scan) and facts, plus the notes.
    notes = human_task.as_documents(dossier.notes)
    keyword = switch.keywords and dossier.deep_scan
    without_keyword = [
        d.checksum for d in dossier.documents if keyword and d.checksum not in context.keywords
    ]
    without_facts = [
        d.checksum for d in dossier.documents if switch.facts and context.facts_open(d.checksum)
    ]
    note_open = [n.checksum for n in notes if switch.facts and n.checksum not in context.facts]
    # Notes of another version are open but raise nothing.
    note_different = [
        n.checksum
        for n in notes
        if switch.facts and n.checksum in context.facts and context.facts_open(n.checksum)
    ]
    open_ = list(dict.fromkeys(without_keyword + without_facts + note_open + note_different))

    # Key facts.
    key_facts = None
    was_read = _read_result_corrections(dossier, context)
    if switch.facts and shape.snippet("facts"):
        fingerprint = _facts_list(dossier, notes, context).fingerprint
        missing = shape.missing("facts", dossier.parts)
        change = fingerprint != state.get("facts_fingerprint")
        # If facts are still to be read, the step is provisional when building; before the session
        # `still_open` recomputes it with the facts then read, without anything provisional.
        too_read = provisional and bool(without_facts or note_open or note_different)
        if change or missing or was_read or too_read:
            key_facts = _Step(
                step=domain.AiStep.KEY_FACTS,
                inputs=_total([fingerprint, *was_read, *(f"teil:{t}" for t in missing)]),
                parts=missing,
                corrections=was_read,
                only_advance=bool(was_read) and not (change or missing),
                raised=bool(note_open or was_read),
            )

    if open_:
        steps.append(
            _Step(
                step=domain.AiStep.DOCUMENTS,
                inputs=_total(open_),
                documents=tuple(open_),
                raised=bool(note_open or was_read),
            )
        )
    if key_facts is not None:
        steps.append(key_facts)

    # Dossier session: initial fill, update (new core documents, corrections), refill.
    ai_parts = tuple(s.part for s in shape.snippet("ai"))
    if not filled:
        steps.append(
            _Step(
                step=domain.AiStep.INITIAL_FILL,
                inputs=_total(dossier.cores),
                core_documents=dossier.cores,
                parts=ai_parts,
            )
        )
    else:
        base = set(state["base"])
        new = tuple(k for k in dossier.cores if k not in base)
        corrections = _open_ones_corrections(dossier)
        if new or corrections:
            steps.append(
                _Step(
                    step=domain.AiStep.UPDATE,
                    inputs=_total([*new, *corrections]),
                    core_documents=new,
                    parts=ai_parts if corrections else shape.updatable(),
                    corrections=corrections,
                )
            )
        missing = shape.missing("ai", dossier.parts)
        if shape.header_missing(dossier.parts.get(dossier_parts.HEADER)):
            missing += (dossier_parts.HEADER,)
        if missing:
            steps.append(
                _Step(
                    step=domain.AiStep.REFILL,
                    inputs=_total(f"teil:{t}" for t in missing),
                    parts=missing,
                )
            )
        imprint = dossier.occurrences
        if switch.parties and imprint is not None:
            items = dossier.parts.get(dossier_parts.PARTIES)
            if imprint != state.get("parties_base") or items is None:
                steps.append(_Step(step=domain.AiStep.PARTIES, inputs=_total([imprint])))
    return steps


def _read_result_corrections(dossier: _Dossier, context: "_Context") -> tuple[str, ...]:
    """Corrections whose facts are read and that are younger than the read position in the state."""
    if not context.switch.facts:
        return ()
    until = dossier.state.get("change_until")
    limit = datetime.fromisoformat(until) if isinstance(until, str) else None
    return tuple(
        e.checksum
        for e in dossier.notes
        if e.type == human_task.CHANGE
        and e.checksum in context.facts
        and e.time is not None
        and (limit is None or e.time > limit)
    )


def _open_ones_corrections(dossier: _Dossier) -> tuple[str, ...]:
    """Corrections that went into no initial fill or update yet: those
    younger than the start of the last succeeded one (to the minute)."""
    since = dossier.correction_since
    limit = since.replace(second=0, microsecond=0) if since is not None else None
    return tuple(
        dict.fromkeys(
            e.checksum
            for e in dossier.notes
            if e.type == human_task.CHANGE
            and e.time is not None
            and (limit is None or e.time >= limit)
        )
    )


def _facts_list(
    dossier: _Dossier, notes: Sequence[human_task.NoteDocument], context: "_Context"
) -> facts_list.FactsList:
    """The list of facts from the read documents and notes of the case, with the rules
    from the switch."""
    headers = {e.checksum: e for e in dossier.notes}
    sources = [
        facts_list.Source(
            checksum=document.checksum,
            rel_path=document.rel_path,
            facts=context.facts[document.checksum].facts,
        )
        for document in dossier.documents
        if document.checksum in context.facts
    ]
    for note in notes:
        if note.checksum not in context.facts:
            continue
        entry = headers[note.checksum]
        sources.append(
            facts_list.Source(
                checksum=note.checksum,
                rel_path=note.rel_path,
                facts=context.facts[note.checksum].facts,
                note=facts_list.NoteHeader(author=entry.author, time=entry.time, date=entry.date),
            )
        )
    return facts_list.compose(sources, context.switch.rules)


def _level(step: _Step, active: bool) -> Level:
    """The level of a step at night."""
    if step.step is domain.AiStep.REFILL:
        return Level.REFILL
    if step.step is domain.AiStep.INITIAL_FILL:
        return Level.INITIAL_FILL
    if step.step in (domain.AiStep.UPDATE, domain.AiStep.PARTIES):
        return Level.MAINTENANCE
    if active or step.raised:
        return Level.MAINTENANCE
    return Level.LEGACY


def _level_again(item: Item, step: _Step) -> Level:
    """The level of the step checked again before the session: a request stays a request, the
    same step keeps its level. If an initial fill became an update or vice versa, the level of
    the new step — the initial fill through the brake, the update without it. Whether the case
    is active does not matter for these two steps."""
    if item.level is Level.REQUEST or step.step is item.step:
        return item.level
    return _level(step, active=False)


def _item(
    dossier: _Dossier,
    step: _Step | None,
    level: Level,
    *,
    request: domain.Request | None = None,
    end: End | None = None,
    reason: str | None = None,
    last: bool = False,
) -> Item:
    values: dict[str, Any] = {}
    if step is not None:
        values = {
            "step": step.step,
            "inputs": step.inputs,
            "documents": step.documents,
            "core_documents": step.core_documents,
            "parts": step.parts,
            "corrections": step.corrections,
            "only_advance": step.only_advance,
        }
    return Item(
        dossier_id=dossier.dossier_id,
        dossier=dossier.folder,
        name=dossier.name,
        level=level,
        category=CATEGORY[level],
        change=dossier.change,
        request=request,
        last=last,
        end=end,
        reason=reason,
        **values,
    )


def _order(item: Item) -> tuple[Any, ...]:
    """Level, step, most recently changed case first (without file last), dossier ID."""
    rank = _RANK[item.step] if item.step is not None else -1
    newest = -item.change.timestamp() if item.change is not None else 0.0
    return (item.level, rank, newest, item.dossier_id)


def _total(parts: Iterable[str]) -> str:
    """The state of a step: checksum over the sorted inputs."""
    return checksum.from_bytes("\n".join(sorted(parts)).encode("utf-8", "backslashreplace"))


def _rest(round_: settings.Settings) -> time_rule.Rest:
    return time_rule.Rest(
        start=round_.value("times.quiet_window_start"),
        end=round_.value("times.quiet_window_end"),
        rest_days=frozenset(round_.value("times.rest_days")),
        holiday=frozenset(date.fromisoformat(day) for day in round_.value("times.holiday")),
    )


# --- Read --------------------------------------------------------------------------------------


def notes_blocks() -> human_task.Blocks:
    """The block names of `_Notes.md` in the set language; only these are recognised."""
    return human_task.Blocks(
        open=wording.text("human_task.block_open"),
        adopt=wording.text("human_task.block_adopt"),
        end=wording.text("human_task.block_end"),
    )


def _dossier_read(
    round_: settings.Settings,
    context: "_Context",
    entry: manifest.StockEntry | None,
    dossier_id: str,
) -> _Dossier | None:
    """Dossier, manifest and notes of a case; `None` (with a line in the log) if the case
    has no dossier or the state is missing or invalid. If a file is just not readable:
    `terms.Environment` (with a line in the log) — a request then waits instead of ending."""
    if entry is None or entry.header.dossier is None:
        _log.warning("[AI] Dossier %s: no manifest with dossier — skipped.", dossier_id)
        return None
    folder = dossier_assignment.dossier_folder(round_, entry.header.type, entry.header.dossier)
    if folder is None:
        _log.warning(
            "[AI] Dossier %s: type %s without dossiers — skipped.", dossier_id, entry.header.type
        )
        return None
    try:
        was_read = dossier_parts.read(folder, context.names)
        case = manifest.read(round_.start.work_dir, dossier_id)
        notes = human_task.note_read(folder, notes_blocks())
        if was_read.state is None or case is None:
            what = "Dossier state" if was_read.state is None else "Manifest"
            _log.warning("[AI] %s: %s missing or invalid — skipped.", folder.name, what)
            return None
        documents, cores = _documents(case, context.core_terms, context.texts)
    except OSError as error:
        _log.warning("[AI] %s: not readable (%s) — skipped.", folder.name, log.error_text(error))
        raise domain.Environment(f"Dossier {folder.name} not readable") from error
    return _Dossier(
        dossier_id=dossier_id,
        folder=folder,
        name=entry.header.dossier,
        change=entry.newest,
        state=was_read.state,
        parts=was_read.parts,
        documents=documents,
        cores=cores,
        count=document_rule.count_documents(case.files),
        notes=notes,
        occurrences=manifest.occurrence_imprint(case),
        deep_scan=was_read.state.get("deep_scan_state") is not None,
        correction_since=context.book.text_session_since(dossier_id),
    )


def _documents(
    case: manifest.Manifest, core_terms: Sequence[str], texts: "_Texts"
) -> tuple[tuple[document_rule.Document, ...], tuple[str, ...]]:
    """The documents with text (counted, without series members, one per content) and the
    checksums of the core documents in order of precedence. Text is read only for the
    checksums that need it."""
    documents: dict[str, document_rule.Document] = {}
    tally: list[document_rule.Document] = []
    for line in document_rule.tally(case.files):
        if line.series is not None:
            continue
        document = document_rule.Document(
            rel_path=line.rel_path,
            date=line.date_mail or line.date,
            checksum=line.checksum,
            with_text=True,
            series=None,
        )
        documents.setdefault(line.checksum, document)
        tally.append(document)
    cores = tuple(
        k.checksum
        for k in document_rule.core_documents(tally, core_terms)
        if texts.has_text(k.checksum)
    )
    return tuple(d for d in documents.values() if texts.has_text(d.checksum)), cores


class _Texts:
    """Whether a content has read text (beginning in the text cache); read once per checksum.
    The full text of the deep scan is never loaded for this."""

    def __init__(self, work_dir: Path) -> None:
        self.work_dir = work_dir
        self.remember: dict[str, bool] = {}

    def has_text(self, total: str) -> bool:
        if total not in self.remember:
            entry = text_cache.read(self.work_dir, text_cache.BEGINNING, total)
            self.remember[total] = entry is not None and document_rule.has_text(entry.text)
        return self.remember[total]


# --- Surroundings of a list: config, cache, ledger ---------------------------------------------


@dataclasses.dataclass
class _Context:
    """What is the same for all dossiers of a list and is read once."""

    switch: Switch
    shape: page_shape.PageShape
    names: tuple[str, ...]
    core_terms: tuple[str, ...]
    keywords: Mapping[str, ai_cache.Keywords]
    facts: Mapping[str, ai_cache.Facts]
    edition: str | None
    texts: _Texts
    book: "_Ledger"

    @classmethod
    def load(
        cls,
        round_: settings.Settings,
        book: ledger.Ledger,
        *,
        switch: Switch,
        run: str | None,
    ) -> "_Context":
        shape = page_shape.shape(round_)
        names = [s.part for s in shape.snippet("ai")] + [s.part for s in shape.snippet("facts")]
        names.append(dossier_parts.HEADER)
        if switch.parties:
            names.append(dossier_parts.PARTIES)
        return cls(
            switch=switch,
            shape=shape,
            names=tuple(dict.fromkeys(names)),
            core_terms=tuple(round_.value("read.core_documents")),
            keywords=ai_cache.keywords_load(book) if switch.keywords else {},
            facts=ai_cache.facts_load(book) if switch.facts else {},
            edition=(
                ai_jobs.version(switch.facts_value)
                if switch.facts and switch.facts_value is not None
                else None
            ),
            texts=_Texts(round_.start.work_dir),
            book=_Ledger.load(book, run),
        )

    def facts_open(self, total: str) -> bool:
        """Without facts or with facts of another version of the job."""
        line = self.facts.get(total)
        return line is None or (self.edition is not None and line.job != self.edition)

    def tally(self, dossier_id: str, step: _Step) -> tally_rule.Tally:
        return self.book.tally(dossier_id, step.step, step.inputs)

    def in_this_run(self, dossier_id: str, step: _Step) -> bool:
        return self.book.in_this_run(dossier_id, step.step, step.inputs)

    def may(self, dossier_id: str, step: _Step) -> bool:
        """Neither abandoned nor already tried in this run."""
        return not self.tally(dossier_id, step).abandon and not self.in_this_run(dossier_id, step)


@dataclasses.dataclass
class _Ledger:
    """The lines of the ledger that the list needs, read once."""

    run: str | None
    attempts: list[domain.Attempt]
    once_more: list[domain.OnceMore]
    detect: list[domain.SystemEvent]
    excused: frozenset[int]
    ingest: dict[str, int]
    depth: list[domain.Attempt]
    deep_scan_runs: frozenset[str]

    @classmethod
    def load(cls, book: ledger.Ledger, run: str | None) -> "_Ledger":
        attempts = ledger.attempts(book, types=[domain.AttemptType.AI])
        once_more = ledger.once_more_lines(book)
        ingest: dict[str, int] = {}
        for attempt in ledger.attempts(book, types=[domain.AttemptType.CASE]):
            if attempt.result is domain.Result.OK and attempt.dossier_id is not None:
                ingest[attempt.dossier_id] = attempt.id
        begin = ledger.events(book, event=domain.Event.RUN_BEGIN)
        return cls(
            run=run,
            attempts=attempts,
            once_more=once_more,
            detect=ledger.events(book, event=domain.Event.FAULT_DETECT),
            excused=circuit_breakers.excused(attempts, once_more, ledger.fault_event(book)),
            ingest=ingest,
            depth=[
                v
                for v in ledger.attempts(book, types=[domain.AttemptType.DEPTH_CASE])
                if v.result is domain.Result.OK
            ],
            deep_scan_runs=frozenset(
                e.run for e in begin if e.run_type == RUN_TYPE_DEEP_SCAN and e.run
            ),
        )

    def ready(self, request: domain.Request) -> str | None:
        """The dossier of a request as soon as a read succeeded after its `once_more` line;
        otherwise `None` (not yet read, not found, ambiguous). Lines before the receipt
        of an earlier request with the same file name do not belong to it."""
        acknowledged = request.previous_receipt
        lines = [
            z
            for z in self.once_more
            if z.request == request.file and (acknowledged is None or z.time > acknowledged)
        ]
        if not lines:
            return None
        line = lines[-1]
        return line.dossier_id if self.ingest.get(line.dossier_id, 0) > line.id else None

    def fresh_depth_scanned(self, since: datetime) -> list[str]:
        """Dossiers whose requested deep scan succeeded since `since`, the most recent first."""
        dossiers: dict[str, int] = {}
        for attempt in self.depth:
            if (
                attempt.run in self.deep_scan_runs
                and attempt.end is not None
                and attempt.end >= since
                and attempt.dossier_id is not None
            ):
                dossiers[attempt.dossier_id] = attempt.id
        return sorted(dossiers, key=dossiers.__getitem__, reverse=True)

    def text_session_since(self, dossier_id: str) -> datetime | None:
        """Start of the last succeeded initial fill or update of the dossier."""
        succeeded = [
            v.beginning
            for v in self.attempts
            if v.dossier_id == dossier_id
            and v.result is domain.Result.OK
            and v.unit.step in _TEXT_SESSION
        ]
        return succeeded[-1] if succeeded else None

    def tally(self, dossier_id: str, step: domain.AiStep, inputs: str) -> tally_rule.Tally:
        return tally_rule.tally(
            kind=domain.AttemptType.AI,
            dossier_id=dossier_id,
            unit=domain.AttemptAi(step=step, inputs=inputs),
            attempts=[
                v for v in self.attempts if v.dossier_id == dossier_id and v.id not in self.excused
            ],
            once_more=[n for n in self.once_more if n.dossier_id == dossier_id],
            events=self.detect,
            run=self.run,
        )

    def in_this_run(self, dossier_id: str, step: domain.AiStep, inputs: str) -> bool:
        if self.run is None:
            return False
        return any(
            v.run == self.run
            and v.dossier_id == dossier_id
            and v.unit == domain.AttemptAi(step=step, inputs=inputs)
            for v in self.attempts
        )
