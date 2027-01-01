"""Tests for the skeleton of the addon `questions`: what it registers at the extension point, its
keys with defaults, its check for `vbkb check` and its texts.

The settings are in the config under `questions.*` (no module file, no `enabled`, no `work_dir`);
`ANTHROPIC_API_KEY` is dropped. The secrets of the channels (`GEHEIMCODE`, passwords, tokens) are
checked by the channel addons; `questions` itself needs none — so it reports nothing without a
secrets file. Reading the secrets file (missing, not UTF-8, without `machine.secrets_file`) is
already done by `config.secrets` of the core (`tests/test_secrets.py`).
"""

import importlib
import logging
import re
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import wording
from vbkb.addons.questions.texts import de as texts_de
from vbkb.addons.questions.texts import en as texts_en
from vbkb.config import module_directory, registry, settings
from vbkb.tasks import overall_check

SEVERITY = domain.Severity
CITATION = "questions.citation_pattern"


# --- Environment ------------------------------------------------------------------------------


def _locations(tmp_path: Path, config: dict | None = None, *, enabled: bool = True):
    reason = {"ai": {"connector": ""}, "features": {"addons": [questions.ADDON] if enabled else []}}
    locations = test_locations.fresh_locations(tmp_path / "world", config=reason, example=False)
    if config:
        locations.config_change(config)
    return locations


def _round(locations) -> settings.Settings:
    return settings.for_round(settings.start(locations.config), addons=questions.SETTINGS)


def _check(locations, secrets_file: Path | None = None) -> list[domain.CheckFinding]:
    findings = list(questions.check(_round(locations), secrets_file))
    assert all(isinstance(b, domain.CheckFinding) for b in findings)
    return findings


def _cuts(pattern: list[str], line: str) -> bool:
    """Does one of the patterns match this one line? (The cutting off itself is not tested here.)"""
    return any(re.search(m, line) for m in pattern)


# --- Extension point --------------------------------------------------------------------------


def test_registers_only_settings_and_check(tmp_path):
    """`questions` brings keys and check and, as its only table, `questions_dispatch`,
    but no command, no addon type, no service (the watcher runs in the channel addons), no
    dependency and no acceptance of attachments."""
    directory = module_directory.directory([questions.ADDON], "", "brake", tmp_path)
    assert directory.findings == ()
    [addon] = directory.addons
    assert addon.name == "questions"
    assert addon.settings == questions.SETTINGS
    assert addon.check is questions.check
    assert questions.DISPATCH.name == "questions_dispatch"
    assert (addon.addon_types, addon.tables, addon.daemons) == ((), (questions.DISPATCH,), ())
    assert addon.commands == ()
    assert addon.need == () and addon.attachments is None


def test_load_and_check_without_side_effects(tmp_path, caplog):
    """The module directory loads several times per round: loading and `check` create nothing,
    write nothing and log nothing — also with an invalid citation pattern."""
    locations = _locations(tmp_path, {"questions": {"citation_pattern": ["(offen"]}})
    round_ = _round(locations)
    beforehand = sorted(tmp_path.rglob("*"))
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    for _ in range(2):
        importlib.reload(wording)
        importlib.reload(questions)
        questions.check(round_, None)
        module_directory.directory([questions.ADDON], "", "brake", locations.work_dir)
    assert sorted(tmp_path.rglob("*")) == beforehand
    assert [r for r in caplog.records if r.name.startswith("vbkb.addons")] == []


# --- Defaults and kinds -----------------------------------------------------------------------


