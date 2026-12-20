"""Dossier session: the AI writes the AI parts of a dossier — initial fill, update,
refill.

Sequence per item of the task list:

1. Read dossier, manifest and notes; the core documents (precedence of the config, only with
   text) from the manifest as it is now. The update gets only the core documents that are not in
   the base, initial fill and refill all.
2. Create the working copy: initial fill empty, otherwise with today's valid AI parts and the
   valid header, each without the fields the config no longer knows (silently, with a line in
   the log); plus the core document extract up to `ai.core_document_max_kb`.
3. Snapshot of the real dossier (`_Parts`), then the session via `ai_session` (attempt,
   quota calculator, circuit breakers); the size for the quota calculator is job plus extract.
4. Evaluate: if the AI wrote in the real dossier, it is restored — error "session wrote into
   the dossier". Otherwise the copy is checked (checks 2–5); a single wrong file,
   and nothing is adopted.
5. Adopt via `dossier_publish` under the dossier lock: parts, the "Nicht möglich" line removed,
   the state last; then the web page. Initial fill and update set `base` (all core documents of
   the session, sorted), `incorporated_until` (day of the manifest of the session) and
   `still_not_incorporated` (by the manifest of now); the refill does not change the state.
   Inventory and number of documents are set only by reading in.
6. Always: restore the dossier if nothing was adopted, and discard the copy — also on an abort
   that continues afterwards.

An update without a part it may write starts no AI: it counts as succeeded, only base and day
advance. Corrections from the open block of the notes go into every job; open corrections make
all AI parts updatable. If the step fails for the second time, the line
"Nicht möglich: …" stands in the dossier.
"""

import contextlib
import dataclasses
import json
import os
from collections.abc import Callable, Iterable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files, log
from vbkb.config import page_shape, settings
from vbkb.render import ai_jobs, side_sheets
from vbkb.rules import document_rule
from vbkb.storage import (
    dossier_parts,
    dossier_sheets,
    human_task,
    ledger,
    manifest,
    text_cache,
    working_copy,
)
from vbkb.tasks import ai_session, attempt, circuit_breakers, dossier_publish, task_list

WRITE_IN_DOSSIER = "session wrote into the dossier"
REASON_LENGTH = 300
# Fields of the state that only the AI round writes; a session that changes one is
# restored. The others are also written by reading in, they stay.
AI_FIELDS = (
    "base",
    "incorporated_until",
    "parties_base",
    "change_until",
    "facts_fingerprint",
    "facts_missing",
    "facts_uncertain",
    "facts_from_notes",
    "facts_not_adopt",
)

_MISSING = object()  # no file in the copy (unlike `None`: file there, but broken)

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class SessionEnd:
    """How the dossier session ended. `session` is empty if no AI ran (update without a part);
    `reason` is the reason on a failure, on `ok` the removed list entries (or empty); `abandoned`:
    the step failed for the second time, the line "Nicht möglich" stands in the dossier."""

    result: domain.Result
    session: ai_session.Session | None = None
    reason: str | None = None
    abandon: bool = False


@_fixed
class _Core:
    """A core document of the session with its text."""

    checksum: str
    rel_path: str
    date: Any
    text: str
    sender: str | None
    subject: str | None


@_fixed
class _Dossier:
    """What the session has read of dossier and case."""

    state: dict[str, Any] | None
    parts: Mapping[str, Any]
    case: manifest.Manifest | None
    cores: tuple[_Core, ...]
    corrections: tuple[str, ...]


# --- Snapshot of the real dossier --------------------------------------------------------------


