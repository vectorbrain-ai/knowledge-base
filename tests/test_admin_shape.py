"""Tests of `admin_shape`: the check of the admin pages (core alone, one add-on alone) and the
simple page for an add-on without one."""

import dataclasses

import pytest

from vbkb import domain
from vbkb.config import admin_shape, registry

F = domain.AdminField
S = domain.AdminSection
P = domain.AdminPage

ENTRIES = {
    key: registry.ENTRIES[key] for key in ("times.tick_s", "times.daemon_s", "storage.blocklist")
}
TEXTS = {
    key: "Text."
    for key in (
        "admin.group.operation",
        "admin.page.times.title",
        "admin.page.times.intro",
        "admin.section.times.tick.title",
        "admin.section.times.tick.text",
        "admin.label.times.tick_s",
        "admin.label.times.daemon_s",
        "admin.label.storage.blocklist",
        "admin.label.storage.blocklist.type",
        "admin.label.storage.blocklist.rel_path",
        "admin.label.storage.blocklist.identifier",
    )
}
SECTION = S(
    name="tick", fields=(F(key="times.tick_s"), F(key="times.daemon_s"), F(key="storage.blocklist"))
)
PAGE = P(name="times", group="operation", sections=(SECTION,))

SETTINGS = (
    domain.AddonSettings(key="ai_example.model", type="text", default=""),
    domain.AddonSettings(key="ai_example.secret", type="figure", default=2, hidden=True),
    domain.AddonSettings(
        key="ai_example.people",
        type="object",
        default=[],
        fields=(domain.AddonSettings(key="name", type="text", default=""),),
    ),
)
ADDON_PAGE = P(
    name="ai_example",
    into="ai",
    sections=(
        S(
            name="model",
            fields=(F(key="ai_example.model"), F(key="ai_example.people")),
            condition=("ai.connector", "example"),
        ),
    ),
)
ADDON_TEXTS = {
    "admin.section.ai_example.model.title": "Model",
    "admin.section.ai_example.model.text": "Which model works.",
    "admin.label.ai_example.model": "Model",
    "admin.label.ai_example.people": "People",
    "admin.label.ai_example.people.name": "Name",
}


def _page(**changes):
    return dataclasses.replace(PAGE, **changes)


def _section(**changes):
    return _page(sections=(dataclasses.replace(SECTION, **changes),))


def _without(key):
    return {k: v for k, v in TEXTS.items() if k != key}


def test_good_pages_have_no_problems():
    assert admin_shape.problems((PAGE,), ENTRIES, TEXTS) == ()


@pytest.mark.parametrize(
    ("pages", "texts", "parts"),
    [
        (
            (_section(fields=(*SECTION.fields, F(key="times.typo"))),),
            None,
            ("times.typo", "unknown setting"),
        ),
        (
            (
                PAGE,
                P(
                    name="other",
                    group="operation",
                    sections=(S(name="more", fields=(F(key="times.tick_s"),)),),
                ),
            ),
            None,
            ("times.tick_s", "more than once", "times/tick", "other/more"),
        ),
        ((_section(fields=SECTION.fields[1:]),), None, ("times.tick_s", "on no page")),
        ((_page(group="typo"),), None, ("times", "unknown group", "typo")),
        ((_page(group=""),), None, ("times", "unknown group", "''")),
        ((_page(group="", into="typo"),), None, ("times", "unknown core page", "typo")),
        ((_section(condition=("times.typo", 1)),), None, ("times/tick", "condition", "times.typo")),
        ((_section(rows=("a", "b"), columns=("c",)),), None, ("times/tick", "3 fields", "2 x 1")),
        ((_section(rows=("a", "b", "c")),), None, ("times/tick", "3 fields", "3 x 0")),
        (
            (
                _section(
                    fields=(F(key="times.tick_s", suggestions=("1", "2")), *SECTION.fields[1:])
                ),
            ),
            None,
            ("times/tick", "suggestions", "times.tick_s"),
        ),
        *[((PAGE,), _without(key), ("missing text", key)) for key in TEXTS],
        ((PAGE,), {**TEXTS, "admin.label.times.tick_s": " "}, ("missing text", "times.tick_s")),
        (
            (_section(rows=("a", "b", "c"), columns=("x",)),),
            None,
            ("missing text", "admin.row.times.tick.b"),
        ),
        (
            (_section(rows=("a", "b", "c"), columns=("x",)),),
            None,
            ("missing text", "admin.column.times.tick.x"),
        ),
    ],
)
def test_problems_names_each_mistake(pages, texts, parts):
    found = admin_shape.problems(pages, ENTRIES, TEXTS if texts is None else texts)
    assert len([m for m in found if all(part in m for part in parts)]) == 1, found


def test_table_fields_are_named_by_row_and_column():
    texts = {k: v for k, v in TEXTS.items() if not k.startswith("admin.label.times.")}
    page = _page(
        sections=(
            S(
                name="tick",
                fields=(F(key="times.tick_s"), F(key="times.daemon_s")),
                rows=("round",),
                columns=("core", "daemon"),
            ),
        )
    )
    texts |= {
        "admin.row.times.tick.round": "Round",
        "admin.column.times.tick.core": "Core",
        "admin.column.times.tick.daemon": "Service",
    }
    entries = {key: ENTRIES[key] for key in ("times.tick_s", "times.daemon_s")}
    assert admin_shape.problems((page,), entries, texts) == ()


