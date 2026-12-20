"""Outputs of `claude -p --output-format stream-json` for the tests of the Claude connector.

Shaped like a real recording: one JSON object per line — `system`/`init`, `assistant`,
`rate_limit_event` (window with `utilization` as a fraction and `resetsAt` in seconds since
1970), `result`. The building blocks can be assembled into any output.
"""

import json
from datetime import datetime

SESSION = "0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"


def line(object_: dict) -> str:
    return json.dumps(object_, ensure_ascii=False) + "\n"


def init(model: str = "claude-haiku-5-5") -> str:
    return line(
        {
            "type": "system",
            "subtype": "init",
            "cwd": "C:\\arbeitsordner\\laufend\\ki",
            "session_id": SESSION,
            "tools": [],
            "mcp_servers": [],
            "model": model,
            "permissionMode": "default",
            "apiKeySource": "none",
        }
    )


def assistant(text: str) -> str:
    return line(
        {
            "type": "assistant",
            "message": {
                "id": "msg_01",
                "type": "message",
                "role": "assistant",
                "content": [{"type": "text", "text": text}],
            },
            "session_id": SESSION,
        }
    )


def seconds(moment: datetime) -> int:
    return int(moment.timestamp())


def window(
    *,
    state_5h: float | None = 0.42,
    reset_5h: datetime | None = None,
    state_week: float | None = 0.7,
    reset_week: datetime | None = None,
    reject: str | None = None,
) -> str:
    """An event with both windows; `rejected` names the rejected one (`five_hour` …)."""
    items = {}
    for name, state, reset in (
        ("five_hour", state_5h, reset_5h),
        ("seven_day", state_week, reset_week),
    ):
        values: dict = {"status": "rejected" if name == reject else "allowed"}
        if state is not None:
            values["utilization"] = state
        if reset is not None:
            values["resetsAt"] = seconds(reset)
        items[name] = values
    top = "five_hour" if reject in (None, "five_hour") else reject
    return line(
        {
            "type": "rate_limit_event",
            "rate_limit_info": {
                "status": items[top]["status"],
                "resetsAt": items[top].get("resetsAt"),
                "rateLimitType": top,
                "overageStatus": "rejected",
                "isUsingOverage": False,
                "unifiedWindows": items,
            },
            "session_id": SESSION,
        }
    )


def result(
    text: str = "finished",
    *,
    error: bool = False,
    status: int | None = None,
    rounds: int = 1,
    cost: float = 0.0123,
) -> str:
    return line(
        {
            "type": "result",
            "subtype": "error_during_execution" if error else "success",
            "is_error": error,
            "api_error_status": status,
            "duration_ms": 1234,
            "num_turns": rounds,
            "result": text,
            "session_id": SESSION,
            "total_cost_usd": cost,
            "usage": {"input_tokens": 1200, "output_tokens": 340},
        }
    )


def answer(text: str = "finished", **window_values) -> str:
    """A whole successful session with windows."""
    return init() + assistant(text) + window(**window_values) + result(text)


EXPIRE_REAL = result(
    "OAuth session expired · Please run /login", error=True, status=None, rounds=0, cost=0.0
)
