"""Tests of `config.config_reference`: every setting with default and explanation from the register.

The config reference is generated, not maintained by hand; checked by `test_config`
(config_reference_in_repo_is_current, config_reference_is_itself_a_valid_config). The config
reference is itself a valid config: the values are the defaults, the explanations are in comment
keys (`_…`).
"""

import json
import sys

import pytest

import vbkb.addons
from tests import connector_example
from tests.environment import private_addons
from vbkb import cli, domain
from vbkb.addons import mail, questions
from vbkb.addons.questions.texts import en as questions_en
from vbkb.base import catalog, log, processes, variables
from vbkb.config import config_reference, load, locations, module_directory, registry
from vbkb.render import wording
from vbkb.rules import time_rule


def _section(slip, name):
    parts = name.split(".")
    place = slip
    for part in parts[:-1]:
        place = place[part]
    return place, parts[-1]


def _core(system: str | None = None) -> str:
    """The core slip; without `system` the one of the own system."""
    if system is None:
        return config_reference.core(wording.CORE)
    return config_reference.core(wording.CORE, system=system)


# The settings whose default differs per system (`processes.DEFAULTS_BY_SYSTEM`).
BY_SYSTEM = {"machine.tar": "tar", "machine.soffice": "soffice"}


def _as_file(tmp_path, text, name="config.json"):
    file = tmp_path / name
    file.write_text(text, encoding="utf-8")
    return file


def test_config_reference_in_repo_is_current():
    """The shipped config references are English (the default language) and without add-ons, as
    `vbkb config-reference` writes them without a config at the usual location — one per system,
    `config_reference.json` for Windows and `config_reference_linux.json` next to it, both
    checked on every system."""
    catalog.use("en")
    assert config_reference.SHIP.name == config_reference.FILE_NAME
    assert config_reference.SYSTEMS == ("windows", "linux")
    assert config_reference.place(system="windows") == config_reference.SHIP
    linux = config_reference.place(system="linux")
    assert linux == config_reference.SHIP.with_name("config_reference_linux.json")
    assert config_reference.SHIP.read_bytes() == _core("windows").encode("utf-8"), (
        "Beipackzettel veraltet: `vbkb config-reference` ausführen"
    )
    assert linux.read_bytes() == _core("linux").encode("utf-8"), (
        "Beipackzettel (Linux) veraltet: `vbkb config-reference` ausführen"
    )
    assert _core() == _core(processes.SYSTEM)


SHIPPED_ADDONS = {
    "ai_claude",
    "ai_opencode",
    "mail",
    "mobile_upload",
    "questions",
    "quota_brake",
    "quota_budget",
    "telegram",
} | private_addons.ADDONS


def test_addon_slips_in_repo_are_current(monkeypatch):
    """Every add-on under `vbkb\\addons` (including connectors and quota calculators) ships its
    config reference in English in its own folder, equal to the generated one, so it is the same
    on every computer. Add-ons of the extra folders of `VBKB_ADDON_PATHS` too, each in its folder
    there."""
    catalog.use("en")
    # The whole search path, also when reading a config in an earlier test set it back.
    folders = private_addons.addon_folders()
    monkeypatch.setattr(vbkb.addons, "__path__", [str(folder) for folder in folders])
    slips, outages = config_reference.addons(wording.CORE)

    assert outages == ()
    assert set(slips) == SHIPPED_ADDONS
    homes = {
        name: next(f / name for f in folders if (f / name / "__init__.py").is_file())
        for name in slips
    }
    for name, text in slips.items():
        assert set(json.loads(text)) == {config_reference.HEADER, name}, name
    shipped, outages = config_reference.shipped_addons(wording.CORE)
    assert outages == ()
    windows, _ = config_reference.addons(wording.CORE, system="windows")
    linux, _ = config_reference.addons(wording.CORE, system="linux")
    expected = {homes[name] / config_reference.FILE_NAME: text for name, text in windows.items()}
    expected |= {
        homes[name] / "config_reference_linux.json": text
        for name, text in linux.items()
        if text != windows[name]
    }
    assert shipped == expected
    for ship, text in shipped.items():
        assert ship.read_bytes() == text.encode("utf-8"), (
            f"Beipackzettel {ship} veraltet: `vbkb config-reference` ausführen"
        )
    with_linux = {p.parent.name for f in folders for p in f.glob("*/config_reference_linux.json")}
    assert with_linux == {p.parent.name for p in expected if p.name != config_reference.FILE_NAME}
    assert with_linux - private_addons.ADDONS == {"ai_claude", "ai_opencode"}


