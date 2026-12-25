"""Tests for `tasks.alert`: one grace period per fault, reminder, all-clear, "Mail nicht
verschickt" as a fault of its own, the check of the AI connector and the test mail.

Also: a fault of the connector even without mail, and no state outside the ledger. The faults stand
in the system log as in operation (via `faults`), mail is sent to the SMTP stand-in, the clock is
set.
"""

import dataclasses
import logging
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from tests.environment.smtp_replace import SmtpReplace
from vbkb import domain
from vbkb.base import clock
from vbkb.config import registry, settings
from vbkb.render import wording
from vbkb.rules import fault_state
from vbkb.storage import ledger, mail_dispatch
from vbkb.tasks import alert, faults

MONDAY_10 = datetime(2026, 11, 23, 10, 0)
TRIGGER = domain.FaultTrigger
EVENT = domain.Event
SEVERITY = domain.Severity
RECIPIENT = ["admin@example.org", "vertretung@example.org"]
PASSWORD = "Kenn-W0rt!"
HEADER = "[Wissensdatenbank Muster GmbH] Scan-Rechner: "
AI_TRIGGERS = {TRIGGER.LOGOUT, TRIGGER.HALTED, TRIGGER.AI_FROM, TRIGGER.QUOTA}


@dataclasses.dataclass
class World:
    location: test_locations.Locations
    fake_clock: FakeClock
    replace: SmtpReplace

    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.location.config))

    def book(self) -> ledger.Ledger:
        return ledger.open_ledger(self.location.log_folder)

    def alert(self, **change) -> None:
        self.location.config_change({"features": {"alert": change}})

    def notify(self, trigger: domain.FaultTrigger, text: str = "Grund") -> None:
        if trigger in AI_TRIGGERS:
            faults.ai_notify(self.book(), process=domain.Process.AI, trigger=trigger, text=text)
        else:
            faults.notify(self.book(), process=domain.Process.SERVICE, trigger=trigger, text=text)

    def past(self, trigger: domain.FaultTrigger) -> None:
        if trigger in AI_TRIGGERS:
            faults.ai_close(self.book(), process=domain.Process.HAND, trigger=trigger)
        else:
            faults.close(self.book(), process=domain.Process.SERVICE, trigger=trigger)

    def running(self, connector: domain.AiConnector | None = None) -> list[ledger.MailLine]:
        return alert.run_round(self.round(), connector=connector)

    def to(self, connector: domain.AiConnector | None = None, **duration) -> list[str]:
        """Sets the clock ahead, lets the alert run and returns the new subjects."""
        beforehand = len(self.replace.mails)
        self.fake_clock.before_places(timedelta(**duration))
        self.running(connector)
        return self.replace.subjects()[beforehand:]

    def open(self) -> dict:
        return fault_state.open_ones(ledger.fault_event(self.book()))


@pytest.fixture
def fake_clock(monkeypatch) -> FakeClock:
    posed = FakeClock(MONDAY_10)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def world(tmp_path, fake_clock, monkeypatch):
    secret = tmp_path / "secret" / "geheimnisse.txt"
    secret.parent.mkdir()
    secret.write_text(f"STOERMELDUNG_SMTP_PASS={PASSWORD}\n", encoding="utf-8")
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={
            "company": {"name": "Muster GmbH"},
            "machine": {"secrets_file": str(secret)},
            "features": {
                "alert": {
                    "enabled": True,
                    "recipient": RECIPIENT,
                    "smtp": {"host": "mail.example.org", "user": "scan@example.org"},
                }
            },
        },
        example=False,
    )
    yield World(location=location, fake_clock=fake_clock, replace=SmtpReplace().insert(monkeypatch))
    ledger.close(ledger.open_ledger(location.log_folder))


def _connector(*findings: tuple[str, domain.Severity]) -> domain.AiConnector:
    def check(settings_):
        return [domain.CheckFinding(text=text, severity=severity) for text, severity in findings]

    return dataclasses.replace(connector_example.CONNECTOR, check=check)


def _mails(world: World) -> list[tuple[str, str, bool]]:
    return [(m.trigger.value, m.mail_type.value, m.send) for m in ledger.mails(world.book())]


# --- Mail on or off ------------------------------------------------------------------------


