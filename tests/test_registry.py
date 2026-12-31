"""Tests of the registry: every setting with default, type and explanation; defaults are neutral."""

import json
import re
import sys
import types
from collections.abc import Mapping
from datetime import date

import pytest

from tests import connector_example
from vbkb import domain
from vbkb.addons import ai_claude, mail, mobile_upload, questions, telegram
from vbkb.base import catalog, processes
from vbkb.config import config_reference, load, page_shape, registry
from vbkb.render import wording
from vbkb.rules import facts_list
from vbkb.tasks import document_ai, key_facts, parties_ai

SECTIONS_OF_STAGE = (
    "company",
    "machine",
    "storage",
    "read",
    "dossier",
    "supplement",
    "features",
    "times",
    "reconcile",
    "suspicion",
    "ai",
    "structure",
    "permissions",
)

# Keys that belong to the AI connector — never in the core registry.
AI_KEY_OF_CONNECTOR = (
    "ai.hub",
    "ai.delta",
    "ai.facts",
    "ai.parties",
    "ai.index",
    "ai.token_",
    "ai.login_account",
    "ai.quota_",
)


def _all_entries():
    """Every entry, also the fields of the parts, as (name, entry)."""
    yield from registry.ENTRIES.items()
    for part, fields in registry.PARTS.items():
        for field, entry in fields.items():
            yield f"<{part}>.{field}", entry


def _explanation_keys():
    """The key of the explanation of every entry in the core catalog, also of the fields of the
    parts."""
    yield from (f"config.{name}" for name in registry.ENTRIES)
    for part, fields in registry.PARTS.items():
        yield from (f"config.part.{part}.{field}" for field in fields)


def _explanation(name: str) -> str:
    """The explanation of a core setting in the configured language."""
    return config_reference.explanation(name, wording.CORE)


def test_every_setting_explained():
    """Every core setting and every field of a part has an explanation (over ten characters) in
    every language in the core catalog; the registry itself no longer carries any."""
    for language in catalog.languages():
        texts = wording.CORE.per_language[language]
        for key in _explanation_keys():
            assert len(texts.get(key, "").strip()) > 10, (language, key)
    assert "explanation" not in registry.Entry.__dataclass_fields__


# The addons with a catalog: their settings and their catalog, as at the extension point.
ADDONS_WITH_CATALOG = {
    "mail": (mail.SETTINGS, mail.WORDING),
    "questions": (questions.SETTINGS, questions.WORDING),
    "mobile_upload": (mobile_upload.SETTINGS, mobile_upload.WORDING),
    "telegram": (telegram.SETTINGS, telegram.WORDING),
    "ai_claude": (ai_claude.CONNECTOR.settings, ai_claude.CONNECTOR.wording),
}


@pytest.mark.parametrize("name", ADDONS_WITH_CATALOG)
def test_every_addon_setting_explained(name):
    """Every setting of an addon with a catalog and every field of its object lists has an
    explanation (over ten characters) in every language as `config.<key>` in its catalog; the addon
    no longer supplies any itself, and the registry accepts them."""
    settings, texts = ADDONS_WITH_CATALOG[name]
    for language in texts.per_language:
        own = texts.per_language[language]
        for setting in settings:
            assert len(own.get(f"config.{setting.key}", "").strip()) > 10, (language, setting.key)
            assert setting.explanation == "", setting.key
            for field in setting.fields:
                key = f"config.{setting.key}.{field.key}"
                assert len(own.get(key, "").strip()) > 10, (language, key)
                assert field.explanation == "", key
    registry.explained(settings, texts)


def test_every_parameter_has_a_known_type():
    """Known type, object list with part, selection with default."""
    for name, entry in _all_entries():
        assert isinstance(entry.type, registry.Type), name
        if entry.type is registry.Type.OBJECT:
            assert entry.part in registry.PARTS, name
        else:
            assert entry.part is None, name
        if entry.type is registry.Type.SELECTION:
            assert entry.selection and entry.default in entry.selection, name
        else:
            assert entry.selection == (), name


def test_keys_are_dotted_and_lie_in_the_sections_of_the_series():
    for name in registry.ENTRIES:
        if name == "language":  # only setting without a section (language file)
            continue
        assert re.fullmatch(r"[a-z_]+(\.[a-z0-9_]+)+", name), name
        assert name.split(".")[0] in SECTIONS_OF_STAGE, name
    for fields in registry.PARTS.values():
        for field in fields:
            assert re.fullmatch(r"[a-z_]+", field), field


def test_no_key_is_also_a_section():
    """A name is either a value or a section, never both."""
    for name in registry.ENTRIES:
        assert not any(other.startswith(name + ".") for other in registry.ENTRIES), name


def test_registry_defaults_match_the_type():
    """Every default passes its own check without a message."""
    for name, entry in _all_entries():
        check = load.value_check(name, entry, _en(name, entry))
        assert check.error == () and check.warnings == (), (name, check)


def test_registry_is_immutable():
    with pytest.raises(TypeError):
        registry.ENTRIES["company.name"] = registry.ENTRIES["company.page_title"]
    with pytest.raises(TypeError):
        registry.PARTS["source"]["type"] = registry.PARTS["source"]["page"]
    entry = registry.ENTRIES["read.mail_extensions"]
    assert isinstance(entry.default, tuple)
    with pytest.raises(AttributeError):
        entry.default = ()


_STARTING_AT_ENGINE_ENABLED = frozenset(
    {
        "features.archives.enabled",
        "features.folder_directory.enabled",  # fallback of the workstation navigation
    }
)


