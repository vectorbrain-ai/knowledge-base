"""Tests of `cli.admin.logic`: what the admin interface shows, plans and saves.

Config, secrets file and memory are real ones in the temp folder. The add-ons of a test lie as
packages in a folder of `features.addon_paths`; besides them the shipped ones are there.
"""

import dataclasses
import json
import logging
import socket
import sys
import threading
import types
from datetime import date, datetime, timedelta

import pytest

from tests import connector_example, quota_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from tests.environment.mail_world import CODE, MailWorld
from tests.environment.mail_world import SECRETS as MAIL_SECRETS
from tests.environment.telegram_replace import BOT_NAME
from tests.environment.telegram_replace import KEY as BOT_KEY
from tests.environment.telegram_world import BOSS, FOREIGN, TelegramWorld
from vbkb import addons, domain
from vbkb.addons.questions import state as question_state
from vbkb.addons.telegram import bot as telegram_bot
from vbkb.addons.telegram import channel as telegram_channel
from vbkb.base import catalog, clock, locks, processes
from vbkb.cli.admin import logic
from vbkb.config import (
    backup,
    config_reference,
    load,
    module_directory,
    registry,
    secret_store,
    write,
)
from vbkb.render import wording
from vbkb.rules import time_rule
from vbkb.storage import ledger

# A Monday, by day
NOW = datetime(2026, 10, 5, 10, 5, 0)
STATE = {
    "stamp",
    "language",
    "groups",
    "pages",
    "settings",
    "values",
    "modules",
    "secrets",
    "secrets_file",
    "dossier_editor",
    "texts",
}
# What is there of it when the config cannot be read
PROBLEM = {"problem", "language", "texts"}
SETTING = {
    "type",
    "default",
    "selection",
    "smallest",
    "largest",
    "also_allowed",
    "fields",
    "label",
    "unit",
    "explanation",
    "own",
}
MAIL_PASSWORD = "STOERMELDUNG_SMTP_PASS"
ALL_DAYS = [0, 1, 2, 3, 4, 5, 6]
KEY = "second.limit"
LIMIT = domain.AddonSettings(
    key=KEY, type="figure", default=3, explanation="A limit.", smallest=1, largest=9
)
WORDS = {
    "admin.page.second.title": "Second",
    "admin.page.second.intro": "What it does.",
    "admin.section.second.main.title": "Limits",
    "admin.section.second.main.text": "How far it goes.",
    f"admin.label.{KEY}": "Upper limit",
    f"config.{KEY}": "How far.",
    "second.secret.key": "Key of the second one",
}


def _page(name="second", *, group="system", section=None, **fields):
    section = {"name": "main", "fields": (domain.AdminField(key=KEY),), **(section or {})}
    return domain.AdminPage(
        name=name, group=group, sections=(domain.AdminSection(**section),), texts=WORDS, **fields
    )


def _catalog(words=WORDS):
    return catalog.Catalog(**{code: words for code in catalog.languages()})


class World:
    def __init__(self, root, monkeypatch):
        self.shelf = root / "shelf"
        self.shelf.mkdir()
        self.monkeypatch = monkeypatch
        self.places = test_locations.fresh_locations(root / "world", example=False)
        self.config = self.places.config
        self.secrets = root / "secrets" / "secrets.txt"
        self.change(
            {
                "features": {"addon_paths": [str(self.shelf)]},
                "machine": {"secrets_file": str(self.secrets)},
            }
        )
        self.admin = logic.Admin(self.config)

    def change(self, values):
        self.places.config_change(values)

    def addon(self, package="second", **supply):
        """A package in the further folder with these fixed names."""
        (self.shelf / package).mkdir()
        (self.shelf / package / "__init__.py").touch()
        name = f"vbkb.addons.{package}"
        module = types.ModuleType(name)
        for field, value in supply.items():
            setattr(module, field, value)
        self.monkeypatch.setitem(sys.modules, name, module)

    def state(self):
        state = self.admin.state()
        json.dumps(state)
        assert set(state) == STATE, state
        return state

    def save(self, changes, remove=(), reason="Test", stamp=None):
        answer = self.admin.save(stamp or self.admin.stamp(), changes, remove, reason)
        json.dumps(answer)
        return answer


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(addons, "__path__", list(addons.__path__))
    FakeClock(NOW).insert(monkeypatch, clock)
    before = catalog.language()
    yield World(tmp_path, monkeypatch)
    catalog.use(before)


def _module(state, name, kind="addon"):
    (found,) = [m for m in state["modules"] if (m["kind"], m["name"]) == (kind, name)]
    return found


def _found(state, name):
    (found,) = [page for page in state["pages"] if page["name"] == name]
    return found


def _keys(state):
    return [
        f["key"]
        for page in state["pages"]
        for section in page["sections"]
        for f in section["fields"]
    ]


# --- State ------------------------------------------------------------------------------------


def test_state_shows_every_setting_once(world):
    """Also those of what is switched off; every one has a name and an explanation."""
    world.addon(SETTINGS=(LIMIT,))
    state = world.state()
    keys = _keys(state)
    assert sorted(keys) == sorted(set(keys))
    hidden = set(state["settings"]) - set(keys)
    assert not hidden & set(registry.ENTRIES) and KEY in keys and "mail.imap.host" in keys
    assert set(state["settings"]) == set(state["values"]) >= set(registry.ENTRIES)
    for key, setting in state["settings"].items():
        assert set(setting) == SETTING, key
        assert setting["label"] and setting["explanation"], key
    groups = [group["name"] for group in state["groups"]]
    order = [groups.index(page["group"]) for page in state["pages"]]
    assert order == sorted(order) and all(group["title"] for group in state["groups"])


def test_state_describes_a_setting(world):
    state = world.state()
    limit = state["settings"]["times.quiet_window_start"]
    entry = registry.ENTRIES["times.quiet_window_start"]
    assert (limit["type"], limit["smallest"], limit["largest"]) == (
        "figure",
        entry.smallest,
        entry.largest,
    )
    assert limit["unit"] == "Uhr" and limit["default"] == entry.default and not limit["own"]
    assert state["settings"]["machine.memory"]["own"]
    volumes = state["settings"]["machine.volumes"]
    assert list(volumes["fields"]) == ["type", "path", "name"]
    assert all(f["label"] and f["explanation"] for f in volumes["fields"].values())


def test_page_gets_explanations_without_what_it_says_itself(world):
    """The sentence about the setup stands once per section, the numbers of the weekdays not at
    all beside buttons; the reference keeps both (`test_config_reference`)."""
    state = world.state()
    hints = {
        hint: wording.CORE.text(f"config_reference.hint.{hint}").strip()
        for hint in config_reference.HINTS
    }
    assert len(hints) == 3
    for key, setting in state["settings"].items():
        told = setting["explanation"]
        assert not [hint for hint, text in hints.items() if text in told], key
        assert not [hint for hint in hints if f"{{{hint}}}" in told], key
    for key in ("times.rest_days", "times.wake_every_h"):
        assert state["settings"][key]["explanation"], key


def test_a_part_that_contains_itself_ends_with_a_reference(world):
    page = world.state()["settings"]["dossier.page"]
    fields = page["fields"]["snippet"]["fields"]["fields"]
    assert "subfields" in fields["fields"]
    again = fields["fields"]["subfields"]
    assert again["repeats"] == "dossier.page.snippet.fields" and again["fields"] == {}


def test_table_fields_are_named_by_row_and_column(world):
    settings = world.state()["settings"]
    labels = {settings[f"{p}read.core_documents"]["label"] for p in ("", "supplement.")}
    assert len(labels) == 2 and all(logic.PART in label for label in labels)


def test_a_dotted_key_is_own_too(world):
    world.change({"times.active_days": 5})
    state = world.state()
    assert state["settings"]["times.active_days"]["own"]
    assert state["values"]["times.active_days"] == 5


def test_default_is_the_value_of_the_base(world):
    """What applies when the own entry is taken out."""
    base = world.config.with_name("base.json")
    base.write_text(json.dumps({"times": {"active_days": 11}, "language": "es"}), encoding="utf-8")
    world.change({"base": "base.json", "times": {"active_days": 5}})
    state = world.state()
    assert state["settings"]["times.active_days"]["default"] == 11
    assert state["settings"]["language"]["default"] == "es" and state["language"] == "de"
    assert world.save({}, ["times.active_days"])["ok"]
    after = world.state()
    assert after["values"]["times.active_days"] == 11
    assert not after["settings"]["times.active_days"]["own"]


def test_state_never_contains_a_secret_value(world):
    value = "correct-horse-battery"
    world.secrets.parent.mkdir()
    world.secrets.write_text(f"{MAIL_PASSWORD}={value}\n", encoding="utf-8")
    state = world.state()
    assert value not in json.dumps(state)
    assert all(set(secret) == {"name", "purpose", "is_set"} for secret in state["secrets"])
    is_set = {secret["name"]: secret["is_set"] for secret in state["secrets"]}
    assert is_set.pop(MAIL_PASSWORD) is True
    assert is_set and set(is_set.values()) == {False}


def test_unreadable_secrets_file_leaves_the_pages(world):
    world.secrets.parent.mkdir()
    world.secrets.write_bytes(b"\xff\xfe\x00")
    assert {secret["is_set"] for secret in world.state()["secrets"]} == {None}


