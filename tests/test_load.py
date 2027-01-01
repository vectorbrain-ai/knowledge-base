"""Tests of `load`: read the file with its base strictly, check each key, insert defaults.

If the config is missing, broken, its base is missing or it has a nonsensical value, the
run is impossible. Unknown keys only warn.
"""

import json
import os
import re
from pathlib import Path

import pytest

from tests.environment import access
from vbkb import domain
from vbkb.base import catalog
from vbkb.config import load, registry
from vbkb.render.wording import de as wording_de


def _write(path: Path, values) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(values, ensure_ascii=False), encoding="utf-8")
    return path


def _config(tmp_path: Path, values) -> Path:
    return _write(tmp_path / "konfiguration" / "config.json", values)


def _default(name: str):
    """The default without a config: language `en` (the default of `language`)."""
    entry = registry.ENTRIES[name]
    return load.value_check(name, entry, registry.default_value(name, entry, "en")).value


def _impossible(file: Path) -> str:
    with pytest.raises(domain.RunImpossible) as error:
        load.load(file)
    return str(error.value)


# --- empty, partial, nested ------------------------------------------------------------------


def test_empty_object_silently_gives_defaults(tmp_path):
    loaded = load.load(_config(tmp_path, {}))
    assert loaded.warnings == ()
    assert set(loaded.values) == set(registry.ENTRIES)
    for name in registry.ENTRIES:
        assert loaded.values[name] == _default(name), name


def test_values_are_json_like_and_not_those_of_the_registry(tmp_path):
    loaded = load.load(_config(tmp_path, {}))
    assert loaded.values["read.mail_extensions"] == ["msg", "eml"]
    assert isinstance(loaded.values["dossier.page"][0], dict)
    loaded.values["read.mail_extensions"].append("x")
    assert registry.ENTRIES["read.mail_extensions"].default == ("msg", "eml")


def test_nested_and_partial(tmp_path):
    """One value in the section, the rest stays default, even three levels deep."""
    values = {"read": {"threshold_series": 12}, "features": {"archives": {"depth": 5}}}
    loaded = load.load(_config(tmp_path, values))
    assert loaded.values["read.threshold_series"] == 12
    assert loaded.values["read.threshold_series_folder"] == _default("read.threshold_series_folder")
    assert loaded.values["features.archives.depth"] == 5
    assert loaded.values["features.archives.deadline_s"] == 1800
    assert loaded.values["features.archives.enabled"] is True
    assert loaded.warnings == ()


def test_decimal_number_takes_the_integer(tmp_path):
    loaded = load.load(_config(tmp_path, {"read": {"series_similar": 1}}))
    value = loaded.values["read.series_similar"]
    assert value == 1.0 and isinstance(value, float)


# --- unknown and comments --------------------------------------------------------------------


def test_unknown_key_in_the_file_warns(tmp_path):
    """A typo warns with the full name, has no effect, does not disturb the other values."""
    values = {
        "read": {"kerndokumentee": ["Gutachten"], "threshold_series": 9},
        "zeitn": {"tick_s": 60},
        "features": {"archives": {"An": False}},
    }
    loaded = load.load(_config(tmp_path, values))
    text = "\n".join(loaded.warnings)
    for name in ("read.kerndokumentee", "zeitn", "features.archives.An"):
        assert name in text, name
    assert len(loaded.warnings) == 3
    assert loaded.values["read.core_documents"] == []
    assert loaded.values["read.threshold_series"] == 9
    assert loaded.values["features.archives.enabled"] is True


OLD_SETTINGS = {
    "read.text_truncate": 4000,
    "read.depth_truncate": 100,
    "machine.worker_depth": 2,
    "features.deep_scan.enabled": False,
    "features.deep_scan.extensions": ["pdf"],
    "features.full_text.enabled": False,
    "features.full_text.budget_min": 5,
    "features.full_text.precedence": ["A"],
}


