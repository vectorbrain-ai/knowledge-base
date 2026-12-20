"""Tests of `config.settings`: three locations at start, everything else per round."""

import dataclasses
import logging
import os

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.config import settings


def _start_and_round(tmp_path, config=None):
    locations = test_locations.fresh_locations(tmp_path, config=config, example=False)
    start = settings.start(locations.config)
    return locations, start, settings.for_round(start)


# --- Start: the three locations --------------------------------------------------------------


def test_start_takes_the_three_locations(tmp_path):
    locations = test_locations.fresh_locations(tmp_path, example=False)
    start = settings.start(locations.config)
    assert start.config == locations.config
    assert start.memory == locations.memory
    assert start.work_dir == locations.work_dir
    assert start.log_folder == locations.log_folder
    with pytest.raises(dataclasses.FrozenInstanceError):
        start.memory = tmp_path


@pytest.mark.parametrize("location", ["memory", "work_dir", "log_folder"])
def test_start_without_a_location_allows_no_run(tmp_path, location):
    """If a location is missing, the start aborts loudly: value, file and `vbkb check` are named."""
    locations = test_locations.fresh_locations(
        tmp_path, config={"machine": {location: ""}}, example=False
    )
    with pytest.raises(domain.RunImpossible) as error:
        settings.start(locations.config)
    text = str(error.value)
    assert f"machine.{location}" in text and str(locations.config) in text and "vbkb check" in text


def test_start_without_work_dir_never_says_next_to_the_code(tmp_path):
    locations = test_locations.fresh_locations(
        tmp_path, config={"machine": {"work_dir": ""}}, example=False
    )
    with pytest.raises(domain.RunImpossible, match="never sits next to the code"):
        settings.start(locations.config)


def test_start_with_a_relative_location_allows_no_run(tmp_path):
    """A location without volume or root would depend on the current folder (e.g. the code
    folder)."""
    locations = test_locations.fresh_locations(
        tmp_path, config={"machine": {"log_folder": "logs"}}, example=False
    )
    with pytest.raises(domain.RunImpossible, match="machine.log_folder"):
        settings.start(locations.config)


def test_start_without_config_allows_no_run(tmp_path):
    locations = test_locations.fresh_locations(tmp_path, example=False)
    locations.config_raw(None)
    with pytest.raises(domain.RunImpossible, match="The config is missing"):
        settings.start(locations.config)


def test_start_with_a_nonsensical_value_allows_no_run(tmp_path):
    locations = test_locations.fresh_locations(
        tmp_path, config={"read": {"ocr_pages": "two"}}, example=False
    )
    with pytest.raises(domain.RunImpossible, match="read.ocr_pages"):
        settings.start(locations.config)


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("times", "tick_s", 0),
        ("times", "rest_days", [8]),
        ("times", "holiday", ["tomorrow"]),
        ("suspicion", "share_percent", "many"),
        ("features", {"full_text": {"budget_min": -5}}, None),
    ],
)
def test_nonsensical_value_of_the_batch_is_a_failed_start_check(tmp_path, section, key, value):
    """Start and round allow no run for an impossible value and name the key."""
    content = key if value is None else {key: value}
    locations = test_locations.fresh_locations(
        tmp_path / "start", config={section: content}, example=False
    )
    with pytest.raises(domain.RunImpossible) as on_start:
        settings.start(locations.config)
    assert str(locations.config) in str(on_start.value)
    intact, start, _ = _start_and_round(tmp_path / "round")
    intact.config_change({section: content})
    with pytest.raises(domain.RunImpossible):
        settings.for_round(start)


def test_nonsensical_tick_names_the_name(tmp_path):
    locations = test_locations.fresh_locations(
        tmp_path, config={"times": {"tick_s": 0}}, example=False
    )
    with pytest.raises(domain.RunImpossible, match=r"times\.tick_s"):
        settings.start(locations.config)


def test_values_of_the_batch_per_round(tmp_path):
    """Tick, quiet times, suspicion and full text come from the round, with default or config."""
    _, _, default = _start_and_round(tmp_path)
    assert default.value("times.tick_s") == 300
    assert default.value("times.rest_days") == [5, 6]
    assert default.value("suspicion.last") == 1000
    assert default.enabled("full_text") is True
    values = {
        "times": {"tick_s": 60, "holiday": ["2026-12-25"]},
        "features": {"full_text": {"enabled": True, "precedence": ["A"]}},
    }
    _, _, own = _start_and_round(tmp_path / "two", values)
    assert own.value("times.tick_s") == 60
    assert own.value("times.holiday") == ["2026-12-25"]
    assert own.enabled("full_text") is True
    assert own.value("features.full_text.precedence") == ["A"]
    own.value("times.rest_days").append(0)
    assert own.value("times.rest_days") == [5, 6]


