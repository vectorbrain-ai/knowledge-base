"""Overall check: everything that `vbkb check` reports about this machine.

Core cases of config, reconcile, exclusion and alert; the channel cases recreated with the test
addon. Programs run as
replacements (`tests.environment.replace_program`), never the real ones; each case sets the
list of checked programs itself, so that nothing depends on what is installed on the machine.
"""

import dataclasses
import json
import types
import unicodedata
from pathlib import Path

import pytest

from tests import addon_example, connector_example
from tests.environment import locations as test_locations
from tests.environment.replace_program import Answer, ReplaceProgram
from vbkb import domain
from vbkb.base import catalog
from vbkb.config import load, registry
from vbkb.render import wording
from vbkb.tasks import overall_check

SEVERITY = domain.Severity
SECRET = "streng-geheim-123"
LANGUAGE_LIST = 'List of available languages in "C:\\tessdata/" ({n}):\n{languages}\n'


def _locations(tmp_path: Path, config: dict | None = None, *, example: bool = True):
    """Fresh locations with a valid config without AI; `config` is mixed in on top."""
    reason = {"ai": {"connector": ""}}
    locations = test_locations.fresh_locations(tmp_path / "world", config=reason, example=example)
    if config:
        locations.config_change(config)
    return locations


def _check(locations, *, programs=None, ai_load=None, file=None):
    findings = overall_check.check(
        file or locations.config, ai_load=ai_load, programs=programs or {}
    )
    assert all(isinstance(b, domain.CheckFinding) for b in findings)
    return findings


def _texts(findings) -> list[str]:
    return [b.text for b in findings]


def _with(findings, *parts: str) -> list[str]:
    return [b.text for b in findings if all(part in b.text for part in parts)]


def _languages(*languages: str) -> Answer:
    return Answer(stdout=LANGUAGE_LIST.format(n=len(languages), languages="\n".join(languages)))


def _ocr(tmp_path: Path, *answers: Answer) -> ReplaceProgram:
    replace = ReplaceProgram(tmp_path / "tesseract", name="tesseract")
    replace.preset(*answers)
    return replace


# --- Entirely fine ----------------------------------------------------------------------------


def test_valid_config_reports_nothing(tmp_path):
    """Fully set up → no message."""
    assert _check(_locations(tmp_path)) == ()


def test_default_config_has_no_findings(tmp_path):
    """The English defaults fit together — empty config, only
    required values (also with parties switched on) → no message about page shape or
    value lists; `without_fingerprint` is the label of the miscellaneous field, `own_roles`
    is in the roles value list."""
    assert _check(_locations(tmp_path / "a", example=False)) == ()
    parties = {"features": {"parties": {"enabled": True, "template": "template.md"}}}
    assert _check(_locations(tmp_path / "b", parties, example=False)) == ()
    # The defaults depend on the language: they fit together in every language file.
    for language in catalog.languages():
        default = {
            name: registry.default_value(name, e, language) for name, e in registry.ENTRIES.items()
        }
        misc = default["dossier.misc_caption"]
        assert default["features.facts.without_fingerprint"] == (misc,), language
        roles = {v["name"]: v["values"] for v in default["dossier.value_lists"]}["roles"]
        assert set(default["features.facts.own_roles"]) <= set(roles), language


def test_changes_nothing(tmp_path):
    """Returns messages, writes nothing: config, secrets and memory stay."""
    secret = tmp_path / "secret" / "geheimnisse.txt"
    secret.parent.mkdir()
    secret.write_text("ANDERES=1\n", encoding="utf-8")
    locations = _locations(
        tmp_path,
        {
            "machine": {"secrets_file": str(secret)},
            "features": {"alert": {"enabled": True}},
            "read": {"serienordnr": ["x"]},
        },
    )
    beforehand_config = locations.config.read_bytes()
    beforehand_memory = sorted(locations.memory.rglob("*"))
    assert _check(locations)
    assert locations.config.read_bytes() == beforehand_config
    assert secret.read_text(encoding="utf-8") == "ANDERES=1\n"
    assert sorted(locations.memory.rglob("*")) == beforehand_memory
    assert sorted(p.name for p in locations.config.parent.iterdir()) == ["config.json"]


