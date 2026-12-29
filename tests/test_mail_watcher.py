"""Add-on `mail` with the watcher: one pass as service against the replacement
servers for IMAP and SMTP and the test connector - never a real mailbox, never `claude`.

Cases that only become visible with the real channel: mail without text in the log, a real PDF
mail, a mailbox move, password at the inbox changed, a mail does not load, the outbox rejects
the recipient, and the service as its own process.
"""

import logging
import os
import subprocess
import sys
from email.message import EmailMessage

import pytest

from tests import connector_example
from tests.environment.mail_world import BOSS, CODE, FOREIGN, T0, MailWorld, mail
from vbkb.addons import mail as addon
from vbkb.addons.mail import channel
from vbkb.addons.questions import state, watcher
from vbkb.addons.questions import wording as question_wording
from vbkb.base import log, processes
from vbkb.flows import daemon_run
from vbkb.storage import ledger

ANSWER = "4711 läuft, Abnahme am Freitag."


@pytest.fixture
def world(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=watcher.__name__)
    caplog.set_level(logging.INFO, logger=channel.__name__)
    world = MailWorld.create(tmp_path, monkeypatch)
    world.a_places(
        {
            "ai": {"connector": connector_example.NAME},
            connector_example.ADDON: {"answer": f"=== answer\n{ANSWER}\n=== end"},
        }
    )
    with connector_example.mounted():
        yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


def _ledger(world: MailWorld) -> ledger.Ledger:
    return ledger.open_ledger(
        world.locations.log_folder, addons=addon.ADDON_TYPES, tables=addon.TABLES
    )


def _create(world: MailWorld, mark: str) -> None:
    state.read_pointer_set(_ledger(world), addon.TABLES[0], mark)


def _read_pointer(world: MailWorld) -> str | None:
    pointer = state.read_pointer(_ledger(world), addon.TABLES[0])
    return pointer.mark if pointer else None


def _cycle(world: MailWorld) -> watcher.Balance:
    return watcher.tasks(addon.ADDON, channel.access, world.locations.config)


def _lines(caplog, part: str = "") -> list[str]:
    names = {watcher.__name__, channel.__name__}
    return [r.getMessage() for r in caplog.records if r.name in names and part in r.getMessage()]


def test_question_with_code_is_answered_the_rest_stays_silent(world, caplog):
    """Mail: question with code answered ("Re: Stand", reference, to the sender);
    without code, from strangers and with only a PDF silent; the read pointer stands on the last
    mail. The mail without text stands in the log, the one with text does not."""
    _create(world, f"10:555:{T0}")
    world.store(mail(identifier="<frage-11@beispiel.test>"), T0 + 11, uid=11)
    world.store(mail("Wie ist der Stand ohne Code?"), T0 + 12, uid=12)
    world.store(mail(sender=FOREIGN), T0 + 13, uid=13)
    world.store(
        b"From: chef@beispiel.test\r\nSubject: Plan\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: application/pdf\r\nContent-Transfer-Encoding: base64\r\n\r\n"
        b"JVBERi0xLjQ=\r\n",
        T0 + 14,
        uid=14,
    )
    balance = _cycle(world)
    assert (balance.seen, balance.answered, balance.quiet, balance.abort) == (4, 1, 3, "")
    (message,) = world.smtp.messages
    assert message["To"] == BOSS and message["Subject"] == "Re: Stand"
    assert message["In-Reply-To"] == "<frage-11@beispiel.test>"
    assert message.get_content().strip() == ANSWER
    assert _read_pointer(world) == f"14:555:{T0 + 14}"
    assert _lines(caplog, "NO TEXT") == [f"[mail] NO TEXT mark=14:555:{T0 + 14}"]
    assert _lines(caplog, "QUIET") == [
        f"[mail] QUIET mark=12:555:{T0 + 12} reason=latch",
        f"[mail] QUIET mark=13:555:{T0 + 13} reason=latch",
        f"[mail] QUIET mark=14:555:{T0 + 14} reason=latch",
    ]
    assert CODE not in " ".join(_lines(caplog))


def test_mail_with_attachment_and_mobile_upload_lands_in_the_file_store(world):
    """A mail with code and attachment goes via the intermediate folder to
    `mobile_upload`; the file lies in the file store, the reply names the full path."""
    world.a_places(
        {
            "features": {"addons": ["questions", "mail", "mobile_upload"]},
            connector_example.ADDON: {"answer": "=== target\nfolder: 1001/Verträge\n=== end"},
        }
    )
    folder = world.locations.volume("Projekt") / "1001" / "Verträge"
    folder.mkdir(parents=True)
    _create(world, f"10:555:{T0}")
    message = EmailMessage()
    message["From"] = BOSS
    message["Subject"] = "Ablage"
    message["Message-ID"] = "<ablage-11@beispiel.test>"
    message.set_content(f"{CODE} bitte zu 1001 ablegen")
    message.add_attachment(
        b"%PDF-1.4 Vertrag", maintype="application", subtype="pdf", filename="vertrag.pdf"
    )
    world.store(message.as_bytes(), T0 + 11, uid=11)
    balance = _cycle(world)
    assert (balance.seen, balance.answered, balance.abort) == (1, 1, "")
    target = folder / "vertrag.pdf"
    assert target.read_bytes() == b"%PDF-1.4 Vertrag"
    (answer,) = world.smtp.messages
    assert answer["To"] == BOSS and str(target) in answer.get_content()


