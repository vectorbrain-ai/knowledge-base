"""Real processes: a small Python script plays Claude Code and opencode."""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import ai_run, workstation
from vbkb_mail.formats import MailError
from vbkb_mail.settings import Settings

SCHEMA = {
    "type": "object",
    "properties": {"text": {"type": "string"}},
    "required": ["text"],
}

FAKE = r"""
import json, os, subprocess, sys, time
from pathlib import Path

record = Path(os.environ["FAKE_RECORD"])
mode = os.environ["FAKE_MODE"]
if "session" in sys.argv:
    time.sleep(0.5)
    (record / "deleted.json").write_text(json.dumps(sys.argv[1:]), "utf-8")
    time.sleep(60 if mode == "hang_delete" else 0)
    sys.exit()
opencode = "run" in sys.argv
if mode == "deaf":
    sys.exit("does not read")
(record / "call.json").write_text(json.dumps({
    "args": sys.argv[1:],
    "prompt": sys.stdin.buffer.read().decode("utf-8"),
    "cwd": os.getcwd(),
    "files": {p.relative_to(".").as_posix(): p.read_text("utf-8")
              for p in Path(".").rglob("*") if p.is_file()},
}), "utf-8")
if mode == "child":
    code = "import sys, time\nwhile True:\n open(sys.argv[1], 'a').write('x'); time.sleep(0.05)"
    subprocess.Popen([sys.executable, "-c", code, str(record / "beat")])
if mode in ("hang", "child", "hang_delete"):
    time.sleep(60)
if mode == "retry":
    error = {"type": "provider.rate-limit", "status": 429, "message": "limit reached"}
    print(json.dumps({"type": "retry", "error": error}), flush=True)
    time.sleep(60)
if mode == "git":
    show = ["git", "rev-parse", "--show-toplevel"]
    (record / "root").write_bytes(subprocess.run(show, capture_output=True).stdout)
print("a warning", file=sys.stderr)
text = "no json" if mode == "broken" else '```json\n{"text": "Grüße"}\n```'
if opencode:
    for event in ({"type": "step_start"}, {"type": "text", "part": {"text": text}},
                  {"type": "step_finish", "part": {"reason": "stop"}}):
        print(json.dumps(event))
else:
    print(json.dumps({"result": text}))
"""


class Fake:
    def __init__(self, folder, monkeypatch):
        self.record = folder / "record"
        self.record.mkdir(parents=True)
        self.temp = folder / "temp"
        self.temp.mkdir()
        self._monkeypatch = monkeypatch
        script = folder / "fake.py"
        script.write_text(FAKE, "utf-8")
        # The `&` breaks an unquoted call through `cmd.exe`.
        programs = folder / "R&D programs"
        programs.mkdir()
        if os.name == "nt":
            self.program = programs / "ai.cmd"
            text = f'@"{sys.executable}" -X utf8 "{script}" %*\r\n'
        else:
            self.program = programs / "ai"
            text = f'#!/bin/sh\nexec "{sys.executable}" -X utf8 "{script}" "$@"\n'
        self.program.write_text(text, "utf-8", newline="")
        self.program.chmod(0o755)
        monkeypatch.setenv("FAKE_RECORD", str(self.record))
        monkeypatch.setattr(tempfile, "tempdir", str(self.temp))
        monkeypatch.setattr(workstation, "opencode_config", lambda: {})
        self.mode("good")

    def mode(self, name):
        self._monkeypatch.setenv("FAKE_MODE", name)

    def ask(self, ai, data=None, files=None, readable=()):
        settings = Settings(
            Path("mails"), Path("answers"), 30, ai=ai, ai_program=str(self.program), ai_model="m"
        )
        return ai_run.ask(settings, "The task", data or {}, SCHEMA, files or {}, list(readable))

    def call(self):
        return json.loads((self.record / "call.json").read_text("utf-8"))

    def wait_for(self, name):
        end = time.monotonic() + 20
        while not (self.record / name).exists():
            assert time.monotonic() < end
            time.sleep(0.02)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    ai_run.closed.clear()
    yield Fake(tmp_path, monkeypatch)
    ai_run.closed.clear()


both = pytest.mark.parametrize("ai", ["claude", "opencode"])


