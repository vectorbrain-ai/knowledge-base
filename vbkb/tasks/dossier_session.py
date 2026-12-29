"""Dossier session: the AI answers with the AI parts of a dossier — initial fill, update,
refill. It only reads; the program builds the parts from the lines of its answer
(`answer_lines`).

Sequence per item of the task list:

1. Read dossier, manifest and notes; the core documents (precedence of the config, only with
   text) from the manifest as it is now. For the update only those that are not in the base are
   new, for initial fill and refill all.
2. Build the job with the extract of the new core documents up to `ai.core_document_max_kb`
   (beginning and places of the keywords); the others it only names, by their rank among all. The
   working copy holds the whole text of each that is not complete in the job, and nothing else.
   For the update the job shows today's content of the parts it may change and of
   the valid header, each without the fields the config no longer knows (with a line in the log).
   A part that a refill order has noted keeps those fields in the dossier: the refill may still
   need them. If not all core documents fit into the extract, or the base names one that is gone,
   the refill shows today's content of its parts as well, with these fields, so that nothing from
   the documents the AI does not see gets lost.
3. Snapshot of the real dossier (`_Parts`), then the session via `ai_session` (attempt,
   quota calculator, circuit breakers).
4. Evaluate: if the AI wrote in the real dossier, it is restored — error "session wrote into the
   dossier". Otherwise the answer is read (`_check`). Initial fill and refill take every part that
   was delivered; the rest stays missing and is refilled, and only an answer without any part is an
   error. A part whose content of today was shown counts as delivered only if it is whole and not
   empty; otherwise it stays as it is, with its note. The update takes all or nothing: if anything
   may have been lost outside of the blocks, the new documents must not count as incorporated.
   Within a block what cannot be read never removes anything; a changed text beside it is an error
   (`_supplement`). Initial fill and update also report contradictions; their block is read apart
   from the parts, and what is wrong in it costs nothing else.
5. Adopt via `dossier_publish` under the dossier lock: parts, the "Nicht möglich" line removed,
   the state last; then the web page. Incorporated is only what stood in the job: initial fill and
   update set `base` (all core documents of the session without the new ones that did not fit,
   sorted) and `incorporated_until` (day of the manifest of the session); the refill only takes
   out of `base` what did not fit. The next update brings the rest; it comes to an end, because
   every session takes at least one new document and every refill delivers at least one part. With
   `base` goes `still_not_incorporated` (by the manifest of now). Initial fill and refill take the
   parts they write off the note of the refill orders (`dossier_refill`).
   Inventory and number of documents are set only by reading in.
6. Always: restore the dossier if nothing was adopted, and discard the copy — also on an abort
   that continues afterwards. The list of contradictions does not belong to the snapshot: others
   enter something at any time.

An update without a part it may write starts no AI: it counts as succeeded, only base and day
advance. Corrections from the notes go into every job, as far as `Marks.as_correction` counts them;
open corrections make all AI parts updatable. If the step fails for the second time, the line
"Nicht möglich: …" stands in the dossier.
"""

import contextlib
import dataclasses
import json
import os
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, files, log
from vbkb.config import page_shape, settings
from vbkb.render import ai_jobs
from vbkb.rules import answer_lines, document_rule, findings, word_places
from vbkb.storage import (
    dossier_parts,
    dossier_sheets,
    human_task,
    ledger,
    manifest,
    text_cache,
    working_copy,
)
from vbkb.tasks import (
    ai_session,
    attempt,
    circuit_breakers,
    dossier_publish,
    dossier_refill,
    task_list,
)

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
    "facts_from_notes",
    "facts_not_adopt",
    dossier_parts.REWRITE,
)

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
    """A core document of the session: `number` is its rank, `text` its `_whole_text`."""

    number: int
    checksum: str
    rel_path: str
    date: Any
    text: str


