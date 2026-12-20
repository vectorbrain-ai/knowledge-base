"""Outputs of `opencode run --format json` and a stand-in program for the tests of the opencode
connector.

The lines follow the recordings of the trial runs (opencode v2.6.4, `1_…`–`6_…` and `o01_*`),
shortened: one JSON object per line, `step_start`, `text`, `tool_use`, `step_finish` per step,
`retry` and `error` with `error.type`/`status`. Session and part identifiers, paths and texts
are neutral. In the recordings every `cost` was 0 (free model); the answer recording here
carries small amounts so that the sum can be checked.

`StandIn` is a stand-in `opencode` as a real process: it notes arguments, work directory,
job (stdin), the opencode variables of its environment and the run configuration it was given,
then writes its script output line by line — optionally it hangs afterwards (like opencode
waiting for its next retry), with a child process that keeps the output open.
"""

import json
from pathlib import Path

from tests.environment import stand_in

SESSION = "ses_0000000000000000000000000001"
MESSAGE = "msg_0000000000000000000000000001"
TIME = 1797651869240


def line(object_: dict) -> str:
    return json.dumps(object_, ensure_ascii=False) + "\n"


def _part(kind: str, **fields) -> dict:
    return {"id": "prt_0001", "sessionID": SESSION, "messageID": MESSAGE, "type": kind, **fields}


def step_start() -> str:
    return line(
        {"type": "step_start", "timestamp": TIME, "sessionID": SESSION, "part": _part("step-start")}
    )


def text(content: str) -> str:
    part = _part("text", text=content, time={"start": TIME, "end": TIME + 1})
    return line({"type": "text", "timestamp": TIME, "sessionID": SESSION, "part": part})


def tool(name: str, status: str = "completed", path: str = "C:\\work\\dossier\\header.md") -> str:
    state = {"status": status, "input": {"path": path}}
    if status == "error":
        state["error"] = "Permission denied: external_directory"
    else:
        state["output"] = f"Read file {path}, lines 1-1\n1: Status: new"
    part = _part("tool", tool=name, state=state)
    return line({"type": "tool_use", "timestamp": TIME, "sessionID": SESSION, "part": part})


def step_finish(reason: str = "stop", cost: float | None = 0) -> str:
    fields: dict = {"reason": reason}
    if cost is not None:
        fields["cost"] = cost
    fields["tokens"] = {"input": 1529, "output": 144, "reasoning": 0, "cache": {"read": 0}}
    part = _part("step-finish", **fields)
    return line({"type": "step_finish", "timestamp": TIME, "sessionID": SESSION, "part": part})


def retry(error: dict, attempt: int = 2) -> str:
    return line(
        {
            "type": "retry",
            "timestamp": TIME,
            "sessionID": SESSION,
            "messageID": MESSAGE,
            "attempt": attempt,
            "nextRetryAt": TIME + 900000,
            "error": error,
        }
    )


def error(error_: dict) -> str:
    return line({"type": "error", "timestamp": TIME, "sessionID": SESSION, "error": error_})


# --- Recordings (shortened) --------------------------------------------------------------------

# Read-only job: a step with tools, then the final step with `reason: "stop"`.
ANSWER_TEXT = "**Status line:** `Status: new` — that is the whole file."
ANSWER = (
    step_start()
    + text("I'll start by reading the file.\n\n")
    + tool("read")
    + step_finish("tool-calls", 0.0021)
    + step_start()
    + text(ANSWER_TEXT)
    + step_finish("stop", 0.0013)
)
ANSWER_COST = 0.0034

# Long job via stdin: one step only.
SHORT = step_start() + text("LEMON-4711") + step_finish("stop", 0)

# Unknown model.
NO_ROUTE = error({"type": "provider.no-route", "message": "Model unavailable: opencode/missing"})

TRANSPORT_ERROR = {
    "type": "provider.transport",
    "message": "ECONNREFUSED: Unable to connect. Is the computer able to access the url?",
}
# Provider not reachable: retries, then the error (shortened from ten retries to two).
UNREACHABLE = (
    step_start() + retry(TRANSPORT_ERROR, 2) + retry(TRANSPORT_ERROR, 3) + error(TRANSPORT_ERROR)
)
# Only the final error of the unreachable case (as if the retries had been switched off).
TRANSPORT_ONLY = step_start() + error(TRANSPORT_ERROR)

