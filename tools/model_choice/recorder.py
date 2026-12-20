"""Stands in for the program `claude` during the base run of the model choice test.

Records every call next to itself — the job (standard input), the arguments, the working folder
and the answer — and passes it on to the real program unchanged. A call with tools also gets a
copy of its working folder from before the call, so it can be replayed with the same input.
Only the standard library; started by the wrapper `claude.cmd` / `claude` in the same folder.
"""

import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(arguments: list[str]) -> int:
    real = (HERE / "program.txt").read_text(encoding="utf-8").strip()
    stamp = time.strftime("%H%M%S")
    while (HERE / f"{stamp}-job.txt").exists():  # two calls in the same second
        time.sleep(1)
        stamp = time.strftime("%H%M%S")
    job = sys.stdin.buffer.read()
    (HERE / f"{stamp}-job.txt").write_bytes(job)
    (HERE / f"{stamp}-arguments.txt").write_text("\n".join(arguments), encoding="utf-8")
    (HERE / f"{stamp}-folder.txt").write_text(str(Path.cwd()), encoding="utf-8")
    if "--tools" in arguments:
        index = arguments.index("--tools") + 1
        if index < len(arguments) and arguments[index]:
            shutil.copytree(Path.cwd(), HERE / f"{stamp}-before")
    result = subprocess.run([real, *arguments], input=job, capture_output=True)
    (HERE / f"{stamp}-answer.txt").write_bytes(result.stdout)
    (HERE / f"{stamp}-errors.txt").write_bytes(result.stderr + f"\nrc={result.returncode}".encode())
    sys.stdout.buffer.write(result.stdout)
    sys.stderr.buffer.write(result.stderr)
    return result.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