def test_secrets_need_a_name_in_every_place():
    """The readable name of a secret is demanded like that of a setting, in lower case; for the
    core and for one add-on alone."""
    key = "admin.secret.example_pass"
    core = _section(secrets=("EXAMPLE_PASS",))
    assert admin_shape.problems((core,), ENTRIES, TEXTS) == (f"missing text {key}",)
    assert admin_shape.problems((core,), ENTRIES, {**TEXTS, key: "Password"}) == ()
    section = dataclasses.replace(ADDON_PAGE.sections[0], secrets=("EXAMPLE_PASS",))
    page = dataclasses.replace(ADDON_PAGE, sections=(section,))
    assert admin_shape.problems((page,), SETTINGS, ADDON_TEXTS) == (f"missing text {key}",)
    assert admin_shape.problems((page,), SETTINGS, {**ADDON_TEXTS, key: "Password"}) == ()


def test_a_secret_named_twice_is_reported():
    """Twice in one section and in two sections alike."""
    texts = {
        **TEXTS,
        "admin.secret.example_pass": "Password",
        "admin.section.times.more.title": "More",
        "admin.section.times.more.text": "Text.",
    }
    same = _section(secrets=("EXAMPLE_PASS", "EXAMPLE_PASS"))
    assert admin_shape.problems((same,), ENTRIES, texts) == (
        "secret EXAMPLE_PASS is on the pages more than once: times/tick, times/tick",
    )
    first = dataclasses.replace(SECTION, secrets=("EXAMPLE_PASS",))
    apart = _page(sections=(first, S(name="more", secrets=("EXAMPLE_PASS",))))
    assert admin_shape.problems((apart,), ENTRIES, texts) == (
        "secret EXAMPLE_PASS is on the pages more than once: times/tick, times/more",
    )


def test_nested_object_lists_need_names_down_to_the_repetition():
    entries = {"dossier.page": registry.ENTRIES["dossier.page"]}
    page = P(
        name="dossier",
        group="dossiers",
        sections=(S(name="page", fields=(F(key="dossier.page"),)),),
    )
    found = admin_shape.problems((page,), entries, {})
    names = {m.rpartition(" ")[2] for m in found}
    assert "admin.label.dossier.page.snippet.fields.subfields" in names
    assert not [
        n for n in names if n.startswith("admin.label.dossier.page.snippet.fields.subfields.")
    ]


def test_one_addon_alone_is_measured_by_its_own_settings():
    """No core key is missing, the core page and the core key of the condition are known, and the
    hidden setting may be on no page."""
    assert admin_shape.problems((ADDON_PAGE,), SETTINGS, ADDON_TEXTS) == ()


@pytest.mark.parametrize(
    ("setting", "good"),
    [
        ({"type": "text", "default": ""}, True),
        ({"type": "text", "default": "", "selection": ("low",)}, False),
        ({"type": "selection", "default": "low", "selection": ("low",)}, False),
        ({"type": "path", "default": ""}, False),
    ],
)
def test_suggestions_are_only_for_free_text(setting, good):
    settings = (domain.AddonSettings(key="ai_example.model", **setting),)
    fields = (F(key="ai_example.model", suggestions=("low",)),)
    section = dataclasses.replace(ADDON_PAGE.sections[0], fields=fields)
    page = dataclasses.replace(ADDON_PAGE, sections=(section,))
    message = "ai_example/model: suggestions for ai_example.model, which is not free text"
    assert admin_shape.problems((page,), settings, ADDON_TEXTS) == (() if good else (message,))


def test_addon_page_of_its_own_needs_title_but_no_group_text():
    page = dataclasses.replace(ADDON_PAGE, into="", group="support")
    found = admin_shape.problems((page,), SETTINGS, ADDON_TEXTS)
    assert found == (
        "missing text admin.page.ai_example.title",
        "missing text admin.page.ai_example.intro",
    )


def test_addon_page_with_a_core_setting_or_without_an_own_one():
    fields = (F(key="ai_example.people"), F(key="ai.deadline_s"))
    page = dataclasses.replace(
        ADDON_PAGE, sections=(dataclasses.replace(ADDON_PAGE.sections[0], fields=fields),)
    )
    assert admin_shape.problems((page,), SETTINGS, ADDON_TEXTS) == (
        "ai_example/model: unknown setting ai.deadline_s",
        "setting ai_example.model is on no page",
    )


def test_texts_of_the_page_count_for_an_addon_without_catalog():
    page = dataclasses.replace(ADDON_PAGE, texts=ADDON_TEXTS)
    assert admin_shape.problems((page,), SETTINGS, {}) == ()


def test_fallback_shows_every_setting():
    page = admin_shape.fallback("ai_example", SETTINGS)
    (section,) = page.sections
    assert [f.key for f in section.fields] == [s.key for s in SETTINGS]
    assert [f.key for f in section.fields if f.advanced] == ["ai_example.secret"]
    assert page.group in admin_shape.GROUPS


def test_fallback_lacks_only_the_introductions():
    page = admin_shape.fallback("ai_example", SETTINGS)
    assert page.texts["admin.label.ai_example.people.name"] == "name"
    assert admin_shape.problems((page,), SETTINGS, {}) == (
        "missing text admin.page.ai_example.intro",
        "missing text admin.section.ai_example.settings.text",
    )
    # Every text key exists, so that a lookup never fails.
    assert page.texts["admin.page.ai_example.intro"] == ""
