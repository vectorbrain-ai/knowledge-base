"""Quote search: for a new case of type `to`, find the predecessor of type `from`.

Identical files are compared (checksums from the manifests), never names. A predecessor fits
if at least `coverage` of its files are in the successor and among them at least `min_rarely`
rare ones; **rare** means present in at most `rarely_limit` cases (limit 0: no file is rare).
The coverage of the predecessor is measured, growing successors cost nothing. Files from
archives do not count, a predecessor without files is never a candidate. The type of a case
counts from the header of its manifest.

Result per successor that was read and whose dossier carries neither reference nor hint yet:

- exactly one candidate: reference in the successor and back reference in the predecessor;
- several candidates and the dossier of the successor arose in this run: only a hint in the
  successor;
- otherwise nothing.

The remarks stand as a box in `remarks` of the state (without duplicates) and reach the page
through the gate. First the predecessor is noted, last the successor: if writing is interrupted
in between, the next run searches again, because the successor still carries nothing.
"""

import dataclasses
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import Any

from vbkb.base import log
from vbkb.config import settings
from vbkb.render import wording
from vbkb.storage import dossier_parts, manifest
from vbkb.tasks import dossier_assignment, dossier_publish

# Keys of the remarks in the wording. By the beginnings of reference and hint (the text before
# the first placeholder, in every language) the search recognizes that a dossier is linked.
REF = "quote_search.ref"
HINT = "quote_search.hint"
BACK_REF = "quote_search.back_ref"

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Values:
    """Types and thresholds of the search, as the config names them."""

    from_: str
    to: str
    coverage: float
    min_rarely: int
    rarely_limit: int


@_fixed
class WasRead:
    """A case read in this run; `new` if its dossier arose in this run."""

    dossier_id: str
    new: bool = False


@_fixed
class Candidate:
    """A predecessor and its coverage (share of its files that are in the successor)."""

    dossier_id: str
    coverage: float


@_fixed
class Hit:
    """What was noted for a successor: `type` is `ref` (one predecessor) or
    `hint` (several); `predecessor` are the dossier IDs."""

    successor: str
    predecessor: tuple[str, ...]
    type: str


def values(round_: settings.Settings) -> Values | None:
    """The values of the search; `None` if the building block is off or a type is missing."""
    if not round_.enabled("quote_search"):
        return None
    is_set = Values(
        from_=round_.value("features.quote_search.from"),
        to=round_.value("features.quote_search.to"),
        coverage=round_.value("features.quote_search.coverage"),
        min_rarely=round_.value("features.quote_search.min_rarely"),
        rarely_limit=round_.value("features.quote_search.rarely_limit"),
    )
    return is_set if is_set.from_ and is_set.to else None


# --- Calculate ---------------------------------------------------------------------------------


def quote_index(stock: Mapping[str, manifest.StockEntry], from_: str) -> dict[str, frozenset[str]]:
    """Dossier ID → checksums, for every case of type `from` with at least one file."""
    return {
        dossier_id: entry.check_totals
        for dossier_id, entry in stock.items()
        if entry.header.dossier is not None and entry.header.type == from_ and entry.check_totals
    }


def frequency(stock: Mapping[str, manifest.StockEntry]) -> dict[str, int]:
    """Checksum → in how many cases (of all types) it occurs; several identical files in
    one case count once."""
    counter: dict[str, int] = {}
    for entry in stock.values():
        if entry.header.dossier is None:
            continue
        for total in entry.check_totals:
            counter[total] = counter.get(total, 0) + 1
    return counter


def coverage(
    quote: Collection[str],
    project: Collection[str],
    *,
    frequency: Mapping[str, int],
    values: Values,
) -> float | None:
    """The coverage of the predecessor if it is a candidate, otherwise `None` (also without
    files)."""
    if not quote:
        return None
    shared = set(quote) & set(project)
    share = len(shared) / len(set(quote))
    rarely = sum(1 for total in shared if frequency.get(total, 0) <= values.rarely_limit)
    if share < values.coverage or rarely < values.min_rarely:
        return None
    return share


def candidates(
    project: Collection[str],
    index: Mapping[str, Collection[str]],
    *,
    frequency: Mapping[str, int],
    values: Values,
) -> list[Candidate]:
    """All predecessors from the index that fit, by coverage descending (then by dossier ID)."""
    find = []
    for dossier_id, totals in index.items():
        share = coverage(totals, project, frequency=frequency, values=values)
        if share is not None:
            find.append(Candidate(dossier_id=dossier_id, coverage=share))
    return sorted(find, key=lambda k: (-k.coverage, k.dossier_id))


# --- Search and note ---------------------------------------------------------------------------