@dataclasses.dataclass
class Snapshot:
    """The files under `_Parts` of the real dossier that the AI must not touch, before the
    session: per name the content (`None` = no file) and the state.

    Inventory and key are written by reading in at any time, `further.md` by the staff; they do not
    belong to it. Of the state only the fields of the AI round (`AI_FIELDS`) count, as long as it
    stays valid.
    """

    dossier: Path
    content: dict[str, bytes | None]
    state: bytes | None

    @classmethod
    def include(cls, dossier: Path, names: Iterable[str]) -> "Snapshot":
        folder = dossier_parts.parts_folder(dossier)
        return cls(
            dossier=Path(dossier),
            content={name: files.read_bytes(folder / name) for name in dict.fromkeys(names)},
            state=files.read_bytes(folder / dossier_parts.STATE),
        )

    def defer(self, only: Iterable[str] | None = None) -> tuple[str, ...]:
        """Restores what has changed since the snapshot (with `only` only these names), under the
        dossier lock: changed files get their content back, new ones disappear. A state that has
        become invalid comes back entirely, otherwise only changed fields of the AI round. Result:
        the names that were restored."""
        folder = dossier_parts.parts_folder(self.dossier)
        names = list(self.content) + [dossier_parts.STATE] if only is None else list(only)
        back: list[str] = []
        with dossier_parts.lock(self.dossier):
            for name in names:
                if name == dossier_parts.STATE:
                    if self._state_back():
                        back.append(name)
                    continue
                beforehand = self.content[name]
                path = folder / name
                if files.read_bytes(path) == beforehand:
                    continue
                if beforehand is None:
                    with contextlib.suppress(FileNotFoundError):
                        os.remove(files.long(path))
                else:
                    files.write_bytes(path, beforehand)
                back.append(name)
        return tuple(back)

    def _state_back(self) -> bool:
        path = dossier_parts.parts_folder(self.dossier) / dossier_parts.STATE
        if self.state is None or files.read_bytes(path) == self.state:
            return False
        now = dossier_parts.state_read(self.dossier)
        if now is None:
            files.write_bytes(path, self.state)
            return True
        old = json.loads(self.state.decode("utf-8-sig"))
        fields = {f: old.get(f) for f in AI_FIELDS if now.get(f) != old.get(f)}
        if not fields:
            return False
        dossier_parts.change(self.dossier, lambda _: dossier_parts.Change(state=fields))
        return True


def protected_names(shape: page_shape.PageShape) -> tuple[str, ...]:
    """The files under `_Parts` that a session must not change (without the state)."""
    parts = [s.part for source in page_shape.WITH_SNIPPETS for s in shape.snippet(source)]
    parts += [dossier_parts.HEADER, dossier_parts.PARTIES]
    return (
        *(f"{part}.json" for part in dict.fromkeys(parts)),
        f"{dossier_parts.EDIT}.md",
    )


# --- Session -----------------------------------------------------------------------------------


def execute(
    round_: settings.Settings,
    book: ledger.Ledger,
    connector: domain.AiConnector | None,
    item: task_list.Item,
    *,
    run: str,
    names: Callable[[str], str],
) -> SessionEnd:
    """A dossier session for the item (initial fill, update or refill); `names` gives the name of
    the dossier for a dossier ID (for the circuit breakers). Any other step is `ValueError`.
    Program errors and aborts pass on; the dossier then stands as before."""
    step = item.step
    if item.end is not None or step not in circuit_breakers.DOSSIER_SESSION:
        raise ValueError(f"not a dossier session step: {step!r}")
    shape = page_shape.shape(round_)
    was_read = _read(round_, shape, item)
    if was_read.state is not None and was_read.case is not None:
        allowed = _allowed(shape, item, was_read)
        if step is domain.AiStep.UPDATE and not allowed:
            return _without_ai(round_, book, item, was_read, run=run)

    work_dir = round_.start.work_dir
    snapshot: Snapshot | None = None
    publish = False
    try:
        prepare = _prepare(round_, shape, item, was_read)
        if isinstance(prepare, _Prepare):
            snapshot = Snapshot.include(item.dossier, protected_names(shape))

        def job() -> domain.AiJob:
            if isinstance(prepare, str):
                raise domain.UnitError(prepare)
            return prepare.job

        def evaluate(_text: str) -> str | None:
            nonlocal publish
            if snapshot.defer():
                _log.warning("[AI] %s: %s — deferred.", item.name, WRITE_IN_DOSSIER)
                raise domain.UnitError(WRITE_IN_DOSSIER)
            adopt = _check(round_, shape, item, prepare)
            values = _values(round_)
            _adopt(round_, item, adopt, values)
            publish = True  # from here on the dossier belongs to the session, nothing goes back
            dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=values)
            return adopt.remove

        session = ai_session.execute(
            round_,
            book,
            connector,
            dossier_id=item.dossier_id,
            step=step,
            inputs=item.inputs,
            category=item.category,
            run=run,
            job=job,
            evaluate=evaluate,
            names=names,
            size_kb=prepare.size_kb if isinstance(prepare, _Prepare) else None,
        )
    finally:
        if snapshot is not None and not publish:
            snapshot.defer()
        working_copy.discard(work_dir, item.dossier_id)

    if session.result is domain.Result.OK:
        if session.value:
            _log.info("[AI] %s: %s — %s", item.name, step, session.value)
        return SessionEnd(result=session.result, session=session, reason=session.value)
    abandon = False
    if session.result in (domain.Result.ERROR, domain.Result.TIMEOUT):
        abandon = _abandon(round_, book, item, run=run)
    return SessionEnd(
        result=session.result, session=session, reason=session.reason, abandon=abandon
    )