@both
def test_answer(fake, ai):
    before = threading.active_count()
    assert fake.ask(ai, {"mail": 'Grüße "50 %" & more\n%PATH%'}) == {"text": "Grüße"}
    call = fake.call()
    # The data go through standard input only, apart from the task.
    task, data = call["prompt"].split("\n\nThe data, as JSON:\n")
    assert task == "The task"
    assert json.JSONDecoder().raw_decode(data)[0] == {"mail": 'Grüße "50 %" & more\n%PATH%'}
    assert not [part for part in call["args"] if "Grüße" in part]
    assert list(fake.temp.iterdir()) == []
    assert threading.active_count() == before


@both
def test_ai_sees_numbered_copies_and_nothing_else(fake, ai, tmp_path):
    rules = tmp_path / "AGENTS.md"
    rules.write_text("rule", "utf-8")
    fake.ask(ai, files={3: rules})
    assert ai_run.file_name(3, "AGENTS.md") == "attachments/3_AGENTS.md"
    # The configuration of opencode with the login data is not in the working folder.
    files = fake.call()["files"]
    assert {name for name in files if not name.startswith(".git/")} == {"attachments/3_AGENTS.md"}
    assert files["attachments/3_AGENTS.md"] == "rule"
    assert rules.read_text("utf-8") == "rule"


def test_working_folder_is_a_git_project_of_its_own(fake, tmp_path):
    """opencode may read the whole Git project around its working folder, and the folder for
    temporary files can lie in one: under Windows, when the home folder is kept in Git."""
    git = shutil.which("git")
    if not git:
        pytest.skip("needs git")
    subprocess.run([git, "init", "-q", str(tmp_path)], check=True)
    fake.mode("git")
    fake.ask("opencode")
    root = (fake.record / "root").read_text("utf-8").strip()
    assert Path(root) == Path(fake.call()["cwd"])


def test_working_folder_is_resolved(fake):
    fake.ask("claude")
    cwd = Path(fake.call()["cwd"])
    assert cwd == Path(os.path.realpath(fake.temp)) / cwd.parent.name / "work"


def test_arguments_survive_the_call(fake, tmp_path):
    readable = [tmp_path / "R&D (50%) ^x", tmp_path / "with space", Path(tmp_path.anchor)]
    fake.ask("claude", readable=readable)
    args = fake.call()["args"]
    assert args[args.index("--add-dir") + 1 :] == [str(path) for path in readable]
    assert args[args.index("--setting-sources") + 1] == ""


def test_only_batch_files_get_a_command_line_of_their_own():
    assert ai_run._command_line(["claude.exe", '{"a": 1}']) == ["claude.exe", '{"a": 1}']
    assert ai_run._command_line(["a b.cmd", "x&y", "Z:\\", ""]) == '"a b.cmd" "x&y" "Z:\\\\" ""'


@both
def test_closed_ends_the_whole_tree(fake, ai):
    fake.mode("child")
    before = threading.active_count()
    caught = []

    def ask():
        try:
            fake.ask(ai)
        except MailError as error:
            caught.append(error.code)

    thread = threading.Thread(target=ask)
    thread.start()
    fake.wait_for("beat")
    ai_run.closed.set()
    thread.join(20)
    assert caught == ["ai_cancelled"]
    size = (fake.record / "beat").stat().st_size
    time.sleep(0.4)
    assert (fake.record / "beat").stat().st_size == size
    assert list(fake.temp.iterdir()) == []
    assert threading.active_count() == before
    assert (fake.record / "deleted.json").exists() == (ai == "opencode")


@both
def test_deadline(fake, ai, monkeypatch):
    fake.mode("hang")
    monkeypatch.setattr(ai_run, "DEADLINE_S", 1)
    with pytest.raises(MailError, match="ai_timeout"):
        fake.ask(ai)
    assert list(fake.temp.iterdir()) == []


@both
def test_closed_before_the_start(fake, ai):
    ai_run.closed.set()
    with pytest.raises(MailError, match="ai_cancelled"):
        fake.ask(ai)
    # Also no session to delete.
    assert list(fake.record.iterdir()) == []
    assert list(fake.temp.iterdir()) == []


