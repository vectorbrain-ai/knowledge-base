"""Task list: what the AI round is to do now, item by item in order of precedence.

Every round recomputes the list from inbox, manifests, dossiers, notes, AI cache and ledger;
there is no queue and no memo list.

**Levels and categories**: what counts is whether the case is running or resting
(`times.active_days`), not the kind of work.

1. Dossier requests in order of arrival, plus the documents of the cases whose deep scan
   a staff member requested and which finished at most `FRESH` ago — category
   `request`, by day and by night. A deep scan in advance (full text) raises nothing.
2. running: documents, key facts, updates, parties — category `maintenance`. Also of a resting
   case what a note raises: documents and key facts as long as it is not yet read or not yet
   incorporated into the key facts, the update as long as a correction is open.
3. running: refill AI parts that are missing, invalid or noted by a refill order
   (`dossier_refill`) — category `maintenance`.
4. running: initial fills — category `maintenance`.
5. resting, dossier already prepared (it had its initial fill): all steps — category `legacy`.
6. resting, never prepared: initial fills — category `legacy`, only with `ai.legacy_prepare`.
7. resting, never prepared: documents and key facts — category `legacy`, only with
   `ai.legacy_prepare`.

Levels 2 to 4 are on the list in the quiet window, levels 5 to 7 in the quiet window or in the
legacy window (`time_rule.legacy_rest`). The list only opens; whether the legacy may start now
is decided by the connector.

Within a level first come all documents, then all key facts, updates,
initial fills, refills, parties; within these the most recently changed case first.

**Dossier request**: it waits until a read of the case has succeeded after its
`once_more` line; cases that do not exist or are not unambiguous are acknowledged by the
service, they have no `once_more` line and are skipped. Then it is a sequence of
what is due on the dossier (documents, key facts, initial fill or update,
refill); only the last item carries `last`. An abandoned step is skipped and does not hold up
the rest. Nothing left to do: a single item `End.PREPARE`, or `End.NOT_POSSIBLE` with the failure
if a step other than documents and parties is abandoned (given-up documents are named by
`errors.md` in the dossier); a case without documents: `End.EMPTY`.

**Corrections** from the open block of the notes (`notes_blocks`) make the key facts due as soon
as they are read and younger than the read position in the state (`change_until`), and the text
sections as long as no initial fill or update has succeeded that began after them —
the dossier session then rewrites all AI parts with the correction (`parts`).

A step that has failed twice at its state (`inputs`) does not come any more until the state
changes or "nochmal" is said (the state of missing parts includes the marks of their refill orders,
so a new order gives new attempts, `dossier_refill`); one that was already tried in this run, only
in the next round. A dossier whose parts are not readable or whose state is missing or invalid is
skipped with a line in the log. The switches of the building blocks keywords, key facts and
parties and the rules of the facts list are passed by the caller (`Switch`).

A document or a note is open for facts as long as it has no facts or its facts were read with
another version of the facts job (`ai_jobs.version` over the facts value in the
`Switch`, computed once per list). A note of another version raises nothing.

If no document and no note is open, the documents step is due all the same as long as the
look-up of a total is (`look_up_due`, the same rule as in `document_ai`): the time was over,
the connector said no or the AI did not answer right after the facts were stored. It has its
own state (`look_up_inputs`); once given up it is not due any more.
If the step of the open documents is given up, the look-up comes as a second documents step
behind it: the given-up one stays in front, `documents_given_up` reads it there.
"""

import collections
import dataclasses
import enum
import functools
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import checksum, log
from vbkb.config import locations, page_shape, settings
from vbkb.render import ai_jobs, side_sheets, wording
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
from vbkb.tasks import circuit_breakers, dossier_assignment, dossier_refill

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
# Given up, these steps do not make a request end as "not possible".
_WITHOUT_END = frozenset({domain.AiStep.DOCUMENTS, domain.AiStep.PARTIES})

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


