"""Web output: the overview pages in the web folder, the dossier structure and the web pages of
the dossiers.

Written are start page, activity, one list per source (the source of the folders without a case
gets "Allgemein" with its free folders), `_Dossier_Structure.json` for the AI at the
workstation and `_Customization.md`, how this installation is set (running add-ons, every
setting that differs from its default; `config_reference.customization`). The start page always
carries the part "Nachtlauf": it loads the file of the night reconcile
itself, "alt ab" comes from `reconcile.old_starting_at_days`. The web page of a dossier or free
folder is created via `dossier_publish`. Every page is rewritten only if its text changes. What
stands in the page is computed by `render.web_pages`; here the values are collected from
memory, manifests and ledger.

Updating happens only after a run with work: without a processed case everything stays as it
is. Dossier structure and customization are by-products; if one fails, the pages are written
anyway. Both are built from the customization of the round every time and written only if their
content changed, so they cost nothing when nothing changed. After a run without work the run
writes these two alone (`settings_write`), so a change is there after the next run in any case.

The checksum of the filter text in the dossier structure also says by which text the pages of the
dossiers are built: if it changes, those that hide a contradiction are rebuilt first, without AI.

**Page "KI-Kontingent"**: only with the AI part (`heartbeat.Ai`, passed by
the caller as long as the AI round is on); then the start page also carries its card. Without
it there is neither page nor card (off means off). It is built without timestamp and written only
if the content changed, so the tick can write it every time.
"""

import dataclasses
import math
import os
import threading
from collections.abc import Collection, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files, log
from vbkb.config import config_reference, locations, module_directory, page_shape, settings
from vbkb.render import ai_jobs, side_sheets, web_pages, wording
from vbkb.rules import document_rule, findings, name_rule, tally_rule, time_rule
from vbkb.storage import (
    dossier_key,
    dossier_parts,
    dossier_sheets,
    inbox,
    ledger,
    manifest,
    text_cache,
    web_folder,
)
from vbkb.tasks import (
    attempt,
    dossier_assignment,
    dossier_publish,
    heartbeat,
    task_list,
)

# Name of the page in the web folder; `web_folder` writes it under this name.
AI_PAGE = "AI-Quota.html"
# Held by whoever writes here: the run and the tick beside it both write the overview and the page
# "KI-Kontingent", which belong together. One at a time, otherwise the page could stay without its
# card on the start page.
LOCK = threading.Lock()
# Period of the succeeded initial fills from which the forecast of the legacy is computed.
FORECAST_DAYS = 7

HINT = (
    "Die Teile einer Akte liegen je Akte im Ordner {parts}: der Kopf in {header}, je Schnipsel "
    "eine "
    "Datei mit dem hier genannten Namen."
)

_fixed = dataclasses.dataclass(frozen=True, kw_only=True)
_log = log.logger(__name__)


@_fixed
class Result:
    """What was updated: the names of the newly written pages in the web folder and the number
    of newly written web pages of dossiers and free folders."""

    pages: tuple[str, ...] = ()
    dossiers: int = 0


def maintain(
    round_: settings.Settings,
    *,
    book: ledger.Ledger,
    process: Collection[str],
    now: datetime | None = None,
) -> Result:
    """Updates the pages after a run: the web pages of the processed cases
    (dossier IDs) and the overview. If nothing was processed, nothing happens."""
    if not process:
        return Result()
    dossiers = dossier_page_write(round_, process)
    pages = overview_write(round_, book=book, now=now)
    return Result(pages=pages, dossiers=dossiers)


# --- Web pages of the dossiers ----------------------------------------------------------------


