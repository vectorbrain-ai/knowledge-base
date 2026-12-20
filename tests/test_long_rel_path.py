"""Tests for `base.long_rel_path`: the prefix for long paths, behind the `WINDOWS` switch."""

import sys

import pytest

from vbkb.base import files, long_rel_path

only_windows_drive = pytest.mark.skipif(sys.platform != "win32", reason="Laufwerksbuchstabe")


@only_windows_drive
def test_prefix_once_also_unc():
    assert long_rel_path.long(r"C:\Daten\a.pdf", windows=True) == r"\\?\C:\Daten\a.pdf"
    assert long_rel_path.long(r"\\?\C:\Daten\a.pdf", windows=True) == r"\\?\C:\Daten\a.pdf"
    assert (
        long_rel_path.long(r"\\server\share\a.pdf", windows=True) == r"\\?\UNC\server\share\a.pdf"
    )


def test_without_windows_unchanged():
    assert long_rel_path.long("/srv/daten/a.pdf", windows=False) == "/srv/daten/a.pdf"


def test_switch_is_read(monkeypatch):
    monkeypatch.setattr(long_rel_path, "WINDOWS", False)
    assert long_rel_path.long("relativ/a.pdf") == "relativ/a.pdf"


@only_windows_drive
def test_if_needed_only_for_a_long_path(monkeypatch):
    monkeypatch.setattr(long_rel_path, "WINDOWS", True)
    short = r"C:\Daten\a.pdf"
    long = "C:\\" + "\\".join(["Ordner_" + "x" * 20] * 10) + r"\a.pdf"
    assert long_rel_path.long_if_necessary(short) == short
    assert long_rel_path.long_if_necessary(long) == "\\\\?\\" + long
    monkeypatch.setattr(long_rel_path, "WINDOWS", False)
    assert long_rel_path.long_if_necessary(long) == long


def test_if_needed_without_windows_never(monkeypatch):
    monkeypatch.setattr(long_rel_path, "WINDOWS", False)
    long = "/" + "/".join(["Ordner_" + "x" * 20] * 10) + "/a.pdf"
    assert long_rel_path.long_if_necessary(long) == long


def test_files_long_gives_the_same_result():
    assert files.long(r"C:\Daten\a.pdf") == long_rel_path.long(r"C:\Daten\a.pdf")