def test_questions_defaults(tmp_path):
    """Defaults (answer time 180 s, deadline 5 min each for AI and drive and 60 min for sending
    and the rest, fixed texts, citation pattern) and for sending (enabled, 20 per day, choice
    30 min). No `enabled`,
    no `work_dir`, no administration, no model of the AI."""
    state = _round(_locations(tmp_path))
    defaults = {e.key: state.value(e.key) for e in questions.SETTINGS}
    assert defaults == {
        "questions.job": wording.JOB,
        "questions.answer_time_s": 180,
        "questions.deadline_ai_min": 5,
        "questions.deadline_drive_min": 5,
        "questions.deadline_blockade_min": 60,
        # empty = the text of the configured language from the addon's catalog
        "questions.texts.timeout": "",
        "questions.texts.not_answerable": "",
        "questions.texts.too_long": "",
        "questions.texts.nothing_understood": "",
        "questions.texts.not_retrievable": "",
        "questions.texts.understood": "",
        "questions.texts.forwarding_not_store": "",
        CITATION: texts_en.DEFAULTS[CITATION],
        "questions.send.enabled": True,
        "questions.send.per_day": 20,
        "questions.send.selection_min": 30,
    }
    names = {e.key for e in questions.SETTINGS}
    assert all(n.startswith("questions.") for n in names)
    assert (
        not {"questions.enabled", "questions.work_dir", "questions.administration.empty_run_min"}
        & names
    )
    assert not any(n.startswith("questions.") for n in registry.ENTRIES)


def test_questions_kinds_and_limits():
    """Every setting has its kind; times and amounts have a lower limit. The registry accepts
    all keys."""
    own = {e.key.removeprefix("questions."): e for e in questions.SETTINGS}
    types = {name: e.type for name, e in own.items()}
    assert types == {
        "job": "text",
        "answer_time_s": "figure",
        "deadline_ai_min": "figure",
        "deadline_drive_min": "figure",
        "deadline_blockade_min": "figure",
        "texts.timeout": "text",
        "texts.not_answerable": "text",
        "texts.too_long": "text",
        "texts.nothing_understood": "text",
        "texts.not_retrievable": "text",
        "texts.understood": "text",
        "texts.forwarding_not_store": "text",
        "citation_pattern": "list",
        "send.enabled": "switch",
        "send.per_day": "figure",
        "send.selection_min": "figure",
    }
    assert own["answer_time_s"].smallest == 1
    assert own["deadline_blockade_min"].smallest == 1
    assert own["deadline_drive_min"].smallest == 1
    assert own["deadline_ai_min"].smallest == 1
    assert own["send.selection_min"].smallest == 1
    assert own["send.per_day"].smallest == 0
    accept = registry.entries(questions.SETTINGS)
    assert {e.key for e in questions.SETTINGS} <= set(accept)


def test_the_companys_own_values_apply(tmp_path):
    """The company sets its values itself in the config, under `questions.*`."""
    config = {
        "questions": {
            "job": "Antworte kurz: {question}",
            "answer_time_s": 120,
            "texts": {"not_answerable": "Leider nicht."},
            "citation_pattern": [],
            "send": {"enabled": False},
        }
    }
    state = _round(_locations(tmp_path, config))
    assert state.value("questions.job") == "Antworte kurz: {question}"
    assert state.value("questions.answer_time_s") == 120
    assert state.value("questions.texts.not_answerable") == "Leider nicht."
    assert state.value("questions.texts.too_long") == ""
    assert state.value(CITATION) == []
    assert state.value("questions.send.enabled") is False


@pytest.mark.parametrize(
    "wrong",
    [
        {"answer_time_s": 0},
        {"deadline_blockade_min": "60"},
        {"deadline_drive_min": 0},
        {"deadline_ai_min": 0},
        {"citation_pattern": "^>"},
        {"send": {"per_day": -1}},
    ],
)
def test_wrong_value_makes_the_run_impossible(tmp_path, wrong):
    """A value of the wrong kind or outside the limit is an error of the config, as with
    every key of the core — no silent default."""
    with pytest.raises(domain.RunImpossible, match="questions."):
        _round(_locations(tmp_path, {"questions": wrong}))


def test_when_switched_off_the_keys_are_unknown(tmp_path, caplog):
    """Off means not loaded: Without `questions` in `features.addons` `questions.*` has no effect
    and comes back as an unknown key; the overall check does not check the addon."""
    locations = _locations(tmp_path, {"questions": {"citation_pattern": ["(offen"]}}, enabled=False)
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        module_directory.read(settings.start(locations.config))
    assert any("unknown key: questions " in r.getMessage() for r in caplog.records)
    findings = overall_check.check(locations.config, programs={})
    assert not any(CITATION in b.text for b in findings)