def _nested(settings: dict) -> dict:
    result: dict = {}
    for name, value in settings.items():
        *sections, key = name.split(".")
        place = result
        for section in sections:
            place = place.setdefault(section, {})
        place[key] = value
    return result


def test_old_settings_are_named_and_have_no_effect(tmp_path):
    """A config from before the one reading loads. Of a section that is gone as a whole only its
    name is reported, once."""
    default = load.load(_config(tmp_path / "default", {})).values
    alone = {
        "read.text_truncate": "read.text_truncate",
        "read.depth_truncate": "read.depth_truncate",
        "machine.worker_depth": "machine.worker_depth",
        "features.deep_scan.enabled": "features.deep_scan",
        "features.deep_scan.extensions": "features.deep_scan",
        "features.full_text.enabled": "features.full_text",
        "features.full_text.budget_min": "features.full_text",
        "features.full_text.precedence": "features.full_text",
    }
    for name, reported in alone.items():
        loaded = load.load(_config(tmp_path / name, _nested({name: OLD_SETTINGS[name]})))
        assert loaded.warnings == (f"unknown key: {reported} (has no effect)",), name
        assert loaded.values == default, name

    together = load.load(_config(tmp_path / "all", _nested(OLD_SETTINGS)))
    assert sorted(together.warnings) == sorted(
        f"unknown key: {reported} (has no effect)" for reported in set(alone.values())
    )
    assert together.values == default


def test_main_config_does_not_know_module_keys(tmp_path):
    """A key of a module file (such as `an`) is unknown in the main config and warns."""
    loaded = load.load(_config(tmp_path, {"enabled": True}))
    assert len(loaded.warnings) == 1 and "enabled" in loaded.warnings[0]


def test_comments_do_not_warn(tmp_path):
    values = {
        "_hint": "top",
        "_": 1,
        "read": {"_hint": ["im Abschnitt"]},
        "storage": {"sources": [{"type": "Auftrag", "_why": "in der Objektliste"}]},
    }
    loaded = load.load(_config(tmp_path, values))
    assert loaded.warnings == ()
    assert "_hint" not in loaded.values["storage.sources"][0]
    assert "_why" not in loaded.values["storage.sources"][0]


# --- Nonsensical values: no run --------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "name"),
    [
        ({"company": {"name": ["Liste", "instead", "Text"]}}, "company.name"),
        ({"read": {"threshold_series": True}}, "read.threshold_series"),
        ({"read": {"threshold_series": 2.5}}, "read.threshold_series"),
        ({"read": {"series_similar": "0,6"}}, "read.series_similar"),
        ({"features": {"archives": {"enabled": "yes"}}}, "features.archives.enabled"),
        ({"features": {"archives": {"enabled": 1}}}, "features.archives.enabled"),
        ({"read": {"core_documents": "Gutachten"}}, "read.core_documents"),
        ({"read": {"core_documents": ["Gutachten", 3]}}, "read.core_documents"),
        ({"machine": {"memory": 5}}, "machine.memory"),
        ({"read": 5}, "read"),
        ({"storage": {"sources": {"type": "Auftrag"}}}, "storage.sources"),
        ({"storage": {"sources": ["Auftrag"]}}, "storage.sources[0]"),
    ],
)
def test_wrong_type_does_not_allow_a_run(tmp_path, values, name):
    """Wrong kind of value: no run, the message names the key."""
    text = _impossible(_config(tmp_path, values))
    assert name in text and "config.json" in text


def test_invalid_expression_and_wrong_word(tmp_path):
    values = {
        "storage": {
            "sources": [
                {"type": "Auftrag", "number_pattern": "^(?P<number>\\d+"},
                {"type": "Anfrage", "without_number": "Auslassen"},
            ]
        }
    }
    text = _impossible(_config(tmp_path, values))
    assert "storage.sources[0].number_pattern" in text
    assert "storage.sources[1].without_number" in text
    assert "omit" in text


