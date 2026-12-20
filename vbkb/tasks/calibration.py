"""Calibration: an AI looks at the sorting result of a case and proposes terms that are missing
from the term lists of the config.

Started by hand, for a case that has been read (its manifest); category "maintenance", so that
it also works when the legacy stock rests. The job (`ai_jobs.calibration`) carries series,
rejected candidates, folder terms, thresholds and the lists with examples
(`ai.calibration.example.<list>`, empty = the first three), never the file list. The answer
has the form `{"<list>": ["<term>", …]}`.

Every proposal is checked: only the lists in `LISTS` (the other term lists are supplemented
only by a person), only text with at least `MINIMUM` characters; whatever is already in the
effective list (case-insensitive) is a duplicate. Nothing is entered here: `supplement`
delivers the new values of `supplement.read.<list>` (earlier supplement plus the new terms),
which `config.write` writes with backup and change log (trigger).
"""

import dataclasses
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from vbkb import domain
from vbkb.base import checksum, log
from vbkb.config import registry, settings
from vbkb.render import ai_jobs, wording
from vbkb.rules import series_rule
from vbkb.storage import ledger, manifest
from vbkb.tasks import ai_session, document_ai

TASK_TYPE = str(domain.AiStep.CALIBRATION)
MINIMUM = 3
STEM_FOLDER = "."
EXAMPLE = "ai.calibration.example."
SUPPLEMENT = "supplement.read."
READ = "read."
THRESHOLDS = ("threshold_series", "threshold_series_folder", "series_similar")
# Term lists that only a person supplements (`vbkb set`), never the calibration.
ONLY_FROM_HAND = frozenset({"own_tasks_extensions", "mail_extensions", "ignore_file_names"})
LISTS = tuple(
    name.removeprefix(EXAMPLE)
    for name in registry.ENTRIES
    if name.startswith(EXAMPLE) and name.removeprefix(EXAMPLE) not in ONLY_FROM_HAND
)

_log = log.logger(__name__)


@dataclasses.dataclass(frozen=True)
class Proposal:
    """A term for a list."""

    items: str
    term: str


@dataclasses.dataclass(frozen=True)
class Reject:
    """A proposal that is no good, with reason (wording)."""

    items: str
    term: Any
    reason: str


@dataclasses.dataclass(frozen=True, kw_only=True)
class Result:
    """Outcome of a calibration. `result` is empty if no AI ran (case without manifest);
    `stop`: the AI is currently not usable (such as a limit), the round stops."""

    result: domain.Result | None
    error: str | None = None
    stop: bool = False
    valid: tuple[Proposal, ...] = ()
    duplicates: tuple[Proposal, ...] = ()
    reject: tuple[Reject, ...] = ()
    trigger: str = ""


@dataclasses.dataclass(frozen=True, kw_only=True)
class _Check:
    valid: tuple[Proposal, ...]
    duplicates: tuple[Proposal, ...]
    reject: tuple[Reject, ...]


def execute(
    round_: settings.Settings,
    book: ledger.Ledger,
    connector: domain.AiConnector | None,
    *,
    dossier_id: str,
    run: str,
    names: Callable[[str], str],
) -> Result:
    """Calibration on the case of the dossier ID; without a manifest it does not ask the AI."""
    case = manifest.read(round_.start.work_dir, dossier_id)
    if case is None:
        return Result(result=None, error=wording.text("calibration.without_manifest"))
    lists = {name: tuple(round_.value(READ + name)) for name in LISTS}
    text = ai_jobs.calibration(
        folder_name=case.header.folder_name,
        series_list=[_series(s.rel_path, s.count, s.pattern, s.similar) for s in case.series_list],
        reject=[
            _series(a.rel_path, _count(case, a), a.pattern, a.similar) for a in case.series_reject
        ],
        folder_term=_folder_term(case),
        lists=lists,
        own_example={name: tuple(round_.value(EXAMPLE + name)) for name in LISTS},
        thresholds={name: round_.value(READ + name) for name in THRESHOLDS},
        company=ai_jobs.Company(name=round_.value("company.name"), tag=round_.value("company.tag")),
    )
    trigger = wording.text("calibration.trigger", case=case.header.folder_name)
    session = ai_session.execute(
        round_,
        book,
        connector,
        dossier_id=dossier_id,
        step=domain.AiStep.CALIBRATION,
        inputs=checksum.from_bytes(text.encode("utf-8")),
        category=domain.AiCategory.MAINTENANCE,
        run=run,
        job=lambda: domain.AiJob(task_type=TASK_TYPE, text=text),
        evaluate=lambda answer: proposal_check(answer, lists),
        names=names,
    )
    if session.result is not domain.Result.OK:
        _log.warning("[AI] %s: calibration %s (%s).", trigger, session.result, session.reason)
        return Result(
            result=session.result,
            error=session.reason or str(session.result),
            stop=session.round_end,
            trigger=trigger,
        )
    check: _Check = session.value
    _log.info(
        "[AI] %s: %d valid, %d duplicates, %d rejected.",
        trigger,
        len(check.valid),
        len(check.duplicates),
        len(check.reject),
    )
    return Result(
        result=session.result,
        valid=check.valid,
        duplicates=check.duplicates,
        reject=check.reject,
        trigger=trigger,
    )


