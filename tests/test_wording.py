"""Tests for `render.wording`: the fixed wordings in one place.

Incidents and feedback on requests; plus: every wording has a key, placeholders are filled
completely, nothing names an operator or a password.
"""

import re
from datetime import datetime

import pytest

from tests.environment import private_addons
from vbkb import domain
from vbkb.base import catalog
from vbkb.render import wording

TRIGGER = domain.FaultTrigger
FREE_DAY_0745 = datetime(2026, 7, 3, 7, 45)


# --- Times ----------------------------------------------------------------------------------


def test_time_text_german_weekday_without_leading_zero():
    assert wording.time_text(FREE_DAY_0745) == "Freitag, 3.7., 07:45 Uhr"


@pytest.mark.parametrize(
    ("day", "name"),
    [
        (6, "Montag"),
        (7, "Dienstag"),
        (8, "Mittwoch"),
        (9, "Donnerstag"),
        (10, "Freitag"),
        (11, "Samstag"),
        (12, "Sonntag"),
    ],
)
def test_every_weekday_spelled_out(day, name):
    assert wording.time_text(datetime(2026, 7, day, 0, 5)).startswith(f"{name}, {day}.7., 00:05")


def test_period_on_same_day_without_clock_on_first_part():
    text = wording.period_text(datetime(2026, 7, 3, 2, 10), datetime(2026, 7, 3, 7, 30))
    assert text == "Freitag, 3.7., 02:10 – 07:30 Uhr"


def test_period_across_midnight_names_both_days():
    text = wording.period_text(datetime(2026, 7, 2, 23, 5), datetime(2026, 7, 3, 1, 40))
    assert text == "Donnerstag, 2.7., 23:05 – Freitag, 3.7., 01:40 Uhr"


# --- Incidents -------------------------------------------------------------------------------


def test_no_incidents_has_a_key():
    assert wording.text("incident.none") == "Keine Vorkommnisse"


def test_fault_without_text_shows_only_title_with_since():
    since = FREE_DAY_0745.replace(hour=6, minute=0)
    line = wording.incident_open(TRIGGER.LOGOUT, "", since)
    assert line == "KI abgemeldet · seit Freitag, 3.7., 06:00 Uhr"


def test_fault_with_text_names_it_in_parentheses():
    line = wording.incident_open(TRIGGER.HALTED, "Abo-Limit", FREE_DAY_0745)
    assert line == "KI angehalten (Abo-Limit) · seit Freitag, 3.7., 07:45 Uhr"


def test_start_check_title_from_the_error_lines():
    line = wording.incident_open(
        TRIGGER.PRECHECK,
        "Gedächtnis: nicht erreichbar",
        FREE_DAY_0745.replace(hour=6, minute=0),
    )
    assert line == (
        "Kommt nicht an das Gedächtnis heran (Gedächtnis: nicht erreichbar)"
        " · seit Freitag, 3.7., 06:00 Uhr"
    )


def test_scheduler_open_and_fixed():
    reason = "ZeroDivisionError: x"
    begin = datetime(2026, 7, 3, 2, 10)
    end = datetime(2026, 7, 3, 7, 30)
    assert (
        wording.incident_open(TRIGGER.QUOTA, reason, begin)
        == "Kontingentrechner gestört (ZeroDivisionError: x) · seit Freitag, 3.7., 02:10 Uhr"
    )
    assert (
        wording.incident_fix(TRIGGER.QUOTA, reason, begin, end)
        == "behoben: Kontingentrechner gestört (ZeroDivisionError: x)"
        " · Freitag, 3.7., 02:10 – 07:30 Uhr"
    )


def test_fixed_across_midnight():
    line = wording.incident_fix(
        TRIGGER.HALTED,
        "Abo-Limit",
        datetime(2026, 7, 2, 23, 5),
        datetime(2026, 7, 3, 1, 40),
    )
    assert line == (
        "behoben: KI angehalten (Abo-Limit) · Donnerstag, 2.7., 23:05 – Freitag, 3.7., 01:40 Uhr"
    )