# --- Texts ------------------------------------------------------------------------------------


def test_fixed_answer_texts_verbatim():
    """The defaults stand verbatim, so that a read-out text can be assigned
    to the case; placeholders `{minutes}` and `{text}`. They are under `de` in the catalog of the
    addon, keys like the setting."""
    de = wording.CATALOG.per_language["de"]
    assert de[questions.TIMEOUT].format(minutes=3) == (
        "Ihre Frage konnte nicht beantwortet werden — sie hat länger als 3 Minuten gebraucht. "
        "Stellen Sie sie bitte enger, zum Beispiel auf einen einzelnen Vorgang begrenzt."
    )
    assert de[questions.NOT_ANSWERABLE] == "Ihre Frage konnte nicht beantwortet werden."
    assert de[questions.TOO_LONG] == (
        "Ihre Sprachnachricht war zu lang und wurde nicht ausgewertet. Bitte fassen Sie sich "
        "kürzer — eine Frage je Nachricht."
    )
    assert de[questions.NOTHING_UNDERSTOOD] == (
        "Aus Ihrer Sprachnachricht war nichts zu verstehen. Bitte sprechen Sie sie noch einmal, "
        "möglichst ohne Nebengeräusche."
    )
    assert de[questions.NOT_RETRIEVABLE] == (
        "Ihre Nachricht ließ sich nicht abrufen und wurde nicht ausgewertet. Bitte schicken Sie "
        "sie noch einmal."
    )
    assert de[questions.UNDERSTOOD].format(text="Stand Vorgang 4711?") == (
        "Verstanden: „Stand Vorgang 4711?“"
    )
    assert de[questions.FORWARDING_NOT_STORE] == (
        "Die weitergeleitete Mail selbst ist nicht abgelegt. Soll sie in die "
        "Akte, leiten Sie sie noch einmal mit „Als Anlage weiterleiten“ weiter."
    )


ENGLISH_FORWARDING_NOTE = (
    "The forwarded mail itself is not stored. To put it in the dossier, forward it again with "
    "“Forward as attachment”."
)


@pytest.mark.parametrize(
    ("language", "note"),
    [
        (
            "de",
            "Die weitergeleitete Mail selbst ist nicht abgelegt. Soll sie in die Akte, leiten "
            "Sie sie noch einmal mit „Als Anlage weiterleiten“ weiter.",
        ),
        ("en", ENGLISH_FORWARDING_NOTE),
        ("en_gb", ENGLISH_FORWARDING_NOTE),
        (
            "es",
            "El correo reenviado en sí no se guarda. Para incluirlo en el expediente, reenvíalo "
            "de nuevo con «Reenviar como datos adjuntos».",
        ),
    ],
)
def test_forwarding_note_claims_nothing_about_the_attachments(language, note):
    """The note also stands below a refused attachment: it speaks of the mail only."""
    assert wording.CATALOG.per_language[language][questions.FORWARDING_NOT_STORE] == note


TEXT_KEYS = (
    questions.TIMEOUT,
    questions.NOT_ANSWERABLE,
    questions.TOO_LONG,
    questions.NOTHING_UNDERSTOOD,
    questions.NOT_RETRIEVABLE,
    questions.UNDERSTOOD,
    questions.FORWARDING_NOT_STORE,
)


@pytest.mark.parametrize("language", ["de", "en"])
def test_empty_default_yields_the_text_of_the_language(tmp_path, language):
    """Empty default: the text of the configured language from the catalog applies, verbatim (the
    placeholders are filled by whoever uses it)."""
    state = _round(_locations(tmp_path, {"language": language}))
    texts = wording.CATALOG.per_language[language]
    for key in TEXT_KEYS:
        assert questions.setting_text(state, key) == texts[key], key