@pytest.mark.parametrize(
    "file, entered", [("", False), ("secrets.txt", True), ("C:/x/secrets.txt", True)]
)
def test_state_says_whether_a_secrets_file_is_entered(world, file, entered):
    """Only that; a place that cannot be used shows as `is_set` none at the secrets."""
    world.change({"machine": {"secrets_file": file}})
    assert world.state()["secrets_file"] is entered


def test_own_and_learned_words_stay_apart(world):
    name = "read.core_documents"
    write.term_add(world.config, {name: ["learned"]}, "found")
    values = world.state()["values"]
    assert "learned" not in values[name] and values[f"supplement.{name}"] == ["learned"]
    assert world.save({name: [*values[name], "own"]})["changed"] == [name]
    raw = world.places.config_read()
    assert raw["read"]["core_documents"] == [*values[name], "own"]
    assert raw["supplement"]["read"]["core_documents"] == ["learned"]


@pytest.mark.parametrize("raw", [None, "", "{", "[]", '{"language": "xx"}'])
def test_unreadable_config_is_a_problem(world, raw):
    world.places.config_raw(raw)
    state, plan = world.admin.state(), world.admin.plan({})
    assert set(state) == PROBLEM and set(plan) == {"problem"}
    assert all(str(world.config) in answer["problem"] for answer in (state, plan))
    answer = world.save({"times.active_days": 5})
    assert (answer["ok"], answer["reason"]) == (False, "invalid")
    assert answer["messages"][0]["code"] == "config_unusable"
    assert not world.admin.secret(MAIL_PASSWORD, "x")["ok"]


def test_missing_required_location_is_a_problem_not_a_crash(world):
    world.change({"machine": {"work_dir": ""}})
    state = world.admin.state()
    assert set(state) == PROBLEM and "machine.work_dir" in state["problem"]


@pytest.mark.parametrize(
    ("raw", "language"),
    [
        ('{"language": "es", "times": {"active_days": "x"}}', "es"),
        ('{"base": "base.json", "times": {"active_days": "x"}}', "de"),
        ('{"language": "xx"}', registry.ENTRIES["language"].default),
        ("{", registry.ENTRIES["language"].default),
    ],
    ids=["file", "base", "unknown language", "nothing readable"],
)
def test_problem_comes_in_the_language_that_can_be_read(world, monkeypatch, raw, language):
    """With the texts of the interface, and only those, whatever language was set before."""
    monkeypatch.setattr(
        logic,
        "_CORE",
        logic._Words(
            catalog.Catalog(
                **{c: {"admin.ui.x": f"X {c}", "admin.group.x": "X"} for c in catalog.languages()}
            )
        ),
    )
    world.config.with_name("base.json").write_text('{"language": "de"}', encoding="utf-8")
    world.places.config_raw(raw)
    catalog.use("en_gb")
    state = world.admin.state()
    json.dumps(state)
    assert set(state) == PROBLEM
    assert (state["language"], state["texts"]) == (language, {"admin.ui.x": f"X {language}"})


# --- Add-ons ----------------------------------------------------------------------------------


def test_wrong_value_of_a_switched_off_addon_only_affects_it(world):
    world.addon(SETTINGS=(LIMIT,))
    world.addon("third", SETTINGS=(dataclasses.replace(LIMIT, key="third.limit"),))
    world.change({"second": {"limit": 99}})
    state = world.state()
    broken = _module(state, "second")
    assert KEY in broken["reason"] and broken["page"] is None and not broken["enabled"]
    assert KEY not in state["settings"]
    assert _module(state, "third")["reason"] == "" and "third.limit" in _keys(state)
    assert world.save({"times.active_days": 5})["ok"]


def test_switching_on_an_addon_with_a_wrong_value_is_refused(world):
    """It would make the whole config invalid, and nothing would run any more."""
    world.addon(SETTINGS=(LIMIT,))
    world.change({"second": {"limit": 99}})
    before = world.config.read_bytes()
    answer = world.save({"features.addons": ["second"]})
    (message,) = answer["messages"]
    assert message["code"] == "module_unusable" and "second" in message["label"]
    assert world.config.read_bytes() == before


def test_two_addons_with_the_same_key(world):
    """The one switched on stays, whatever the order of the names."""
    world.addon("first", SETTINGS=(LIMIT,))
    world.addon(SETTINGS=(LIMIT,))
    world.change({"features": {"addons": ["second"]}})
    state = world.state()
    assert _module(state, "second")["reason"] == "" and _module(state, "second")["enabled"]
    assert KEY in _module(state, "first")["reason"]
    assert _keys(state).count(KEY) == 1


def test_addon_that_is_nowhere_can_be_switched_off(world):
    world.change({"features": {"addons": ["gone"]}})
    gone = _module(world.state(), "gone")
    assert gone["enabled"] and gone["reason"] and gone["page"] is None
    assert world.save({"features.addons": []})["ok"]


def test_connector_and_calculator_in_use(world):
    world.addon("ai_example", CONNECTOR=connector_example.CONNECTOR)
    world.addon("quota_example", CALCULATOR=quota_example.CALCULATOR)
    world.change(
        {"ai": {"connector": "example", "quota": "example"}, "quota_example": {"share": 7}}
    )
    state = world.state()
    for kind in ("connector", "calculator"):
        assert [m["name"] for m in state["modules"] if m["kind"] == kind and m["enabled"]] == [
            "example"
        ]
    assert state["values"][quota_example.KEY] == 7
    assert _module(state, "example", "calculator")["commands"] == [quota_example.COMMAND]


def test_saving_a_connector_leaves_the_calculator(world):
    """The recommended one is only a suggestion."""
    connector = dataclasses.replace(connector_example.CONNECTOR, quota="brake")
    world.addon("ai_example", CONNECTOR=connector)
    before = world.state()
    assert _module(before, "example", "connector")["quota"] == "brake"
    assert world.save({"ai.connector": "example"})["changed"] == ["ai.connector"]
    assert world.state()["values"]["ai.quota"] == before["values"]["ai.quota"]


def test_state_hands_over_the_suggestions_of_a_field(world):
    """Any other text can still be saved."""
    setting = domain.AddonSettings(key=KEY, type="text", default="low")
    fields = (domain.AdminField(key=KEY, suggestions=("low", "high")),)
    page = _page(section={"fields": fields})
    world.addon(SETTINGS=(setting,), WORDING=_catalog(), ADMIN_PAGE=page)
    (field,) = _found(world.state(), "second")["sections"][0]["fields"]
    assert list(field["suggestions"]) == ["low", "high"]
    assert world.save({KEY: "other"})["ok"]


def test_state_hands_over_which_field_is_long(world):
    """Every page describes its fields the same way, so the browser needs no list of its own."""
    found = _found(world.state(), "dossier")["sections"]
    long = {field["key"]: field["long"] for section in found for field in section["fields"]}
    assert long["dossier.findings_filter"] is True and long["dossier.misc_caption"] is False


def test_own_page_of_an_addon(world):
    page = _page(section={"condition": (KEY, 3)})
    world.addon(SETTINGS=(LIMIT,), WORDING=_catalog(), ADMIN_PAGE=page)
    state = world.state()
    shown = _found(state, "second")
    assert (shown["title"], shown["intro"]) == ("Second", "What it does.")
    assert shown["addon"] == {"kind": "addon", "name": "second"}
    assert shown["sections"][0]["condition"] == {"key": KEY, "value": 3}
    assert state["settings"][KEY]["label"] == "Upper limit"
    assert _module(state, "second")["title"] == "Second"


@pytest.mark.parametrize(
    "page",
    [
        _page(order="x"),
        _page(section={"condition": (KEY,)}),
        _page(section={"condition": (KEY, object())}),
    ],
    ids=["order", "half condition", "condition without JSON"],
)
def test_badly_built_page_becomes_the_simple_one(world, page):
    world.addon(SETTINGS=(LIMIT,), WORDING=_catalog(), ADMIN_PAGE=page)
    state = world.state()
    (section,) = _found(state, "second")["sections"]
    assert section["name"] == "settings"
    assert [field["key"] for field in section["fields"]] == [KEY]
    assert _found(state, "times") and _found(state, "mail")


def test_page_with_the_name_of_a_core_page_becomes_the_simple_one(world):
    words = {k.replace(".second.", ".times."): v for k, v in WORDS.items()} | WORDS
    world.addon(SETTINGS=(LIMIT,), WORDING=_catalog(words), ADMIN_PAGE=_page("times"))
    state = world.state()
    assert _found(state, "times")["addon"] is None
    assert _found(state, "second")["sections"][0]["name"] == "settings"


@pytest.mark.parametrize(
    ("into", "before"), [("ai", "connector"), ("quota", "calculator"), ("faults", "encryption")]
)
def test_sections_stand_behind_the_choice(world, into, before):
    """On the pages with a choice directly behind it, elsewhere at the end."""
    for name in ("second", "third"):
        key = f"{name}.limit"
        words = {k.replace("second", name): v for k, v in WORDS.items()}
        page = domain.AdminPage(
            name=name,
            into=into,
            sections=(domain.AdminSection(name="main", fields=(domain.AdminField(key=key),)),),
        )
        setting = dataclasses.replace(LIMIT, key=key)
        world.addon(name, SETTINGS=(setting,), WORDING=_catalog(words), ADMIN_PAGE=page)
    state = world.state()
    sections = _found(state, into)["sections"]
    places = [(s["addon"] or {}).get("name", s["name"]) for s in sections]
    start = places.index(before)
    assert places[start : start + 3] == [before, "second", "third"]
    row = _module(state, "second")
    assert (row["page"], row["title"], row["intro"]) == (into, "Second", "What it does.")


