"""Gemeinsam für alle Tests: die Erwartungen der Tests sind deutsch, darum läuft jeder Test mit
der Sprache `de`; danach gilt wieder die Vorgabe `en`. Außerhalb von Windows ist `HOME` leer
(`_home_without_programs`)."""

import os

import pytest

from vbkb.base import catalog


@pytest.fixture(autouse=True)
def _home_without_programs(tmp_path_factory, monkeypatch):
    """Outside Windows every test has an empty `HOME`: the Linux default of the Claude program
    (`%HOME%/.local/bin/claude`) must never reach the real one — a paid session. A test that
    wants the stand-in puts it there (`replace_program.on_path`)."""
    if os.name != "nt":
        monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))


@pytest.fixture(autouse=True)
def _language_de():
    catalog.use("de")
    yield
    catalog.use("en")
