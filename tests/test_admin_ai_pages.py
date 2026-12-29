"""Tests of the admin pages that the shipped AI connectors and quota calculators bring: sections
for the core pages `ai` and `quota`, their texts, and what the choice shows of each."""

import re

import pytest

from tests.environment import locations as test_locations
from vbkb.addons import ai_claude, ai_opencode, quota_brake, quota_budget
from vbkb.base import catalog
from vbkb.cli.admin import logic
from vbkb.config import admin_shape, module_directory, registry

# Package → what it hands over at the extension point, the core page and the setting that chooses it
PARTS = {
    "ai_claude": (ai_claude.CONNECTOR, "ai", "ai.connector"),
    "ai_opencode": (ai_opencode.CONNECTOR, "ai", "ai.connector"),
    "quota_brake": (quota_brake.CALCULATOR, "quota", "ai.quota"),
    "quota_budget": (quota_budget.CALCULATOR, "quota", "ai.quota"),
}
TASKS = (
    "initial_fill",
    "update",
    "key_facts",
    "parties",
    "findings",
    "documents",
    "calibration",
    "check",
    "inquiry",
)
PACKAGE = {"connector": "ai_", "calculator": "quota_"}
# What only the program itself calls the archives by
LEGACY = {"de": "altbestand", "en": "legacy", "en_gb": "legacy"}


def _texts(package, language):
    return PARTS[package][0].wording.per_language[language]


def _shown(package, language):
    """The texts people read in the interface."""
    texts = _texts(package, language).items()
    return {k: t for k, t in texts if k.startswith(("admin.", "config."))}


def _sections(package):
    return {section.name: section for section in PARTS[package][0].admin_page.sections}


@pytest.mark.parametrize("language", catalog.languages())
@pytest.mark.parametrize("package", PARTS)
def test_pages_of_connectors_and_calculators_are_complete(package, language):
    part, into, choice = PARTS[package]
    page = part.admin_page
    assert (page.name, page.into, page.group) == (package, into, "")
    assert admin_shape.problems((page,), part.settings, _texts(package, language)) == ()
    assert {section.condition for section in page.sections} == {(choice, part.name)}


@pytest.mark.parametrize("language", catalog.languages())
@pytest.mark.parametrize("package", PARTS)
def test_no_text_without_a_place(package, language):
    part, _, _ = PARTS[package]
    texts = _texts(package, language)
    without = {key: text for key, text in texts.items() if not key.startswith("admin.")}
    needed = {
        message.removeprefix("missing text ")
        for message in admin_shape.problems((part.admin_page,), part.settings, without)
    }
    allowed = needed | {f"admin.page.{package}.title", f"admin.page.{package}.intro"}
    allowed |= {f"admin.unit.{setting.key}" for setting in part.settings}
    assert [k for k in texts if k.startswith("admin.") and k not in allowed] == []


@pytest.mark.parametrize("language", catalog.languages())
@pytest.mark.parametrize("package", PARTS)
def test_texts_name_no_setting_key(package, language):
    keys = [*registry.ENTRIES, *(setting.key for setting in PARTS[package][0].settings)]
    names = [key for key in keys if "." in key or "_" in key]
    found = {
        k: [n for n in names if n in text] + re.findall(r"\b\w+\.\w+_\w*\*?", text)
        for k, text in _shown(package, language).items()
    }
    assert {k: hits for k, hits in found.items() if hits} == {}


@pytest.mark.parametrize("language", LEGACY)
@pytest.mark.parametrize("package", PARTS)
def test_texts_speak_of_archives(package, language):
    shown = _shown(package, language).items()
    assert [k for k, text in shown if LEGACY[language] in text.casefold()] == []


@pytest.mark.parametrize(
    ("package", "section", "fields"),
    [
        ("ai_claude", "models", ("model", "effort")),
        ("ai_opencode", "tasks", ("model",)),
    ],
)
def test_models_are_a_table(package, section, fields):
    table = _sections(package)[section]
    assert (table.rows, table.columns) == (TASKS, fields)
    assert [f.key for f in table.fields] == [
        f"{package}.{task}.{field}" for task in TASKS for field in fields
    ]