def dossier_page_write(round_: settings.Settings, dossier_ids: Collection[str]) -> int:
    """Writes `_Project.html` of the dossiers and free folders among `dossier_ids` with a
    manifest; result: number of newly written pages. A page that fails costs the others
    nothing."""
    location = locations.compose(round_)
    directory = dossier_key.read_all(location)
    stock = manifest.stock(location.work_dir)
    values = dossier_publish.values(round_)
    general = (wording.text("web.general.title"), _page_general(round_))
    written = 0
    for dossier_id in sorted(set(dossier_ids) & set(stock)):
        discovery = directory.dossiers.get(dossier_id)
        if discovery is not None:
            dossier, back_refs = discovery.dossier, ()
        elif stock[dossier_id].header.dossier is None:
            dossier = _unit(round_, location, stock[dossier_id].header)
            back_refs = (general,) if general[1] else ()
        else:
            continue
        if not os.path.isdir(files.long(dossier)):
            continue
        name = Path(dossier).name
        what = wording.text("heartbeat.web_page", name=name)
        with log.by_product(what, __name__, log_as=f"web page of {name}"):
            written += dossier_publish.web_page(
                dossier,
                dossier_id=dossier_id,
                values=values,
                back_refs=back_refs,
                text_only=location.dossier_folder(stock[dossier_id].header.type) is None,
            )
    return written


def _unit(
    round_: settings.Settings, location: locations.Locations, header: manifest.Header
) -> Path:
    source = round_.source(header.type) or {}
    root = location.memory / (source.get("dossier_folder") or header.type)
    return dossier_sheets.free_folder(root, header.folder_name)


def _page_general(round_: settings.Settings) -> str:
    """Name of the page "Allgemein"; empty if there is no source without dossiers."""
    source = next((q for q in round_.sources() if q["only_text"]), None)
    if source is None:
        return ""
    return web_pages.page_name(source["type"], source["dossier_folder"], source["page"])


# --- Overview ---------------------------------------------------------------------------------


def settings_write(round_: settings.Settings) -> None:
    """The two files that follow the settings, each as a by-product: dossier structure and
    customization."""
    what = wording.text("heartbeat.dossier_structure")
    with log.by_product(what, __name__, log_as="dossier structure"):
        dossier_structure_write(round_)
    what = wording.text("heartbeat.customization")
    with log.by_product(what, __name__, log_as="customization"):
        customization_write(round_)


def overview_write(
    round_: settings.Settings,
    *,
    book: ledger.Ledger,
    with_lists: bool = True,
    now: datetime | None = None,
    ai: heartbeat.Ai | None = None,
) -> tuple[str, ...]:
    """Writes start page, activity and (with `with_lists`) the lists and "Allgemein" into the web
    folder; with the lists also the dossier structure and the customization (`settings_write`: it
    may rebuild pages of dossiers, which would hold up the tick). With `ai` (AI round on) also the
    page "KI-Kontingent" with card, without it a page lying there is dropped. Result: the names of
    the newly written pages in the order start page, activity, lists, KI-Kontingent."""
    now = now or clock.now()
    location = locations.compose(round_)
    web = location.memory / round_.value("dossier.web_folder")
    web_folder.web_create(web)
    if with_lists:
        settings_write(round_)
    directory = dossier_key.read_all(location)
    stock = manifest.stock(location.work_dir)
    days = round_.value("times.overview_days")
    sources = round_.sources()
    lists: list[tuple[str, str]] = []
    tiles: list[web_pages.Tile] = []
    for source in sources:
        page = web_pages.page_name(source["type"], source["dossier_folder"], source["page"])
        title = web_pages.list_title(source["type"], source["dossier_folder"])
        if source["only_text"]:
            units = _units(location, stock, source, book)
            line = web_pages.folder_text(len(units))
            lists.append(
                (
                    page,
                    web_pages.general_page(names=dossier_publish.NAMES, units=units),
                )
            )
        else:
            lines = _lines(round_, location, directory, source)
            line = web_pages.case_text(len(lines))
            lists.append(
                (
                    page,
                    web_pages.list_page(
                        names=dossier_publish.NAMES,
                        kind=title,
                        lines=lines,
                        columns=_columns(round_),
                        create=now,
                    ),
                )
            )
        tiles.append(
            web_pages.Tile(
                type=title,
                page=page,
                line=line,
                icon=source["icon"],
                rank=source["order"],
            )
        )
    index = web_pages.start_page(
        names=dossier_publish.NAMES,
        title=round_.value("company.page_title") or wording.text("company.page_title"),
        tiles=tiles,
        days=days,
        locked=len(round_.value("storage.blocklist")),
        create=now,
        ai_page=AI_PAGE if ai is not None else None,
        night_run=web_pages.NightRun(
            file=web_folder.RECONCILE,
            old_starting_at_days=round_.value("reconcile.old_starting_at_days"),
        ),
    )
    events = web_pages.activity(
        ledger.attempts(book, types=[domain.AttemptType.CASE]), now=now, days=days
    )
    activity = web_pages.activity_page(
        names=dossier_publish.NAMES,
        events=events,
        days=days,
        refs=_refs(location, directory),
        create=now,
    )
    pages = [
        (dossier_publish.NAMES.start_page, index),
        (dossier_publish.NAMES.activity, activity),
    ]
    if with_lists:
        pages += lists
    written = [name for name, text in pages if web_folder.page_write(web, name, text)]
    if ai is None:
        web_folder.page_remove(web, AI_PAGE)
    elif ai_page_write(round_, book=book, ai=ai, now=now):
        written.append(AI_PAGE)
    return tuple(written)


