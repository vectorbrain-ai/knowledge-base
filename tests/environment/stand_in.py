"""A stand-in program for tests: a Python script, started like a program of this system.

`write(bin_folder, name, script, *arguments)` creates in `bin_folder` a program `name` that
runs `python -I -X utf8 <script> <arguments …> <arguments of the call …>` and passes on
standard input and output and the return value:

- Windows: `<name>.cmd`. ASCII; if a path lies outside ASCII (umlaut in the user name), UTF-8
  with `chcp 65001` (the console code page is restored afterwards).
- Linux: an executable `<name>` with `#!/bin/sh` and `exec`.

Returns the path of the program.
"""

import os
import shlex
import sys
from pathlib import Path

_WINDOWS = os.name == "nt"


def write(
    bin_folder: Path, name: str, script: Path, *arguments: str, python: str | None = None
) -> Path:
    bin_folder = Path(bin_folder)
    bin_folder.mkdir(parents=True, exist_ok=True)
    words = [python or sys.executable, "-I", "-X", "utf8", str(script), *arguments]
    if _WINDOWS:
        return _cmd(bin_folder / f"{name}.cmd", words)
    return _shell(bin_folder / name, words)


def _cmd_word(word: str) -> str:
    if '"' in word or "\r" in word or "\n" in word:
        raise ValueError(f"stand-in: not allowed in a .cmd call: {word!r}")
    return '"' + word.replace("%", "%%") + '"'


def _cmd(program: Path, words: list[str]) -> Path:
    call = " ".join(_cmd_word(w) for w in words) + " %*"
    try:
        content = f"@echo off\r\n{call}\r\nexit /b %ERRORLEVEL%\r\n".encode("ascii")
    except UnicodeEncodeError:
        # cmd.exe reads the file line by line in the console code page: switch to UTF-8
        # before the call line, restore afterwards.
        content = (
            "@echo off\r\n"
            "setlocal\r\n"
            'for /f "tokens=2 delims=:." %%c in (\'chcp\') do set "STAND_IN_CP=%%c"\r\n'
            "chcp 65001 >nul\r\n"
            f"{call}\r\n"
            'set "STAND_IN_RV=%ERRORLEVEL%"\r\n'
            "chcp %STAND_IN_CP% >nul\r\n"
            "exit /b %STAND_IN_RV%\r\n"
        ).encode()  # UTF-8
    program.write_bytes(content)
    return program


def _shell(program: Path, words: list[str]) -> Path:
    call = " ".join(shlex.quote(w) for w in words)
    program.write_bytes(f'#!/bin/sh\nexec {call} "$@"\n'.encode())
    program.chmod(0o755)
    return program