def test_every_effort_suggests_its_usual_words():
    """And nothing else suggests any; the setting stays free text."""
    found = {
        field.key: field.suggestions
        for part, _, _ in PARTS.values()
        for section in part.admin_page.sections
        for field in section.fields
        if field.suggestions
    }
    words = ("low", "medium", "high")
    assert found == {f"ai_claude.{task}.effort": words for task in TASKS}
    settings = {setting.key: setting for setting in ai_claude.CONNECTOR.settings}
    assert {(settings[key].type, settings[key].selection) for key in found} == {("text", ())}
    assert {settings[key].default for key in found} <= set(words)


def test_only_programs_and_folders_are_advanced():
    advanced = {
        field.key
        for part, _, _ in PARTS.values()
        for section in part.admin_page.sections
        for field in section.fields
        if field.advanced or section.advanced
    }
    assert advanced == {"ai_claude.program", "ai_claude.folder", "ai_opencode.program"}


@pytest.mark.parametrize("kind", PACKAGE)
def test_every_choice_has_a_name_and_one_sentence(tmp_path, kind):
    offers = module_directory.offers(tmp_path / "work_dir")
    found = {PACKAGE[kind] + offer.name: offer for offer in offers if offer.kind == kind}
    # Only the shipped ones: another folder of add-ons may bring one without these texts.
    for package in (name for name in PARTS if name.startswith(PACKAGE[kind])):
        offer = found[package]
        page = f"admin.page.{package}"
        for language in catalog.languages():
            texts = offer.wording.per_language[language]
            assert texts[f"{page}.title"].strip(), (offer.name, language)
            assert re.fullmatch(r"[^.]+\.", texts[f"{page}.intro"]), (offer.name, language)


@pytest.fixture
def state(tmp_path):
    """The interface with the defaults: opencode and the budget are not chosen by a test."""
    before = catalog.language()
    places = test_locations.fresh_locations(tmp_path, example=False)
    yield logic.Admin(places.config).state()
    catalog.use(before)


@pytest.mark.parametrize(("kind", "page"), [("connector", "ai"), ("calculator", "quota")])
def test_choice_lists_every_loadable_calculator(state, kind, page):
    """And every connector, chosen or not, with its sections behind the choice."""
    found = {PACKAGE[kind] + m["name"]: m for m in state["modules"] if m["kind"] == kind}
    own = {package for package in PARTS if package.startswith(PACKAGE[kind])}
    assert own <= set(found)
    assert {(m["reason"], m["page"]) for name, m in found.items() if name in own} == {("", page)}
    for name in own:
        texts = _texts(name, state["language"])
        card = tuple(texts[f"admin.page.{name}.{part}"] for part in ("title", "intro"))
        assert (found[name]["title"], found[name]["intro"]) == card
    (core,) = [p for p in state["pages"] if p["name"] == page]
    behind = [s["addon"]["name"] for s in core["sections"] if s["addon"] is not None]
    assert {PACKAGE[kind] + name for name in behind} >= own
    assert core["sections"][0]["addon"] is None and core["sections"][1]["addon"] is not None


def test_state_names_the_recommended_calculator(state):
    """At the connector; a calculator and an add-on recommend none."""
    found = {(m["kind"], m["name"]): m["quota"] for m in state["modules"] if m["quota"]}
    assert found["connector", "claude"] == "brake" and found["connector", "opencode"] == "budget"
    assert {kind for kind, _ in found} == {"connector"}


def test_recommended_calculators_exist():
    """The interface suggests the calculator that a connector recommends."""
    calculators = {part.name for name, (part, _, _) in PARTS.items() if name.startswith("quota_")}
    assert {name: part.quota for name, (part, _, _) in PARTS.items() if name.startswith("ai_")} == {
        "ai_claude": "brake",
        "ai_opencode": "budget",
    }
    assert {"brake", "budget"} <= calculators
