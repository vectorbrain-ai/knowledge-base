"""Parties: the AI assigns roles to the occurrences of a case, the program appends the new
parties to the list of the dossier and generates `_Parties.md` from it.

Sequence per item of the task list (step `parties`):

1. Building block `parties` off, or the manifest has no occurrence search (case not yet
   read): nothing, no attempt.
2. Without occurrence and without mail header nobody asks the AI: if the list is missing, an
   empty one is created; an existing one stays as it is. The base advances (a succeeded attempt).
3. Otherwise a session without tools via `ai_session` (type `parties`), the job with the
   company template, all occurrences and mail headers, the fields, the parties and the
   contradictions already known. The answer comes in lines (`rules.answer_lines`), a block per
   party and one for the contradictions, whose document numbers are those of the occurrences;
   only the closing line means nothing new. An unreadable line or a role that is not in the
   value list drops out alone and is only counted in the log. If the answer breaks off, if
   nothing of the parties is readable although something was there, if several parties stand in
   one block, or if contradictions are unreadable, nothing is written and the base stays, so
   that the dossier is due again.
4. Adopt: new entries at the end of the list (existing ones never leave it) and the
   contradictions into their list as it lies on disk, then `_Parties.md` (only with parties),
   last the base (`parties_base`) and with it the page with the reference; then the web page.
   If the answer brings nothing new, an existing list stays byte-identical.

A list that is unreadable or broken is never overwritten: no AI, fault (environment). The
same for a read or write that fails at the file system. If the page fails, the list is already
there but the base is not: the next time the page is created. A line "Nicht möglich" does not
exist for the parties, and they trigger no circuit breaker 2.

`after_dossier_session` starts the parties right after a succeeded initial fill or update of
the same dossier, if they are due: in the same category, as an attempt of its own.
"""

import dataclasses
import json
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import files, log
from vbkb.config import page_shape, registry, settings
from vbkb.render import ai_jobs, wording
from vbkb.rules import answer_lines, findings
from vbkb.storage import dossier_parts, dossier_sheets, human_task, ledger, manifest
from vbkb.tasks import ai_session, attempt, dossier_publish, task_list

TASK_TYPE = str(domain.AiStep.PARTIES)
FEATURES = "parties"
TEMPLATE_KEY = "features.parties.template"
ITEMS = "parties"
REASON_LENGTH = 300
KB = 1024