def test_all_nonsensical_values_in_one_message(tmp_path):
    values = {"company": {"name": 1, "page_title": False}, "read": {"ocr_pages": "2"}}
    text = _impossible(_config(tmp_path, values))
    for name in ("company.name", "company.page_title", "read.ocr_pages"):
        assert name in text, name


# --- object lists ----------------------------------------------------------------------------


def test_object_list_fills_fields_and_checks(tmp_path):
    """Missing fields get the default; each field is checked on its own, nested ones too."""
    values = {
        "storage": {
            "sources": [
                {
                    "type": "Auftrag",
                    "number_pattern": "^(?P<number>\\d+)",
                    "collection_folder": [{"pattern": "^Archiv (?P<year>\\d{4})$"}],
                }
            ]
        }
    }
    loaded = load.load(_config(tmp_path, values))
    source = loaded.values["storage.sources"][0]
    assert set(source) == set(registry.PARTS["source"])
    assert source["type"] == "Auftrag" and source["name_underscores"] is False
    assert source["without_number"] == "omit" and source["order"] == 0
    rule = source["collection_folder"][0]
    assert set(rule) == set(registry.PARTS["collection_folder"])
    assert rule["pattern"] == "^Archiv (?P<year>\\d{4})$"
    assert rule["only_known"] is False


def test_object_list_wrong_type_names_the_field(tmp_path):
    values = {
        "storage": {
            "sources": [
                {"type": "Auftrag", "name_underscores": "yes"},
                {"type": "Anfrage", "collection_folder": [{"pattern": "x"}, {"depth": "two"}]},
            ]
        }
    }
    text = _impossible(_config(tmp_path, values))
    assert "storage.sources[0].name_underscores" in text
    assert "storage.sources[1].collection_folder[1].depth" in text


def test_object_list_unknown_field_warns(tmp_path):
    values = {"machine": {"volumes": [{"type": "Auftrag", "path": "C:\\x", "nmae": "Zwei"}]}}
    loaded = load.load(_config(tmp_path, values))
    assert len(loaded.warnings) == 1
    assert "machine.volumes[0].nmae" in loaded.warnings[0]
    assert loaded.values["machine.volumes"] == [{"type": "Auftrag", "path": "C:\\x", "name": ""}]


def test_new_fields_are_read(tmp_path):
    values = {
        "machine": {
            "volumes": [
                {"type": "Allgemein", "path": "C:\\eins"},
                {"type": "Allgemein", "path": "C:\\zwei", "name": "Technik"},
            ]
        },
        "storage": {
            "sources": [
                {
                    "type": "Allgemein",
                    "only_text": True,
                    "key_prefix": "AL-",
                    "exclude": ["*\\Privat"],
                },
                {"type": "Auftrag", "without_number": "general"},
            ]
        },
    }
    loaded = load.load(_config(tmp_path, values))
    assert loaded.warnings == ()
    general, job = loaded.values["storage.sources"]
    assert general["only_text"] is True and general["key_prefix"] == "AL-"
    assert general["exclude"] == ["*\\Privat"]
    assert job["without_number"] == "general"
    assert [vol["name"] for vol in loaded.values["machine.volumes"]] == ["", "Technik"]


# --- paths -----------------------------------------------------------------------------------


def test_path_resolves_environment_variables(tmp_path, monkeypatch):
    monkeypatch.setenv("VBKB_TEST_ORT", "D:\\Daten")
    values = {"machine": {"work_dir": "%VBKB_TEST_ORT%\\arbeit", "soffice": "%GIBT_ES_NICHT%"}}
    loaded = load.load(_config(tmp_path, values))
    assert loaded.values["machine.work_dir"] == "D:\\Daten\\arbeit"
    assert loaded.values["machine.soffice"] == "%GIBT_ES_NICHT%"
    assert loaded.values["company.page_title"] == ""