@pytest.mark.parametrize("disabled", [{"enabled": False}, {"recipient": []}])
def test_off_or_without_recipients_nothing(world, disabled):
    """If the mail is off (default) or there are no recipients, no mail goes out; the fault
    stays open in the system log; once the mail is switched on, the still open fault is
    mailed."""
    world.alert(**disabled)
    world.notify(TRIGGER.LOGOUT)
    assert world.running() == []
    assert world.to(hours=30) == []
    assert TRIGGER.LOGOUT in world.open()
    assert world.replace.connections == [] and _mails(world) == []
    world.alert(enabled=True, recipient=RECIPIENT)
    assert world.to(minutes=5) == [HEADER + "KI abgemeldet"]


def test_default_is_off(world):
    world.location.config_write(test_locations.reason_config(world.location))
    world.notify(TRIGGER.LOGOUT)
    assert world.running() == [] and world.replace.connections == []


# --- Grace period per fault, reminder, all-clear -------------------------------------------


def test_logged_out_at_once_to_all_then_reminder_after_interval(world):
    """ "KI abgemeldet" goes at once to both recipients; the instructions for logging in
    again come with the connector (its display), the core names none. After five minutes and
    after three days nothing, after seven days "Erinnerung: KI abgemeldet"."""
    world.alert(retry_h=168)
    world.notify(TRIGGER.LOGOUT, "Anmeldung abgelehnt")
    sent = world.running(connector_example.CONNECTOR)
    assert [(z.mail_type, z.send) for z in sent] == [(domain.MailType.NEW, True)]
    (mail,) = world.replace.mails
    assert mail.subject == HEADER + "KI abgemeldet"
    assert mail.recipient == tuple(RECIPIENT)
    assert "(Anmeldung abgelehnt)" in mail.text
    assert connector_example.DISPLAY in mail.text
    assert "features.alert" in mail.text
    assert world.to(minutes=5) == []
    assert world.to(days=3) == []
    assert world.to(days=4) == [HEADER + "Erinnerung: KI abgemeldet"]


def test_without_repeat_only_one_mail(world):
    """Repeat 0 hours — open for 30 days, one mail."""
    world.alert(retry_h=0)
    world.notify(TRIGGER.QUOTA, "ZeroDivisionError: division by zero")
    world.running()
    for _ in range(30):
        world.to(days=1)
    assert len(world.replace.mails) == 1


def test_halted_mail_only_after_72_h(world):
    """ "KI angehalten" only after 72 hours, with reason and "seit"; then the all-clear."""
    world.notify(TRIGGER.HALTED, "Guthaben aufgebraucht")
    assert world.running() == []
    assert world.to(hours=71, minutes=59) == []
    assert world.to(minutes=1) == [HEADER + "KI angehalten"]
    text = world.replace.mails[-1].text
    assert "Guthaben aufgebraucht" in text and "seit 23.11.2026 10:00" in text
    world.past(TRIGGER.HALTED)
    assert world.to(minutes=5) == [HEADER + "behoben: KI angehalten"]


def test_halted_with_grace_period_zero_never(world):
    world.alert(halted_starting_at_h=0)
    world.notify(TRIGGER.HALTED, "keine Antwort")
    assert world.to(days=10) == []


def test_ai_off_mail_at_once(world):
    """ "KI abgeschaltet" at once with the command line for switching on again, the reason
    and "Seit …"; without reminder (switched off here) no second mail after three days;
    after switching on by hand "behoben: KI abgeschaltet"."""
    world.alert(retry_h=0)
    world.notify(TRIGGER.AI_FROM, "drei Akten hintereinander gescheitert: A1, A2, A3")
    assert world.to(seconds=0) == [HEADER + "KI abgeschaltet"]
    text = world.replace.mails[0].text
    assert (
        "KI abgeschaltet: drei Akten hintereinander gescheitert — bitte prüfen, danach "
        "`vbkb ai-run --ai-reenable`" in text
    )
    assert "A1, A2, A3" in text and "Seit 23.11.2026 10:00" in text
    assert world.to(days=3) == []
    world.past(TRIGGER.AI_FROM)
    assert world.to(minutes=5) == [HEADER + "behoben: KI abgeschaltet"]


