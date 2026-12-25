"""Tests of the admin pages that the shipped add-ons bring: questions, mail, Telegram and the mobile
upload, with their texts."""

import re

import pytest

from vbkb.addons import mail, mobile_upload, questions, telegram
from vbkb.base import catalog
from vbkb.config import admin_shape, module_directory, registry

ADDONS = {addon.ADDON: addon for addon in (questions, mail, telegram, mobile_upload)}
# Add-on -> kind of a view of its own -> section
VIEWS = {
    "questions": {},
    "mail": {"actions": "actions"},
    "telegram": {"senders": "allowed", "actions": "actions"},
    "mobile_upload": {},
}


def _texts(name, language):
    return ADDONS[name].WORDING.per_language[language]


def _missing(name, texts):
    return admin_shape.problems((ADDONS[name].ADMIN_PAGE,), ADDONS[name].SETTINGS, texts)


@pytest.mark.parametrize("language", catalog.languages())
@pytest.mark.parametrize("name", ADDONS)
def test_pages_of_the_addons_are_complete(name, language):
    page = ADDONS[name].ADMIN_PAGE
    assert (page.name, page.group, page.into) == (name, "on_the_road", "")
    assert _missing(name, _texts(name, language)) == ()


def test_pages_stand_in_their_order():
    pages = [addon.ADMIN_PAGE for addon in ADDONS.values()]
    assert [page.order for page in pages] == sorted({page.order for page in pages})


@pytest.mark.parametrize("name", ADDONS)
def test_sections_count_only_while_the_addon_is_on(name):
    """Not those of `questions`: it is switched on by the others, never by itself."""
    condition = None if name == "questions" else (module_directory.ENABLED, name)
    assert {section.condition for section in ADDONS[name].ADMIN_PAGE.sections} == {condition}


@pytest.mark.parametrize("name", ADDONS)
def test_every_secret_and_view_has_its_section(name):
    addon = ADDONS[name]
    sections = addon.ADMIN_PAGE.sections
    named = [secret for section in sections for secret in section.secrets]
    assert sorted(named) == sorted(getattr(addon, "SECRETS", {}))
    assert {s.widget: s.name for s in sections if s.widget} == VIEWS[name]


@pytest.mark.parametrize("language", catalog.languages())
@pytest.mark.parametrize("name", ADDONS)
def test_no_text_without_a_place(name, language):
    texts = _texts(name, language)
    without = {key: text for key, text in texts.items() if not key.startswith("admin.")}
    allowed = {problem.removeprefix("missing text ") for problem in _missing(name, without)}
    allowed |= {f"admin.unit.{setting.key}" for setting in ADDONS[name].SETTINGS}
    allowed |= {
        f"admin.confirm.{command.removesuffix('-read-pointer')}.read_pointer"
        for command in getattr(ADDONS[name], "COMMANDS", {})
        if command.endswith("-read-pointer")
    }
    assert [k for k in texts if k.startswith("admin.") and k not in allowed] == []


@pytest.mark.parametrize("language", catalog.languages())
@pytest.mark.parametrize("name", ADDONS)
def test_texts_name_no_setting_key(name, language):
    settings = [setting.key for addon in ADDONS.values() for setting in addon.SETTINGS]
    secrets = [secret for addon in ADDONS.values() for secret in getattr(addon, "SECRETS", {})]
    keys = [key for key in (*registry.ENTRIES, *settings) if "." in key or "_" in key]
    found = {
        key: [name for name in (*keys, *secrets) if name in text]
        + re.findall(r"\b\w+\.\w+_\w*\*?", text)
        for key, text in _texts(name, language).items()
        if key.startswith(("admin.", "config."))
    }
    assert {key: hits for key, hits in found.items() if hits} == {}


@pytest.mark.parametrize("name", ["mail", "telegram"])
def test_every_channel_asks_before_the_read_pointer(name):
    for language in catalog.languages():
        assert _texts(name, language)[f"admin.confirm.{name}.read_pointer"].endswith("?")