# --- The config itself ------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["", "   ", "{broken", "[]"])
def test_unreadable_config_is_exactly_one_message(tmp_path, text):
    """Empty or broken config — nothing to check; exactly one message naming the file
    (as `RunImpossible`, the caller does the output)."""
    locations = _locations(tmp_path)
    locations.config_raw(text)
    with pytest.raises(domain.RunImpossible) as error:
        _check(locations)
    assert str(locations.config) in str(error.value)


def test_missing_config_is_exactly_one_message(tmp_path):
    locations = _locations(tmp_path)
    locations.config_raw(None)
    with pytest.raises(domain.RunImpossible, match="The config is missing"):
        _check(locations)


def test_typo_in_the_key_is_named(tmp_path):
    """Typo `read.serienordnr` → one message naming the key."""
    findings = _check(_locations(tmp_path, {"read": {"serienordnr": ["Rohdaten"]}}))
    assert _texts(findings) == ["unknown key: read.serienordnr (has no effect)"]
    assert findings[0].severity is SEVERITY.WARNING


def test_old_section_name_is_unknown(tmp_path):
    """`features.wanderung` is unknown, `features.quote_search` is not."""
    old = _check(_locations(tmp_path / "old", {"features": {"wanderung": {"coverage": 0.8}}}))
    assert _texts(old) == ["unknown key: features.wanderung (has no effect)"]
    new = _check(_locations(tmp_path / "new", {"features": {"quote_search": {"coverage": 0.8}}}))
    assert new == ()


def test_typo_under_supplement_is_named(tmp_path):
    """`supplement.read.serienordnr` → one message with the key."""
    findings = _check(_locations(tmp_path, {"supplement": {"read": {"serienordnr": ["x"]}}}))
    assert _texts(findings) == ["unknown key: supplement.read.serienordnr (has no effect)"]


def test_broken_page_shape_is_one_message_not_one_per_dossier(tmp_path):
    """`dossier.page` empty → exactly one message, no matter
    how many cases there are; the reconcile takes it into the head of its report."""
    findings = _check(_locations(tmp_path, {"dossier": {"page": []}}))
    assert _texts(findings) == [
        "dossier.page: the list is empty — the project page would have no section"
    ]


# --- Alert and secrets ------------------------------------------------------------------------


def _mail(tmp_path: Path, secrets: str | bytes | None, **more) -> dict:
    file = tmp_path / "secret" / "geheimnisse.txt"
    file.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(secrets, str):
        file.write_text(secrets, encoding="utf-8")
    elif isinstance(secrets, bytes):
        file.write_bytes(secrets)
    alert = {
        "enabled": True,
        "recipient": ["leitung@firma.test"],
        "smtp": {"host": "mail.company.test", "user": "scan@firma.test"},
    }
    alert.update(more)
    return {
        "machine": {"secrets_file": str(file)},
        "features": {"alert": alert},
    }


def test_unreadable_secrets_file_is_a_message_not_impossible(tmp_path):
    """a secrets file that cannot be read gives a message, not "check impossible"."""
    raw = _mail(tmp_path, None)
    (tmp_path / "secret" / "geheimnisse.txt").mkdir()
    findings = _check(_locations(tmp_path, raw))
    assert len(findings) == 1
    assert "The secrets file is not readable" in findings[0].text


def test_missing_mail_password_is_reported_without_value(tmp_path):
    """Mail on, password missing → message; added → none; never a value."""
    locations = _locations(tmp_path, _mail(tmp_path, f"ANDERES={SECRET}\n"))
    findings = _check(locations)
    assert _texts(findings) == _with(findings, "STOERMELDUNG_SMTP_PASS")
    assert len(findings) == 1
    assert findings[0].severity is SEVERITY.WARNING
    assert SECRET not in findings[0].text
    (tmp_path / "secret" / "geheimnisse.txt").write_text(
        f"STOERMELDUNG_SMTP_PASS={SECRET}\n", encoding="utf-8"
    )
    assert _check(locations) == ()


def test_missing_mail_password_is_english_under_en(tmp_path):
    """The message about the missing secret is display: entirely English under `en`, with location
    and purpose from the catalog; without a secrets file the hint to the setting. The command
    sets the language before the check (`check` does not go through `settings.start`)."""
    raw = _mail(tmp_path, f"ANDERES={SECRET}\n")
    wording.use("en")
    file = tmp_path / "secret" / "geheimnisse.txt"
    assert _texts(_check(_locations(tmp_path, raw))) == [
        "Secret STOERMELDUNG_SMTP_PASS is missing (sending fault alerts) — set it in the "
        "administration with “Set”, or add the line `STOERMELDUNG_SMTP_PASS=…` to the file "
        f"{file}."
    ]
    raw["machine"]["secrets_file"] = ""
    assert _texts(_check(_locations(tmp_path / "ohne", raw))) == [
        "Secret STOERMELDUNG_SMTP_PASS is missing (sending fault alerts): no secrets file is set "
        "in the config (machine.secrets_file)."
    ]


