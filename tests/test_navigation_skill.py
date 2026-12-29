"""The navigation skill: its scripts name what came into a case folder after the last reading.

The index is written by the program itself, in every language.
"""

import ctypes
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from vbkb.render import document_index, wording

ASSETS = Path(__file__).resolve().parents[1] / "skills" / "vbkb-navigation" / "assets"
# The one for Linux runs on any system.
SCRIPTS = ["new_files.ps1", "new_files.py"] if sys.platform == "win32" else ["new_files.py"]
LONG_AGO = datetime(2020, 1, 1)


def _index(target: Path, as_of: datetime, names: list[str]) -> Path:
    """The lines of the program itself; the names stand in the root folder or a subfolder."""
    folders: dict[str, list[str]] = {}
    for rel_path in names:
        folder, _, name = rel_path.rpartition("/")
        folders.setdefault(folder, []).append(name)
    head = wording.text("document_index.state", time=as_of.strftime("%Y-%m-%dT%H:%M:%S"))
    blocks = [f"# x\n\n{head}"]
    for folder, items in folders.items():
        lines = "\n".join(f"- {name} — PDF · 2020-01-01 · letter, plan" for name in items)
        blocks.append(f"## {folder or document_index.stem_folder()}\n{lines}")
    target.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
    return target


def _file(path: Path, changed: datetime | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    if changed:
        os.utime(path, (changed.timestamp(), changed.timestamp()))


def _created(path: Path, when: datetime) -> None:
    """Sets the time of creation (Windows only)."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.CreateFileW(str(path), 0x100, 7, None, 3, 0, None))
    ticks = ctypes.c_ulonglong(int(when.timestamp() * 10_000_000) + 116_444_736_000_000_000)
    good = kernel.SetFileTime(handle, ctypes.byref(ticks), None, None)
    kernel.CloseHandle(handle)
    assert good, ctypes.get_last_error()


def _age(folder: Path) -> None:
    for path in [folder, *(p for p in folder.rglob("*") if p.is_dir())]:
        os.utime(path, (LONG_AGO.timestamp(), LONG_AGO.timestamp()))


def _run(script: str, index: Path, folder: Path) -> subprocess.CompletedProcess:
    if script.endswith(".ps1"):
        command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    else:
        command = [sys.executable, "-X", "utf8"]
    return subprocess.run(
        [*command, str(ASSETS / script), str(index), str(folder)],
        capture_output=True,
        timeout=60,
        check=False,
    )


def _found(result: subprocess.CompletedProcess) -> set[tuple[str, str]]:
    assert result.returncode == 0, result.stderr
    lines = [line.split(" · ") for line in result.stdout.decode("utf-8").splitlines()]
    return {(line[0], line[2]) for line in lines if len(line) == 3}


@pytest.mark.parametrize("script", SCRIPTS)
def test_new_and_changed_files_are_named(tmp_path, script):
    folder = tmp_path / "4711 Größe [a]"
    _file(folder / "old.pdf", LONG_AGO)
    _file(folder / "Sub ü" / "Changed ü.pdf")
    _file(folder / "Sub ü" / "New.pdf")
    _file(folder / "Sub ü" / "~$New.docx")
    _file(folder / "Deep" / "er" / "plan [1].pdf")
    # Listed only in another folder, and as the end of another name.
    _file(folder / "Deep" / "old.pdf")
    index = _index(
        tmp_path / "_Document_Index.md",
        datetime.now() - timedelta(hours=1),
        ["old.pdf", "Sub ü/changed ü.pdf", "Deep/very old.pdf"],
    )

    assert _found(_run(script, index, folder)) == {
        ("changed", "Sub ü/Changed ü.pdf"),
        ("new", "Sub ü/New.pdf"),
        ("new", "Deep/er/plan [1].pdf"),
        ("new", "Deep/old.pdf"),
    }


@pytest.mark.skipif(sys.platform != "win32", reason="Linux does not let the time be set")
@pytest.mark.parametrize("script", SCRIPTS)
def test_a_file_there_for_days_is_only_missing(tmp_path, script):
    """Moved in five days ago, last read ten days ago: probably excluded."""
    folder = tmp_path / "case"
    _file(folder / "listed.pdf", LONG_AGO)
    index = _index(tmp_path / "i.md", datetime.now() - timedelta(days=10), ["listed.pdf"])
    came = datetime.now() - timedelta(days=5)
    _file(folder / "private.pdf", came)
    _created(folder / "private.pdf", came)

    assert _found(_run(script, index, folder)) == {("missing", "private.pdf")}


@pytest.mark.parametrize("language", ["de", "en", "es"])
@pytest.mark.parametrize("script", SCRIPTS)
def test_nothing_new_in_every_language(tmp_path, script, language):
    folder = tmp_path / "case"
    _file(folder / "a.pdf", LONG_AGO)
    _file(folder / "not listed.jpg", LONG_AGO)
    _age(folder)
    wording.use(language)
    index = _index(tmp_path / "i.md", datetime.now() + timedelta(hours=1), ["a.pdf"])

    result = _run(script, index, folder)

    assert _found(result) == set()
    assert b"nothing new" in result.stdout


@pytest.mark.parametrize("script", SCRIPTS)
def test_an_unreachable_folder_is_an_error(tmp_path, script):
    index = _index(tmp_path / "i.md", datetime.now(), ["a.pdf"])

    assert _run(script, index, tmp_path / "gone").returncode != 0