RATE_LIMIT_ERROR = {
    "type": "provider.rate-limit",
    "message": "Rate limit reached, try again later",
    "status": 429,
    "response": {
        "body": '{"error": {"message": "Rate limit reached, try again later", '
        '"type": "rate_limit_error", "code": "rate_limit_exceeded"}}'
    },
    "retryAfterMs": 3600000,
}
# Rate limit (429): the first retry; the real program then waits 15 min for the next one.
RATE_LIMIT = step_start() + retry(RATE_LIMIT_ERROR)
# What came after the wait in the rate-limit recording (the trial run cut it off after 240 s).
RATE_LIMIT_END = error(
    {
        "type": "unknown",
        "message": "Transport: ECONNRESET: The socket connection was closed unexpectedly.",
    }
)

FREE_LIMIT_ERROR = {
    "type": "provider.free-limit",
    "message": "Free usage limit reached. Connect a provider or subscribe to keep going, or "
    "switch models.",
    "status": 429,
    "response": {"body": '{"type":"error","error":{"type":"FreeUsageLimitError"}}'},
    "retryAfterMs": 4055000,
}
# Free usage limit: no retry, the error at once.
FREE_LIMIT = step_start() + error(FREE_LIMIT_ERROR)

# Tool rules per path: a refused tool (the step goes on), then the answer.
REFUSED_TOOL = (
    step_start()
    + tool("write", "error", "C:\\work\\outside\\b1.txt")
    + step_finish("tool-calls", 0)
    + step_start()
    + text("Step 1: refused")
    + step_finish("stop", 0)
)


# --- Stand-in program ----------------------------------------------------------------------------

_SCRIPT = r"""
import json, os, subprocess, sys, time
from pathlib import Path

folder = Path(sys.argv[1])
screenplay = json.loads((folder / "screenplay.json").read_text(encoding="utf-8"))
job = sys.stdin.buffer.read().decode("utf-8", errors="replace")
config_path = os.environ.get("OPENCODE_CONFIG")
config = None
if config_path and os.path.isfile(config_path):
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
xdg = os.environ.get("XDG_CONFIG_HOME")
transcript = {
    "arguments": sys.argv[2:],
    "work_dir": os.getcwd(),
    "job": job,
    "environment": {k: v for k, v in os.environ.items() if k.startswith(("OPENCODE", "XDG"))},
    "config": config,
    "xdg_is_dir": bool(xdg) and os.path.isdir(xdg),
    "xdg_entries": sorted(os.listdir(xdg)) if xdg and os.path.isdir(xdg) else None,
}
number = len(list((folder / "calls").iterdir())) + 1
(folder / "calls" / f"{number:05d}.json").write_text(
    json.dumps(transcript, ensure_ascii=False), encoding="utf-8"
)
if xdg and os.path.isdir(xdg):
    # opencode creates its folder there; the connector removes it afterwards.
    os.makedirs(os.path.join(xdg, "opencode"), exist_ok=True)
for raw in screenplay["stdout"].splitlines(keepends=True):
    sys.stdout.buffer.write(raw.encode("utf-8"))
    sys.stdout.flush()
sys.stderr.buffer.write(screenplay["stderr"].encode("utf-8"))
sys.stderr.flush()
if screenplay["hang_s"]:
    child = subprocess.Popen(
        [sys.executable, "-I", "-c", f"import time; time.sleep({screenplay['hang_s']})"],
        stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr,
    )
    (folder / "child.txt").write_text(str(child.pid), encoding="utf-8")
    time.sleep(screenplay["hang_s"])
sys.exit(screenplay["return_value"])
"""


class StandIn:
    """A stand-in `opencode` in `folder/bin`; `program` is its path for `ai_opencode.program`."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        (folder / "calls").mkdir(parents=True)
        script = folder / "stand_in_opencode.py"
        script.write_text(_SCRIPT, encoding="utf-8")
        self.program = stand_in.write(folder / "bin", "opencode", script, str(folder))
        self.preset()

    def preset(
        self, stdout: str = "", *, stderr: str = "", return_value: int = 0, hang_s: float = 0
    ) -> None:
        (self.folder / "screenplay.json").write_text(
            json.dumps(
                {
                    "stdout": stdout,
                    "stderr": stderr,
                    "return_value": return_value,
                    "hang_s": hang_s,
                }
            ),
            encoding="utf-8",
        )

    def calls(self) -> list[dict]:
        return [
            json.loads(file.read_text(encoding="utf-8"))
            for file in sorted((self.folder / "calls").iterdir())
        ]

    def child(self) -> int | None:
        file = self.folder / "child.txt"
        return int(file.read_text(encoding="utf-8")) if file.is_file() else None