def search(round_: settings.Settings, was_read: Iterable[WasRead]) -> tuple[Hit, ...]:
    """For every case read of type `to` whose dossier carries no reference and no hint yet,
    searches the predecessor and notes it. Without the building block nothing happens."""
    search = values(round_)
    if search is None:
        return ()
    stock = manifest.stock(round_.start.work_dir)
    index = quote_index(stock, search.from_)
    if not index:
        return ()
    frequent = frequency(stock)
    hit = []
    for case in {g.dossier_id: g for g in was_read}.values():
        entry = stock.get(case.dossier_id)
        if entry is None or entry.header.type != search.to or entry.header.dossier is None:
            continue
        dossier = dossier_assignment.dossier_folder(round_, entry.header.type, entry.header.dossier)
        state = None if dossier is None else dossier_parts.state_read(dossier)
        if dossier is None or state is None or _linked(state):
            continue
        fits = candidates(
            entry.check_totals,
            {a: s for a, s in index.items() if a != case.dossier_id},
            frequency=frequent,
            values=search,
        )
        if len(fits) == 1:
            kind = "ref"
        elif len(fits) > 1 and case.new:
            kind = "hint"
        else:
            continue
        _remark(round_, stock, case.dossier_id, dossier, [k.dossier_id for k in fits], kind)
        hit.append(
            Hit(
                successor=case.dossier_id,
                predecessor=tuple(k.dossier_id for k in fits),
                type=kind,
            )
        )
        _log.info("Quote search: %s — %s (%d).", entry.header.folder_name, kind, len(fits))
    return tuple(hit)


def _linked(state: Mapping[str, Any]) -> bool:
    beginnings = _beginnings()
    return any(
        beginning in remark for remark in state.get("remarks") or () for beginning in beginnings
    )


def _beginnings() -> tuple[str, ...]:
    """The beginnings of reference and hint in every language: a remark written under another
    language still counts."""
    beginnings = {
        texts[key].split("{", 1)[0].strip()
        for texts in wording.CORE.per_language.values()
        for key in (REF, HINT)
    }
    return tuple(sorted(b for b in beginnings if b))


def _remark(
    round_: settings.Settings,
    stock: Mapping[str, manifest.StockEntry],
    successor: str,
    dossier_successor: Path,
    predecessor: list[str],
    kind: str,
) -> None:
    """First the back references in the dossiers of the predecessors, last the remark in the
    successor."""
    naming = {a: _naming(round_, stock[a]) for a in [successor, *predecessor]}
    if kind == "ref":
        against = f"> [!info] {wording.text(BACK_REF, successor=_full(naming[successor]))}"
        _write(round_, stock, predecessor[0], against)
        text = f"> [!info] {wording.text(REF, predecessor=_full(naming[predecessor[0]]))}"
    else:
        entries = ", ".join(_short(naming[a]) for a in predecessor)
        text = f"> [!info] {wording.text(HINT, entries=entries)}"
    dossier_publish.change(
        dossier_successor,
        lambda _: dossier_parts.Change(remarks=(text,)),
        dossier_id=successor,
        values=_page_value(round_),
    )


def _write(
    round_: settings.Settings,
    stock: Mapping[str, manifest.StockEntry],
    dossier_id: str,
    text: str,
) -> None:
    header = stock[dossier_id].header
    dossier = dossier_assignment.dossier_folder(round_, header.type, header.dossier)
    if dossier is None or dossier_parts.state_read(dossier) is None:
        return
    dossier_publish.change(
        dossier,
        lambda _: dossier_parts.Change(remarks=(text,)),
        dossier_id=dossier_id,
        values=_page_value(round_),
    )


def _page_value(round_: settings.Settings) -> dossier_publish.Values:
    lists = [round_.value("features.sidecar.file_name")] if round_.enabled("sidecar") else []
    return dossier_publish.values(round_, lists=lists)


def _naming(round_: settings.Settings, entry: manifest.StockEntry) -> tuple[str, str, str]:
    """Type, number and name of a case as its dossier shows them (otherwise from the manifest)."""
    header = entry.header
    dossier = dossier_assignment.dossier_folder(round_, header.type, header.dossier)
    state = None if dossier is None else dossier_parts.state_read(dossier)
    number = (state or {}).get("num") or header.number or header.folder_name
    name = (state or {}).get("name") or ""
    return header.type, number, name


def _full(naming: tuple[str, str, str]) -> str:
    kind, number, name = naming
    return f"{kind} **{number}**" + (f" ({name})" if name else "")


def _short(naming: tuple[str, str, str]) -> str:
    _, number, name = naming
    return f"**{number}**" + (f" ({name})" if name else "")