def test_defaults_are_neutral_nothing_armed():
    """No sources, no volume, no location, every feature off, term lists and head empty.

    Exception `features.archives.enabled`: the user switched it on, because attachments of mails
    would otherwise stay unread at the customer until somebody switches it on."""
    default = {name: e.default for name, e in registry.ENTRIES.items()}
    assert default["storage.sources"] == ()
    assert default["storage.blocklist"] == ()
    assert default["machine.volumes"] == ()
    for location in ("memory", "work_dir", "log_folder", "exchange"):
        assert default[f"machine.{location}"] == "", location
    for name, value in default.items():
        if name.startswith("features.") and name.endswith(".enabled"):
            assert value is (name in _STARTING_AT_ENGINE_ENABLED), name
    assert any(name.endswith(".enabled") for name in default)
    for items in ("core_documents", "series_folder", "always_ingest", "series_file_word"):
        assert default[f"read.{items}"] == (), items
    assert default["dossier.header_fields"] == ()
    assert default["company.name"] == "" and default["company.tag"] == ""


def test_defaults_from_the_configurability_spec():
    """Samples of the defaults, the archives included."""
    default = _defaults()
    assert default["company.page_title"] == ""  # empty = text of the language
    assert default["machine.log_max_mb"] == 20
    assert default["machine.admin_idle_min"] == 30
    assert registry.ENTRIES["machine.admin_idle_min"].smallest == 1
    assert default["machine.worker"] == 0
    assert default["machine.tesseract"] == "tesseract"
    assert default["machine.pdftotext"] == "pdftotext"
    assert default["machine.soffice"] == ("" if sys.platform == "win32" else "soffice")
    assert default["read.series_enabled"] is True
    assert default["read.threshold_series"] == 8
    assert default["read.series_sample"] == 3
    assert default["read.series_similar"] == 0.6
    assert default["read.ocr_language"] == "eng"
    assert default["read.ocr_pages"] == 30
    assert registry.ENTRIES["read.ocr_pages"].smallest == 0
    assert default["read.xlsx_max_lines"] == 5000
    assert default["read.deadline_text_s"] == 600
    assert default["read.deadline_page_s"] == 60
    assert default["read.text_max_char"] == 10_000_000
    assert default["read.mail_extensions"] == ("msg", "eml")
    assert default["read.ignore_file_names"] == ("thumbs.db",)
    assert default["dossier.tags"] == ("case",)
    assert default["dossier.web_folder"] == "Web"
    assert default["dossier.field_type"] == "type"
    assert default["dossier.misc"] == "misc"
    assert default["dossier.misc_caption"] == "Misc"


def test_program_defaults_of_both_systems():
    """The foundation knows the defaults of both systems; `for_system` gives the entries
    with those of one system — for the own one exactly `ENTRIES`, for the other only `machine.tar`
    and `machine.soffice` differ."""
    assert processes.DEFAULTS_BY_SYSTEM == {
        "windows": {"tar": "%SYSTEMROOT%\\System32\\tar.exe", "soffice": ""},
        "linux": {"tar": "bsdtar", "soffice": "soffice"},
    }
    assert processes.SYSTEM == ("windows" if sys.platform == "win32" else "linux")
    assert registry.for_system(processes.SYSTEM) == registry.ENTRIES
    for system, programs in processes.DEFAULTS_BY_SYSTEM.items():
        entries = registry.for_system(system)
        assert entries["machine.tar"].default == programs["tar"], system
        assert entries["machine.soffice"].default == programs["soffice"], system
        assert entries["machine.tar"].type is registry.Type.PATH, system
        different = {name for name in entries if entries[name] != registry.ENTRIES[name]}
        assert different <= {"machine.tar", "machine.soffice"}, system
    with pytest.raises(KeyError):
        registry.for_system("plan9")


def test_deadline_comes_from_the_config():
    """Archives: deadline 1800 s and depth 3 are defaults, overridable as a number."""
    assert registry.ENTRIES["features.archives.deadline_s"].default == 1800
    assert registry.ENTRIES["features.archives.depth"].default == 3
    for name in ("features.archives.deadline_s", "features.archives.depth"):
        assert registry.ENTRIES[name].type is registry.Type.FIGURE


def test_feature_sidecar_has_the_keys_of_the_configurability_spec():
    """Sidecar: off, file name `_Logs_and_Images.md`,
    neutral words; the identifier pattern is an expression."""
    default = {name: e.default for name, e in registry.ENTRIES.items()}
    fields = sorted(n.removeprefix("features.sidecar.") for n in default if "sidecar" in n)
    assert fields == sorted(
        [
            "enabled",
            "file_name",
            "title",
            "name_logs",
            "name_images",
            "group_folder",
            "identifier_pattern",
            "name_identifier",
        ]
    )
    assert default["features.sidecar.enabled"] is False
    assert default["features.sidecar.file_name"] == "_Logs_and_Images.md"
    assert default["features.sidecar.group_folder"] == ""
    assert registry.ENTRIES["features.sidecar.identifier_pattern"].type is registry.Type.PATTERN


def test_new_fields_on_source_and_volume_with_defaults():
    """Source: `only_text` off, `exclude` empty, `without_number` omit; volume without name."""
    source = registry.PARTS["source"]
    assert source["only_text"].default is False
    assert source["exclude"].default == ()
    assert source["without_number"].default == "omit"
    assert set(source["without_number"].selection) == {"omit", "as_case", "general"}
    assert source["number_pattern"].type is registry.Type.PATTERN
    assert registry.PARTS["volume"]["name"].default == ""
    assert registry.PARTS["collection_folder"]["pattern"].type is registry.Type.PATTERN


def test_every_term_list_has_its_supplement_in_the_registry():
    """For every list under `read` exactly one key `supplement.read.<list>`, no more."""
    lists = {
        name.removeprefix("read.")
        for name, e in registry.ENTRIES.items()
        if name.startswith("read.") and e.type is registry.Type.ITEMS
    }
    supplement = {
        name.removeprefix("supplement.read.")
        for name in registry.ENTRIES
        if name.startswith("supplement.")
    }
    assert lists and lists == supplement
    for items in lists:
        entry = registry.ENTRIES[f"supplement.read.{items}"]
        assert entry.type is registry.Type.ITEMS and entry.default == ()


