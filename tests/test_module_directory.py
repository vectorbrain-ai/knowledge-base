"""Tests for `config.module_directory`: switched-on add-ons and chosen AI connector.

Uses the test add-on (`tests.addon_example`), the test connector (`tests.connector_example`)
and the test quota calculator (`tests.quota_example`) instead of the shipped add-ons.
"""

import dataclasses
import importlib
import logging
import sys
import types
from datetime import datetime
from pathlib import Path

import pytest

from tests import addon_example, connector_example, quota_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import addons, cli, domain
from vbkb.base import catalog, clock, log, processes
from vbkb.config import admin_shape, module_directory, settings
from vbkb.flows import ai_round, quota_report, run, service
from vbkb.storage import ledger

FAULT = domain.Severity.FAULT
TUESDAY_10 = datetime(2030, 6, 4, 10, 0, 0)
CORE = catalog.Catalog.of_package(catalog.CORE)


def _no_language(language: str) -> str:
    """The reason "no language file" from the core catalog, in the set language."""
    return CORE.text("check.no_language_file", language=language)


def _was_read(caplog) -> str:
    return "\n".join(r.getMessage() for r in caplog.records)


def _addon(name: str = "second", **supply) -> types.ModuleType:
    """An add-on module with the fixed names that the module directory reads."""
    module = types.ModuleType(f"vbkb.addons.{name}")
    for field, value in supply.items():
        setattr(module, field, value)
    return module


def _directory(
    tmp_path,
    enabled,
    ai_name="",
    ai_load=module_directory.connector,
    quota_name="example",
    quota_load=lambda name: quota_example.CALCULATOR,
):
    return module_directory.directory(
        enabled,
        ai_name,
        quota_name,
        tmp_path / "work_dir",
        ai_load=ai_load,
        quota_load=quota_load,
    )


# --- Without add-ons --------------------------------------------------------------------------


def test_without_add_ons_and_without_connector_the_directory_is_empty(tmp_path):
    """No switched-on add-ons means no modules."""
    empty = _directory(tmp_path, [])
    assert empty.connector is None and empty.addons == () and empty.findings == ()
    assert empty.addon_types == () and empty.tables == ()
    assert empty.settings == () and empty.daemons == ()


def test_default_no_add_ons_switched_on(tmp_path):
    locations = test_locations.fresh_locations(tmp_path, example=False)
    state = settings.for_round(settings.start(locations.config))
    assert state.value("features.addons") == []


# --- Loading add-ons --------------------------------------------------------------------------


def test_loads_a_switched_on_add_on_via_its_name(tmp_path):
    """What it brings stands under fixed names in the add-on module and is passed on."""
    with addon_example.mounted():
        directory = _directory(tmp_path, ["example"])
    (addon,) = directory.addons
    assert addon.name == "example"
    assert directory.addon_types == addon_example.ADDON_TYPES
    assert directory.tables == addon_example.TABLES
    assert directory.settings == addon_example.SETTINGS
    assert directory.daemons == (addon_example.daemon(tmp_path / "work_dir"),)
    assert directory.findings == ()


def test_add_on_not_switched_on_is_not_loaded(tmp_path):
    """Add-ons off - no service; the add-on is not even loaded."""
    with addon_example.mounted(None):  # loading it would fail
        directory = _directory(tmp_path, [])
    assert directory.addons == () and directory.daemons == () and directory.findings == ()


def test_add_on_without_anything_brought_is_complete(tmp_path):
    with addon_example.mounted(_addon(), name="second"):
        directory = _directory(tmp_path, ["second"])
    assert directory.addons == (module_directory.Addon(name="second"),)


def test_add_on_brings_its_catalog(tmp_path):
    """The display texts of an add-on stand under `WORDING`; without them it has no catalog."""
    own = catalog.Catalog(de={"second.a": "A"}, en={"second.a": "A"})
    with (
        addon_example.mounted(_addon(WORDING=own), name="second"),
        addon_example.mounted(_addon(), name="third"),
    ):
        directory = _directory(tmp_path, ["second", "third"])
    assert [p.wording for p in directory.addons] == [own, None]
    assert directory.findings == ()


def test_add_on_without_the_set_language_does_not_run(tmp_path, caplog):
    """A switched-on add-on whose catalog lacks the set language does not start; the check
    message names the add-on and the language, the others run."""
    own = catalog.Catalog(en={"second.a": "A"})
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(WORDING=own), name="second"),
        caplog.at_level(logging.WARNING, logger="vbkb"),
    ):
        directory = _directory(tmp_path, ["second", "example"])
    assert [p.name for p in directory.addons] == ["example"]
    (finding,) = directory.findings
    assert finding.severity is FAULT
    assert finding.text == f"Add-on second is not running: {_no_language('de')}"
    assert _no_language("de") in _was_read(caplog)


def test_add_on_with_other_languages_than_the_core_runs(tmp_path):
    """An add-on may bring fewer or more languages than the core; the set one must be there."""
    own = catalog.Catalog(de={"second.a": "A"}, xx={"second.a": "A"})
    with addon_example.mounted(_addon(WORDING=own), name="second"):
        directory = _directory(tmp_path, ["second"])
    assert [p.name for p in directory.addons] == ["second"] and directory.findings == ()


