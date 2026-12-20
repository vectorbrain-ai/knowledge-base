"""Parties: the AI assigns roles to the occurrences of a case, the program appends the new
parties to the list of the dossier and generates `_Parties.md` from it.

Sequence per item of the task list (step `parties`):

1. Building block `parties` off, or the manifest has no occurrence search (case not yet
   read): nothing, no attempt.
2. Without occurrence and without mail header nobody asks the AI: if the list is missing, an
   empty one is created; an existing one stays as it is. The base advances (a succeeded attempt).
3. Otherwise a session without tools via `ai_session` (type `parties`), the job with the
   company template, all occurrences and mail headers, the fields and the parties already
   known. The answer `{"parties": [...], "contradictions": [...]}` must deliver every entry as
   an object according to the fields (roles from the value list, no foreign field, not empty);
   a single wrong place, and nothing is written.
4. Adopt: new entries and new contradictions at the end of the list (existing ones never leave
   it), then `_Parties.md` (only with parties or contradictions), last the base
   (`parties_base`) and with it the page with the reference; then the web page. If the answer
   brings nothing new, an existing list stays byte-identical.

A list that is unreadable or broken is never overwritten: no AI, fault (environment). The
same for a read or write that fails at the file system. If the page fails, the list is already
there but the base is not: the next time the page is created. A line "Nicht möglich" does not
exist for the parties, and they trigger no circuit breaker 2.

`after_dossier_session` starts the parties right after a succeeded initial fill or update of
the same dossier, if they are due: in the same category, as an attempt of its own.
"""

import dataclasses
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import files, log
from vbkb.config import page_shape, registry, settings
from vbkb.render import ai_jobs, wording
from vbkb.storage import dossier_parts, dossier_sheets, ledger, manifest
from vbkb.tasks import ai_session, attempt, document_ai, dossier_publish, task_list

TASK_TYPE = str(domain.AiStep.PARTIES)
FEATURES = "parties"
TEMPLATE_KEY = "features.parties.template"
ITEMS = "parties"
CONTRADICTIONS = "contradictions"
REASON_LENGTH = 300
KB = 1024

DISABLED = "feature parties is off"
WITHOUT_SEARCH = "the case has no occurrence search yet"
WITHOUT_STATE = "dossier state missing or invalid"
WITHOUT_MANIFEST = "case manifest missing"
WITHOUT_TEMPLATE = f"no list template set ({TEMPLATE_KEY})"
BROKEN = "the parties list is broken — it will not be overwritten"
# The contradictions belong to the answer; `ai_jobs` does not name them.
CONTRADICTION_HINT = (
    "If occurrences contradict each other (for example two companies for a role that only one can "
    'have), give each contradiction as one sentence in the list "contradictions" next to '
    '"parties": {"parties": [...], "contradictions": ["<sentence>"]}.'
)

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)


def _field(name: str, kind: str, caption: str, instruction: str, value_list: str = ""):
    return page_shape.Field(
        name=name,
        type=kind,
        value_list=value_list,
        instruction=instruction,
        caption=caption,
        header=False,
        subfields=(),
    )


# Default of `features.parties.fields`: role and company, in the default
# language; in the run the value of the set language counts (`ai_round`).
_LANGUAGE = registry.ENTRIES["language"].default
FIELDS = tuple(
    _field(
        raw["name"],
        raw["type"],
        raw["caption"],
        raw["instruction"],
        value_list=raw.get("value_list", ""),
    )
    for raw in registry.default_value(
        "features.parties.fields", registry.ENTRIES["features.parties.fields"], _LANGUAGE
    )
)


@_fixed
class Values:
    """The values of the building block `parties`, passed by the caller: template of the list (path
    with `{tag}`; empty = none), fields (the role is the first field of the type `values`), the
    word for the case in the job (genitive), extra hints and the user profile for the search of
    the template (empty = that of the process)."""

    template: str = ""
    fields: tuple[page_shape.Field, ...] = FIELDS
    case: str = registry.ENTRIES["features.parties.case_genitive"].default
    hints: tuple[str, ...] = ()
    user_profile: Path | None = None


DEFAULT = Values()


