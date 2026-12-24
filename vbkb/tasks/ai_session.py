"""AI session: one piece of work of the AI on a dossier as an attempt of the type `ai`.

`execute` opens the attempt (dossier, step, inputs), has the job built, calls the AI
through `ai_call` and has the answer evaluated by the task. It is classified like this:

- answer, evaluated → `ok`; if the evaluation fails on the unit (`UnitError`) →
  `error`;
- error type `job` → `error`, after the deadline `ai.deadline_s` has run out → `timeout`
  (the AI had worked, otherwise the connector would have reported environment);
- error type `environment` or `quota` → `environment` (never counts) and circuit breaker 1
  (`halted`); if the same unit already ended at the environment and the AI has answered a
  "hello" since, the dossier is the cause → `error`, without a new fault — for `quota` too,
  so a limit that hits the same unit again after the "hello" ends in a failed dossier
  instead of a paid restart every round. If another session ran at the same time, the
  outage does not lie with the dossier and is treated like the first one;
- refusal by the connector (`wait`) or no connector → `environment`, without a fault; the
  round ends;
- any other exception (program error, also a read error at the state of the dossier) →
  `error` and on to the caller; base exceptions leave the attempt open.

After every failure of a dossier step `circuit_breakers` checks the sequence (circuit breaker
2). Assessing and reporting happen under one lock (`_report`), so that sessions failing at the
same time report a fault only once; under it the AI is never called. The connector is asked
through the guard for the quota calculator (`circuit_breakers.protected`). `hello` sends the
"hello" of circuit breaker 1, `tally` counts the attempts of a unit without the excused ones.
"""

import dataclasses
import threading
from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Any

from vbkb import domain
from vbkb.base import clock
from vbkb.rules import fault_state, tally_rule
from vbkb.storage import ledger
from vbkb.tasks import ai_call, attempt, circuit_breakers

_END = frozenset({ai_call.Outcome.WAIT, ai_call.Outcome.DISABLED})
_FROM_AI = frozenset({domain.AiErrorType.ENVIRONMENT, domain.AiErrorType.QUOTA})

# Held while a failure is assessed and reported; never call the AI under it.
_report = threading.Lock()


@dataclasses.dataclass(frozen=True, kw_only=True)
class Session:
    """How a session ended. `value` is what the evaluation delivered (only for `ok`);
    `outcome` the outcome of the call (empty if it did not get that far); `until` the time of a
    refusal; `circuit_breaker` the fault that this session opened."""

    result: domain.Result
    attempt_id: int
    reason: str | None = None
    value: Any = None
    outcome: ai_call.Outcome | None = None
    until: datetime | None = None
    circuit_breaker: domain.FaultTrigger | None = None

    @property
    def round_end(self) -> bool:
        """Circuit breaker, refusal or no connector: the round takes no further item."""
        return self.circuit_breaker is not None or self.outcome in _END


@dataclasses.dataclass(frozen=True, kw_only=True)
class Hello:
    """A "hello": answered or not — with outcome, time of a refusal and reason."""

    answered: bool
    outcome: ai_call.Outcome
    until: datetime | None = None
    reason: str | None = None


@dataclasses.dataclass
class _History:
    """What the call produced, for the classification after the attempt."""

    attempt_id: int = 0
    outcome: ai_call.Outcome | None = None
    until: datetime | None = None
    from_ai: bool = False


def execute(
    settings,
    book: ledger.Ledger,
    connector: domain.AiConnector | None,
    *,
    dossier_id: str,
    step: domain.AiStep,
    inputs: str,
    category: domain.AiCategory,
    run: str,
    job: Callable[[], domain.AiJob],
    evaluate: Callable[[str], Any],
    names: Callable[[str], str],
    size_kb: int | None = None,
) -> Session:
    """A session as an attempt; `job` builds the job inside the attempt, `evaluate` checks and
    adopts the answer (raises `UnitError` if it is no good), `names` gives for a
    dossier ID the name of the dossier for the text of a fault."""
    step = domain.AiStep(step)
    unit = domain.AttemptAi(step=step, inputs=inputs)
    history = _History()
    try:
        try:
            with attempt.attempt(
                book, kind=domain.AttemptType.AI, dossier_id=dossier_id, run=run, unit=unit
            ) as entry:
                history.attempt_id = entry.id
                value = _work(
                    settings,
                    book,
                    circuit_breakers.protected(book, connector),
                    history,
                    dossier_id=dossier_id,
                    run=run,
                    unit=unit,
                    category=category,
                    job=job,
                    evaluate=evaluate,
                    size_kb=size_kb,
                )
        except (domain.Environment, domain.UnitError) as error:
            with _report:
                return _failed(book, history, error, dossier_id=dossier_id, step=step, names=names)
    except Exception:
        if step in circuit_breakers.DOSSIER_STEPS:
            with _report:
                circuit_breakers.sequence_check(book, names=names)
        raise
    return Session(
        result=domain.Result.OK,
        attempt_id=history.attempt_id,
        value=value,
        outcome=history.outcome,
    )