def test_configuration_overview_in_repo_is_current():
    """The overview `docs/configuration.md` (English, readable before installing) is generated
    from the same slips as the JSON references and shipped; never maintained by hand."""
    catalog.use("en")
    text, outages = config_reference.overview(wording.CORE)
    assert outages == ()
    assert config_reference.OVERVIEW == config_reference.SHIP.parents[2] / "docs" / (
        "configuration.md"
    )
    assert config_reference.OVERVIEW.read_bytes() == text.encode("utf-8"), (
        "Konfigurationsübersicht veraltet: `vbkb config-reference` ausführen"
    )


def test_overview_names_every_key_part_field_and_addon():
    """Every key of the core, every field of a part and every key of an add-on (hidden ones
    excepted) has its row; every add-on its section."""
    catalog.use("en")
    text, _ = config_reference.overview(wording.CORE)
    rows = {line.split("|")[1].strip() for line in text.splitlines() if line.startswith("| `")}
    for name in registry.for_system("windows"):
        assert f"`{name}`" in rows, name
    for part, fields in registry.PARTS.items():
        for field in fields:
            assert f"`{part}.{field}`" in rows, (part, field)
    slips, _ = config_reference.addons(wording.CORE)
    for name, slip in slips.items():
        assert f"## Add-on `{name}`" in text
        for key in _leaf_keys(json.loads(slip)):
            assert f"`{key}`" in rows, key


def test_overview_shows_both_defaults_where_systems_differ():
    """A default that differs per system shows both; the others only once."""
    catalog.use("en")
    text, _ = config_reference.overview(wording.CORE)
    [tar] = [line for line in text.splitlines() if line.startswith("| `machine.tar` |")]
    assert "Windows:" in tar and 'Linux: `"bsdtar"`' in tar
    [language] = [line for line in text.splitlines() if line.startswith("| `language` |")]
    assert "Windows:" not in language


def _leaf_keys(slip, prefix=""):
    for key, value in slip.items():
        if key.startswith("_"):
            continue
        name = f"{prefix}{key}"
        if f"_{key}" in slip:
            yield name
        elif isinstance(value, dict):
            yield from _leaf_keys(value, f"{name}.")


def test_addon_slip_takes_the_defaults_of_the_system():
    """A setting with defaults per system (`by_system`) shows in the slip of a system its value;
    without `by_system` the default holds on every system."""
    settings = (
        domain.AddonSettings(
            key="example.place",
            type="path",
            default="eigen",
            by_system={"windows": "C:/w", "linux": "/l"},
        ),
        domain.AddonSettings(key="example.word", type="text", default="gleich"),
    )
    words = {"config.example.place": "Ort.", "config.example.word": "W."}
    told = catalog.Catalog(**{language: words for language in catalog.languages()})
    for system, place in (("windows", "C:/w"), ("linux", "/l")):
        text = config_reference.addon("example", settings, wording.CORE, told, system=system)
        slip = json.loads(text)["example"]
        assert (slip["place"], slip["word"]) == (place, "gleich"), system


def test_core_has_no_directory_parameter():
    """The core slip knows no add-ons: `core` takes only the catalog."""
    with pytest.raises(TypeError):
        config_reference.core(wording.CORE, module_directory.Directory())


def test_places_with_target(tmp_path):
    """With a target, everything lies in that folder, the add-ons as
    `config_reference.<addon>.json`."""
    assert config_reference.place(folder=tmp_path) == tmp_path / config_reference.FILE_NAME
    assert config_reference.place("mail", tmp_path) == tmp_path / "config_reference.mail.json"
    assert config_reference.place() == config_reference.SHIP


