"""The replacement process itself: plays back the next matching answer from the script.

Call (from the `.cmd` file): `python -I replace_run.py <folder> <arguments …>`. The folder
holds `screenplay.json` (list of the answers), `consumed/<no.>` (answers given out,
created exclusively, so each only once even with simultaneous calls) and `calls/`
(one transcript per call). Standard library only.
"""

import base64
import itertools
import json
import os
import subprocess
import sys
import time
from pathlib import Path

NONE_ANSWER = 97


def _exclusive(path: Path) -> bool:
    try:
        with open(path, "x", encoding="utf-8"):
            return True
    except FileExistsError:
        return False


def _answer_take(folder: Path, job: str) -> tuple[int | None, dict | None]:
    screenplay = json.loads((folder / "screenplay.json").read_text(encoding="utf-8"))
    for number, answer in enumerate(screenplay):
        criterion = answer["if_job_contains"]
        if criterion and criterion not in job:
            continue
        if _exclusive(folder / "consumed" / str(number)):
            return number, answer
    return None, None


def _transcript_create(folder: Path) -> Path:
    for number in itertools.count(1):
        transcript = folder / "calls" / f"{number:05d}.json"
        if _exclusive(transcript):
            return transcript
    raise AssertionError("unreachable")


def main(argv: list[str]) -> int:
    folder = Path(argv[0])
    arguments = argv[1:]
    raw = b"" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.buffer.read()
    job = raw.decode("utf-8", errors="replace")
    number, answer = _answer_take(folder, job)

    transcript = {
        "arguments": arguments,
        "work_dir": os.getcwd(),
        "job": job,
        "answer": number,
        "child_pid": None,
    }
    child = None
    if answer is not None and answer["stuck_s"]:
        # A child that keeps the output open, like a hanging grandchild of the real program.
        child = subprocess.Popen(
            [sys.executable, "-I", "-c", f"import time; time.sleep({answer['stuck_s']})"],
            stdin=subprocess.DEVNULL,
            stdout=sys.stdout,
            stderr=sys.stderr,
        )
        transcript["child_pid"] = child.pid
    _transcript_create(folder).write_text(
        json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if answer is None:
        sys.stderr.write("Ersatzprogramm: keine passende Antwort im Drehbuch\n")
        return NONE_ANSWER
    if child is not None:
        time.sleep(answer["stuck_s"])

    for rel_path, content in answer["files"].items():
        file = Path.cwd() / rel_path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(base64.b64decode(content))
    for rel_path in answer["delete"]:
        (Path.cwd() / rel_path).unlink()

    sys.stdout.buffer.write(answer["stdout"].encode("utf-8"))
    sys.stdout.flush()
    sys.stderr.buffer.write(answer["stderr"].encode("utf-8"))
    sys.stderr.flush()
    return answer["return_value"]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