# --- Page "KI-Kontingent" ---------------------------------------------------------------------


def ai_page_write(
    round_: settings.Settings,
    *,
    book: ledger.Ledger,
    ai: heartbeat.Ai,
    now: datetime | None = None,
) -> bool:
    """Writes `AI-Quota.html` if its content changes (`True`). Memory must be there;
    it creates the web folder."""
    now = now or clock.now()
    web = locations.compose(round_).memory / round_.value("dossier.web_folder")
    web_folder.web_create(web)
    content = ai_page_content(round_, book, ai, now)
    text = web_pages.ai_page(names=dossier_publish.NAMES, page=content, now=now)
    return web_folder.page_write(web, AI_PAGE, text)


def ai_page_content(
    round_: settings.Settings,
    book: ledger.Ledger,
    ai: heartbeat.Ai,
    now: datetime,
) -> web_pages.AiPage:
    """What the page shows: the core part of the heartbeat, per pending request the dossier
    with size and decline, the parties to be caught up, the waiting line of `legacy` (only
    while the task list has an initial fill of a resting case, `task_list.initial_fill_waits`; so
    only with `ai.legacy_prepare`), the legacy (only with `ai.legacy_prepare`) and
    the display of the connector."""
    situation = heartbeat.ai_situation(round_, book, ai)
    wait = {w.category: w for w in situation.wait}
    dossiers = _ai_dossiers(round_, book, now)
    initial_fill = wait.get(domain.AiCategory.LEGACY)
    # Without an open resting case there is none, and the task list need not read any dossier.
    if initial_fill is not None and not (
        dossiers.legacy.open and task_list.initial_fill_waits(round_, book, now=now)
    ):
        initial_fill = None
    return web_pages.AiPage(
        condition=situation.condition,
        connector=situation.connector,
        display=situation.display,
        since=situation.since,
        reason=situation.reason,
        run_end=situation.run_end,
        requests=_ai_requests(round_, book, ai),
        maintenance=wait.get(domain.AiCategory.MAINTENANCE),
        parties=dossiers.parties,
        initial_fill=initial_fill,
        legacy=dossiers.legacy if round_.value("ai.legacy_prepare") else None,
    )