@pytest.mark.parametrize(
    ("switch", "trigger"),
    [("ai_from", TRIGGER.AI_FROM), ("quota", TRIGGER.QUOTA)],
)
def test_switch_of_one_trigger(world, switch, trigger):
    world.alert(**{switch: False})
    world.notify(trigger)
    assert world.to(days=2) == []


def test_logout_is_always_reported(world):
    """ "KI abgemeldet" has no switch of its own: with the others off it still goes out at once."""
    assert "features.alert.logout" not in registry.ENTRIES
    world.alert(ai_from=False, quota=False)
    world.notify(TRIGGER.LOGOUT)
    assert world.to(seconds=0) == [HEADER + "KI abgemeldet"]


def test_quota_mail_at_once_and_all_clear(world):
    """ "Quota calculator faulty" at once with the fixed sentence; the all-clear says that it is
    calculating again; the test mail names the trigger."""
    world.notify(TRIGGER.QUOTA, "ZeroDivisionError: division by zero")
    assert world.to(seconds=0) == [HEADER + "Kontingentrechner gestört"]
    text = world.replace.mails[0].text
    assert "Der Kontingentrechner scheitert seit 23.11.2026 10:00 (ZeroDivisionError" in text
    assert "Die KI schreibt keine Akten von selbst" in text
    assert "Anforderungen der Mitarbeiter, Einlesen und Tiefenscan laufen weiter" in text
    assert "Bitte am Scan-Rechner nachsehen lassen." in text
    world.past(TRIGGER.QUOTA)
    assert world.to(minutes=5) == [HEADER + "behoben: Kontingentrechner gestört"]
    assert "rechnet wieder; die KI arbeitet wieder von selbst." in world.replace.mails[-1].text
    alert.test_mail(world.round())
    assert "- Kontingentrechner gestört: sofort" in world.replace.mails[-1].text


def test_all_clear_when_over_and_new_fault_new_mail(world):
    """Once the fault is over, "behoben: …" comes, only once; the same fault arising anew later
    gives a mail again, without "Erinnerung"."""
    world.notify(TRIGGER.LOGOUT)
    world.running()
    world.past(TRIGGER.LOGOUT)
    assert world.to(minutes=5) == [HEADER + "behoben: KI abgemeldet"]
    assert world.to(minutes=5) == []
    world.notify(TRIGGER.LOGOUT)
    assert world.to(hours=1) == [HEADER + "KI abgemeldet"]


def test_all_clear_can_be_switched_off(world):
    world.alert(all_clear=False)
    world.notify(TRIGGER.LOGOUT)
    world.running()
    world.past(TRIGGER.LOGOUT)
    assert world.to(minutes=5) == []


def test_without_mail_no_all_clear(world):
    """Fault sheet 9: A restart of the file store is over before the grace period — no mail, so no
    all-clear either."""
    world.notify(TRIGGER.PRECHECK, "Laufwerk Projekt: nicht erreichbar (X:/p) — weg")
    assert world.to(minutes=10) == []
    world.past(TRIGGER.PRECHECK)
    assert world.to(minutes=5) == [] and world.to(hours=2) == []


def test_ai_triggers_state_from_system_log(world):
    """Checked at 0 h, 23 h and 24 h — "KI abgemeldet" once, nothing after 23 h,
    after 24 h "Erinnerung: KI abgemeldet"; in the system log "erkannt" once, in the ledger two
    mails sent."""
    world.notify(TRIGGER.LOGOUT)
    assert world.to(seconds=0) == [HEADER + "KI abgemeldet"]
    assert world.to(hours=23) == []
    assert world.to(hours=1) == [HEADER + "Erinnerung: KI abgemeldet"]
    steps = [e.event for e in ledger.events(world.book(), trigger=TRIGGER.LOGOUT)]
    assert steps == [EVENT.FAULT_DETECT]
    assert _mails(world) == [("logout", "new", True), ("logout", "reminder", True)]