def test_required_facts_default_empty_and_checked():
    entry = registry.ENTRIES["dossier.required_facts"]
    assert entry.type is registry.Type.OBJECT and entry.default == ()
    assert set(registry.PARTS[entry.part]) == {"type", "facts"}
    value = [{"type": "Auftrag", "facts": ["Auftraggeber", "Ort"]}]
    check = load.value_check("dossier.required_facts", entry, value)
    assert check.error == () and check.warnings == ()
    assert check.value == [{"type": "Auftrag", "facts": ["Auftraggeber", "Ort"]}]


def test_default_list_of_the_case_page_is_filled_and_ordered():
    """Default page form: starts with `edit`, in between `inventory`, ends with `further`; at least
    three AI sections and exactly one with references."""
    page = load.value_check(
        "dossier.page", registry.ENTRIES["dossier.page"], _defaults()["dossier.page"]
    ).value
    scripts = [a["script"] for a in page if a["source"] == "script"]
    assert scripts == ["edit", "inventory", "further"]
    assert page[0]["script"] == "edit" and page[-1]["script"] == "further"
    assert sum(a["source"] == "ai" for a in page) >= 3
    assert sum(a["links"] for a in page) == 1
    parts = [s["part"] for a in page for s in a["snippet"]]
    assert len(parts) == len(set(parts)) and all(re.fullmatch(r"[a-z_]+", t) for t in parts)
    for section in page:
        for snippet in section["snippet"]:
            assert snippet["instruction"] and snippet["fields"], snippet["part"]


def test_value_lists_default_is_one_role_list():
    values = _defaults()["dossier.value_lists"]
    assert len(values) == 1 and values[0]["values"] == ("Client", "Own company")


# --- Times, suspicion and features of the service --------------------------------------------


def _defaults():
    """The defaults without a config: language `en` (the default of `language`)."""
    return {name: _en(name, e) for name, e in registry.ENTRIES.items()}


def _en(name: str, entry: registry.Entry):
    return registry.default_value(name, entry, "en")


def test_times_with_the_defaults_of_the_configurability_spec():
    """Quiet window 22–6, rest days Sat/Sun, no legacy window of its own, a tick of 300 s,
    active 7 days."""
    default = _defaults()
    assert default["times.quiet_window_start"] == 22
    assert default["times.quiet_window_end"] == 6
    assert default["times.rest_days"] == (5, 6)
    assert default["times.holiday"] == ()
    assert default["times.legacy_window_start"] == default["times.legacy_window_end"] == 0
    assert default["times.legacy_rest_days"] == (5, 6)
    assert default["times.tick_s"] == 300
    assert default["times.daemon_stuck_min"] == 60
    assert default["times.active_days"] == 7
    assert default["times.overview_days"] == 30
    assert default["times.incident_days"] == 7


def test_times_of_the_energy_saving_mode_with_their_defaults():
    """Daemons every 60 s, waking every 2 hours from 8 to 20 o'clock, also on free days, every
    6 hours at night, 15 min afterglow."""
    default = _defaults()
    assert default["times.daemon_s"] == 60
    assert default["times.wake_every_h"] == 2
    assert default["times.wake_free_day_every_h"] == 2
    assert default["times.wake_night_every_h"] == 6
    assert default["times.wake_window_start"] == 8
    assert default["times.wake_window_end"] == 20
    assert default["times.afterglow_min"] == 15


def test_new_key_incident_days_in_the_registry():
    """What was fixed stays green for 7 days on the overview for staff: a number, the explanation
    names that page as the admin interface does."""
    entry = registry.ENTRIES["times.incident_days"]
    assert entry.default == 7 and entry.type is registry.Type.FIGURE
    assert "Übersicht für die Mitarbeiter" in _explanation("times.incident_days")


def test_suspicion_last_attempts_and_share():
    """Share of failed among the last 1000 read attempts; a warning above 2 %."""
    last = registry.ENTRIES["suspicion.last"]
    assert last.default == 1000 and last.type is registry.Type.FIGURE
    share = registry.ENTRIES["suspicion.share_percent"]
    assert share.default == 2.0 and share.type is registry.Type.DECIMAL
    assert "suspicion.limit" not in registry.ENTRIES
    assert "suspicion.period_h" not in registry.ENTRIES


def test_one_tick():
    """These keys do not exist (any more)."""
    names = set(registry.ENTRIES)
    omitted = {
        "times.pulse_alarm_min",
        "times.night_limit_hour",
        "features.notices.tick_min",
        "features.notices.valid_min",
        "features.archives.budget_min",
    }
    assert not names & omitted
    assert not any(
        n.startswith(
            (
                "features.vorwaermen.",
                "features.general.",
                "features.full_text.",
                "features.deep_scan.",
            )
        )
        for n in names
    )


def test_no_mail_ai_and_addon_keys_in_this_series():
    """Mail and the other add-ons come with their own series; of the AI only the core."""
    for name in registry.ENTRIES:
        assert not name.startswith(AI_KEY_OF_CONNECTOR), name
        if name.startswith("ai.calibration"):
            assert name.startswith("ai.calibration.example"), name
        assert not name.startswith(
            (
                "features.ai_round",
                "features.keywords",
            )
        ), name