def test_config_reference_is_itself_a_valid_config(tmp_path):
    file = _as_file(tmp_path, _core())
    empty = _as_file(tmp_path, "{}", "empty.json")

    loaded = load.load(file)

    assert loaded.warnings == ()
    assert loaded.values == load.load(empty).values


@pytest.mark.parametrize("system", ["windows", "linux"])
def test_config_reference_of_every_system_is_itself_a_valid_config(tmp_path, system):
    """The slip of every system loads without warning on every system; it gives the defaults of
    the own system except the program defaults, which are those of its system (with `%NAME%`
    resolved as for every path)."""
    file = _as_file(tmp_path, _core(system))
    empty = _as_file(tmp_path, "{}", "empty.json")

    loaded = load.load(file)

    assert loaded.warnings == ()
    expected = load.load(empty).values
    for name, program in BY_SYSTEM.items():
        expected[name] = variables.expand(processes.DEFAULTS_BY_SYSTEM[system][program])
    assert loaded.values == expected


def test_config_reference_contains_exactly_the_defaults():
    slip = json.loads(_core())
    for name, entry in registry.ENTRIES.items():
        section, last = _section(slip, name)
        default = registry.default_value(name, entry, "en")
        assert json.dumps(section[last]) == json.dumps(_raw(default)), name


@pytest.mark.parametrize("system", ["windows", "linux"])
def test_config_reference_of_every_system_contains_exactly_its_defaults(system):
    """Every key with the default of its system; the program defaults are those of the system
    from the foundation, all others equal to the registry."""
    slip = json.loads(_core(system))
    for name, entry in registry.for_system(system).items():
        section, last = _section(slip, name)
        default = registry.default_value(name, entry, "en")
        assert json.dumps(section[last]) == json.dumps(_raw(default)), (system, name)
        if name in BY_SYSTEM:
            assert section[last] == processes.DEFAULTS_BY_SYSTEM[system][BY_SYSTEM[name]], name
        else:
            assert entry == registry.ENTRIES[name], (system, name)


def _raw(value):
    if isinstance(value, (list, tuple)):
        return [_raw(w) for w in value]
    if hasattr(value, "items"):
        return {k: _raw(v) for k, v in value.items()}
    return value


def test_config_reference_explains_every_key():
    slip = json.loads(_core())
    for name in registry.ENTRIES:
        section, last = _section(slip, name)
        told = config_reference.explanation(name, wording.CORE)
        assert told in section["_" + last], name


def test_config_reference_explains_the_rest_days():
    slip = json.loads(_core())
    rest_days = slip["times"]["_rest_days"]

    assert "0 = Montag" in rest_days and "6 = Sonntag" in rest_days
    assert "Liste ganzer Zahlen" in rest_days and "von 0 bis 6" in rest_days
    assert slip["times"]["rest_days"] == [5, 6]


def _with_hints(language, *hints):
    """The settings whose explanation in this language names one of the hints."""
    texts = wording.CORE.per_language[language]
    marks = [f"{{{hint}}}" for hint in hints]
    return {key for key in registry.ENTRIES if any(m in texts[f"config.{key}"] for m in marks)}


@pytest.mark.parametrize("language", catalog.languages())
def test_every_setting_of_the_wake_plan_says_that_the_setup_has_to_run_again(language):
    """Only as a part of its own, so that a page can say it once for several settings."""
    assert _with_hints(language, "setup_again", "setup_again_mode") == time_rule.WAKE_KEYS
    days = {key for key in registry.ENTRIES if key.endswith("rest_days")}
    assert _with_hints(language, "weekdays") == days
    before = catalog.language()
    catalog.use(language)
    try:
        for hint in config_reference.HINTS:
            told = wording.CORE.text(f"config_reference.hint.{hint}")
            assert told.startswith(" ") and told.strip()
            for key in _with_hints(language, hint):
                assert told in config_reference.explanation(key, wording.CORE), key
    finally:
        catalog.use(before)