def proposal_check(answer: str, lists: Mapping[str, Iterable[str]]) -> _Check:
    """Checks every proposal of the answer against the effective lists; an answer that is not a
    JSON object is a `UnitError`."""
    value = document_ai.json_from_answer((answer or "").strip().lstrip("﻿"))
    if not isinstance(value, Mapping):
        raise domain.UnitError("no usable answer: not an object with lists")
    seen = {name: {b.casefold() for b in terms_} for name, terms_ in lists.items()}
    valid: list[Proposal] = []
    duplicates: list[Proposal] = []
    reject: list[Reject] = []
    for items, proposals in value.items():
        if items not in seen:
            key = (
                "calibration.none_term_list"
                if READ + items in registry.ENTRIES
                else "calibration.unknown_list"
            )
            for term in proposals if isinstance(proposals, list) else [proposals]:
                reject.append(Reject(items, term, wording.text(key)))
            continue
        if not isinstance(proposals, list):
            reject.append(Reject(items, proposals, wording.text("calibration.none_list")))
            continue
        for term in proposals:
            reason = _reason(term)
            if reason is not None:
                reject.append(Reject(items, term, reason))
                continue
            term = term.strip()
            if term.casefold() in seen[items]:
                duplicates.append(Proposal(items, term))
                continue
            seen[items].add(term.casefold())
            valid.append(Proposal(items, term))
    return _Check(valid=tuple(valid), duplicates=tuple(duplicates), reject=tuple(reject))


def _reason(term: Any) -> str | None:
    if not isinstance(term, str):
        return wording.text("calibration.none_text")
    if not term.strip():
        return wording.text("calibration.empty")
    if len(term.strip()) < MINIMUM:
        return wording.text("calibration.too_short", minimum=MINIMUM)
    return None


def supplement(round_: settings.Settings, proposals: Iterable[Proposal]) -> dict[str, list[str]]:
    """The new values of `supplement.read.<list>` per list with new terms: earlier
    supplement, then the new ones; whatever is already in the effective list is not added
    (case-insensitive). A list outside `LISTS` is a `ValueError`."""
    new: dict[str, list[str]] = {}
    for proposal in proposals:
        if proposal.items not in LISTS:
            raise ValueError(f"not a calibration list: {proposal.items!r}")
        key = SUPPLEMENT + proposal.items
        values = new.setdefault(key, list(round_.value(key)))
        known = {w.casefold() for w in (*values, *round_.value(READ + proposal.items))}
        if proposal.term.casefold() not in known:
            values.append(proposal.term)
    return {name: values for name, values in new.items() if values != list(round_.value(name))}


# --- Sorting result ---------------------------------------------------------------------------


def _series(rel_path: str, count: int, pattern: str, similar: float | None) -> ai_jobs.Series:
    return ai_jobs.Series(rel_path=rel_path, count=count, pattern=pattern, similar=similar)


def _folder(rel_path: str) -> str:
    return rel_path.rsplit("/", 1)[0] if "/" in rel_path else STEM_FOLDER


def _count(case: manifest.Manifest, reject: manifest.SeriesReject) -> int:
    """The files of the folder with the pattern of the rejected candidate."""
    return sum(
        1
        for file in case.files
        if _folder(file.rel_path) == reject.rel_path
        and series_rule.pattern(file.name) == reject.pattern
    )


def _folder_term(case: manifest.Manifest) -> list[str]:
    """The names of the subfolders of the case, each once in the order of the manifest."""
    return list(dict.fromkeys(o.rel_path.rsplit("/", 1)[-1] for o in case.folder if o.rel_path))