def _ai_requests(
    round_: settings.Settings, book: ledger.Ledger, ai: heartbeat.Ai
) -> list[web_pages.AiRequest]:
    """The pending dossier requests in order of arrival: the dossier (by name as soon as the
    request is read in) with the text amount of its core documents and the decline of the
    connector for this size."""
    box = locations.compose(round_).inbox
    located = inbox.requests(box, domain.RequestType.HUB)
    if not located:
        return []
    dossier_per_file: dict[str, str] = {}
    for line in ledger.once_more_lines(book):
        if line.request is not None:
            dossier_per_file[line.request] = line.dossier_id
    stock = manifest.stock(round_.start.work_dir)
    result = []
    for request in located:
        name, size = request.case, None
        entry = stock.get(dossier_per_file.get(request.file, ""))
        if entry is not None:
            name = entry.header.dossier or entry.header.folder_name
            size = core_document_kb(round_, entry.header.dossier_id)
        wait = None
        if ai.connector is not None:
            release = ai.connector.may_launch(
                round_, domain.AiCategory.REQUEST, size or heartbeat.QUERY_KB, None
            )
            if not release.allowed:
                wait = web_pages.AiWait(
                    category=domain.AiCategory.REQUEST, until=release.until, reason=release.reason
                )
        result.append(web_pages.AiRequest(dossier=name, size_kb=size, wait=wait))
    return result


def core_document_kb(round_: settings.Settings, dossier_id: str) -> int | None:
    """The text amount of the core documents of the case in KB (of each the beginning, UTF-8,
    started KB counted whole), at most `ai.core_document_max_kb`; without a manifest empty."""
    # An estimate of what `tasks.dossier_session._core_document` and `render.ai_jobs.core_extract`
    # put into the job. Kept apart: those also add the passages on the keywords and leave out what
    # is already incorporated, which needs the state of the dossier and a search through the whole
    # texts. If the beginning or the limit changes, change both.
    case = manifest.read(round_.start.work_dir, dossier_id)
    if case is None:
        return None
    size = 0
    for core in document_rule.core_documents(case.files, round_.value("read.core_documents")):
        entry = text_cache.read(round_.start.work_dir, core.checksum)
        if entry is not None:
            size += len(entry.text[: document_rule.BEGINNING_CHAR].encode("utf-8"))
    return min(math.ceil(size / 1024), round_.value("ai.core_document_max_kb"))


@_fixed
class _AiDossiers:
    parties: int
    legacy: web_pages.AiLegacy


def _ai_dossiers(round_: settings.Settings, book: ledger.Ledger, now: datetime) -> _AiDossiers:
    """Over all dossiers: how many filled dossiers have to catch up their parties (building block
    `parties`: occurrences changed or no list) and state and forecast of the resting
    cases; those from before the cutoff date count on their own, not as open. A dossier that
    cannot be read does not count (line in the log)."""
    active_days = round_.value("times.active_days")
    cutoff = time_rule.cutoff_from(round_.value)
    with_parties = round_.enabled("parties")
    parties = filled = open_ = only_text = 0
    for entry in manifest.stock(round_.start.work_dir).values():
        header = entry.header
        if header.dossier is None:
            continue
        folder = dossier_assignment.dossier_folder(round_, header.type, header.dossier)
        if folder is None:
            continue
        try:
            state = dossier_parts.state_read(folder)
            is_filled = dossier_parts.is_filled(state)
            if with_parties and is_filled and _parties_due(round_, folder, header, state):
                parties += 1
        except OSError as error:
            _log.warning("[AI] AI quota page: %s not readable (%s)", header.dossier, error)
            continue
        if state is None:
            continue
        if time_rule.is_active(entry.newest, now, active_days):
            continue
        if is_filled:
            filled += 1
        elif time_rule.before_cutoff(entry.newest, cutoff):
            only_text += 1
        else:
            open_ += 1
    return _AiDossiers(
        parties=parties,
        legacy=web_pages.AiLegacy(
            filled=filled,
            open=open_,
            forecast=_forecast(book, now, open_),
            only_text=None if cutoff is None else only_text,
        ),
    )


