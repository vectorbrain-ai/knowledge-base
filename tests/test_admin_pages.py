"""Tests of the core pages of the admin interface: every setting once, every text in every
language, the names as the add-ons know them, and the few decisions of the layout."""

import ast
import re
from pathlib import Path

import pytest

import vbkb
from vbkb.base import catalog
from vbkb.cli.admin import pages
from vbkb.config import admin_shape, registry
from vbkb.render import wording
from vbkb.tasks import alert

# The texts of the core that people read on the pages, with the explanations under the fields;
# both text tests below go over them.
TEXTS = ("admin.", "config.")
# Words of a single trade, and words for what only an add-on brings (any case, also inside a word).
NOT_NEUTRAL = (
    "baustelle",
    "bauleiter",
    "bauherr",
    "construction",
    "site manager",
    "unterwegs",
    "from the road",
    "on the road",
    "telegram",
)

FIELDS = {f.key: f for page in pages.PAGES for section in page.sections for f in section.fields}


def _section(page, section):
    (found,) = [s for p in pages.PAGES if p.name == page for s in p.sections if s.name == section]
    return found


@pytest.mark.parametrize("language", catalog.languages())
def test_core_pages_are_complete(language):
    texts = wording.CORE.per_language[language]
    assert admin_shape.problems(pages.PAGES, registry.ENTRIES, texts) == ()


def test_page_names_are_those_known_to_addons():
    assert tuple(page.name for page in pages.PAGES) == admin_shape.CORE_PAGES


def test_order_within_a_group_is_unambiguous():
    places = [(page.group, page.order) for page in pages.PAGES]
    assert len(set(places)) == len(places)


@pytest.mark.parametrize("language", catalog.languages())
def test_every_group_has_a_name(language):
    """Also those without a core page: their name is demanded from no add-on."""
    texts = wording.CORE.per_language[language]
    assert [g for g in admin_shape.GROUPS if not texts.get(f"admin.group.{g}", "").strip()] == []


@pytest.mark.parametrize("language", catalog.languages())
def test_no_text_without_a_place(language):
    """Every `admin.*` text of the core belongs to a page, section or setting; those of the
    interface itself (`admin.ui.*`) are compared with its script in `test_admin_static`."""
    texts = wording.CORE.per_language[language]
    without = {key: text for key, text in texts.items() if not key.startswith("admin.")}
    needed = {
        message.removeprefix("missing text ")
        for message in admin_shape.problems(pages.PAGES, registry.ENTRIES, without)
    }
    allowed = needed | {f"admin.group.{group}" for group in admin_shape.GROUPS}
    allowed |= {f"admin.unit.{key}" for key in registry.ENTRIES}
    placed = [k for k in texts if k.startswith("admin.") and not k.startswith("admin.ui.")]
    assert [k for k in placed if k not in allowed] == []


def _texts(language):
    """Without the group names: a group without a page of the core only shows with an add-on."""
    texts = wording.CORE.per_language[language].items()
    return {k: t for k, t in texts if k.startswith(TEXTS) and not k.startswith("admin.group.")}


@pytest.mark.parametrize("language", catalog.languages())
def test_core_texts_name_no_setting_key(language):
    """Nor a field of an object list. A name without a dot or underscore (`language`, `type`) is
    also an ordinary word and does not count."""
    fields = {field for part in registry.PARTS.values() for field in part}
    keys = [name for name in (*registry.ENTRIES, *sorted(fields)) if "." in name or "_" in name]
    found = {k: [key for key in keys if key in text] for k, text in _texts(language).items()}
    assert {k: hits for k, hits in found.items() if hits} == {}


@pytest.mark.parametrize("language", catalog.languages())
def test_core_texts_are_neutral(language):
    found = {
        k: [word for word in NOT_NEUTRAL if word in text.casefold()]
        for k, text in _texts(language).items()
    }
    assert {k: hits for k, hits in found.items() if hits} == {}


def test_storage_locations_are_read_only():
    assert {key for key, field in FIELDS.items() if field.read_only} == {
        "machine.memory",
        "machine.work_dir",
        "machine.log_folder",
    }


def _core_secrets():
    """The secret names in the core code (no list of them exists): fixed texts that look like
    one. Add-ons name theirs at the extension point and bring them on their own pages."""
    folder = Path(vbkb.__file__).resolve().parent
    return {
        node.value
        for file in folder.rglob("*.py")
        if "addons" not in file.relative_to(folder).parts
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and re.fullmatch(r"[A-Z][A-Z0-9_]*_(PASS|PASSWORD|TOKEN|SECRET|KEY|CODE)", node.value)
    }