def test_mail_off_needs_no_password(tmp_path):
    """With mail switched off it reports nothing, even without a secrets file."""
    locations = _locations(tmp_path, {"features": {"alert": {"enabled": False}}})
    assert _check(locations) == ()


def test_without_secrets_file_names_the_setting(tmp_path):
    """Without a registered secrets file the required secret is reported, with a
    hint to `machine.secrets_file`."""
    raw = _mail(tmp_path, None)
    raw["machine"]["secrets_file"] = ""
    findings = _check(_locations(tmp_path, raw))
    assert _with(findings, "STOERMELDUNG_SMTP_PASS", "machine.secrets_file")


def test_secrets_file_not_utf8_reported_once_and_checking_continues(tmp_path):
    """Secrets file in ANSI → „save it as UTF-8“ exactly once; the other checks
    continue (here a missing required mail value)."""
    ansi = f"STOERMELDUNG_SMTP_PASS=Kennwört{SECRET}\n".encode("cp1252")
    locations = _locations(
        tmp_path, _mail(tmp_path, ansi, smtp={"host": "", "user": "x@firma.test"})
    )
    findings = _check(locations)
    assert len(_with(findings, "save it as UTF-8")) == 1
    assert "Pflichtwert fehlt: features.alert.smtp.host" in _texts(findings)
    assert not _with(findings, SECRET)


def test_alert_required_values_only_when_on(tmp_path):
    """Recipient, server and login name are required when the alert is on."""
    enabled = _check(_locations(tmp_path / "enabled", {"features": {"alert": {"enabled": True}}}))
    for name in ("recipient", "smtp.host", "smtp.user"):
        assert f"Pflichtwert fehlt: features.alert.{name}" in _texts(enabled)
    disabled = _locations(tmp_path / "disabled", {"features": {"alert": {"recipient": []}}})
    assert _check(disabled) == ()


def test_secrets_file_without_full_path(tmp_path):
    raw = _mail(tmp_path, None)
    raw["machine"]["secrets_file"] = "geheim.txt"
    findings = _check(_locations(tmp_path, raw))
    assert _texts(findings) == [
        "machine.secrets_file ist kein vollständiger Pfad: „geheim.txt“ — "
        "mit Laufwerk oder Wurzel angeben"
    ]


@pytest.mark.parametrize(
    ("language", "required", "incomplete"),
    [
        (
            "en",
            "Required value missing: features.alert.smtp.host",
            "machine.secrets_file is not a complete path: “geheim.txt” — enter it with a drive "
            "or root",
        ),
        (
            "es",
            "Falta un valor obligatorio: features.alert.smtp.host",
            "machine.secrets_file no es una ruta completa: «geheim.txt» — indícala con unidad "
            "o raíz",
        ),
    ],
)
def test_required_value_and_incomplete_path_in_the_set_language(
    tmp_path, language, required, incomplete
):
    """What `vbkb check` says about the alert comes from the language file."""
    raw = _mail(tmp_path, None, smtp={"host": "", "user": "x@firma.test"})
    raw["machine"]["secrets_file"] = "geheim.txt"
    wording.use(language)
    assert _texts(_check(_locations(tmp_path, raw))) == [required, incomplete]


# --- Programs ---------------------------------------------------------------------------------


