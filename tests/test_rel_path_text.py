"""Paths in foreign text: volume, absolute, spelling with `/` — pure computation, the same on every
operating system."""

import unicodedata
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
    ("text", "beneath"),
    [
        ("a/b.pdf", True),
        ("a\\b.pdf", True),
        ("a..b/c.pdf", True),
        ("../b.pdf", False),
        ("a\\..\\..\\b.pdf", False),
        ("C:\\a\\b.pdf", False),
        ("/a/b.pdf", False),
        ("\\\\rechner\\freigabe\\a.pdf", False),
        ("C:a.pdf", False),
        ("\\a.pdf", False),
        ("", False),
        (".", False),
    ],
)
def test_beneath(text, beneath):
    assert rel_path_text.beneath(text) is beneath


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


def test_normal_form_composes_and_keeps_case():
    decomposed = unicodedata.normalize("NFD", "Vergütung")
    assert decomposed != "Vergütung"
    assert rel_path_text.normal(decomposed) == "Vergütung"


@pytest.mark.parametrize("text", ["Vergütung", "VERGÜTUNG", "Straße", "ΐ", "ǰ"])
def test_comparable_is_equal_in_every_form_and_case(text):
    wanted = rel_path_text.comparable(text)
    assert unicodedata.is_normalized("NFC", wanted)
    for form in ("NFC", "NFD"):
        assert rel_path_text.comparable(unicodedata.normalize(form, text)) == wanted
    assert rel_path_text.comparable(text.upper()) == wanted


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("a:b?.pdf", "a_b_.pdf"),
        ('\x00<>:"/\\|?*\x1f', "_" * 11),
        ("  a b.pdf ", "a b.pdf"),
        ("a. .", "a"),
        (".profile", ".profile"),
        ("", ""),
        (" .. ", ""),
    ],
)
def test_file_name_replaces_what_no_file_name_can_carry(text, name):
    assert rel_path_text.file_name(text) == name


@pytest.mark.parametrize("extension", [".pdf", ""])
def test_file_name_cuts_a_long_name_before_its_extension(extension):
    name = rel_path_text.file_name("ä" * 300 + extension)
    assert name.strip("ä") == extension
    assert rel_path_text.NAME_MAX_BYTES - 1 <= len(name.encode()) <= rel_path_text.NAME_MAX_BYTES


def test_comparable_all_keeps_order_equal_and_empty_ones():
    texts = ["Pläne", "", unicodedata.normalize("NFD", "PLÄNE"), " A "]
    assert rel_path_text.comparable_all(texts) == ("pläne", "", "pläne", " a ")


def test_comparable_words_are_trimmed_each_once_and_never_empty():
    words = [" Pläne", "", unicodedata.normalize("NFD", "PLÄNE"), "  ", "A"]
    assert rel_path_text.comparable_words(words) == ("pläne", "a")


def test_no_file_access(tmp_path, monkeypatch):
    """Pure: the path does not exist, and the current folder plays no role."""
    monkeypatch.chdir(tmp_path)
    rel_path = "Z:\\gibt\\es\\nicht"
    assert rel_path_text.volume(rel_path) == "Z:"
    assert rel_path_text.absolute(rel_path)
    assert rel_path_text.with_slash(rel_path) == "Z:/gibt/es/nicht"