def test_tick_applies_per_round_not_at_start(tmp_path):
    """At start only the three locations are fixed, the tick changes per round."""
    locations, start, first = _start_and_round(tmp_path, {"times": {"tick_s": 60}})
    locations.config_change({"times": {"tick_s": 120}})
    assert first.value("times.tick_s") == 60
    assert settings.for_round(start).value("times.tick_s") == 120


# --- Round: everything else once per round ---------------------------------------------------


def test_round_delivers_values(tmp_path):
    _, _, round_ = _start_and_round(tmp_path, {"read": {"ocr_pages": 5}})
    assert round_.value("read.ocr_pages") == 5
    assert round_.value("company.page_title") == ""  # empty = text of the language


def test_change_of_the_file_applies_from_the_next_round(tmp_path):
    """The round keeps the state of its beginning; only the next one takes the change."""
    locations, start, first = _start_and_round(tmp_path, {"company": {"name": "Alt"}})
    locations.config_change({"company": {"name": "Neu"}})
    assert first.value("company.name") == "Alt"
    assert settings.for_round(start).value("company.name") == "Neu"


def test_locations_stay_as_at_start(tmp_path):
    """The three locations apply until the restart, even if the file now names others."""
    locations, start, _ = _start_and_round(tmp_path)
    locations.config_change({"machine": {"memory": str(tmp_path / "different"), "log_folder": ""}})
    round_ = settings.for_round(start)
    assert round_.start == start
    assert round_.value("machine.memory") == str(locations.memory)
    assert round_.value("machine.log_folder") == str(locations.log_folder)


def test_config_broken_at_round_start_then_intact_again(tmp_path):
    """Broken at round start: this round is impossible; the next one with an intact file runs."""
    locations, start, _ = _start_and_round(tmp_path)
    good = locations.config.read_text(encoding="utf-8")
    locations.config_raw('{"read": ')
    with pytest.raises(domain.RunImpossible, match="not readable"):
        settings.for_round(start)
    locations.config_raw(None)
    with pytest.raises(domain.RunImpossible, match="The config is missing"):
        settings.for_round(start)
    locations.config_raw(good)
    assert settings.for_round(start).value("company.page_title") == ""


def test_warnings_go_to_the_log(tmp_path, caplog):
    locations, start, _ = _start_and_round(tmp_path)
    locations.config_change({"read": {"kerndokumentee": ["A"]}})
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        round_ = settings.for_round(start)
    assert any("read.kerndokumentee" in r.getMessage() for r in caplog.records)
    assert caplog.records[0].name == "vbkb.config.settings"
    assert round_.warnings and "read.kerndokumentee" in round_.warnings[0]


def test_round_is_immutable(tmp_path):
    _, _, round_ = _start_and_round(tmp_path)
    with pytest.raises(dataclasses.FrozenInstanceError):
        round_.warnings = ()


# --- Querying values -------------------------------------------------------------------------


def test_values_are_copies(tmp_path):
    _, _, round_ = _start_and_round(tmp_path, {"read": {"core_documents": ["A"]}})
    items = round_.value("read.core_documents")
    items.append("B")
    assert round_.value("read.core_documents") == ["A"]
    sources = round_.value("storage.sources")
    sources[0]["type"] = "Verändert"
    assert round_.value("storage.sources")[0]["type"] != "Verändert"


def test_unknown_key_is_a_programming_error(tmp_path):
    _, _, round_ = _start_and_round(tmp_path)
    with pytest.raises(KeyError, match="read.gives_it_not"):
        round_.value("read.gives_it_not")
    with pytest.raises(KeyError):
        round_.value("read")