@pytest.mark.parametrize(
    ("trigger", "title"),
    [
        (TRIGGER.LOGOUT, "KI abgemeldet"),
        (TRIGGER.HALTED, "KI angehalten"),
        (TRIGGER.AI_FROM, "KI abgeschaltet"),
        (TRIGGER.QUOTA, "Kontingentrechner gestört"),
        (TRIGGER.CONNECTOR, "KI-Anschluss meldet eine Störung"),
        (TRIGGER.ROUND, "Runde des Dauerbetriebs gescheitert"),
    ],
)
def test_title_per_occasion_as_in_the_docs(trigger, title):
    assert wording.fault_title(trigger, "") == title


def test_reason_over_200_chars_is_shortened():
    long = "x" * 201
    shortened = wording.shortened(long)
    assert len(shortened) == 200
    assert shortened.endswith("…")
    assert shortened[:-1] == "x" * 199


def test_reason_of_exactly_200_chars_stays():
    assert wording.shortened("y" * 200) == "y" * 200


def test_incident_shortens_the_reason():
    line = wording.incident_open(TRIGGER.ROUND, "z" * 500, FREE_DAY_0745)
    assert "z" * 199 + "…)" in line
    assert "z" * 200 not in line


def test_every_occasion_has_a_title_without_error():
    for trigger in TRIGGER:
        assert wording.fault_title(trigger, "") != ""
        assert wording.incident_open(trigger, "", FREE_DAY_0745).endswith("Uhr")


WARNING = "Verdacht auf Verschlüsselung (Ransomware): 250 Dateien nicht lesbar"


def test_suspicion_appears_in_the_incident_exactly_once():
    open_ = wording.incident_open(TRIGGER.ENCRYPTION, WARNING, FREE_DAY_0745)
    assert open_ == f"{WARNING} · seit Freitag, 3.7., 07:45 Uhr"
    assert open_.count("Verdacht auf Verschlüsselung") == 1
    fix = wording.incident_fix(
        TRIGGER.ENCRYPTION, WARNING, FREE_DAY_0745, datetime(2026, 7, 3, 9, 0)
    )
    assert fix == f"behoben: {WARNING} · Freitag, 3.7., 07:45 – 09:00 Uhr"


def test_daemon_outage_title_and_lines():
    """Outage of an addon daemon: title "Dienst eines Pakets läuft nicht"; one line per daemon
    with addon and name; the reason comes after the title."""
    assert wording.fault_title(TRIGGER.DAEMON, "") == "Dienst eines Pakets läuft nicht"
    crashed = wording.text("daemon.crashed", addon="example", daemon="example")
    assert crashed == "Paket example: Dienst example abgestürzt"
    stuck = wording.text(
        "daemon.stuck", addon="example", daemon="second", time=wording.time_text(FREE_DAY_0745)
    )
    assert stuck == "Paket example: Dienst second hängt seit Freitag, 3.7., 07:45 Uhr"
    line = wording.incident_open(TRIGGER.DAEMON, f"{crashed}\n{stuck}", FREE_DAY_0745)
    assert line.startswith(f"Dienst eines Pakets läuft nicht ({crashed}; {stuck})")


def test_suspicion_without_text_has_a_title():
    assert wording.fault_title(TRIGGER.ENCRYPTION, "") == (
        "Verdacht auf Verschlüsselung (Ransomware)"
    )


# --- Cases, by-products, ledger ------------------------------------------------------------


def test_case_open_and_fixed():
    since = datetime(2026, 7, 3, 6, 30)
    open_ = wording.case_open("28-7041 Halle", "ValueError: broken", since)
    assert open_ == (
        "28-7041 Halle: nicht eingelesen, zweimal gescheitert (ValueError: broken) "
        "· seit Freitag, 3.7., 06:30 Uhr"
    )
    fix = wording.case_fix(
        "28-7041 Halle", "ValueError: broken", since, datetime(2026, 7, 3, 11, 20)
    )
    assert fix == (
        "behoben: 28-7041 Halle: nicht eingelesen, zweimal gescheitert (ValueError: broken) "
        "· Freitag, 3.7., 06:30 – 11:20 Uhr"
    )