class Level(enum.IntEnum):
    """The level of an item; smaller comes sooner."""

    REQUEST = 1
    MAINTENANCE = 2
    REFILL = 3
    INITIAL_FILL = 4
    LEGACY = 5
    LEGACY_INITIAL_FILL = 6
    LEGACY_DOCUMENTS = 7


CATEGORY = {
    Level.REQUEST: domain.AiCategory.REQUEST,
    Level.MAINTENANCE: domain.AiCategory.MAINTENANCE,
    Level.REFILL: domain.AiCategory.MAINTENANCE,
    Level.INITIAL_FILL: domain.AiCategory.MAINTENANCE,
    Level.LEGACY: domain.AiCategory.LEGACY,
    Level.LEGACY_INITIAL_FILL: domain.AiCategory.LEGACY,
    Level.LEGACY_DOCUMENTS: domain.AiCategory.LEGACY,
}
# The levels of resting cases never prepared; only with `ai.legacy_prepare`.
_NEVER_PREPARED = frozenset({Level.LEGACY_INITIAL_FILL, Level.LEGACY_DOCUMENTS})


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
    documents read their facts; without them the version does not count. `total_from`: the
    document types whose missing total is looked up; empty = no look-up."""

    keywords: bool = False
    facts: bool = False
    parties: bool = False
    rules: facts_list.Rules = facts_list.Rules()
    facts_value: ai_jobs.FactsValue | None = None
    total_from: tuple[str, ...] = ()


@_fixed
class Item:
    """A step on a dossier, or (with `end`) the answer to a request without session.

    `inputs` is the state of the step for the tally (checksum over its inputs).
    `documents`: open documents and notes (checksums), empty in a documents step that is only
    the look-up of totals (no document is open, or the open ones are given up);
    `core_documents`: the core documents that are not in the base;
    `parts`: the AI parts the session writes;
    `corrections`: checksums of the corrections that are not yet incorporated;
    `only_advance`: the key facts only advance the read position of the corrections, without AI.
    `failure`: with `End.NOT_POSSIBLE` the last failure of the given-up step; `reason`: why the
    dossier is not possible without such a step (`DOSSIER_NOT_READABLE`).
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
    failure: tally_rule.Failure | None = None
    reason: str | None = None


@_fixed
class List:
    """The items in order; `night`: whether levels 2 to 4 were on (quiet window; levels 5 to 7
    can be on without it, in the legacy window); `wait`: number of dossier requests in the inbox
    (also those still waiting for the read); `skipped`: dossiers that could not be read;
    `errors`: of the dossiers read, those whose `errors.md` no longer says whether documents are
    given up (the AI process died, or the given-up documents are gone); `not_possible`: those in
    which another step is given up and `edit.md` does not say so (the AI process died)."""

    item: tuple[Item, ...]
    night: bool
    wait: int = 0
    skipped: tuple[str, ...] = ()
    errors: tuple["DossierRef", ...] = ()
    not_possible: tuple["DossierRef", ...] = ()


@_fixed
class DossierRef:
    """A dossier without a step: ID, folder and name."""

    dossier_id: str
    dossier: Path
    name: str


@_fixed
class DocumentsGivenUp:
    """The documents step of a dossier is given up: number of documents and notes, and the type and
    time of the last failure."""

    count: int
    type: tally_rule.FailType
    time: datetime


# --- Build the list ----------------------------------------------------------------------------


