"""AI call: the only place in the core that reaches the AI (gate).

The connector is passed in (without a connector the AI counts as switched off). Before every
start the gate asks it whether the session may run now; if it says no, nothing starts, there is
no running session, and the reason reads "wartet …". If it says yes, the session is entered
as running in `ai_ledger`, the connector starts it, and afterwards — also after an error — it
is entered out again. The job reaches the connector with the dossier and category of the call,
so several sessions can run in one process. The answer or error type goes unchanged to the
caller; what they mean for the attempt, circuit breaker and fault is decided by the caller. The
connector itself remembers the consumption.

The question is asked before the entry, so that the own session does not count as running at
the connector. Question and entry happen in one step under the lock of this module (`_gate`):
whoever asks next, from another thread, already sees this session as running. The session itself
runs outside the lock. An error of the connector (exception or an answer without exactly text or
error type) goes to the caller; it is caught only in the flow.
"""

import dataclasses
import enum
import threading
from datetime import datetime

from vbkb import domain
from vbkb.base import log
from vbkb.config import settings as settings_module
from vbkb.render import wording
from vbkb.storage import ai_ledger

KB = 1024

_log = log.logger(__name__)
# Held from the question to the connector until the session is entered, never during a session.
_gate = threading.Lock()


class Outcome(enum.StrEnum):
    """How a call ended: answer, error with error type, refusal (`wait`) or without a
    connector (`disabled`)."""

    ANSWER = "answer"
    ERROR = "error"
    WAIT = "wait"
    DISABLED = "disabled"


@dataclasses.dataclass(frozen=True, kw_only=True)
class Result:
    """Result of a call. `text` only for an answer, `error_type` only for an error,
    `until` only for a refusal with a time; `reason` says why there is no answer."""

    outcome: Outcome
    text: str | None = None
    error_type: domain.AiErrorType | None = None
    reason: str | None = None
    until: datetime | None = None


def call(
    settings: settings_module.Settings,
    connector: domain.AiConnector | None,
    job: domain.AiJob,
    *,
    category: domain.AiCategory,
    dossier_id: str | None = None,
    size_kb: int | None = None,
) -> Result:
    """Calls the AI through the connector with a job of the `category`.

    `dossier_id` is empty for work without a dossier. `size_kb` is the amount of text by which
    the connector decides; without it, the job in KB (UTF-8, a started KB counts in full). A
    foreign category or a dossier ID that is none is a `ValueError` before any start.
    """
    category = domain.AiCategory(category)
    if connector is None:
        _log.info("AI session %s: AI disabled (no connector).", job.task_type)
        return Result(outcome=Outcome.DISABLED, reason=wording.text("fault.ai_from"))
    size = _size(job) if size_kb is None else size_kb

    job = dataclasses.replace(job, dossier_id=dossier_id, category=category)

    login: ai_ledger.Login | None = None
    with _gate:
        release = connector.may_launch(settings, category, size, job.task_type)
        if release.allowed:
            login = ai_ledger.login(
                settings.start.work_dir,
                dossier_id=dossier_id,
                category=category,
                task_type=job.task_type,
                size_kb=size,
            )
    if login is None:
        reason = wording.ai_wait(release.reason, release.until)
        _log.info(
            "AI session %s (%s): declined, until %s.",
            job.task_type,
            category,
            release.until.isoformat(timespec="minutes") if release.until else "unknown",
        )
        return Result(outcome=Outcome.WAIT, reason=reason, until=release.until)

    try:
        answer = connector.launch(settings, job)
    finally:
        ai_ledger.logout(login)

    if (answer.text is None) == (answer.error_type is None):
        raise ValueError(
            f"AI connector {connector.name}: answer needs exactly one of text or error type, "
            f"not {answer!r}"[:300]
        )
    if answer.error_type is not None:
        error_type = domain.AiErrorType(answer.error_type)
        # Own English line, not the reason (display in the configured language).
        _log.info(
            "AI session %s (%s) ended with error type %s", job.task_type, category, error_type
        )
        return Result(outcome=Outcome.ERROR, error_type=error_type, reason=answer.reason)
    return Result(outcome=Outcome.ANSWER, text=answer.text)


def _size(job: domain.AiJob) -> int:
    """The job in KB, a started KB counts in full: a short job is 1, an empty one 0."""
    return -(-len(job.text.encode("utf-8")) // KB)