def test_every_core_secret_is_on_exactly_one_page():
    """None missing, none unknown, none twice; the pages themselves do not count as a source."""
    shown = [
        (page.name, section.name, name)
        for page in pages.PAGES
        for section in page.sections
        for name in section.secrets
    ]
    assert shown == [("faults", "mail_server", alert.PASSWORD)]
    assert _core_secrets() == {alert.PASSWORD}


def test_word_lists_are_a_table():
    """Ten lists, own and learned words side by side; the examples only in the advanced view."""
    section = _section("reading", "word_lists")
    assert section.columns == ("read", "supplement", "example")
    assert len(section.rows) == 10
    prefixes = ("read.", "supplement.read.", "ai.calibration.example.")
    assert [f.key for f in section.fields] == [
        prefix + row for row in section.rows for prefix in prefixes
    ]
    assert [f.key for f in section.fields if f.advanced] == [
        "ai.calibration.example." + row for row in section.rows
    ]


@pytest.mark.parametrize(
    ("page", "section", "widget", "keys"),
    [
        ("times", "mode", "mode", []),
        ("times", "week", "week_plan", []),
        ("waking", "plan", "waking", []),
        ("ai", "connector", "connector", ["ai.connector"]),
        ("quota", "calculator", "quota", ["ai.quota"]),
        ("modules", "modules", "modules", ["features.addons"]),
        ("dossier", "page", "dossier_editor", ["dossier.page"]),
    ],
)
def test_views_of_their_own(page, section, widget, keys):
    found = _section(page, section)
    assert (found.widget, [f.key for f in found.fields]) == (widget, keys)


def test_dossier_is_set_up_on_one_page():
    """Every setting of the dossier, its facts and its parties stands on the page of the tree, none
    twice; the page of facts and parties is gone."""
    assert "facts" not in {page.name for page in pages.PAGES}
    (page,) = [page for page in pages.PAGES if page.name == "dossier"]
    found = [field.key for section in page.sections for field in section.fields]
    prefixes = ("dossier.", "features.facts.", "features.parties.", "features.quote_search.")
    overview = {"times.active_days", "times.overview_days", "times.incident_days"}
    assert set(found) == {key for key in registry.ENTRIES if key.startswith(prefixes)} | overview
    assert len(found) == len(set(found)) == 48


def test_what_matters_to_the_company_begins_with_the_keywords():
    fields = _section("dossier", "hints").fields
    assert [(field.key, field.advanced) for field in fields] == [
        ("features.facts.keywords", False),
        ("dossier.findings_filter", False),
        ("features.facts.hints", False),
        ("features.facts.hint_dossier", False),
        ("features.facts.reference", True),
        ("features.facts.core_passages_char", True),
        ("features.facts.core_passage_before_char", True),
        ("features.facts.core_passage_after_char", True),
        ("features.facts.passages_char", True),
    ]


def test_only_the_filter_text_is_marked_as_long():
    found = [f.key for page in pages.PAGES for s in page.sections for f in s.fields if f.long]
    assert found == ["dossier.findings_filter"]


def test_structure_check_has_its_own_section():
    section = _section("sources", "structure")
    assert [field.key for field in section.fields] == [
        "structure.office_words",
        "structure.template_words",
        "structure.check_enabled",
        "structure.check_every_days",
    ]
    assert not section.advanced and not any(field.advanced for field in section.fields)


def test_check_of_the_permissions_has_its_own_section_after_the_reconcile():
    (page,) = [page for page in pages.PAGES if page.name == "machine"]
    names = [section.name for section in page.sections]
    assert names[names.index("reconcile") + 1] == "permissions"
    section = _section("machine", "permissions")
    assert [field.key for field in section.fields] == [
        "permissions.check_enabled",
        "permissions.check_every_days",
    ]
    assert not section.advanced and not any(field.advanced for field in section.fields)


def test_suspected_encryption_is_not_hidden():
    section = _section("faults", "encryption")
    assert not section.advanced and section.condition is None
    assert not any(field.advanced for field in section.fields)


def test_packed_files_keep_their_sections():
    (page,) = [p for p in pages.PAGES if p.name == "packed_files"]
    assert page.group == "reading"
    assert [s.name for s in page.sections] == ["packed_files", "folder_directory", "sidecar"]


def test_conditions():
    found = {
        (page.name, section.name): section.condition
        for page in pages.PAGES
        for section in page.sections
        if section.condition is not None
    }
    assert found == {
        ("faults", "reported"): ("features.alert.enabled", True),
        ("faults", "mail_server"): ("features.alert.enabled", True),
    }