@pytest.mark.parametrize("page", [None, _page()], ids=["simple page", "own page"])
@pytest.mark.parametrize("own", [(LIMIT,), ()], ids=["settings", "only secrets"])
def test_secret_on_no_page_stands_in_the_last_section(world, page, own):
    world.addon(
        SETTINGS=own,
        SECRETS={"SECOND_KEY": "second.secret.key"},
        WORDING=_catalog(),
        ADMIN_PAGE=page,
    )
    state = world.state()
    assert _found(state, "second")["sections"][-1]["secrets"] == ["SECOND_KEY"]
    (secret,) = [s for s in state["secrets"] if s["name"] == "SECOND_KEY"]
    assert secret == {"name": "SECOND_KEY", "purpose": "Key of the second one", "is_set": False}


def test_addon_without_settings_and_secrets_has_no_page(world):
    world.addon()
    state = world.state()
    assert _module(state, "second")["page"] is None and _module(state, "second")["reason"] == ""


# --- Saving -----------------------------------------------------------------------------------


@pytest.mark.parametrize("which", ["file", "base"])
def test_save_refuses_when_the_file_changed(world, which):
    base = world.config.with_name("base.json")
    base.write_text("{}", encoding="utf-8")
    world.change({"base": "base.json"})
    stamp = world.state()["stamp"]
    if which == "file":
        world.change({"times": {"active_days": 9}})
    else:
        base.write_text('{"times": {"active_days": 9}}', encoding="utf-8")
    before = world.config.read_bytes()
    answer = world.save({"times.overview_days": 5}, stamp=stamp)
    assert answer == {"ok": False, "reason": "changed_meanwhile", "messages": []}
    assert world.config.read_bytes() == before


@pytest.mark.parametrize("reason", ["", "  \n"])
def test_save_needs_a_reason(world, reason):
    before = world.config.read_bytes()
    answer = world.save({"times.active_days": 5}, reason=reason)
    assert answer == {"ok": False, "reason": "no_reason", "messages": []}
    assert world.config.read_bytes() == before


def test_save_writes_value_and_change_log(world):
    world.addon(SETTINGS=(LIMIT,))
    answer = world.save({"times.active_days": 5, KEY: 4}, reason="Because")
    assert answer == {"ok": True, "changed": ["times.active_days", KEY], "setup_again": False}
    assert world.places.config_read()["second"] == {"limit": 4}
    assert {change.reason for change in write.changes(world.config, 9)} == {"Because"}
    assert world.save({}) == {"ok": True, "changed": [], "setup_again": False}


def test_invalid_value_names_the_label_and_writes_nothing(world):
    labels = {key: s["label"] for key, s in world.state()["settings"].items()}
    before = world.config.read_bytes()
    answer = world.save({"times.quiet_window_start": 99, "times.active_days": 5})
    assert (answer["ok"], answer["reason"]) == (False, "invalid")
    (message,) = answer["messages"]
    assert message["code"] == "invalid_value"
    assert message["key"] == "times.quiet_window_start"
    assert message["label"] == labels["times.quiet_window_start"]
    assert "99" in message["detail"] and "quiet_window" not in message["detail"]
    assert world.config.read_bytes() == before


def test_invalid_value_in_a_list_names_the_place(world):
    source = {"type": "Projekt", "collection_folder": [{"depth": "deep"}]}
    (message,) = world.save({"storage.sources": [{"type": "A"}, source]})["messages"]
    fields = world.state()["settings"]["storage.sources"]
    folder = fields["fields"]["collection_folder"]
    parts = [fields["label"], "2", folder["label"], "1", folder["fields"]["depth"]["label"]]
    assert message["label"] == logic.PART.join(parts)


def test_invalid_value_at_the_repetition_of_a_part(world):
    """Fields in fields in fields: named as at the first occurrence."""
    inner = {"name": "c", "header": "yes"}
    field = {"name": "a", "subfields": [{"name": "b", "subfields": [inner]}]}
    page = [{"title": "T", "snippet": [{"part": "p", "fields": [field]}]}]
    (message,) = world.save({"dossier.page": page})["messages"]
    settings = world.state()["settings"]
    header = settings["dossier.page"]["fields"]["snippet"]["fields"]["fields"]["fields"]["header"]
    assert message["label"].endswith(logic.PART + header["label"])


def test_read_only_is_refused(world):
    before = world.config.read_bytes()
    for changes, remove in (({"machine.memory": "C:/x"}, []), ({}, ["machine.memory"])):
        answer = world.save({**changes, "times.active_days": 5}, remove)
        assert answer["reason"] == "invalid"
        assert [m["code"] for m in answer["messages"]] == ["read_only"]
    assert world.config.read_bytes() == before


def test_unknown_and_contradictory_keys_are_refused(world):
    answer = world.save({"foreign.key": 1, "times.active_days": 5}, ["times.active_days"])
    codes = [message["code"] for message in answer["messages"]]
    assert codes == ["unknown_setting", "set_and_removed"]


@pytest.mark.parametrize(
    ("before", "changes", "remove", "again"),
    [
        (ALL_DAYS, {"times.wake_every_h": 5}, [], True),
        (ALL_DAYS, {"times.active_days": 5}, [], False),
        (ALL_DAYS, {"times.rest_days": [5, 6]}, [], True),
        ([5, 6], {"times.rest_days": ALL_DAYS}, [], True),
        ([5, 6], {"times.wake_every_h": 5}, [], False),
        (ALL_DAYS, {}, ["times.rest_days"], True),
        (ALL_DAYS, {"times.rest_days": ALL_DAYS}, [], False),
    ],
)
def test_setup_again_only_for_wake_settings(world, before, changes, remove, again):
    world.change({"times": {"rest_days": before}})
    answer = world.save(changes, remove)
    assert answer["ok"] and answer["setup_again"] is again


# --- Secrets ----------------------------------------------------------------------------------


def test_secret_is_set_and_never_returned(world):
    value = "correct-horse-battery"
    assert world.admin.secret(MAIL_PASSWORD, value) == {"ok": True}
    assert world.secrets.read_text(encoding="utf-8") == f"{MAIL_PASSWORD}={value}\n"
    refused = [
        world.admin.secret("FOREIGN_KEY", value),
        world.admin.secret(MAIL_PASSWORD, f"{value}\nx"),
        world.admin.secret(MAIL_PASSWORD, " "),
    ]
    assert [answer["messages"][0]["code"] for answer in refused] == [
        "unknown_secret",
        "secret_refused",
        "secret_refused",
    ]
    assert value not in json.dumps(refused)
    assert secret_store.value(world.secrets, MAIL_PASSWORD) == value  # still the one before
    world.change({"machine": {"secrets_file": ""}})
    (message,) = world.admin.secret(MAIL_PASSWORD, value)["messages"]
    assert message["code"] == "no_secrets_file" and value not in message["detail"]
    assert message["label"]
    world.change({"machine": {"secrets_file": "secrets.txt"}})
    (message,) = world.admin.secret(MAIL_PASSWORD, value)["messages"]
    assert message["code"] == "secret_refused" and value not in message["detail"]


# --- Plan -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"times.wake_every_h": 3},
        {
            "times.wake_window_start": 20,
            "times.wake_window_end": 4,
            "times.wake_every_h": 2,
            "times.legacy_window_start": 1,
            "times.legacy_window_end": 5,
        },
        {
            "times.wake_every_h": 0,
            "times.wake_free_day_every_h": 0,
            "times.wake_night_every_h": 0,
        },
    ],
    ids=["by day", "over midnight", "distance 0"],
)
def test_plan_equals_time_rule(world, changes):
    changes = {"times.rest_days": ALL_DAYS, **changes}
    plan = world.admin.plan(changes)
    json.dumps(plan)
    assert set(plan) == {"energy_saving", "week", "next", "set_up", "quiet", "archive"}
    value = {**load.load(world.config).values, **changes}.__getitem__
    wake = time_rule.wake_from(value)
    following = time_rule.next_wake(NOW, wake)
    assert plan["energy_saving"] is True
    assert plan["week"] == [list(hours) for hours in time_rule.wake_times(wake)]
    assert plan["next"] == (None if following is None else clock.time_fact(following))
    assert (following is None) == (changes["times.wake_every_h"] == 0)
    assert plan["quiet"]["week"] == [list(range(24))] * 7


@pytest.mark.parametrize("set_up", [True, False])
def test_plan_says_whether_anything_wakes_this_computer(world, monkeypatch, set_up):
    """The hours stay as a preview, also where nothing is set up."""
    monkeypatch.setattr(processes, "wake_set_up", lambda: set_up)
    plan = world.admin.plan({"times.rest_days": ALL_DAYS})
    assert plan["set_up"] is set_up
    assert any(plan["week"]) and plan["next"]