def test_limit_ends_the_run_at_once_and_the_session_goes(fake):
    fake.mode("retry")
    start = time.monotonic()
    with pytest.raises(MailError) as caught:
        fake.ask("opencode")
    assert caught.value.values == {"reason": "429 limit reached"}
    assert time.monotonic() - start < 30
    args = fake.call()["args"]
    session = args[args.index("--session") + 1]
    deleted = json.loads((fake.record / "deleted.json").read_text("utf-8"))
    assert deleted == ["--standalone", "session", "delete", session]


def test_hanging_delete_is_ended(fake, monkeypatch):
    monkeypatch.setattr(ai_run, "DEADLINE_S", 1)
    monkeypatch.setattr(ai_run.ai_opencode, "CLEANUP_S", 1)
    fake.mode("hang_delete")
    start = time.monotonic()
    with pytest.raises(MailError, match="ai_timeout"):
        fake.ask("opencode")
    assert time.monotonic() - start < 30
    assert (fake.record / "deleted.json").exists()
    assert list(fake.temp.iterdir()) == []


@both
def test_unusable_answer(fake, ai):
    fake.mode("broken")
    with pytest.raises(MailError) as caught:
        fake.ask(ai)
    assert (caught.value.code, caught.value.values) == ("ai_failed", {"reason": "no json"})
    assert list(fake.temp.iterdir()) == []


def test_program_that_does_not_read_its_input(fake):
    fake.mode("deaf")
    with pytest.raises(MailError) as caught:
        fake.ask("claude", {"mail": "x" * 1_000_000})
    assert caught.value.values == {"reason": "does not read"}


def test_missing_attachment(fake, tmp_path):
    with pytest.raises(MailError, match="ai_failed"):
        fake.ask("claude", files={1: tmp_path / "gone.pdf"})
    assert list(fake.temp.iterdir()) == []


@pytest.mark.parametrize("program", ["", "gone"])
@pytest.mark.parametrize(("ai", "name"), [("claude", "Claude Code"), ("opencode", "opencode")])
def test_missing_program(fake, tmp_path, ai, name, program):
    fake.program = program and tmp_path / program
    with pytest.raises(MailError) as caught:
        fake.ask(ai)
    assert (caught.value.code, caught.value.values) == ("ai_missing", {"program": name})


def test_leftovers_of_ended_helpers_go(fake):
    old, new, other = (fake.temp / name for name in ("vbkb-mail-ai-1", "vbkb-mail-ai-2", "other"))
    for folder in (old, new, other):
        folder.mkdir()
    for folder in (old, other):
        os.utime(folder, (0, 0))
    fake.ask("claude")
    assert sorted(fake.temp.iterdir()) == sorted([new, other])


def test_leftover_that_vanishes_meanwhile_does_not_keep_the_others(fake, monkeypatch):
    old = fake.temp / "vbkb-mail-ai-2"
    old.mkdir()
    os.utime(old, (0, 0))
    gone = fake.temp / "vbkb-mail-ai-1"
    monkeypatch.setattr(ai_run.Path, "glob", lambda *_: iter([gone, old]))
    ai_run._remove_leftovers()
    assert not old.exists()


def test_linux_ends_the_process_group(monkeypatch):
    killed = []

    class Process:
        pid = 4711

        def wait(self):
            killed.append("waited")

    monkeypatch.setattr(ai_run.os, "name", "posix")
    monkeypatch.setattr(ai_run.signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(
        ai_run.os, "killpg", lambda pid, number: killed.append((pid, number)), raising=False
    )
    assert ai_run._own_group() == {"start_new_session": True}
    ai_run._stop(Process())
    monkeypatch.undo()
    assert killed == [(4711, 9), "waited"]


@pytest.mark.skipif(os.name == "nt", reason="process groups")
def test_what_the_program_left_running_ends_with_it(tmp_path):
    code = "import subprocess; print(subprocess.Popen(['sleep', '60']).pid)"
    output, _ = ai_run._run(tmp_path, time.monotonic() + 20, [sys.executable, "-c", code])
    time.sleep(0.2)
    state = subprocess.run(["ps", "-o", "stat=", "-p", output.strip()], capture_output=True)
    assert state.stdout.strip()[:1] in (b"", b"Z")
    assert signal.SIGKILL