@_fixed
class SessionEnd:
    """How the parties ended. `result` is empty if nothing ran (building block off, no occurrence
    search); `session` is empty if the AI was not asked."""

    result: domain.Result | None
    session: ai_session.Session | None = None
    reason: str | None = None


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
    """The parties for the item; any other step is `ValueError`. Program errors pass on; the
    dossier then stands as before."""
    if item.end is not None or item.step is not domain.AiStep.PARTIES:
        raise ValueError(f"not a parties step: {item.step!r}")
    if not round_.enabled(FEATURES):
        return SessionEnd(result=None, reason=DISABLED)
    state = dossier_parts.state_read(item.dossier)
    case = manifest.read(round_.start.work_dir, item.dossier_id)
    if case is not None and case.occurrences is None:
        return SessionEnd(result=None, reason=WITHOUT_SEARCH)
    if case is not None and not (case.occurrences.occurrences or case.occurrences.mail_header_data):
        return _without_occurrences(round_, book, item, state, case, run=run, values=values)
    shape = page_shape.shape(round_)
    size: list[int] = []
    was_read: dict[str, Any] = {}

    def job() -> domain.AiJob:
        if state is None:
            raise domain.UnitError(WITHOUT_STATE)
        if case is None:
            raise domain.UnitError(WITHOUT_MANIFEST)
        was_read["list"] = list_read(item.dossier)
        company = ai_jobs.Company(
            name=round_.value("company.name"), tag=round_.value("company.tag")
        )
        text = ai_jobs.parties(
            number=state.get("num") or case.header.folder_name,
            template=_template(round_, values, company),
            occurrences=case.occurrences.occurrences,
            mail_headers=case.occurrences.mail_header_data,
            fields=values.fields,
            value_lists=shape.value_lists,
            company=company,
            case=values.case,
            known=[_known(e, values.fields) for e in _entries(was_read["list"])],
            hints=(*values.hints, CONTRADICTION_HINT),
        )
        size.append(-(-len(text.encode("utf-8")) // KB))
        return domain.AiJob(task_type=TASK_TYPE, text=text)

    def evaluate(answer: str) -> None:
        new, contradictions = answer_check(answer, values.fields, shape.value_lists)
        imprint = manifest.occurrence_imprint(case)
        _adopt(round_, item, state, was_read["list"], new, contradictions, imprint, values)

    session = ai_session.execute(
        round_,
        book,
        connector,
        dossier_id=item.dossier_id,
        step=domain.AiStep.PARTIES,
        inputs=item.inputs,
        category=item.category,
        run=run,
        job=job,
        evaluate=evaluate,
        names=names,
    )
    if session.result is domain.Result.OK:
        return SessionEnd(result=session.result, session=session)
    _log.warning(
        "[AI] %s: parties %s (%s) — job %s KB.",
        item.name,
        session.result,
        session.reason,
        size[0] if size else "–",
    )
    return SessionEnd(result=session.result, session=session, reason=session.reason)


def after_dossier_session(
    round_: settings.Settings,
    book: ledger.Ledger,
    connector: domain.AiConnector | None,
    item: task_list.Item,
    result: domain.Result,
    *,
    switch: task_list.Switch,
    run: str,
    names: Callable[[str], str],
    values: Values = DEFAULT,
) -> SessionEnd | None:
    """Right after a succeeded initial fill or update the parties of the same dossier, if they are
    due: in the category of the item (also for a request), as an attempt of its own, without the
    request itself (whose end is reported by the item of the dossier session). Otherwise `None`."""
    text_session = (domain.AiStep.INITIAL_FILL, domain.AiStep.UPDATE)
    if result is not domain.Result.OK or item.step not in text_session:
        return None
    question = dataclasses.replace(item, step=domain.AiStep.PARTIES, request=None, last=False)
    sequence = task_list.still_open(round_, book, question, switch=switch, run=run)
    if sequence is None:
        return None
    return execute(round_, book, connector, sequence, run=run, names=names, values=values)


def _without_occurrences(
    round_: settings.Settings,
    book: ledger.Ledger,
    item: task_list.Item,
    state: Mapping[str, Any] | None,
    case: manifest.Manifest,
    *,
    run: str,
    values: Values,
) -> SessionEnd:
    """No occurrence, no mail header: without AI an empty list if none exists; the base
    advances (a succeeded attempt, so that the dossier is not due again). The page has the
    fields passed in (those of the set language), like a page after the AI."""
    unit = domain.AttemptAi(step=item.step, inputs=item.inputs)
    try:
        with attempt.attempt(
            book, kind=domain.AttemptType.AI, dossier_id=item.dossier_id, run=run, unit=unit
        ):
            if state is None:
                raise domain.UnitError(WITHOUT_STATE)
            items = list_read(item.dossier)
            imprint = manifest.occurrence_imprint(case)
            _adopt(round_, item, state, items, [], [], imprint, values)
    except (domain.Environment, domain.UnitError) as error:
        result = (
            domain.Result.ENVIRONMENT
            if isinstance(error, domain.Environment)
            else domain.Result.ERROR
        )
        _log.warning("[AI] %s: parties without occurrences %s (%s).", item.name, result, error)
        return SessionEnd(result=result, reason=str(error))
    _log.info("[AI] %s: no occurrences — parties done without AI.", item.name)
    return SessionEnd(result=domain.Result.OK)


# --- List --------------------------------------------------------------------------------------


def list_valid(value: Any) -> bool:
    """Whether a value is a list of parties: object with `parties` (list of objects)
    and optionally `contradictions` (list of texts)."""
    if not isinstance(value, Mapping):
        return False
    entries = value.get(ITEMS)
    if not isinstance(entries, list) or not all(isinstance(e, Mapping) for e in entries):
        return False
    contradictions = value.get(CONTRADICTIONS, [])
    return isinstance(contradictions, list) and all(isinstance(w, str) for w in contradictions)


def list_read(dossier: Path) -> dict[str, Any] | None:
    """The list of the dossier; `None` if there is none. If it is unreadable or broken (not
    JSON, wrong shape): `terms.Environment` — it is never overwritten."""
    location = dossier_parts.parts_folder(dossier) / f"{dossier_parts.PARTIES}.json"
    try:
        data = files.read_bytes(location)
    except OSError as error:
        raise domain.Environment(
            f"the parties list is not readable ({log.error_text(error)})"
        ) from None
    if data is None:
        return None
    try:
        value = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        value = None
    if not list_valid(value):
        raise domain.Environment(BROKEN)
    return value


def _entries(items: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    return list(items.get(ITEMS, [])) if items is not None else []


def _contradictions(items: Mapping[str, Any] | None) -> list[str]:
    return list(items.get(CONTRADICTIONS, [])) if items is not None else []


def _known(entry: Mapping[str, Any], fields: Sequence[page_shape.Field]) -> str:
    """A known party as one line for the job: the values of the fields."""
    parts = [_value_text(entry.get(field.name)) for field in fields]
    return " · ".join(t for t in parts if t)


# --- Answer ------------------------------------------------------------------------------------


def answer_check(
    answer: str, fields: Sequence[page_shape.Field], value_lists: Mapping[str, Sequence[str]]
) -> tuple[list[dict[str, Any]], list[str]]:
    """The new parties and the contradictions of an answer (BOM, whitespace and code fence are
    allowed); what is no good: `UnitError` with all reasons. Contradictions become single-line,
    empty ones drop out."""
    value = document_ai.json_from_answer((answer or "").strip().lstrip("﻿"))
    if not isinstance(value, Mapping):
        raise domain.UnitError("no usable answer: not an object")
    entries = value.get(ITEMS)
    if not isinstance(entries, list):
        raise domain.UnitError(f'no usable answer: "{ITEMS}" missing or not a list')
    error: list[str] = []
    new: list[dict[str, Any]] = []
    for number, entry in enumerate(entries):
        if not isinstance(entry, Mapping):
            error.append(f"entry {number}: not an object")
            continue
        notices = page_shape.value_check(entry, fields, value_lists)
        if notices:
            error.append(f"entry {number}: {'; '.join(notices)}")
        elif not page_shape.has_content(entry):
            error.append(f"entry {number}: without content")
        else:
            new.append(dict(entry))
    contradictions = value.get(CONTRADICTIONS, [])
    if not isinstance(contradictions, list) or not all(isinstance(w, str) for w in contradictions):
        error.append(f"{CONTRADICTIONS}: not a list of texts")
        contradictions = []
    if error:
        raise domain.UnitError(" · ".join(error)[:REASON_LENGTH])
    # stored as the AI writes it, only without line break; single-line only when shown
    return new, [" ".join(w.splitlines()).strip() for w in contradictions if w.strip()]


# --- Adopt -------------------------------------------------------------------------------------


def _adopt(
    round_: settings.Settings,
    item: task_list.Item,
    state: Mapping[str, Any],
    old: Mapping[str, Any] | None,
    new: Sequence[Mapping[str, Any]],
    contradictions: Sequence[str],
    imprint: str | None,
    values: Values,
) -> None:
    """List, page of the parties, base (with the page of the dossier), web page — in this
    order. An error at the file system is a fault."""
    entries = _entries(old)
    old_ones_contradictions = _contradictions(old)
    additionally = [e for e in _without_duplicates(new) if e not in entries]
    new_contradictions = [
        w for w in dict.fromkeys(contradictions) if w not in old_ones_contradictions
    ]
    items = {
        ITEMS: [*entries, *additionally],
        CONTRADICTIONS: [*old_ones_contradictions, *new_contradictions],
    }
    page = _page_value(round_)
    try:
        if old is None or additionally or new_contradictions:
            dossier_publish.change(
                item.dossier,
                lambda _: dossier_parts.Change(parts={dossier_parts.PARTIES: items}),
                dossier_id=item.dossier_id,
                values=page,
            )
        if items[ITEMS] or items[CONTRADICTIONS]:
            dossier_sheets.write(
                item.dossier, dossier_sheets.PARTIES, page_text(state, items, values.fields)
            )
        dossier_publish.change(
            item.dossier,
            lambda _: dossier_parts.Change(state={"parties_base": imprint}),
            dossier_id=item.dossier_id,
            values=page,
        )
        dossier_publish.web_page(item.dossier, dossier_id=item.dossier_id, values=page)
    except OSError as error:
        raise domain.Environment(f"Parties not written ({log.error_text(error)})") from None
    _log.info(
        "[AI] %s: parties — %d new, %d new contradictions.",
        item.name,
        len(additionally),
        len(new_contradictions),
    )


def _without_duplicates(entries: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    result: list[Mapping[str, Any]] = []
    for entry in entries:
        if entry not in result:
            result.append(entry)
    return result


def _page_value(round_: settings.Settings) -> dossier_publish.Values:
    lists = [round_.value("features.sidecar.file_name")] if round_.enabled("sidecar") else []
    return dossier_publish.values(round_, lists=lists)


# --- Page `_Parties.md` -------------------------------------------------------------------


def page_text(
    state: Mapping[str, Any], items: Mapping[str, Any], fields: Sequence[page_shape.Field]
) -> str:
    """The page of the parties: header with `num`, title, optionally the box "Widersprüche", then
    per role combination a heading (without role "Ohne Rolle") with its entries in the
    order of the list; the role appears only in the heading."""
    num = state.get("num")
    case = " ".join(t for t in (num, state.get("name")) if t)
    blocks = [
        "---\nnum: " + ("null" if num is None else json.dumps(num, ensure_ascii=False)) + "\n---",
        "# " + wording.text("parties.title", case=case),
    ]
    contradictions = _contradictions(items)
    if contradictions:
        lines = ["> [!warning] " + wording.text("parties.contradictions")]
        blocks.append("\n".join([*lines, *(f"> - {' '.join(w.split())}" for w in contradictions)]))
    blocks += dossier_publish.parties_blocks(
        _entries(items), fields, wording.text("parties.without_role")
    )
    return "\n\n".join(blocks) + "\n"


def _value_text(value: Any) -> str:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, list):
        return ", ".join(" ".join(w.split()) for w in value if isinstance(w, str) and w.strip())
    if value is None:
        return ""
    return json.dumps(value, ensure_ascii=False)


# --- Template ----------------------------------------------------------------------------------


def _template(round_: settings.Settings, values: Values, company: ai_jobs.Company) -> str:
    """The text of the template of the list, searched in a fixed order; without a template
    `UnitError`."""
    if not values.template.strip():
        raise domain.UnitError(WITHOUT_TEMPLATE)
    rel_paths = ai_jobs.template_rel_paths(
        values.template,
        company,
        work_dir=round_.start.work_dir,
        user_profile=values.user_profile or Path.home(),
    )
    for rel_path in rel_paths:
        text = files.read_human_text(Path(rel_path))
        if text is not None:
            return text
    search = ", ".join(str(w) for w in rel_paths)
    raise domain.UnitError(f"List template missing: {search} ({TEMPLATE_KEY})")