def test_path_in_object_list_resolves_environment_variables(tmp_path, monkeypatch):
    monkeypatch.setenv("VBKB_TEST_ORT", "E:\\Server")
    values = {
        "machine": {"volumes": [{"type": "Auftrag", "path": "%VBKB_TEST_ORT%\\Auftraege"}]},
        "storage": {"sources": [{"type": "%VBKB_TEST_ORT%"}]},
    }
    loaded = load.load(_config(tmp_path, values))
    assert loaded.values["machine.volumes"][0]["path"] == "E:\\Server\\Auftraege"
    assert loaded.values["storage.sources"][0]["type"] == "%VBKB_TEST_ORT%"


def test_paths_as_written_on_request(tmp_path, monkeypatch):
    """Also in the base and in an object list; the place of the base itself is resolved."""
    monkeypatch.setenv("VBKB_TEST_ORT", str(tmp_path))
    volumes = [{"type": "A", "path": "%VBKB_TEST_ORT%/a"}]
    base = tmp_path / "base.json"
    base.write_text(json.dumps({"machine": {"volumes": volumes}}), encoding="utf-8")
    values = {"base": "%VBKB_TEST_ORT%/base.json", "machine": {"exchange": "%VBKB_TEST_ORT%/in"}}
    file = _config(tmp_path, values)
    written = load.load(file, expand=False).values
    assert written["machine.exchange"] == "%VBKB_TEST_ORT%/in"
    assert written["machine.volumes"][0]["path"] == "%VBKB_TEST_ORT%/a"
    assert load.load(file).values["machine.exchange"] == f"{tmp_path}/in"


# --- file missing or broken ------------------------------------------------------------------


def test_missing_file_does_not_allow_a_run(tmp_path):
    file = tmp_path / "konfiguration" / "config.json"
    file.parent.mkdir()
    text = _impossible(file)
    assert "The config is missing" in text and str(file) in text


@pytest.mark.parametrize(
    "content",
    [b"", b"\r\n\r\n", b"{\"read\": ", b"[1, 2]", b"\"text\"", b"null",
     "{\"company\": {\"name\": \"Müller\"}}".encode("cp1252"),
     "{\"company\": {\"name\": \"Müller\"}}".encode("utf-16")],
    ids=["empty", "empty_lines", "half", "list", "text", "null", "ansi", "utf16"],
)  # fmt: skip
def test_broken_file_does_not_allow_a_run(tmp_path, content):
    file = tmp_path / "config.json"
    file.write_bytes(content)
    text = _impossible(file)
    assert "not readable" in text and str(file) in text


def test_utf8_with_bom_is_readable(tmp_path):
    file = tmp_path / "config.json"
    file.write_bytes(b"\xef\xbb\xbf" + '{"company": {"name": "Müller"}}'.encode())
    assert load.load(file).values["company.name"] == "Müller"


def test_locked_file_does_not_allow_a_run(tmp_path):
    file = _config(tmp_path, {})
    with access.locked(file):
        text = _impossible(file)
    assert "not readable" in text


def test_change_of_the_file_is_detected(tmp_path):
    file = _config(tmp_path, {"company": {"name": "Erste"}})
    assert load.load(file).values["company.name"] == "Erste"
    _write(file, {"company": {"name": "Zweite"}})
    assert load.load(file).values["company.name"] == "Zweite"


# --- base ------------------------------------------------------------------------------------


def _with_base(tmp_path, base, computer):
    folder = tmp_path / "konfiguration"
    _write(folder / "config.company.json", base)
    return _write(folder / "config.json", {"base": "config.company.json", **computer})


