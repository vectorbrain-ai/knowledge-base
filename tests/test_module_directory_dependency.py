"""Tests for the extension point: `NEED`, object lists in addon settings and `ATTACHMENTS`.

Uses the test addon `beispiel` and the second test addon `nachfolger`, which needs it.
"""

import dataclasses
import json
import logging
import types
from datetime import datetime

import pytest

from tests import addon_example
from tests.addon_example import successor
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, log, processes
from vbkb.config import load, module_directory, registry, settings
from vbkb.flows import service
from vbkb.storage import ledger

FAULT = domain.Severity.FAULT
TUESDAY_10 = datetime(2030, 6, 4, 10, 0, 0)
MISSING = "Add-on successor needs the add-on example, which is not switched on"
RUNNING_NOT = "Add-on successor needs the add-on example, which is not running"


def _was_read(caplog) -> str:
    return "\n".join(r.getMessage() for r in caplog.records)


def _addon(name: str, **supply) -> types.ModuleType:
    module = types.ModuleType(f"vbkb.addons.{name}")
    for field, value in supply.items():
        setattr(module, field, value)
    return module


def _directory(tmp_path, enabled):
    # without a connector the calculator is never loaded, so its name does not matter
    return module_directory.directory(enabled, "", "brake", tmp_path / "work_dir")


def _both():
    """Example addon and successor mounted."""
    return addon_example.mounted(), addon_example.mounted(successor, name="successor")


# --- NEED -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "order", [["example", "successor"], ["successor", "example"]], ids=["front", "back"]
)
def test_addon_with_needed_addon_runs_regardless_of_order(tmp_path, order):
    """`modul_braucht`: The addon names what it requires via `NEED`."""
    first_one, second = _both()
    with first_one, second:
        directory = _directory(tmp_path, order)
    assert [p.name for p in directory.addons] == order
    assert directory.findings == ()
    (sequence,) = [p for p in directory.addons if p.name == "successor"]
    assert sequence.need == ("example",)


def test_without_need_the_list_is_empty(tmp_path):
    with addon_example.mounted():
        (addon,) = _directory(tmp_path, ["example"]).addons
    assert addon.need == ()


def test_needed_addon_not_enabled_drops_the_dependent(tmp_path, caplog):
    """Check message with the wording, log line, no services, no keys."""
    first_one, second = _both()
    with first_one, second, caplog.at_level(logging.WARNING, logger="vbkb"):
        directory = _directory(tmp_path, ["successor"])
    assert directory.addons == () and directory.daemons == () and directory.settings == ()
    (finding,) = directory.findings
    assert finding.text == MISSING and finding.severity is FAULT
    assert MISSING in _was_read(caplog) and "not started" in _was_read(caplog)


def test_needed_addon_not_loadable_drops_the_dependent_too(tmp_path, caplog):
    """The needed addon drops out itself — the dependent one does not start either."""
    with (
        addon_example.mounted(None),
        addon_example.mounted(successor, name="successor"),
        caplog.at_level(logging.WARNING, logger="vbkb"),
    ):
        directory = _directory(tmp_path, ["successor", "example"])
    assert directory.addons == () and directory.daemons == ()
    texts = [b.text for b in directory.findings]
    assert len(texts) == 2
    assert any("example" in t and "cannot be loaded" in t for t in texts)
    assert RUNNING_NOT in texts
    assert RUNNING_NOT in _was_read(caplog)


def test_needed_addon_with_taken_table_name_drops_the_dependent_too(tmp_path):
    """If the needed addon only drops out during the comparison (an earlier addon occupies its
    table name), the dependent one drops out too — even if it comes first; the earlier one runs."""
    occupied = (
        domain.AddonTable(
            name=addon_example.TABLES[0].name, addon="first_one", columns=("quantity",)
        ),
    )
    first_one, second = _both()
    occupying = _addon("first_one", TABLES=occupied)
    with first_one, second, addon_example.mounted(occupying, name="first_one"):
        directory = _directory(tmp_path, ["successor", "first_one", "example"])
    assert [p.name for p in directory.addons] == ["first_one"]
    texts = [b.text for b in directory.findings]
    assert RUNNING_NOT in texts
    assert any(t.startswith("Add-on example is not running") for t in texts)


def test_chain_of_dependencies_drops_entirely(tmp_path):
    """`dritter` needs `nachfolger`, which needs `beispiel` — if `beispiel` is missing,
    both drop."""
    third = _addon("third", NEED=("successor",))
    first_one, second = _both()
    with first_one, second, addon_example.mounted(third, name="third"):
        directory = _directory(tmp_path, ["third", "successor"])
    assert directory.addons == ()
    assert [b.text for b in directory.findings] == [
        MISSING,
        "Add-on third needs the add-on successor, which is not running",
    ]