def test_night_reconcile_with_the_defaults_of_the_configurability_spec():
    """Reports to keep (14, at least one) and "old from" (30 days); `voll_am` and
    `nachpruefen_tage` are dropped, because every night is checked in full."""
    own = {n: e for n, e in registry.ENTRIES.items() if n.startswith("reconcile.")}
    assert {name: (e.type, e.default) for name, e in own.items()} == {
        "reconcile.report_keep": (registry.Type.FIGURE, 14),
        "reconcile.old_starting_at_days": (registry.Type.FIGURE, 30),
    }
    assert own["reconcile.report_keep"].smallest == 1
    assert own["reconcile.old_starting_at_days"].smallest == 0
    for name, value in (("reconcile.report_keep", 0), ("reconcile.old_starting_at_days", -1)):
        check = load.value_check(name, registry.ENTRIES[name], value)
        assert check.error and all(name in f for f in check.error)


def test_checks_with_an_interval_are_off_by_default():
    """The check of the permissions and the structure check: a switch and an interval in whole
    days, at least one."""
    ending = (".check_enabled", ".check_every_days")
    own = {n: e for n, e in registry.ENTRIES.items() if n.endswith(ending)}
    assert {name: (e.type, e.default) for name, e in own.items()} == {
        "permissions.check_enabled": (registry.Type.SWITCH, False),
        "permissions.check_every_days": (registry.Type.FIGURE, 1),
        "structure.check_enabled": (registry.Type.SWITCH, False),
        "structure.check_every_days": (registry.Type.FIGURE, 30),
    }
    for section in ("permissions", "structure"):
        assert own[f"{section}.check_every_days"].smallest == 1


ALERT = {
    "enabled": (registry.Type.SWITCH, False),
    "recipient": (registry.Type.ITEMS, ()),
    "halted_starting_at_h": (registry.Type.FIGURE, 72),
    "ai_from": (registry.Type.SWITCH, True),
    "quota": (registry.Type.SWITCH, True),
    "precheck_starting_at_min": (registry.Type.FIGURE, 60),
    "retry_h": (registry.Type.FIGURE, 24),
    "all_clear": (registry.Type.SWITCH, True),
    "smtp.host": (registry.Type.TEXT, ""),
    "smtp.port": (registry.Type.FIGURE, 465),
    "smtp.encryption": (registry.Type.SELECTION, "ssl"),
    "smtp.user": (registry.Type.TEXT, ""),
    "smtp.sender": (registry.Type.TEXT, ""),
    "smtp.deadline_s": (registry.Type.FIGURE, 30),
}


def test_feature_alert_with_the_defaults_of_the_configurability_spec():
    """Off, per occasion a switch or deadline, mail account under `smtp`;
    no switch `token` (the check of the connector reports by itself) and no password (it is only in
    the secrets file)."""
    prefix = "features.alert."
    own = {n.removeprefix(prefix): e for n, e in registry.ENTRIES.items() if n.startswith(prefix)}
    assert {name: (e.type, e.default) for name, e in own.items()} == ALERT
    assert own["smtp.encryption"].selection == ("ssl", "starttls")
    assert not any("pass" in name or "token" in name for name in own)
    for name in ("halted_starting_at_h", "precheck_starting_at_min", "retry_h"):
        assert own[name].smallest == 0, name
    assert "0 = nie" in _explanation(prefix + "halted_starting_at_h")
    assert "Datei mit Passwörtern" in _explanation(prefix + "smtp.user")


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("features.alert.smtp.encryption", "tls"),
        ("features.alert.smtp.port", 0),
        ("features.alert.smtp.port", 70000),
        ("features.alert.smtp.deadline_s", 0),
        ("features.alert.retry_h", -1),
        ("features.alert.recipient", "admin@example.org"),
    ],
)
def test_nonsensical_alert_value_is_an_error(name, value):
    check = load.value_check(name, registry.ENTRIES[name], value)
    assert check.error and all(name in f for f in check.error)


def test_features_of_the_series_with_defaults():
    """Sidecar and base scan, as far as this series reads."""
    default = _defaults()
    assert default["features.folder_directory.enabled"] is True  # fallback of the navigation
    assert default["features.folder_directory.depth"] == 4
    assert default["features.parties.enabled"] is False
    assert default["features.parties.context_char"] == 400
    assert default["features.parties.postal_code_pattern"] == r"\d{5}(?:-\d{4})?"
    assert registry.ENTRIES["features.parties.postal_code_pattern"].type is registry.Type.PATTERN
    assert default["features.quote_search.enabled"] is False
    assert default["features.quote_search.from"] == ""
    assert default["features.quote_search.to"] == ""
    assert default["features.quote_search.coverage"] == 0.8
    assert default["features.quote_search.min_rarely"] == 5
    assert default["features.quote_search.rarely_limit"] == 5
    assert default["features.notices.enabled"] is False
    assert default["features.notices.folder"] == ""
    assert default["features.notices.sender"] == ""
    assert default["features.notices.retain_days"] == 7


def test_parties_keys_for_the_ai():
    """Template (empty = none), word for the case and
    the fields of the list (default role and company) are in the registry; the fields pass the
    check of the parties fields."""
    default = _defaults()
    assert default["features.parties.template"] == ""
    assert default["features.parties.case_genitive"] == "case"
    entry = registry.ENTRIES["features.parties.fields"]
    assert entry.type is registry.Type.OBJECT and entry.part == "field"
    fields = load.value_check(
        "features.parties.fields", entry, default["features.parties.fields"]
    ).value
    assert [(f["name"], f["type"], f["value_list"]) for f in fields] == [
        ("role", "values", "roles"),
        ("company", "text", ""),
    ]
    assert all(f["caption"] and f["instruction"] for f in fields)
    value_lists = {"roles": ("Auftraggeber",)}
    assert page_shape.party_field_check(fields, value_lists) == ()


_CODES = sorted(catalog.language_files(catalog.CORE))