def test_missing_programs_are_reported(tmp_path, monkeypatch):
    """Tesseract present, pdftotext only as a name and not on the search path, tar as a path
    without file, soffice empty → two messages; if pdftotext is on the search path, only the one
    about tar remains."""
    ocr = _ocr(tmp_path, _languages("eng", "osd"), _languages("eng", "osd"))
    missing = ReplaceProgram(tmp_path / "pdf_missing", name="pdftotext")
    missing.on_path(monkeypatch)
    missing.missing()
    without_file = tmp_path / "programs" / "tar.exe"
    locations = _locations(
        tmp_path,
        {
            "machine": {
                "tesseract": str(ocr.program),
                "pdftotext": "pdftotext",
                "tar": str(without_file),
                "soffice": "",
            }
        },
    )
    findings = _check(locations, programs=overall_check.PROGRAMS)
    assert _texts(findings) == [
        "Program not found: machine.pdftotext (pdftotext) — "
        "without it, this is missing: text from PDFs",
        f"Program not found: machine.tar ({without_file}) — without it, this is missing: archives",
    ]
    assert {b.severity for b in findings} == {SEVERITY.WARNING}
    ReplaceProgram(tmp_path / "pdf_present", name="pdftotext").on_path(monkeypatch)
    findings = _check(locations, programs=overall_check.PROGRAMS)
    assert _texts(findings) == [
        f"Program not found: machine.tar ({without_file}) — without it, this is missing: archives"
    ]


def test_only_the_programs_of_the_check_list(tmp_path):
    locations = _locations(tmp_path, {"machine": {"tar": str(tmp_path / "missing.exe")}})
    assert _check(locations, programs={"machine.pdftotext": "Text aus PDFs"}) == ()


# --- Text recognition languages ---------------------------------------------------------------


def _with_ocr(tmp_path: Path, replace: ReplaceProgram, **read) -> test_locations.Locations:
    return _locations(
        tmp_path,
        {"machine": {"tesseract": str(replace.program)}, "read": read},
    )


OCR = {"machine.tesseract": "Texterkennung gescannter Seiten"}


def test_missing_language_is_named_once(tmp_path):
    """„deu+eng“, the text recognition knows only eng and osd → one message naming deu
    (not eng); if it knows both, none."""
    replace = _ocr(tmp_path, _languages("eng", "osd"), _languages("deu", "eng", "osd"))
    locations = _with_ocr(tmp_path, replace, ocr_language="deu+eng")
    findings = _check(locations, programs=OCR)
    assert len(findings) == 1
    assert findings[0].text.startswith("read.ocr_language:")
    assert "deu" in findings[0].text and "eng" not in findings[0].text
    assert findings[0].severity is SEVERITY.WARNING
    assert _check(locations, programs=OCR) == ()
    assert [a["arguments"] for a in replace.calls()] == [["--list-langs"]] * 2


def test_every_missing_language_exactly_once(tmp_path):
    replace = _ocr(tmp_path, _languages("eng"))
    locations = _with_ocr(tmp_path, replace, ocr_language="deu+frk+deu+eng")
    (text,) = _texts(_check(locations, programs=OCR))
    assert "deu, frk" in text
    assert text.count("deu") == 1


def test_empty_language_folder(tmp_path):
    """Configured, empty language folder → it is passed on, and every
    language is missing."""
    language_folder = tmp_path / "tessdata"
    language_folder.mkdir()
    replace = _ocr(tmp_path, _languages())
    locations = _locations(
        tmp_path,
        {
            "machine": {"tesseract": str(replace.program), "tessdata": str(language_folder)},
            "read": {"ocr_language": "deu+eng"},
        },
    )
    (text,) = _texts(_check(locations, programs=OCR))
    assert "deu, eng" in text
    assert replace.calls()[0]["arguments"] == [
        "--tessdata-dir",
        str(language_folder),
        "--list-langs",
    ]


def test_unreadable_language_list_names_the_reason(tmp_path):
    """The language list cannot be read → one message with the reason."""
    replace = _ocr(tmp_path, Answer(stderr="tessdata nicht lesbar\n", return_value=1))
    findings = _check(_with_ocr(tmp_path, replace), programs=OCR)
    assert _texts(findings) == [
        "read.ocr_language: cannot be checked, the language list of text recognition is unreadable "
        "(tessdata nicht lesbar)"
    ]


def test_without_text_recognition_in_the_check_list_the_language_check_is_silent(tmp_path):
    """If text recognition is not in the check list, the language check calls nothing
    and stays silent."""
    replace = _ocr(tmp_path, _languages())
    locations = _with_ocr(tmp_path, replace, ocr_language="deu")
    assert _check(locations, programs={}) == ()
    assert replace.calls() == []


# --- Locations and exclusions -----------------------------------------------------------------


def test_unreachable_memory_is_a_fault(tmp_path):
    locations = _locations(tmp_path)
    locations.memory.rmdir()
    findings = _check(locations)
    assert len(findings) == 1
    assert findings[0].severity is SEVERITY.FAULT
    assert "Gedächtnis" in findings[0].text and "nicht erreichbar" in findings[0].text