def test_keys_of_the_chosen_connector_apply_in_the_round(tmp_path):
    """When passed, the keys of a connector apply in the round, with value or default;
    without it they do not exist."""
    _, start, without = _start_and_round(
        tmp_path,
        {"ai_example": {"answer": "aus der Anpassung"}, "ai": {"connector": "claude"}},
    )
    with pytest.raises(KeyError, match="ai_example.answer"):
        without.value("ai_example.answer")
    with_ = settings.for_round(start, addons=connector_example.SETTINGS)
    assert with_.value("ai_example.answer") == "aus der Anpassung"
    assert with_.value("ai_example.attempts") == 1
    assert with_.value("ai.connector") == "claude"


def test_nonsensical_value_of_the_chosen_connector_allows_no_round(tmp_path, caplog):
    """An impossible value is an error for the chosen connector; one that is not chosen has no
    effect and stops nothing."""
    locations, start, _ = _start_and_round(
        tmp_path, {"ai_example": {"attempts": 0}, "ai": {"connector": "claude"}}
    )
    with pytest.raises(domain.RunImpossible, match="ai_example.attempts"):
        settings.for_round(start, addons=connector_example.SETTINGS)
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        round_ = settings.for_round(start)
    assert any("unknown key: ai_example" in r.getMessage() for r in caplog.records)
    assert round_.value("ai.connector") == "claude"


def test_feature_switch_by_name(tmp_path):
    """Switch of a feature by its name; an unknown feature is an error."""
    _, _, enabled = _start_and_round(tmp_path)
    assert enabled.enabled("archives") is True
    _, _, disabled = _start_and_round(
        tmp_path / "two", {"features": {"archives": {"enabled": False}}}
    )
    assert disabled.enabled("archives") is False
    with pytest.raises(KeyError, match="gives_it_not"):
        enabled.enabled("gives_it_not")


def test_value_lists_as_dict(tmp_path):
    values = {
        "dossier": {
            "value_lists": [
                {"name": "roles", "values": ["Auftraggeber", "Planer"]},
                {"name": "status", "values": ["open", "done"]},
            ]
        }
    }
    _, _, round_ = _start_and_round(tmp_path, values)
    lists = round_.value_lists()
    assert lists == {"roles": ["Auftraggeber", "Planer"], "status": ["open", "done"]}
    lists["roles"].append("x")
    assert round_.value_lists()["roles"] == ["Auftraggeber", "Planer"]


def test_value_lists_default(tmp_path):
    """From the language file; the test environment runs in `de`."""
    _, _, round_ = _start_and_round(tmp_path)
    assert round_.value_lists() == {"roles": ["Auftraggeber", "Eigene Firma"]}


def test_sources_by_order_and_source_for_kind(tmp_path):
    """Sources by rank (for equal rank as in the file); source for a kind; otherwise nothing."""
    values = {
        "storage": {
            "sources": [
                {"type": "Angebot", "order": 2},
                {"type": "Projekt", "order": 1},
                {"type": "Allgemein", "order": 2, "only_text": True},
            ]
        }
    }
    _, _, round_ = _start_and_round(tmp_path, values)
    assert [q["type"] for q in round_.sources()] == ["Projekt", "Angebot", "Allgemein"]
    assert round_.source("Allgemein")["only_text"] is True
    assert round_.source("Unbekannt") is None
    round_.source("Projekt")["type"] = "x"
    assert round_.source("Projekt") is not None


@pytest.mark.parametrize(("value", "expected"), [(0, None), (-3, None), (3, 3)])
def test_worker_count_auto_and_override(tmp_path, value, expected):
    """0 or negative means automatic (all cores, at least 1); a fixed value applies."""
    _, _, round_ = _start_and_round(tmp_path, {"machine": {"worker": value}})
    assert round_.worker() == (expected or max(1, os.cpu_count() or 1))


def test_worker_count_without_entry_is_automatic(tmp_path):
    _, _, round_ = _start_and_round(tmp_path)
    assert round_.worker() == max(1, os.cpu_count() or 1)


@pytest.mark.parametrize(
    ("ingest", "depth", "expected"), [(3, 5, 5), (3, 0, 3), (0, 0, None), (2, -1, 2)]
)
def test_worker_count_deep_cap_and_fallback(tmp_path, ingest, depth, expected):
    """Own value wins, otherwise that of reading, otherwise all cores."""
    values = {"machine": {"worker": ingest, "worker_depth": depth}}
    _, _, round_ = _start_and_round(tmp_path, values)
    assert round_.worker_depth() == (expected or max(1, os.cpu_count() or 1))