def test_config_reference_names_type_choice_and_limits():
    slip = json.loads(_core())

    assert slip["times"]["_quiet_window_end"].startswith("ganze Zahl (von 0 bis 23).")
    assert slip["features"]["archives"]["_enabled"].startswith("Schalter (true oder false).")
    assert slip["machine"]["_tar"].startswith("Pfad")
    sources = slip["storage"]["_sources"]
    assert sources.startswith("Liste von Objekten (Felder unter _parts.source).")


@pytest.mark.parametrize(
    ("code", "limits"),
    [
        ("de", "mindestens 0 oder -1"),
        ("en", "at least 0 or -1"),
        ("en_gb", "at least 0 or -1"),
        ("es", "al menos 0 o -1"),
    ],
)
def test_config_reference_names_a_special_value_beside_the_limits(code, limits):
    """A value allowed outside the limits (`also_allowed`) stands behind them."""
    setting = domain.AddonSettings(
        key="ai_example.amount",
        type="decimal",
        default=0,
        explanation="Example.",
        smallest=0,
        also_allowed=(-1,),
    )
    catalog.use(code)

    slip = json.loads(config_reference.addon("ai_example", (setting,), wording.CORE))

    assert f"({limits})." in slip["ai_example"]["_amount"]


def test_config_reference_explains_the_source_fields():
    slip = json.loads(_core())
    source = slip["_parts"]["source"]

    assert list(source) == list(registry.PARTS["source"])
    for field in registry.PARTS["source"]:
        assert wording.CORE.text(f"config.part.source.{field}") in source[field], field
    assert source["without_number"].startswith(
        'Auswahl (erlaubt: omit, as_case, general), Vorgabe "omit".'
    )
    assert source["collection_folder"].startswith(
        "Liste von Objekten (Felder unter _parts.collection_folder), Vorgabe []."
    )
    assert set(slip["_parts"]) == set(registry.PARTS)


def test_config_reference_is_indented_with_umlauts():
    text = _core()

    assert text.startswith('{\n  "_config_reference": ')
    assert text.endswith("}\n")
    assert "\\u" not in text and "Erklärung" in text


def test_config_reference_of_an_addon(tmp_path):
    text = config_reference.addon("ai_example", connector_example.SETTINGS, wording.CORE)
    slip = json.loads(text)

    assert "ai_example" in slip["_config_reference"]
    assert slip["ai_example"] == {
        "_answer": "Text. Antworttext des Beispiel-Anschlusses auf jeden Auftrag.",
        "answer": connector_example.ANSWER_DEFAULT,
        "_attempts": "ganze Zahl (von 1 bis 9). Zahl ohne Bedeutung, an der Grenzen geprüft "
        "werden.",
        "attempts": 1,
    }
    assert set(slip) == {"_config_reference", "ai_example"}
    loaded = load.load(_as_file(tmp_path, text), addons=connector_example.SETTINGS)
    assert loaded.warnings == ()


def test_config_reference_of_an_addon_checks_its_keys():
    wrong = (
        domain.AddonSettings(
            key="times.own", type="text", default="", explanation="Im Abschnitt des Kerns."
        ),
    )

    with pytest.raises(ValueError):
        config_reference.addon("example", wrong, wording.CORE)


def test_store_writes_the_config_reference(tmp_path):
    location = config_reference.store(config_reference.place(folder=tmp_path), _core())

    assert location == tmp_path / config_reference.FILE_NAME
    assert location.read_bytes() == _core().encode("utf-8")


def test_reference_de():
    """Under `de`, the config reference carries the German explanation from the core catalog."""
    catalog.use("de")
    slip = json.loads(_core())

    assert slip["read"]["_ocr_language"] == (
        "Text. Sprache(n) der Texterkennung, etwa deu oder deu+pol."
    )


def test_reference_en():
    """Under `en`, the whole config reference is English: explanation, type, header."""
    catalog.use("en")
    slip = json.loads(_core())

    assert slip["read"]["_ocr_language"] == "Text. " + wording.CORE.text("config.read.ocr_language")
    assert "Texterkennung" not in slip["read"]["_ocr_language"]
    assert slip["times"]["_quiet_window_end"].startswith("Whole number (0 to 23).")
    assert "Erklärung" not in slip["_config_reference"]