def test_case_without_reason_and_long_reason():
    since = FREE_DAY_0745
    assert "(ohne Angabe)" in wording.case_open("A", None, since)
    long = wording.case_open("A", "q" * 201, since)
    assert "q" * 199 + "…)" in long


def test_by_product_with_time_of_day_without_since():
    line = wording.by_product("Übersicht", "Laufwerk weg", FREE_DAY_0745)
    assert line == "Übersicht nicht geschrieben (Laufwerk weg) · Freitag, 3.7., 07:45 Uhr"
    assert "since" not in line
    assert "q" * 199 + "…)" in wording.by_product("X", "q" * 300, FREE_DAY_0745)


def test_heartbeat_as_by_product():
    """If the heartbeat fails, the next state names it."""
    what = wording.text("heartbeat.overview")
    assert wording.by_product(what, "Laufwerk voll", FREE_DAY_0745).startswith(
        "Lebenszeichen der Übersicht nicht geschrieben (Laufwerk voll)"
    )
    assert wording.text("heartbeat.inbox") == "Lebenszeichen im Briefkasten"


def test_ledger_cannot_be_read():
    assert wording.ledger_not_readable("broken") == (
        "Logbuch nicht lesbar (broken) — Vorkommnisse unvollständig"
    )


# --- Affected places of the start check -------------------------------------------------------


def test_affected_names_each_place_once():
    lines = [
        "Gedächtnis: nicht erreichbar (X:\\g) — weg",
        "Laufwerk Projekt: nicht erreichbar (P:\\) — weg",
        "Laufwerk Projekt: nicht erreichbar (P:\\) — weg",
    ]
    assert wording.affected(lines) == "das Gedächtnis und das Laufwerk Projekt"


def test_affected_three_places_with_comma_and_and():
    lines = ["Gedächtnis: a", "Log-Ordner: b", "Laufwerk Allgemein: c"]
    assert wording.affected(lines) == (
        "das Gedächtnis, das Logbuch im Arbeitsordner und das Laufwerk Allgemein"
    )


def test_affected_recognizes_the_places_of_the_chosen_language():
    """The lines of the start check are in the chosen language; `affected` recognizes the place
    names of that language, not those of the other (no fallback)."""
    wording.use("en")
    lines = ["Company memory: a", "Work folder: b", "Log folder: c"]
    assert wording.affected(lines) == "the company memory and the ledger in the work folder"
    assert wording.affected(["Gedächtnis: a"]) == "the Gedächtnis"
    assert wording.affected(["Arbeitsordner: a"]) == "the Arbeitsordner"


# --- Heartbeat of the start page (4.1) ---------------------------------------------------------


def test_start_page_heartbeat():
    assert wording.text("state.last", time="Freitag, 3.7., 07:45 Uhr") == (
        "Letzter Stand Freitag, 3.7., 07:45 Uhr"
    )
    assert wording.text("state.quiet", time="Freitag, 3.7., 07:45 Uhr") == (
        "Der Scan-Rechner meldet sich seit Freitag, 3.7., 07:45 Uhr nicht mehr."
    )
    assert wording.text("state.missing") == "Kein Lebenszeichen des Scan-Rechners gefunden"
    assert wording.text("incident.without_state") == "Ohne Lebenszeichen keine Angaben"


# --- Feedback on requests ----------------------------------------------------------------------


def test_unknown_case_and_error_with_technical_detail():
    assert wording.text("deep_scan.title_not_possible", number="9999") == (
        "Tiefenscan 9999 nicht möglich"
    )
    assert wording.text("request.gives_it_not", number="9999") == (
        "Den Vorgang 9999 gibt es nicht."
    )
    error = wording.text("request.error", technology="PDF kaputt")
    assert "Bitte den Administrator informieren." in error
    assert error.endswith("(Technisch: PDF kaputt)")


