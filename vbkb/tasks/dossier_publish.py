"""Publishing: change the parts of the dossier and always build the page `_Project.md` entirely
from them.

The only way a change of the parts reaches the page (gate). Everything happens under the
dossier lock and in one go: calculation is against the parts as they currently lie on disk; if
writing a part or the page fails, everything afterwards lies byte for byte as before. The page is
written only if its text changes.

Before every write the key of the dossier is checked: if it carries another dossier ID, it
belongs to another folder and nothing is written (error on the case). If the page shape of the
round is faulty, no page is built; the old one stays, the parts are written.

References stand only on sheets that exist: notes, document index, parties, then the lists
of the values (logs and images), then the `refs` of the state.

Next to `_Project.md` stands `_Project.html`, built from the manifest, the page and the parties as
they lie on disk, and the keywords of the files from the AI cache. `web_page` writes it, separate
from the change of the parts: the manifest comes last in the run, a web page in the same go would
be at the old state. Without a manifest no web page is created. Dossiers and free folders
without a dossier get one the same way.

`document_index_write` is the only place that puts together `_Document_Index.md`, for reading in
and for the documents run.
"""

import dataclasses
import os
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files, log
from vbkb.config import locations, page_shape, settings
from vbkb.render import case_page, document_index, web_pages, wording
from vbkb.rules import document_rule, findings, name_rule
from vbkb.storage import (
    ai_cache,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    human_task,
    ledger,
    manifest,
    web_folder,
)
from vbkb.tasks import dossier_assignment

FURTHER = "further"
# The names of the pages that a web page of the dossier refers to; the overview pages are written
# by `web_output` under the same names.
NAMES = web_pages.Names(
    start_page="index.html",
    activity="Activity.html",
    case_page=dossier_sheets.WEB_PAGE,
    state=web_folder.STATE,
)

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Values:
    """What the page needs from the round: page shape, name of the first header field and the
    names of further sheets of the dossier (`_<…>.md`) that are referred to if they exist. For the
    contradictions the checksum of the filter text of today (empty: none).
    For the web page also the locations (without them none is created), the name of the web folder
    and the header fields of the list columns (`dossier.list_columns`), which also stand in its
    header row."""

    shape: page_shape.PageShape
    field_type: str
    findings_filter: str
    lists: tuple[str, ...] = ()
    memory: Path | None = None
    work_dir: Path | None = None
    web_folder: str = "Web"
    log_folder: Path | None = None
    header_fields: tuple[str, ...] = ()


def values(round_: settings.Settings, *, lists: Iterable[str] | None = None) -> Values:
    """The values of the round; `lists` are the sheets of the building blocks. Without them: the
    list of logs and images if it is switched on."""
    if lists is None:
        lists = [round_.value("features.sidecar.file_name")] if round_.enabled("sidecar") else []
    return Values(
        shape=page_shape.shape(round_),
        field_type=round_.value("dossier.field_type"),
        findings_filter=findings.filter_checksum(round_.value("dossier.findings_filter")),
        lists=tuple(lists),
        memory=round_.start.memory,
        work_dir=round_.start.work_dir,
        web_folder=round_.value("dossier.web_folder"),
        log_folder=round_.start.log_folder,
        header_fields=tuple(column["field"] for column in round_.value("dossier.list_columns")),
    )


def notes_blocks() -> human_task.Blocks:
    """The block names of `_Notes.md` in the set language; only these are recognised."""
    return human_task.Blocks(
        open=wording.text("human_task.block_open"),
        adopt=wording.text("human_task.block_adopt"),
        end=wording.text("human_task.block_end"),
    )


