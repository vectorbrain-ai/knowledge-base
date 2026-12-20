"""Read the output of `claude -p --output-format stream-json`.

The output is a sequence of JSON objects, one per line: `system`/`init` at the start, then
`assistant` and `user` per round, `rate_limit_event` with the windows of the subscription and at
the end `result` with answer text, error flag, number of rounds, cost and usage. Older
versions push an event into the middle of another line, even without a line break; so
every object that begins with a key is searched for, and it counts as an event if it has a
field `type` — no matter at which position (Claude Code 2.1.337 writes the result line with
`type` further back). A broken or foreign place is skipped. Nonsensical values never raise,
they result in "no state".

Windows are named here as in the connector: `5h` (five hours) and `week`. Their state is in
percent.
"""

import dataclasses
import json
import math
import re
from collections.abc import Iterator
from datetime import datetime
from typing import Any

FIVE_HOURS = "5h"
WEEK = "week"
# Name of the window at `claude` → name in the connector
WINDOW_NAMES = {"five_hour": FIVE_HOURS, "seven_day": WEEK}
REJECT = "rejected"
FULL = 100.0

_BEGINNING = re.compile(r'\{\s*"')
_DECODER = json.JSONDecoder()


@dataclasses.dataclass(frozen=True)
class Window:
    """A window of the subscription as `claude` last reported it: state in percent (empty if
    none came), time of the reset and whether the provider is currently rejecting."""

    state: float | None
    reset: datetime | None
    reject: bool


@dataclasses.dataclass(frozen=True)
class Result:
    """The result line: answer text, error flag, status of an API error, number of
    rounds, cost in dollars and usage, as they came (missing values empty)."""

    text: str
    error: bool
    status: int | None
    rounds: int | None
    cost: float | None
    usage: dict[str, Any] | None


@dataclasses.dataclass(frozen=True)
class Output:
    """What an output yields: the result line (empty if none came), per reported window
    its last state and whether the AI has already worked (more than the start line)."""

    result: Result | None
    window: dict[str, Window]
    work: bool


def events(text: str) -> Iterator[dict[str, Any]]:
    """Every JSON object of the output with a field `type`, in order; what cannot be read
    is skipped."""
    place = 0
    while True:
        hit = _BEGINNING.search(text, place)
        if hit is None:
            return
        try:
            object_, end = _DECODER.raw_decode(text, hit.start())
        except ValueError:
            place = hit.start() + 1
            continue
        place = end
        if isinstance(object_, dict) and isinstance(object_.get("type"), str):
            yield object_


def read(text: str) -> Output:
    """Reads the whole output; the last result line counts, per window the last event."""
    result: Result | None = None
    window: dict[str, Window] = {}
    work = False
    for event in events(text):
        kind = event["type"]
        if kind in ("assistant", "result"):
            work = True
        if kind == "result":
            result = _result(event)
        elif kind == "rate_limit_event":
            window.update(_window(event.get("rate_limit_info")))
    return Output(result=result, window=window, work=work)


def has_work(text: str) -> bool:
    """Whether the AI has already answered up to here; the start line alone does not count."""
    return read(text).work


def _result(line: dict[str, Any]) -> Result:
    text = line.get("result")
    usage = line.get("usage")
    return Result(
        text=text if isinstance(text, str) else "",
        error=line.get("is_error") is True,
        status=_integer(line.get("api_error_status")),
        rounds=_integer(line.get("num_turns")),
        cost=_figure(line.get("total_cost_usd")),
        usage=usage if isinstance(usage, dict) else None,
    )


def _window(info: Any) -> dict[str, Window]:
    """The windows of an event: from the list of all windows, or in the older form the one
    named. A rejected window of the list is set to 100 %."""
    if not isinstance(info, dict):
        return {}
    items = info.get("unifiedWindows")
    if isinstance(items, dict) and items:
        find = {}
        for name, values in items.items():
            if name in WINDOW_NAMES and isinstance(values, dict):
                window = _a_window(values, full_if_reject=True)
                find[WINDOW_NAMES[name]] = window
        return find
    name = info.get("rateLimitType")
    if not isinstance(name, str) or name not in WINDOW_NAMES:
        return {}
    return {WINDOW_NAMES[name]: _a_window(info, full_if_reject=False)}


def _a_window(values: dict[str, Any], *, full_if_reject: bool) -> Window:
    reject = values.get("status") == REJECT
    share = _figure(values.get("utilization"))
    state = None if share is None else round(share * 100, 2)
    if reject and full_if_reject:
        state = FULL
    return Window(state=state, reset=_moment(values.get("resetsAt")), reject=reject)


def _figure(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _integer(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _moment(value: Any) -> datetime | None:
    """Seconds since 1970 as local time without zone; a value that is not a time is empty."""
    seconds = _figure(value)
    if seconds is None:
        return None
    try:
        return datetime.fromtimestamp(seconds).replace(microsecond=0)
    except (OverflowError, OSError, ValueError):
        return None