def test_connector_without_the_set_language_disables_the_ai(tmp_path):
    without_de = dataclasses.replace(
        connector_example.CONNECTOR, wording=catalog.Catalog(en={"example.a": "A"})
    )
    directory = _directory(tmp_path, [], ai_name="example", ai_load=lambda name: without_de)
    assert directory.connector is None
    (finding,) = directory.findings
    assert _no_language("de") in finding.text


HELP = "second.cli.second_do.help"


def _second_with_command(texts: catalog.Catalog) -> types.ModuleType:
    return _addon(COMMANDS={"second-do": (lambda arguments: 0, HELP)}, WORDING=texts)


def test_help_text_is_checked_in_the_languages_the_add_on_brings(tmp_path):
    """The help key must stand in every language of the add-on catalog — also in one the core
    does not have."""
    own = catalog.Catalog(de={HELP: "Tut nichts."}, en={HELP: "Does nothing."}, xx={})
    with addon_example.mounted(_second_with_command(own), name="second"):
        directory = _directory(tmp_path, ["second"])
    assert directory.addons == ()
    assert "(xx)" in directory.findings[0].text and HELP in directory.findings[0].text


def test_help_text_only_in_the_set_language_is_enough(tmp_path):
    own = catalog.Catalog(de={HELP: "Tut nichts."})
    with addon_example.mounted(_second_with_command(own), name="second"):
        directory = _directory(tmp_path, ["second"])
    assert [c.name for c in directory.commands] == ["second-do"] and directory.findings == ()


def test_reading_a_round_checks_the_language_of_the_config(tmp_path):
    """`read` sets the language of the config before loading the add-ons, so the check holds the
    language the round then speaks."""
    location = test_locations.fresh_locations(
        tmp_path,
        config={"language": "en", "features": {"addons": ["second"]}, "ai": {"connector": ""}},
    )
    own = catalog.Catalog(de={"second.a": "A"})
    start = settings.start(location.config)
    catalog.use("de")  # left over from an earlier round: `read` must set the config's language
    with addon_example.mounted(_addon(WORDING=own), name="second"):
        directory = module_directory.read(start)[1]
    assert catalog.language() == "en"
    assert directory.addons == ()
    assert directory.findings[0].text.endswith(_no_language("en"))


def test_add_on_named_twice_counts_once(tmp_path):
    with addon_example.mounted():
        directory = _directory(tmp_path, ["example", "example"])
    assert [p.name for p in directory.addons] == ["example"] and directory.findings == ()


# --- An add-on that does not run does not stop the others ------------------------------------


def test_not_installed_add_on_does_not_stop_the_others(tmp_path, caplog):
    """Reason in the log, check message for the overall check, the other add-on runs."""
    with addon_example.mounted(), caplog.at_level(logging.WARNING, logger="vbkb"):
        directory = _directory(tmp_path, ["gives_not", "example"])
    assert [p.name for p in directory.addons] == ["example"]
    (finding,) = directory.findings
    assert finding.severity is FAULT
    assert "gives_not" in finding.text and "cannot be loaded" in finding.text
    assert "gives_not" in _was_read(caplog) and "vbkb.addons.gives_not" in _was_read(caplog)


def test_add_on_whose_loading_raises_drops_out_alone(tmp_path, caplog):
    """A broken register of one module does not stop the other channels."""

    class Broken(types.ModuleType):
        def __getattr__(self, name):
            raise RuntimeError("beim Laden kaputt")

    with (
        addon_example.mounted(),
        addon_example.mounted(Broken("vbkb.addons.broken"), name="broken"),
        caplog.at_level(logging.WARNING, logger="vbkb"),
    ):
        directory = _directory(tmp_path, ["broken", "example"])
    assert [p.name for p in directory.addons] == ["example"]
    (finding,) = directory.findings
    assert "broken" in finding.text and "RuntimeError: beim Laden kaputt" in finding.text
    assert "RuntimeError: beim Laden kaputt" in _was_read(caplog)


def test_locked_add_on_module_is_not_loadable(tmp_path):
    with addon_example.mounted(None):
        directory = _directory(tmp_path, ["example"])
    assert directory.addons == () and "cannot be loaded" in directory.findings[0].text


def test_service_list_raises_only_this_add_on_drops_out(tmp_path):
    """The service list of an add-on raises - only it drops out ("services not determined"),
    the other brings its service."""

    def daemons(work_dir):
        raise OSError("Liste weg")

    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(daemons=daemons), name="second"),
    ):
        directory = _directory(tmp_path, ["second", "example"])
    assert [d.addon for d in directory.daemons] == ["example"]
    (finding,) = directory.findings
    assert "second" in finding.text and "daemons could not be determined" in finding.text
    assert "Liste weg" in finding.text


@pytest.mark.parametrize(
    "supply",
    [
        {"ADDON_TYPES": ("kein Begriff",)},
        {"TABLES": [domain.AddonType(name="wrong", addon="second", fields=("a",))]},
        {"SETTINGS": "second.value"},
        {"daemons": lambda work_dir: ["kein Dienst"]},
        {"daemons": "keine Funktion"},
        {"ADDON_TYPES": (domain.AddonType(name="foreign", addon="different", fields=("a",)),)},
        {"WORDING": {"de": {}, "en": {}}},
    ],
    ids=["addon_type", "table", "settings", "daemon", "daemon_list", "foreign_addon", "wording"],
)
def test_malformed_entry_topples_only_its_add_on(tmp_path, supply):
    """A malformed entry - only its add-on drops out, the other runs."""
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(**supply), name="second"),
    ):
        directory = _directory(tmp_path, ["second", "example"])
    assert [p.name for p in directory.addons] == ["example"]
    (finding,) = directory.findings
    assert finding.severity is FAULT and "second" in finding.text