def test_unreachable_volume_is_a_fault(tmp_path):
    locations = _locations(tmp_path, example=False)
    (locations.volume("Angebot") / "_volume_marker").rmdir()
    locations.volume("Angebot").rmdir()
    findings = _check(locations)
    assert [b.severity for b in findings] == [SEVERITY.FAULT]
    assert str(locations.volume("Angebot")) in findings[0].text


def test_incomplete_path_is_reported_and_none_of_it_touched(tmp_path):
    locations = _locations(tmp_path)
    raw = locations.config_read()
    raw["machine"]["volumes"][0]["path"] = "Projekte"
    locations.config_write(raw)
    findings = _check(locations)
    assert _texts(findings) == [
        "machine.volumes[0].path ist kein vollständiger Pfad: „Projekte“ — "
        "mit Laufwerk oder Wurzel angeben"
    ]


def test_empty_locations_report_only_the_self_check(tmp_path):
    locations = _locations(tmp_path, {"machine": {"memory": ""}})
    assert _texts(_check(locations)) == ["Pflichtwert fehlt: machine.memory"]


def test_round_unchecked_needs_no_memory_work_and_log_folder(tmp_path):
    """Data sources and volumes suffice; nothing is checked and no folder is created."""
    config = tmp_path / "config.json"
    volume = {"type": "Projekt", "path": str(tmp_path / "fehlt")}
    config.write_text(json.dumps({"machine": {"volumes": [volume]}}), encoding="utf-8")

    round_ = overall_check.round_unchecked(config, load.load(config))

    assert [entry["path"] for entry in round_.value("machine.volumes")] == [volume["path"]]
    assert round_.start.config == config
    assert list(tmp_path.iterdir()) == [config]


def test_exclusion_without_folder_names_kind_and_entry(tmp_path):
    """Entries that match no folder, with kind and entry; an entry with `*` and
    different case matches; an unreachable volume reports no exclusions."""
    locations = _locations(tmp_path)
    raw = locations.config_read()
    raw["storage"]["sources"][0]["exclude"] = ["*/fotos", "Archiv", "1370_Halle_Nord/Alt"]
    raw["storage"]["sources"][1]["exclude"] = ["Gibt_es_nicht"]
    raw["machine"]["volumes"][1]["path"] = str(tmp_path / "rel_path")
    locations.config_write(raw)
    findings = _check(locations)
    assert _with(findings, "Exclusion without a folder") == [
        "Exclusion without a folder: Projekt Archiv — matches no folder",
        "Exclusion without a folder: Projekt 1370_Halle_Nord/Alt — matches no folder",
    ]
    assert {b.severity for b in findings if "Exclusion" in b.text} == {SEVERITY.WARNING}
    assert not _with(findings, "Gibt_es_nicht")


def test_exclusion_with_double_star_searches_in_depth(tmp_path):
    """`**`: the check searches across all levels up to the first match; without a match it
    reports."""
    locations = _locations(tmp_path)
    raw = locations.config_read()
    root = Path(raw["machine"]["volumes"][0]["path"])
    (root / "Tief" / "a" / "b" / "c" / "Personal").mkdir(parents=True)
    raw["storage"]["sources"][0]["exclude"] = ["**/personal", "**/Persnal", "Tief/**/Personal"]
    locations.config_write(raw)
    findings = _check(locations)
    assert _with(findings, "Exclusion without a folder") == [
        "Exclusion without a folder: Projekt **/Persnal — matches no folder",
    ]


def test_exclusion_finds_the_folder_in_the_other_unicode_form(tmp_path):
    locations = _locations(tmp_path)
    raw = locations.config_read()
    root = Path(raw["machine"]["volumes"][0]["path"])
    (root / "Tief" / unicodedata.normalize("NFD", "Vergütung")).mkdir(parents=True)
    raw["storage"]["sources"][0]["exclude"] = ["**/Vergütung", "Tief/Vergütung"]
    locations.config_write(raw)
    assert not _with(_check(locations), "Exclusion without a folder")