def test_several_folders_names_all_by_name():
    assert wording.text("request.title_several_folder") == "Mehrere Ordner"
    text = wording.text("request.several_folder", number="1370", folder="1370 A, 1370 B, 1370 C")
    assert text == "Zu 1370 gibt es mehrere Ordner: 1370 A, 1370 B, 1370 C — bitte genauer angeben."


def test_logged_out_with_and_without_account():
    guide = wording.text("dossier.logout")
    assert "Wie melde ich den Scan-Rechner neu an?" in guide
    confirmation = wording.text("dossier.logout_confirmation", account="ki@firma.test")
    assert confirmation == "Die Bestätigung kommt an ki@firma.test."


def test_not_possible_with_and_without_reason():
    with_ = wording.text("dossier.twice_failed", cause="die KI hat zu lange gebraucht")
    assert with_.startswith("Die KI hat die Akte zweimal nicht geschafft — die KI hat zu lange")
    assert "Bitte den Administrator informieren, er sieht am Scan-Rechner nach." in with_
    without = wording.text("dossier.not_possible_without_reason")
    assert " — ." not in without
    assert "{" not in without


def test_shutdown_refers_to_the_administrator_on_site():
    assert "Bitte den Administrator vor Ort fragen." in wording.text("deep_scan.disabled")
    assert "Bitte den Administrator vor Ort fragen." in wording.text("dossier.disabled")
    assert "Bitte den Administrator informieren." in wording.text("dossier.ai_disabled")


# --- Suspicion ------------------------------------------------------------------------------


def test_suspicion_of_encryption():
    assert wording.text("suspicion.warning", share="3,5", last=1000, count=35) == (
        "Verdacht auf Verschlüsselung (Ransomware): 3,5 % der letzten 1000 gelesenen Dateien "
        "nicht lesbar (35)"
    )


def test_result_of_sweep_and_poll():
    """Output of a run on the scan computer."""
    assert wording.text(
        "run.finished", what=wording.text("run.sweep"), was_read=3, failed=1, overlooked=0
    ) == ("Sweep fertig: 3 gelesen, 1 gescheitert, 0 übergangen.")
    assert wording.text("run.poll") == "Poll"
    assert wording.text("run.twice_failed") == "an diesem Stand zweimal gescheitert"
    assert wording.text("run.not_assigned", reason="X") == "nicht zugeordnet (X)"
    assert wording.text("run.read_error", reason="Y") == "Lesefehler an Y"
    assert wording.text("run.failed", reason="Z") == "Lauf gescheitert: Z"
    assert wording.text("run.skipped", reason="Belegt") == "Belegt — übersprungen."


def test_night_reconcile_header_lines_from_check_and_failure():
    """Head of the reconcile report: each message of `vbkb check` with this addendum, and a check
    that fails on a dossier, with IDs, type, name and reason."""
    assert wording.text("reconcile.report.check", text="Seitenform kaputt") == (
        "Seitenform kaputt (vbkb check)"
    )
    assert wording.text(
        "reconcile.report.failed",
        identifiers="NL-09",
        type="Projekt",
        name="4711 Halle",
        reason="locked",
    ) == ("Prüfung NL-09 an Projekt 4711 Halle fehlgeschlagen (locked)")
    assert wording.text(
        "reconcile.report.dossier_folder", folder="G:/Projekt", reason="rel_path"
    ) == ("Akten-Ordner nicht lesbar: G:/Projekt (rel_path)")
    assert wording.text("reconcile.report.manifests", reason="locked") == (
        "Karten der Einheiten nicht lesbar (locked)"
    )
    assert wording.text("reconcile.report.overall_check", reason="ValueError: x") == (
        "Prüfung nicht möglich (ValueError: x)"
    )


def test_special_cases_of_a_dossier_request():
    """Fault sheet 5.2: the technical part for a free folder without dossier and silent failure."""
    assert wording.text("request.none_dossier", folder="Geräte") == (
        "Zum Ordner Geräte gibt es keine Akte, nur den Volltext seiner Dokumente"
    )
    assert wording.text("request.not_ingest", folder="1001 Halle") == (
        "1001 Halle konnte nicht eingelesen werden (Laufwerk oder Dateien gerade nicht lesbar)"
    )


