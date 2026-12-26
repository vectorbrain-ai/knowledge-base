"""Key facts: the sections of the dossier with source "facts" from the list of facts of all
documents and notes of a case, with the boxes.

Sequence per item of the task list:

1. Read state, manifest, notes and the stored facts of this case; build the facts list from them
   like the task list (documents with text, one per content, without series members; notes).
2. If a correction that was read brings no fact (`only_advance`), no AI runs: only the read
   position of the corrections (`change_until`) advances.
3. Otherwise a session without tools via `ai_session` (type `key_facts`). The answer comes in
   lines (`rules.answer_lines`), a block per key facts part and one for the uncertain points; an
   unreadable line drops out alone and is only counted in the log. If a part is missing or has
   nothing readable, or if the answer breaks off, nothing is adopted: the parts and the
   fingerprint stay, so that the dossier is due again.
4. Adopt via `dossier_publish` under the dossier lock: all key facts parts and in the state
   fingerprint of the facts list, `facts_missing` (required facts of the case type),
   `uncertain` (at most five single-line points), `facts_from_notes` (adopted corrections from
   the open block of the notes and all revocations), `facts_not_adopt` and the read
   position of the corrections; then the web page.

The read position advances only over corrections that were read (also adopted ones), never past
the first unread one. If the step fails for the second time, the line "Nicht möglich: …" stands
in the dossier; if it succeeds, also without AI, the line goes. If it was that of another given-up
step, the caller has it written again (`SessionEnd.line_removed`, `dossier_session.line_align`).
"""

import dataclasses
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import Any

from vbkb import domain
from vbkb.base import log
from vbkb.config import page_shape, registry, settings
from vbkb.render import ai_jobs, wording
from vbkb.rules import answer_lines, document_rule, facts_list
from vbkb.storage import ai_cache, dossier_parts, human_task, ledger, manifest, text_cache
from vbkb.tasks import ai_session, attempt, dossier_publish, dossier_refill, task_list

TASK_TYPE = str(domain.AiStep.KEY_FACTS)
UNCERTAIN_AT_MOST = 5
REASON_LENGTH = 300
WITHOUT_STATE = "dossier state missing or invalid"
WITHOUT_MANIFEST = "case manifest missing"
WITHOUT_PARTS = 'the config has no section with source "facts"'

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


@_fixed
class Values:
    """The values of the building block `facts`, passed by the caller: rules of the facts list (the
    same as for the task list), word for the case in the job and extra hints."""

    rules: facts_list.Rules = facts_list.Rules()
    case: str = registry.ENTRIES["features.facts.case"].default
    hints: tuple[str, ...] = ()


DEFAULT = Values()


@_fixed
class SessionEnd:
    """How the key facts ended; `session` is empty if no AI ran (only the read position
    advanced); `abandon`: failed for the second time, the line "Nicht möglich" stands;
    `line_removed`: succeeded, and such a line was removed."""

    result: domain.Result
    session: ai_session.Session | None = None
    reason: str | None = None
    abandon: bool = False
    line_removed: bool = False


@_fixed
class _WasRead:
    state: dict[str, Any] | None
    case: manifest.Manifest | None
    notes: tuple[human_task.Entry, ...]
    facts: Mapping[str, ai_cache.Facts]


# --- Sequence ----------------------------------------------------------------------------------