def test_base_and_computer_values(tmp_path):
    """Computer beats base, objects field by field, lists replace; a base change applies
    later."""
    base = {
        "company": {"name": "Firma", "page_title": "Basis-Titel"},
        "read": {"ocr_pages": 4, "core_documents": ["A", "B"], "mail_extensions": ["eml"]},
    }
    computer = {"company": {"page_title": "Rechner-Titel"}, "read": {"mail_extensions": ["msg"]}}
    file = _with_base(tmp_path, base, computer)
    loaded = load.load(file)
    assert loaded.warnings == ()
    assert loaded.values["company.name"] == "Firma"
    assert loaded.values["company.page_title"] == "Rechner-Titel"
    assert loaded.values["read.ocr_pages"] == 4
    assert loaded.values["read.core_documents"] == ["A", "B"]
    assert loaded.values["read.mail_extensions"] == ["msg"]
    _write(file.parent / "config.company.json", {**base, "company": {"name": "Neu"}})
    assert load.load(file).values["company.name"] == "Neu"


def test_base_file_is_the_one_load_reads(tmp_path, monkeypatch):
    file = _with_base(tmp_path, {}, {})
    assert load.base_file(file) == file.parent / "config.company.json"
    monkeypatch.setenv("VBKB_TEST_ORT", str(tmp_path))
    _write(file, {"base": "%VBKB_TEST_ORT%/base.json"})
    assert load.base_file(file) == tmp_path / "base.json"


@pytest.mark.parametrize("text", [None, "{", "[]", "{}", '{"base": ""}', '{"base": 1}'])
def test_no_base_file_without_a_usable_name(tmp_path, text):
    file = tmp_path / "config.json"
    if text is not None:
        file.write_text(text, encoding="utf-8")
    assert load.base_file(file) is None


def test_base_addition_arrives_despite_a_learned_term(tmp_path):
    base = {"read": {"core_documents": ["A", "B"]}}
    computer = {"supplement": {"read": {"core_documents": ["C"]}}}
    file = _with_base(tmp_path, base, computer)
    assert load.load(file).values["read.core_documents"] == ["A", "B", "C"]
    _write(file.parent / "config.company.json", {"read": {"core_documents": ["A", "B", "D"]}})
    values = load.load(file).values
    assert values["read.core_documents"] == ["A", "B", "D", "C"]
    assert values["supplement.read.core_documents"] == ["C"]


def test_addition_not_doubled_when_the_base_catches_up(tmp_path):
    """Case does not matter; order: base, then the rest of the addition."""
    base = {"read": {"series_folder": ["Fotos", "Gutachten"]}}
    computer = {"supplement": {"read": {"series_folder": ["gutachten", "Scans", "SCANS"]}}}
    values = load.load(_with_base(tmp_path, base, computer)).values
    assert values["read.series_folder"] == ["Fotos", "Gutachten", "Scans"]


def test_addition_is_also_appended_to_the_default(tmp_path):
    file = _config(tmp_path, {"supplement": {"read": {"mail_extensions": ["EML", "mbox"]}}})
    assert load.load(file).values["read.mail_extensions"] == ["msg", "eml", "mbox"]


def test_load_without_supplement_keeps_the_own_list(tmp_path):
    values = {
        "read": {"core_documents": ["A"]},
        "supplement": {"read": {"core_documents": ["B"]}},
    }
    file = _config(tmp_path, values)
    own = load.load(file, supplement=False).values
    assert own["read.core_documents"] == ["A"]
    assert own["supplement.read.core_documents"] == ["B"]
    assert load.load(file).values["read.core_documents"] == ["A", "B"]


def test_old_computer_file_with_full_list_loads_unchanged(tmp_path):
    base = {"read": {"core_documents": ["A", "B"]}}
    computer = {"read": {"core_documents": ["X"]}}
    values = load.load(_with_base(tmp_path, base, computer)).values
    assert values["read.core_documents"] == ["X"]


def test_base_only_next_to_the_file(tmp_path, monkeypatch):
    """A relative base name applies only next to the config, never in the current folder."""
    elsewhere = tmp_path / "code"
    _write(elsewhere / "config.company.json", {"company": {"name": "Falsch"}})
    monkeypatch.chdir(elsewhere)
    file = _config(tmp_path, {"base": "config.company.json"})
    text = _impossible(file)
    assert "base config" in text and str(file.parent / "config.company.json") in text
    _write(file.parent / "config.company.json", {"company": {"name": "Firma"}})
    assert load.load(file).values["company.name"] == "Firma"