def test_grace_period_counts_from_detection_and_text_changes(world):
    """Fault sheet 2.1: counted from detection; a changed text stays the same fault, the mail names
    the new one."""
    world.notify(TRIGGER.PRECHECK, "Laufwerk Angebot: nicht erreichbar (X:/a) — weg")
    world.fake_clock.before_places(timedelta(minutes=30))
    world.notify(
        TRIGGER.PRECHECK,
        "Laufwerk Angebot: nicht erreichbar (X:/a) — weg\n"
        "Laufwerk Allgemein: nicht erreichbar (X:/b) — weg",
    )
    assert world.to(minutes=29) == []
    assert world.to(minutes=1) == [
        HEADER + "kommt nicht an das Laufwerk Angebot und das Laufwerk Allgemein heran"
    ]
    assert "seit 23.11.2026 10:00" in world.replace.mails[0].text


# --- Dispatch fails ("Mail nicht verschickt") ----------------------------------------------


def test_dispatch_fails_new_attempt_only_after_pause(world, caplog):
    """If the mail server is gone, nothing aborts, the log says "nicht verschickt"; after 30
    minutes no new attempt, after 60 minutes the mail goes through, without "Erinnerung"."""
    world.replace.fault = ConnectionRefusedError("Server weg")
    world.notify(TRIGGER.LOGOUT)
    with caplog.at_level(logging.ERROR):
        sent = world.running()
    assert [(z.send, z.error) for z in sent] == [(False, "Server weg")]
    assert "not sent" in caplog.text and "Server weg" in caplog.text
    world.replace.fault = None
    assert world.to(minutes=30) == [] and world.replace.connections == []
    assert world.to(minutes=30) == [HEADER + "KI abgemeldet"]
    assert _mails(world) == [("logout", "new", False), ("logout", "new", True)]


def test_mail_not_sent_is_own_fault_without_loop(world):
    """ "Mail nicht verschickt" opens on failure and is over with the next mail sent; it is never
    mailed itself."""
    world.replace.fault = ConnectionRefusedError("Server weg")
    world.notify(TRIGGER.LOGOUT)
    world.running()
    assert world.open()[TRIGGER.MAIL].text == "Server weg"
    for _ in range(3):
        world.to(hours=1)
    world.replace.fault = None
    assert world.to(hours=1) == [HEADER + "KI abgemeldet"]
    assert TRIGGER.MAIL not in world.open()
    assert world.to(days=2) == [HEADER + "Erinnerung: KI abgemeldet"]
    assert not any("Mail nicht verschickt" in subject for subject in world.replace.subjects())
    assert {m.trigger for m in ledger.mails(world.book())} == {TRIGGER.LOGOUT}


def test_round_ends_after_a_failure(world):
    """If several mails are due and the first fails, no further one is tried in this round."""
    world.replace.fault = ConnectionRefusedError("Server weg")
    world.notify(TRIGGER.LOGOUT)
    world.notify(TRIGGER.QUOTA)
    assert len(world.running()) == 1 and len(_mails(world)) == 1


def test_incident_mail_open_and_resolved(world):
    """The reason is that of the last failure, without preamble; after success
    "behoben: …" with period."""
    world.fake_clock.places(datetime(2026, 7, 1, 8, 0))
    world.replace.fault = ConnectionRefusedError("Server weg")
    world.notify(TRIGGER.LOGOUT)
    world.running()
    world.replace.fault = TimeoutError(10060, "Netz weg")
    world.to(hours=1)
    world.replace.fault = None
    world.to(hours=1)
    world.replace.reject = "Anmeldung abgelehnt"
    world.notify(TRIGGER.QUOTA, "ZeroDivisionError")
    world.to(hours=1)
    events = ledger.fault_event(world.book())
    open_ = fault_state.open_fault(events, TRIGGER.MAIL)
    assert wording.incident_open(open_.trigger, open_.text, open_.since) == (
        "Störmeldung: Mail nicht verschickt (Anmeldung abgelehnt) · seit Mittwoch, 1.7., 11:00 Uhr"
    )
    finish = fault_state.finish(events, datetime(2026, 7, 1))
    (fix,) = [b for b in finish if b.trigger is TRIGGER.MAIL]
    line = wording.incident_fix(fix.trigger, fix.text, fix.begin, fix.end)
    assert line == (
        "behoben: Störmeldung: Mail nicht verschickt (Netz weg) · Mittwoch, 1.7., 08:00 – 10:00 Uhr"
    )