@pytest.mark.parametrize("name", ["Gross", "../foreign", "with.point", "ai_example", ""])
def test_invalid_add_on_name_is_not_loaded(tmp_path, name):
    """Names under `ai_` belong to the AI connectors; only the name of an add-on is loaded."""
    with connector_example.mounted():
        directory = _directory(tmp_path, [name])
    assert directory.addons == ()
    (finding,) = directory.findings
    assert "not an add-on name" in finding.text


def test_key_in_the_section_of_the_core_topples_only_its_add_on(tmp_path):
    wrong = domain.AddonSettings(
        key="times.own", type="figure", default=1, explanation="Im Abschnitt des Kerns."
    )
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(SETTINGS=(wrong,)), name="second"),
    ):
        directory = _directory(tmp_path, ["second", "example"])
    assert [p.name for p in directory.addons] == ["example"]
    assert "times.own" in directory.findings[0].text


def test_explanation_missing_in_the_catalog_topples_only_its_add_on(tmp_path):
    """An add-on with a catalog: the explanation of each setting stands there as `config.<key>`;
    if it is missing, the add-on does not run."""
    own = domain.AddonSettings(key="second.value", type="text", default="", explanation="")
    texts = catalog.Catalog(de={"second.title": "Titel"}, en={"second.title": "Title"})
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(SETTINGS=(own,), WORDING=texts), name="second"),
    ):
        directory = _directory(tmp_path, ["second", "example"])
    assert [p.name for p in directory.addons] == ["example"]
    assert "second.value" in directory.findings[0].text


def test_explanation_in_the_catalog_lets_the_add_on_in(tmp_path):
    own = domain.AddonSettings(key="second.value", type="text", default="", explanation="")
    texts = catalog.Catalog(
        de={"config.second.value": "Ein Wert."}, en={"config.second.value": "A value."}
    )
    with addon_example.mounted(_addon(SETTINGS=(own,), WORDING=texts), name="second"):
        directory = _directory(tmp_path, ["second"])
    assert [p.name for p in directory.addons] == ["second"] and directory.findings == ()


def test_without_catalog_and_without_explanation_the_add_on_topples(tmp_path):
    own = domain.AddonSettings(key="second.value", type="text", default="", explanation="")
    with addon_example.mounted(_addon(SETTINGS=(own,)), name="second"):
        directory = _directory(tmp_path, ["second"])
    assert directory.addons == ()
    assert "second.value" in directory.findings[0].text


def test_key_of_another_add_on_topples_the_later_one(tmp_path):
    """Two add-ons with the same key: the first runs, the second does not."""
    duplicate = (dataclasses.replace(addon_example.SETTINGS[0], explanation="Derselbe Schlüssel."),)
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(SETTINGS=duplicate), name="second"),
    ):
        directory = _directory(tmp_path, ["example", "second"])
    assert [p.name for p in directory.addons] == ["example"]
    assert (
        "second" in directory.findings[0].text and addon_example.KEY in directory.findings[0].text
    )


def test_table_of_another_add_on_topples_the_later_one(tmp_path):
    equal = (
        domain.AddonTable(name=addon_example.TABLES[0].name, addon="second", columns=("quantity",)),
    )
    with (
        addon_example.mounted(),
        addon_example.mounted(_addon(TABLES=equal), name="second"),
    ):
        directory = _directory(tmp_path, ["example", "second"])
    assert [p.name for p in directory.addons] == ["example"]
    assert addon_example.TABLES[0].name in directory.findings[0].text


# --- The AI connector -------------------------------------------------------------------------


def test_loads_the_chosen_connector_with_tables_and_keys(tmp_path):
    with connector_example.mounted(), addon_example.mounted():
        directory = _directory(tmp_path, ["example"], "example")
    assert directory.connector.name == connector_example.NAME
    assert directory.calculator is quota_example.CALCULATOR
    assert directory.tables == (*connector_example.CONNECTOR.tables, *addon_example.TABLES)
    assert directory.settings == (
        *connector_example.SETTINGS,
        *quota_example.SETTINGS,
        *addon_example.SETTINGS,
    )
    assert directory.findings == ()


def test_empty_connector_is_ai_switched_off_without_issue(tmp_path):
    """Empty is a choice of the company, not an error."""
    assert _directory(tmp_path, [], "").connector is None
    assert _directory(tmp_path, [], "").findings == ()


