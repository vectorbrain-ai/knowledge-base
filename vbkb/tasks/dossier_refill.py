"""Refill order: marks parts in all dossiers so that the refill writes them anew.

An order is an entry of `dossier.refill`: a part (file name of a snippet or `header`) and a free
text (`mark`). It is carried out once: afterwards a system event stands in the ledger with part
and mark, and a new mark is a new order. Nobody has to take the entry out again.

No content is taken away: the part stays as it is, only its name is noted in the state of the
dossier (`dossier_parts.REWRITE`). A noted part is due like a missing one (`task_list`), as long as
the shape has it (`marked`). The step that delivers it replaces it and removes the note in one go
(`done`); until then, however long the AI takes or fails, the old content stands there.

`work` belongs at the beginning of a round, before its task list and before its first session: all
dossiers first, then the event. If it breaks off before, no quota has been used, and the next round
repeats it. A dossier that cannot be changed is named in the log and does not hold up the event;
if a location is no longer reachable, there is none. Nor is there one while prepared dossiers, or
others with something to note, lie in the memory but their manifests are missing (work folder
created anew): the order waits for them. Without any such dossier it is through at once.

In dossiers without an initial fill only the parts with source `facts` are noted, if they are
there: the key facts step may have run before it and writes them anew. AI parts and header are not,
since the initial fill writes them with the shape of today anyway. Dossiers without documents get
no note either (nothing is due on them).

An order for a part that the shape does not have is passed over without an event (`vbkb check`
names it), likewise every order while the shape is faulty and `header` without header fields.
That a part given up earlier gets new attempts is up to the task list: the mark belongs to the
inputs of its steps.
"""

import contextlib
import json
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import log, processes
from vbkb.config import locations, page_shape, settings
from vbkb.storage import dossier_key, dossier_parts, ledger, manifest
from vbkb.tasks import dossier_assignment, dossier_publish, start_check

SETTING = "dossier.refill"

_log = log.logger(__name__)

# What can go wrong with a dossier without a program error (no traceback in the log).
_EXPECTED = (OSError, ValueError, domain.Environment, domain.UnitError)

# Part and mark.
Order = tuple[str, str]


def orders(round_: settings.Settings) -> tuple[Order, ...]:
    """The orders of the config, each once."""
    return tuple(dict.fromkeys((e["part"], e["mark"]) for e in round_.value(SETTING)))


def open_orders(round_: settings.Settings, book: ledger.Ledger) -> tuple[Order, ...]:
    """The orders that can be carried out and have not been yet."""
    wanted = orders(round_)
    if not wanted:
        return ()
    shape = page_shape.shape(round_)
    if not shape.valid:
        return ()
    parts = _parts(shape)
    through = {e.text for e in ledger.events(book, event=domain.Event.DOSSIER_REFILL)}
    return tuple(o for o in wanted if o[0] in parts and _text(o) not in through)


def marked(state: Mapping[str, Any] | None, shape: page_shape.PageShape) -> frozenset[str]:
    """The parts noted in the state that the shape still has."""
    return _parts(shape).intersection((state or {}).get(dossier_parts.REWRITE) or ())


def done(state: Mapping[str, Any] | None, written: Collection[str]) -> dict[str, list[str]]:
    """The change of the state after these parts were written anew: the note without them; empty if
    none of them was noted."""
    noted = (state or {}).get(dossier_parts.REWRITE) or []
    left = [name for name in noted if name not in written]
    return {dossier_parts.REWRITE: left} if left != noted else {}


def _parts(shape: page_shape.PageShape) -> frozenset[str]:
    """The parts an order can be for: all snippets, the header only with fields."""
    parts = {s.part for source in page_shape.WITH_SNIPPETS for s in shape.snippet(source)}
    return frozenset(parts | {dossier_parts.HEADER} if shape.header_fields else parts)