def test_base_with_full_path(tmp_path):
    base = _write(tmp_path / "woanders" / "company.json", {"company": {"name": "Voll"}})
    file = _config(tmp_path, {"base": str(base)})
    assert load.load(file).values["company.name"] == "Voll"


@pytest.mark.parametrize(
    "base_content", [None, b"", b"{broken", b"[]"], ids=["missing", "empty", "half", "list"]
)
def test_base_missing_or_broken_does_not_allow_a_run(tmp_path, base_content):
    file = _config(tmp_path, {"base": "config.company.json"})
    if base_content is not None:
        (file.parent / "config.company.json").write_bytes(base_content)
    text = _impossible(file)
    assert "base config" in text and "config.company.json" in text


def test_base_wrong_type(tmp_path):
    text = _impossible(_config(tmp_path, {"base": ["config.company.json"]}))
    assert "base" in text


def test_empty_base_means_no_base(tmp_path):
    loaded = load.load(_config(tmp_path, {"base": ""}))
    assert loaded.warnings == () and loaded.values["company.name"] == ""


def test_base_of_the_base_is_skipped(tmp_path):
    """Exactly one level: if the base itself names a base, that is skipped (with a warning)."""
    folder = tmp_path / "konfiguration"
    _write(folder / "depth.json", {"company": {"name": "Tief"}})
    _write(folder / "config.company.json", {"base": "depth.json", "company": {"page_title": "B"}})
    file = _write(folder / "config.json", {"base": "config.company.json"})
    loaded = load.load(file)
    assert loaded.values["company.name"] == "" and loaded.values["company.page_title"] == "B"
    assert len(loaded.warnings) == 1 and "base" in loaded.warnings[0]


def test_error_in_the_base_names_the_key(tmp_path):
    file = _with_base(tmp_path, {"read": {"ocr_pages": "two"}}, {})
    assert "read.ocr_pages" in _impossible(file)


def test_the_mixed_state_is_checked(tmp_path):
    """Mixing happens before the check: if the computer replaces a value, only its value counts."""
    file = _with_base(tmp_path, {"read": {"ocr_pages": "two"}}, {"read": {"ocr_pages": 3}})
    assert load.load(file).values["read.ocr_pages"] == 3


def test_load_does_not_change_the_file(tmp_path):
    file = _config(tmp_path, {"read": {"kerndokumentee": []}})
    beforehand = file.read_bytes(), os.stat(file).st_mtime_ns
    load.load(file)
    assert (file.read_bytes(), os.stat(file).st_mtime_ns) == beforehand


# --- Defaults from the language file -----------------------------------------------------------

MARKED = {
    "features.facts.months",
    "features.facts.date_patterns",
    "features.facts.range_words",
    "features.facts.keywords",
    "features.facts.total_from",
    "features.facts.own_roles",
    "features.facts.without_fingerprint",
    "features.facts.legal_forms",
    "features.parties.postal_code_pattern",
    "dossier.misc_caption",
    "dossier.value_lists",
    "dossier.page",
    "features.parties.fields",
    "ai.skill_initial_fill",
    "ai.skill_refresh",
    "structure.office_words",
    "structure.template_words",
}


def test_language_dependent_settings_have_no_fixed_default():
    marked = {name for name, entry in registry.ENTRIES.items() if entry.language_defaults}
    assert marked == MARKED
    for name in marked:
        assert registry.ENTRIES[name].default is None, name
        assert registry.ENTRIES[name].language_defaults == catalog.CORE, name
    # Not language-dependent: OCR language (decided by the user) and the word for the case, which
    # stands in the English job to the AI.
    for name in (
        "read.ocr_language",
        "features.facts.case",
        "features.parties.case_genitive",
    ):
        assert not registry.ENTRIES[name].language_defaults, name