def change(
    dossier: Path,
    calculate: Callable[[dossier_parts.Parts], dossier_parts.Change | None],
    *,
    dossier_id: str,
    values: Values,
    names: Iterable[str] = (),
) -> dossier_parts.Parts:
    """Changes the parts of the dossier and then builds the page, all in one go.

    `calculate` gets the parts under the lock (state, header, contradictions, the snippets of
    the page and those from `names`) and returns the change (`None`: nothing, not even a new page).
    If the dossier carries the key of another dossier ID: `terms.UnitError`. Result: the parts
    afterwards.
    """

    def under_lock(parts: dossier_parts.Parts) -> dossier_parts.Change | None:
        _belongs(dossier, dossier_id)
        return calculate(parts)

    return dossier_parts.change(
        dossier,
        under_lock,
        names=[*_page_parts(values.shape), *names],
        afterwards=lambda parts: _page_write(dossier, parts, values),
    )


def findings_known(
    today: dossier_parts.Parts, notes: Sequence[human_task.Entry]
) -> tuple[findings.Known, ...]:
    """The entries of the list for a job, settled or not by the notes."""
    items = findings.load(today.parts[dossier_parts.FINDINGS])
    return findings.known(items, findings.marks(notes, items))


def finding_place(
    rel_path: str, entry: domain.ManifestEntry | None, value: str = ""
) -> findings.Place:
    """The place with what the manifest says about its document (`None`: not in it)."""
    # `tasks.key_facts` makes its places itself, with the date from the facts; the reason is there.
    return findings.Place(
        checksum=entry.checksum if entry else "",
        rel_path=rel_path,
        date=document_rule.date_sent_or_file(entry).date().isoformat() if entry else "",
        value=value,
    )


def findings_accept(
    reported: Mapping[str, Any],
    documents: Mapping[int, findings.Place],
    *,
    known: Sequence[findings.Known] = (),
    found_by: str,
    what: str,
    unreadable: int = 0,
) -> findings.Accepted:
    """The contradictions reported today; what drops out is only counted in the log under `what`,
    together with the lines that were already `unreadable`."""
    found = findings.accept(
        reported,
        documents,
        known=known,
        found_by=found_by,
        day=clock.now().date().isoformat(),
    )
    if discarded := unreadable + found.dropped:
        _log.warning(
            "[AI] %s: %d line(s) of the findings unreadable or without evidence, discarded.",
            what,
            discarded,
        )
    return found


def findings_part(
    today: dossier_parts.Parts, found: findings.Accepted
) -> dict[str, dict[str, Any]]:
    """For `calculate` of `change`: the list of contradictions as it lies on disk with what an
    answer brings; empty if nothing changes. What the answer both resolves and reports again stays
    open."""
    before = findings.load(today.parts[dossier_parts.FINDINGS])
    after = findings.touch(findings.resolve(before, found.resolved), found.touched)
    after = findings.insert(after, found.new)
    return {} if after == before else {dossier_parts.FINDINGS: findings.dump(after)}


def maintain(dossier: Path, *, dossier_id: str, values: Values) -> None:
    """Builds the page from the parts as they are and writes it if its text changes."""
    change(dossier, lambda _: dossier_parts.Change(), dossier_id=dossier_id, values=values)


def web_page(
    dossier: Path,
    *,
    dossier_id: str,
    values: Values,
    back_refs: Sequence[tuple[str, str]] = (),
    text_only: bool = False,
) -> bool:
    """Rewrites `_Project.html` of the dossier or free folder if its text changes (`True`).

    It is built from the manifest, `_Project.md` and `_Parties.md` as they lie, with the keywords
    of the files from the AI cache; without a manifest there is no page
    (`False`). `back_refs`: pairs (title, page in the web folder) for free folders. If the dossier
    carries the key of another dossier ID: `terms.UnitError`; with `text_only` (a source for the
    search only) that is the rest of a former dossier, and the page is built from the manifest
    alone.
    """
    try:
        _belongs(dossier, dossier_id)
    except domain.UnitError:
        if not text_only:
            raise
        return _web_page_write(dossier, dossier_id, None, values, back_refs, foreign=True)
    return _web_page_write(
        dossier, dossier_id, dossier_parts.state_read(dossier), values, back_refs
    )