def build(
    round_: settings.Settings,
    book: ledger.Ledger,
    *,
    now: datetime,
    switch: Switch,
    run: str | None = None,
    legacy: bool = True,
) -> List:
    """The task list of this round; `run` is the run of the round (per step of a dossier at most
    one attempt per run). Without `legacy` levels 5 to 7 are left out, whatever the time: the
    caller knows that they may not start now."""
    context = _Context.load(round_, book, switch=switch, run=run)
    categories = open_categories(round_, now)
    if not legacy:
        categories -= {domain.AiCategory.LEGACY}
    night = domain.AiCategory.MAINTENANCE in categories
    stock = manifest.stock(round_.start.work_dir)
    requests = inbox.requests(locations.compose(round_).inbox, domain.RequestType.HUB)
    item: list[Item] = []
    allocate: set[tuple[str, domain.AiStep | None]] = set()
    skipped: list[str] = []
    errors: dict[str, DossierRef] = {}
    not_possible: dict[str, DossierRef] = {}

    faulty: set[str] = set()

    def dossier_read(dossier_id: str) -> _Dossier | None:
        try:
            dossier = _dossier_read(round_, context, stock.get(dossier_id), dossier_id)
        except domain.Environment:
            faulty.add(dossier_id)
            dossier = None
        if dossier is None and dossier_id not in skipped:
            skipped.append(dossier_id)
        if dossier is not None:
            ref = DossierRef(dossier_id=dossier_id, dossier=dossier.folder, name=dossier.name)
            if _errors_differ(dossier, context):
                errors[dossier_id] = ref
            if _not_possible_differs(dossier, context):
                not_possible[dossier_id] = ref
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

    if categories != {domain.AiCategory.REQUEST}:
        item += _night_items(
            round_,
            context,
            stock,
            now=now,
            categories=categories,
            serve=serve,
            allocate=allocate,
            dossier_read=dossier_read,
        )
    return List(
        item=tuple(item),
        night=night,
        wait=len(requests),
        skipped=tuple(skipped),
        errors=tuple(errors.values()),
        not_possible=tuple(not_possible.values()),
    )


def open_categories(round_: settings.Settings, now: datetime) -> frozenset[domain.AiCategory]:
    """The categories whose time it is: requests always, maintenance in the quiet window, legacy
    in the quiet window or in the legacy window."""
    rest = _rest(round_)
    if time_rule.in_quiet_window(now, rest):
        return frozenset(domain.AiCategory)
    if time_rule.in_quiet_window(now, _legacy_rest(round_, rest)):
        return frozenset({domain.AiCategory.REQUEST, domain.AiCategory.LEGACY})
    return frozenset({domain.AiCategory.REQUEST})


def _night_items(
    round_: settings.Settings,
    context: "_Context",
    stock: Mapping[str, manifest.StockEntry],
    *,
    now: datetime,
    categories: frozenset[domain.AiCategory],
    serve: set[str],
    allocate: set[tuple[str, domain.AiStep | None]],
    dossier_read: Callable[[str], "_Dossier | None"],
) -> list[Item]:
    """The items of levels 2 to 7 whose category is in `categories`, sorted; without the
    dossiers in `serve` and the steps in `allocate`. Levels 6 and 7 only with
    `ai.legacy_prepare`."""
    at_night: list[Item] = []
    active_days = round_.value("times.active_days")
    prepare = round_.value("ai.legacy_prepare")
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
            level = _level(step, active=active, prepared=dossier_parts.is_filled(dossier.state))
            if level in _NEVER_PREPARED and not prepare:
                continue
            if CATEGORY[level] not in categories:
                continue
            at_night.append(_item(dossier, step, level))
    return sorted(at_night, key=_order)


def initial_fills(round_: settings.Settings, book: ledger.Ledger, *, now: datetime) -> int:
    """How many initial fills of resting cases the task list would plan (level 6, same rule as
    `build`), at any time of day: without dossiers without documents and given-up ones; none
    without `ai.legacy_prepare`. Those of running cases are maintenance and do not count.
    Dossier requests are not taken off. For the AI page: does an initial fill wait for the
    brake?"""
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
        categories=frozenset({domain.AiCategory.LEGACY}),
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
        return _end_instead_nothing(item, End.NOT_POSSIBLE, reason=DOSSIER_NOT_READABLE)
    equal = _TEXT_SESSION if item.step in _TEXT_SESSION else {item.step}
    for step in _due(dossier, context, provisional=False):
        if step.step in equal and context.may(dossier.dossier_id, step):
            new = _item(dossier, step, _level_again(item, step))
            return dataclasses.replace(new, request=item.request, last=item.last)
    return _end_instead_nothing(item, *_rest_end(dossier, context))