def execute(
    round_: settings.Settings,
    book: ledger.Ledger,
    connector: domain.AiConnector | None,
    item: task_list.Item,
    *,
    run: str,
    names: Callable[[str], str],
    values: Values = DEFAULT,
) -> SessionEnd:
    """The key facts for the item; any other step is `ValueError`. Program errors
    pass on; the dossier then stands as before."""
    if item.end is not None or item.step is not domain.AiStep.KEY_FACTS:
        raise ValueError(f"not a key facts step: {item.step!r}")
    shape = page_shape.shape(round_)
    was_read = _read(round_, book, item)
    if item.only_advance and was_read.state is not None:
        return _advance(round_, book, item, was_read, run=run)
    items = facts_list_of_dossier(was_read.case, was_read.notes, was_read.facts, round_, values)
    line_removed = False

    def job() -> domain.AiJob:
        if was_read.state is None:
            raise domain.UnitError(WITHOUT_STATE)
        if was_read.case is None:
            raise domain.UnitError(WITHOUT_MANIFEST)
        if not shape.snippet("facts"):
            raise domain.UnitError(WITHOUT_PARTS)
        text = ai_jobs.key_facts(
            folder_name=was_read.case.header.folder_name,
            shape=shape,
            items=items,
            company=ai_jobs.Company(
                name=round_.value("company.name"), tag=round_.value("company.tag")
            ),
            case=values.case,
            hints=values.hints,
        )
        return domain.AiJob(task_type=TASK_TYPE, text=text)

    def evaluate(answer: str) -> None:
        parts, uncertain = answer_check(shape, answer, what=item.name)
        state = _box(round_, was_read, items, parts, values)
        state["facts_uncertain"] = uncertain
        page = _page_value(round_)

        def calculate(today: dossier_parts.Parts) -> dossier_parts.Change:
            nonlocal line_removed
            line_removed = today.edit is not None
            return dossier_parts.Change(
                state={**state, **dossier_refill.done(today.state, parts)},
                parts=parts,
                texts={dossier_parts.EDIT: None},
            )

        dossier_publish.change(item.dossier, calculate, dossier_id=item.dossier_id, values=page)
        dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=page)

    session = ai_session.execute(
        round_,
        book,
        connector,
        dossier_id=item.dossier_id,
        step=domain.AiStep.KEY_FACTS,
        inputs=item.inputs,
        category=item.category,
        run=run,
        job=job,
        evaluate=evaluate,
        names=names,
    )
    if session.result is domain.Result.OK:
        return SessionEnd(result=session.result, session=session, line_removed=line_removed)
    _log.warning("[AI] %s: key facts failed (%s).", item.name, session.reason)
    abandon = False
    if session.result in (domain.Result.ERROR, domain.Result.TIMEOUT):
        abandon = _abandon(round_, book, item, run=run)
    return SessionEnd(
        result=session.result, session=session, reason=session.reason, abandon=abandon
    )


def _read(round_: settings.Settings, book: ledger.Ledger, item: task_list.Item) -> _WasRead:
    """What the step needs, the facts only for the documents and notes of the own case."""
    state = dossier_parts.state_read(item.dossier)
    case = manifest.read(round_.start.work_dir, item.dossier_id)
    notes = human_task.note_read(item.dossier, task_list.notes_blocks())
    own = {note.checksum for note in notes}
    if case is not None:
        own.update(line.checksum for line in case.files)
    return _WasRead(state=state, case=case, notes=notes, facts=ai_cache.facts_load(book, own))


# --- Facts list --------------------------------------------------------------------------------


def facts_list_of_dossier(
    case: manifest.Manifest | None,
    notes: Sequence[human_task.Entry],
    facts: Mapping[str, ai_cache.Facts],
    round_: settings.Settings,
    values: Values = DEFAULT,
) -> facts_list.FactsList:
    """The list of facts of a case, as the task list computes it for the due date:
    documents of the manifest with read beginning (counted, without series members, the first per
    content) and note entries, each with stored facts."""
    sources: list[facts_list.Source] = []
    if case is not None:
        seen: set[str] = set()
        for line in document_rule.tally(case.files):
            total = line.checksum
            if line.series is not None or total in seen:
                continue
            seen.add(total)
            if total not in facts or not _has_beginning(round_, total):
                continue
            sources.append(
                facts_list.Source(checksum=total, rel_path=line.rel_path, facts=facts[total].facts)
            )
    headers = {e.checksum: e for e in notes}
    for note in human_task.as_documents(notes):
        if note.checksum not in facts:
            continue
        entry = headers[note.checksum]
        sources.append(
            facts_list.Source(
                checksum=note.checksum,
                rel_path=note.rel_path,
                facts=facts[note.checksum].facts,
                note=facts_list.NoteHeader(author=entry.author, time=entry.time, date=entry.date),
            )
        )
    return facts_list.compose(sources, values.rules)


def _has_beginning(round_: settings.Settings, total: str) -> bool:
    entry = text_cache.read(round_.start.work_dir, text_cache.BEGINNING, total)
    return entry is not None and document_rule.has_text(entry.text)


# --- Read position of the corrections ----------------------------------------------------------


