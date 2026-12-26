"""Refill order: empties parts in all dossiers so that the refill writes them anew.

An order is an entry of `dossier.refill`: a part (file name of a snippet or `header`) and a free
text (`mark`). It is carried out once: afterwards a system event stands in the ledger with part
and mark, and a new mark is a new order. Nobody has to take the entry out again.

`work` belongs at the beginning of a round, before its task list and before its first session: all
dossiers first, then the event. If it breaks off before, no quota has been used, and the next round
repeats it. A dossier that cannot be changed is named in the log and does not hold up the event;
if a location is no longer reachable, there is none. Nor is there one while prepared dossiers, or
others with something to empty, lie in the memory but their manifests are missing (work folder
created anew): the order waits for them. Without any such dossier it is through at once.

Only the machine part and with it the page change; state, notes and the parties list stay.
In dossiers without an initial fill only the parts with source `facts` are emptied, if they are
there: the key facts step may have run before it and writes them anew. AI parts and header stay
there, since the initial fill writes them with the shape of today anyway. In a resting case this
happens only on request while `ai.legacy_prepare` is off. Untouched are dossiers without documents
(nothing is due on them, their text would never come back).

An order for a part that the shape does not have is passed over without an event (`vbkb check`
names it), likewise every order while the shape is faulty and `header` without header fields.
That a part given up earlier gets new attempts is up to the task list: the mark belongs to the
inputs of its steps.
"""

import contextlib
import json
from collections.abc import Iterable
from pathlib import Path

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
    parts = {s.part for source in page_shape.WITH_SNIPPETS for s in shape.snippet(source)}
    if shape.header_fields:
        parts.add(dossier_parts.HEADER)
    done = {e.text for e in ledger.events(book, event=domain.Event.DOSSIER_REFILL)}
    return tuple(o for o in wanted if o[0] in parts and _text(o) not in done)


def work(
    round_: settings.Settings,
    book: ledger.Ledger,
    location: locations.Locations,
    open_: Iterable[Order],
) -> str | None:
    """Empties the parts of these orders in all dossiers (`_to_empty`) and then enters the events.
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
            emptied = False
            try:
                emptied = _empty(dossier, dossier_id, names, values)
                if emptied:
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
                    "emptied for the refill, but its web page was not rebuilt"
                    if emptied
                    else "not emptied for the refill",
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
    _log.info("[AI] Refill of %s: emptied in %d dossiers.", ", ".join(names), count)
    return None


def _empty(
    dossier: Path, dossier_id: str, names: tuple[str, ...], values: dossier_publish.Values
) -> bool:
    """Removes the parts of a dossier (`_to_empty`); whether there was one."""
    there: list[str] = []

    def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change | None:
        there.extend(_to_empty(parts, names, values.shape))
        return dossier_parts.Change(parts=dict.fromkeys(there)) if there else None

    dossier_publish.change(dossier, calculate, dossier_id=dossier_id, values=values, names=names)
    return bool(there)


def _to_empty(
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
    """Whether a prepared dossier, or one with parts to empty before its initial fill, lies in the
    memory, also without a manifest; a dossier folder that cannot be read counts as yes."""
    for source in location.sources:
        if source.dossier_folder is None:
            continue
        try:
            for entry in dossier_key.dossiers_of_type(source.dossier_folder, source.type):
                parts = dossier_parts.read(entry.dossier, names)
                if dossier_parts.is_filled(parts.state) or _to_empty(parts, names, shape):
                    return True
        except FileNotFoundError:
            continue  # not created yet; whether the memory is gone, the caller checks
        except OSError:
            return True
    return False


def _text(order: Order) -> str:
    """The order as the event carries it."""
    return json.dumps(order, ensure_ascii=False)
