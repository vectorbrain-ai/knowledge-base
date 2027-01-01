"""Quota report (`quota_report`): core part (connector, AI faults, running sessions,
requests, running cases not prepared yet with the text of their core documents, dossiers to be
refilled, state and forecast of the dormant cases, given-up dossiers) and below it the display
of the connector, unread; without a round, without writing anything.
"""

import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.base import clock, log
from vbkb.config import locations, page_shape, settings
from vbkb.flows import ai_round
from vbkb.render import side_sheets, wording
from vbkb.rules import document_rule, fault_state, time_rule
from vbkb.storage import ai_ledger, dossier_parts, inbox, ledger, manifest
from vbkb.tasks import dossier_assignment, dossier_refill, web_output

# Period of the successful initial fills from which the report computes the forecast.
REPORT_DAYS = 7

_log = log.logger(__name__)


def quota_report(config: Path, *, load: ai_round.Load) -> ai_round.Output:
    """The report: core part and below it the display of the connector, unread. Reads all
    dossiers and the ledger, runs no round and writes nothing."""
    try:
        start = settings.start(config)
        round_, connector = ai_round.settings_read(start, load)
    except domain.RunImpossible as error:
        return ai_round.Output(possible=False, text=str(error) or type(error).__name__)
    tables = connector.tables if connector is not None else ()
    book = ledger.open_ledger(start.log_folder, tables=tables)
    now = clock.now()
    lines = [wording.text("ai_report.title", time=wording.date_time(now))]
    lines.append(
        wording.text("ai_report.connector", name=connector.name)
        if connector is not None
        else wording.text("ai_report.connector_none")
    )
    open_ones = fault_state.open_ones(ledger.fault_event(book))
    for trigger in sorted(fault_state.HELLO_TRIGGERS | {domain.FaultTrigger.AI_FROM}):
        fault = open_ones.get(trigger)
        if fault is not None:
            lines.append(wording.text("ai_report.fault", trigger=trigger, text=fault.text))
    lines += _run_end(start.work_dir)
    lines += _requests(locations.compose(round_).inbox)
    lines += _dossier_part(round_, book, now)
    lines.append("")
    lines.append(
        connector.display(round_) if connector is not None else wording.text("ai_report.no_display")
    )
    return ai_round.Output(possible=True, text="\n".join(lines))


def _run_end(work_dir: Path) -> list[str]:
    """The running sessions with dossier, category, task (if the entry names it) and start."""
    sessions = ai_ledger.run_end(work_dir)
    if not sessions:
        return [wording.text("ai_report.sessions_none")]
    lines = [wording.text("ai_report.sessions")]
    for session in sessions:
        since = (
            wording.text("ai_report.session_since", time=session.since)
            if session.since is not None
            else ""
        )
        dossier = session.dossier_id or wording.text("ai_report.without_dossier")
        kind = ", ".join(filter(None, (_category(session.category), _task(session.task_type))))
        lines.append(f"- {dossier} ({kind}){since}")
    return lines


def _category(category: str | None) -> str:
    """The name of the category, or the category itself if it is none of the known ones."""
    if category in list(domain.AiCategory):
        return wording.text(f"ai.category.{category}")
    return category or "?"


def _task(task_type: str | None) -> str:
    """The name of the AI step, or the task type itself if it is none of the steps."""
    if task_type in list(domain.AiStep):
        return wording.text(f"ai.step.{task_type}")
    return task_type or ""


def _requests(inbox_location: Path) -> list[str]:
    located = inbox.requests(inbox_location, domain.RequestType.HUB)
    if not located:
        return [wording.text("ai_report.requests_none")]
    return [wording.text("ai_report.requests", count=len(located))] + [
        f"- {a.case}" for a in located
    ]


