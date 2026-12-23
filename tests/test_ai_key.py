"""Tests of the AI keys of the core: registry and settings."""

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.base import catalog
from vbkb.config import registry, settings

TERM_LISTS = tuple(
    name.removeprefix("supplement.read.")
    for name in registry.ENTRIES
    if name.startswith("supplement.read.")
)


def _round(tmp_path, config=None):
    locations = test_locations.fresh_locations(tmp_path, config=config, example=False)
    return settings.for_round(settings.start(locations.config))


def test_defaults_of_the_core_keys():
    e = registry.ENTRIES
    assert e["ai.connector"].type is registry.Type.TEXT and e["ai.connector"].default == "opencode"
    assert e["ai.legacy_prepare"].type is registry.Type.SWITCH
    assert e["ai.legacy_prepare"].default is True
    assert e["ai.deadline_s"].default == 7200 and e["ai.deadline_s"].smallest == 1
    assert e["ai.core_document_max_kb"].default == 150
    assert e["ai.core_document_max_kb"].smallest == 1
    assert e["ai.new_check_min"].default == 30 and e["ai.new_check_min"].smallest == 1
    assert e["ai.skill_initial_fill"].type is registry.Type.TEXT
    assert e["ai.skill_refresh"].type is registry.Type.TEXT


def _skills(language):
    return tuple(
        registry.default_value(name, registry.ENTRIES[name], language)
        for name in ("ai.skill_initial_fill", "ai.skill_refresh")
    )


@pytest.mark.parametrize("language", catalog.languages())
def test_skills_use_the_placeholder_and_are_distinct(language):
    only_then, on = _skills(language)
    assert "{tag}" in only_then and "{tag}" in on and only_then != on


def test_skill_names_come_from_the_language_file():
    # German customers keep their German skill names without a setting of their own.
    assert _skills("de") == ("{tag}-erstbefuellung", "{tag}-aktualisierung")
    assert _skills("en") == ("{tag}-initial-fill", "{tag}-refresh")
    assert registry.ENTRIES["ai.skill_initial_fill"].default is None


def test_examples_per_term_list_empty_as_list():
    assert TERM_LISTS
    for name in TERM_LISTS:
        entry = registry.ENTRIES[f"ai.calibration.example.{name}"]
        assert entry.type is registry.Type.ITEMS and entry.default == ()
    example = {n for n in registry.ENTRIES if n.startswith("ai.calibration.")}
    assert len(example) == len(TERM_LISTS)


def test_quota_phase_no_longer_exists():
    """The yes/no switch "Altbestand aufbereiten" replaces `ai.quota.phase`. No section
    `ai.quota.*` comes back; the single setting `ai.quota` (which calculator applies) is fine."""
    assert "ai.quota" in registry.ENTRIES
    assert not any(n.startswith("ai.quota.") for n in registry.ENTRIES)


def test_values_per_round_with_default_and_config(tmp_path):
    default = _round(tmp_path / "a")
    assert default.value("ai.connector") == "opencode"
    assert default.value("ai.legacy_prepare") is True
    assert default.value("ai.deadline_s") == 7200
    own = _round(
        tmp_path / "b",
        {
            "ai": {
                "connector": "",
                "legacy_prepare": False,
                "deadline_s": 60,
                "new_check_min": 5,
                "calibration": {"example": {"core_documents": ["Vertrag"]}},
            }
        },
    )
    assert own.value("ai.connector") == ""
    assert own.value("ai.legacy_prepare") is False
    assert own.value("ai.deadline_s") == 60
    assert own.value("ai.new_check_min") == 5
    assert own.value("ai.calibration.example.core_documents") == ["Vertrag"]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("deadline_s", 0),
        ("core_document_max_kb", 0),
        ("new_check_min", 0),
        ("legacy_prepare", "yes"),
        ("connector", 3),
    ],
)
def test_nonsensical_value_allows_no_run(tmp_path, key, value):
    """The name of the value is in the message."""
    locations = test_locations.fresh_locations(tmp_path, config={"ai": {key: value}}, example=False)
    with pytest.raises(domain.RunImpossible, match=f"ai.{key}"):
        settings.start(locations.config)


def test_keyword_placeholder_follows_the_company_prefix(tmp_path):
    round_ = _round(tmp_path / "a", {"company": {"tag": "meier"}})
    assert round_.with_tag("ai.skill_initial_fill").startswith("meier-")
    assert "{tag}" not in round_.with_tag("ai.skill_refresh")
    fixed = _round(
        tmp_path / "b", {"company": {"tag": "meier"}, "ai": {"skill_initial_fill": "own"}}
    )
    assert fixed.with_tag("ai.skill_initial_fill") == "own"
    empty = _round(tmp_path / "c", {"ai": {"skill_initial_fill": ""}})
    assert empty.with_tag("ai.skill_initial_fill") == ""


def test_keyword_placeholder_only_for_text(tmp_path):
    round_ = _round(tmp_path)
    with pytest.raises(KeyError):
        round_.with_tag("ai.gives_it_not")