def _end_instead_nothing(
    item: Item,
    kind: End,
    failure: tally_rule.Failure | None = None,
    *,
    reason: str | None = None,
) -> Item | None:
    """If the last item of a request drops out, it ends anyway: as in `_sequence` with
    `_rest_end`; `End.NOT_POSSIBLE` for an unreadable dossier. Any other item simply drops out."""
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
        failure=failure,
        reason=reason,
    )


def given_up(
    round_: settings.Settings,
    book: ledger.Ledger,
    item: Item,
    *,
    switch: Switch,
    run: str | None = None,
) -> tally_rule.Failure | None:
    """The last failure of a given-up step (any but documents and parties) of the dossier of
    `item`; `None` if there is no such step — asked after the last item of a request succeeded:
    with a step given up before or in the same run it must not end as "prepared". Dossier not
    readable or environment: `None`, as before."""
    context = _Context.load(round_, book, switch=switch, run=run)
    entry = manifest.stock(round_.start.work_dir).get(item.dossier_id)
    try:
        dossier = _dossier_read(round_, context, entry, item.dossier_id)
    except domain.Environment:
        return None
    return None if dossier is None else _given_up(dossier, context)


def _given_up(dossier: "_Dossier", context: "_Context") -> tally_rule.Failure | None:
    """`given_up` for a dossier already read: of several steps the first in their order."""
    return next(iter(_all_given_up(dossier, context)), None)


def _all_given_up(dossier: "_Dossier", context: "_Context") -> list[tally_rule.Failure]:
    """The last failure of every given-up step, in the order of the steps. Given-up documents and
    look-ups do not count: the dossier is prepared without them, `errors.md` says what was not
    evaluated."""
    tallies = [
        context.tally(dossier.dossier_id, step)
        for step in _due(dossier, context, provisional=False)
        if step.step not in _WITHOUT_END
    ]
    return [tally.failures[-1] for tally in tallies if tally.abandon]


def not_possible_line(state: Mapping[str, Any] | None, failure: tally_rule.Failure) -> str:
    """The line "Nicht möglich: …" (`edit.md`) of a dossier with this state for the last failure of
    a given-up step."""
    open_ = (state or {}).get("still_not_incorporated")
    return side_sheets.edit(
        at=failure.time.date(),
        reason=failure.type,
        papers_from=date.fromisoformat(open_) if open_ else None,
    )


def not_possible_lines(
    round_: settings.Settings,
    book: ledger.Ledger,
    dossier_id: str,
    *,
    switch: Switch,
    run: str | None = None,
) -> tuple[str, ...]:
    """The lines that fit the dossier, one per given-up step (any but documents and parties) in the
    order of the steps; only one of them stands in it. Dossier not readable or gone:
    `domain.Environment`, it cannot be said."""
    context = _Context.load(round_, book, switch=switch, run=run)
    entry = manifest.stock(round_.start.work_dir).get(dossier_id)
    dossier = _dossier_read(round_, context, entry, dossier_id)
    if dossier is None:
        raise domain.Environment(f"Dossier {dossier_id} without state or manifest")
    return _not_possible_lines(dossier, context)


def _not_possible_lines(dossier: "_Dossier", context: "_Context") -> tuple[str, ...]:
    return tuple(not_possible_line(dossier.state, f) for f in _all_given_up(dossier, context))


def _not_possible_differs(dossier: "_Dossier", context: "_Context") -> bool:
    """Whether a step is given up and `edit.md` does not have the line of any given-up step; asked
    in detail only where that can be. Without a given-up step a line stays until a session
    succeeds."""
    if dossier.dossier_id not in context.book.steps_failed:
        return False
    lines = _not_possible_lines(dossier, context)
    return bool(lines) and dossier.edit not in lines


def _rest_end(dossier: "_Dossier", context: "_Context") -> tuple[End, tally_rule.Failure | None]:
    """The end of a request for which nothing is left to do, with the failure behind it."""
    failure = _given_up(dossier, context)
    return (End.PREPARE if failure is None else End.NOT_POSSIBLE), failure