DISABLED = "feature parties is off"
WITHOUT_SEARCH = "the case has no occurrence search yet"
WITHOUT_STATE = "dossier state missing or invalid"
WITHOUT_MANIFEST = "case manifest missing"
WITHOUT_TEMPLATE = f"no list template set ({TEMPLATE_KEY})"
BROKEN = "the parties list is broken — it will not be overwritten"
# An unreadable line that begins like this was a contradiction or the head of their block.
_FINDING_LOST = re.compile(
    rf"\W*(?:{findings.UNCLEAR}\W*:|(?:{findings.CONTRADICTION}|finding)s?\b)", re.I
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
            known_findings=_known_findings(item.dossier),
            hints=values.hints,
        )
        size.append(-(-len(text.encode("utf-8")) // KB))
        return domain.AiJob(task_type=TASK_TYPE, text=text)

    def evaluate(answer: str) -> None:
        new, reported = answer_check(answer, values.fields, shape.value_lists, what=item.name)
        found = dossier_publish.findings_accept(
            reported, _documents(case), found_by=TASK_TYPE, what=item.name
        )
        imprint = manifest.occurrence_imprint(case)
        _adopt(round_, item, state, was_read["list"], new, found, imprint, values)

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
            _adopt(round_, item, state, items, [], findings.Accepted(), imprint, values)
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
    """Whether a value is a list of parties: object with `parties` (list of objects)."""
    entries = value.get(ITEMS) if isinstance(value, Mapping) else None
    return isinstance(entries, list) and all(isinstance(e, Mapping) for e in entries)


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


def _known(entry: Mapping[str, Any], fields: Sequence[page_shape.Field]) -> str:
    """A known party as one line for the job: the values of the fields."""
    parts = [_value_text(entry.get(field.name)) for field in fields]
    return " · ".join(t for t in parts if t)


# --- Contradictions ----------------------------------------------------------------------------


def _known_findings(dossier: Path) -> tuple[findings.Known, ...]:
    try:
        today = dossier_parts.read(dossier, [dossier_parts.FINDINGS])
        notes = human_task.note_read(dossier, dossier_publish.notes_blocks())
    except OSError as error:
        raise domain.Environment(f"findings not readable ({log.error_text(error)})") from None
    return dossier_publish.findings_known(today, notes)


def _documents(case: manifest.Manifest) -> dict[int, findings.Place]:
    """The document of each occurrence under its number in the job. An occurrence in several
    documents stands for the one the job names first, with the date of that one: the date of the
    occurrence is that of the newest."""
    entries = {file.rel_path: file for file in case.files}
    places = ai_jobs.occurrence_sort(case.occurrences.occurrences)
    return {
        number: dossier_publish.finding_place(place.rel_path, entries.get(place.rel_path))
        for number, place in enumerate(places, start=1)
    }


# --- Answer ------------------------------------------------------------------------------------


def answer_check(
    answer: str,
    fields: Sequence[page_shape.Field],
    value_lists: Mapping[str, Sequence[str]],
    *,
    what: str,
) -> tuple[list[dict[str, Any]], dict[str, list[Any]]]:
    """The new parties of an answer and the lines on contradictions per kind; `what` names it in the
    log. Only the closing line is an answer without anything new. `UnitError` with all reasons: no
    closing line, something unreadable and not a single party, unreadable contradictions. Any other
    unreadable line drops out alone, a block without content is skipped. Several parties in one
    block (`answer_lines.Blocks.mixed`) are an error even next to readable ones: the base would
    advance without them."""
    # The job shows one block of contradictions; one block each must not lose any either.
    heads = [
        dataclasses.replace(head, repeat=True)
        for head in ai_jobs.parties_heads(fields, value_lists)
    ]
    blocks = answer_lines.read_blocks(answer, heads)
    if blocks.unreadable:
        _log.warning(
            "[AI] %s: %d unreadable line(s) or term(s) in the answer discarded.",
            what,
            blocks.unreadable,
        )
    new = [dict(data) for data in blocks.of(ai_jobs.PARTY) if data]
    error: list[str] = []
    if ai_jobs.PARTY in blocks.mixed:
        error.append(f"{ai_jobs.PARTY}: several in one block, a head is missing")
    elif blocks.unreadable and not new:
        error.append(f"{ai_jobs.PARTY}: nothing readable")
    if ai_jobs.FINDINGS in blocks.lost or any(map(_FINDING_LOST.match, blocks.dropped)):
        error.append(f"{ai_jobs.FINDINGS}: not readable")
    if not blocks.end:
        error.append("no closing line: the answer broke off")
    if error:
        raise domain.UnitError(" · ".join(error)[:REASON_LENGTH])
    reported: dict[str, list[Any]] = {}
    for data in blocks.of(ai_jobs.FINDINGS):
        for kind, lines in data.items():
            reported.setdefault(kind, []).extend(lines)
    return new, reported


# --- Adopt -------------------------------------------------------------------------------------


def _adopt(
    round_: settings.Settings,
    item: task_list.Item,
    state: Mapping[str, Any],
    old: Mapping[str, Any] | None,
    new: Sequence[Mapping[str, Any]],
    found: findings.Accepted,
    imprint: str | None,
    values: Values,
) -> None:
    """Both lists, page of the parties, base (with the page of the dossier), web page — in this
    order. An error at the file system is a fault."""
    entries = _entries(old)
    known = [_without_empty(e) for e in entries]
    additionally = [e for e in _without_duplicates(new) if _without_empty(e) not in known]
    items = {ITEMS: [*entries, *additionally]}
    own = {dossier_parts.PARTIES: items} if old is None or additionally else {}
    page = dossier_publish.values(round_)
    try:
        if own or found.new:
            dossier_publish.change(
                item.dossier,
                lambda today: dossier_parts.Change(
                    parts={**own, **dossier_publish.findings_part(today, found)}
                ),
                dossier_id=item.dossier_id,
                values=page,
            )
        if items[ITEMS]:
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
        "[AI] %s: parties — %d new, %d finding(s) reported.",
        item.name,
        len(additionally),
        len(found.new),
    )


def _without_duplicates(entries: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    result: list[Mapping[str, Any]] = []
    for entry in entries:
        if entry not in result:
            result.append(entry)
    return result


def _without_empty(value: Any) -> Any:
    """A value for comparing, without empty fields: lists from the time of the JSON answers may
    hold some, an answer in lines never does."""
    empty = (None, "", [], {})
    if isinstance(value, Mapping):
        items = {key: _without_empty(content) for key, content in value.items()}
        return {key: content for key, content in items.items() if content not in empty}
    if isinstance(value, list):
        return [content for content in map(_without_empty, value) if content not in empty]
    return value


# --- Page `_Parties.md` -------------------------------------------------------------------


def page_text(
    state: Mapping[str, Any], items: Mapping[str, Any], fields: Sequence[page_shape.Field]
) -> str:
    """The page of the parties: header with `num`, title, then per role combination a heading
    (without role "Ohne Rolle") with its entries in the order of the list; the role appears only
    in the heading."""
    num = state.get("num")
    case = " ".join(t for t in (num, state.get("name")) if t)
    blocks = [
        "---\nnum: " + ("null" if num is None else json.dumps(num, ensure_ascii=False)) + "\n---",
        "# " + wording.text("parties.title", case=case),
    ]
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