def _parties_due(
    round_: settings.Settings, folder: Path, header: manifest.Header, state: Mapping[str, Any]
) -> bool:
    """Whether the filled dossier has to catch up its parties: occurrences changed or no list. A
    broken list counts as none; if the list or the manifest is not readable: `OSError`."""
    listed = dossier_parts.part_read(folder, dossier_parts.PARTIES) is not None
    case = manifest.read(round_.start.work_dir, header.dossier_id)
    imprint = None if case is None else manifest.occurrence_imprint(case)
    return imprint is not None and (imprint != state.get("parties_base") or not listed)


def _forecast(book: ledger.Ledger, now: datetime, open_: int) -> str:
    """When the open resting cases would be done, by the succeeded initial fills of the last
    `FORECAST_DAYS` days (like the quota report)."""
    if open_ == 0:
        return wording.text("ai.forecast_nothing")
    since = now - timedelta(days=FORECAST_DAYS)
    succeeded = sum(
        1
        for v in ledger.attempts(book, types=[domain.AttemptType.AI])
        if v.result is domain.Result.OK
        and v.unit.step is domain.AiStep.INITIAL_FILL
        and v.end is not None
        and v.end >= since
    )
    if succeeded == 0:
        return wording.text("ai.forecast_unknown", days=FORECAST_DAYS)
    days = math.ceil(open_ * FORECAST_DAYS / succeeded)
    if days == 1:
        return wording.text("ai.forecast_day")
    return wording.text("ai.forecast_days", days=days)


def _folder_name(location: locations.Locations, dossier_folder: Path) -> str:
    return dossier_folder.relative_to(location.memory).as_posix()


def _refs(location: locations.Locations, directory: dossier_key.Directory) -> dict[str, str]:
    """Dossier ID → reference from the web folder to the web page of the dossier."""
    refs = {}
    for dossier_id, discovery in directory.dossiers.items():
        dossier_folder = location.dossier_folder(discovery.type)
        if dossier_folder is not None:
            refs[dossier_id] = web_pages.dossier_ref(
                dossier_publish.NAMES,
                _folder_name(location, dossier_folder),
                discovery.dossier_name,
            )
    return refs


def _columns(round_: settings.Settings) -> list[web_pages.Column]:
    return [
        web_pages.Column(field=s["field"], title=s["title"], filter=s["filter"])
        for s in round_.value("dossier.list_columns")
    ]


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _lines(
    round_: settings.Settings,
    location: locations.Locations,
    directory: dossier_key.Directory,
    source: Mapping[str, Any],
) -> list[web_pages.Line]:
    """The cases of a source for the list: by the header of their page, without excluded ones,
    descending by num (the newest first, as in the record)."""
    dossier_folder = location.dossier_folder(source["type"])
    if dossier_folder is None:
        return []
    columns = [s.field for s in _columns(round_)]
    lines = []
    for discovery in directory.dossiers.values():
        if discovery.type != source["type"]:
            continue
        header = dossier_sheets.header_read(discovery.dossier) or {}
        if header.get("excluded"):
            continue
        count = header.get("count_documents")
        lines.append(
            web_pages.Line(
                num=_text(header.get("num") or discovery.key.number),
                name=_text(header.get("name") or discovery.dossier_name),
                ref=web_pages.dossier_ref(
                    dossier_publish.NAMES,
                    _folder_name(location, dossier_folder),
                    discovery.dossier_name,
                ),
                values={field: _text(header.get(field)) for field in columns},
                count_documents=int(count) if str(count).isdigit() else None,
                incorporated_until=_text(header.get("incorporated_until")) or None,
                filed_under=name_rule.filed_under(discovery.key.folder_name or ""),
            )
        )
    return sorted(lines, key=lambda z: (z.num.casefold(), z.name.casefold()), reverse=True)


# --- Allgemein --------------------------------------------------------------------------------