# --- General rules ---------------------------------------------------------------------------


def test_all_keys_are_dotted_and_lowercase():
    for key in wording.de.TEXTS:
        assert re.fullmatch(r"[a-z_]+(\.[a-z0-9_]+)+", key), key


def test_no_text_names_operator_or_supervisor():
    for key, template in wording.de.TEXTS.items():
        for forbidden in ("Betreuer", "Betreiber", "VectorBrain"):
            assert forbidden not in template, key


def test_no_text_belongs_to_mail_ai_round_or_another_addon():
    own = tuple(f"{name}." for name in private_addons.ADDONS)
    for key in wording.de.TEXTS:
        assert not key.startswith(("mail.", "quota.", "ai_round.", *own))


def test_ai_waits_with_and_without_time_of_day():
    """Decline by the AI connector: "wartet" with its reason, optionally until when."""
    assert wording.ai_wait("full", FREE_DAY_0745) == ("wartet bis Freitag, 3.7., 07:45 Uhr (full)")
    assert wording.ai_wait("full", None) == "wartet (full)"
    assert wording.ai_wait(None, None) == "wartet (ohne Angabe)"
    assert wording.ai_wait("x" * 300, None) == f"wartet ({'x' * 199}…)"


def test_circuit_breakers_name_the_dossiers():
    """Fault texts of the circuit breakers: names of the dossiers, never their
    dossier ID."""
    assert wording.text(
        "circuit_breaker.halted", dossier="3301 Muster", reason="keine Antwort"
    ) == ("3301 Muster: keine Antwort")
    assert wording.text("circuit_breaker.ai_from", dossiers="3301 A, 3302 B, 3303 C") == (
        "drei Akten hintereinander gescheitert: 3301 A, 3302 B, 3303 C"
    )
    assert wording.text("ai.quota_faulty", error="ZeroDivisionError: x") == (
        "Kontingentrechner gestört (ZeroDivisionError: x)"
    )


def test_box_from_the_notes_of_the_key_facts():
    """Lines of the box "Aus den Notizen übernommen": matter and source."""
    source = wording.text("key_facts.source_change", who="Müller", time="01.12.2026 14:30")
    assert source == "Müller, 01.12.2026 14:30"
    line = wording.text("key_facts.adopt", thing="Zustellung 24.07.2026", source=source)
    assert line == "Zustellung 24.07.2026 — Müller, 01.12.2026 14:30"
    assert wording.text("key_facts.widerrufen", thing="Zustellung", source="Notiz") == (
        "Widerrufen: Zustellung — Notiz"
    )
    assert wording.text("key_facts.source_day_note", date="03.12.2026") == ("Notiz vom 03.12.2026")
    assert wording.text("key_facts.source_note") == "Notiz"


def test_parties_and_calibration():
    """Title and headings of the parties page; reasons for the calibration."""
    assert wording.text("parties.title", case="4711 Halle") == "Beteiligte — 4711 Halle"
    assert wording.text("parties.contradictions") == "Widersprüche"
    assert wording.text("parties.without_role") == "Ohne Rolle"
    assert wording.text("calibration.too_short", minimum=3) == "zu kurz (unter 3 Zeichen)"
    assert wording.text("calibration.trigger", case="4711_Halle") == (
        "Kalibrierung am Vorgang 4711_Halle"
    )
    assert "keine Karte" in wording.text("calibration.without_manifest")
    for key in ("unknown_list", "none_term_list", "none_list", "none_text"):
        assert wording.text(f"calibration.{key}")
    assert wording.text("calibration.empty") == "leer"
    assert wording.text("calibration.duplicate") == "steht schon in der Liste"


def test_time_of_day_today_without_day_otherwise_with_short_weekday():
    """ "bis 10:00" today, "bis Do 10:00" on another day."""
    now = datetime(2026, 7, 6, 8, 0)  # Monday
    assert wording.time_of_day(datetime(2026, 7, 6, 10, 0), now) == "10:00"
    assert wording.time_of_day(datetime(2026, 7, 9, 10, 0), now) == "Do 10:00"
    assert wording.time_of_day(datetime(2026, 7, 5, 23, 5), now) == "So 23:05"