@_fixed
class _Dossier:
    """What the session has read of dossier and case."""

    state: dict[str, Any] | None
    parts: Mapping[str, Any]
    case: manifest.Manifest | None
    cores: tuple[_Core, ...]
    corrections: tuple[str, ...]
    known: tuple[findings.Known, ...]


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
        del was_read  # holds the whole core texts; the session needs them only in the working copy
        if isinstance(prepare, _Prepare):
            snapshot = Snapshot.include(item.dossier, protected_names(shape))

        def job() -> domain.AiJob:
            if isinstance(prepare, str):
                raise domain.UnitError(prepare)
            return prepare.job

        def evaluate(text: str) -> str | None:
            nonlocal publish
            if snapshot.defer():
                _log.warning("[AI] %s: %s — deferred.", item.name, WRITE_IN_DOSSIER)
                raise domain.UnitError(WRITE_IN_DOSSIER)
            adopt = _check(shape, item, prepare, text)
            values = dossier_publish.values(round_)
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
    names = [s.part for s in shape.snippet("ai")] + [dossier_parts.HEADER, dossier_parts.FINDINGS]
    parts = dossier_parts.read(item.dossier, names)
    case = manifest.read(round_.start.work_dir, item.dossier_id)
    cores = () if case is None else _cores(round_, case)
    notes = human_task.note_read(item.dossier, dossier_publish.notes_blocks())
    listed = findings.load(parts.parts[dossier_parts.FINDINGS])
    marks = findings.marks(notes, listed)
    corrections = tuple(
        findings.without_mark(e.text)
        for e in notes
        if e.type == human_task.CHANGE and marks.as_correction(e)
    )
    return _Dossier(
        state=parts.state,
        parts=parts.parts,
        case=case,
        cores=cores,
        corrections=tuple(dict.fromkeys(corrections)),
        known=findings.known(listed, marks),
    )