@pytest.mark.parametrize("code", _CODES)
def test_parties_fields_the_same_in_every_language_but_the_captions(code):
    """Punkt 12: the fields of the parties come from the language file; name, type, value list
    and the job to the AI are the same in every language, only the caption is translated."""
    entry = registry.ENTRIES["features.parties.fields"]
    assert entry.default is None and entry.language_defaults == catalog.CORE
    own = registry.default_value("features.parties.fields", entry, code)
    english = _defaults()["features.parties.fields"]
    keep = ("name", "type", "value_list", "instruction")
    assert [{k: f.get(k) for k in keep} for f in own] == [
        {k: f.get(k) for k in keep} for f in english
    ]


def test_parties_captions_in_german():
    """Punkt 12: in German the caption of `role` is „Rolle“, that of `company` „Firma“."""
    fields = registry.default_value(
        "features.parties.fields", registry.ENTRIES["features.parties.fields"], "de"
    )
    assert [f["caption"] for f in fields] == ["Rolle", "Firma"]


def _without_reading(value):
    """The page shape without what an employee reads (titles, captions): what must be the same
    in every language."""
    if isinstance(value, Mapping):
        return {k: _without_reading(v) for k, v in value.items() if k not in ("title", "caption")}
    if isinstance(value, (list, tuple)):
        return [_without_reading(v) for v in value]
    return value


@pytest.mark.parametrize("code", _CODES)
def test_default_page_shape_the_same_in_every_language_but_what_one_reads(code):
    """Punkt 12: the page shape comes from the language file; keys, sources, parts, switches and
    the jobs to the AI are the same in every language, only titles and captions differ."""
    entry = registry.ENTRIES["dossier.page"]
    assert entry.default is None and entry.language_defaults == catalog.CORE
    assert entry.part == "section"
    own = registry.default_value("dossier.page", entry, code)
    assert _without_reading(own) == _without_reading(_defaults()["dossier.page"])


def test_default_page_shape_in_german():
    """Punkt 12: under `de` the sections and captions of the default page shape are German."""
    page = registry.default_value("dossier.page", registry.ENTRIES["dossier.page"], "de")
    titles = [section["title"] for section in page]
    assert titles[0] == "Bearbeitung durch den Scan-Rechner"
    assert "C. Beteiligte" in titles and titles[-1] == "Weiteres"
    parties = next(s for s in page if s["title"] == "C. Beteiligte")
    subfields = parties["snippet"][0]["fields"][0]["subfields"]
    assert [f["caption"] for f in subfields] == ["Rolle", "Firma", "Notiz"]


def test_facts_values_in_the_registry_with_the_defaults_of_the_features():
    """Word for the case, reference, hints, keywords, types for the follow-up read of
    the sum and month names are in the registry; their defaults are those of the features, so
    that nothing changes in the task without an entry in the config."""
    default = {name: e.default for name, e in registry.ENTRIES.items()}
    documents = document_ai.Values(location="location")
    for name in ("case", "reference", "hints"):
        assert default[f"features.facts.{name}"] == getattr(documents, name), name
    room = documents.core_room
    assert default["features.facts.core_passages_char"] == room.at_most == 10_000
    assert default["features.facts.core_passage_before_char"] == room.before == 200
    assert default["features.facts.core_passage_after_char"] == room.after == 600
    assert default["features.facts.passages_char"] == documents.passages_char == 3000
    # Depend on the language: no fixed default, the task gets them from the loaded config.
    for name in ("keywords", "total_from", "months", "date_patterns"):
        assert registry.ENTRIES[f"features.facts.{name}"].language_defaults, name
        assert getattr(documents, name) == (), name
    assert default["features.facts.case"] == key_facts.DEFAULT.case
    assert default["features.facts.hints"] == key_facts.DEFAULT.hints
    assert default["features.facts.hint_dossier"] == ()
    for name in ("hints", "hint_dossier", "keywords", "total_from", "months"):
        assert registry.ENTRIES[f"features.facts.{name}"].type is registry.Type.ITEMS, name


def test_filter_text_is_free_and_empty_by_default():
    entry = registry.ENTRIES["dossier.findings_filter"]
    assert entry.type is registry.Type.TEXT and entry.default == ""


def test_lists_of_numbers_and_dates_have_their_own_types():
    assert registry.ENTRIES["times.rest_days"].type is registry.Type.FIGURE_LIST
    assert registry.ENTRIES["times.legacy_rest_days"].type is registry.Type.FIGURE_LIST
    assert registry.ENTRIES["times.holiday"].type is registry.Type.DATA_LIST