def test_dossier_waits_for_the_quota():
    """Title with and without time of day, text without further action."""
    assert wording.text("dossier.title_quota", number="4779") == (
        "Akte 4779 · wartet auf KI-Kontingent"
    )
    assert wording.text("dossier.title_quota_until", number="4779", time="Do 10:00") == (
        "Akte 4779 · wartet auf KI-Kontingent bis Do 10:00"
    )
    assert wording.text("dossier.quota") == "Geht dann von selbst weiter. Sie müssen nichts tun."
    assert wording.text("dossier.line_of_dossier", line="Nicht möglich: …") == (
        "In der Akte steht: Nicht möglich: …"
    )


@pytest.mark.parametrize(
    ("key", "word"),
    [
        ("ai.category.request", "Anforderung"),
        ("ai.category.maintenance", "Pflege"),
        ("ai.category.legacy", "Erstbefüllung und Altbestand"),
        ("ai.step.key_facts", "Grundangaben"),
        ("ai.step.initial_fill", "Erstbefüllung"),
        ("ai.step.documents", "Stichwörter und Angaben"),
    ],
)
def test_classes_and_steps_in_plain_german(key, word):
    """ "Grundangaben", not "angaben"."""
    assert wording.text(key) == word


def test_every_ai_step_and_class_has_a_wording():
    for step in domain.AiStep:
        assert wording.text(f"ai.step.{step.value}")
    for category in domain.AiCategory:
        assert wording.text(f"ai.category.{category.value}")


def test_core_part_of_the_ai_page():
    """ "Der Altbestand ruht" instead of "Phase …"."""
    assert wording.text("web.ai.running_none") == "Gerade läuft keine KI-Sitzung."
    assert wording.text("web.ai.parties", count=2) == "2 Beteiligte nachzuholen"
    assert wording.text("web.ai.legacy_rests").startswith("Der Altbestand ruht")
    assert "Phase" not in wording.text("web.ai.legacy_rests")
    assert wording.text("web.ai.wait_until", time="12:00", reason="Anbieter lehnt ab") == (
        "wartet bis 12:00: Anbieter lehnt ab"
    )
    assert wording.text("web.ai.size", kb=100) == "100 KB"
    assert wording.text("ai.forecast_days", days=14) == "fertig in etwa 14 Tagen"


def test_unknown_key_is_an_error():
    with pytest.raises(KeyError):
        wording.text("gives.it.not")


def test_missing_placeholder_is_an_error():
    with pytest.raises(KeyError):
        wording.text("suspicion.warning")


# --- Fault report: titles and mails ----------------------------------------------------------

MAIL_TYPE = domain.MailType
MONDAY_0100 = datetime(2026, 11, 30, 1, 0)
HEADER = "[Wissensdatenbank Muster GmbH] Scan-Rechner: "


def test_fault_title_mail_not_sent():
    """Fault sheet 4.2: "Störmeldung: Mail nicht verschickt (<error>) · seit …"."""
    assert wording.fault_title(TRIGGER.MAIL, "") == "Störmeldung: Mail nicht verschickt"
    line = wording.incident_open(TRIGGER.MAIL, "Server weg", FREE_DAY_0745)
    assert line == (
        "Störmeldung: Mail nicht verschickt (Server weg) · seit Freitag, 3.7., 07:45 Uhr"
    )


def test_date_time_for_mails():
    assert wording.date_time(MONDAY_0100) == "30.11.2026 01:00"


@pytest.mark.parametrize(
    ("mail_type", "subject"),
    [
        (None, "KI abgemeldet"),
        (MAIL_TYPE.NEW, "KI abgemeldet"),
        (MAIL_TYPE.REMINDER, "Erinnerung: KI abgemeldet"),
        (MAIL_TYPE.ALL_CLEAR, "behoben: KI abgemeldet"),
    ],
)
def test_subject_with_company_and_prefix(mail_type, subject):
    title = wording.mail_title(TRIGGER.LOGOUT, "Anmeldung abgelehnt")
    assert wording.mail_subject("Muster GmbH", title, mail_type) == HEADER + subject