def test_exclusion_deep_search_skips_unreadable_folders(tmp_path, monkeypatch):
    """A folder without read permission below the root does not abort the search: the typo
    is still reported, a match behind the blocked folder is still found."""
    locations = _locations(tmp_path)
    raw = locations.config_read()
    root = Path(raw["machine"]["volumes"][0]["path"])
    (root / "A_gesperrt" / "inside").mkdir(parents=True)
    (root / "B" / "x" / "Personal").mkdir(parents=True)
    raw["storage"]["sources"][0]["exclude"] = ["**/Personal", "**/Persnal"]
    locations.config_write(raw)
    real = overall_check.file_store.subfolder

    def subfolder(path):
        if Path(path).name == "A_gesperrt":
            raise domain.Environment(f"{path}: Zugriff verweigert")
        return real(path)

    monkeypatch.setattr(overall_check.file_store, "subfolder", subfolder)
    findings = _check(locations)
    assert _with(findings, "Exclusion without a folder") == [
        "Exclusion without a folder: Projekt **/Persnal — matches no folder",
    ]


def test_exclusion_on_one_of_several_volumes_suffices(tmp_path):
    locations = _locations(tmp_path)
    second = tmp_path / "second"
    (second / "Nur_hier").mkdir(parents=True)
    raw = locations.config_read()
    raw["storage"]["sources"].append(
        {"type": "Allgemein", "only_text": True, "key_prefix": "A-", "exclude": []}
    )
    raw["storage"]["sources"][2]["exclude"] = ["Nur_hier", "Nirgends"]
    raw["machine"]["volumes"] += [
        {"type": "Allgemein", "path": str(tmp_path / "first_one")},
        {"type": "Allgemein", "path": str(second), "name": "Zweites"},
    ]
    (tmp_path / "first_one").mkdir()
    locations.config_write(raw)
    assert _with(_check(locations), "Exclusion") == [
        "Exclusion without a folder: Allgemein Nirgends — matches no folder"
    ]


# --- Volume inside a volume -------------------------------------------------------------------


def _open_volumes(tmp_path: Path, *volumes: tuple[str, Path], exclude=(), blocklist=()):
    """Locations with a source of free folders and these further volumes (type, path)."""
    locations = _locations(tmp_path)
    raw = locations.config_read()
    raw["storage"]["sources"].append(
        {"type": "Allgemein", "only_text": True, "key_prefix": "A-", "exclude": list(exclude)}
    )
    raw["storage"]["blocklist"] = list(blocklist)
    for number, (kind, path) in enumerate(volumes):
        path.mkdir(parents=True, exist_ok=True)
        (path / "folder").mkdir(exist_ok=True)
        raw["machine"]["volumes"].append({"type": kind, "path": str(path), "name": f"V{number}"})
    locations.config_write(raw)
    return locations


def _nested(findings) -> list[domain.CheckFinding]:
    return [b for b in findings if "liegt in der Datenquelle" in b.text]


def test_volume_in_volume_is_one_warning_with_both_paths(tmp_path):
    outer = tmp_path / "Daten"
    inner = outer / "Austausch"
    locations = _open_volumes(tmp_path, ("Allgemein", outer), ("Allgemein", inner))
    (found,) = _nested(_check(locations))
    assert found.severity is SEVERITY.WARNING
    assert found.text == (
        f"Datenquelle Allgemein ({inner}) liegt in der Datenquelle Allgemein ({outer}) — "
        "die Dateien darin können doppelt gelesen werden. Tragen Sie den Ordner bei "
        "Allgemein unter „Ausgenommene Ordner“ ein."
    )


@pytest.mark.parametrize("entry", ["Austausch", "a/austausch", "**/Austausch", "a"])
def test_volume_in_volume_excluded_in_the_outer_source_is_silent(tmp_path, entry):
    outer = tmp_path / "Daten"
    inner = outer / "Austausch" if entry in ("Austausch", "**/Austausch") else outer / "a/Austausch"
    locations = _open_volumes(tmp_path, ("Allgemein", outer), ("Allgemein", inner), exclude=[entry])
    assert not _nested(_check(locations))


def test_volume_in_volume_locked_in_the_outer_source_is_silent(tmp_path):
    outer = tmp_path / "Daten"
    lock = {"type": "Allgemein", "rel_path": "Austausch", "identifier": ""}
    locations = _open_volumes(
        tmp_path, ("Allgemein", outer), ("Allgemein", outer / "Austausch"), blocklist=[lock]
    )
    assert not _nested(_check(locations))