def _dossier_part(round_: settings.Settings, book: ledger.Ledger, now: datetime) -> list[str]:
    """The running cases not prepared yet, the dossiers to be refilled, state and forecast of the
    dormant cases and the given-up dossiers. Cases without documents are neither prepared nor
    refilled, so the first two leave them out. Dormant cases from before the cutoff date count on
    their own, not as open."""
    active_days = round_.value("times.active_days")
    cutoff = time_rule.cutoff_from(round_.value)
    shape = page_shape.shape(round_)
    names = [s.part for s in shape.snippet("ai")] + [dossier_parts.HEADER]
    filled = open_ = only_text = running = running_kb = refill = 0
    abandon: list[str] = []
    for entry in manifest.stock(round_.start.work_dir).values():
        if entry.header.dossier is None:
            continue
        folder = dossier_assignment.dossier_folder(round_, entry.header.type, entry.header.dossier)
        if folder is None:
            continue
        try:
            parts = dossier_parts.read(folder, names)
            is_filled = dossier_parts.is_filled(parts.state)
            is_running = time_rule.is_active(entry.newest, now, active_days)
            lacking = is_filled and (
                shape.missing("ai", parts.parts)
                or shape.header_missing(parts.parts.get(dossier_parts.HEADER))
                or dossier_refill.marked(parts.state, shape)
            )
            unprepared = is_running and parts.state is not None and not is_filled
            if (lacking or unprepared) and _has_documents(round_, entry.header.dossier_id):
                if lacking:
                    refill += 1
                else:
                    running += 1
                    size = web_output.core_document_kb(round_, entry.header.dossier_id)
                    running_kb += size or 0
        except OSError as error:
            _log.warning("[AI] Report: %s not readable (%s)", entry.header.dossier, error)
            continue
        line = (parts.edit or "").strip()
        if line.startswith(side_sheets.not_possible()):
            abandon.append(f"- {entry.header.dossier}: {line}")
        if parts.state is None or is_running:
            continue
        if is_filled:
            filled += 1
        elif time_rule.before_cutoff(entry.newest, cutoff):
            only_text += 1
        else:
            open_ += 1
    forecast = _forecast(round_, book, now, open_)
    legacy = {"filled": filled, "open": open_, "forecast": forecast}
    lines = [
        _counted("ai_report.running", running, size=running_kb),
        _counted("ai_report.refill", refill),
        wording.text("ai_report.legacy", **legacy)
        if cutoff is None
        else wording.text("ai_report.legacy_cutoff", only_text=only_text, **legacy),
    ]
    lines += (
        [wording.text("ai_report.abandoned_none")]
        if not abandon
        else [wording.text("ai_report.abandoned"), *abandon]
    )
    return lines


def _has_documents(round_: settings.Settings, dossier_id: str) -> bool:
    case = manifest.read(round_.start.work_dir, dossier_id)
    return case is not None and document_rule.count_documents(case.files) > 0


def _counted(key: str, count: int, **values: Any) -> str:
    """The report line `key` for `count` dossiers: `key_none`, `key_one` or `key`."""
    suffix = {0: "_none", 1: "_one"}.get(count, "")
    return wording.text(key + suffix, count=count, **values)


def _forecast(round_: settings.Settings, book: ledger.Ledger, now: datetime, open_: int) -> str:
    """When the open dormant cases would be done, based on the successful initial fills of the
    last `REPORT_DAYS` days."""
    if open_ == 0:
        return wording.text("ai_report.forecast.nothing_open")
    if not round_.value("ai.legacy_prepare"):
        return wording.text("ai_report.forecast.paused")
    since = now - timedelta(days=REPORT_DAYS)
    succeeded = sum(
        1
        for v in ledger.attempts(book, types=[domain.AttemptType.AI])
        if v.result is domain.Result.OK
        and v.unit.step is domain.AiStep.INITIAL_FILL
        and v.end is not None
        and v.end >= since
    )
    if succeeded == 0:
        return wording.text("ai_report.forecast.unknown", days=REPORT_DAYS)
    days = math.ceil(open_ * REPORT_DAYS / succeeded)
    return wording.text(
        "ai_report.forecast.day" if days == 1 else "ai_report.forecast.days", days=days
    )