def test_plan_shows_the_windows(world):
    """Rest days all day, a holiday in this week does not count."""
    changes = {
        "times.rest_days": [6],
        "times.holiday": [(date(2026, 10, 5) + timedelta(days=1)).isoformat()],
        "times.quiet_window_start": 22,
        "times.quiet_window_end": 2,
        "times.legacy_window_start": 3,
        "times.legacy_window_end": 5,
        "times.legacy_rest_days": [5],
        "ai.legacy_prepare": True,
    }
    plan = world.admin.plan(changes)
    night, whole = [0, 1, 22, 23], list(range(24))
    assert plan["energy_saving"] is False and plan["next"] is None
    assert plan["quiet"] == {"week": [night] * 6 + [whole], "hours": night}
    assert plan["archive"] == {
        "enabled": True,
        "week": [[3, 4]] * 5 + [whole, [3, 4]],
        "hours": [3, 4],
    }


def test_plan_with_an_invalid_value_is_a_problem(world):
    plan = world.admin.plan({"times.wake_every_h": -1})
    label = world.state()["settings"]["times.wake_every_h"]["label"]
    assert set(plan) == {"problem"} and plan["problem"].startswith(label)
    assert "week" in world.admin.plan({"times.active_days": "x", "foreign.key": 1})


# --- Nothing overwritten, nothing lost --------------------------------------------------------


def test_change_just_before_writing_is_not_overwritten(world, monkeypatch):
    """Somebody else writes after the last check of `save`, while `set_values` already runs."""
    stamp = world.state()["stamp"]
    set_values = write.set_values

    def late(*arguments, **further):
        world.change({"times": {"active_days": 9}})
        return set_values(*arguments, **further)

    monkeypatch.setattr(write, "set_values", late)
    answer = world.save({"times.active_days": 5}, stamp=stamp)
    assert answer == {"ok": False, "reason": "changed_meanwhile", "messages": []}
    assert world.places.config_read()["times"] == {"active_days": 9}


def test_failure_after_writing_is_no_refusal(world, monkeypatch):
    """Only the change log cannot be written: the value already stands in the config."""

    def locked(*_):
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(write, "_log", locked)
    answer = world.save({"times.active_days": 5})
    assert (answer["ok"], answer["reason"]) == (False, "aborted")
    (message,) = answer["messages"]
    assert message["code"] == "aborted" and "denied" in message["detail"]
    assert world.places.config_read()["times"] == {"active_days": 5}


def test_failure_before_writing_saved_nothing(world, monkeypatch):
    before = world.config.read_bytes()

    def full(*_, **__):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(write.files, "write_bytes", full)
    answer = world.save({"times.active_days": 5})
    assert (answer["ok"], answer["reason"]) == (False, "invalid")
    assert answer["messages"][0]["code"] == "config_unusable"
    assert world.config.read_bytes() == before


@pytest.mark.parametrize("when", ["broken before reading", "stamp not readable"])
def test_failure_before_the_release_saved_nothing(world, monkeypatch, when):
    """The config is another one afterwards, but writing had not been released yet."""
    set_values = write.set_values

    def locked(file):
        raise domain.RunImpossible(f"The config is not readable: {file}")

    def late(*arguments, **further):
        if when == "broken before reading":
            world.config.write_text("{", encoding="utf-8")
        else:
            monkeypatch.setattr(logic, "_bytes", locked)
        return set_values(*arguments, **further)

    stamp = world.admin.stamp()
    before = world.config.read_bytes()
    monkeypatch.setattr(write, "set_values", late)
    answer = world.save({"times.active_days": 5}, stamp=stamp)
    assert (answer["ok"], answer["reason"]) == (False, "invalid")
    assert answer["messages"][0]["code"] == "config_unusable"
    assert world.config.read_bytes() == (b"{" if when == "broken before reading" else before)


def _refuses_module(world, changes, remove=()):
    """The config is valid before and stays as it is; the message says which add-on and why."""
    world.state()
    before = world.config.read_bytes()
    answer = world.save(changes, remove)
    assert answer["ok"] is False
    (message,) = answer["messages"]
    assert message["code"] == "module_unusable" and message["key"] == "features.addons"
    assert message["label"].endswith(f"{logic.PART}second") and KEY in message["detail"]
    assert world.config.read_bytes() == before
    world.state()


def test_refused_save_leaves_language_and_search_path_as_they_were(world, tmp_path):
    """Both belong to the whole process, and an overview may run at the same time."""
    world.addon(SETTINGS=(LIMIT,))
    more = tmp_path / "more"
    more.mkdir()
    world.change({"second": {"limit": 99}})
    world.state()
    before = catalog.language(), list(addons.__path__)
    paths = [str(world.shelf), str(more)]
    changes = {"features.addons": ["second"], "language": "es", "features.addon_paths": paths}
    assert world.save(changes)["ok"] is False
    assert (catalog.language(), list(addons.__path__)) == before


def test_reset_does_not_switch_on_an_addon_with_a_wrong_value(world):
    world.addon(SETTINGS=(LIMIT,))
    base = world.config.with_name("base.json")
    base.write_text(json.dumps({"features": {"addons": ["second"]}}), encoding="utf-8")
    world.change({"base": "base.json", "features": {"addons": []}, "second": {"limit": 99}})
    _refuses_module(world, {}, ["features.addons"])


def test_wrong_value_is_noticed_behind_a_key_that_is_taken(world):
    world.addon("first", SETTINGS=(dataclasses.replace(LIMIT, largest=200),))
    world.addon(SETTINGS=(LIMIT,))
    world.change({"second": {"limit": 99}})
    _refuses_module(world, {"features.addons": ["second"]})


def test_wrong_value_is_noticed_when_the_needed_addon_comes(world):
    """Switched on, but stopped by what it lacks: with that it would run, and stop everything."""
    world.addon("first")
    world.addon(SETTINGS=(LIMIT,), NEED=("first",))
    world.change({"features": {"addons": ["second"]}, "second": {"limit": 99}})
    _refuses_module(world, {"features.addons": ["second", "first"]})
    assert world.save({"times.active_days": 5})["ok"]
    assert world.save({"features.addons": []})["ok"]


def test_wrong_value_is_noticed_when_a_new_folder_brings_the_addon(world):
    """The package is a real file here: only so it is missing without its folder."""
    world.addon()
    sys.modules.pop("vbkb.addons.second")
    code = f"from vbkb import domain\n\nSETTINGS = (domain.{LIMIT!r},)\n"
    (world.shelf / "second" / "__init__.py").write_text(code, encoding="utf-8")
    world.change({"features": {"addons": ["second"], "addon_paths": []}, "second": {"limit": 99}})
    _refuses_module(world, {"features.addon_paths": [str(world.shelf)]})


def test_wrong_value_is_noticed_when_the_folder_of_the_twin_leaves(world, tmp_path):
    """In two folders the add-on does not run; with one of them gone it does."""
    world.addon(SETTINGS=(LIMIT,))
    (tmp_path / "other" / "second").mkdir(parents=True)
    paths = [str(world.shelf), str(tmp_path / "other")]
    world.change(
        {"features": {"addons": ["second"], "addon_paths": paths}, "second": {"limit": 99}}
    )
    _refuses_module(world, {"features.addon_paths": paths[:1]})


def test_value_for_the_old_addon_is_checked_against_the_new_one(world):
    """Both share the key: 99 fits the one that runs, not the one that takes its place."""
    world.addon("first", SETTINGS=(dataclasses.replace(LIMIT, largest=200),))
    world.addon(SETTINGS=(LIMIT,))
    world.change({"features": {"addons": ["first"]}})
    _refuses_module(world, {"features.addons": ["second"], KEY: 99})
    assert world.save({"features.addons": ["second"], KEY: 9})["ok"]


def test_wrong_value_is_noticed_when_the_addon_in_the_way_goes(world):
    world.addon("first", SETTINGS=(dataclasses.replace(LIMIT, largest=200),))
    world.addon(SETTINGS=(LIMIT,))
    world.change({"features": {"addons": ["first", "second"]}, "second": {"limit": 99}})
    _refuses_module(world, {"features.addons": ["second"]})


def test_reset_is_checked_with_a_base_that_is_not_valid_alone(world):
    world.addon(SETTINGS=(LIMIT,))
    base = {"features": {"addons": ["second"]}, "times": {"active_days": "x"}}
    world.config.with_name("base.json").write_text(json.dumps(base), encoding="utf-8")
    world.change(
        {
            "base": "base.json",
            "features": {"addons": []},
            "times": {"active_days": 5},
            "second": {"limit": 99},
        }
    )
    _refuses_module(world, {}, ["features.addons"])


def test_addon_that_stays_stopped_does_not_block_another(world):
    """`second` still lacks `first`: its wrong value stops nothing."""
    world.addon("first")
    world.addon(SETTINGS=(LIMIT,), NEED=("first",))
    world.addon("third")
    world.change({"features": {"addons": ["second"]}, "second": {"limit": 99}})
    assert world.save({"features.addons": ["second", "third"]})["ok"]
    world.state()