def work(
    round_: settings.Settings,
    book: ledger.Ledger,
    location: locations.Locations,
    open_: Iterable[Order],
) -> str | None:
    """Notes the parts of these orders in all dossiers (`_to_mark`) and then enters the events.
    `None`: done, or the orders wait for the manifests; otherwise the location that is no longer
    reachable (no event)."""
    open_ = tuple(open_)
    names = tuple(dict.fromkeys(part for part, _ in open_))
    lists = [round_.value("features.sidecar.file_name")] if round_.enabled("sidecar") else []
    values = dossier_publish.values(round_, lists=lists)
    dossiers = []
    for dossier_id, entry in manifest.stock(round_.start.work_dir).items():
        dossier = dossier_assignment.dossier_folder(round_, entry.header.type, entry.header.dossier)
        if dossier is not None:
            dossiers.append((dossier_id, dossier))
    if not dossiers:
        prepared = _prepared_there(location, names, values.shape)
        unreachable = start_check.check(location, volumes=False)
        if unreachable:
            return "; ".join(unreachable)
        if prepared:
            _log.info("[AI] Refill of %s waits: no manifests of the dossiers.", ", ".join(names))
            return None
    count = 0
    with processes.awake_held() if dossiers else contextlib.nullcontext():
        for dossier_id, dossier in dossiers:
            noted = False
            try:
                noted = _mark(dossier, dossier_id, names, values)
                if noted:
                    count += 1
                    dossier_publish.web_page(dossier, dossier_id=dossier_id, values=values)
            except ledger.NotReadable:
                raise
            except Exception as error:
                # A program error too costs only this dossier, otherwise no round gets past it.
                unreachable = start_check.check(location, volumes=False)
                if unreachable:
                    return "; ".join(unreachable)
                _log.warning(
                    "[AI] %s: %s (%s)",
                    dossier.name,
                    "noted for the refill, but its web page was not rebuilt"
                    if noted
                    else "not noted for the refill",
                    log.error_text(error),
                    exc_info=None if isinstance(error, _EXPECTED) else error,
                )
    for order in open_:
        ledger.event_enter(
            book,
            process=domain.Process.AI,
            event=domain.Event.DOSSIER_REFILL,
            text=_text(order),
        )
    _log.info("[AI] Refill of %s: noted in %d dossiers.", ", ".join(names), count)
    return None


def _mark(
    dossier: Path, dossier_id: str, names: tuple[str, ...], values: dossier_publish.Values
) -> bool:
    """Notes the parts of a dossier (`_to_mark`) in its state; whether there was one."""
    there: list[str] = []

    def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change | None:
        there.extend(_to_mark(parts, names, values.shape))
        if not there:
            return None
        noted = parts.state.get(dossier_parts.REWRITE) or ()
        return dossier_parts.Change(
            state={dossier_parts.REWRITE: list(dict.fromkeys([*noted, *there]))}
        )

    dossier_publish.change(dossier, calculate, dossier_id=dossier_id, values=values, names=names)
    return bool(there)


def _to_mark(
    parts: dossier_parts.Parts, names: Iterable[str], shape: page_shape.PageShape
) -> tuple[str, ...]:
    """Those of the parts that are there and that a later step writes anew; before the initial
    fill only the ones from the facts."""
    if parts.state is None or parts.state.get("count_documents") == 0:
        return ()
    if not dossier_parts.is_filled(parts.state):
        facts = {s.part for s in shape.snippet("facts")}
        names = [name for name in names if name in facts]
    return tuple(name for name in names if parts.parts[name] is not None)


def _prepared_there(
    location: locations.Locations, names: tuple[str, ...], shape: page_shape.PageShape
) -> bool:
    """Whether a prepared dossier, or one with parts to note before its initial fill, lies in the
    memory, also without a manifest; a dossier folder that cannot be read counts as yes."""
    for source in location.sources:
        if source.dossier_folder is None:
            continue
        try:
            for entry in dossier_key.dossiers_of_type(source.dossier_folder, source.type):
                parts = dossier_parts.read(entry.dossier, names)
                if dossier_parts.is_filled(parts.state) or _to_mark(parts, names, shape):
                    return True
        except FileNotFoundError:
            continue  # not created yet; whether the memory is gone, the caller checks
        except OSError:
            return True
    return False


def _text(order: Order) -> str:
    """The order as the event carries it."""
    return json.dumps(order, ensure_ascii=False)