def _units(
    location: locations.Locations,
    stock: Mapping[str, manifest.StockEntry],
    source: Mapping[str, Any],
    book: ledger.Ledger,
) -> list[web_pages.FreeFolder]:
    """The free folders of the source without dossier, by name; the documents come from the
    manifest, given-up files from the ledger."""
    root = location.memory / (source["dossier_folder"] or source["type"])
    root_name = root.relative_to(location.memory).as_posix()
    result = []
    headers = sorted(
        (
            e.header
            for e in stock.values()
            if e.header.type == source["type"] and e.header.dossier is None
        ),
        key=lambda k: (k.folder_name.casefold(), k.folder_name),
    )
    for header in headers:
        case = manifest.read(location.work_dir, header.dossier_id)
        if case is None:
            continue
        folder = dossier_sheets.free_folder(root, header.folder_name)
        loose = manifest.loose_without_result(case.without_result)
        result.append(
            web_pages.FreeFolder(
                name=header.folder_name,
                documents=document_rule.count_documents(case.files, loose),
                state=wording.date_time(header.was_read),
                ref=web_pages.dossier_ref(
                    dossier_publish.NAMES, root_name, folder.relative_to(root).as_posix()
                ),
                not_readable=_not_readable(book, header.dossier_id, case),
            )
        )
    return result


def _not_readable(
    book: ledger.Ledger, dossier_id: str, case: manifest.Manifest
) -> tuple[tuple[str, str], ...]:
    """The unreadable files of a free folder with their reason: those not read in the last read and
    those given up. A given-up file is an ordinary line of the manifest; whether it is given up
    and why, the ledger says, asked only if a line without text carries a warning."""
    found = {
        line.rel_path: _not_readable_reason(line.reason)
        for line in case.without_result
        if not line.was_read
    }
    units = {
        domain.AttemptFile(rel_path=file.rel_path, checksum=file.checksum)
        for file in case.files
        if file.text_source is None and file.warning and file.rel_path not in found
    }
    if units:
        tallies = attempt.tallies(
            book, kind=domain.AttemptType.READ, dossier_id=dossier_id, units=units
        )
        for unit, tally in tallies.items():
            if tally.abandon:
                found[unit.rel_path] = side_sheets.not_readable_text(tally.failures[-1].type)
    return tuple(sorted(found.items(), key=lambda f: (f[0].casefold(), f[0])))


def _not_readable_reason(reason: str) -> str:
    try:
        kind = tally_rule.FailType(reason)
    except ValueError:
        kind = tally_rule.FailType.ERROR
    return side_sheets.not_readable_text(kind)


# --- Customization --------------------------------------------------------------------------------


def customization_write(round_: settings.Settings) -> bool:
    """Writes `_Customization.md` into memory if the content changes (`True`)."""
    return web_folder.customization_write(round_.start.memory, customization(round_))


def customization(round_: settings.Settings) -> str:
    """The page of the customization for the AI at the workstation: the running add-ons,
    connector and quota calculator (by package name) and every setting of the round that differs
    from its default. They are found through the module directory as in the round (with the
    same `features.addon_paths`, so twins in two folders are found too); the modules are loaded
    already, so this costs little."""
    found = module_directory.directory(
        round_.value("features.addons"),
        round_.value("ai.connector"),
        round_.value("ai.quota"),
        round_.start.work_dir,
        addon_paths=round_.value(module_directory.ADDON_PATHS),
    )
    running: list[tuple[str, tuple[domain.AddonSettings, ...], Any]] = []
    for name, part in (
        (module_directory.CONNECTOR_PREFIX + round_.value("ai.connector"), found.connector),
        (module_directory.QUOTA_PREFIX + round_.value("ai.quota"), found.calculator),
    ):
        if part is not None:
            running.append((name, part.settings, part.wording))
    running += [(addon.name, addon.settings, addon.wording) for addon in found.addons]
    return config_reference.customization(round_.value, wording.CORE, running=running)


# --- Dossier structure ------------------------------------------------------------------------