def test_addon_without_what_it_needs_has_the_reason(world):
    """It keeps its page and its settings, only it does not run."""
    world.addon("first")
    world.addon(SETTINGS=(LIMIT,), NEED=("first",))
    assert _module(world.state(), "second")["reason"] == ""
    assert world.save({"features.addons": ["second"]})["ok"]
    state = world.state()
    row = _module(state, "second")
    assert "needs the add-on first" in row["reason"] and row["page"] == "second"
    assert KEY in state["settings"]
    assert world.save({"features.addons": ["second", "first"]})["ok"]
    assert _module(world.state(), "second")["reason"] == ""


def test_connector_without_calculator_has_a_reason(world):
    world.addon("ai_example", CONNECTOR=connector_example.CONNECTOR)
    world.change({"ai": {"connector": "example", "quota": ""}})
    assert "not running" in _module(world.state(), "example", "connector")["reason"]


def test_calculator_without_a_connector_is_no_fault(world):
    """The AI is off, that is a choice."""
    assert {module["reason"] for module in world.state()["modules"]} == {""}


@pytest.mark.parametrize("which", ["file", "base"])
def test_problem_names_the_file_that_cannot_be_read(world, which):
    """A folder in its place stands for a locked file."""
    place = world.config.with_name("base.json")
    if which == "file":
        place = world.config.with_name("folder.json")
        world.admin = logic.Admin(place)
    else:
        world.change({"base": "base.json"})
    place.mkdir()
    assert str(place) in world.admin.state()["problem"]


def test_read_only_stays_on_the_simple_page(world):
    fields = (domain.AdminField(key=KEY, read_only=True),)
    page = _page(order="x", section={"fields": fields})
    world.addon(SETTINGS=(LIMIT,), WORDING=_catalog(), ADMIN_PAGE=page)
    (section,) = _found(world.state(), "second")["sections"]
    assert section["name"] == "settings" and section["fields"][0]["read_only"]
    (message,) = world.save({KEY: 4})["messages"]
    assert message["code"] == "read_only"


# --- Paths and object lists as they stand in the file -----------------------------------------


def test_paths_are_shown_and_kept_as_written(world, monkeypatch):
    monkeypatch.setenv("VBKB_TEST_PLACE", "D:/nas")
    volumes = [
        {"type": "Projekt", "path": "%VBKB_TEST_PLACE%/a"},
        {"type": "Angebot", "path": "%VBKB_TEST_PLACE%/b"},
    ]
    world.change({"machine": {"volumes": volumes, "exchange": "%VBKB_TEST_PLACE%/in"}})
    state = world.state()
    values = state["values"]
    assert values["machine.exchange"] == "%VBKB_TEST_PLACE%/in"
    assert [v["path"] for v in values["machine.volumes"]] == [v["path"] for v in volumes]
    changed = [{**values["machine.volumes"][0], "name": "One"}, values["machine.volumes"][1]]
    assert world.save({"machine.volumes": changed})["ok"]
    written = world.places.config_read()["machine"]["volumes"]
    assert written == [{**volumes[0], "name": "One"}, volumes[1]]


def test_default_path_is_shown_as_written(world):
    default = world.state()["settings"]["machine.tar"]["default"]
    assert default == registry.ENTRIES["machine.tar"].default


SOURCES = [
    {"type": "A", "_why": "first", "typo": 1},
    {"type": "B", "_why": "second", "collection_folder": [{"pattern": "x", "_note": "inner"}]},
    {"type": "C", "order": 3},
]


@pytest.fixture
def sources(world):
    """The sources as the interface has them, and saving them: what then stands in the file."""
    world.change({"storage": {"sources": SOURCES}})
    shown = world.state()["values"]["storage.sources"]

    def save(new):
        assert world.save({"storage.sources": new})["ok"]
        return world.places.config_read()["storage"]["sources"]

    return shown, save


def test_unchanged_entries_stay_as_they_stand(sources):
    (a, b, c), save = sources
    assert save([a, b, {**c, "order": 4}]) == [*SOURCES[:2], {"type": "C", "order": 4}]


def test_removed_and_moved_entries_keep_their_own_comments(sources):
    (_, b, c), save = sources
    assert save([c, b]) == [SOURCES[2], SOURCES[1]]


def test_changed_entry_keeps_what_the_interface_does_not_know(sources):
    (a, b, c), save = sources
    folder = {**b["collection_folder"][0], "depth": 2}
    written = save([{**a, "type": "New"}, {**b, "collection_folder": [folder]}, c])
    assert written[0] == {**SOURCES[0], "type": "New"}
    assert written[1] == {
        **SOURCES[1],
        "collection_folder": [{"pattern": "x", "_note": "inner", "depth": 2}],
    }
    assert written[2] == SOURCES[2]


def test_changed_entry_after_a_removed_one_keeps_its_own_comment(sources):
    """Paired by what is still the same, not by the place."""
    (_, b, c), save = sources
    assert save([{**b, "order": 7}, c]) == [{**SOURCES[1], "order": 7}, SOURCES[2]]


def test_new_entry_gets_no_foreign_comment(sources):
    (a, b, c), save = sources
    written = save([a, b, c, {**c, "type": "D", "order": 9}])
    assert written[:3] == SOURCES and set(written[3]) == set(c)


def test_field_set_back_to_its_default(sources):
    (a, b, c), save = sources
    default = registry.fields(registry.ENTRIES["storage.sources"])["order"].default
    assert save([a, b, {**c, "order": default}])[2] == {"type": "C", "order": default}


def test_entries_of_the_base_come_as_they_stand_there(world):
    base = world.config.with_name("base.json")
    base.write_text(json.dumps({"storage": {"sources": SOURCES}}), encoding="utf-8")
    raw = world.places.config_read()
    own = {key: value for key, value in raw.items() if key != "storage"}
    world.places.config_write({**own, "base": "base.json"})
    a, b, _ = world.state()["values"]["storage.sources"]
    assert world.save({"storage.sources": [a, b]})["ok"]
    assert world.places.config_read()["storage"]["sources"] == SOURCES[:2]


# --- Actions and unknown senders --------------------------------------------------------------


class Channel:
    """The interface on a config with a channel whose other side is replaced: no real network."""

    def __init__(self, name, world):
        self.name = name
        self.world = world
        self.admin = logic.Admin(world.locations.config)

    def action(self, action, *arguments, confirmed=False, addon=None):
        answer = self.admin.action(addon or self.name, action, arguments, confirmed)
        json.dumps(answer)
        return answer

    def refused(self, action, *arguments, **further):
        answer = self.action(action, *arguments, **further)
        assert answer["ok"] is False and "lines" not in answer
        (message,) = answer["messages"]
        assert message["detail"]
        return message["code"]

    def page(self, name=None):
        return _found(self.admin.state(), name or self.name)

    def items(self):
        return self.world.locations.config_read()[self.name]["whitelist"]

    def read_pointer(self):
        book = ledger.open_ledger(
            self.world.locations.log_folder,
            tables=(question_state.read_pointer_table(self.name),),
        )
        return question_state.read_pointer(book, question_state.read_pointer_table(self.name))


@pytest.fixture
def telegram(tmp_path, monkeypatch):
    before = catalog.language()
    world = TelegramWorld.create(tmp_path, monkeypatch)
    yield Channel("telegram", world)
    ledger.close(ledger.open_ledger(world.locations.log_folder))
    catalog.use(before)


@pytest.fixture
def mail(tmp_path, monkeypatch):
    before = catalog.language()
    world = MailWorld.create(tmp_path, monkeypatch)
    yield Channel("mail", world)
    ledger.close(ledger.open_ledger(world.locations.log_folder))
    catalog.use(before)


def test_action_runs_only_the_known_commands(telegram):
    """Four commands, and only those that a running add-on brings itself."""
    for action in ("run", "set", "telegram-anything", "check", "telegram-", ""):
        assert telegram.refused(action) == "unknown_action", action
    telegram.world.a_places({"features": {"addons": ["questions", "telegram", "mobile_upload"]}})
    assert telegram.refused("storage-take-back", addon="mobile_upload") == "unknown_action"
    assert telegram.refused("questions-check", addon="questions") == "unknown_action"
    assert telegram.refused("telegram-check", addon="questions") == "unknown_action"
    assert telegram.refused("mail-check", addon="mail") == "not_running"
    assert telegram.refused("nothing-check", addon="nothing") == "not_running"
    assert telegram.world.telegram.queries == []


def test_actions_take_only_their_own_arguments(telegram):
    """Nothing gets to the command that the interface does not offer, such as another config."""
    for action, arguments in (
        ("telegram-check", ["--help"]),
        ("telegram-look-up", ["--config=x"]),
        ("telegram-read-pointer", ["--new", "--config=x"]),
        ("release", []),
        ("release", ["1"]),
        ("release", ["1", "a", "--config=x"]),
    ):
        code = telegram.refused(action, *arguments, confirmed=True)
        assert code == "bad_arguments", (action, arguments)
    assert telegram.world.telegram.queries == []


def test_every_page_names_its_actions(telegram):
    """Also of a channel that is switched off: its page is there to set it up."""
    actions = {page["name"]: page["actions"] for page in telegram.admin.state()["pages"]}
    assert {name: found for name, found in actions.items() if found} == {
        "mail": {"check": "mail-check", "read-pointer": "mail-read-pointer"},
        "telegram": {
            "check": "telegram-check",
            "read-pointer": "telegram-read-pointer",
            "look-up": "telegram-look-up",
            "release": "release",
        },
    }


