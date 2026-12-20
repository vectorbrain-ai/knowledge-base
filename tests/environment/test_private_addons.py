"""The bridge `tests.environment.private_addons` reads the rules for add-ons from extra folders
from the file named in `VBKB_EXTRA_ADDON_RULES`; without the variable everything is empty."""

import importlib
import os
import re
from pathlib import Path

import pytest

import vbkb.addons
from tests.environment import private_addons

VARIABLE = "VBKB_EXTRA_ADDON_RULES"


@pytest.fixture
def reload_bridge(monkeypatch):
    """Reloads the bridge after the test changed the variable, and once more at the end, so the
    other tests see it as the run started."""
    yield lambda: importlib.reload(private_addons)
    monkeypatch.undo()
    importlib.reload(private_addons)


def test_without_variable_everything_is_empty(monkeypatch, reload_bridge):
    monkeypatch.delenv(VARIABLE, raising=False)
    bridge = reload_bridge()
    assert bridge.ADDONS == frozenset()
    assert bridge.NOT_ENGLISH == frozenset()
    assert bridge.ADDON_RELEASE == {}
    assert bridge.ONLY_FROM == {}
    assert bridge.LEDGER_WRITER == frozenset()


def test_variable_loads_rules_file(tmp_path, monkeypatch, reload_bridge):
    rules = tmp_path / "rules.py"
    rules.write_text(
        'ADDONS = frozenset({"extra_demo"})\n'
        "NOT_ENGLISH = frozenset()\n"
        'ADDON_RELEASE = {"addons.extra_demo": frozenset({"base"})}\n'
        "ONLY_FROM = {}\n"
        "LEDGER_WRITER = frozenset()\n",
        encoding="utf-8",
    )
    monkeypatch.setenv(VARIABLE, str(rules))
    bridge = reload_bridge()
    assert bridge.ADDONS == {"extra_demo"}
    assert bridge.ADDON_RELEASE == {"addons.extra_demo": frozenset({"base"})}


def test_addon_folders_are_the_own_one_then_the_extra_folders(tmp_path, monkeypatch):
    """The folders the add-ons come from, as `vbkb.addons` builds its search path on import: the
    own folder first, then the valid extra folders of `VBKB_ADDON_PATHS`, each once."""
    own = Path(vbkb.addons.__file__).resolve().parent
    extra = tmp_path / "extra"
    extra.mkdir()
    monkeypatch.delenv("VBKB_ADDON_PATHS", raising=False)
    assert private_addons.addon_folders() == (own,)
    value = os.pathsep.join([str(extra), "relative", str(tmp_path / "missing"), str(extra)])
    monkeypatch.setenv("VBKB_ADDON_PATHS", value)
    assert private_addons.addon_folders() == (own, extra.resolve())


def test_addon_folders_ignore_a_reset_search_path(tmp_path, monkeypatch):
    """A reading of a config in an earlier test may set `vbkb.addons.__path__` back to the own
    folder; the extra folders of the variable stay."""
    extra = tmp_path / "extra"
    extra.mkdir()
    monkeypatch.setenv("VBKB_ADDON_PATHS", str(extra))
    monkeypatch.setattr(vbkb.addons, "__path__", [str(Path(vbkb.addons.__file__).parent)])
    assert private_addons.addon_folders()[1:] == (extra.resolve(),)


def test_missing_rules_file_stops(tmp_path, monkeypatch, reload_bridge):
    missing = tmp_path / "missing_rules.py"
    monkeypatch.setenv(VARIABLE, str(missing))
    with pytest.raises(FileNotFoundError, match=re.escape(str(missing))):
        reload_bridge()