@pytest.mark.parametrize(
    "first, second", [("Daten", "Daten2"), ("Daten", "Daten")], ids=["similar name", "same path"]
)
def test_volumes_beside_each_other_are_silent(tmp_path, first, second):
    locations = _open_volumes(
        tmp_path, ("Allgemein", tmp_path / first), ("Projekt", tmp_path / second)
    )
    assert not _nested(_check(locations))


# --- Volumes with the same name ---------------------------------------------------------------


def _named(locations, *names: str, **project) -> list[domain.CheckFinding]:
    """The messages about equal names, with these names for the volumes of `_open_volumes`."""
    raw = locations.config_read()
    for volume, name in zip(raw["machine"]["volumes"][-len(names) :], names, strict=True):
        volume["name"] = name
    raw["storage"]["sources"][0].update(project)
    locations.config_write(raw)
    return [b for b in _check(locations) if "heißen beide" in b.text]


def test_two_open_volumes_with_the_same_name_are_one_warning(tmp_path):
    first, second = tmp_path / "alt" / "Daten", tmp_path / "neu"
    locations = _open_volumes(tmp_path, ("Allgemein", first), ("Allgemein", second))
    (found,) = _named(locations, "", "daten")
    assert found.severity is SEVERITY.WARNING
    assert found.text == (
        f"Die Laufwerke {first} und {second} heißen beide „daten“ — gleichnamige Ordner oder "
        "lose Dateien des zweiten können in der Suche fehlen. Geben Sie dem zweiten, "
        f"{second}, einen eigenen Namen."
    )


def test_case_volume_with_the_name_of_an_open_one(tmp_path):
    """The volume of the source further down is the one that gets skipped."""
    open_, cases = tmp_path / "Scans", tmp_path / "Service"
    volumes = [("Allgemein", tmp_path / "Offen"), ("Allgemein", open_), ("Projekt", cases)]
    locations = _open_volumes(tmp_path, *volumes)
    names = ("", "service", "")
    (found,) = _named(locations, *names, without_number="general")
    assert f"dem zweiten, {open_}, einen" in found.text
    assert _named(locations, *names, without_number="omit") == []


def test_volumes_with_names_of_their_own_are_silent(tmp_path):
    volumes = [("Allgemein", tmp_path / name) for name in ("a", "b")]
    assert _named(_open_volumes(tmp_path, *volumes), "Daten", "Scans") == []


# --- Addons -----------------------------------------------------------------------------------


def test_broken_addon_does_not_hold_up_the_check_of_the_healthy_one(tmp_path):
    """The addon `kaputt` is not loadable, the healthy `beispiel` has a
    typo in its section → exactly two messages: the fault for the broken addon and the
    message for the healthy one; its keys apply (the valid one is not an unknown one)."""
    locations = _locations(
        tmp_path,
        {
            "features": {"addons": ["example", "broken"]},
            "example": {"limit": 5, "grenz": 4},
        },
    )
    with addon_example.mounted(), addon_example.mounted(None, name="broken"):
        findings = _check(locations)
    assert [b.severity for b in findings] == [SEVERITY.WARNING, SEVERITY.FAULT]
    assert findings[0].text == "unknown key: example.grenz (has no effect)"
    assert findings[1].text.startswith(
        "Add-on broken is not running: vbkb.addons.broken cannot be loaded"
    )


def test_addon_whose_loading_raises_is_reported_and_the_check_continues(tmp_path):
    """An addon whose loading raises yields a message with the error kind; the other
    checks continue (here a typo in the core)."""

    class Broken(types.ModuleType):
        def __getattr__(self, name):
            raise RuntimeError("Register kaputt")

    locations = _locations(
        tmp_path, {"features": {"addons": ["broken"]}, "read": {"serienordnr": []}}
    )
    with addon_example.mounted(Broken("vbkb.addons.broken"), name="broken"):
        findings = _check(locations)
    assert _texts(findings) == [
        "unknown key: read.serienordnr (has no effect)",
        "Add-on broken is not running: vbkb.addons.broken cannot be loaded "
        "(RuntimeError: Register kaputt)",
    ]


def test_checks_the_addons_of_the_named_config(tmp_path):
    """The given file is checked with its addons; a switched-off
    addon without a key yields no message, switched on its key applies."""
    locations = _locations(tmp_path)
    other = locations.config.parent / "other.json"
    raw = locations.config_read()
    raw["features"] = {"addons": ["example"]}
    raw["example"] = {"limit": 2}
    other.write_text(json.dumps(raw), encoding="utf-8")
    with addon_example.mounted():
        assert _check(locations, file=other) == ()
        assert _check(locations) == ()
        locations.config_change({"example": {"limit": 2}})
        assert _texts(_check(locations)) == ["unknown key: example (has no effect)"]