def documents_given_up(
    round_: settings.Settings,
    book: ledger.Ledger,
    dossier_id: str,
    *,
    switch: Switch,
    run: str | None = None,
) -> DocumentsGivenUp | None:
    """The given-up documents step of the dossier, else `None`; the look-up of totals does not
    belong to it. Dossier not readable or gone: `terms.Environment`, it cannot be said."""
    context = _Context.load(round_, book, switch=switch, run=run)
    entry = manifest.stock(round_.start.work_dir).get(dossier_id)
    dossier = _dossier_read(round_, context, entry, dossier_id)
    if dossier is None:
        raise domain.Environment(f"Dossier {dossier_id} without state or manifest")
    return _documents_given_up(dossier, context)


def _documents_given_up(dossier: "_Dossier", context: "_Context") -> DocumentsGivenUp | None:
    for step in _due(dossier, context, provisional=False):
        if step.step is not domain.AiStep.DOCUMENTS or not step.documents:
            continue
        tally = context.tally(dossier.dossier_id, step)
        if tally.abandon:
            last = tally.failures[-1]
            return DocumentsGivenUp(count=len(step.documents), type=last.type, time=last.time)
    return None


def _errors_differ(dossier: "_Dossier", context: "_Context") -> bool:
    """Whether `errors.md` lies there without given-up documents or is missing despite them; asked
    in detail only where one of the two can be."""
    if not dossier.errors and dossier.dossier_id not in context.book.documents_failed:
        return False
    return dossier.errors != (_documents_given_up(dossier, context) is not None)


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
    """The items of a dossier request; the last carries `last`. Given-up steps are skipped, except
    key facts behind a documents step: what is read there can change their state, `still_open`
    decides before the session."""
    level = Level.REQUEST

    def end(kind: End, failure: tally_rule.Failure | None = None) -> list[Item]:
        return [_item(dossier, None, level, request=request, end=kind, failure=failure, last=True)]

    if dossier.count == 0:
        return end(End.EMPTY)
    sequence: list[Item] = []
    for step in _due(dossier, context):
        if step.step is domain.AiStep.PARTIES:
            continue
        behind_documents = step.step is domain.AiStep.KEY_FACTS and bool(sequence)
        if context.tally(dossier.dossier_id, step).abandon and not behind_documents:
            continue
        if context.in_this_run(dossier.dossier_id, step):
            if step.step in circuit_breakers.DOSSIER_SESSION:
                return []
            continue
        sequence.append(_item(dossier, step, level, request=request))
    if not sequence:
        return end(*_rest_end(dossier, context))
    sequence[-1] = dataclasses.replace(sequence[-1], last=True)
    return sequence


# --- What is due on a dossier ------------------------------------------------------------------


@_fixed
class _Step:
    """A due step of a dossier before it gets a level; `raised`: a note or a correction
    raises it to level 2."""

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
    ledger; `look_up`: checksums of the documents whose total is still to be looked up; `errors`:
    whether `errors.md` lies in the dossier; `edit`: the text of `edit.md`.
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
    look_up: tuple[str, ...]
    errors: bool
    edit: str | None