def _work(
    settings,
    book: ledger.Ledger,
    connector: domain.AiConnector | None,
    history: _History,
    *,
    dossier_id: str,
    run: str,
    unit: domain.AttemptAi,
    category: domain.AiCategory,
    job: Callable[[], domain.AiJob],
    evaluate: Callable[[str], Any],
    size_kb: int | None,
) -> Any:
    """The work inside the attempt: job, call, evaluation; whatever does not succeed is
    classified as an exception."""
    task = job()
    begin = clock.monotonic()
    answer = ai_call.call(
        settings, connector, task, category=category, dossier_id=dossier_id, size_kb=size_kb
    )
    history.outcome, history.until = answer.outcome, answer.until
    if answer.outcome is ai_call.Outcome.ANSWER:
        return evaluate(answer.text)
    reason = answer.reason or ""
    if answer.outcome in _END:
        raise domain.Environment(reason)
    if answer.error_type is domain.AiErrorType.JOB:
        if clock.monotonic() - begin >= settings.value("ai.deadline_s"):
            raise domain.Timeout(reason)
        raise domain.UnitError(reason)
    if answer.error_type in _FROM_AI and _retry(
        book, dossier_id, unit, run=run, attempt_id=history.attempt_id
    ):
        raise domain.UnitError(reason)
    history.from_ai = answer.error_type in _FROM_AI
    raise domain.Environment(reason)


def _failed(
    book: ledger.Ledger,
    history: _History,
    error: domain.Environment | domain.UnitError,
    *,
    dossier_id: str,
    step: domain.AiStep,
    names: Callable[[str], str],
) -> Session:
    """The session after a classified failure, including circuit breaker; runs under `_report`."""
    reason = str(error) or None
    circuit_breaker = None
    if isinstance(error, domain.Environment):
        result = domain.Result.ENVIRONMENT
        if history.from_ai:
            circuit_breakers.halted(book, dossier=names(dossier_id), reason=reason)
            circuit_breaker = domain.FaultTrigger.HALTED
    else:
        result = domain.Result.TIMEOUT if isinstance(error, domain.Timeout) else domain.Result.ERROR
        if step in circuit_breakers.DOSSIER_STEPS and circuit_breakers.sequence_check(
            book, names=names
        ):
            circuit_breaker = domain.FaultTrigger.AI_FROM
    return Session(
        result=result,
        attempt_id=history.attempt_id,
        reason=reason,
        outcome=history.outcome,
        until=history.until,
        circuit_breaker=circuit_breaker,
    )


def _retry(
    book: ledger.Ledger, dossier_id: str, unit: domain.AttemptAi, *, run: str, attempt_id: int
) -> bool:
    """Did the unit already end at the environment, has the AI answered a "hello" since (circuit
    breaker 1 over), and did no other session run beside the own attempt `attempt_id`? Then the
    dossier is the cause."""
    attempts = ledger.attempts(book, types=[domain.AttemptType.AI])
    if _beside(attempts, run=run, attempt_id=attempt_id):
        return False
    events = [e for e in ledger.fault_event(book) if e.trigger in fault_state.HELLO_TRIGGERS]
    return tally_rule.environment_retry(
        kind=domain.AttemptType.AI,
        dossier_id=dossier_id,
        unit=unit,
        attempts=[v for v in attempts if v.dossier_id == dossier_id],
        once_more=ledger.once_more_lines(book, dossier_id=dossier_id),
        events=events,
    )


def _beside(attempts: Iterable[domain.Attempt], *, run: str, attempt_id: int) -> bool:
    """Did another AI attempt run during the own one? One that ended after the own beginning, or an
    open one of the same run; open ones of other runs were left behind by a crash.

    Unlike the rule of `ledger` ("after" means higher `id`), this goes by the clock: a session that
    began earlier has the lower `id` and may still have run beside the own one; only its end tells.
    If the clock jumps back (end of daylight saving time), sessions from before the jump count as
    beside the own one until the old time is reached again: an outage then does not count against
    the dossier and opens "AI halted" once more."""
    attempts = list(attempts)
    [own] = [v for v in attempts if v.id == attempt_id]
    return any(
        v.run == run if v.end is None else v.end > own.beginning
        for v in attempts
        if v.id != attempt_id
    )


def hello(settings, book: ledger.Ledger, connector: domain.AiConnector | None) -> Hello:
    """Sends the "hello" of circuit breaker 1 (category request, without dossier, no attempt). Only
    an answer with content counts; then `halted` and `logout` are over. If the connector says
    no, nothing goes out."""
    answer = ai_call.call(
        settings,
        circuit_breakers.protected(book, connector),
        circuit_breakers.HELLO,
        category=domain.AiCategory.REQUEST,
        size_kb=circuit_breakers.HELLO_KB,
    )
    answered = answer.outcome is ai_call.Outcome.ANSWER and bool(answer.text.strip())
    if answered:
        circuit_breakers.ai_answer(book)
    return Hello(
        answered=answered, outcome=answer.outcome, until=answer.until, reason=answer.reason
    )


def tally(
    book: ledger.Ledger,
    *,
    dossier_id: str,
    unit: domain.AttemptAi,
    run: str | None = None,
) -> tally_rule.Tally:
    """The tally of a unit of the AI like `attempt.tally`, without the failures that triggered a
    circuit breaker 2 (the three do not count against the dossiers)."""
    all_ = ledger.attempts(book, types=[domain.AttemptType.AI])
    once_more = ledger.once_more_lines(book)
    excused = circuit_breakers.excused(all_, once_more, ledger.fault_event(book))
    return tally_rule.tally(
        kind=domain.AttemptType.AI,
        dossier_id=dossier_id,
        unit=unit,
        attempts=[v for v in all_ if v.dossier_id == dossier_id and v.id not in excused],
        once_more=[n for n in once_more if n.dossier_id == dossier_id],
        events=ledger.events(book, event=domain.Event.FAULT_DETECT),
        run=run,
    )