def _cores(round_: settings.Settings, case: manifest.Manifest) -> tuple[_Core, ...]:
    """The core documents of the case with their text, in order of precedence. A text missing in
    the text cache is an `OSError`: left out, the document would be due again after every
    session."""
    lines = {line.rel_path: line for line in case.files}
    candidates = document_rule.core_documents(case.files, round_.value("read.core_documents"))
    cores = []
    for number, candidate in enumerate(candidates, start=1):
        entry = text_cache.require(
            round_.start.work_dir, candidate.checksum, name=candidate.rel_path
        )
        line = lines[candidate.rel_path]
        cores.append(
            _Core(
                number=number,
                checksum=candidate.checksum,
                rel_path=candidate.rel_path,
                date=candidate.date,
                text=_whole_text(
                    entry.text,
                    sender=entry.sender or line.sender,
                    subject=entry.subject or line.subject,
                ),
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
    """The prepared session: job, allowed parts, whether the header belongs to it, and today's
    content of both (name → value): for the update without foreign fields, except in parts noted
    for the refill; for the refill with them, and only if not all core documents fit into the
    extract or one of the base is gone. `state`: what a success enters in the state. `documents`:
    the core documents by their number in the job, `known`: the contradictions it names."""

    job: domain.AiJob
    allowed: tuple[str, ...]
    with_header: bool
    today: Mapping[str, Any]
    state: Mapping[str, Any]
    documents: Mapping[int, findings.Place]
    known: tuple[findings.Known, ...]


def _prepare(
    round_: settings.Settings,
    shape: page_shape.PageShape,
    item: task_list.Item,
    was_read: _Dossier,
) -> "_Prepare | str":
    """Create the copy and build the job with the extract; a reason (text) if the dossier is not
    suitable for it (that then counts as an error of the session)."""
    if was_read.state is None:
        return "Dossier state missing or invalid"
    if was_read.case is None:
        return "Case card missing"
    step = item.step
    allowed = _allowed(shape, item, was_read)
    header_valid = not shape.header_missing(was_read.parts.get(dossier_parts.HEADER))
    today: dict[str, Any] = {}
    if step is domain.AiStep.UPDATE:
        fields = _fields(shape)
        noted = dossier_refill.marked(was_read.state, shape)
        for name in (*allowed, *([dossier_parts.HEADER] if header_valid else [])):
            value = was_read.parts[name]
            today[name] = value if name in noted else _known(item.name, name, value, fields[name])
    base = set(was_read.state.get("base") or ())
    known = base if step is domain.AiStep.UPDATE else set()
    keywords = round_.value("features.facts.keywords")
    room = task_list.core_room(round_)
    documents = [
        _core_document(core, keywords, room, new=core.checksum not in known)
        for core in was_read.cores
    ]
    max_kb = round_.value("ai.core_document_max_kb")
    extract = ai_jobs.core_extract(documents, max_kb=max_kb)
    left_out = {
        core.checksum: document.name
        for core, document in zip(was_read.cores, documents, strict=True)
        if document.new and document.number not in extract.included
    }
    if left_out:
        names = ", ".join(left_out.values())
        _log.info("[AI] %s: not included (over %s KB): %s", item.name, max_kb, names)
    work_dir = round_.start.work_dir
    working_copy.create(work_dir, item.dossier_id)
    texts = {
        core.number: core.text
        for core, document in zip(was_read.cores, documents, strict=True)
        if not (document.complete and core.number in extract.included)
    }
    working_copy.texts_write(work_dir, item.dossier_id, texts)

    dossier = ai_jobs.Dossier(
        number=was_read.state.get("num") or was_read.case.header.folder_name,
        shape=shape,
        index_file=os.fspath(Path(item.dossier) / dossier_sheets.DOCUMENT_INDEX),
        core=extract,
        company=ai_jobs.Company(name=round_.value("company.name"), tag=round_.value("company.tag")),
        skill=round_.value(
            "ai.skill_refresh" if step is domain.AiStep.UPDATE else "ai.skill_initial_fill"
        ),
        corrections=was_read.corrections,
        hints=tuple(round_.value("features.facts.hint_dossier")),
        known=was_read.known,
    )
    with_header = True
    state = _incorporated(was_read, left_out)
    if step is domain.AiStep.INITIAL_FILL:
        text = ai_jobs.initial_fill(dossier)
    elif step is domain.AiStep.UPDATE:
        with_header = header_valid
        dossier = dataclasses.replace(dossier, shape=_only_allowed(shape, allowed))
        text = ai_jobs.update(
            dossier,
            parts={t: today[t] for t in allowed},
            header=today.get(dossier_parts.HEADER),
        )
    else:
        with_header = dossier_parts.HEADER in item.parts
        # Its parts lack what did not fit: the update brings it.
        state = {"base": sorted(base - left_out.keys())} if base & left_out.keys() else {}
        if left_out or base - {core.checksum for core in was_read.cores}:
            today = {
                name: was_read.parts[name]
                for name in allowed
                if page_shape.has_content(was_read.parts.get(name))
            }
        text = ai_jobs.refill(
            dossier,
            missing=[t for t in allowed if t != dossier_parts.HEADER],
            header_missing=with_header,
            today=today,
        )
    return _Prepare(
        job=domain.AiJob(task_type=str(step), text=text),
        allowed=tuple(t for t in allowed if t != dossier_parts.HEADER),
        with_header=with_header,
        today=today,
        state=state,
        documents={
            core.number: findings.Place(
                checksum=core.checksum,
                rel_path=core.rel_path,
                date=core.date.date().isoformat(),
            )
            for core in was_read.cores
        },
        known=was_read.known,
    )


def _incorporated(was_read: _Dossier, left_out: Collection[str] = ()) -> dict[str, Any]:
    """Base and day for the state: all core documents of the session but those left out."""
    return {
        "base": sorted(c.checksum for c in was_read.cores if c.checksum not in left_out),
        "incorporated_until": was_read.case.header.was_read.date().isoformat(),
    }


def _fields(shape: page_shape.PageShape) -> dict[str, Sequence[page_shape.Field]]:
    """The fields of every AI part and of the header."""
    return {
        **{s.part: s.fields for s in shape.snippet("ai")},
        dossier_parts.HEADER: shape.header_fields,
    }


def _known(dossier: str, name: str, value: Any, fields: Sequence[page_shape.Field]) -> Any:
    """The value without the fields the config no longer knows (with a line in the log)."""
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


def _whole_text(text: str, *, sender: str | None, subject: str | None) -> str:
    """The text of a core document, for a mail with sender and subject before it."""
    header = [
        f"{what}: {value.strip()}"
        for what, value in (("From", sender), ("Subject", subject))
        if value and value.strip()
    ]
    return "\n".join(header) + "\n\n" + text if header else text


def _core_document(
    core: _Core, keywords: Iterable[str], room: word_places.Room, *, new: bool
) -> ai_jobs.CoreDocument:
    """The core document for the extract. One that is not new is only named and needs no places."""
    text = core.text
    until, _ = word_places.number_at(text, document_rule.BEGINNING_CHAR)
    beginning = text[:until]
    places = word_places.find(
        text,
        keywords if new else (),
        room,
        from_=len(beginning),
        until=len(text),
        separator=1,  # the line break
    )
    return ai_jobs.CoreDocument(
        number=core.number,
        date=core.date.date().isoformat(),
        name=core.rel_path.rsplit("/", 1)[-1],
        rel_path=core.rel_path,
        beginning=beginning,
        places=tuple((place.word, text[place.from_ : place.until]) for place in places),
        length=len(text),
        new=new,
    )


# --- Check -------------------------------------------------------------------------------------


@_fixed
class _Adopt:
    """What goes into the dossier: parts by name, fields of the state, removed entries,
    contradictions."""

    parts: Mapping[str, Any]
    state: Mapping[str, Any]
    remove: str | None = None
    found: findings.Accepted = findings.Accepted()


def _check(
    shape: page_shape.PageShape, item: task_list.Item, prepare: _Prepare, answer: str
) -> _Adopt:
    """What of the answer goes into the dossier; `UnitError` with all reasons if it is unusable.
    What was unreadable appears in the log only as a number: it is content of documents."""
    update = item.step is domain.AiStep.UPDATE
    heads = ai_jobs.dossier_heads(shape, prepare.allowed, header=prepare.with_header, update=update)
    found = findings.Accepted()
    if item.step is domain.AiStep.REFILL:
        blocks = answer_lines.read_blocks(answer, heads)
    else:
        blocks, reported = answer_lines.read_beside(answer, heads, ai_jobs.finding_head())
        found = _found(item, prepare, reported)
    if blocks.unreadable:
        _log.warning(
            "[AI] %s: %s — %d unreadable line(s) or term(s) in the answer discarded.",
            item.name,
            item.step,
            blocks.unreadable,
        )
    if update:
        parts, remove = _changed(shape, prepare, blocks)
    else:
        parts = _delivered(item, [head.name for head in heads], blocks, prepare.today)
        remove = _replaced(item.name, shape, prepare.today, parts)
    reason = ("remove: " + "; ".join(remove))[:REASON_LENGTH] if remove else None
    return _Adopt(parts=parts, state=prepare.state, remove=reason, found=found)


def _found(
    item: task_list.Item, prepare: _Prepare, blocks: answer_lines.Blocks
) -> findings.Accepted:
    """The contradictions of the answer, as far as they can be read and have their evidence."""
    found = findings.accept(
        next(iter(blocks.of(ai_jobs.FINDINGS)), {}),
        prepare.documents,
        known=prepare.known,
        found_by=str(item.step),
        day=clock.now().date().isoformat(),
    )
    if discarded := blocks.unreadable + found.dropped:
        _log.warning(
            "[AI] %s: %s — %d line(s) of the findings unreadable or without evidence, discarded.",
            item.name,
            item.step,
            discarded,
        )
    return found


def _delivered(
    item: task_list.Item,
    names: Sequence[str],
    blocks: answer_lines.Blocks,
    today: Mapping[str, Any],
) -> dict[str, Any]:
    """Initial fill and refill: every part that came completely, without the one in which the
    answer broke off. A head without lines is an empty part. None at all is `UnitError`; what is
    missing the task list offers as a refill.

    A part in `today` was shown because the AI does not see everything it came from: if its block
    is damaged or empty, the old content stays."""
    parts: dict[str, Any] = {}
    reasons = dict.fromkeys(blocks.lost, "nothing readable")
    for block in blocks.blocks:
        if block.name == blocks.cut_off:
            continue
        if block.name in today and block.damaged:
            reasons[block.name] = "unreadable lines"
        elif block.name in today and not page_shape.has_content(block.data):
            reasons[block.name] = "empty"
        else:
            parts[block.name] = dict(block.data)
    missing = [name for name in names if name not in parts]
    if not parts:
        error = [f"{name}: {reasons.get(name, 'missing')}" for name in missing]
        if not blocks.end:
            error.append("no closing line: the answer broke off")
        raise domain.UnitError(" · ".join(error)[:REASON_LENGTH])
    if kept := [name for name in missing if name in today]:
        _log.warning(
            "[AI] %s: %s — not whole in the answer, the old content stays: %s",
            item.name,
            item.step,
            ", ".join(kept),
        )
    if left := [name for name in missing if name not in today]:
        _log.warning(
            "[AI] %s: %s — missing in the answer, left to the refill: %s",
            item.name,
            item.step,
            ", ".join(left),
        )
    return parts


def _replaced(
    dossier: str,
    shape: page_shape.PageShape,
    today: Mapping[str, Any],
    parts: Mapping[str, Any],
) -> list[str]:
    """Refill that was shown today's content: the list entries of it that the new parts no longer
    have, as the page shows them; fields the config no longer knows go into the log."""
    fields = _fields(shape)
    remove: list[str] = []
    for name in today:
        if name not in parts:
            continue
        known = _known(dossier, name, today[name], fields[name])
        old = answer_lines.page_form(
            fields[name],
            shape.value_lists,
            ai_jobs.fitting(known, fields[name], shape.value_lists),
        )
        remove += _entries(page_shape.dropped_entries(old, parts[name], fields[name]))
    return remove


def _entries(dropped: Iterable[tuple[page_shape.Field, Any]]) -> list[str]:
    """Removed list entries as the page shows them."""
    return [
        f"{field.caption or field.name}: {dossier_publish.entry_render(field, entry)}"
        for field, entry in dropped
    ]


def _changed(
    shape: page_shape.PageShape, prepare: _Prepare, blocks: answer_lines.Blocks
) -> tuple[dict[str, Any], list[str]]:
    """Update: the parts that change, and the removed list entries as the page shows them. An
    answer in which something may be missing outside of the blocks is `UnitError`. If it broke off
    in the contradictions, the parts before them are whole: the job asks for them as the last
    block. Without a part before them it cannot be told whether some were still to come."""
    error = [f"{name}: nothing readable" for name in blocks.lost]
    if blocks.misplaced:
        error.append("facts under an unusable head or outside of the blocks")
    if not blocks.end and not (blocks.cut_off == ai_jobs.FINDINGS and blocks.blocks):
        error.append("no closing line: the answer broke off")
    if error:
        raise domain.UnitError(" · ".join(error)[:REASON_LENGTH])
    fields = _fields(shape)
    parts: dict[str, Any] = {}
    remove: list[str] = []
    for block in blocks.blocks:
        value, dropped = _supplement(
            block, prepare.today[block.name], fields[block.name], shape.value_lists
        )
        if value is None:
            continue
        parts[block.name] = value
        remove += _entries(dropped)
    return parts, remove


def _supplement(
    block: answer_lines.Block,
    today: Mapping[str, Any],
    fields: Sequence[page_shape.Field],
    value_lists: Mapping[str, Sequence[str]],
) -> tuple[dict[str, Any] | None, Sequence[tuple[page_shape.Field, Any]]]:
    """The part after an update with its removed list entries; `None` if it stays as it is, also
    if nothing would be left of it.

    A field that is not named keeps its content, one named without a value is emptied. In a
    `damaged` block nobody knows what is missing: nothing is emptied, lists only grow, and a text
    that would change is `UnitError`: a paragraph of it may be what was lost. Compared is
    the form in which today's content comes back from lines (`page_form`); what is the same there,
    a field or a single entry, keeps today's value as it is."""
    old = answer_lines.page_form(fields, value_lists, today)
    new: dict[str, Any] = {}  # what changes, in the form of the answer; `None`: emptied
    value = dict(today)
    for field in fields:
        name = field.name
        if name not in block.data:
            named = name in block.named and not block.damaged
            if named and page_shape.has_content({name: today.get(name)}):
                new[name] = None
                value.pop(name)
            continue
        content = block.data[name]
        if content == old.get(name):
            continue
        if field.type == "text" and block.damaged:
            raise domain.UnitError(f"{block.name}: unreadable lines beside the changed {name}")
        if field.type not in page_shape.LIST_TYPE:
            new[name] = value[name] = content
        elif not block.damaged:
            new[name] = content
            value[name] = _as_today(field, value_lists, today.get(name) or (), content)
        elif more := [entry for entry in content if entry not in old.get(name, ())]:
            new[name] = [*old.get(name, ()), *more]
            value[name] = [*(today.get(name) or ()), *more]
    if not new or not page_shape.has_content(page_shape.only_known(value, fields)[0]):
        return None, ()
    return value, page_shape.dropped_entries(old, {**old, **new}, fields)


def _as_today(
    field: page_shape.Field,
    value_lists: Mapping[str, Sequence[str]],
    today: Sequence[Any],
    content: Sequence[Any],
) -> list[Any]:
    """The entries of the answer, each with today's value if that comes back from lines like it. A
    changed entry keeps the subfields the config does not know from the old one with the same first
    subfield."""
    left = [
        (answer_lines.page_form((field,), value_lists, {field.name: [entry]}), entry)
        for entry in today
    ]
    result = []
    for entry in content:
        form = {field.name: [entry]}
        at = next((n for n, (old, _) in enumerate(left) if old == form), None)
        result.append(_with_unknown(field, entry, left) if at is None else left.pop(at)[1])
    return result


def _with_unknown(field: page_shape.Field, entry: Any, left: Iterable[tuple[Any, Any]]) -> Any:
    """The entry with the unknown subfields of the old entry (`left`: form and value) that begins
    with the same subfield."""
    if field.type != "entries" or not field.subfields:
        return entry
    first = field.subfields[0].name
    known = {sub.name for sub in field.subfields}
    for form, old in left:
        same = [e.get(first) for e in form.get(field.name, ())] == [entry.get(first)]
        if entry.get(first) and same:
            return {**{key: value for key, value in old.items() if key not in known}, **entry}
    return entry


# --- Adopt -------------------------------------------------------------------------------------


def _adopt(
    round_: settings.Settings,
    item: task_list.Item,
    adopt: _Adopt,
    values: dossier_publish.Values,
) -> None:
    """Parts, "Nicht möglich" line removed, the state last — in one go, with the page."""

    def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change:
        state = dict(adopt.state)
        if item.step is not domain.AiStep.UPDATE:
            state |= dossier_refill.done(parts.state, adopt.parts)
        if "base" in state:
            state["still_not_incorporated"] = _still_not_incorporated(
                round_, item.dossier_id, state["base"]
            )
        return dossier_parts.Change(
            state=state,
            parts={**adopt.parts, **dossier_publish.findings_part(parts, adopt.found)},
            texts={dossier_parts.EDIT: None},
        )

    dossier_publish.change(item.dossier, calculate, dossier_id=item.dossier_id, values=values)


def _still_not_incorporated(
    round_: settings.Settings, dossier_id: str, base: Collection[str]
) -> str | None:
    """Day of the most recent core document of the manifest of now that is not in the base."""
    case = manifest.read(round_.start.work_dir, dossier_id)
    if case is None:
        return None
    return document_rule.newest_open(case.files, round_.value("read.core_documents"), base)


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
    adopt = _Adopt(parts={}, state=_incorporated(was_read))
    unit = domain.AttemptAi(step=item.step, inputs=item.inputs)
    with attempt.attempt(
        book, kind=domain.AttemptType.AI, dossier_id=item.dossier_id, run=run, unit=unit
    ):
        values = dossier_publish.values(round_)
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
    failure = tally.failures[-1]

    def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change:
        text = task_list.not_possible_line(parts.state, failure)
        return dossier_parts.Change(texts={dossier_parts.EDIT: text})

    values = dossier_publish.values(round_)
    dossier_publish.change(item.dossier, calculate, dossier_id=item.dossier_id, values=values)
    dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=values)
    _log.warning("[AI] %s: %s failed twice — given up.", item.name, item.step)
    return True


def line_align(
    round_: settings.Settings,
    book: ledger.Ledger,
    item: task_list.Item | task_list.DossierRef,
    *,
    switch: task_list.Switch,
    run: str | None = None,
) -> bool:
    """Writes the line "Nicht möglich: …" if a step of the dossier is given up and none of the lines
    that fit stands there; `True` if it was written. It never removes one: a succeeded session does
    that. If it cannot be said: `domain.Environment`, the file stays."""
    lines = task_list.not_possible_lines(round_, book, item.dossier_id, switch=switch, run=run)
    if not lines or dossier_parts.read(item.dossier).edit in lines:
        return False
    change = dossier_parts.Change(texts={dossier_parts.EDIT: lines[0]})
    values = dossier_publish.values(round_)
    dossier_publish.change(
        item.dossier, lambda _: change, dossier_id=item.dossier_id, values=values
    )
    dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=values)
    _log.warning("[AI] %s: a step failed twice — given up, line written.", item.name)
    return True