def change_until(
    notes: Iterable[human_task.Entry], was_read: Iterable[str], so_far: str | None
) -> str | None:
    """The read position of the corrections (`YYYY-MM-DDTHH:MM`): the time of the most recent
    correction up to which all are read (also adopted ones), never past the first unread one and
    never back."""
    was_read = set(was_read)
    corrections = sorted(
        (e for e in notes if e.type == human_task.CHANGE and e.time is not None),
        key=lambda e: e.time,
    )
    state = datetime.fromisoformat(so_far) if so_far else None
    for correction in corrections:
        if state is not None and correction.time <= state:
            continue
        if correction.checksum not in was_read:
            break
        state = correction.time
    return f"{state:%Y-%m-%dT%H:%M}" if state is not None else None


def _advance(
    round_: settings.Settings,
    book: ledger.Ledger,
    item: task_list.Item,
    was_read: _WasRead,
    *,
    run: str,
) -> SessionEnd:
    """A read correction without a fact: without AI only the read position advances (as a succeeded
    attempt, so that the dossier is not due again)."""
    until = change_until(was_read.notes, was_read.facts, was_read.state.get("change_until"))
    unit = domain.AttemptAi(step=item.step, inputs=item.inputs)
    line_removed = False

    def calculate(today: dossier_parts.Parts) -> dossier_parts.Change:
        nonlocal line_removed
        line_removed = today.edit is not None
        return dossier_parts.Change(state={"change_until": until}, texts={dossier_parts.EDIT: None})

    with attempt.attempt(
        book, kind=domain.AttemptType.AI, dossier_id=item.dossier_id, run=run, unit=unit
    ):
        page = _page_value(round_)
        dossier_publish.change(item.dossier, calculate, dossier_id=item.dossier_id, values=page)
        dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=page)
    _log.info("[AI] %s: correction without facts — read state %s, no AI.", item.name, until)
    return SessionEnd(result=domain.Result.OK, line_removed=line_removed)


# --- Answer ------------------------------------------------------------------------------------


def answer_check(
    shape: page_shape.PageShape, answer: str, *, what: str
) -> tuple[dict[str, Any], list[str]]:
    """The parts and the uncertain points of an answer; `what` names it in the log. An incomplete
    answer is `UnitError` with all reasons: a part without its head, a part with lines of which
    none is readable, no closing line. A head without lines is an empty part. The block of the
    uncertain points may be missing but not be unreadable; the points become single-line, at most
    `UNCERTAIN_AT_MOST`."""
    blocks = answer_lines.read_blocks(answer, ai_jobs.key_facts_heads(shape))
    if blocks.unreadable:
        _log.warning(
            "[AI] %s: %d unreadable line(s) or term(s) in the answer discarded.",
            what,
            blocks.unreadable,
        )
    names = [snippet.part for snippet in shape.snippet("facts")]
    error = [
        f"{name}: {'nothing readable' if name in blocks.lost else 'missing'}"
        for name in names
        if name in blocks.missing
    ]
    if ai_jobs.UNCERTAIN in blocks.lost:
        error.append(f"{ai_jobs.UNCERTAIN}: nothing readable")
    if not blocks.end:
        error.append("no closing line: the answer broke off")
    if error:
        raise domain.UnitError(" · ".join(error)[:REASON_LENGTH])
    parts = {name: dict(blocks.of(name)[0]) for name in names}
    points = [p for data in blocks.of(ai_jobs.UNCERTAIN) for p in data.get(ai_jobs.POINT.name, ())]
    return parts, [" ".join(p.split()) for p in points][:UNCERTAIN_AT_MOST]


# --- Boxes -------------------------------------------------------------------------------------


def _box(
    round_: settings.Settings,
    was_read: _WasRead,
    items: facts_list.FactsList,
    parts: Mapping[str, Any],
    values: Values,
) -> dict[str, Any]:
    """The fields of the state that the key facts write (without "unsicher")."""
    texts = [json.dumps(part, ensure_ascii=False) for part in parts.values()]
    required = facts_list.required_facts_of_type(
        round_.value("dossier.required_facts"), was_read.state.get("type") or ""
    )
    missing = facts_list.not_adopt(items, texts, values.rules)
    return {
        "facts_fingerprint": items.fingerprint,
        "facts_missing": list(items.missing(required)),
        "facts_from_notes": from_notes(was_read.notes, was_read.facts, items, texts, values),
        "facts_not_adopt": [
            *missing.company,
            *(f"{kind} {_date_text(value)}" for kind, value in missing.appointments),
            *missing.amounts,
        ],
        "change_until": change_until(
            was_read.notes, was_read.facts, was_read.state.get("change_until")
        ),
    }