# --- AI connector -----------------------------------------------------------------------------


def _with_connector(tmp_path: Path) -> test_locations.Locations:
    return _locations(
        tmp_path,
        {
            "ai": {"connector": "example", "quota": "brake"},
            "company": {"tag": "test"},
            "read": {"core_documents": ["order"]},
        },
    )


def _load(connector):
    """Loads this connector for every name, none for an empty one (AI switched off)."""
    seen = []

    def load(name):
        seen.append(name)
        return connector if name else None

    load.seen = seen
    return load


@pytest.mark.parametrize("severity", list(SEVERITY))
def test_messages_of_the_connector_are_queued_like_own_ones(tmp_path, severity):
    load = _load(connector_example.connector(notice=severity))
    findings = _check(_with_connector(tmp_path), ai_load=load)
    assert findings == (
        domain.CheckFinding(text=connector_example.NOTICE_TEXT[severity], severity=severity),
    )
    assert load.seen == ["example"]


def test_connector_without_message_and_without_check(tmp_path):
    locations = _with_connector(tmp_path)
    assert _check(locations, ai_load=_load(connector_example.connector())) == ()
    without = connector_example.connector()
    without = domain.AiConnector(
        name=without.name,
        may_launch=without.may_launch,
        launch=without.launch,
        display=without.display,
        settings=without.settings,
    )
    assert _check(locations, ai_load=_load(without)) == ()


def test_connector_check_gets_the_round_with_its_keys(tmp_path):
    seen = []
    template = connector_example.connector()

    def check(round_):
        seen.append((round_.start.memory, round_.value(connector_example.ANSWER_KEY)))
        return []

    connector = domain.AiConnector(
        name=template.name,
        may_launch=template.may_launch,
        launch=template.launch,
        display=template.display,
        check=check,
        settings=template.settings,
    )
    locations = _with_connector(tmp_path)
    locations.config_change({"ai_example": {"answer": "configured"}})
    assert _check(locations, ai_load=_load(connector)) == ()
    assert seen == [(locations.memory, "configured")]


def test_raising_connector_check_is_a_message(tmp_path):
    """The connector's check raises → „Prüfung nicht möglich (RuntimeError: …)“,
    the other checks continue."""
    template = connector_example.connector()

    def check(round_):
        raise RuntimeError("geht nicht")

    connector = domain.AiConnector(
        name=template.name,
        may_launch=template.may_launch,
        launch=template.launch,
        display=template.display,
        check=check,
        settings=template.settings,
    )
    locations = _with_connector(tmp_path)
    locations.config_change({"read": {"serienordnr": []}})
    findings = _check(locations, ai_load=_load(connector))
    assert findings == (
        domain.CheckFinding(
            text="unknown key: read.serienordnr (has no effect)", severity=SEVERITY.WARNING
        ),
        domain.CheckFinding(
            text="KI-Anschluss example: Prüfung nicht möglich (RuntimeError: geht nicht)",
            severity=SEVERITY.FAULT,
        ),
    )
    wording.use("en")
    assert _texts(_check(locations, ai_load=_load(connector)))[-1] == (
        "AI connector example: check not possible (RuntimeError: geht nicht)"
    )


def test_check_returning_foreign_data_gives_english_reason(tmp_path):
    """If the connector's check returns something other than check messages, the reason appears as
    an English error text in the message."""
    template = connector_example.connector()
    connector = dataclasses.replace(template, check=lambda round_: ["kein Befund"])
    findings = _check(_with_connector(tmp_path), ai_load=_load(connector))
    assert _texts(findings) == [
        "KI-Anschluss example: Prüfung nicht möglich (not a check finding: 'kein Befund')"
    ]


def test_unloadable_connector_is_a_fault(tmp_path):
    findings = _check(_with_connector(tmp_path), ai_load=_load(None))
    assert [b.severity for b in findings] == [SEVERITY.FAULT]
    assert findings[0].text.startswith("AI connector example cannot be loaded")


def test_without_connector_nothing_about_ai(tmp_path):
    load = _load(connector_example.connector(notice=SEVERITY.FAULT))
    assert _check(_locations(tmp_path), ai_load=load) == ()