def test_missing_password_is_mail_not_sent_without_value(world):
    """Fault sheet 9: If the password is missing, every due mail fails; the incident names the name
    of the secret, never a value."""
    secret = Path(world.round().value("machine.secrets_file"))
    secret.write_text("ANDERES=nicht-dieses\n", encoding="utf-8")
    world.notify(TRIGGER.LOGOUT)
    world.running()
    text = world.open()[TRIGGER.MAIL].text
    assert text.startswith("Password missing") and "STOERMELDUNG_SMTP_PASS" in text
    assert "nicht-dieses" not in text and world.replace.connections == []
    # The reason is an error text, entirely English, also under `de` (no "Geheimnis … fehlt").
    assert (
        "Password missing — Secret STOERMELDUNG_SMTP_PASS is missing from the secrets file "
        f"{secret} (mail account for fault alerts) — add the line "
        "`STOERMELDUNG_SMTP_PASS=…` there."
    ) in text
    assert "Geheimnis" not in text and "Mailkonto" not in text


def test_without_ledger_no_mail(world):
    """If the ledger is not readable, no mail goes out."""
    world.notify(TRIGGER.LOGOUT)
    ledger.close(world.book())
    (world.location.log_folder / ledger.FILE_NAME).write_bytes(b"kein Logbuch")
    with pytest.raises(ledger.NotReadable):
        world.running()
    assert world.replace.connections == []
    (world.location.log_folder / ledger.FILE_NAME).unlink()


def test_mail_off_closes_mail_not_sent(world):
    """If the mail is off, nothing is left that can fail: "Mail nicht verschickt" is over."""
    world.replace.fault = ConnectionRefusedError("Server weg")
    world.notify(TRIGGER.LOGOUT)
    world.running()
    world.alert(enabled=False)
    world.to(minutes=5)
    assert TRIGGER.MAIL not in world.open()


# --- Check of the AI connector -------------------------------------------------------------


def test_login_expiring_via_the_connector_check(world):
    """If the connector reports "Anmeldung läuft ab" as a fault, a mail goes out at once that
    names the expiry date; once nothing is reported any more, it is over and the all-clear comes."""
    notifies = _connector(("Anmeldung läuft ab am 01.12.2026", SEVERITY.FAULT))
    assert world.to(notifies, seconds=0) == [HEADER + "KI-Anschluss meldet eine Störung"]
    assert "01.12.2026" in world.replace.mails[0].text
    assert world.open()[TRIGGER.CONNECTOR].text == "Anmeldung läuft ab am 01.12.2026"
    all_clear = HEADER + "behoben: KI-Anschluss meldet eine Störung"
    assert world.to(_connector(), minutes=5) == [all_clear]


def test_connector_fault_even_without_mail(world):
    """The check runs even if the mail is off; hints and warnings open no fault."""
    world.alert(enabled=False)
    world.running(_connector(("nur ein Hinweis", SEVERITY.HINT), ("soon", SEVERITY.WARNING)))
    assert world.open() == {}
    world.running(_connector(("one", SEVERITY.FAULT), ("two", SEVERITY.FAULT)))
    assert world.open()[TRIGGER.CONNECTOR].text == "one\ntwo"
    assert world.replace.connections == []
    world.running(dataclasses.replace(connector_example.CONNECTOR, check=None))
    assert world.open() == {}


def test_test_connector_reports_a_fault(world):
    """With the test connector, which delivers a fault via `check()`."""
    world.running(connector_example.connector(notice=SEVERITY.FAULT))
    text = connector_example.NOTICE_TEXT[SEVERITY.FAULT]
    assert world.open()[TRIGGER.CONNECTOR].text == text
    assert text in world.replace.mails[0].text


def test_without_connector_nothing_is_checked(world):
    world.running(_connector(("läuft nicht", SEVERITY.FAULT)))
    world.running(None)
    assert TRIGGER.CONNECTOR in world.open()


def test_error_in_one_check_does_not_stop_the_others(world, caplog):
    """If the check of the connector fails, the other triggers go on; the open fault of the
    connector is not cleared (not checked is not over)."""
    world.running(_connector(("Anmeldung läuft ab", SEVERITY.FAULT)))

    def broken(settings_):
        raise OSError("Anmelde-Stand nicht lesbar")

    world.notify(TRIGGER.LOGOUT)
    connector = dataclasses.replace(connector_example.CONNECTOR, check=broken)
    with caplog.at_level(logging.ERROR):
        new = world.to(connector, minutes=5)
    assert new == [HEADER + "KI abgemeldet"]
    assert TRIGGER.CONNECTOR in world.open()
    assert "Anmelde-Stand nicht lesbar" in caplog.text
    assert world.to(connector, hours=2) == []