def test_mail_forwarded_as_attachment_lies_as_eml_in_the_file_store(world):
    """A mail forwarded as attachment is stored with the defaults -
    as `<subject>.eml`, unchanged, without the secret code of the forwarding."""
    world.a_places(
        {
            "features": {"addons": ["questions", "mail", "mobile_upload"]},
            connector_example.ADDON: {"answer": "=== target\nfolder: 1001/Schriftverkehr\n=== end"},
        }
    )
    folder = world.locations.volume("Projekt") / "1001" / "Schriftverkehr"
    folder.mkdir(parents=True)
    _create(world, f"10:555:{T0}")
    inside = EmailMessage()
    inside["From"] = "kunde@beispiel.test"
    inside["Subject"] = "Freigabe Los 2"
    inside.set_content("Die Freigabe ist erteilt.")
    message = EmailMessage()
    message["From"] = BOSS
    message["Subject"] = "WG: Freigabe Los 2"
    message["Message-ID"] = "<ablage-12@beispiel.test>"
    message.set_content(f"{CODE} bitte zu 1001 ablegen")
    message.add_attachment(inside)
    world.store(message.as_bytes(), T0 + 12, uid=12)
    balance = _cycle(world)
    assert (balance.seen, balance.answered, balance.abort) == (1, 1, "")
    target = folder / "Freigabe Los 2.eml"
    store = target.read_bytes()
    assert b"Die Freigabe ist erteilt." in store and CODE.encode() not in store
    (answer,) = world.smtp.messages
    assert str(target) in answer.get_content()


def _with_pdf(subject: str, uid: int, inside: EmailMessage | None = None) -> bytes:
    message = EmailMessage()
    message["From"] = BOSS
    message["Subject"] = subject
    message["Message-ID"] = f"<ablage-{uid}@beispiel.test>"
    message.set_content(f"{CODE} bitte zu 1001 ablegen")
    message.add_attachment(
        b"%PDF-1.4 Plan", maintype="application", subtype="pdf", filename=f"plan{uid}.pdf"
    )
    if inside is not None:
        message.add_attachment(inside)
    return message.as_bytes()


@pytest.mark.parametrize(
    ("subject", "as_enclosure", "with_hint"),
    [
        ("WG: Angebot", False, True),  # forwarded normally: the mail itself is missing
        ("fwd: Angebot", False, True),  # case does not matter
        ("WG: Angebot", True, False),  # as attachment: the mail lies along in the dossier
        ("Plan zu 1001", False, False),  # no forwarding
    ],
)
def test_forwarded_normally_says_the_mail_is_not_stored(world, subject, as_enclosure, with_hint):
    """A normally forwarded mail with attachments stores only the attachments; the storage
    reply then says that the mail itself is missing. Only in the storage, never for questions."""
    world.a_places(
        {
            "features": {"addons": ["questions", "mail", "mobile_upload"]},
            connector_example.ADDON: {"answer": "=== target\nfolder: 1001/Schriftverkehr\n=== end"},
        }
    )
    (world.locations.volume("Projekt") / "1001" / "Schriftverkehr").mkdir(parents=True)
    _create(world, f"10:555:{T0}")
    inside = None
    if as_enclosure:
        inside = EmailMessage()
        inside["Subject"] = "Angebot"
        inside.set_content("Angebot anbei.")
    world.store(_with_pdf(subject, 13, inside), T0 + 13, uid=13)
    _cycle(world)
    (answer,) = world.smtp.messages
    content = answer.get_content()
    assert "plan13.pdf" in content
    hint = question_wording.CATALOG.per_language["de"]["questions.texts.forwarding_not_store"]
    assert (hint in content) is with_hint


def test_forwarded_normally_with_a_refused_attachment_claims_no_storage(world):
    """The attachment of a forwarded mail is not stored: the reply names the reason, the note
    on the mail stands below it, and nowhere does it say that attachments are stored."""
    world.a_places(
        {
            "features": {"addons": ["questions", "mail", "mobile_upload"]},
            connector_example.ADDON: {"answer": "=== target\nfolder:\n=== end"},
        }
    )
    _create(world, f"10:555:{T0}")
    world.store(_with_pdf("WG: Angebot", 14), T0 + 14, uid=14)
    _cycle(world)
    (answer,) = world.smtp.messages
    content = answer.get_content()
    refusal = "Nicht abgelegt: plan14.pdf — die KI hat kein Ziel genannt"
    hint = question_wording.CATALOG.per_language["de"]["questions.texts.forwarding_not_store"]
    assert content.index(refusal) < content.index(hint)
    assert "Anhänge" not in content and "Abgelegt:" not in content