@pytest.mark.parametrize(
    ("language", "sentence"),
    [
        ("de", "Leer = der Text der eingestellten Sprache."),
        ("en", "Empty = the text in the configured language."),
    ],
)
def test_empty_default_is_explained(language, sentence):
    """Settings with an empty default instead of a display text say so in their explanation."""
    catalog.use(language)
    core = json.loads(_core())
    assert core["company"]["page_title"] == ""
    assert core["company"]["_page_title"].endswith(sentence)
    slip = json.loads(
        config_reference.addon("questions", questions.SETTINGS, wording.CORE, questions.WORDING)
    )
    texts = slip["questions"]["texts"]
    for key in (
        "timeout",
        "not_answerable",
        "too_long",
        "nothing_understood",
        "not_retrievable",
        "understood",
        "forwarding_not_store",
    ):
        assert texts[key] == "" and texts[f"_{key}"].endswith(sentence), key
    # No employee sees the quote pattern: fixed default list, `[]` = cut nothing off.
    default = questions_en.DEFAULTS["questions.citation_pattern"]
    assert slip["questions"]["citation_pattern"] == default
    assert "[]" in slip["questions"]["_citation_pattern"]


def test_config_reference_of_an_addon_with_catalog():
    """The explanations of an add-on with a catalog come from its catalog, in the configured
    language."""
    catalog.use("en")
    slip = json.loads(config_reference.addon("mail", mail.SETTINGS, wording.CORE, mail.WORDING))

    assert slip["mail"]["imap"]["_host"] == "Text. " + mail.WORDING.text("config.mail.imap.host")
    assert slip["mail"]["imap"]["_host"].startswith("Text. Server for incoming mail (IMAP)")


def test_reference_without_addon_catalog():
    """The core slip has exactly the sections of the core; the add-ons appear only in their own
    slips."""
    slip = json.loads(_core())

    core_sections = {name.split(".")[0] for name in registry.ENTRIES}
    frame = {config_reference.HEADER, config_reference.PARTS}
    sections = {key.removeprefix("_") for key in set(slip) - frame}
    assert sections == core_sections
    slips, outages = config_reference.addons(wording.CORE)
    assert outages == ()
    questions_slip = json.loads(slips["questions"])
    assert questions_slip["questions"]["_answer_time_s"].endswith(
        questions.WORDING.text("config.questions.answer_time_s")
    )


def _config_at_default(tmp_path, monkeypatch, content: dict):
    """The config at the usual location, here in `tmp_path`."""
    monkeypatch.delenv(log.LOG_FILE_VARIABLE, raising=False)
    config = _as_file(tmp_path, json.dumps(content))
    monkeypatch.setattr(locations, "config_default", lambda code_folder=None: config)


def test_command_writes_in_the_language_of_the_config(tmp_path, monkeypatch):
    """`vbkb config-reference` writes in the language of the config: `language: de` gives German,
    the core slip without connector and add-ons, the connector (default `claude`) in its own
    slip with the explanations from its catalog."""
    _config_at_default(tmp_path, monkeypatch, {"language": "de"})
    target = tmp_path / "target"
    target.mkdir()
    catalog.use("en")

    assert cli.main(["config-reference", str(target)]) == 0

    slip = json.loads((target / config_reference.FILE_NAME).read_text(encoding="utf-8"))
    assert catalog.language() == "de"
    assert (
        slip["read"]["_ocr_language"]
        == "Text. Sprache(n) der Texterkennung, etwa deu oder deu+pol."
    )
    assert "ai_claude" not in slip
    assert slip == json.loads(config_reference.core(wording.CORE))
    own = json.loads((target / "config_reference.ai_claude.json").read_text(encoding="utf-8"))
    assert own["ai_claude"]["_token_valid_days"].endswith(
        "So viele Tage gilt die Anmeldung der KI."
    )
    assert "_buffer" not in own["ai_claude"]