def test_subject_without_company():
    title = wording.mail_title(TRIGGER.QUOTA, "")
    expected = "[Wissensdatenbank] Scan-Rechner: Kontingentrechner gestört"
    assert wording.mail_subject("", title) == expected


def test_start_check_title_in_subject_lowercase_with_all_places():
    lines = "Laufwerk Angebot: nicht erreichbar (X:/a)\nLaufwerk Allgemein: (X:/b)"
    assert wording.mail_title(TRIGGER.PRECHECK, lines) == (
        "kommt nicht an das Laufwerk Angebot und das Laufwerk Allgemein heran"
    )


def test_start_check_mail_names_since_lines_and_retry():
    lines = "Laufwerk Angebot: nicht erreichbar (X:/angebote) — weg"
    text = wording.mail_text(TRIGGER.PRECHECK, lines, MONDAY_0100, mail_type=MAIL_TYPE.NEW)
    assert "seit 30.11.2026 01:00" in text
    assert "Laufwerk Angebot: nicht erreichbar (X:/angebote)" in text
    assert "alle paar Minuten neu" in text
    assert text.rstrip().endswith(wording.text("alert.fuss"))


def test_reminder_says_the_fault_persists():
    reminder = MAIL_TYPE.REMINDER
    text = wording.mail_text(TRIGGER.LOGOUT, "reject", MONDAY_0100, mail_type=reminder)
    assert text.startswith(wording.text("alert.reminder"))
    assert "seit 30.11.2026 01:00" in text and "(reject)" in text


def test_mail_appends_the_connector_display():
    text = wording.mail_text(
        TRIGGER.LOGOUT, "reject", MONDAY_0100, mail_type=MAIL_TYPE.NEW, display="Neu anmelden: …"
    )
    assert "Stand des KI-Anschlusses:\nNeu anmelden: …" in text


def test_all_clear_names_the_period_and_for_the_scheduler_the_fixed_sentence():
    end = datetime(2026, 11, 30, 3, 0)
    text = wording.mail_text(
        TRIGGER.QUOTA, "x", MONDAY_0100, mail_type=MAIL_TYPE.ALL_CLEAR, end=end
    )
    assert "Vorbei: Kontingentrechner gestört (Montag, 30.11., 01:00 – 03:00 Uhr)." in text
    assert "rechnet wieder; die KI arbeitet wieder von selbst." in text


def test_every_occasion_has_a_mail_text():
    for trigger in TRIGGER:
        for mail_type in MAIL_TYPE:
            assert wording.mail_text(trigger, "Grund", MONDAY_0100, mail_type=mail_type)


def test_test_mail_names_every_occasion_with_deadline():
    text = wording.test_mail_text(
        False,
        [
            (TRIGGER.PRECHECK, "min", 60),
            (TRIGGER.HALTED, "h", 72),
            (TRIGGER.QUOTA, "immediately", None),
            (TRIGGER.AI_FROM, "disabled", None),
        ],
    )
    assert "- kommt nicht an das Gedächtnis, das Logbuch oder ein Laufwerk: nach 60 " in text
    assert "- KI angehalten: nach 72 Stunden am Stück" in text
    assert "- Kontingentrechner gestört: sofort" in text
    assert "- KI abgeschaltet: abgeschaltet" in text
    assert wording.text("alert.test.is_from") in text


def test_wording_with_placeholders_fills_under_spanish():
    """Under `es` a wording with placeholders is filled, the date as day/month/year."""
    catalog.use("es")
    assert wording.text("state.last", time="3/3") == "Última actualización 3/3"
    assert wording.time_text(FREE_DAY_0745).startswith("viernes, 03/07/2026")
    assert catalog.language_name() == "Spanish"
    with pytest.raises(KeyError):
        wording.text("state.last")