# --- Read and prepare --------------------------------------------------------------------------


def _read(
    round_: settings.Settings,
    shape: page_shape.PageShape,
    item: task_list.Item,
) -> _Dossier:
    names = [s.part for s in shape.snippet("ai")] + [dossier_parts.HEADER]
    parts = dossier_parts.read(item.dossier, names)
    case = manifest.read(round_.start.work_dir, item.dossier_id)
    cores = () if case is None else _cores(round_, case)
    corrections = tuple(
        e.text
        for e in human_task.note_read(item.dossier, task_list.notes_blocks())
        if e.type == human_task.CHANGE and e.text.strip()
    )
    return _Dossier(
        state=parts.state,
        parts=parts.parts,
        case=case,
        cores=cores,
        corrections=tuple(dict.fromkeys(corrections)),
    )


def _cores(round_: settings.Settings, case: manifest.Manifest) -> tuple[_Core, ...]:
    """The core documents of the case with text, in order of precedence (counted files together
    with contents that lie only in an archive; without series members)."""
    lines = {line.rel_path: line for line in document_rule.tally(case.files) if line.series is None}
    candidates = document_rule.core_documents(
        [
            document_rule.Document(
                rel_path=line.rel_path,
                date=line.date_mail or line.date,
                checksum=line.checksum,
                with_text=True,
            )
            for line in lines.values()
        ],
        round_.value("read.core_documents"),
    )
    cores = []
    for candidate in candidates:
        entry = text_cache.read(round_.start.work_dir, text_cache.BEGINNING, candidate.checksum)
        if entry is None or not document_rule.has_text(entry.text):
            continue
        line = lines[candidate.rel_path]
        cores.append(
            _Core(
                checksum=candidate.checksum,
                rel_path=candidate.rel_path,
                date=candidate.date,
                text=entry.text,
                sender=entry.sender or line.sender,
                subject=entry.subject or line.subject,
            )
        )
    return tuple(cores)


def _allowed(
    shape: page_shape.PageShape, item: task_list.Item, was_read: _Dossier
) -> tuple[str, ...]:
    """The parts the session may write: the initial fill all AI parts of the shape, the refill
    those of the item (also the header), the update those of the item that stand valid in the
    dossier today."""
    fields = {s.part: s.fields for s in shape.snippet("ai")}
    if item.step is domain.AiStep.INITIAL_FILL:
        return tuple(fields)
    if item.step is domain.AiStep.REFILL:
        return tuple(t for t in item.parts if t in fields or t == dossier_parts.HEADER)
    return tuple(
        part
        for part in item.parts
        if part in fields
        and not page_shape.missing(was_read.parts.get(part), fields[part], shape.value_lists)
    )