@pytest.mark.parametrize(
    "language, january, own, misc, postal_code",
    [
        ("de", "Januar", "Eigene Firma", "Sonstiges", "10115"),
        ("en", "January", "Own company", "Misc", "10001"),
        ("en", "January", "Own company", "Misc", "10001-1234"),
        ("en_gb", "January", "Own company", "Misc", "SW1A 1AA"),
        ("es", "enero", "Empresa propia", "Varios", "28001"),
    ],
)
def test_default_comes_from_the_language_file(tmp_path, language, january, own, misc, postal_code):
    values = load.load(_config(tmp_path, {"language": language})).values
    assert values["features.facts.months"][0] == january
    assert len(values["features.facts.months"]) == 12
    assert values["features.facts.own_roles"] == [own]
    assert values["dossier.misc"] == "misc"  # a stored field name: English in every language
    assert values["dossier.misc_caption"] == misc
    assert values["features.facts.without_fingerprint"] == [misc]
    roles = next(v for v in values["dossier.value_lists"] if v["name"] == "roles")
    assert own in roles["values"]
    assert re.fullmatch(values["features.parties.postal_code_pattern"], postal_code)


def test_company_value_overrides_the_language_default(tmp_path):
    values = {
        "language": "de",
        "dossier": {"misc_caption": "Rest"},
        "features": {"facts": {"own_roles": ["Wir"]}},
    }
    loaded = load.load(_config(tmp_path, values)).values
    assert loaded["dossier.misc_caption"] == "Rest"
    assert loaded["features.facts.own_roles"] == ["Wir"]
    assert loaded["dossier.misc"] == "misc"


def test_missing_language_default_is_a_load_error(tmp_path, monkeypatch):
    """No fallback to another language: a key missing in DEFAULTS of the language stops the run;
    a value of the company for that key is enough."""
    monkeypatch.delitem(wording_de.DEFAULTS, "dossier.misc_caption")
    text = _impossible(_config(tmp_path, {"language": "de"}))
    assert "dossier.misc_caption" in text
    assert "language file de" in text
    values = {"language": "de", "dossier": {"misc_caption": "Rest"}}
    assert load.load(_config(tmp_path, values)).values["dossier.misc_caption"] == "Rest"


def test_language_default_is_checked_like_a_company_value(tmp_path, monkeypatch):
    monkeypatch.setitem(wording_de.DEFAULTS, "features.parties.postal_code_pattern", "(")
    text = _impossible(_config(tmp_path, {"language": "de"}))
    assert "features.parties.postal_code_pattern: invalid regular expression" in text


@pytest.mark.parametrize(
    "pattern, reason",
    [
        (r"(?P<day>\d+)\.(?P<month>\d+", "invalid regular expression"),
        (r"(?P<day>\d+)\.(?P<month>\d+)", "needs the groups day, year and either month or"),
        (
            r"(?P<day>\d+) (?P<month>\d+) (?P<month_name>{month_name}) (?P<year>\d+)",
            "needs the groups",
        ),
    ],
)
def test_broken_date_pattern_is_a_load_error(tmp_path, pattern, reason):
    values = {
        "features": {
            "facts": {"date_patterns": [r"(?P<day>\d+)/(?P<month>\d+)/(?P<year>\d+)", pattern]}
        }
    }
    text = _impossible(_config(tmp_path, values))
    assert "features.facts.date_patterns[1]: " + reason in text
    assert "date_patterns[0]" not in text


def test_date_pattern_with_month_names_loads(tmp_path):
    pattern = r"(?P<month_name>{month_name}) (?P<day>\d{1,2}), (?P<year>\d{4})"
    values = {"features": {"facts": {"date_patterns": [pattern]}}}
    assert load.load(_config(tmp_path, values)).values["features.facts.date_patterns"] == [pattern]