def test_check_shows_the_name_of_the_bot(telegram):
    answer = telegram.action("telegram-check")
    assert answer["ok"] and BOT_NAME in " ".join(answer["lines"])
    assert BOT_KEY not in json.dumps(answer)


def test_check_of_mail_logs_in_at_both_and_never_names_a_secret(mail):
    answer = mail.action("mail-check")
    assert answer["ok"] and len(answer["lines"]) == 2
    assert len(mail.world.imap.connections) == len(mail.world.smtp.connections) == 1
    mail.world.imap.reject = "refused"
    answer = mail.action("mail-check")
    assert not answer["ok"] and "refused" in answer["lines"][0]
    assert CODE not in json.dumps(answer)


def test_failed_action_says_why(telegram):
    lock = locks.take(telegram_channel.lock_file(telegram.world.locations.work_dir))
    try:
        answer = telegram.action("telegram-look-up")
    finally:
        locks.release(lock)
    assert not answer["ok"] and "arbeitet gerade" in answer["lines"][0]


def test_read_pointer_asks_first(telegram):
    telegram.world.telegram.text("old", number=7, date=1_800_000_000)
    question = telegram.action("telegram-read-pointer")
    assert set(question) == {"confirm"} and "unbeantwortet" in question["confirm"]
    assert telegram.world.telegram.queries == [] and telegram.read_pointer() is None
    answer = telegram.action("telegram-read-pointer", confirmed=True)
    assert answer["ok"] and "angelegt" in answer["lines"][0]
    assert telegram.read_pointer().mark.startswith("7:")


def _names_no_command(answer):
    """The interface has buttons; what to type at the command line is only said there."""
    text = " ".join(answer["lines"])
    assert "vbkb" not in text and "--new" not in text


def test_existing_read_pointer_of_mail_names_no_command(mail):
    mail.action("mail-read-pointer", confirmed=True)
    answer = mail.action("mail-read-pointer", confirmed=True)
    assert answer["ok"] and "besteht schon" in answer["lines"][0]
    _names_no_command(answer)


def test_existing_read_pointer_only_anew_on_request(telegram):
    telegram.action("telegram-read-pointer", confirmed=True)
    telegram.world.telegram.text("later", number=9, date=1_800_000_000)
    before = telegram.read_pointer()
    answer = telegram.action("telegram-read-pointer", confirmed=True)
    assert answer["ok"] and "besteht schon" in answer["lines"][0]
    _names_no_command(answer)
    assert telegram.read_pointer() == before
    assert set(telegram.action("telegram-read-pointer", "--new")) == {"confirm"}
    assert telegram.action("telegram-read-pointer", "--new", confirmed=True)["ok"]
    assert telegram.read_pointer().mark.startswith("9:")


def test_look_up_and_release_an_unknown_sender(telegram):
    telegram.world.telegram.text("hallo", from_=FOREIGN, name="fremd", number=3)
    assert telegram.page()["senders"] == []
    answer = telegram.action("telegram-look-up")
    assert answer["ok"] and str(FOREIGN) in answer["lines"][0]
    _names_no_command(answer)
    (sender,) = telegram.page()["senders"]
    assert set(sender) == {"identifier", "name", "last"}
    assert (sender["identifier"], sender["name"]) == (str(FOREIGN), "@fremd")
    stamp = telegram.admin.stamp()
    answer = telegram.action("release", str(FOREIGN), "Neuer")
    assert answer["ok"] and "freigeschaltet" in answer["lines"][0]
    assert "AI disabled" not in " ".join(answer["lines"])  # only the lines of the channel
    assert {"identifier": str(FOREIGN), "name": "Neuer"} in telegram.items()
    assert telegram.page()["senders"] == []
    assert telegram.admin.stamp() != stamp
    log = telegram.world.locations.config.with_name(write.CHANGE_LOG).read_text(encoding="utf-8")
    assert "telegram.whitelist" in log


def test_name_that_looks_like_a_switch_is_a_name(telegram):
    assert telegram.action("release", str(FOREIGN), "--config=x")["ok"]
    assert telegram.items()[-1] == {"identifier": str(FOREIGN), "name": "--config=x"}
    answer = telegram.action("release", "-7", "Gruppe")
    assert not answer["ok"] and "-7" in answer["lines"][0]


def test_sender_name_with_markup_comes_as_plain_text(telegram):
    """Exactly as it came, neither escaped nor changed: showing it as text is up to the page."""
    name = "<b>x</b>"
    log_folder = telegram.world.locations.log_folder
    question_state.unknown_remember(log_folder, "telegram", str(FOREIGN), name)
    (sender,) = telegram.page()["senders"]
    assert sender["name"] == name
    assert telegram.action("release", sender["identifier"], name)["ok"]
    assert telegram.items()[-1]["name"] == name


def test_only_a_channel_that_remembers_has_unknown_senders(telegram):
    pages = {page["name"]: page["senders"] for page in telegram.admin.state()["pages"]}
    assert pages.pop("telegram") == []
    assert set(pages.values()) == {None}


def test_failing_senders_of_an_addon_stop_nothing(world):
    def senders(_):
        raise RuntimeError("broken")

    world.addon(SETTINGS=(LIMIT,), WORDING=_catalog(), ADMIN_PAGE=_page(senders=senders))
    assert _found(world.state(), "second")["senders"] == []


def _spoken(lines, code=0):
    """The commands of an add-on `second`, which only return `code`."""

    def command(arguments):
        lines.append(arguments)
        return code

    names = ("second-check", "second-read-pointer")
    return {name: (command, f"second.cli.{name.replace('-', '_')}.help") for name in names}


@pytest.fixture
def silent(world):
    """An add-on whose commands say nothing and which has no question of its own."""
    lines = []
    commands = _spoken(lines, code=1)
    words = {**WORDS, **{key: "Short help." for _, key in commands.values()}}
    world.addon(SETTINGS=(LIMIT,), WORDING=_catalog(words), ADMIN_PAGE=_page(), COMMANDS=commands)
    world.change({"features": {"addons": ["second"]}})
    return world, lines


def test_action_without_a_line_is_a_message(silent):
    world, lines = silent
    (message,) = world.admin.action("second", "second-check", [], False)["messages"]
    assert (message["code"], message["detail"]) == ("no_output", "return value 1")
    assert lines == [["--config", str(world.config)]]


def test_question_without_a_text_is_the_help_of_the_command(silent):
    world, lines = silent
    answer = world.admin.action("second", "second-read-pointer", [], False)
    assert answer == {"confirm": "Short help."} and lines == []


def test_action_with_an_unusable_config_is_a_message(telegram):
    telegram.world.locations.config.write_text("{", encoding="utf-8")
    assert telegram.refused("telegram-check") == "config_unusable"


def test_sender_list_and_secret_of_a_channel(telegram):
    """What a channel needs, saved by the interface: senders added and removed, its key set."""
    boss = {"identifier": str(BOSS), "name": "Chef"}
    new = {"identifier": "555", "name": "Neu"}
    for items in ([boss, new], [boss]):
        answer = telegram.admin.save(
            telegram.admin.stamp(), {"telegram.whitelist": items}, [], "Test"
        )
        assert answer["ok"] and answer["changed"] == ["telegram.whitelist"]
        assert telegram.items() == items
    assert telegram.admin.secret("TELEGRAM_TOKEN", "123:neu") == {"ok": True}
    assert secret_store.value(telegram.world.secrets_file, "TELEGRAM_TOKEN") == "123:neu"
    assert "123:neu" not in json.dumps(telegram.admin.state())


def test_secrets_at_the_extension_point_need_name_and_text_key():
    texts = catalog.Catalog(de={"a.secret": "x"}, en={"a.secret": "y"})
    assert module_directory._secrets({"A_PASS": "a.secret"}, texts) == (("A_PASS", "a.secret"),)
    assert "not a secret name" in module_directory._secrets({"a_pass": "a.secret"}, texts)
    assert "missing" in module_directory._secrets({"A_PASS": "a.other"}, texts)
    assert "needs a text key" in module_directory._secrets({"A_PASS": "a.secret"}, None)
    assert "not a mapping" in module_directory._secrets(["A_PASS"], texts)


def test_channels_bring_their_secrets(telegram):
    config = telegram.world.locations.config
    _, directory = module_directory.read(module_directory.settings.start(config))
    (found,) = [a for a in directory.addons if a.name == "telegram"]
    assert found.secrets == (("TELEGRAM_TOKEN", "telegram.secret.key"),)


def test_key_with_a_control_character_appears_nowhere(telegram, caplog):
    key = "123:Abcdefgh\tIjklmnop"
    assert telegram.admin.secret("TELEGRAM_TOKEN", key) == {"ok": True}
    for action in ("telegram-check", "telegram-look-up", "telegram-read-pointer"):
        answer = telegram.action(action, confirmed=True)
        assert not answer["ok"] and "key of the bot" in " ".join(answer["lines"])
        for text in (json.dumps(answer), caplog.text):
            assert "Abcdefgh" not in text and "Ijklmnop" not in text


