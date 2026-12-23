"""Read the output of `opencode run --format json`.

The output is one JSON object per line with a field `type`: per step `step_start`, then `text`
and `tool_use` parts, and `step_finish` with `part.reason` (`tool-calls` while tools run, `stop`
at the end of the answer) and `part.cost` in dollars. Problems with the provider come as
`retry` (opencode will try again, possibly only after many minutes) and `error` (the run ends),
each with `error.type` (`provider.rate-limit`, `provider.transport`, `provider.no-route`,
`provider.free-limit` …), `error.message` and optionally `error.status`. A broken or foreign line
is skipped; nonsensical values never raise.

The answer is the text of the last step if it ended with `stop`; the cost is the sum over all
steps. If the last step ended with another word (e.g. at a length limit), the answer is cut off
and there is none. The same holds if a step with text was cut off earlier: opencode then lets the
AI go on by itself, and the last step holds only the rest of the answer. After `tool-calls`
opencode itself starts the next step: if nothing follows, the output broke off, as in a step
without `step_finish`, and nothing counts as cut off; `error` and `unknown` are a fault of the
provider and do not count either. While the program runs, `observe` looks at every line: the
first `retry` that will not get better by waiting ends the run at once (`call`).
"""

import dataclasses
import json
import math
from typing import Any

STOP = "stop"
# The step ended because tools run; the next step follows
TOOL_CALLS = "tool-calls"
# Words of a step that do not mean a cut-off answer: the last two are a fault of the provider
_NOT_CUT_OFF = frozenset({"", STOP, TOOL_CALLS, "error", "unknown"})
# Decisions of `observe` (and of a deciding `retry`)
QUOTA = "quota"
ENVIRONMENT = "environment"
RATE_LIMIT = "provider.rate-limit"
TRANSPORT = "provider.transport"
PAYMENT = 402
# Events that show the AI has already worked (more than the start of a step)
_WORK = frozenset({"text", "tool_use", "step_finish", "reasoning"})


@dataclasses.dataclass(frozen=True)
class Output:
    """What an output yields: the answer text (empty if no step ended with `stop` or the answer
    is cut off), the word of opencode with which a step cut the answer off (empty if none
    did), the cost (empty if no step reported one), whether the AI has already worked, the
    first deciding `retry` and the first `error` (their `error` objects, empty if none came) and
    the number of events read."""

    text: str | None
    cut_off: str | None
    cost: float | None
    work: bool
    retry: dict[str, Any] | None
    error: dict[str, Any] | None
    events: int


def events(text: str) -> list[dict[str, Any]]:
    """Every JSON object of the output with a field `type`, in order. Lines end only at `\\n`
    (as the observer sees them): `splitlines` would also cut at U+2028, U+2029 and U+0085,
    which JSON leaves raw inside a string."""
    found = []
    for line in text.split("\n"):
        event = _event(line)
        if event is not None:
            found.append(event)
    return found


def read(text: str) -> Output:
    """Reads the whole output."""
    answer: str | None = None
    cut_off: str | None = None
    in_pieces: str | None = None
    parts: list[str] = []
    cost: float | None = None
    work = False
    retry: dict[str, Any] | None = None
    error: dict[str, Any] | None = None
    found = events(text)
    for event in found:
        kind = event["type"]
        part = event.get("part") if isinstance(event.get("part"), dict) else {}
        if kind in _WORK:
            work = True
        if kind == "step_start":
            answer, cut_off, parts = None, None, []
        elif kind == "text" and isinstance(part.get("text"), str):
            parts.append(part["text"])
        elif kind == "step_finish":
            amount = _figure(part.get("cost"))
            if amount is not None:
                cost = amount if cost is None else cost + amount
            reason = part.get("reason")
            if reason == STOP:
                answer, cut_off = "".join(parts), in_pieces
            elif isinstance(reason, str) and reason not in _NOT_CUT_OFF:
                cut_off = reason
                if "".join(parts).strip():
                    in_pieces = reason
            parts = []
        elif kind == "retry" and retry is None and retry_decision(event.get("error")):
            retry = event["error"]
        elif kind == "error" and error is None:
            error = event.get("error") if isinstance(event.get("error"), dict) else {}
    return Output(
        text=answer if cut_off is None else None,
        cut_off=cut_off,
        cost=cost,
        work=work,
        retry=retry,
        error=error,
        events=len(found),
    )


def retry_decision(error: Any) -> str | None:
    """What a `retry` with this error means: `quota` (rate limit or payment required — waiting
    for the next attempt only uses up the deadline), `environment` (provider not reachable) or
    nothing (let opencode try again)."""
    if not isinstance(error, dict):
        return None
    if error.get("type") == RATE_LIMIT or status(error) == PAYMENT:
        return QUOTA
    if error.get("type") == TRANSPORT:
        return ENVIRONMENT
    return None


def observe(line: str) -> str | None:
    """The observer of the running program: a reason to stop at the first deciding `retry`,
    otherwise nothing."""
    event = _event(line)
    if event is None or event["type"] != "retry":
        return None
    return retry_decision(event.get("error"))


def status(error: dict[str, Any]) -> int | None:
    value = error.get("status")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def notice(error: dict[str, Any]) -> str:
    """The error for humans as it came: status and message, else its type."""
    message = error.get("message")
    text = message.strip() if isinstance(message, str) else ""
    if not text:
        kind = error.get("type")
        text = kind if isinstance(kind, str) else ""
    number = status(error)
    return f"{number} {text}".strip() if number is not None else text


def _event(line: str) -> dict[str, Any] | None:
    line = line.strip()
    if not line.startswith("{"):
        return None
    try:
        object_ = json.loads(line)
    except ValueError:
        return None
    if isinstance(object_, dict) and isinstance(object_.get("type"), str):
        return object_
    return None


def _figure(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)