def _due(dossier: _Dossier, context: "_Context", *, provisional: bool = True) -> list[_Step]:
    """The due steps of the dossier in the order of a sequence; `provisional`: also the
    key facts, which can become due only after open facts or a missing total have been read."""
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
    look_up = _look_up_step(dossier, context)

    # Key facts.
    key_facts = None
    was_read = _read_result_corrections(dossier, context)
    if switch.facts and shape.snippet("facts"):
        fingerprint = _facts_list(dossier, notes, context).fingerprint
        missing = _missing(dossier, shape, "facts")
        change = fingerprint != state.get("facts_fingerprint")
        # If facts or a total are still to be read, the step is provisional when building; before
        # the session `still_open` recomputes it with the facts then read, without anything
        # provisional.
        too_read = provisional and bool(without_facts or note_open or note_different or look_up)
        if change or missing or was_read or too_read:
            key_facts = _Step(
                step=domain.AiStep.KEY_FACTS,
                inputs=_total([fingerprint, *was_read, *context.parts_inputs(missing)]),
                parts=missing,
                corrections=was_read,
                only_advance=bool(was_read) and not (change or missing),
                raised=bool(note_open or was_read),
            )

    documents = None
    if open_:
        documents = _Step(
            step=domain.AiStep.DOCUMENTS,
            inputs=_total(open_),
            documents=tuple(open_),
            raised=bool(note_open or was_read),
        )
        steps.append(documents)
    # The step of the open documents looks up as well; only given up it no longer runs. It stays
    # in front all the same: `documents_given_up` reads it here.
    if look_up is not None and (
        documents is None or context.tally(dossier.dossier_id, documents).abandon
    ):
        steps.append(dataclasses.replace(look_up, raised=bool(was_read)))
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
                    raised=bool(corrections),
                )
            )
        missing = _missing(dossier, shape, "ai")
        if shape.header_missing(
            dossier.parts.get(dossier_parts.HEADER)
        ) or dossier_parts.HEADER in dossier_refill.marked(state, shape):
            missing += (dossier_parts.HEADER,)
        if missing:
            steps.append(
                _Step(
                    step=domain.AiStep.REFILL,
                    inputs=_total(context.parts_inputs(missing)),
                    parts=missing,
                )
            )
        imprint = dossier.occurrences
        if switch.parties and imprint is not None:
            items = dossier.parts.get(dossier_parts.PARTIES)
            if imprint != state.get("parties_base") or items is None:
                steps.append(_Step(step=domain.AiStep.PARTIES, inputs=_total([imprint])))
    return steps


def _missing(dossier: _Dossier, shape: page_shape.PageShape, source: str) -> tuple[str, ...]:
    """The parts of a source that are to be written, in page order: missing or invalid ones and
    those that a refill order has noted."""
    open_ = {*shape.missing(source, dossier.parts), *dossier_refill.marked(dossier.state, shape)}
    return tuple(s.part for s in shape.snippet(source) if s.part in open_)


def _look_up_step(dossier: _Dossier, context: "_Context") -> _Step | None:
    """The documents step for the look-up of the missing totals alone; `None` if none is due or
    it was given up."""
    if not dossier.look_up:
        return None
    step = _Step(step=domain.AiStep.DOCUMENTS, inputs=look_up_inputs(dossier.look_up))
    return None if context.tally(dossier.dossier_id, step).abandon else step


def look_up_due(
    work_dir: Path,
    case: manifest.Manifest,
    facts: Mapping[str, ai_cache.Facts],
    total_from: Iterable[str],
) -> tuple[domain.ManifestEntry, ...]:
    """The documents of the case (counted, without series members, one per content) whose facts
    carry a type from `total_from`, have no amount and have not yet been looked up, as far as
    they have text. Looked up means asked, not amount found: every document is looked up at most
    once. The task list and `document_ai` both ask here, so that they mean the same documents."""
    types = {facts_list.normal(kind) for kind in total_from}
    due: dict[str, domain.ManifestEntry] = {}
    for line in document_rule.tally(case.files):
        was_read = facts.get(line.checksum)
        if line.series is not None or line.checksum in due:
            continue
        if was_read is None or was_read.total_look_up:
            continue
        if facts_list.normal(was_read.facts.get("document_type")) not in types:
            continue
        if _has_amount(was_read.facts.get("amounts")):
            continue
        if _any_text(work_dir, line.checksum):
            due[line.checksum] = line
    return tuple(due.values())


def look_up_inputs(due: Iterable[str]) -> str:
    """The state of the look-up for these documents (checksums), for the tally of its attempts."""
    return _total(["look_up", *due])


def _has_amount(amounts: Any) -> bool:
    return isinstance(amounts, list) and any(
        isinstance(amount, Mapping) and str(amount.get("value") or "").strip() for amount in amounts
    )