def test_cutoff_date_is_a_single_day_empty_by_default():
    entry = registry.ENTRIES["ai.legacy_prepare_from"]
    assert entry.type is registry.Type.DAY and entry.default == ""
    assert load.value_check("ai.legacy_prepare_from", entry, "2025-01-01").value == "2025-01-01"
    check = load.value_check("ai.legacy_prepare_from", entry, "01.01.2025")
    assert check.error == (
        "ai.legacy_prepare_from: “01.01.2025” is not a day in the form YYYY-MM-DD",
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("times.tick_s", 0),
        ("times.tick_s", -5),
        ("times.quiet_window_start", 24),
        ("times.quiet_window_end", -1),
        ("times.rest_days", [7]),
        ("times.rest_days", [5, "Sa"]),
        ("times.rest_days", [5.5]),
        ("times.holiday", ["24.12.2026"]),
        ("times.holiday", ["2026-02-30"]),
        ("ai.legacy_prepare_from", "2026-02-30"),
        ("ai.legacy_prepare_from", "2026"),
        ("ai.legacy_prepare_from", 2026),
        ("ai.legacy_prepare_from", ["2026-01-01"]),
        ("times.legacy_window_start", 24),
        ("times.legacy_window_end", -1),
        ("times.legacy_rest_days", [7]),
        ("times.active_days", 0),
        ("times.overview_days", 0),
        ("times.incident_days", -1),
        ("times.daemon_s", 0),
        ("times.wake_every_h", -1),
        ("times.wake_every_h", 25),
        ("times.wake_free_day_every_h", -1),
        ("times.wake_free_day_every_h", 25),
        ("times.wake_night_every_h", -1),
        ("times.wake_night_every_h", 25),
        ("times.wake_window_start", 24),
        ("times.wake_window_end", -1),
        ("times.afterglow_min", -1),
        ("suspicion.last", 0),
        ("suspicion.share_percent", -0.5),
        ("suspicion.share_percent", 101),
        ("features.folder_directory.depth", 0),
        ("features.quote_search.coverage", 1.5),
        ("features.quote_search.coverage", -0.1),
        ("features.quote_search.rarely_limit", -1),
        ("features.parties.context_char", -1),
        ("features.facts.core_passages_char", -1),
        ("features.facts.core_passages_char", 50_001),
        ("features.facts.core_passage_before_char", 1001),
        ("features.facts.core_passage_after_char", 5001),
        ("features.facts.passages_char", 50_001),
        ("features.notices.retain_days", -1),
        ("features.parties.postal_code_pattern", "(offen"),
        ("features.archives.enabled", "yes"),
    ],
)
def test_nonsensical_value_is_an_error_with_the_name(name, value):
    """A wrong type or impossible value is no silent replacement, but an error."""
    check = load.value_check(name, registry.ENTRIES[name], value)
    assert check.error and all(name in f for f in check.error)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("times.tick_s", 1),
        ("times.daemon_s", 1),
        ("times.wake_every_h", 0),
        ("times.wake_every_h", 24),
        ("times.wake_free_day_every_h", 0),
        ("times.wake_free_day_every_h", 24),
        ("times.wake_night_every_h", 0),
        ("times.wake_night_every_h", 24),
        ("times.wake_window_start", 0),
        ("times.wake_window_end", 23),
        ("times.afterglow_min", 0),
        ("times.quiet_window_start", 0),
        ("times.quiet_window_end", 23),
        ("times.rest_days", []),
        ("times.rest_days", [0, 6]),
        ("times.holiday", ["2026-12-25", "2027-01-01"]),
        ("ai.legacy_prepare_from", ""),
        ("ai.legacy_prepare_from", "2024-02-29"),
        ("times.legacy_window_start", 23),
        ("times.legacy_window_end", 0),
        ("times.legacy_rest_days", []),
        ("times.legacy_rest_days", [0, 1, 2, 3, 4, 5, 6]),
        ("times.incident_days", 0),
        ("suspicion.last", 1),
        ("suspicion.share_percent", 0),
        ("suspicion.share_percent", 100),
        ("features.quote_search.coverage", 0),
        ("features.quote_search.coverage", 1),
        ("features.quote_search.rarely_limit", 0),
        ("features.parties.postal_code_pattern", ""),
    ],
)
def test_limit_values_are_allowed(name, value):
    check = load.value_check(name, registry.ENTRIES[name], value)
    assert check.error == () and check.warnings == ()


def test_number_lists_come_back_as_a_list():
    entry = registry.ENTRIES["times.rest_days"]
    assert load.value_check("times.rest_days", entry, [5, 6]).value == [5, 6]
    data = registry.ENTRIES["times.holiday"]
    assert load.value_check("times.holiday", data, ["2026-12-25"]).value == ["2026-12-25"]


def test_valid_page_gets_the_defaults_of_the_fields():
    """Fields that a section does not name get their defaults."""
    entry = registry.ENTRIES["dossier.page"]
    page = [
        {"title": "Kurz", "source": "ai", "links": True,
         "snippet": [{"part": "short", "instruction": "Fasse zusammen.",
                        "fields": [{"name": "text", "type": "text"}]}]},
        {"title": "Fest", "source": "fixed", "text": "Immer gleich."},
    ]  # fmt: skip
    check = load.value_check("dossier.page", entry, page)
    assert check.error == () and check.warnings == ()
    ai, fixed = check.value
    assert ai["script"] == "" and ai["text"] == "" and ai["links"] is True
    assert ai["snippet"][0]["update"] is True
    field = ai["snippet"][0]["fields"][0]
    assert (field["value_list"], field["instruction"], field["caption"]) == ("", "", "")
    assert field["header"] is False and field["subfields"] == []
    assert fixed["snippet"] == [] and fixed["links"] is False and fixed["text"] == "Immer gleich."


# --- Keys of an addon (extension point) ------------------------------------------------------

ADDON_KEY = (
    domain.AddonSettings(
        key="example_addon.limit",
        type="figure",
        default=3,
        explanation="Eine Grenze des Beispielpakets.",
        smallest=1,
        largest=9,
    ),
    domain.AddonSettings(
        key="example_addon.level",
        type="selection",
        default="mean",
        explanation="Eine Stufe des Beispielpakets.",
        selection=("niedrig", "mean"),
    ),
    domain.AddonSettings(
        key="example_addon.words",
        type="list",
        default=["one"],
        explanation="Wörter des Beispielpakets.",
    ),
)


def test_without_addon_only_the_keys_of_the_core():
    """The registry accepts keys of an addon only if they are passed."""
    assert dict(registry.entries()) == dict(registry.ENTRIES)
    assert not any(name.startswith("example_addon.") for name in registry.ENTRIES)


def test_addon_brings_keys_with_default_type_and_explanation():
    all_ = registry.entries(ADDON_KEY)
    assert set(all_) == set(registry.ENTRIES) | {
        "example_addon.limit",
        "example_addon.level",
        "example_addon.words",
    }
    limit = all_["example_addon.limit"]
    assert limit.type is registry.Type.FIGURE and limit.default == 3
    assert (limit.smallest, limit.largest) == (1, 9)
    assert all_["example_addon.level"].selection == ("niedrig", "mean")
    assert all_["example_addon.words"].default == ("one",)
    with pytest.raises(TypeError):
        all_["example_addon.limit"] = limit
    for name, entry in all_.items():
        check = load.value_check(name, entry, _en(name, entry))
        assert check.error == () and check.warnings == (), name