def test_broken_addon_does_not_hold_back_other_dependents(tmp_path):
    """Two addons need
    `beispiel`; one is broken, the other runs."""

    class Broken(types.ModuleType):
        def __getattr__(self, name):
            raise SyntaxError("kaputtes Register")

    first_one, second = _both()
    with first_one, second, addon_example.mounted(Broken("vbkb.addons.broken"), name="broken"):
        directory = _directory(tmp_path, ["broken", "successor", "example"])
    assert [p.name for p in directory.addons] == ["successor", "example"]
    (finding,) = directory.findings
    assert "broken" in finding.text and "SyntaxError" in finding.text


@pytest.mark.parametrize(
    "need",
    ["example", ("Gross",), ("ai_example",), (3,), ["example", ""]],
    ids=["text", "large", "connector", "figure", "empty"],
)
def test_malformed_need_drops_only_its_addon(tmp_path, need):
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon("second", NEED=need), name="second"),
    ):
        directory = _directory(tmp_path, ["second", "example"])
    assert [p.name for p in directory.addons] == ["example"]
    (finding,) = directory.findings
    assert "second" in finding.text and "NEED" in finding.text


# --- Object lists in addon settings -----------------------------------------------------------


def _config(tmp_path, content: dict):
    file = tmp_path / "config.json"
    file.write_text(json.dumps(content), encoding="utf-8")
    return file


def test_object_list_of_an_addon_is_accepted():
    all_ = registry.entries(successor.SETTINGS)
    entry = all_[successor.KEY]
    assert entry.type is registry.Type.OBJECT and entry.default == ()
    assert tuple(registry.fields(entry)) == successor.FIELDS
    assert registry.fields(entry)["identifier"].type is registry.Type.TEXT
    assert registry.fields(registry.ENTRIES["storage.sources"]) is registry.PARTS["source"]
    check = load.value_check(successor.KEY, entry, entry.default)
    assert check.error == () and check.value == []


def test_object_list_of_an_addon_is_loaded_and_checked_like_the_cores(tmp_path):
    """A missing field gets the default, an unknown one warns, a comment does not."""
    file = _config(
        tmp_path,
        {
            "successor": {
                "freigaben": [
                    {"identifier": "4711", "name": "Chef", "_why": "Kommentar"},
                    {"identifier": "4712", "nmae": "Tippfehler"},
                ]
            }
        },
    )
    loaded = load.load(file, addons=successor.SETTINGS)
    assert loaded.values[successor.KEY] == [
        {"identifier": "4711", "name": "Chef"},
        {"identifier": "4712", "name": ""},
    ]
    (warning,) = loaded.warnings
    assert "successor.freigaben[1].nmae" in warning


@pytest.mark.parametrize(
    "value, location",
    [
        ({"identifier": "4711"}, "successor.freigaben"),
        ([{"identifier": 4711}], "successor.freigaben[0].identifier"),
        (["4711"], "successor.freigaben[0]"),
    ],
    ids=["none_list", "field_wrong", "none_object"],
)
def test_faulty_object_list_of_an_addon_allows_no_run(tmp_path, value, location):
    file = _config(tmp_path, {"successor": {"freigaben": value}})
    with pytest.raises(
        domain.RunImpossible, match=location.replace("[", r"\[").replace("]", r"\]")
    ):
        load.load(file, addons=successor.SETTINGS)


def _field(**different) -> domain.AddonSettings:
    values = {"key": "identifier", "type": "text", "default": "", "explanation": "Ein Feld."}
    return domain.AddonSettings(**{**values, **different})


def _list(*fields: domain.AddonSettings) -> domain.AddonSettings:
    return domain.AddonSettings(
        key="successor.freigaben",
        type="object",
        default=[],
        explanation="Eine Liste des Pakets.",
        fields=fields,
    )


@pytest.mark.parametrize(
    "setting",
    [
        _list(),
        _list(_field(key="Kennung")),
        _list(_field(key="with.point")),
        _list(_field(type="unknown")),
        _list(_field(type="object")),
        _list(_field(explanation=" ")),
        _list(_field(), _field()),
        dataclasses.replace(successor.SETTINGS[0], type="list"),
    ],
    ids=[
        "without_fields",
        "field_large",
        "field_dotted",
        "field_type_unknown",
        "verschachtelt",
        "field_without_explanation",
        "field_duplicate",
        "field_without_object",
    ],
)
def test_faulty_object_list_is_rejected(setting):
    """A fault of the addon, not of the config."""
    with pytest.raises(ValueError, match="Add-on setting 'successor.freigaben'"):
        registry.entries([setting])
        registry.explained([setting], None)


