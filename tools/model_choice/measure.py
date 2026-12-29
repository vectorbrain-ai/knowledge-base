"""Model choice test: set up a test run of one case, list its AI calls, replay them per task type
with another model and effort, and show the answers.

The test run works on a copy: its own memory, work folder, log and a copy of the one case as its
volume — the real memory and the real case are only read. The program `claude` is replaced by a
recorder (`recorder.py`) that keeps every call of the base run; a replay sends the same job again
with only `--model` and `--effort` changed. Judging the answers is the work of the person or the
AI session running the test (`docs/tinkerers-guide.md`). Only the standard library.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECORDING = "recording"
CELLS = "cells"
MEASUREMENTS = "measurements.jsonl"
MODELS = {"haiku": "claude-haiku-5-5", "sonnet": "sonnet", "opus": "opus"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# The first line of a job names its task type (the jobs are written in English in every language).
HEADINGS = {
    "# Read documents": "documents",
    "# Key facts for": "key_facts",
    "# Parties for case": "parties",
    "# Filter contradictions": "findings",
    "# Initial fill of the dossier": "initial_fill",
    "# Update of the dossier": "update",
    "# Refill of the dossier": "refill",
    "# Calibration on case": "calibration",
}


def setup(config_file: Path, case_folder: Path, run_folder: Path) -> Path:
    """Creates the test run folder with its own config; returns the config to start `vbkb` with."""
    if run_folder.exists():
        raise SystemExit(f"{run_folder} exists already - nothing done.")
    config = json.loads(config_file.read_text(encoding="utf-8"))
    machine = config["machine"]
    case_folder = case_folder.resolve()
    volume = next((v for v in machine["volumes"] if _below(case_folder, Path(v["path"]))), None)
    if volume is None:
        raise SystemExit(f"{case_folder} lies in none of the volumes of {config_file}.")
    for name in ("memory", "work", "log", RECORDING, "empty"):
        (run_folder / name).mkdir(parents=True)
    source = run_folder / "source" / Path(volume["path"]).name
    shutil.copytree(case_folder, source / case_folder.name)
    machine["memory"] = str(run_folder / "memory")
    machine["work_dir"] = str(run_folder / "work")
    machine["log_folder"] = str(run_folder / "log")
    for v in machine["volumes"]:
        v["path"] = str(source if v is volume else run_folder / "empty")
    # The recorder stands in for `claude` and passes every call on to the real program.
    claude = config.setdefault("ai_claude", {})
    real = shutil.which(_expand(claude.get("program") or "claude"))
    if real is None:
        raise SystemExit("The program claude is not found; set ai_claude.program in the config.")
    recording = run_folder / RECORDING
    shutil.copy2(HERE / "recorder.py", recording / "recorder.py")
    (recording / "program.txt").write_text(real, encoding="utf-8")
    if os.name == "nt":
        wrapper = recording / "claude.cmd"
        wrapper.write_text(
            f'@echo off\r\n"{sys.executable}" -I "%~dp0recorder.py" %*\r\nexit /b %errorlevel%\r\n',
            encoding="utf-8",
        )
    else:
        wrapper = recording / "claude"
        wrapper.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" -I "$(dirname "$0")/recorder.py" "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
    claude["program"] = str(wrapper)
    target = run_folder / "config.json"
    target.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target


def _expand(text: str) -> str:
    """`%NAME%` replaced by the environment variable, the same on every system (as in config)."""
    return re.sub(r"%([^%]+)%", lambda m: os.environ.get(m.group(1), m.group(0)), text)


def _below(path: Path, folder: Path) -> bool:
    try:
        path.relative_to(folder.resolve())
    except ValueError:
        return False
    return True


def task_type(job: Path) -> str:
    with job.open(encoding="utf-8") as f:
        first = f.readline()
    return next((t for h, t in HEADINGS.items() if first.startswith(h)), "unknown")


def calls(run_folder: Path) -> list[tuple[str, str]]:
    """The recorded calls of the base run in order: (stamp, task type)."""
    recording = run_folder / RECORDING
    return [(job.name[:6], task_type(job)) for job in sorted(recording.glob("*-job.txt"))]


def result(answer: Path) -> dict:
    """Cost, duration and tokens from the last `result` line of the stream-json answer."""
    for line in reversed(answer.read_text(encoding="utf-8", errors="replace").splitlines()):
        if line.startswith("{"):
            data = json.loads(line)
            if data.get("type") == "result":
                usage = data.get("usage") or {}
                return {
                    "cost_usd": data.get("total_cost_usd") or 0.0,
                    "duration_ms": data.get("duration_ms") or 0,
                    "input": usage.get("input_tokens", 0),
                    "cache_read": usage.get("cache_read_input_tokens", 0),
                    "cache_write": usage.get("cache_creation_input_tokens", 0),
                    "output": usage.get("output_tokens", 0),
                    "error": bool(data.get("is_error")),
                }
    return {"cost_usd": 0.0, "duration_ms": 0, "error": True}


def overview(run_folder: Path) -> list[str]:
    lines = []
    for stamp, kind in calls(run_folder):
        recording = run_folder / RECORDING
        arguments = (recording / f"{stamp}-arguments.txt").read_text(encoding="utf-8").split("\n")
        r = result(recording / f"{stamp}-answer.txt")
        model, effort = _value(arguments, "--model"), _value(arguments, "--effort")
        lines.append(
            f"{stamp}  {kind:13} {model:17} {effort:7}"
            f" {r['cost_usd']:.4f} $  {r['duration_ms'] // 1000} s  output {r.get('output', 0)}"
        )
    return lines


def _value(arguments: list[str], switch: str) -> str:
    return arguments[arguments.index(switch) + 1] if switch in arguments else ""


def replay(run_folder: Path, kind: str, model: str, effort: str, repetition: str) -> dict:
    """Replays every recorded call of the task type with model and effort; one line per cell."""
    if model not in MODELS or effort not in EFFORTS:
        raise SystemExit(f"model one of {list(MODELS)}, effort one of {list(EFFORTS)}")
    cell = run_folder / CELLS / kind / f"{model}-{effort}-{repetition}"
    if cell.exists():
        raise SystemExit(f"{cell} exists already - nothing done.")
    chosen = [stamp for stamp, k in calls(run_folder) if k == kind]
    if not chosen:
        raise SystemExit(f"no recorded calls of the task type {kind}")
    cell.mkdir(parents=True)
    recording = run_folder / RECORDING
    real = (recording / "program.txt").read_text(encoding="utf-8").strip()
    total = {
        "cost_usd": 0.0,
        "duration_ms": 0,
        "input": 0,
        "cache_read": 0,
        "cache_write": 0,
        "output": 0,
    }
    error = False
    for stamp in chosen:
        arguments = (recording / f"{stamp}-arguments.txt").read_text(encoding="utf-8").split("\n")
        arguments[arguments.index("--model") + 1] = MODELS[model]
        arguments[arguments.index("--effort") + 1] = effort
        before = recording / f"{stamp}-before"
        folder = cell / f"{stamp}-working-copy" if before.is_dir() else cell
        if before.is_dir():
            shutil.copytree(before, folder)
        job = (recording / f"{stamp}-job.txt").read_bytes()
        start = time.monotonic()
        done = subprocess.run([real, *arguments], input=job, capture_output=True, cwd=folder)
        (cell / f"{stamp}-answer.txt").write_bytes(done.stdout)
        (cell / f"{stamp}-errors.txt").write_bytes(done.stderr + f"\nrc={done.returncode}".encode())
        r = result(cell / f"{stamp}-answer.txt")
        print(
            f"{kind} {model}/{effort} call {stamp}: rc={done.returncode} {r['cost_usd']:.4f} $"
            f" {time.monotonic() - start:.0f} s output {r.get('output', 0)}",
            flush=True,
        )
        error = error or done.returncode != 0 or r["error"]
        for key in total:
            total[key] += r.get(key, 0)
    line = {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "task_type": kind,
        "model": model,
        "effort": effort,
        "repetition": repetition,
        "calls": len(chosen),
        "error": error,
        **total,
        "cell": str(cell),
    }
    with (run_folder / MEASUREMENTS).open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return line


def answer(cell: Path) -> str:
    """The answer of a cell as text: the replies of its calls, and the files a call with tools
    wrote into its working copy."""
    parts = []
    for file in sorted(cell.glob("*-answer.txt")):
        for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("{"):
                data = json.loads(line)
                if data.get("type") == "result":
                    parts.append(data.get("result") or "")
    for copy in sorted(cell.glob("*-working-copy")):
        for part in sorted(copy.glob("*.json")):
            parts.append(f"## {part.name}\n{part.read_text(encoding='utf-8')}")
    return "\n".join(parts)