def test_keys_of_the_test_connector_pass_their_check():
    for name, entry in registry.entries(connector_example.SETTINGS).items():
        assert load.value_check(name, entry, _en(name, entry)).error == (), name


def _addon_settings(**different) -> domain.AddonSettings:
    values = {
        "key": "example_addon.value",
        "type": "text",
        "default": "",
        "explanation": "Ein Wert des Beispielpakets.",
        **different,
    }
    return domain.AddonSettings(**values)


@pytest.mark.parametrize(
    "setting",
    [
        _addon_settings(key="without_point"),
        _addon_settings(key="Beispielpaket.Wert"),
        _addon_settings(key="ai.own"),
        _addon_settings(key="times.tick_s"),
        _addon_settings(key="read.new"),
        _addon_settings(type="unknown"),
        _addon_settings(type="object", default=[]),
    ],
    ids=[
        "without_section",
        "large",
        "section_ai_of_core",
        "key_of_core",
        "section_read_of_core",
        "type_unknown",
        "object",
    ],
)
def test_invalid_key_of_an_addon_is_rejected(setting):
    """Own section, never one of the core; known type (without object list)."""
    with pytest.raises(ValueError, match="Add-on setting"):
        registry.entries([setting])


_EXAMPLE_CATALOG = catalog.Catalog(
    de={"config.example_addon.value": "Ein Wert des Beispielpakets."},
    en={"config.example_addon.value": "A value of the example addon."},
)


def test_explained_by_the_addon_catalog():
    """An addon with a catalog: the explanation is there as `config.<key>`; one passed along then
    does not count."""
    registry.explained([_addon_settings(explanation="")], _EXAMPLE_CATALOG)
    with pytest.raises(ValueError, match="example_addon.other"):
        registry.explained([_addon_settings(key="example_addon.other")], _EXAMPLE_CATALOG)


def test_explained_fields_by_the_addon_catalog():
    """The fields of an object list: `config.<key>.<field>` in the catalog of the addon."""
    field = _addon_settings(key="name", explanation="")
    whitelist = _addon_settings(type="object", default=[], explanation="", fields=(field,))
    with_list = catalog.Catalog(
        de={"config.example_addon.value": "Liste.", "config.example_addon.value.name": "Name."},
        en={"config.example_addon.value": "List.", "config.example_addon.value.name": "Name."},
    )
    registry.explained([whitelist], with_list)
    with pytest.raises(ValueError, match="field 'name'"):
        registry.explained([whitelist], _EXAMPLE_CATALOG)


def test_explained_without_catalog_needs_its_own():
    """An addon without a catalog brings the explanation itself,
    non-empty."""
    registry.explained([_addon_settings()], None)
    with pytest.raises(ValueError, match="no explanation"):
        registry.explained([_addon_settings(explanation=" ")], None)


def test_addon_key_twice_or_as_a_section():
    with pytest.raises(ValueError, match="example_addon.value"):
        registry.entries([_addon_settings(), _addon_settings()])
    with pytest.raises(ValueError, match="example_addon.value"):
        registry.entries([_addon_settings(), _addon_settings(key="example_addon.value.inside")])


def _config(tmp_path, content: dict):
    file = tmp_path / "config.json"
    file.write_text(json.dumps(content), encoding="utf-8")
    return file


def test_passed_keys_are_loaded_and_checked(tmp_path):
    """Passed: read, checked against the type, missing ones with default."""
    file = _config(tmp_path, {"example_addon": {"limit": 5}})
    loaded = load.load(file, addons=ADDON_KEY)
    assert loaded.values["example_addon.limit"] == 5
    assert loaded.values["example_addon.level"] == "mean"
    assert loaded.values["example_addon.words"] == ["one"]
    assert loaded.warnings == ()


@pytest.mark.parametrize("value", [0, 10, "three"])
def test_nonsensical_value_of_a_passed_addon_allows_no_run(tmp_path, value):
    """An impossible value is an error for switched-on addons and the chosen connector, as for
    the core."""
    file = _config(tmp_path, {"example_addon": {"limit": value}})
    with pytest.raises(domain.RunImpossible, match="example_addon.limit"):
        load.load(file, addons=ADDON_KEY)


SPECIAL_VALUE = (
    domain.AddonSettings(
        key="example_addon.amount",
        type="decimal",
        default=0,
        explanation="Ein Betrag.",
        smallest=0,
        also_allowed=(-1,),
    ),
    domain.AddonSettings(
        key="example_addon.steps",
        type="object",
        default=[],
        explanation="Schritte.",
        fields=(
            domain.AddonSettings(
                key="count",
                type="figure",
                default=1,
                explanation="Eine Anzahl.",
                smallest=1,
                largest=9,
                also_allowed=(-1,),
            ),
        ),
    ),
    domain.AddonSettings(
        key="example_addon.by_language",
        type="figure",
        default=None,
        explanation="Eine Zahl je Sprache.",
        smallest=0,
        also_allowed=(-1,),
        language_defaults="vbkb.addons.example.texts",
    ),
)


@pytest.mark.parametrize("value", [-1, -1.0, 0, 0.5, 20])
def test_special_value_beside_the_smallest_is_allowed(value):
    """`also_allowed` names single values outside the limits that are valid all the same."""
    name = "example_addon.amount"
    check = load.value_check(name, registry.entries(SPECIAL_VALUE)[name], value)
    assert check.error == () and check.warnings == ()
    assert check.value == value


