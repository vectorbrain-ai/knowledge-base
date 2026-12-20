"""Replacement for `claude`: predefine answers, play back from the recording, record calls."""

import json
import os
import shutil
import signal
import subprocess
import sys

import pytest

from tests.environment import replace_program, stand_in
from tests.environment.replace_program import Answer


def _call(program, *arguments, job="", folder=None, timeout=60):
    return subprocess.run(
        [str(program), *arguments],
        input=job.encode("utf-8"),
        capture_output=True,
        cwd=folder,
        timeout=timeout,
    )


def test_stand_in_answers_on_this_system(tmp_path):
    """The stand-in starts as a program of this system (`.cmd` under Windows, an
    executable file under Linux); return value and output come from the script."""
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    claude.preset(Answer(stdout="2.0.1 (Claude Code)", stderr="Hinweis ä", return_value=3))
    if sys.platform == "win32":
        assert claude.program.name == "claude.cmd"
    else:
        assert claude.program.name == "claude"
        assert os.access(claude.program, os.X_OK)
    result = subprocess.run([str(claude.program), "--version"], capture_output=True, timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (
        3,
        b"2.0.1 (Claude Code)",
        "Hinweis ä".encode(),
    )
    assert [a["arguments"] for a in claude.calls()] == [["--version"]]


def test_stand_in_with_a_path_outside_ascii(tmp_path):
    """Script and argument under a folder with umlauts (like a user name with umlauts)."""
    folder = tmp_path / "Grüße Ä"
    folder.mkdir()
    script = folder / "echo_arguments.py"
    script.write_text(
        "import json, sys\n"
        "sys.stdout.buffer.write(json.dumps(sys.argv[1:], ensure_ascii=False).encode('utf-8'))\n"
        "sys.exit(5)\n",
        encoding="utf-8",
    )
    program = stand_in.write(folder / "bin", "tool", script, str(folder))
    assert program.parent == folder / "bin"
    result = subprocess.run([str(program), "x y", "ö"], capture_output=True, timeout=60)
    assert result.returncode == 5, result.stderr
    assert json.loads(result.stdout.decode("utf-8")) == [str(folder), "x y", "ö"]


def test_answers_in_order_and_every_call_recorded(tmp_path):
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    claude.preset(
        Answer(stdout='{"result": "eins"}'),
        Answer(stdout="", stderr="API Error: 500", return_value=1),
    )
    tasks = tmp_path / "session"
    tasks.mkdir()

    first = _call(claude.program, "-p", "--model", "x y", job="Auftrag Ä1", folder=tasks)
    secondary = _call(claude.program, "-p", job="Auftrag 2")
    assert (first.returncode, first.stdout, first.stderr) == (0, b'{"result": "eins"}', b"")
    assert (secondary.returncode, secondary.stdout, secondary.stderr) == (1, b"", b"API Error: 500")

    calls = claude.calls()
    assert [a["arguments"] for a in calls] == [["-p", "--model", "x y"], ["-p"]]
    assert calls[0]["job"] == "Auftrag Ä1"
    assert calls[0]["work_dir"] == str(tasks)
    assert [a["answer"] for a in calls] == [0, 1]
    assert claude.open() == []


def test_call_without_a_matching_answer_fails_loudly(tmp_path):
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    claude.preset(Answer(stdout="one"))
    _call(claude.program)
    result = _call(claude.program, "-p", job="zu viel")
    assert result.returncode == replace_program.NONE_ANSWER
    assert b"keine passende Antwort" in result.stderr
    assert claude.calls()[-1]["answer"] is None


def test_answer_is_chosen_by_the_job(tmp_path):
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    claude.preset(
        Answer(stdout="Halle", if_job_contains="1370_Halle_Nord"),
        Answer(stdout="Kita", if_job_contains="1371_Kita"),
        Answer(stdout="sonst"),
    )
    assert _call(claude.program, job="Akte 1371_Kita_Sonnenweg").stdout == b"Kita"
    assert _call(claude.program, job="etwas anderes").stdout == b"sonst"
    assert _call(claude.program, job="Akte 1370_Halle_Nord").stdout == b"Halle"
    assert claude.open() == []


def test_answer_writes_and_deletes_files_in_the_work_dir(tmp_path):
    tasks = tmp_path / "session"
    (tasks / "old").mkdir(parents=True)
    (tasks / "old" / "rel_path.md").write_text("rel_path", encoding="utf-8")
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    claude.preset(
        Answer(
            stdout="finished",
            files={"result/Abschnitt.md": "# Stand\nneu\n", "image.bin": b"\x00\xff"},
            delete=["old/rel_path.md"],
        )
    )
    assert _call(claude.program, folder=tasks).returncode == 0
    assert (tasks / "result" / "Abschnitt.md").read_bytes() == b"# Stand\nneu\n"
    assert (tasks / "image.bin").read_bytes() == b"\x00\xff"
    assert not (tasks / "old" / "rel_path.md").exists()


def _recorded_create(folder, identifier, *, stdout, stderr, return_value, files, delete):
    """A call in the format of the recording (auftrag.txt, stdout.txt, aufruf.json, dateien)."""
    target = folder / identifier
    target.mkdir(parents=True)
    (target / "auftrag.txt").write_text("Auftrag", encoding="utf-8")
    (target / "stdout.txt").write_text(stdout, encoding="utf-8")
    for rel_path, content in files.items():
        file = target / "files" / rel_path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
    call = {
        "begin": "2030-01-01T22:00:00",
        "duration_s": 12.5,
        "arguments": ["-p", "--output-format", "json"],
        "work_dir": "C:\\irgendwo",
        "return_value": return_value,
        "stderr": stderr,
        "new": sorted(files),
        "change": [],
        "delete": delete,
    }
    (target / "call.json").write_text(json.dumps(call, ensure_ascii=False), encoding="utf-8")


def test_playback_from_the_recording(tmp_path):
    recorded = tmp_path / "recorded" / "ai"
    _recorded_create(
        recorded,
        "20300101-220000-000001-11",
        stdout='{"result": "Grundangaben … ä"}',
        stderr="",
        return_value=0,
        files={"Teile/Grundangaben.md": b"Grundangaben\n"},
        delete=["draft.md"],
    )
    _recorded_create(
        recorded,
        "20300101-220500-000002-12",
        stdout="",
        stderr="Prompt is too long",
        return_value=1,
        files={},
        delete=[],
    )
    answers = replace_program.recorded_load(recorded)
    assert [a.return_value for a in answers] == [0, 1]

    tasks = tmp_path / "session"
    tasks.mkdir()
    (tasks / "draft.md").write_text("Entwurf", encoding="utf-8")
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    claude.preset(*answers)

    first = _call(claude.program, "-p", folder=tasks)
    assert first.returncode == 0
    assert first.stdout.decode("utf-8") == '{"result": "Grundangaben … ä"}'
    assert (tasks / "Teile" / "Grundangaben.md").read_text(encoding="utf-8") == "Grundangaben\n"
    assert not (tasks / "draft.md").exists()

    secondary = _call(claude.program, "-p", folder=tasks)
    assert (secondary.returncode, secondary.stdout, secondary.stderr) == (
        1,
        b"",
        b"Prompt is too long",
    )


def test_single_call_from_the_recording(tmp_path):
    _recorded_create(tmp_path, "k", stdout="x", stderr="y", return_value=3, files={}, delete=[])
    answer = replace_program.from_recorded(tmp_path / "k")
    assert (answer.stdout, answer.stderr, answer.return_value) == ("x", "y", 3)


def test_missing_program_makes_the_start_raise(tmp_path):
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    claude.missing()
    with pytest.raises(OSError):
        _call(claude.program)


def test_hangs_with_child_process(tmp_path):
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    claude.preset(Answer(stdout="zu spät", stuck_s=120))
    process = subprocess.Popen(
        [str(claude.program)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=sys.platform != "win32",
    )
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(timeout=3)
        children = claude.child_processes()
        assert len(children) == 1
    finally:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=30)


def test_on_the_search_path(tmp_path, monkeypatch):
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    claude.on_path(monkeypatch)
    find = shutil.which("claude")
    assert find is not None
    assert find.lower() == str(claude.program).lower()


@pytest.mark.parametrize("only_then_missing", [False, True])
def test_absent_from_search_path_finds_no_real_one(tmp_path, monkeypatch, only_then_missing):
    # A "real" claude further down the search path; on the build machine the paid one is there.
    real = tmp_path / "real"
    real.mkdir()
    stand_in.write(real, "claude", replace_program.RUN, str(real))
    monkeypatch.setenv("PATH", os.environ.get("PATH", "") + os.pathsep + str(real))
    claude = replace_program.ReplaceProgram(tmp_path / "replace")
    if only_then_missing:
        claude.missing()
        claude.on_path(monkeypatch)
    else:
        claude.on_path(monkeypatch)
        claude.missing()
    assert shutil.which("claude") is None
    with pytest.raises(OSError):
        _call(claude.program)


def test_also_for_other_third_party_programs(tmp_path):
    pdftotext = replace_program.ReplaceProgram(tmp_path / "replace", name="pdftotext")
    assert pdftotext.program.name == ("pdftotext.cmd" if sys.platform == "win32" else "pdftotext")
    pdftotext.preset(Answer(return_value=0))
    result = _call(pdftotext.program, "a.pdf", "-")
    assert (result.returncode, result.stdout) == (0, b"")