def test_command_without_target_writes_the_slip_of_every_system(tmp_path, monkeypatch):
    """Without a target the core slip goes to the shipped place once per system, on every
    system: Windows as `config_reference.json`, Linux as `config_reference_linux.json`."""
    _config_at_default(tmp_path, monkeypatch, {"language": "en"})
    # Extra folders hidden: their add-ons would write into their real folders, never under tmp.
    monkeypatch.setattr(vbkb.addons, "__path__", [str(module_directory.OWN_FOLDER)])
    ship = tmp_path / "vbkb" / "config" / config_reference.FILE_NAME
    ship.parent.mkdir(parents=True)
    for name in config_reference.addon_names():
        (tmp_path / "vbkb" / "addons" / name).mkdir(parents=True)
    monkeypatch.setattr(config_reference, "SHIP", ship)
    monkeypatch.setattr(config_reference, "OVERVIEW", tmp_path / "configuration.md")

    assert cli.main(["config-reference"]) == 0

    linux = ship.with_name("config_reference_linux.json")
    assert ship.read_text(encoding="utf-8") == _core("windows")
    assert linux.read_text(encoding="utf-8") == _core("linux")
    assert sorted(p.name for p in ship.parent.iterdir()) == sorted([ship.name, linux.name])


EXTRA_SOURCE = """from vbkb import domain

COMMANDS = {}
SETTINGS = (
    domain.AddonSettings(
        key="extra_demo.greeting", type="text", default="hello", explanation="A greeting."
    ),
)
"""


def test_command_writes_slip_of_addon_from_extra_folder_into_that_folder(tmp_path, monkeypatch):
    """An add-on from a further folder on the search path (`VBKB_ADDON_PATHS`) gets its slip in
    its own folder; the overview `docs/configuration.md` names only the shipped add-ons."""
    _config_at_default(tmp_path, monkeypatch, {"language": "en"})
    ship = tmp_path / "vbkb" / "config" / config_reference.FILE_NAME
    ship.parent.mkdir(parents=True)
    for name in config_reference.addon_names():
        (tmp_path / "vbkb" / "addons" / name).mkdir(parents=True)
    monkeypatch.setattr(config_reference, "SHIP", ship)
    monkeypatch.setattr(config_reference, "OVERVIEW", tmp_path / "configuration.md")
    extra = tmp_path / "extra"
    (extra / "extra_demo").mkdir(parents=True)
    (extra / "extra_demo" / "__init__.py").write_text(EXTRA_SOURCE, encoding="utf-8")
    # Only the own folder and this one: other extra folders would get real slips written.
    path = vbkb.addons.search_path([str(module_directory.OWN_FOLDER)], str(extra))
    monkeypatch.setattr(vbkb.addons, "__path__", path)
    try:
        assert "extra_demo" in config_reference.addon_names()
        assert cli.main(["config-reference"]) == 0
    finally:
        for key in [k for k in sys.modules if k.startswith("vbkb.addons.extra_demo")]:
            sys.modules.pop(key)

    slip = json.loads((extra / "extra_demo" / config_reference.FILE_NAME).read_text("utf-8"))
    assert slip["extra_demo"]["greeting"] == "hello"
    assert not (tmp_path / "vbkb" / "addons" / "extra_demo").exists()
    overview = (tmp_path / "configuration.md").read_text(encoding="utf-8")
    assert "extra_demo" not in overview
    assert "`mail`" in overview


def test_command_with_target_writes_only_the_own_system(tmp_path, monkeypatch):
    """With a target only the core slip of the own system, under the usual name."""
    _config_at_default(tmp_path, monkeypatch, {"language": "en"})
    target = tmp_path / "target"
    target.mkdir()

    assert cli.main(["config-reference", str(target)]) == 0

    core = (target / config_reference.FILE_NAME).read_text(encoding="utf-8")
    assert core == _core(processes.SYSTEM)
    assert json.loads(core)["machine"]["tar"] == processes.DEFAULT_TAR
    assert not (target / "config_reference_linux.json").exists()