@_fixed
class _Prepare:
    """The prepared session: job, size for the quota calculator, allowed parts, whether the header
    belongs to it, and the content of the copy (name → value, without foreign fields)."""

    job: domain.AiJob
    size_kb: int
    allowed: tuple[str, ...]
    with_header: bool
    copy: Mapping[str, Any]
    base: tuple[str, ...]
    incorporated_until: str | None


def _prepare(
    round_: settings.Settings,
    shape: page_shape.PageShape,
    item: task_list.Item,
    was_read: _Dossier,
) -> "_Prepare | str":
    """Create copy and extract and build the job; a reason (text) if the dossier is not suitable
    for it (that then counts as an error of the session)."""
    if was_read.state is None:
        return "Dossier state missing or invalid"
    if was_read.case is None:
        return "Case card missing"
    step = item.step
    allowed = _allowed(shape, item, was_read)
    header_valid = not shape.header_missing(was_read.parts.get(dossier_parts.HEADER))
    copy: dict[str, Any] = {}
    if step is not domain.AiStep.INITIAL_FILL:
        for snippet in shape.snippet("ai"):
            today = was_read.parts.get(snippet.part)
            if not page_shape.missing(today, snippet.fields, shape.value_lists):
                copy[snippet.part] = _known(item.name, snippet.part, today, snippet)
        if header_valid:
            copy[dossier_parts.HEADER] = _known(
                item.name,
                dossier_parts.HEADER,
                was_read.parts[dossier_parts.HEADER],
                shape.header_fields,
            )
    work_dir = round_.start.work_dir
    working_copy.create(
        work_dir,
        item.dossier_id,
        {f"{name}.json": _json_text(value) for name, value in copy.items()},
    )
    if step is domain.AiStep.UPDATE:
        base = set(was_read.state.get("base") or ())
        extract_cores = [k for k in was_read.cores if k.checksum not in base]
    else:
        extract_cores = list(was_read.cores)
    extract = working_copy.extract_write(
        work_dir,
        item.dossier_id,
        [_extract_document(core) for core in extract_cores],
        upper_limit_kb=round_.value("ai.core_document_max_kb"),
    )
    if extract.not_include:
        _log.info(
            "[AI] %s: not included (over %s KB): %s",
            item.name,
            round_.value("ai.core_document_max_kb"),
            ", ".join(extract.not_include),
        )

    dossier = ai_jobs.Dossier(
        number=was_read.state.get("num") or was_read.case.header.folder_name,
        shape=shape,
        index_file=os.fspath(Path(item.dossier) / dossier_sheets.DOCUMENT_INDEX),
        core_document_file=working_copy.CORE_DOCUMENTS,
        company=ai_jobs.Company(name=round_.value("company.name"), tag=round_.value("company.tag")),
        skill=round_.value(
            "ai.skill_refresh" if step is domain.AiStep.UPDATE else "ai.skill_initial_fill"
        ),
        corrections=was_read.corrections,
        hints=tuple(round_.value("features.facts.hint_dossier")),
    )
    with_header = True
    if step is domain.AiStep.INITIAL_FILL:
        text = ai_jobs.initial_fill(dossier)
    elif step is domain.AiStep.UPDATE:
        with_header = header_valid
        dossier = dataclasses.replace(dossier, shape=_only_allowed(shape, allowed))
        text = ai_jobs.update(
            dossier,
            parts={t: copy[t] for t in allowed},
            header=was_read.parts.get(dossier_parts.HEADER),
        )
    else:
        with_header = dossier_parts.HEADER in item.parts
        text = ai_jobs.refill(
            dossier,
            missing=[t for t in allowed if t != dossier_parts.HEADER],
            header_missing=with_header,
        )
    size = len(text.encode("utf-8")) + len(files.read_bytes(extract.path) or b"")
    return _Prepare(
        job=domain.AiJob(task_type=str(step), text=text),
        size_kb=-(-size // working_copy.BYTE_PER_KB),
        allowed=tuple(t for t in allowed if t != dossier_parts.HEADER),
        with_header=with_header,
        copy=copy,
        base=tuple(sorted(k.checksum for k in was_read.cores)),
        incorporated_until=was_read.case.header.was_read.date().isoformat(),
    )


def _known(dossier: str, name: str, value: Any, fields: Any) -> Any:
    """The value without the fields the config no longer knows (with a line in the log)."""
    fields = fields.fields if isinstance(fields, page_shape.Snippet) else fields
    known, rel_path = page_shape.only_known(value, fields)
    if rel_path:
        _log.warning(
            "[AI] %s: part %s — fields the config does not know are dropped: %s",
            dossier,
            name,
            ", ".join(rel_path),
        )
    return known


def _only_allowed(shape: page_shape.PageShape, allowed: Iterable[str]) -> page_shape.PageShape:
    """The shape for the job of the update: exactly the allowed AI parts are updated
    (also those without `update` if a correction makes them due)."""
    allowed = set(allowed)
    return dataclasses.replace(
        shape,
        sections=tuple(
            dataclasses.replace(
                section,
                snippet=tuple(
                    dataclasses.replace(s, update=s.part in allowed) for s in section.snippet
                ),
            )
            if section.source == "ai"
            else section
            for section in shape.sections
        ),
    )


def _extract_document(core: _Core) -> working_copy.ExtractDocument:
    header = [
        f"{what}: {value.strip()}"
        for what, value in (("Von", core.sender), ("Betreff", core.subject))
        if value and value.strip()
    ]
    text = "\n".join(header) + "\n\n" + core.text if header else core.text
    return working_copy.ExtractDocument(
        name=core.rel_path.rsplit("/", 1)[-1], rel_path=core.rel_path, text=text
    )


def _json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


# --- Check -------------------------------------------------------------------------------------


@_fixed
class _Adopt:
    """What goes into the dossier: parts by name, fields of the state, removed entries."""

    parts: Mapping[str, Any]
    state: Mapping[str, Any]
    remove: str | None = None


def _check(
    round_: settings.Settings,
    shape: page_shape.PageShape,
    item: task_list.Item,
    prepare: _Prepare,
) -> _Adopt:
    """The check of the copy; a single wrong file: `UnitError`."""
    copy = working_copy.folder(round_.start.work_dir, item.dossier_id)
    fields = {s.part: s.fields for s in shape.snippet("ai")}
    fields[dossier_parts.HEADER] = shape.header_fields
    names = [*prepare.allowed, *([dossier_parts.HEADER] if prepare.with_header else [])]
    update = item.step is domain.AiStep.UPDATE
    error: list[str] = []
    parts: dict[str, Any] = {}
    remove: list[str] = []
    for name in names:
        value = _from_copy(copy, name)
        if update:
            old = prepare.copy.get(name)
            if value is _MISSING or value == old:
                continue
            if value is None and name == dossier_parts.HEADER:
                continue  # an unreadable header leaves the old one in place
            if value is not None and not page_shape.has_content(value):
                continue  # an emptied part leaves the old one in place
        if value is _MISSING:
            error.append(f"{name}: missing")
            continue
        if value is None:
            error.append(f"{name}: not a JSON object")
            continue
        notices = page_shape.value_check(value, fields[name], shape.value_lists)
        if notices:
            error.append(f"{name}: {'; '.join(notices)}")
            continue
        parts[name] = value
        if update:
            remove += [
                f"{field.caption or field.name}: {dossier_publish.entry_render(field, entry)}"
                for field, entry in page_shape.dropped_entries(
                    prepare.copy.get(name), value, fields[name]
                )
            ]
    if error:
        raise domain.UnitError(" · ".join(error)[:REASON_LENGTH])
    state: dict[str, Any] = {}
    if item.step is not domain.AiStep.REFILL:
        state = {
            "base": list(prepare.base),
            "incorporated_until": prepare.incorporated_until,
        }
    reason = ("remove: " + "; ".join(remove))[:REASON_LENGTH] if remove else None
    return _Adopt(parts=parts, state=state, remove=reason)


def _from_copy(copy: Path, name: str) -> Any:
    """A part from the copy: `_MISSING` without a file, `None` if it is not a JSON object (also
    inside a code fence); a BOM does no harm."""
    data = files.read_bytes(copy / f"{name}.json")
    if data is None:
        return _MISSING
    try:
        value = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


# --- Adopt -------------------------------------------------------------------------------------


def _values(round_: settings.Settings) -> dossier_publish.Values:
    lists = [round_.value("features.sidecar.file_name")] if round_.enabled("sidecar") else []
    return dossier_publish.values(round_, lists=lists)


def _adopt(
    round_: settings.Settings,
    item: task_list.Item,
    adopt: _Adopt,
    values: dossier_publish.Values,
) -> None:
    """Parts, "Nicht möglich" line removed, the state last — in one go, with the page."""

    def calculate(_parts: dossier_parts.Parts) -> dossier_parts.Change:
        state = dict(adopt.state)
        if "base" in state:
            state["still_not_incorporated"] = _still_not_incorporated(
                round_, item.dossier_id, state["base"]
            )
        return dossier_parts.Change(
            state=state,
            parts=adopt.parts,
            texts={dossier_parts.EDIT: None},
        )

    dossier_publish.change(item.dossier, calculate, dossier_id=item.dossier_id, values=values)


def _still_not_incorporated(
    round_: settings.Settings, dossier_id: str, base: Iterable[str]
) -> str | None:
    """Day of the most recent core document of the manifest of now that is not in the base."""
    case = manifest.read(round_.start.work_dir, dossier_id)
    if case is None:
        return None
    base = set(base)
    open_ = [k.date for k in _cores(round_, case) if k.checksum not in base]
    return max(open_).date().isoformat() if open_ else None


def _without_ai(
    round_: settings.Settings,
    book: ledger.Ledger,
    item: task_list.Item,
    was_read: _Dossier,
    *,
    run: str,
) -> SessionEnd:
    """Update without a part it may write: no AI, only base and day advance (as a succeeded
    attempt, so that the dossier is not due again)."""
    adopt = _Adopt(
        parts={},
        state={
            "base": sorted(k.checksum for k in was_read.cores),
            "incorporated_until": was_read.case.header.was_read.date().isoformat(),
        },
    )
    unit = domain.AttemptAi(step=item.step, inputs=item.inputs)
    with attempt.attempt(
        book, kind=domain.AttemptType.AI, dossier_id=item.dossier_id, run=run, unit=unit
    ):
        values = _values(round_)
        _adopt(round_, item, adopt, values)
        dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=values)
    _log.info("[AI] %s: update without an updatable part — without AI.", item.name)
    return SessionEnd(result=domain.Result.OK)


def _abandon(
    round_: settings.Settings,
    book: ledger.Ledger,
    item: task_list.Item,
    *,
    run: str,
) -> bool:
    """If the step is now abandoned, the line "Nicht möglich: …" stands in the dossier."""
    tally = ai_session.tally(
        book,
        dossier_id=item.dossier_id,
        unit=domain.AttemptAi(step=item.step, inputs=item.inputs),
        run=run,
    )
    if not tally.abandon:
        return False
    kind = tally.failures[-1].type

    def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change:
        open_ = (parts.state or {}).get("still_not_incorporated")
        text = side_sheets.edit(
            at=clock.now().date(),
            reason=kind,
            papers_from=date.fromisoformat(open_) if open_ else None,
        )
        return dossier_parts.Change(texts={dossier_parts.EDIT: text})

    values = _values(round_)
    dossier_publish.change(item.dossier, calculate, dossier_id=item.dossier_id, values=values)
    dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=values)
    _log.warning("[AI] %s: %s failed twice — given up.", item.name, item.step)
    return True
