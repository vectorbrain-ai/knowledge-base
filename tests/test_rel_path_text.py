"""Paths in foreign text: volume, absolute, spelling with `/` — pure computation, the same on every
operating system."""

from pathlib import Path

import pytest

from vbkb.base import rel_path_text

VBKB = Path(__file__).resolve().parents[1] / "vbkb"


def test_windows_paths_only_in_base():
    """Watcher: Windows path computation lives only in the base (operating system only in the base);
    otherwise it goes through `rel_path_text`."""
    outside = [
        file.relative_to(VBKB).as_posix()
        for file in VBKB.rglob("*.py")
        if file.parent.name != "base" and "PureWindowsPath" in file.read_text(encoding="utf-8")
    ]
    assert outside == []


@pytest.mark.parametrize(
    ("text", "volume"),
    [
        ("C:\\a\\b", "C:"),
        ("c:/a", "c:"),
        ("C:a", "C:"),
        ("\\\\rechner\\freigabe\\a", "\\\\rechner\\freigabe"),
        ("//rechner/freigabe/a", "\\\\rechner\\freigabe"),
        ("a\\b", ""),
        ("/a/b", ""),
        ("", ""),
    ],
)
def test_volume(text, volume):
    assert rel_path_text.volume(text) == volume


@pytest.mark.parametrize(
    ("text", "network_path"),
    [
        ("\\\\rechner\\freigabe\\a", True),
        ("//rechner/freigabe", True),
        ("C:\\a", False),
        ("a\\b", False),
        ("", False),
    ],
)
def test_network_path(text, network_path):
    assert rel_path_text.network_path(text) is network_path


@pytest.mark.parametrize(
    ("text", "absolute"),
    [
        ("C:\\a", True),
        ("C:/a", True),
        ("\\\\rechner\\freigabe\\a", True),
        ("/a/b", True),
        ("C:a", False),
        ("a/b", False),
        ("vorlagen\\{tag}.md", False),
        ("", False),
    ],
)
def test_absolute(text, absolute):
    assert rel_path_text.absolute(text) is absolute


@pytest.mark.parametrize(
    ("text", "shape"),
    [
        ("C:\\a\\b", "C:/a/b"),
        ("\\\\rechner\\freigabe\\a", "//rechner/freigabe/a"),
        ("a\\b", "a/b"),
        ("/a/b", "/a/b"),
    ],
)
def test_with_slash(text, shape):
    assert rel_path_text.with_slash(text) == shape


def test_no_file_access(tmp_path, monkeypatch):
    """Pure: the path does not exist, and the current folder plays no role."""
    monkeypatch.chdir(tmp_path)
    rel_path = "Z:\\gibt\\es\\nicht"
    assert rel_path_text.volume(rel_path) == "Z:"
    assert rel_path_text.absolute(rel_path)
    assert rel_path_text.with_slash(rel_path) == "Z:/gibt/es/nicht"