@pytest.mark.parametrize("value", [-0.5, -2, -1.01])
def test_special_value_allows_nothing_else_below_the_smallest(value):
    """Only the value itself, not the range up to it; the error names it."""
    name = "example_addon.amount"
    check = load.value_check(name, registry.entries(SPECIAL_VALUE)[name], value)
    assert check.error == (f"{name}: {value:g} is not possible (allowed: at least 0 or -1)",)


def test_special_value_in_a_field_and_with_a_default_by_language():
    """The field of an object list and a setting with its default in the language file keep it."""
    all_ = registry.entries(SPECIAL_VALUE)
    assert all_["example_addon.by_language"].also_allowed == (-1,)
    name = "example_addon.steps"
    assert load.value_check(name, all_[name], [{"count": -1}]).error == ()
    (error,) = load.value_check(name, all_[name], [{"count": 0}]).error
    assert error.endswith("0 is not possible (allowed: from 1 to 9 or -1)")


def test_keys_of_a_non_passed_addon_are_not_checked(tmp_path):
    """A connector that was not chosen: its nonsense value stops nothing, it just has no effect."""
    file = _config(tmp_path, {"example_addon": {"limit": "three"}})
    loaded = load.load(file)
    assert not any(name.startswith("example_addon") for name in loaded.values)
    assert loaded.warnings == ("unknown key: example_addon (has no effect)",)


# --- Word lists of the structure check ------------------------------------------------------

STRUCTURE_WORDS = ("structure.office_words", "structure.template_words")


@pytest.mark.parametrize(
    ("code", "office", "template"),
    [
        ("de", "urlaub*", "kopiervorlage"),
        ("en", "archive", "template"),
        ("en_gb", "archive", "template"),
        ("es", "vacaciones", "plantilla"),
    ],
)
def test_structure_words_are_filled_in_every_language(tmp_path, code, office, template):
    values = load.load(_config(tmp_path, {"language": code})).values
    for name, word in zip(STRUCTURE_WORDS, (office, template), strict=True):
        assert word in values[name], (code, name)


@pytest.mark.parametrize("code", sorted(catalog.language_files(catalog.CORE)))
def test_structure_words_are_plain_words(code):
    """Lower case, none twice, `*` only at the end: that is all the comparison understands."""
    for name in STRUCTURE_WORDS:
        words = registry.default_value(name, registry.ENTRIES[name], code)
        assert words and len(words) == len(set(words)), (code, name)
        for word in words:
            assert re.fullmatch(r"[^\W\d_]+( [^\W\d_]+)*\*?", word), (code, name, word)
            assert word == word.lower(), (code, name, word)


def test_structure_words_may_be_empty(tmp_path):
    empty = {name.split(".")[1]: [] for name in STRUCTURE_WORDS}
    values = load.load(_config(tmp_path, {"language": "de", "structure": empty})).values
    assert [values[name] for name in STRUCTURE_WORDS] == [[], []]


# --- Defaults in English -------------------------------------------------------------------

_GERMAN_LETTERS = re.compile(r"[äöüÄÖÜß]")
# Word beginning suffices (`Vorgangs`, `Fristen`); `Januar` only as a whole word (not `January`).
_GERMAN_WORDS = re.compile(r"\b(?:Januar\b|Frist|Vorgang|Beteiligte|Sonstiges)")


def _texts_of(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict | types.MappingProxyType):
        return [t for v in value.values() for t in _texts_of(v)]
    if isinstance(value, list | tuple):
        return [t for v in value for t in _texts_of(v)]
    return []


def test_defaults_have_no_german():
    """What is shipped is English: the fixed defaults and, for settings that
    depend on the language, those of the English language file (also the legal forms)."""
    found = [
        (name, text)
        for name, entry in registry.ENTRIES.items()
        for text in _texts_of(_en(name, entry))
        if _GERMAN_LETTERS.search(text) or _GERMAN_WORDS.search(text)
    ]
    assert found == []


def test_rules_fallbacks_equal_the_defaults():
    """The fallback values of the rules and features are the defaults of the registry."""
    default = _defaults()
    rules = facts_list.Rules()
    # Language-dependent values have no fallback in the code: empty, the caller passes them in.
    assert rules.own_roles == () and rules.without_fingerprint == ()
    assert rules.legal_forms == ()
    assert parties_ai.Values().case == default["features.parties.case_genitive"]
    months, forms = default["features.facts.months"], default["features.facts.date_patterns"]
    assert document_ai.find_data("3 March 2026", months, forms) == (date(2026, 3, 3),)


def test_blocklists_sender_lists_and_login_names_are_marked_private():
    """Their values never go onto the page of the customization (`_Customization.md`): the
    blocklists, the lists of who may ask, login names, addresses and the secrets file."""
    assert registry.PARTS["source"]["exclude"].private
    added = registry.entries(
        (
            *mail.SETTINGS,
            *telegram.SETTINGS,
            *mobile_upload.SETTINGS,
            *ai_claude.CONNECTOR.settings,
        )
    )
    marked = {name for name, entry in added.items() if entry.private}
    assert marked == {
        "storage.blocklist",
        "mail.whitelist",
        "telegram.whitelist",
        "mobile_upload.locked",
        "mail.imap.user",
        "mail.smtp.user",
        "mail.smtp.sender",
        "features.alert.smtp.user",
        "features.alert.smtp.sender",
        "features.alert.recipient",
        "features.notices.sender",
        "ai_claude.login_account",
        "machine.secrets_file",
    }


def test_private_mark_of_an_add_on_reaches_its_entry_and_fields():
    field = domain.AddonSettings(key="who", type="text", default="", private=True)
    settings = (
        domain.AddonSettings(key="x_y.list", type="list", default=[], private=True),
        domain.AddonSettings(key="x_y.objects", type="object", default=[], fields=(field,)),
    )
    added = registry.entries(settings)
    assert added["x_y.list"].private
    assert not added["x_y.objects"].private
    assert registry.fields(added["x_y.objects"])["who"].private