def test_broken_display_costs_only_the_display(world):
    def display(settings_):
        raise ValueError("Anzeige kaputt")

    world.notify(TRIGGER.LOGOUT)
    world.running(dataclasses.replace(connector_example.CONNECTOR, display=display))
    assert world.replace.subjects() == [HEADER + "KI abgemeldet"]
    assert "Stand des KI-Anschlusses" not in world.replace.mails[0].text


def test_display_only_for_ai_faults(world):
    world.notify(TRIGGER.PRECHECK, "Gedächtnis: nicht erreichbar (X:/g) — weg")
    world.alert(precheck_starting_at_min=0)
    world.running(connector_example.CONNECTOR)
    assert connector_example.DISPLAY not in world.replace.mails[0].text


# --- Suspected encryption and round --------------------------------------------------------


def test_suspected_encryption_only_if_the_mail_is_on(world):
    """Ransomware suspicion: a warning, mailed only if the company has switched the
    alert on — then at once."""
    warning = "Verdacht auf Verschlüsselung (Ransomware): 3,5 % der letzten 1000 gelesenen"
    world.alert(enabled=False)
    world.notify(TRIGGER.ENCRYPTION, warning + " Dateien nicht lesbar (35)")
    assert world.to(minutes=5) == []
    world.alert(enabled=True)
    (subject,) = world.to(minutes=5)
    assert subject.startswith(HEADER + warning)
    assert "entscheidet die Firma" in world.replace.mails[0].text


def test_round_failed_never_by_mail(world):
    """Fault sheet 2.3: "Runde des Dauerbetriebs gescheitert" appears only on the start page."""
    world.notify(TRIGGER.ROUND, "OSError: full")
    assert world.to(days=3) == []


# --- No state outside the ledger ---------------------------------------------------------


def _files(folder: Path) -> set[Path]:
    return {p for p in folder.rglob("*") if p.is_file()}


def test_no_state_outside_the_ledger(world):
    """Alert and startup check: the state of every notice stands only in the ledger; no file
    arises next to it (no `_alert.json`)."""
    world.notify(TRIGGER.LOGOUT)
    world.running()
    beforehand = _files(world.location.root)
    world.replace.fault = ConnectionRefusedError("Server weg")
    world.notify(TRIGGER.QUOTA)
    world.to(hours=1)
    world.replace.fault = None
    world.to(hours=1)
    world.past(TRIGGER.QUOTA)
    world.to(hours=25)
    assert len(world.replace.mails) >= 3
    assert _files(world.location.root) == beforehand
    assert not any("alert" in p.name for p in _files(world.location.root))


# --- Test mail ---------------------------------------------------------------------------------


def test_test_mail_goes_out_even_if_the_mail_is_off(world):
    """The test mail goes to all recipients, also with the alert switched off, names the triggers
    with their grace period and is not in the ledger."""
    world.alert(enabled=False)
    alert.test_mail(world.round())
    (mail,) = world.replace.mails
    assert mail.subject == HEADER + "Probemail"
    assert mail.recipient == tuple(RECIPIENT)
    assert "nach 60 Minuten am Stück" in mail.text
    assert "- KI angehalten: nach 72 Stunden am Stück" in mail.text
    assert wording.text("alert.test.is_from") in mail.text
    assert _mails(world) == []


def test_test_mail_fails_with_reason(world):
    world.replace.fault = ConnectionRefusedError("Server weg")
    with pytest.raises(mail_dispatch.NotSend, match="Server weg"):
        alert.test_mail(world.round())
    assert _mails(world) == [] and world.open() == {}


def test_account_from_the_config(world):
    account = mail_dispatch.account(
        world.round(), "features.alert.smtp", password_name="X_PASS", purpose="Probe"
    )
    assert (account.host, account.port, account.encryption) == ("mail.example.org", 465, "ssl")
    assert (account.user, account.sender, account.deadline_s) == ("scan@example.org", "", 30)
    assert account.secrets_file == Path(world.round().value("machine.secrets_file"))
