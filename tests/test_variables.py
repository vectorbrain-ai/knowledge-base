"""Tests of `variables`: `%NAME%` is resolved on both systems, everything else stays literal."""

from vbkb.base import variables


def test_known_variable(monkeypatch):
    monkeypatch.setenv("VBKB_T", "/x")
    assert variables.expand("%VBKB_T%/a") == "/x/a"


def test_unknown_variable_stays(monkeypatch):
    monkeypatch.delenv("GIBTSNICHT", raising=False)
    assert variables.expand("%GIBTSNICHT%/a") == "%GIBTSNICHT%/a"


def test_dollar_is_not_expanded(monkeypatch):
    monkeypatch.setenv("HOME", "/home/someone")
    assert variables.expand("$HOME/a") == "$HOME/a"
    assert variables.expand("${HOME}/a") == "${HOME}/a"


def test_two_percent_without_name():
    assert variables.expand("a%%b") == "a%%b"


def test_several_variables_and_unknown_between(monkeypatch):
    monkeypatch.setenv("VBKB_T", "/x")
    monkeypatch.delenv("GIBTSNICHT", raising=False)
    assert variables.expand("%VBKB_T%/%GIBTSNICHT%/%VBKB_T%") == "/x/%GIBTSNICHT%//x"
