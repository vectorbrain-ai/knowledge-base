"""Runs the AI once in the background. It can read the given folders and nothing else."""

import functools
import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

from . import ai_claude, ai_form, ai_opencode
from .formats import MailError
from .settings import Settings

DEADLINE_S = 120
FOLDER_PREFIX = "vbkb-mail-ai-"
LEFTOVER_S = 3600

# Set when Thunderbird closes the connection: the window is gone, nobody waits for the answer.
closed = threading.Event()


def file_name(number: int, name: str) -> str:
    """What an attachment is called in the working folder of the AI. The number in front keeps a
    file like `AGENTS.md` from being loaded as a rule."""
    return f"attachments/{number}_{name}"


def ask(
    settings: Settings,
    task: str,
    data: dict,
    schema: dict,
    files: dict[int, Path],
    readable: list[Path],
) -> dict:
    """The answer to `task`, in the form of `schema`. `data` goes in as JSON, apart from the task.

    The AI finds copies of `files` in its working folder under `file_name(number, path.name)`.
    """
    end = time.monotonic() + DEADLINE_S
    if settings.ai == "opencode":
        product, connector = "opencode", ai_opencode
    else:
        product, connector = "Claude Code", ai_claude
    program = shutil.which(settings.ai_program) if settings.ai_program else None
    if program is None:
        raise MailError("ai_missing", program=product)

    prompt = f"{task}\n\nThe data, as JSON:\n{json.dumps(data, ensure_ascii=False, indent=1)}"
    _remove_leftovers()
    folder = None
    try:
        # Resolved: a short name like `ACER~1` would not match the folder the AI may read.
        folder = Path(os.path.realpath(tempfile.mkdtemp(prefix=FOLDER_PREFIX)))
        # Next to each other: the AI must not see what a connector keeps in `private`.
        work, private = folder / "work", folder / "private"
        (work / "attachments").mkdir(parents=True)
        private.mkdir()
        for number, path in files.items():
            shutil.copyfile(path, work / file_name(number, path.name))
        if closed.is_set():
            raise MailError("ai_cancelled")
        answer = connector.answer(
            functools.partial(_run, work, end),
            program,
            settings.ai_model,
            prompt,
            schema,
            work,
            private,
            [os.path.abspath(path) for path in readable],
        )
    except OSError as error:
        raise MailError("ai_failed", reason=ai_form.short(str(error))) from None
    finally:
        if folder is not None:
            _remove(folder)
    return ai_form.checked(answer, schema)


def _run(
    work: Path,
    end: float,
    command: list[str],
    prompt: str = "",
    environment: dict[str, str] | None = None,
    enough: Callable[[bytes], bool] | None = None,
    cleanup_s: float | None = None,
) -> tuple[str, str]:
    """Output and error output of the program. `enough` sees each line of the output and can end
    the run. With `cleanup_s` the run has its own deadline and goes on after `closed`."""
    if cleanup_s is not None:
        end = time.monotonic() + cleanup_s
    process = subprocess.Popen(
        _command_line(command),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=work,
        env=environment,
        **_own_group(),
    )
    output: list[bytes] = []
    errors: list[bytes] = []
    done = threading.Event()

    def write() -> None:
        # A program that stops early breaks the pipe; its output says why.
        try:
            with process.stdin as stream:
                stream.write(prompt.encode("utf-8", "replace"))
        except OSError:
            pass

    def read() -> None:
        with process.stdout as stream:
            for line in stream:
                output.append(line)
                if enough and enough(line):
                    done.set()

    def read_errors() -> None:
        with process.stderr as stream:
            errors.extend(stream)

    threads = [threading.Thread(target=t, daemon=True) for t in (write, read, read_errors)]
    for thread in threads:
        thread.start()
    try:
        while not done.is_set():
            try:
                process.wait(0.1)
                break
            except subprocess.TimeoutExpired:
                pass
            if cleanup_s is None and closed.is_set():
                raise MailError("ai_cancelled")
            if time.monotonic() > end:
                raise MailError("ai_timeout")
    finally:
        _stop(process)
        for thread in threads:
            thread.join(5)
    return b"".join(output).decode("utf-8", "replace"), b"".join(errors).decode("utf-8", "replace")


def _command_line(command: list[str]) -> list[str] | str:
    """npm installs `.cmd` files, and those run through `cmd.exe`: there an `&` in a path is only
    safe inside quotes, which `subprocess` sets for spaces only."""
    if not ai_form.is_batch(command[0]):
        return command
    # A backslash before the closing quote would escape it.
    return " ".join(f'"{part}\\"' if part.endswith("\\") else f'"{part}"' for part in command)


def _own_group() -> dict:
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def _stop(process: subprocess.Popen) -> None:
    """Ends the program with everything it started."""
    if os.name != "nt":
        # Also after a normal end: something it started may still run.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass
    elif process.poll() is None:
        try:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
        process.kill()
    process.wait()


def _remove(folder: Path) -> None:
    # Windows holds a folder for a moment after the program in it was ended.
    for _ in range(10):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.2)


def _remove_leftovers() -> None:
    """Folders of runs that could not clean up: Thunderbird ends the helper soon after the
    connection is closed."""
    for folder in Path(tempfile.gettempdir()).glob(FOLDER_PREFIX + "*"):
        try:
            if time.time() - folder.stat().st_mtime > LEFTOVER_S:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            # Another run was faster.
            pass