def from_notes(
    notes: Sequence[human_task.Entry],
    facts: Mapping[str, ai_cache.Facts],
    items: facts_list.FactsList,
    texts: Sequence[str],
    values: Values = DEFAULT,
) -> list[str]:
    """The box "taken from the notes" (`case_page.box.from_notes`): per correction from the open
    block of the notes the facts that stand in the parts, then every revocation (from all notes),
    with who and time; daily notes bring only their revocations."""
    lines: list[str] = []
    seen: set[str] = set()
    for note in notes:
        if note.type != human_task.CHANGE or note.checksum in seen:
            continue
        seen.add(note.checksum)
        save = facts.get(note.checksum)
        if save is None:
            continue
        header = facts_list.NoteHeader(author=note.author, time=note.time, date=note.date)
        own = facts_list.compose(
            [facts_list.Source(checksum=note.checksum, rel_path="", facts=save.facts, note=header)],
            values.rules,
        )
        for entry in own.entries:
            if _in_parts(own, entry, texts, values):
                lines.append(
                    wording.text("key_facts.adopt", thing=_thing(entry), source=_source(header))
                )
    for revoke in items.revokes:
        header = facts_list.NoteHeader(author=revoke.author, time=revoke.time, date=revoke.date)
        thing = " ".join(t for t in (revoke.type, _date_text(revoke.value)) if t)
        lines.append(wording.text("key_facts.widerrufen", thing=thing, source=_source(header)))
    return list(dict.fromkeys(lines))


def _in_parts(
    items: facts_list.FactsList,
    entry: facts_list.Entry,
    texts: Sequence[str],
    values: Values,
) -> bool:
    if entry.group in ("appointment", "party", "amount"):
        single = dataclasses.replace(items, entries=(entry,))
        return not facts_list.not_adopt(single, texts, values.rules)
    value = facts_list.normal(_thing(entry))
    return bool(value) and value in facts_list.normal(" ".join(texts))


def _thing(entry: facts_list.Entry) -> str:
    content = entry.content
    if entry.group == "appointment":
        parts = (content.get("type"), _date_text(content.get("from") or content.get("until")))
    elif entry.group == "party":
        parts = (content.get("role"), content.get("name"))
    elif entry.group == "location":
        parts = (content.get("street"), content.get("postal_code"), content.get("location"))
    elif entry.group == "performance":
        parts = (content.get("performance"),)
    else:
        parts = (content.get("type"), content.get("value"))
    return " ".join(str(t) for t in parts if t)


def _source(header: facts_list.NoteHeader) -> str:
    if header.author and header.time is not None:
        return wording.text(
            "key_facts.source_change", who=header.author, time=wording.date_time(header.time)
        )
    if header.date is not None:
        return wording.text("key_facts.source_day_note", date=wording.date_text(header.date))
    return wording.text("key_facts.source_note")


def _date_text(value: Any) -> str:
    text = str(value or "")
    try:
        return wording.date_text(date.fromisoformat(text)) if len(text) == 10 else text
    except ValueError:
        return text


# --- Page and task -----------------------------------------------------------------------------


def _page_value(round_: settings.Settings) -> dossier_publish.Values:
    lists = [round_.value("features.sidecar.file_name")] if round_.enabled("sidecar") else []
    return dossier_publish.values(round_, lists=lists)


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
    if not tally.abandon or dossier_parts.state_read(item.dossier) is None:
        return False
    failure = tally.failures[-1]

    def calculate(parts: dossier_parts.Parts) -> dossier_parts.Change:
        text = task_list.not_possible_line(parts.state, failure)
        return dossier_parts.Change(texts={dossier_parts.EDIT: text})

    page = _page_value(round_)
    dossier_publish.change(item.dossier, calculate, dossier_id=item.dossier_id, values=page)
    dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=page)
    _log.warning("[AI] %s: key facts failed twice — given up.", item.name)
    return True