def document_index_write(
    round_: settings.Settings,
    dossier: Path,
    case: manifest.Manifest,
    *,
    keywords: Mapping[str, ai_cache.Keywords],
    facts: Mapping[str, ai_cache.Facts],
) -> None:
    """Writes `_Document_Index.md` of the dossier or free folder from the manifest and the AI
    cache; `keywords` and `facts` are empty if they are switched off."""
    header = case.header
    loose_files = dossier_assignment.is_loose_files(
        header.type, header.folder_name, header.folder_path, locations.compose(round_)
    )
    text = document_index.create(
        number=header.number,
        folder_name=header.folder_name if loose_files else header.folder_path.name,
        with_dossier=header.dossier is not None,
        state=header.was_read,
        files=case.files,
        series_list=[
            dataclasses.replace(series, rel_path="")
            if series.rel_path == manifest.STEM_FOLDER
            else series
            for series in case.series_list
        ],
        with_text=document_rule.texts(case.files),
        keywords={total: entry.keywords for total, entry in keywords.items()},
        facts={total: entry.facts for total, entry in facts.items()},
        phases=round_.value("read.phases"),
        group_starting_at=round_.value("read.index_group_starting_at"),
        group_names=round_.value("read.index_group_names"),
        tag=round_.value("company.tag"),
        loose=manifest.loose_without_result(case.without_result),
    )
    dossier_sheets.write(dossier, dossier_sheets.DOCUMENT_INDEX, text)


def entry_render(field: page_shape.Field, entry: Any) -> str:
    """An entry of a list field of an AI part as the page shows it, as one line without label
    and bullet (for the reason of an update that removed entries); empty if the page does not
    show it."""
    without = dataclasses.replace(field, caption="")
    return case_page.field_render({field.name: [entry]}, [without]).removeprefix("- ")


def parties_blocks(
    entries: Iterable[Any], fields: Sequence[page_shape.Field], without_role: str
) -> list[str]:
    """The parties per role combination: heading (`without_role` if none), below it each entry in
    the presentation of the case page; the role (first field of the type `values`) appears only in
    the heading."""
    role = next((f for f in fields if f.type == "values"), None)
    remaining = [f for f in fields if f is not role]
    groups: dict[str, list[str]] = {}
    for entry in entries:
        roles = entry.get(role.name) if role is not None else None
        roles = [r for r in roles if isinstance(r, str) and r] if isinstance(roles, list) else []
        title = ", ".join(roles) or without_role
        groups.setdefault(title, []).append(case_page.field_render(entry, remaining))
    blocks: list[str] = []
    for title, texts in groups.items():
        blocks.append(f"## {title}")
        blocks += [t for t in texts if t]
    return blocks


# --- Web page ------------------------------------------------------------------------------------


def _web_page_write(
    dossier: Path,
    dossier_id: str,
    state: dict | None,
    values: Values,
    back_refs: Sequence[tuple[str, str]],
    *,
    foreign: bool = False,
) -> bool:
    """With `foreign` the parts and sheets in the folder belong to another dossier."""
    if values.work_dir is None or values.memory is None:
        return False
    if state and state.get("excluded"):
        return False  # an excluded dossier carries no machine text, not even a web page
    case = manifest.read(values.work_dir, dossier_id)
    if case is None:
        return False
    header = case.header
    state = state or {}
    try:
        depth = len(Path(dossier).relative_to(values.memory).parts)
    except ValueError:
        depth = 2
    text = web_pages.dossier_page(
        names=NAMES,
        kind=state.get("type") or header.type,
        num=state.get("num") if state else header.number,
        name=state.get("name") or Path(header.folder_name).name,
        folder_path=os.fspath(state.get("folder_path") or header.folder_path),
        files=case.files,
        series_list=case.series_list,
        loose=manifest.loose_without_result(case.without_result),
        with_text=document_rule.texts(case.files),
        keywords=_keywords(values, case.files),
        case_page=None if foreign else files.read_text(dossier_sheets.page(dossier)),
        parties=None if foreign else files.read_text(Path(dossier) / dossier_sheets.PARTIES),
        depth=depth,
        web_folder=values.web_folder,
        back_refs=back_refs,
        header_fields=values.header_fields,
        errors=None if foreign else dossier_parts.errors_read(dossier),
    )
    return dossier_sheets.write(dossier, dossier_sheets.WEB_PAGE, text)


