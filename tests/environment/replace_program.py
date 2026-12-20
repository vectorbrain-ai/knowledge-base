"""Replacement for `claude` and other external programs, as a real process.

`ReplaceProgram(folder)` creates the stand-in `folder/bin/claude` (`claude.cmd` under Windows,
see `stand_in`). Whoever starts the program (via the
path `bin` or, after `on_path`, via the name) gets the next matching answer from the script
(`preset`): output, error output, return value, files in the work directory of the call,
on request only after a wait with a child process that keeps the output open. Without a
matching answer the call ends with `NONE_ANSWER`.

Answers come by hand (`Answer(...)`) or from the recording of the capture (`from_recorded`,
`recorded_load`): one folder per call with `stdout.txt`, `call.json` (`return_value`, `stderr`,
`delete` …) and `files/` (newly created or changed files under the work directory).

Every call is recorded (`calls()`): arguments, work directory, job (stdin), number of the
answer.
"""

import base64
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from tests.environment import replace_run, stand_in

NONE_ANSWER = replace_run.NONE_ANSWER
RUN = Path(replace_run.__file__).resolve()
# Links in `$HOME/.local/bin` made by `on_path` (outside Windows) — only these may be replaced.
_OWN_LINKS: set[Path] = set()


@dataclass
class Answer:
    stdout: str = ""
    stderr: str = ""
    return_value: int = 0
    # path relative to the work directory of the call: content
    files: dict[str, str | bytes] = field(default_factory=dict)
    delete: list[str] = field(default_factory=list)
    # Empty: matches every job; otherwise only if the job contains this text.
    if_job_contains: str = ""
    # Hang for this many seconds (with a child process) before answering.
    stuck_s: float = 0

    def as_entry(self) -> dict:
        files = {
            rel_path: base64.b64encode(
                content.encode("utf-8") if isinstance(content, str) else content
            ).decode("ascii")
            for rel_path, content in self.files.items()
        }
        return {
            "stdout": self.stdout,
            "stderr": self.stderr,
            "return_value": self.return_value,
            "files": files,
            "delete": list(self.delete),
            "if_job_contains": self.if_job_contains,
            "stuck_s": self.stuck_s,
        }


def from_recorded(folder: Path) -> Answer:
    """A recorded call as an answer."""
    call = json.loads((folder / "call.json").read_text(encoding="utf-8"))
    file_folder = folder / "files"
    files: dict[str, str | bytes] = {}
    if file_folder.is_dir():
        for file in sorted(file_folder.rglob("*")):
            if file.is_file():
                files[file.relative_to(file_folder).as_posix()] = file.read_bytes()
    return Answer(
        stdout=(folder / "stdout.txt").read_text(encoding="utf-8"),
        stderr=call["stderr"],
        return_value=call["return_value"],
        files=files,
        delete=list(call["delete"]),
    )


def recorded_load(root: Path) -> list[Answer]:
    """All calls of a recording in the order of their identifier (which begins with the time)."""
    return [
        from_recorded(folder)
        for folder in sorted(root.iterdir())
        if (folder / "call.json").is_file()
    ]


class ReplaceProgram:
    def __init__(self, folder: Path, *, name: str = "claude") -> None:
        self.folder = folder
        self.name = name
        self._monkeypatch: pytest.MonkeyPatch | None = None
        self.bin = folder / "bin"
        for under in (self.bin, folder / "calls", folder / "consumed"):
            under.mkdir(parents=True)
        self.program = stand_in.write(self.bin, name, RUN, str(folder))
        self.preset()

    def preset(self, *answers: Answer) -> None:
        """Replaces the script; all answers are free again."""
        entries = [answer.as_entry() for answer in answers]
        (self.folder / "screenplay.json").write_text(
            json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        for mark in (self.folder / "consumed").iterdir():
            mark.unlink()

    def calls(self) -> list[dict]:
        return [
            json.loads(file.read_text(encoding="utf-8"))
            for file in sorted((self.folder / "calls").iterdir())
        ]

    def open(self) -> list[int]:
        """Numbers of the answers that no call has received yet."""
        screenplay = json.loads((self.folder / "screenplay.json").read_text(encoding="utf-8"))
        consumed = {int(m.name) for m in (self.folder / "consumed").iterdir()}
        return [number for number in range(len(screenplay)) if number not in consumed]

    def child_processes(self) -> list[int]:
        return [a["child_pid"] for a in self.calls() if a["child_pid"] is not None]

    def missing(self) -> None:
        """The program is not there: every start raises `OSError`, the search by name
        finds nothing (see `on_path`)."""
        self.program.unlink()
        if self._monkeypatch is not None:
            self._search_path_set()

    def on_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Replacement at the front of the search path. If it is missing (`missing`), the folders
        containing a real program of this name drop out too — otherwise the search by name would
        find the real one, for `claude` a paid session. Outside Windows a link to the replacement
        also goes to `$HOME/.local/bin` — there the Linux default `%HOME%/.local/bin/claude`
        looks. `HOME` is the empty one of the test (`conftest`); something already lying there
        is never replaced (it could be the real program) — except a link an earlier replacement
        made there (a test with two replacements of one name). Applies until the end of the
        test."""
        self._monkeypatch = monkeypatch
        if os.name != "nt":
            link = Path(os.environ["HOME"]) / ".local" / "bin" / self.name
            if link in _OWN_LINKS and link.is_symlink():
                link.unlink()
            elif link.exists() or link.is_symlink():
                raise RuntimeError(f"{link} exists already — HOME is not the empty one of the test")
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(self.program)
            _OWN_LINKS.add(link)
        self._search_path_set()

    def _search_path_set(self) -> None:
        folder = [o for o in os.environ.get("PATH", "").split(os.pathsep) if o != str(self.bin)]
        if not self.program.exists():
            folder = [o for o in folder if not self._located_in(o)]
        self._monkeypatch.setenv("PATH", os.pathsep.join([str(self.bin), *folder]))

    def _located_in(self, folder: str) -> bool:
        extensions = ["", *os.environ.get("PATHEXT", "").split(os.pathsep)]
        return any(os.path.isfile(os.path.join(folder, self.name + e)) for e in extensions)