def test_command_ignores_enabled_addons(tmp_path, monkeypatch):
    """Test world with a switched-on add-on and connector: the core slip does not have their
    sections; every existing add-on gets its slip, including the switched-off ones."""
    _config_at_default(
        tmp_path,
        monkeypatch,
        {"language": "en", "features": {"addons": ["questions"]}, "ai": {"connector": "claude"}},
    )
    target = tmp_path / "target"
    target.mkdir()
    # The whole search path, also when reading a config in an earlier test set it back.
    folders = private_addons.addon_folders()
    monkeypatch.setattr(vbkb.addons, "__path__", [str(folder) for folder in folders])

    assert cli.main(["config-reference", str(target)]) == 0

    core = (target / config_reference.FILE_NAME).read_text(encoding="utf-8")
    assert core == config_reference.core(wording.CORE)
    assert "questions" not in json.loads(core) and "ai_claude" not in json.loads(core)
    slips, _ = config_reference.addons(wording.CORE)
    for name in SHIPPED_ADDONS:
        written = (target / f"config_reference.{name}.json").read_text(encoding="utf-8")
        assert written == slips[name], name


def test_command_reports_addon_that_does_not_load(tmp_path, monkeypatch, capsys):
    """An add-on that does not load is not silently missing: message with reason on stderr, ends
    with 1; the other slips are there anyway."""
    _config_at_default(tmp_path, monkeypatch, {"language": "en"})
    names = config_reference.addon_names()
    monkeypatch.setattr(config_reference, "addon_names", lambda: (*names, "broken"))
    target = tmp_path / "target"
    target.mkdir()

    assert cli.main(["config-reference", str(target)]) == 1

    err = capsys.readouterr().err
    assert "Config reference of an add-on not written" in err
    assert "broken" in err and "ModuleNotFoundError" in err
    assert (target / config_reference.FILE_NAME).is_file()
    assert (target / "config_reference.mail.json").is_file()
    assert not (target / "config_reference.broken.json").exists()


def test_command_help_reads_no_config(tmp_path, monkeypatch, capsys):
    """The help does not read the config: the language stays."""
    _config_at_default(tmp_path, monkeypatch, {"language": "de"})
    catalog.use("en")

    assert cli.main(["config-reference", "--help"]) == 0

    assert catalog.language() == "en"


def test_addon_slip_leaves_out_hidden_settings():
    settings = (
        domain.AddonSettings(key="ai_example.shown", type="figure", default=1, smallest=0),
        domain.AddonSettings(key="ai_example.secret", type="figure", default=2, hidden=True),
    )
    slip = json.loads(config_reference.addon("ai_example", settings, wording.CORE, own_texts=None))
    assert "shown" in slip["ai_example"]
    assert "secret" not in json.dumps(slip)


def test_shipped_slip_of_the_connector_has_no_quota_setting():
    """The connector's slip names neither the planner nor a brake setting — those
    belong to the quota calculators (such as `quota_brake`)."""
    quota = (
        "planner",
        "legacy_share_5h",
        "legacy_share_day",
        "legacy_week_limit",
        "reserve_5h",
        "reserve_week_start",
        "learning_week",
        "buffer",
        "minimum_line",
        "deviation_factor",
        "reset_at_most_5h",
        "reset_at_most_week",
    )
    for system in config_reference.SYSTEMS:
        text = config_reference.place("ai_claude", system=system).read_text(encoding="utf-8")
        slip = json.loads(text)["ai_claude"]
        assert "token_valid_days" in slip
        for name in quota:
            assert name not in slip and f"_{name}" not in slip, (system, name)
        assert not any(
            "baseline" in key or "per_100kb" in key for key in json.dumps(slip).split('"')
        )
        assert "planner" not in text.lower() and "legacy" not in text.lower()