def _keywords(
    values: Values, files_: Collection[domain.ManifestEntry]
) -> dict[str, tuple[str, ...]]:
    """The keywords of the contents of this case from the AI cache (a content without keywords
    with an empty list: it counts as done); without a log folder none."""
    if values.log_folder is None:
        return {}
    # Only the own case: the store of the whole company is large
    own = {file.checksum for file in files_}
    cache = ai_cache.keywords_load(ledger.open_ledger(values.log_folder), own)
    return {
        file.checksum: cache[file.checksum].keywords for file in files_ if file.checksum in cache
    }


# --- Page ----------------------------------------------------------------------------------------


def _page_parts(shape: page_shape.PageShape) -> list[str]:
    """The JSON parts the page consists of; with a faulty shape without its snippets (the names
    in it are then perhaps not valid part names)."""
    fixed = [dossier_parts.HEADER, dossier_parts.FINDINGS]
    if not shape.valid:
        return fixed
    return [
        *fixed,
        *(part.part for source in page_shape.WITH_SNIPPETS for part in shape.snippet(source)),
    ]


def _page_write(dossier: Path, parts: dossier_parts.Parts, values: Values) -> None:
    if parts.state is None:
        return
    if not values.shape.valid:
        _log.warning(
            "Page shape invalid — page of %s not rebuilt: %s",
            Path(dossier).name,
            "; ".join(values.shape.error),
        )
        return
    listed = findings.load(parts.parts.get(dossier_parts.FINDINGS))
    text = case_page.page(
        shape=values.shape,
        state=parts.state,
        header=parts.parts.get(dossier_parts.HEADER),
        parts=parts.parts,
        texts={
            dossier_parts.INVENTORY: parts.inventory,
            dossier_parts.EDIT: _processing(parts),
            FURTHER: human_task.further_read(dossier),
        },
        refs=_existing_one_sheets(dossier, values.lists),
        field_type=values.field_type,
        findings=findings.view(
            listed,
            findings.marks(human_task.note_read(dossier, notes_blocks()), listed),
            values.findings_filter,
        ),
        filed_under=_filed_under(dossier),
    )
    dossier_sheets.write(dossier, dossier_sheets.PAGE, text)


def _filed_under(dossier: Path) -> str:
    """The folders above the case, from the key; empty if it is missing or broken."""
    try:
        key = dossier_key.read(dossier)
    except dossier_key.Unreadable:
        return ""
    return name_rule.filed_under(key.folder_name or "") if key else ""


def _processing(parts: dossier_parts.Parts) -> str | None:
    """The section on the processing by the scan machine: the line of `edit.md` and below it that of
    `errors.md`, as far as they are there."""
    lines = [text.strip("\n") for text in (parts.edit, parts.errors) if text and text.strip()]
    return "\n\n".join(lines) or None


def _existing_one_sheets(dossier: Path, lists: Iterable[str]) -> list[str]:
    """Reference targets (name without extension) of the sheets that lie in the dossier, in fixed
    order."""
    sheets = (
        human_task.NOTES,
        dossier_sheets.DOCUMENT_INDEX,
        dossier_sheets.PARTIES,
        *lists,
    )
    return [
        Path(sheet).stem
        for sheet in dict.fromkeys(sheets)
        if os.path.isfile(files.long(Path(dossier) / sheet))
    ]


def _belongs(dossier: Path, dossier_id: str) -> None:
    """Checks before writing that the dossier belongs to this dossier ID; without a key it belongs
    to the folder that claims it."""
    key = dossier_key.read(dossier)
    if key is not None and key.dossier_id != dossier_id:
        raise domain.UnitError(
            f"the dossier {Path(dossier).name} belongs to another folder ({key.folder_name})"
        )