def test_unloadable_connector_is_ai_switched_off_with_an_issue(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        directory = _directory(tmp_path, [], "gives_not")
    assert directory.connector is None
    (finding,) = directory.findings
    assert finding.severity is FAULT and "gives_not" in finding.text
    assert "AI disabled" in _was_read(caplog)


def test_connector_with_an_invalid_key_is_ai_switched_off(tmp_path, caplog):
    wrong = domain.AddonSettings(
        key="ai.own", type="text", default="", explanation="Im Abschnitt des Kerns."
    )
    broken = dataclasses.replace(connector_example.CONNECTOR, settings=(wrong,))
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        directory = _directory(tmp_path, [], "example", ai_load=lambda name: broken)
    assert directory.connector is None and directory.settings == ()
    assert "ai.own" in directory.findings[0].text
    assert "AI disabled" in _was_read(caplog)


def test_the_entry_point_loads_only_via_the_directory():
    """`cli.ai_connector` passes on to `module_directory.connector`."""
    with connector_example.mounted():
        assert cli.ai_connector("example") is module_directory.connector("example")


# --- The quota calculator ---------------------------------------------------------------------


JOB = domain.AiJob(task_type="key_facts", text="Read the documents.")


def test_loads_the_calculator_by_its_name():
    with quota_example.mounted():
        assert module_directory.calculator("example") is quota_example.CALCULATOR


@pytest.mark.parametrize("name", ["", "nope", "../foreign", "Gross"])
def test_calculator_that_is_empty_or_missing_is_none(name, caplog):
    with caplog.at_level(logging.INFO, logger="vbkb"):
        assert module_directory.calculator(name) is None
    assert "AI disabled" in _was_read(caplog)


def test_module_without_calculator_is_none(caplog):
    with quota_example.mounted(types.ModuleType("empty")):
        with caplog.at_level(logging.WARNING, logger="vbkb"):
            assert module_directory.calculator("example") is None
    assert "CALCULATOR" in _was_read(caplog)


@pytest.mark.parametrize("quota_name", ["nope", ""])
def test_connector_without_calculator_is_ai_switched_off(tmp_path, caplog, quota_name):
    """`ai.quota` unknown or empty → no connector, one check message."""
    with connector_example.mounted(), caplog.at_level(logging.WARNING, logger="vbkb"):
        directory = _directory(
            tmp_path,
            [],
            "example",
            quota_name=quota_name,
            quota_load=module_directory.calculator,
        )
    assert directory.connector is None and directory.calculator is None
    (finding,) = directory.findings
    assert finding.severity is FAULT
    if quota_name:
        assert finding.text == CORE.text("check.quota_unloadable", name=quota_name)
    else:
        assert finding.text == CORE.text("check.quota_missing")
    assert directory.settings == () and directory.commands == ()


def test_without_connector_the_calculator_is_not_loaded(tmp_path):
    asked: list[str] = []
    directory = _directory(
        tmp_path, [], "", quota_name="nope", quota_load=lambda name: asked.append(name)
    )
    assert asked == [] and directory.calculator is None and directory.findings == ()


def test_calculator_that_does_not_fit_is_ai_switched_off(tmp_path):
    """The calculator is checked like an add-on against what is already accepted: here a key
    the connector already brings."""
    clash = dataclasses.replace(quota_example.CALCULATOR, settings=connector_example.SETTINGS)
    with connector_example.mounted():
        directory = _directory(tmp_path, [], "example", quota_load=lambda name: clash)
    assert directory.connector is None and directory.calculator is None
    (finding,) = directory.findings
    head, tail = CORE.per_language["de"]["check.quota_unfit"].split("{reason}")
    assert finding.text.startswith(head.format(name="example"))
    assert finding.text.endswith(tail)


def test_put_together_takes_may_launch_and_display_from_the_calculator(tmp_path):
    """The connector says no and shows its own display; the composed one asks the calculator."""
    no = connector_example.connector(no=True)
    directory = _directory(tmp_path, [], "example", ai_load=lambda name: no)
    assert directory.connector.may_launch(None, domain.AiCategory.LEGACY, 1, None).allowed is True
    assert directory.connector.display(None) == quota_example.DISPLAY
    refusing = quota_example.calculator(no=True)
    directory = _directory(
        tmp_path, [], "example", ai_load=lambda name: no, quota_load=lambda name: refusing
    )
    release = directory.connector.may_launch(None, domain.AiCategory.REQUEST, 1, None)
    assert release.allowed is False and release.reason == quota_example.REASON_NO


def test_compose_hands_on_the_number_of_agents():
    """`agents` comes from the calculator, never from the connector; without it `None`."""

    def agents(settings) -> int:
        return 3

    connector = dataclasses.replace(connector_example.CONNECTOR, agents=lambda settings: 9)
    with_number = dataclasses.replace(quota_example.CALCULATOR, agents=agents)
    assert module_directory.compose(connector, with_number).agents is agents
    assert module_directory.compose(connector, quota_example.CALCULATOR).agents is None


def _plain(answer: domain.AiAnswer) -> domain.AiConnector:
    return domain.AiConnector(name="plain", launch=lambda settings, job: answer)


def test_launch_records_answer_and_begin_at_the_calculator(tmp_path, monkeypatch):
    begin = datetime(2030, 6, 4, 10, 0)
    monkeypatch.setattr(clock, "now", lambda: begin)
    answer = domain.AiAnswer(text="ok", model="m", sent_kb=3)
    recorded: list = []
    noting = quota_example.calculator(recorded=recorded)
    directory = _directory(
        tmp_path,
        [],
        "plain",
        ai_load=lambda name: _plain(answer),
        quota_load=lambda name: noting,
    )
    assert directory.connector.launch(None, JOB) is answer
    assert recorded == [(JOB, answer, begin)]


def test_record_raises_the_answer_still_comes_back(tmp_path, caplog):
    """`record` raises → the connector's answer unchanged, one warning."""
    answer = domain.AiAnswer(text="ok")
    failing = quota_example.calculator(record_raises=RuntimeError("disk full"))
    directory = _directory(
        tmp_path,
        [],
        "plain",
        ai_load=lambda name: _plain(answer),
        quota_load=lambda name: failing,
    )
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert directory.connector.launch(None, JOB) is answer
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and "disk full" in warnings[0].getMessage()


def test_check_brings_the_findings_of_connector_and_calculator(tmp_path):
    warning = domain.Severity.WARNING
    noisy = quota_example.calculator(notice=warning)
    directory = _directory(
        tmp_path,
        [],
        "example",
        ai_load=lambda name: connector_example.connector(notice=domain.Severity.FAULT),
        quota_load=lambda name: noisy,
    )
    assert list(directory.connector.check(None)) == [
        domain.CheckFinding(
            text=connector_example.NOTICE_TEXT[domain.Severity.FAULT], severity=FAULT
        ),
        domain.CheckFinding(text=quota_example.NOTICE_TEXT, severity=warning),
    ]


def test_check_without_check_on_either_side_reports_nothing(tmp_path):
    silent = dataclasses.replace(quota_example.CALCULATOR, check=None)
    directory = _directory(
        tmp_path,
        [],
        "plain",
        ai_load=lambda name: _plain(domain.AiAnswer(text="ok")),
        quota_load=lambda name: silent,
    )
    assert list(directory.connector.check(None)) == []


@pytest.mark.parametrize("name", ["quota_x", "quota_example"])
def test_add_on_name_under_quota_is_refused(tmp_path, name):
    """Names under `quota_` belong to the quota calculators."""
    with quota_example.mounted():
        directory = _directory(tmp_path, [name])
    assert directory.addons == ()
    (finding,) = directory.findings
    assert "not an add-on name" in finding.text and "quota_" in finding.text


# --- Reading the config with the keys of the add-ons ------------------------------------------


@pytest.fixture
def location(tmp_path):
    locations = test_locations.fresh_locations(
        tmp_path / "locations",
        config={
            "features": {"addons": ["example"]},
            "ai": {"connector": "example", "quota": "example"},
            "example": {"limit": 5},
            "ai_example": {"answer": "aus der Anpassung"},
            "foreign": {"value": 1},
        },
        example=False,
    )
    with connector_example.mounted(), quota_example.mounted(), addon_example.mounted():
        yield locations
    log.setup()
    if (locations.log_folder / ledger.FILE_NAME).exists():
        ledger.close(ledger.open_ledger(locations.log_folder))


def test_reading_knows_the_keys_of_add_on_and_connector(location, caplog):
    start = settings.start(location.config)
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        state, directory = module_directory.read(start)
    assert state.value(addon_example.KEY) == 5
    assert state.value(connector_example.ANSWER_KEY) == "aus der Anpassung"
    assert directory.connector.name == connector_example.NAME
    assert directory.calculator is quota_example.CALCULATOR
    assert [p.name for p in directory.addons] == ["example"]
    assert "unknown key: foreign" in _was_read(caplog)
    assert "unknown key: example" not in _was_read(caplog)
    assert "unknown key: ai_example" not in _was_read(caplog)
    assert "unknown key: quota_example" not in _was_read(caplog)
    assert module_directory.for_round(start).value(addon_example.KEY) == 5


def test_keys_of_an_add_on_are_checked_like_those_of_the_core(location):
    location.config_change({"example": {"limit": 0}})
    with pytest.raises(domain.RunImpossible, match="example.limit"):
        module_directory.for_round(settings.start(location.config))


def test_key_of_a_switched_off_add_on_is_unknown(location, caplog):
    """Switched off means: its keys have no effect (and are not checked)."""
    location.config_change({"features": {"addons": []}, "example": {"limit": 0}})
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        state = module_directory.for_round(settings.start(location.config))
    assert "unknown key: example (has no effect)" in _was_read(caplog)
    with pytest.raises(KeyError):
        state.value(addon_example.KEY)


def test_with_own_loader_for_the_connector(location):
    """The AI round passes its loader along (samples); it gets the name from `ai.connector`."""
    mentioned: list[str] = []
    state, directory = module_directory.read(
        settings.start(location.config),
        ai_load=lambda name: mentioned.append(name) or connector_example.CONNECTOR,
    )
    assert mentioned == ["example"] and directory.connector.name == connector_example.NAME


def test_ledger_opens_with_add_on_types_and_tables_of_the_directory(location):
    """Add-on types and tables go explicitly to `ledger.open`."""
    _, directory = module_directory.read(settings.start(location.config))
    book = ledger.open_ledger(
        location.log_folder, addons=directory.addon_types, tables=directory.tables
    )
    assert set(book.addons) == {"example_message"}
    assert set(book.tables) == {"example_counter", "ai_example_call"}


# --- All processes know the keys of the add-ons ----------------------------------------------


@pytest.fixture
def fake_clock(monkeypatch):
    posed = FakeClock(TUESDAY_10)
    posed.insert(monkeypatch, clock)
    return posed


def _without_unknown_addon_key(caplog) -> None:
    text = _was_read(caplog)
    assert "unknown key: ai_example" not in text
    assert "unknown key: example" not in text
    assert "unknown key: foreign" in text


def test_manual_ingest_knows_the_keys(location, fake_clock, caplog):
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        run.poll(location.config)
        run.case(location.config, "9999")
    _without_unknown_addon_key(caplog)


def test_service_without_ai_knows_the_keys_and_starts_the_service(
    location, fake_clock, caplog, monkeypatch
):
    """The service reads with the keys, also without an AI round (`load` empty), and passes the
    services of the switched-on add-ons to the tick."""
    started: list[list[str]] = []
    monkeypatch.setattr(
        processes, "detached", lambda command, **more: started.append(list(command)) or 4711
    )
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        result = service.launch(location.config, rounds=1)
    assert result.outcome is service.Outcome.FINISH
    _without_unknown_addon_key(caplog)
    assert [command[-1] for command in started] == [addon_example.MODULE]


def test_service_with_a_switched_off_add_on_starts_no_service(location, fake_clock, monkeypatch):
    """Add-ons off - the tick starts nothing."""
    location.config_change({"features": {"addons": []}})
    started: list[list[str]] = []
    monkeypatch.setattr(
        processes, "detached", lambda command, **more: started.append(list(command)) or 4711
    )
    service.launch(location.config, rounds=1)
    assert started == []


def test_service_with_an_unloadable_add_on_starts_the_others(location, fake_clock, monkeypatch):
    """The unloadable add-on starts nothing, the other its service."""
    location.config_change({"features": {"addons": ["gives_not", "example"]}})
    started: list[list[str]] = []
    monkeypatch.setattr(
        processes, "detached", lambda command, **more: started.append(list(command)) or 4711
    )
    service.launch(location.config, rounds=1)
    assert [command[-1] for command in started] == [addon_example.MODULE]


def test_ai_process_knows_the_keys(location, fake_clock, caplog):
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        ai_round.launch(location.config, load=cli.ai_connector, once=True)
        quota_report.quota_report(location.config, load=cli.ai_connector)
        ai_round.ai_reenable(location.config)
    _without_unknown_addon_key(caplog)


def test_compose_keeps_cost_quota_and_questions():
    """The composed connector hands the answer through unchanged (`cost` too) to `record` and
    back, and keeps `quota` and `questions` of the connector."""
    answer = domain.AiAnswer(text="ok", cost=0.25)
    recorded = []

    def questions(config, console) -> int:
        return 0

    connector = domain.AiConnector(
        name="alpha", launch=lambda s, j: answer, quota="brake", questions=questions
    )
    calculator = domain.QuotaCalculator(
        name="brake",
        may_launch=lambda s, c, n, t: domain.AiRelease(allowed=True),
        record=lambda s, j, a, b: recorded.append(a),
        display=lambda s: "",
    )
    composed = module_directory.compose(connector, calculator)
    assert composed.quota == "brake" and composed.questions is questions
    assert composed.launch(None, domain.AiJob(task_type="inquiry", text="?")) is answer
    assert recorded == [answer] and recorded[0].cost == 0.25


def test_compose_keeps_the_admin_page():
    page = domain.AdminPage(name="ai_alpha", group="system")
    connector = domain.AiConnector(name="alpha", launch=lambda s, j: None, admin_page=page)
    assert module_directory.compose(connector, quota_example.CALCULATOR).admin_page is page


# --- Admin pages and the offers of all add-on folders -----------------------------------------

OWN_KEY = "second.limit"
OWN_SETTINGS = (
    domain.AddonSettings(key=OWN_KEY, type="figure", default=3, explanation="A limit."),
)
SIMPLE_PAGE = admin_shape.fallback("second", OWN_SETTINGS)
PAGE_TEXTS = {
    "admin.page.second.title": "Second",
    "admin.page.second.intro": "What the second one does.",
    "admin.section.second.main.title": "Limits",
    "admin.section.second.main.text": "How far it goes.",
    f"admin.label.{OWN_KEY}": "Limit",
}


def _page(*, texts=PAGE_TEXTS, **section) -> domain.AdminPage:
    section = {"name": "main", "fields": (domain.AdminField(key=OWN_KEY),), **section}
    return domain.AdminPage(
        name="second",
        group="system",
        sections=(domain.AdminSection(**section),),
        texts=texts,
    )


@pytest.fixture
def shelf(tmp_path, monkeypatch):
    """A further add-on folder on the search path: `shelf(package, module)` puts a package there
    and mounts `module` for it (`None`: Python finds none)."""
    folder = tmp_path / "shelf"
    folder.mkdir()
    monkeypatch.setattr(addons, "__path__", [str(module_directory.OWN_FOLDER), str(folder)])

    def put(package: str, module: object) -> None:
        (folder / package).mkdir()
        (folder / package / "__init__.py").touch()
        monkeypatch.setitem(sys.modules, f"vbkb.addons.{package}", module)

    put.folder = folder
    return put


def _offers(tmp_path) -> dict[tuple[str, str], module_directory.Offer]:
    return {(o.kind, o.name): o for o in module_directory.offers(tmp_path / "work_dir")}


def test_offers_lists_switched_off_addons(tmp_path, shelf):
    """Everything in the folders is offered with what it brings, whatever a config switches on."""
    shelf("example", addon_example)
    offers = _offers(tmp_path)
    for name in ("mail", "mobile_upload", "questions", "telegram"):
        offer = offers["addon", name]
        assert offer.reason == "" and offer.settings and offer.wording is not None
    assert offers["addon", "mail"].need == ("questions",)
    assert offers["addon", "mail"].secrets
    example = offers["addon", "example"]
    assert example.settings == addon_example.SETTINGS
    assert [command.name for command in example.commands] == [addon_example.COMMAND]


def test_offers_lists_connectors_and_calculators(tmp_path, shelf):
    """Their names are the values of `ai.connector` and `ai.quota`."""
    shelf("ai_example", types.SimpleNamespace(CONNECTOR=connector_example.CONNECTOR))
    shelf("quota_example", quota_example)
    offers = _offers(tmp_path)
    assert offers["connector", "claude"].reason == ""
    assert offers["calculator", "brake"].reason == ""
    quotas = {name: offers[name].quota for name in (("connector", "claude"), ("addon", "mail"))}
    assert quotas == {("connector", "claude"): "brake", ("addon", "mail"): ""}
    connector = offers["connector", "example"]
    assert connector.reason == "" and connector.settings == connector_example.CONNECTOR.settings
    calculator = offers["calculator", "example"]
    assert calculator.reason == "" and calculator.commands == quota_example.CALCULATOR.commands
    assert calculator.settings == quota_example.CALCULATOR.settings


def test_offers_leave_out_folders_that_are_no_package(tmp_path, shelf):
    """A folder left over without `__init__.py` (only `__pycache__` in it) is no add-on."""
    (shelf.folder / "left_over" / "__pycache__").mkdir(parents=True)
    (shelf.folder / "__pycache__").mkdir()
    names = {name for _, name in _offers(tmp_path)}
    assert not names & {"left_over", "__pycache__"}


def test_offers_go_on_without_a_folder_that_cannot_be_listed(tmp_path, shelf, monkeypatch, caplog):
    """A share that denies listing must not take the other add-ons along."""
    shelf("example", addon_example)
    listing = Path.iterdir

    def denied(path):
        if path == shelf.folder:
            raise PermissionError(13, "denied on purpose")
        return listing(path)

    monkeypatch.setattr(Path, "iterdir", denied)
    offers = _offers(tmp_path)
    assert ("addon", "mail") in offers and ("addon", "example") not in offers
    assert "denied on purpose" in caplog.text


def _raises(work_dir):
    raise RuntimeError("broken on purpose")


@pytest.mark.parametrize(
    ("package", "module", "key", "part"),
    [
        ("second", None, ("addon", "second"), "cannot be loaded"),
        ("second", _addon(daemons=_raises), ("addon", "second"), "broken on purpose"),
        ("second", _addon(SETTINGS=7), ("addon", "second"), "SETTINGS is not a list"),
        (
            "second",
            _addon(SETTINGS=(domain.AddonSettings(key="ai.own", type="text", default=""),)),
            ("addon", "second"),
            "ai.own",
        ),
        ("Second", _addon("Second"), ("addon", "Second"), "not an add-on name"),
        ("ai_second", None, ("connector", "second"), "ai_second"),
        ("ai_second", _addon("ai_second"), ("connector", "second"), "CONNECTOR"),
        ("quota_second", None, ("calculator", "second"), "quota_second"),
        ("quota_second", _addon("quota_second"), ("calculator", "second"), "CALCULATOR"),
        ("mail", _addon("mail"), ("addon", "mail"), str(module_directory.OWN_FOLDER / "mail")),
    ],
)
def test_a_broken_addon_has_a_reason(tmp_path, shelf, package, module, key, part):
    """It stays in the list with its reason and brings nothing; the others are unharmed."""
    shelf(package, module)
    offers = _offers(tmp_path)
    broken = offers[key]
    assert part in broken.reason
    assert broken.settings == () and broken.commands == () and broken.admin_page is None
    assert offers["addon", "telegram"].reason == ""


def _exits(work_dir):
    sys.exit(3)


@pytest.mark.parametrize(
    ("package", "key"),
    [
        ("second", ("addon", "second")),
        ("ai_second", ("connector", "second")),
        ("quota_second", ("calculator", "second")),
    ],
)
def test_an_addon_that_exits_on_loading_has_a_reason(tmp_path, shelf, package, key):
    """`sys.exit()` in the module does not end the program; the others are unharmed."""
    (shelf.folder / package).mkdir()
    (shelf.folder / package / "__init__.py").write_text(
        "import sys\n\nsys.exit(3)\n", encoding="utf-8"
    )
    importlib.invalidate_caches()
    offers = _offers(tmp_path)
    assert "SystemExit: 3" in offers[key].reason and package in offers[key].reason
    assert offers[key].settings == () and offers[key].admin_page is None
    assert offers["addon", "telegram"].reason == ""


def test_an_addon_whose_function_exits_has_a_reason(tmp_path, shelf):
    shelf("second", _addon(daemons=_exits, SETTINGS=OWN_SETTINGS))
    offers = _offers(tmp_path)
    assert "SystemExit: 3" in offers["addon", "second"].reason
    assert offers["addon", "second"].settings == ()
    assert offers["addon", "telegram"].reason == ""


def test_an_interruption_by_the_user_ends_the_offers(tmp_path, shelf):
    def interrupted(work_dir):
        raise KeyboardInterrupt

    shelf("second", _addon(daemons=interrupted))
    with pytest.raises(KeyboardInterrupt):
        _offers(tmp_path)


def test_an_addon_without_the_set_language_has_a_reason(tmp_path, shelf):
    shelf("second", _addon(WORDING=catalog.Catalog(xx={"second.a": "A"})))
    assert _offers(tmp_path)["addon", "second"].reason == _no_language(catalog.language())


def test_an_addon_without_page_gets_the_simple_one(tmp_path, shelf, caplog):
    """The simple page shows its settings; without settings there is nothing to show."""
    shelf("second", _addon(SETTINGS=OWN_SETTINGS))
    shelf("third", _addon("third"))
    shelf("quota_example", quota_example)
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        offers = _offers(tmp_path)
    assert offers["addon", "second"].admin_page == SIMPLE_PAGE
    assert offers["addon", "third"].admin_page is None
    assert offers["calculator", "example"].admin_page == admin_shape.fallback(
        "quota_example", quota_example.CALCULATOR.settings
    )
    assert "ADMIN_PAGE" not in _was_read(caplog)


def test_an_addon_brings_its_page(tmp_path, shelf, caplog):
    """With the texts in the page itself or, as usual, in its catalog."""
    plain = _page(texts={})
    texts = {f"config.{OWN_KEY}": "A limit.", **PAGE_TEXTS}
    shelf("second", _addon(SETTINGS=OWN_SETTINGS, ADMIN_PAGE=_page()))
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert _offers(tmp_path)["addon", "second"].admin_page == _page()
        own = _addon(
            SETTINGS=OWN_SETTINGS, ADMIN_PAGE=plain, WORDING=catalog.Catalog(de=texts, en=texts)
        )
        with addon_example.mounted(own, name="second"):
            (addon,) = _directory(tmp_path, ["second"]).addons
    assert addon.admin_page == plain
    assert "ADMIN_PAGE" not in _was_read(caplog)


WRONG_PAGES = {
    "unknown setting": _page(fields=(domain.AdminField(key="second.nothing"),)),
    "missing text": _page(texts={}),
    "empty condition": _page(condition=()),
    "no page": {"name": "second"},
    "text is no text": _page(texts={**PAGE_TEXTS, "admin.page.second.title": 7}),
    "sections is none": domain.AdminPage(name="second", group="system", sections=None),
}


@pytest.mark.parametrize("page", WRONG_PAGES.values(), ids=WRONG_PAGES.keys())
def test_a_wrong_page_does_not_stop_the_addon(tmp_path, shelf, caplog, page):
    """`offers` gives it the simple page and one line in the log; it stays loadable."""
    shelf("second", _addon(SETTINGS=OWN_SETTINGS, ADMIN_PAGE=page))
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        offer = _offers(tmp_path)["addon", "second"]
    assert offer.reason == "" and offer.admin_page == SIMPLE_PAGE
    (line,) = [r.getMessage() for r in caplog.records if "ADMIN_PAGE" in r.getMessage()]
    assert "vbkb.addons.second" in line and len(line) < 250


@pytest.mark.parametrize("page", WRONG_PAGES.values(), ids=WRONG_PAGES.keys())
def test_reading_the_config_neither_checks_nor_reports_a_wrong_page(tmp_path, caplog, page):
    """The service reads every few minutes: no line in the log, and the add-on brings the same
    as without the page."""
    supply = {
        name: getattr(addon_example, name)
        for name in ("ADDON_TYPES", "TABLES", "SETTINGS", "daemons", "check", "COMMANDS")
    }
    location = test_locations.fresh_locations(
        tmp_path, config={"features": {"addons": ["example"]}, "ai": {"connector": ""}}
    )
    start = settings.start(location.config)
    found = []
    for further in ({}, {"ADMIN_PAGE": page}):
        caplog.clear()
        with (
            addon_example.mounted(_addon("example", **supply, **further)),
            caplog.at_level(logging.WARNING, logger="vbkb"),
        ):
            found.append(module_directory.read(start)[1])
        assert _was_read(caplog) == ""
    without, wrong = found
    assert wrong.findings == () and len(wrong.addons) == 1
    assert dataclasses.replace(wrong.addons[0], admin_page=None) == without.addons[0]


def test_the_line_about_a_wrong_page_is_short(tmp_path, shelf, caplog):
    """It names the first problem and the number of the others, not all of them."""
    shelf("second", _addon(SETTINGS=OWN_SETTINGS, ADMIN_PAGE=_page(texts={})))
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        _offers(tmp_path)
    (line,) = [r.getMessage() for r in caplog.records]
    assert "missing text admin.page.second.title" in line and "4 more" in line
    assert "admin.label" not in line


def test_a_page_lacking_a_text_in_one_language_is_wrong(tmp_path, shelf, caplog):
    texts = {f"config.{OWN_KEY}": "A limit.", **PAGE_TEXTS}
    shorter = {key: text for key, text in texts.items() if not key.startswith("admin.label.")}
    wording = catalog.Catalog(de=texts, en=shorter)
    shelf("second", _addon(SETTINGS=OWN_SETTINGS, ADMIN_PAGE=_page(texts={}), WORDING=wording))
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert _offers(tmp_path)["addon", "second"].admin_page == SIMPLE_PAGE
    assert f"en: missing text admin.label.{OWN_KEY}" in _was_read(caplog)


@pytest.mark.parametrize("package", ["ai_example", "quota_example"])
def test_a_wrong_page_does_not_stop_connector_or_calculator(tmp_path, shelf, caplog, package):
    if package == "ai_example":
        find = dataclasses.replace(connector_example.CONNECTOR, admin_page=7)
        shelf(package, types.SimpleNamespace(CONNECTOR=find))
        kind = "connector"
    else:
        find = dataclasses.replace(quota_example.CALCULATOR, admin_page=7)
        shelf(package, quota_example.as_module(find))
        kind = "calculator"
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        offer = _offers(tmp_path)[kind, "example"]
    assert offer.reason == ""
    assert offer.admin_page == admin_shape.fallback(package, find.settings)
    assert package in _was_read(caplog)