def test_mailbox_move_continues_reading_by_arrival_time(world, caplog):
    """After a move (new validity, new numbers) the next run answers only the new
    question, not the old ones again; log `READ POINTER`."""
    world.store(mail(), T0, uid=50)
    _create(world, f"50:555:{T0}")
    world.store(mail(), T0 + 60, uid=51)
    world.imap.relocate("777")
    balance = _cycle(world)
    assert (balance.seen, balance.answered) == (1, 1)
    assert _read_pointer(world) == f"2:777:{T0 + 60}"
    assert len(_lines(caplog, "READ POINTER")) == 1
    assert _cycle(world).seen == 0


def test_inbox_rejected_ends_before_the_first_message_without_deadline(world, caplog):
    """Mailbox password changed - every run fails at login, without
    deadline, without notice to anybody; afterwards what was left over is answered."""
    _create(world, f"10:555:{T0}")
    world.store(uid=11, incoming=T0 + 11)
    world.imap.reject = "[AUTHENTICATIONFAILED] Anmeldung abgelehnt"
    balance = _cycle(world)
    assert "Fetch failed" in balance.abort and "Anmeldung abgelehnt" in balance.abort
    assert world.smtp.connections == [] and _read_pointer(world) == f"10:555:{T0}"
    world.imap.reject = None
    assert _cycle(world).answered == 1


def test_mail_does_not_load_no_run_answers_anything(world):
    """If a mail does not load within the deadline, every run ends before the
    first reply - even the question before it waits until the mail loads."""
    _create(world, f"10:555:{T0}")
    world.store(uid=11, incoming=T0 + 11)
    world.store(uid=12, incoming=T0 + 12)
    world.imap.load_not.add(12)
    balance = _cycle(world)
    assert "Fetch failed" in balance.abort
    assert world.smtp.messages == [] and _read_pointer(world) == f"10:555:{T0}"


def test_rejected_recipient_is_skipped(world, caplog):
    """Permanently rejected (550) -> skipped, without notice, the read
    pointer advances."""
    _create(world, f"10:555:{T0}")
    world.store(uid=11, incoming=T0 + 11)
    world.smtp.refuse[BOSS] = (550, "5.1.1 gibt es nicht")
    balance = _cycle(world)
    assert balance.skipped == 1 and _read_pointer(world) == f"11:555:{T0 + 11}"
    (line,) = _lines(caplog, "SKIPPED")
    assert BOSS in line


def test_outbox_disturbed_waits(world, caplog):
    """Outbox rejects the login -> the message waits (until the deadline),
    a second run sends the remembered reply without a new AI run."""
    _create(world, f"10:555:{T0}")
    world.store(uid=11, incoming=T0 + 11)
    world.smtp.reject = "5.7.8 Anmeldung abgelehnt"
    first = _cycle(world)
    assert "Run ends at mark=11" in first.abort
    assert _read_pointer(world) == f"10:555:{T0}"
    world.smtp.reject = None
    secondary = _cycle(world)
    assert secondary.answered == 1 and len(world.smtp.messages) == 1
    assert _lines(caplog, "REMEMBERED") == [f"[mail] REMEMBERED mark=11:555:{T0 + 11}"]


def test_service_as_a_process_without_read_pointer(world, tmp_path):
    """The service (`python -m vbkb.addons.mail.daemon`) takes the config named by the tick, holds
    the lock of the service and writes into its `_<name>.log` - here "No progress mark" with the
    command, then "End". Without read pointer it does not open the mailbox (no network in
    the test)."""
    world.a_places({"ai": {"connector": ""}})
    (daemon,) = addon.daemons(world.locations.work_dir)
    log_file = world.locations.log_folder / f"_{daemon.name}.log"
    environment = {
        **os.environ,
        log.LOG_FILE_VARIABLE: str(log_file),
        daemon_run.LOCK_VARIABLE: str(daemon.lock),
        daemon_run.CONFIG_VARIABLE: str(world.locations.config),
    }
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", daemon.module],
        cwd=processes.code_folder(),
        env=environment,
        capture_output=True,
        timeout=120,
    )
    assert run.returncode == 0, run.stderr.decode("utf-8", "replace")
    text = log_file.read_text(encoding="utf-8")
    assert "[mail] No progress mark" in text and "vbkb mail-read-pointer" in text
    assert text.rstrip().endswith(": End")
    assert CODE not in text