def test_english_answer_texts_with_the_same_placeholders(tmp_path):
    state = _round(_locations(tmp_path, {"language": "en"}))
    assert questions.setting_text(state, questions.NOT_ANSWERABLE) == (
        "Your question could not be answered."
    )
    assert questions.setting_text(state, questions.UNDERSTOOD).format(text="4711?") == (
        "Understood: “4711?”"
    )
    assert "{minutes}" in questions.setting_text(state, questions.TIMEOUT)


def test_empty_citation_pattern_cuts_nothing_off(tmp_path):
    """An entered `[]` stays „cut nothing off“ (no fallback to a language)."""
    state = _round(_locations(tmp_path, {"language": "en", "questions": {"citation_pattern": []}}))
    assert state.value(CITATION) == []


def test_entered_value_takes_precedence(tmp_path):
    config = {
        "language": "en",
        "questions": {"texts": {"too_long": "Kürzer bitte."}, "citation_pattern": ["^###"]},
    }
    state = _round(_locations(tmp_path, config))
    assert questions.setting_text(state, questions.TOO_LONG) == "Kürzer bitte."
    assert state.value(CITATION) == ["^###"]


@pytest.mark.parametrize("language", ["de", "en"])
def test_citation_pattern_default_cuts_german_and_english(tmp_path, language):
    """The default is independent of the language: German and English headers are recognized."""
    pattern = _round(_locations(tmp_path, {"language": language})).value(CITATION)
    for line in (
        "On Fri, 11 Dec 2026 at 10:15, Boss <boss@example.test> wrote:",
        "-----Original Message-----",
        "> How far along is 4711?",
    ):
        assert _cuts(pattern, line), line
    assert _cuts(pattern, "Am 12.12.2026 um 10:15 schrieb Chef <chef@beispiel.test>:")
    assert questions.invalid_pattern(pattern) == []


def test_citation_pattern_default_comes_from_the_language_file(tmp_path, monkeypatch):
    """The default is in `DEFAULTS` of the add-on's language file; without it the run is
    impossible (no fallback to another language)."""
    [setting] = [e for e in questions.SETTINGS if e.key == CITATION]
    assert setting.default is None
    assert setting.language_defaults == "vbkb.addons.questions.texts"
    for language, texts in (("de", texts_de), ("en", texts_en)):
        state = _round(_locations(tmp_path / language, {"language": language}))
        assert state.value(CITATION) == texts.DEFAULTS[CITATION]
    monkeypatch.setitem(texts_de.DEFAULTS, CITATION, ["^Von:"])
    assert _round(_locations(tmp_path / "x", {"language": "de"})).value(CITATION) == ["^Von:"]
    monkeypatch.delitem(texts_de.DEFAULTS, CITATION)
    with pytest.raises(domain.RunImpossible, match="questions.citation_pattern"):
        _round(_locations(tmp_path / "y", {"language": "de"}))


def test_job_has_the_placeholders_and_names_no_format():
    """The job names `{question}`, `{company}`, `{memory}`; only read, no follow-up questions.
    The form of the answer is not in it: the program appends it."""
    for placeholder in ("{question}", "{company}", "{memory}", "{language}"):
        assert wording.JOB.count(placeholder) == 1, placeholder
    assert "JSON" not in wording.JOB and '"' not in wording.JOB and "===" not in wording.JOB
    assert "No follow-up questions" in wording.JOB


def test_addon_knows_no_connector():
    """No addon knows `claude`, model names, tokens or the connector."""
    folder = Path(questions.__file__).parent
    for file in folder.glob("*.py"):
        text = file.read_text(encoding="utf-8").lower()
        for word in ("claude", "anthropic", "sonnet", "opus", "haiku", "token"):
            assert word not in text, (file.name, word)


# --- Citation pattern -------------------------------------------------------------------------