def dossier_structure_write(round_: settings.Settings) -> bool:
    """Writes `_Dossier_Structure.json` into memory if the content changes (`True`).

    If the page shape is faulty, there is no structure: `terms.UnitError`. If the filter text
    changed, the pages come first: after an abort the next run still sees the change.
    """
    memory = round_.start.memory
    structure = dossier_structure(round_)
    before = web_folder.dossier_structure_read(memory)
    if before is None or _filter_checksum(before) != _filter_checksum(structure):
        _hidden_rebuild(round_)
    return web_folder.dossier_structure_write(memory, structure)


def _filter_checksum(structure: Mapping[str, Any]) -> str:
    return structure.get("findings", {}).get("filter_checksum", "")


def _hidden_rebuild(round_: settings.Settings) -> None:
    """Rebuilds page and web page of every dossier with a judgement "do not show", whatever text
    it is by. One that fails is reported and costs the others nothing; it is not repeated."""
    values = dossier_publish.values(round_)
    directory = dossier_key.read_all(locations.compose(round_))
    for dossier_id, discovery in directory.dossiers.items():
        dossier, name = discovery.dossier, discovery.dossier_name
        what = wording.text("heartbeat.web_page", name=name)
        with log.by_product(what, __name__, log_as=f"web page of {name}"):
            parts = dossier_parts.read(dossier, [dossier_parts.FINDINGS]).parts
            items = findings.load(parts[dossier_parts.FINDINGS])
            if any(item.filter is not None and not item.filter.show for item in items):
                dossier_publish.maintain(dossier, dossier_id=dossier_id, values=values)
                dossier_publish.web_page(dossier, dossier_id=dossier_id, values=values)


def dossier_structure(round_: settings.Settings) -> dict[str, Any]:
    """How a dossier is built, for the AI at the workstation: header, snippets with section,
    value lists and a hint. Without instructions and empty values. With the building block
    `parties` on, plus the list of parties with their fields (file as in memory,
    `parties_list.json`). Last, where contradictions stand and are handed in, what counts as
    one, and the filter text, if any, with the checksum a judgement must carry."""
    shape = page_shape.shape(round_)
    if not shape.valid:
        raise domain.UnitError("page shape invalid: " + "; ".join(shape.error))
    structure: dict[str, Any] = {
        "header": {
            "file": f"{dossier_parts.HEADER}.json",
            "fields": [_field(field) for field in shape.header_fields],
        },
        "snippet": [
            {
                "file": f"{snippet.part}.json",
                "section": snippet.section,
                "fields": [_field(field) for field in snippet.fields],
            }
            for source in page_shape.WITH_SNIPPETS
            for snippet in shape.snippet(source)
        ],
    }
    if round_.enabled("parties"):
        structure["parties"] = {
            "file": f"{dossier_parts.PARTIES}.json",
            "fields": [
                _field(page_shape.read_field(raw)) for raw in round_.value(page_shape.PARTIES)
            ],
        }
    structure["value_lists"] = {name: list(values) for name, values in shape.value_lists.items()}
    structure["hint"] = HINT.format(
        parts=dossier_parts.PARTS, header=f"{dossier_parts.HEADER}.json"
    )
    filter_ = round_.value("dossier.findings_filter").strip()
    structure["findings"] = _without_empty(
        {
            "file": f"{dossier_parts.FINDINGS}.json",
            "inbox": inbox.FINDINGS_FOLDER,
            "filter": filter_,
            "filter_checksum": findings.filter_checksum(filter_),
            "definition": ai_jobs.FINDING_DEFINITION,
        }
    )
    return structure


def _field(field: page_shape.Field) -> dict[str, Any]:
    return _without_empty(
        {
            "name": field.name,
            "type": field.type,
            "caption": field.caption,
            "value_list": field.value_list,
            "subfields": [_field(under) for under in field.subfields],
        }
    )


def _without_empty(values: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in values.items() if value not in (None, "", [], {})}