def _any_text(work_dir: Path, total: str) -> bool:
    """Whether the content has text at any depth; the full text is opened only if the beginning
    is empty (a scan that only the deep scan could read)."""
    for depth in (text_cache.BEGINNING, text_cache.FULL):
        entry = text_cache.read(work_dir, depth, total)
        if entry is not None and document_rule.has_text(entry.text):
            return True
    return False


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


def _level(step: _Step, *, active: bool, prepared: bool) -> Level:
    """The level of a step without request; `prepared`: the dossier had its initial fill."""
    if step.raised:
        return Level.MAINTENANCE
    if active:
        if step.step is domain.AiStep.REFILL:
            return Level.REFILL
        if step.step is domain.AiStep.INITIAL_FILL:
            return Level.INITIAL_FILL
        return Level.MAINTENANCE
    if prepared:
        return Level.LEGACY
    if step.step is domain.AiStep.INITIAL_FILL:
        return Level.LEGACY_INITIAL_FILL
    return Level.LEGACY_DOCUMENTS


def _level_again(item: Item, step: _Step) -> Level:
    """The level of the step checked again before the session: a request stays a request, the
    same step keeps its level. If an initial fill became an update or vice versa, the level of
    the new step; whether the case is running is read from the category of the item."""
    if item.level is Level.REQUEST or step.step is item.step:
        return item.level
    return _level(
        step,
        active=item.category is not domain.AiCategory.LEGACY,
        prepared=step.step is not domain.AiStep.INITIAL_FILL,
    )


def _item(
    dossier: _Dossier,
    step: _Step | None,
    level: Level,
    *,
    request: domain.Request | None = None,
    end: End | None = None,
    failure: tally_rule.Failure | None = None,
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
        failure=failure,
        **values,
    )


def _order(item: Item) -> tuple[Any, ...]:
    """Level, step, most recently changed case first (without file last), dossier ID. The change
    is computed with the time itself, as in `flows.run`: under Windows `timestamp()` fails for
    times around 1970 (gh-81708)."""
    rank = _RANK[item.step] if item.step is not None else -1
    without = item.change is None
    newest = 0.0 if item.change is None else -(item.change - datetime(1970, 1, 1)).total_seconds()
    return (item.level, rank, without, newest, item.dossier_id)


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


def _legacy_rest(round_: settings.Settings, quiet: time_rule.Rest) -> time_rule.Rest:
    return time_rule.legacy_rest(
        quiet,
        start=round_.value("times.legacy_window_start"),
        end=round_.value("times.legacy_window_end"),
        rest_days=frozenset(round_.value("times.legacy_rest_days")),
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
        look_up = look_up_due(round_.start.work_dir, case, context.facts, context.switch.total_from)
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
        look_up=tuple(line.checksum for line in look_up),
        errors=was_read.errors is not None,
        edit=was_read.edit,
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
    refill: tuple[dossier_refill.Order, ...]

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
            refill=dossier_refill.orders(round_),
        )

    def parts_inputs(self, missing: Iterable[str]) -> list[str]:
        """What missing parts contribute to the state of their step: their names and the marks of
        their refill orders."""
        missing = tuple(missing)
        marks = [f"refill:{part}:{mark}" for part, mark in self.refill if part in missing]
        return [*(f"teil:{t}" for t in missing), *marks]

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

    @functools.cached_property
    def documents_failed(self) -> frozenset[str]:
        """The dossiers whose documents step ended often enough without success that it can be given
        up."""
        return self._failed(frozenset({domain.AiStep.DOCUMENTS}))

    @functools.cached_property
    def steps_failed(self) -> frozenset[str]:
        """The same for the steps that make a dossier "not possible" (any but documents and
        parties), counted together."""
        return self._failed(frozenset(domain.AiStep) - _WITHOUT_END)

    def _failed(self, steps: frozenset[domain.AiStep]) -> frozenset[str]:
        failed = collections.Counter(
            v.dossier_id
            for v in self.attempts
            if v.unit.step in steps and v.result is not domain.Result.OK
        )
        return frozenset(d for d, count in failed.items() if count >= tally_rule.LIMIT)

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
