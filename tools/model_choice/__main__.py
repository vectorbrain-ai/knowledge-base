"""Call of the model choice test. Return: 0 done, 1 a call failed, 2 wrong call."""

import argparse
import json
import sys
from pathlib import Path

from tools.model_choice import measure


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.model_choice",
        description="Replays the AI calls of one real run of a case with another model and "
        "effort. Every replay is a real AI session and counts against the quota.",
    )
    steps = parser.add_subparsers(dest="step", required=True)
    s = steps.add_parser("setup", help="create a test run folder for one case")
    s.add_argument("config", type=Path, help="the config of the company (only read)")
    s.add_argument("case", type=Path, help="the folder of the case on its volume (only read)")
    s.add_argument("run", type=Path, help="new folder for the test run")
    c = steps.add_parser("calls", help="list the recorded calls of the base run")
    c.add_argument("run", type=Path)
    r = steps.add_parser("replay", help="replay all calls of a task type with model and effort")
    r.add_argument("run", type=Path)
    r.add_argument("task_type", help="documents, key_facts, parties, initial_fill, ...")
    r.add_argument("model", choices=sorted(measure.MODELS))
    r.add_argument("effort", choices=measure.EFFORTS)
    r.add_argument("--repetition", default="1")
    a = steps.add_parser("answer", help="print the answer of a cell")
    a.add_argument("run", type=Path)
    a.add_argument("task_type")
    a.add_argument("cell", help="model-effort-repetition, e.g. haiku-low-1")
    t = steps.add_parser("table", help="cost and duration of all replayed cells")
    t.add_argument("run", type=Path)
    arguments = parser.parse_args(argv)

    if arguments.step == "setup":
        config = measure.setup(arguments.config, arguments.case, arguments.run)
        print(f"Test run folder: {arguments.run}\nBase run, until a round ends with 0 items:")
        print(f"  vbkb run --case <number> --config {config}")
        print(f"  vbkb ai-run --once --config {config}")
        return 0
    if arguments.step == "calls":
        print("\n".join(measure.overview(arguments.run)))
        return 0
    if arguments.step == "replay":
        line = measure.replay(
            arguments.run,
            arguments.task_type,
            arguments.model,
            arguments.effort,
            arguments.repetition,
        )
        return 1 if line["error"] else 0
    if arguments.step == "answer":
        cell = arguments.run / measure.CELLS / arguments.task_type / arguments.cell
        sys.stdout.reconfigure(encoding="utf-8")
        print(measure.answer(cell))
        return 0
    file = arguments.run / measure.MEASUREMENTS
    for text in file.read_text(encoding="utf-8").splitlines() if file.is_file() else []:
        d = json.loads(text)
        print(
            f"{d['task_type']:13} {d['model']:6} {d['effort']:6} #{d['repetition']}"
            f"  {d['cost_usd']:.3f} $  {d['duration_ms'] // 1000} s  output {d['output']}"
            f"{'  ERROR' if d['error'] else ''}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