def test_citation_pattern_default_matches_the_three_headers():
    """Default: „Am … schrieb …:“ on one line, „-- Ursprüngliche …“ and
    lines with „>“. Plus the English headers „On … wrote:“ and „-----Original Message-----“. Not
    recognized: the Outlook header „Von: … Gesendet: …“ and a wrapped „Am … schrieb“."""
    pattern = texts_de.DEFAULTS[CITATION]
    for line in (
        "Am 12.12.2026 um 10:15 schrieb Chef <chef@beispiel.test>:",
        "Am Fr., 11. Dez. 2026 schrieb chef@beispiel.test:",
        "-- Ursprüngliche Nachricht --",
        "-----Ursprüngliche Nachricht-----",
        "> Wie ist der Stand bei 4711?",
        "  >> doppelt zitiert",
        "-----Original Message-----",
        "On Fri, Dec 11, 2026 at 10:15 Chef wrote:",
    ):
        assert _cuts(pattern, line), line
    for line in (
        "Wie ist der Stand bei 4711?",
        "Von: Chef Gesendet: Freitag, 11. Dezember 2026 10:15",
        "Am 12.12.2026 um 10:15 schrieb Chef",
        "Am Montag schrieb ich dir schon, dass 4711 fertig ist.",
        "Die Summe ist > 100",
    ):
        assert not _cuts(pattern, line), line


# --- Check --------------------------------------------------------------------------------------


def test_defaults_report_nothing_even_without_secrets_file(tmp_path):
    """`questions` needs no secret (the channels check their own): without a secrets file
    nothing to report, not even in the overall check."""
    locations = _locations(tmp_path)
    assert _check(locations, None) == []
    assert overall_check.check(locations.config, programs={}) == ()


def test_empty_citation_patterns_report_nothing(tmp_path):
    """`[]` means: cut nothing off — intended, no message."""
    assert _check(_locations(tmp_path, {"questions": {"citation_pattern": []}})) == []


def test_invalid_citation_pattern_is_a_fault(tmp_path):
    """An expression that cannot be compiled: one fault per expression with key, position and
    expression; the valid ones next to it report nothing."""
    config = {"questions": {"citation_pattern": ["^>", "(offen", "Am .* schrieb", "[z-a]"]}}
    findings = _check(_locations(tmp_path, config))
    assert [b.severity for b in findings] == [SEVERITY.FAULT, SEVERITY.FAULT]
    assert f"{CITATION}[1]" in findings[0].text and "(offen" in findings[0].text
    assert f"{CITATION}[3]" in findings[1].text and "[z-a]" in findings[1].text


@pytest.mark.parametrize("job", ["Output only JSON: {question}", 'Paths in "files". {question}'])
@pytest.mark.parametrize("language", ["de", "en", "en_gb", "es"])
def test_job_that_still_names_a_format_is_a_warning(tmp_path, job, language):
    """The own job of a company that still demands JSON: a warning, no fault."""
    config = {"language": language, "questions": {"job": job}}
    [finding] = _check(_locations(tmp_path, config))
    assert finding.severity is SEVERITY.WARNING
    assert questions.JOB in finding.text and "JSON" in finding.text


def test_own_job_without_a_format_reports_nothing(tmp_path):
    config = {"questions": {"job": "Answer {question} briefly, look into the files."}}
    assert _check(_locations(tmp_path, config)) == []


def test_invalid_patterns_name_position_expression_and_reason():
    """The same rule for the watcher (setup complete?): position, expression, reason."""
    [(place, expression, reason)] = questions.invalid_pattern(["^>", "(offen"])
    assert (place, expression) == (1, "(offen")
    assert reason
    assert questions.invalid_pattern(texts_de.DEFAULTS[CITATION]) == []
    assert questions.invalid_pattern([]) == []


def test_invalid_citation_pattern_via_vbkb_check(tmp_path):
    """Via the overall check: exactly the message of the addon, nothing else."""
    locations = _locations(tmp_path, {"questions": {"citation_pattern": ["(offen"]}})
    findings = overall_check.check(locations.config, programs={})
    [finding] = findings
    assert CITATION in finding.text and "(offen" in finding.text
    assert finding.severity is SEVERITY.FAULT