def test_mail_password_the_server_cannot_take_is_a_reason(mail):
    """And the outgoing mail is still checked."""
    mail.world.secrets({**MAIL_SECRETS, "IMAP_PASS": "Schlüssel"})
    answer = mail.action("mail-check")
    assert not answer["ok"] and len(answer["lines"]) == 2
    assert "ASCII" in answer["lines"][0] and "Schl" not in json.dumps(answer)


def _with_command(world, command):
    words = {**WORDS, "second.cli.check": "Short help."}
    world.addon(
        SETTINGS=(LIMIT,),
        WORDING=_catalog(words),
        ADMIN_PAGE=_page(),
        COMMANDS={"second-check": (command, "second.cli.check")},
    )
    world.change({"features": {"addons": ["second"]}})


def _to_the_network():
    """What every connection does first; no name is asked for, nothing goes out."""
    socket.getaddrinfo("127.0.0.1", 9)


def test_action_gives_up_the_lock_at_the_network(world):
    lock, seen = threading.Lock(), []

    def command(_):
        seen.append(lock.locked())
        _to_the_network()
        seen.append(lock.locked())
        with lock:  # somebody else has it now: the end of the action must not take it away
            _to_the_network()
            seen.append(lock.locked())
        lock.acquire()
        return 1

    _with_command(world, command)
    world.admin.action("second", "second-check", [], False, lock)
    assert seen == [True, False, True] and lock.locked()
    lock.release()


def test_action_leaves_no_lock_behind(world):
    lock = threading.Lock()

    def command(_):
        raise RuntimeError("broken")

    _with_command(world, command)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            world.admin.action("second", "second-check", [], False, lock)
        assert not lock.locked()


def test_network_beside_an_action_does_not_touch_its_lock(world):
    lock, seen = threading.Lock(), []

    def command(_):
        aside = threading.Thread(target=_to_the_network)
        aside.start()
        aside.join()
        seen.append(lock.locked())
        return 1

    _with_command(world, command)
    world.admin.action("second", "second-check", [], False, lock)
    assert seen == [True] and not lock.locked()


def test_release_writes_under_the_lock(telegram, monkeypatch):
    lock, seen = threading.Lock(), []
    real = write.set_values

    def set_values(*arguments, **further):
        seen.append(lock.locked())
        return real(*arguments, **further)

    monkeypatch.setattr(write, "set_values", set_values)
    assert telegram.admin.action("telegram", "release", ["555", "Neu"], False, lock)["ok"]
    assert seen == [True] and not lock.locked()


def test_action_collects_only_its_own_lines(telegram, monkeypatch):
    """Neither those of another thread of the same add-on nor those of other parts."""
    own = logging.getLogger("vbkb.addons.telegram.cli")
    core = logging.getLogger("vbkb")
    before, levels = (core.level, list(core.handlers)), []
    real = telegram_bot.Bot.i

    def i(self):
        aside = threading.Thread(target=lambda: own.info("from another thread"))
        aside.start()
        aside.join()
        logging.getLogger("vbkb.addons.mail.cli").info("from another add-on")
        levels.append((core.level, list(core.handlers)))
        return real(self)

    monkeypatch.setattr(telegram_bot.Bot, "i", i)
    (line,) = telegram.action("telegram-check")["lines"]
    assert BOT_NAME in line and levels == [before]


# --- Backups ----------------------------------------------------------------------------------


def _backup(world, comment=""):
    """The name of a new backup, a minute after the one before."""
    clock.sleep(60)
    assert world.admin.backup(comment) == {"ok": True}
    return _backups(world)[0]["name"]


def _backups(world):
    answer = world.admin.backups()
    json.dumps(answer)
    assert answer["ok"]
    return answer["backups"]


def _restore(world, name, stamp=None):
    answer = world.admin.restore(stamp or world.admin.stamp(), name)
    json.dumps(answer)
    return answer


def _lying(world):
    return {p.name: p.read_bytes() for p in world.config.parent.iterdir() if p.is_file()}


def _refused(answer, reason, code):
    assert (answer["ok"], answer["reason"]) == (False, reason), answer
    assert [message["code"] for message in answer["messages"]] == [code]
    return answer["messages"][0]


def test_backups_come_newest_first_with_folder_and_comment(world):
    assert _backups(world) == []
    _backup(world, "one")
    name = _backup(world, "two")
    assert [entry["comment"] for entry in _backups(world)] == ["two", "one"]
    assert set(_backups(world)[0]) == {"name", "time", "comment"}
    answer = world.admin.backups()
    assert answer["folder"] == str(backup.location(world.config)) and answer["base"] == ""
    assert world.admin.backup_comment(name, "a\nb") == {"ok": True, "comment": "a b"}
    assert _backups(world)[0]["comment"] == "a b"


def test_base_elsewhere_is_named(world, tmp_path):
    shared = tmp_path / "shared.json"
    shared.write_text("{}", encoding="utf-8")
    world.change({"base": str(shared)})
    assert world.admin.backups()["base"] == str(shared)


def test_foreign_file_and_second_config_are_not_touched(world):
    """Neither backed up nor replaced, also with the secrets file and an old one beside them."""
    folder = world.config.parent
    world.change({"machine": {"secrets_file": str(folder / "secrets.txt")}})
    others = ("notes.json", "second.json", "secrets.txt", "secrets_old.txt")
    for name in others:
        (folder / name).write_text("{}", encoding="utf-8")
    name = _backup(world)
    held = backup.location(world.config) / name / "files"
    assert [p.name for p in held.iterdir()] == ["config.json"]
    world.save({"times.active_days": 9})
    for other in others:
        (folder / other).write_text('{"later": 4711}', encoding="utf-8")
        (held / other).write_text("{}", encoding="utf-8")  # not even if it lies in the backup
    before = _lying(world)
    assert world.admin.compare(name)["files"] == ["config.json"]
    answer = _restore(world, name)
    assert answer["ok"] and "4711" not in json.dumps(answer)
    lying = _lying(world)
    assert {other: lying[other] for other in others} == {other: before[other] for other in others}
    assert not [other for other in others if f"{other}.bak" in lying]


def test_config_that_cannot_be_read_is_not_backed_up(world):
    """Which file is its base is not known then."""
    world.places.config_raw("{")
    answer = world.admin.backup("")
    assert answer["messages"][0]["code"] == "config_unusable"
    assert _backups(world) == []


def test_compare_shows_now_and_afterwards(world):
    world.save({"times.active_days": 5})
    name = _backup(world)
    assert world.admin.compare(name) == {
        "ok": True,
        "stamp": world.admin.stamp(),
        "changes": [],
        "files": [],
        "not_running": [],
        "setup_again": False,
        "restart": False,
    }
    world.save({"times.active_days": 9, "times.rest_days": ALL_DAYS})
    before = _lying(world)
    answer = world.admin.compare(name)
    assert {c["key"]: (c["before"], c["after"]) for c in answer["changes"]} == {
        "times.active_days": (9, 5),
        "times.rest_days": (ALL_DAYS, list(registry.ENTRIES["times.rest_days"].default)),
    }
    assert answer["files"] == ["config.json"] and answer["setup_again"]
    assert _lying(world) == before


def test_restore_replaces_everything_and_keeps_the_change_log(world):
    base = world.config.with_name("base.json")
    base.write_text('{"times": {"active_days": 5}}', encoding="utf-8")
    world.change({"base": "base.json"})
    then = _lying(world)
    name = _backup(world, "good days")
    base.write_text('{"times": {"active_days": 7}}', encoding="utf-8")
    (world.config.parent / "own.json").write_text("{}", encoding="utf-8")
    world.save({"times.quiet_window_start": 21}, reason="Later")
    log = _lying(world)[write.CHANGE_LOG]
    answer = _restore(world, name)
    changed = {"times.active_days", "times.quiet_window_start"}
    assert answer["ok"] and set(answer["changed"]) == changed
    lying = _lying(world)
    assert {key: lying[key] for key in then} == then and "own.json" in lying
    assert lying[write.CHANGE_LOG].startswith(log)
    first, second, third = write.changes(world.config, 9)
    assert third.reason == "Later" and {first.key, second.key} == changed
    for change in (first, second):
        assert change.reason == "Sicherung vom 05.10.2026 10:06:00 zurückgespielt: good days"
    assert world.state()["values"]["times.active_days"] == 5


def _other_base(world):
    """A backup with the base `base.json`, while today another one applies; its name."""
    base = world.config.with_name("base.json")
    base.write_text('{"times": {"active_days": 5}}', encoding="utf-8")
    world.change({"base": "base.json"})
    name = _backup(world)
    world.config.with_name("today.json").write_text("{}", encoding="utf-8")
    world.change({"base": "today.json"})
    return base, name


def test_restore_compares_with_the_files_that_lie_there(world):
    """Also with a base that is none today."""
    base, name = _other_base(world)
    assert world.admin.compare(name)["files"] == ["config.json"]
    base.write_text("{}", encoding="utf-8")
    assert set(world.admin.compare(name)["files"]) == {"base.json", "config.json"}
    assert _restore(world, name)["ok"]
    assert world.state()["values"]["times.active_days"] == 5
    assert _lying(world)["today.json"] == b"{}"