def test_core_reference_names_the_quota_calculator_after_the_connector():
    """`ai.quota` with default `budget`, explained, right after
    `ai.connector`, in the shipped reference of every system."""
    catalog.use("en")
    for system in config_reference.SYSTEMS:
        text = config_reference.place(system=system).read_text(encoding="utf-8")
        ai = json.loads(text)["ai"]
        assert ai["quota"] == "budget"
        assert wording.CORE.text("config.ai.quota") in ai["_quota"]
        keys = [key for key in ai if not key.startswith("_")]
        assert keys[keys.index("connector") + 1] == "quota"


# --- Page of the customization (`_Customization.md`) ------------------------------------------


def _customization(changed=None, running=(), language="en"):
    """The page from the defaults of `language` plus `changed`, with the running add-ons."""
    catalog.use(language)
    added = tuple(e for _, settings, _ in running for e in settings)
    values = {
        name: config_reference._raw(registry.default_value(name, entry, language))
        for name, entry in registry.entries(added).items()
    }
    values["language"] = language
    values.update(changed or {})
    return config_reference.customization(values.__getitem__, wording.CORE, running=running)


def _row(page: str, key: str) -> str:
    return next(line for line in page.splitlines() if line.startswith(f"| `{key}` |"))


def test_customization_names_a_deviation_with_value_and_explanation():
    page = _customization({"times.tick_s": 120})
    row = _row(page, "times.tick_s")
    assert "`120`" in row
    told = config_reference.explanation("times.tick_s", wording.CORE)
    assert told.replace("|", "\\|").replace("\n", " ") in row
    assert page.startswith(f"# {wording.text('config_reference.customization.title')}\n")


def test_customization_leaves_out_settings_at_their_default():
    """Also a default from the language file (month names) stays out."""
    page = _customization({"times.tick_s": 120})
    assert "times.quiet_window_start" not in page
    assert "features.facts.months" not in page
    assert [line for line in page.splitlines() if line.startswith("| `")] == [
        _row(page, "times.tick_s")
    ]


def test_customization_without_deviation_and_add_ons_says_so():
    page = _customization()
    assert wording.text("config_reference.customization.no_settings") in page
    assert wording.text("config_reference.customization.no_addons") in page
    assert "| `" not in page


def test_customization_shows_a_marked_setting_without_value():
    lock = {"type": "Projekt", "rel_path": "Geheimakte", "identifier": ""}
    page = _customization({"storage.blocklist": [lock]})
    row = _row(page, "storage.blocklist")
    assert wording.text("config_reference.customization.not_shown") in row
    assert "Geheimakte" not in page


def test_customization_hides_a_marked_field_of_an_object_list():
    """The sources are shown, their excluded folders not."""
    source = {
        name: config_reference._raw(entry.default)
        for name, entry in registry.PARTS["source"].items()
    }
    source |= {"type": "Projekt", "exclude": ["Personalakten"]}
    page = _customization({"storage.sources": [source]})
    row = _row(page, "storage.sources")
    assert "Projekt" in row
    assert "Personalakten" not in page
    assert wording.text("config_reference.customization.not_shown") in row


def test_customization_names_running_add_ons_and_their_deviations():
    running = (("mail", mail.SETTINGS, mail.WORDING),)
    changed = {
        "mail.imap.host": "imap.example.org",
        "mail.whitelist": [{"identifier": "chef@example.org", "name": "Chef"}],
    }
    page = _customization(changed, running)
    assert "- `mail`" in page.splitlines()
    row = _row(page, "mail.imap.host")
    assert "imap.example.org" in row
    assert mail.WORDING.text("config.mail.imap.host") in row
    assert wording.text("config_reference.customization.not_shown") in _row(page, "mail.whitelist")
    assert "chef@example.org" not in page


def test_customization_leaves_out_a_hidden_add_on_setting():
    hidden = domain.AddonSettings(
        key="ai_example.secret", type="figure", default=2, explanation="Geheim.", hidden=True
    )
    page = _customization({"ai_example.secret": 3}, (("ai_example", (hidden,), None),))
    assert "ai_example.secret" not in page
    assert "- `ai_example`" in page.splitlines()


def test_customization_is_in_the_configured_language():
    page = _customization({"times.tick_s": 120}, language="de")
    assert page.startswith("# Anpassung dieser Installation\n")