def test_faulty_object_list_drops_only_its_addon(tmp_path):
    without_fields = dataclasses.replace(_list(), key="second.freigaben")
    broken = _addon("second", SETTINGS=(without_fields,))
    with addon_example.mounted(), addon_example.mounted(broken, name="second"):
        directory = _directory(tmp_path, ["second", "example"])
    assert [p.name for p in directory.addons] == ["example"]
    (finding,) = directory.findings
    assert "second.freigaben" in finding.text


# --- ATTACHMENTS ------------------------------------------------------------------------------


def test_directory_hands_out_the_attachment_intake(tmp_path):
    first_one, second = _both()
    with first_one, second:
        directory = _directory(tmp_path, ["example", "successor"])
    assert directory.attachments is successor.accept
    assert directory.attachments("ein Anhang") == successor.ACCEPT


def test_without_addon_with_attachments_no_intake(tmp_path):
    with addon_example.mounted():
        directory = _directory(tmp_path, ["example"])
    assert directory.attachments is None
    assert _directory(tmp_path, []).attachments is None


def test_second_addon_with_attachments_drops_out(tmp_path, caplog):
    """At most one addon accepts attachments; a second one drops out (like a duplicate command)."""
    second_with = _addon("second", ATTACHMENTS=lambda attachment: "auch")
    first_one, second = _both()
    with (
        first_one,
        second,
        addon_example.mounted(second_with, name="second"),
        caplog.at_level(logging.WARNING, logger="vbkb"),
    ):
        directory = _directory(tmp_path, ["example", "successor", "second"])
    assert [p.name for p in directory.addons] == ["example", "successor"]
    assert directory.attachments is successor.accept
    (finding,) = directory.findings
    assert finding.severity is FAULT
    assert (
        "second" in finding.text and "ATTACHMENTS" in finding.text and "successor" in finding.text
    )
    assert "ATTACHMENTS" in _was_read(caplog)


def test_attachments_without_function_drops_its_addon(tmp_path):
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon("second", ATTACHMENTS="keine Funktion"), name="second"),
    ):
        directory = _directory(tmp_path, ["second", "example"])
    assert [p.name for p in directory.addons] == ["example"]
    assert "ATTACHMENTS" in directory.findings[0].text


def test_dropped_dependent_addon_does_not_hand_out_its_attachments(tmp_path):
    first_one, second = _both()
    with first_one, second:
        directory = _directory(tmp_path, ["successor"])
    assert directory.attachments is None


# --- With the config and the tick -------------------------------------------------------------


@pytest.fixture
def location(tmp_path):
    locations = test_locations.fresh_locations(
        tmp_path / "locations",
        config={
            "features": {"addons": ["successor", "example"]},
            "ai": {"connector": ""},
            "successor": {"freigaben": [{"identifier": "4711", "name": "chef@beispiel.test"}]},
        },
        example=False,
    )
    first_one, second = _both()
    with first_one, second:
        yield locations
    log.setup()
    if (locations.log_folder / ledger.FILE_NAME).exists():
        ledger.close(ledger.open_ledger(locations.log_folder))


@pytest.fixture
def fake_clock(monkeypatch):
    posed = FakeClock(TUESDAY_10)
    posed.insert(monkeypatch, clock)
    return posed


def test_read_knows_the_object_list_of_the_enabled_addon(location):
    state, directory = module_directory.read(settings.start(location.config))
    assert state.value(successor.KEY) == [{"identifier": "4711", "name": "chef@beispiel.test"}]
    assert [p.name for p in directory.addons] == ["successor", "example"]


def test_read_with_disabled_needed_addon_gives_the_report(location, caplog):
    """What `vbkb check` reports from the directory; the list then has no effect."""
    location.config_change({"features": {"addons": ["successor"]}})
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        state, directory = module_directory.read(settings.start(location.config))
    assert [b.text for b in directory.findings] == [MISSING]
    assert "unknown key: successor (has no effect)" in _was_read(caplog)
    with pytest.raises(KeyError):
        state.value(successor.KEY)


def _started(monkeypatch) -> list[list[str]]:
    started: list[list[str]] = []
    monkeypatch.setattr(
        processes, "detached", lambda command, **more: started.append(list(command)) or 4711
    )
    return started


def test_tick_starts_both_services(location, fake_clock, monkeypatch):
    started = _started(monkeypatch)
    service.launch(location.config, rounds=1)
    assert len(started) == 2


def test_tick_without_needed_addon_does_not_start_the_dependent_service(
    location, fake_clock, monkeypatch, caplog
):
    """The tick starts nothing for the dependent addon; the log warns."""
    location.config_change({"features": {"addons": ["successor"]}})
    started = _started(monkeypatch)
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        service.launch(location.config, rounds=1)
    assert started == []
    assert MISSING in _was_read(caplog)