def test_restore_that_cannot_take_back_a_former_base_is_aborted(world, monkeypatch):
    base, name = _other_base(world)
    base.write_text("{}", encoding="utf-8")
    _write_fails(
        monkeypatch,
        lambda path, data: path == world.config or (path == base and data == b"{}"),
    )
    _refused(_restore(world, name), "aborted", "aborted")


def test_restore_saves_the_present_state_first(world):
    world.save({"times.active_days": 5})
    name = _backup(world)
    world.save({"times.active_days": 9})
    assert _restore(world, name)["ok"]
    newest, oldest = _backups(world)
    assert oldest["name"] == name and "05.10.2026 10:06:00" in newest["comment"]
    assert _restore(world, newest["name"])["ok"]
    assert world.places.config_read()["times"]["active_days"] == 9


def test_restore_of_the_present_state_does_nothing(world):
    name = _backup(world)
    answer = {"ok": True, "changed": [], "setup_again": False, "restart": False}
    assert _restore(world, name) == answer
    assert len(_backups(world)) == 1


@pytest.mark.parametrize(
    ("content", "code"),
    [
        ("{", "backup_unusable"),
        ("[]", "backup_unusable"),
        ('{"times": {"active_days": "x"}}', "config_unusable"),
        ('{"base": "gone.json"}', "backup_unusable"),
        ('{"language": "en"}', "config_unusable"),
    ],
    ids=["broken", "no object", "wrong value", "without base", "without locations"],
)
def test_restore_of_a_broken_backup_changes_nothing(world, content, code):
    name = _backup(world)
    world.save({"times.active_days": 9})
    file = backup.location(world.config) / name / "files" / "config.json"
    file.write_text(content, encoding="utf-8")
    before = _lying(world)
    compared = world.admin.compare(name)
    assert not compared["ok"] and compared["messages"][0]["code"] == code
    assert _refused(_restore(world, name), "invalid", code)["detail"]
    assert _lying(world) == before and len(_backups(world)) == 1
    assert catalog.language() == "de"


def test_restore_checks_the_addons_that_would_run_then(world):
    world.addon(SETTINGS=(LIMIT,))
    world.change({"features": {"addons": ["second"]}, "second": {"limit": 5}})
    name = _backup(world)
    world.save({KEY: 7})
    assert [c["key"] for c in world.admin.compare(name)["changes"]] == [KEY]
    file = backup.location(world.config) / name / "files" / "config.json"
    raw = json.loads(file.read_text(encoding="utf-8"))
    file.write_text(json.dumps({**raw, "second": {"limit": 99}}), encoding="utf-8")
    message = _refused(_restore(world, name), "invalid", "module_unusable")
    assert message["label"].endswith("second")


def test_restore_brings_back_the_folder_of_an_addon(world):
    """Its settings are not known today; those that differ from the default are named."""
    world.addon(SETTINGS=(LIMIT, dataclasses.replace(LIMIT, key="second.other")))
    world.change({"features": {"addons": ["second"]}, "second": {"limit": 5}})
    name = _backup(world)
    world.save({"features.addon_paths": [], "features.addons": []}, [])
    assert KEY not in world.state()["settings"]
    changes = {c["key"]: (c["before"], c["after"]) for c in world.admin.compare(name)["changes"]}
    assert changes.pop(KEY) == (3, 5)
    assert set(changes) == {"features.addon_paths", "features.addons"}
    assert set(_restore(world, name)["changed"]) == {KEY, *changes}


def test_compare_says_which_addon_would_not_run(world):
    """Its folder is gone since: restoring stays possible."""
    world.addon(SETTINGS=(LIMIT,))
    world.change({"features": {"addons": ["second"]}, "second": {"limit": 5}})
    name = _backup(world)
    world.save({"features.addons": []}, [])
    assert world.admin.compare(name)["not_running"] == []
    world.monkeypatch.delitem(sys.modules, "vbkb.addons.second")
    (world.shelf / "second").rename(world.shelf / "elsewhere")
    answer = world.admin.compare(name)
    json.dumps(answer)
    assert answer["ok"] and [c["key"] for c in answer["changes"]] == ["features.addons"]
    (reason,) = answer["not_running"]
    assert "second" in reason
    assert _restore(world, name)["ok"]


@pytest.mark.parametrize("gone", ["connector", "quota"])
def test_compare_says_that_the_ai_would_not_run(world, gone):
    world.addon("ai_example", CONNECTOR=connector_example.CONNECTOR)
    ai = {"connector": "example", "quota": "example", gone: "gone"}
    name = _backup(world)
    file = backup.location(world.config) / name / "files" / "config.json"
    raw = json.loads(file.read_text(encoding="utf-8"))
    file.write_text(json.dumps({**raw, "ai": ai}), encoding="utf-8")
    answer = world.admin.compare(name)
    assert answer["ok"] and len(answer["not_running"]) == 1
    assert "gone" in answer["not_running"][0]


def test_folder_without_a_chosen_addon_is_no_reason(world, tmp_path):
    """The folder is missing, but everything that is switched on runs."""
    name = _backup(world)
    world.save({"times.active_days": 9})
    world.shelf.rename(tmp_path / "elsewhere")
    answer = world.admin.compare(name)
    assert answer["ok"] and answer["not_running"] == []


def _write_fails(monkeypatch, fits):
    real = write.files.write_bytes

    def full(path, data, **further):
        if fits(path, data):
            raise OSError(28, "No space left on device")
        real(path, data, **further)

    monkeypatch.setattr(write.files, "write_bytes", full)


def test_failed_restore_leaves_everything(world, monkeypatch):
    name = _backup(world)
    world.save({"times.active_days": 9})
    before = _lying(world)
    _write_fails(monkeypatch, lambda path, _: path == world.config)
    message = _refused(_restore(world, name), "invalid", "restore_failed")
    assert "No space" in message["detail"]
    bak = "config.json.bak"
    assert {**_lying(world), bak: b""} == {**before, bak: b""}


def test_restore_that_cannot_be_taken_back_is_aborted(world, monkeypatch):
    """The log fails after the config was replaced, and putting it back fails too."""
    name = _backup(world)
    world.save({"times.active_days": 9})
    now = world.config.read_bytes()

    def fits(path, data):
        return path.name == write.CHANGE_LOG or (path == world.config and data == now)

    _write_fails(monkeypatch, fits)
    _refused(_restore(world, name), "aborted", "aborted")


def test_restore_without_a_backup_of_the_present_state_does_not_begin(world, monkeypatch):
    name = _backup(world)
    world.save({"times.active_days": 9})
    before = _lying(world)

    def full(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(backup, "create", full)
    _refused(_restore(world, name), "invalid", "backup_failed")
    assert _lying(world) == before


def test_restore_checks_with_the_base_of_the_backup(world):
    base = world.config.with_name("base.json")
    base.write_text('{"times": {"active_days": 5}}', encoding="utf-8")
    world.change({"base": "base.json"})
    name = _backup(world)
    held = backup.location(world.config) / name / "files" / "base.json"
    # Today's would fit, that of the backup does not
    held.write_text('{"times": {"active_days": "x"}}', encoding="utf-8")
    _refused(_restore(world, name), "invalid", "config_unusable")
    # And the other way round: today's lacks what the backup brings
    machine = world.places.config_read()["machine"]
    held.write_text(json.dumps({"machine": machine}), encoding="utf-8")
    held.with_name("config.json").write_text('{"base": "base.json"}', encoding="utf-8")
    assert _restore(world, name)["ok"]
    assert world.state()["values"]["machine.memory"] == machine["memory"]


def test_restore_refuses_if_the_config_changed_meanwhile(world, monkeypatch):
    name = _backup(world)
    world.save({"times.active_days": 9})
    stamp = world.admin.stamp()
    world.change({"times": {"active_days": 8}})
    refused = {"ok": False, "reason": "changed_meanwhile", "messages": []}
    assert _restore(world, name, stamp) == refused
    create = backup.create

    def late(*arguments):
        world.change({"times": {"active_days": 7}})
        return create(*arguments)

    monkeypatch.setattr(backup, "create", late)
    assert _restore(world, name) == refused
    assert world.places.config_read()["times"]["active_days"] == 7


def test_restored_location_needs_a_restart(world, tmp_path):
    name = _backup(world)
    (tmp_path / "log2").mkdir()
    world.change({"machine": {"log_folder": str(tmp_path / "log2")}})
    assert world.admin.compare(name)["restart"]
    assert _restore(world, name)["restart"]


def test_unknown_backup_is_a_message(world):
    _backup(world)
    for name in ("..", "2020-01-01-000000", "../world/konfiguration"):
        assert world.admin.compare(name)["messages"][0]["code"] == "unknown_backup"
        assert world.admin.backup_comment(name, "x")["messages"][0]["code"] == "unknown_backup"
        _refused(_restore(world, name), "invalid", "unknown_backup")


def test_restore_speaks_the_language_of_now(world):
    """The backup was made in English; its check must not leave that behind."""
    world.save({"language": "en"})
    name = _backup(world)
    world.save({"language": "de"})
    assert world.admin.compare(name)["ok"] and catalog.language() == "de"
    assert _restore(world, name)["ok"]
    assert write.changes(world.config, 1)[0].reason.startswith("Sicherung vom ")
    assert _backups(world)[0]["comment"].startswith("Automatisch")
