"""Add-on `mail`, channel: channel interface over mailbox and mail dispatch -
read pointer from UID, validity and arrival time, text of the mail, reply "Re: ..." with
reference to the checked identifier.

Includes the mailbox cases that only become visible with the channel. Written against the
replacement servers for IMAP and SMTP (`tests\\environment\\mail_world.py`).
"""

import logging
import ssl
from datetime import datetime
from email.message import EmailMessage

import pytest

from tests.environment.imap_replace import ImapReplace
from tests.environment.mail_world import (
    ACCOUNT,
    BOSS,
    CODE,
    FOREIGN,
    SECONDARY,
    T0,
    MailWorld,
    mail,
)
from vbkb import domain
from vbkb.addons import mail as addon
from vbkb.addons.mail import channel
from vbkb.addons.questions import channel as interface
from vbkb.addons.questions import watcher
from vbkb.base import clock
from vbkb.storage import mail_dispatch


@pytest.fixture
def world(tmp_path, monkeypatch) -> MailWorld:
    return MailWorld.create(tmp_path, monkeypatch)


@pytest.fixture
def log(caplog):
    caplog.set_level(logging.INFO, logger=channel.__name__)
    return caplog


def _access(world: MailWorld) -> watcher.Access:
    return channel.access(world.round(), world.secrets_file)


def _fetch(world: MailWorld, mark: str) -> list[watcher.Incoming]:
    with _access(world).open() as open_:
        return list(open_.fetch(mark))


def _lines(caplog, level: str | None = None) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == channel.__name__ and (level is None or r.levelname == level)
    ]


def _time_text(seconds: int) -> str:
    return clock.time_fact(datetime.fromtimestamp(seconds))


# --- Message and read pointer -------------------------------------------------------------------


def test_mail_becomes_a_message(world):
    """Sender without display name and lowercase, text, mark from
    UID, validity and arrival time; the reference carries only subject and message identifier,
    no address; reading starts at the mark."""
    world.store(mail("old"), T0, uid=10)
    world.store(mail(sender="Kurt Chef <Chef@Beispiel.TEST>", subject="Stand"), T0 + 60, uid=11)
    (incoming,) = _fetch(world, f"10:555:{T0}")
    assert incoming.sender == BOSS
    assert incoming.text.strip() == f"{CODE} Wie ist der Stand bei 4711?"
    assert incoming.mark == f"11:555:{T0 + 60}"
    assert incoming.time == _time_text(T0 + 60)
    assert dict(incoming.facts) == {"subject": "Stand", "identifier": "<frage-1@beispiel.test>"}
    assert incoming.type is watcher.Type.TEXT


def test_empty_mark_reads_from_the_start(world):
    world.store(uid=1)
    world.store(uid=2)
    assert [e.mark.split(":")[0] for e in _fetch(world, "")] == ["1", "2"]


@pytest.mark.parametrize("mark", ["zwölf", "12", "12:555", "a:555:1", "12:555:x"])
def test_unreadable_mark_aborts_loudly(world, mark):
    """Nothing is guessed. The early form with the UID only
    does not exist in the new build either (no takeover of old formats)."""
    world.store(uid=1)
    with pytest.raises(ValueError, match="unreadable"):
        _fetch(world, mark)


def test_newest_mark_carries_validity_and_arrival_time(world):
    """ "UID:validity:time" of the latest mail, as text, without loading contents."""
    world.store(uid=3, incoming=T0)
    world.store(uid=9, incoming=T0 + 90)
    with _access(world).open() as open_:
        mark, time_text = open_.newest_mark()
    assert (mark, time_text) == (f"9:555:{T0 + 90}", _time_text(T0 + 90))
    assert all("BODY.PEEK[]" not in " ".join(b) for b in world.imap.command_with("FETCH"))


def test_newest_mark_with_an_empty_mailbox(world):
    with _access(world).open() as open_:
        assert open_.newest_mark() == ("0:555:", "")


def test_missing_arrival_time_inherits_that_of_the_predecessor(world):
    """Every mark with validity and arrival time;
    if the server lacks it, that of the predecessor stays, never empty."""
    world.store(uid=11, incoming=T0 + 10)
    world.store(uid=12, incoming=None)
    marks = [e.mark for e in _fetch(world, f"10:555:{T0}")]
    assert marks == [f"11:555:{T0 + 10}", f"12:555:{T0 + 10}"]


def test_new_validity_reads_from_arrival_time(world, log):
    """Read pointer at UID 50, validity 555, arrival time T; the mailbox has moved
    (validity 777, renumbered) -> read by arrival time, the new mail comes with the new
    mark, and the log carries a warning "READ POINTER"."""
    world.store(mail("schon beantwortet"), T0 - 600, uid=49)
    world.store(mail("zuletzt erledigt"), T0, uid=50)
    world.store(mail("new"), T0 + 50, uid=51)
    world.imap.relocate("777")
    (incoming,) = _fetch(world, f"50:555:{T0}")
    assert incoming.text.strip() == "new"
    assert incoming.mark == f"3:777:{T0 + 50}"
    (warning,) = _lines(log, "WARNING")
    assert "READ POINTER" in warning and "INBOX renumbered" in warning
    assert "555" in warning and "777" in warning


def test_new_validity_without_arrival_time_reads_by_uid_and_reports_loudly(world, log):
    """Mark without arrival time ("50:555:") with new validity -> by UID (51 and higher),
    with a full mark; warning "READ POINTER ... without arrival time"."""
    for uid in (50, 51):
        world.store(mail(f"uid {uid}"), T0 + uid, uid=uid)
    world.imap.valid = "777"
    (incoming,) = _fetch(world, "50:555:")
    assert incoming.mark == f"51:777:{T0 + 51}"
    (warning,) = _lines(log, "WARNING")
    assert "READ POINTER" in warning and "without arrival time" in warning


def test_server_without_validity_compares_by_uid(tmp_path, monkeypatch):
    """The mark then carries an empty validity
    ("12::1700"), and a read pointer with validity does not count as a move."""
    world = MailWorld.create(tmp_path, monkeypatch)
    world.imap = ImapReplace(valid=None).insert(monkeypatch)
    world.store(uid=12, incoming=T0)
    (incoming,) = _fetch(world, f"11:555:{T0 - 5}")
    assert incoming.mark == f"12::{T0}"


# --- Which text counts, with the channel --------------------------------------------------------


def test_spam_with_a_broken_charset_does_not_block_the_question(world):
    """UID 7 question of the authorized person, UID 8 spam with unknown charset
    (multipart) -> both arrive, the question with its text, the highest mark is 8."""
    world.store(mail(), T0, uid=7)
    world.store(
        b"From: spam@werbung.test\r\nSubject: Angebot\r\nMIME-Version: 1.0\r\n"
        b'Content-Type: multipart/alternative; boundary="g"\r\n\r\n--g\r\n'
        b'Content-Type: text/plain; charset="x-unbekannt"\r\n\r\nKaufen!\r\n--g--\r\n',
        T0 + 1,
        uid=8,
    )
    question, spam = _fetch(world, f"6:555:{T0 - 1}")
    assert question.sender == BOSS and CODE in question.text
    assert spam.sender == "spam@werbung.test" and "Kaufen" in spam.text
    assert spam.mark.startswith("8:")


def test_unreadable_mail_arrives_empty_and_does_not_topple_the_fetch(world, log):
    """Splitting UID 8 fails -> all three arrive, the unreadable one without sender and text
    (the latch rejects it, its mark advances), warning "UNREADABLE uid=8"."""
    for uid in (7, 8, 9):
        world.store(mail(f"uid {uid}"), T0 + uid, uid=uid)
    world.imap.broken.add(8)
    incoming_items = _fetch(world, f"6:555:{T0}")
    assert [e.mark.split(":")[0] for e in incoming_items] == ["7", "8", "9"]
    unreadable = incoming_items[1]
    assert (unreadable.sender, unreadable.text, unreadable.type) == (
        "",
        "",
        watcher.Type.UNREADABLE,
    )
    assert unreadable.mark == f"8:555:{T0 + 8}"
    assert incoming_items[0].text.strip() == "uid 7" and incoming_items[2].text.strip() == "uid 9"
    (warning,) = _lines(log, "WARNING")
    assert warning.startswith("[mail] UNREADABLE uid=8")


def test_single_part_mail_without_text_does_not_stop_the_channel(world):
    """A single-part mail with only a PDF arrives with sender and empty text (`NO TEXT`)."""
    world.store(
        b"From: chef@beispiel.test\r\nSubject: Plan\r\nMIME-Version: 1.0\r\n"
        b"Content-Type: application/pdf\r\nContent-Transfer-Encoding: base64\r\n\r\n"
        b"JVBERi0xLjQ=\r\n",
        T0,
        uid=7,
    )
    (incoming,) = _fetch(world, f"6:555:{T0 - 1}")
    assert (incoming.sender, incoming.text, incoming.type) == (BOSS, "", watcher.Type.WITHOUT_TEXT)


# --- Attachments --------------------------------------------------------------------------------


def test_attachments_lie_defused_per_number_in_the_intermediate_folder(world):
    """Names from outside are defused (only the last part, `:` -> `_`); two attachments of the
    same mail with the same name do not overwrite each other; the folder disappears with the
    channel."""
    message = EmailMessage()
    message["From"] = BOSS
    message["Subject"] = "Ablage"
    message.set_content(f"{CODE} bitte zu 1001 ablegen")
    for name, content in (
        ("..\\..\\boese.pdf", b"one"),
        ("datei.pdf:strom", b"two"),
        ("scan.pdf", b"three"),
        ("scan.pdf", b"vier"),
    ):
        message.add_attachment(content, maintype="application", subtype="pdf", filename=name)
    world.store(message.as_bytes(), T0 + 1, uid=1)
    with _access(world).open() as open_:
        (incoming,) = open_.fetch("")
        files = incoming.attachments
        assert [d.name for d in files] == ["boese.pdf", "datei.pdf_strom", "scan.pdf", "scan.pdf"]
        assert [d.read_bytes() for d in files] == [b"one", b"two", b"three", b"vier"]
        between = files[0].parent.parent
        assert all(d.parent.parent == between for d in files)
        assert len({d.parent for d in files}) == 4
    assert not between.exists()


# --- Access for the watcher ---------------------------------------------------------------------


def test_mail_demands_the_secret_code(world):
    """On mail the question needs the code from `GEHEIMCODE`; mail
    does not note unknown senders."""
    access = _access(world)
    assert (access.channel, access.with_code, access.secret_code) == ("mail", True, CODE)
    assert not access.remember_unknown and access.gaps == ()
    assert [e["identifier"] for e in access.items] == [BOSS, SECONDARY]


def test_without_a_complete_setup_no_secret_is_read(world):
    world.secrets({"IMAP_PASS": "x"})
    access = _access(world)
    assert access.secret_code == ""
    assert any("SMTP_PASS" in text for text in access.gaps)


def test_imap_timeout_from_the_setting(world):
    """17 s from `mail.imap.deadline_s`; port and folder likewise."""
    world.a_places({"mail": {"imap": {"deadline_s": 17, "port": 1993, "folder": "Fragen"}}})
    world.imap.folder = "Fragen"
    with _access(world).open():
        pass
    (connection,) = world.imap.connections
    assert (connection.deadline, connection.port, connection.folder) == (17, 1993, "Fragen")
    assert connection.login == (ACCOUNT, "Imap-W0rt!")
    assert isinstance(connection.context, ssl.SSLContext)
    assert connection.context.verify_mode is ssl.CERT_REQUIRED


def test_channel_logs_out_on_cleanup(world):
    with _access(world).open() as open_:
        assert isinstance(open_, interface.Channel)
    assert world.imap.connections[0].logout


# --- Reply --------------------------------------------------------------------------------------


def _question(world: MailWorld, **facts) -> watcher.Incoming:
    world.store(mail(**facts), T0, uid=11)
    (incoming,) = _fetch(world, f"10:555:{T0 - 1}")
    return incoming


def _answers(world: MailWorld, target: str, incoming, text: str = "4711 läuft.") -> str:
    with _access(world).open() as open_:
        return open_.answer(target, text, incoming)


def test_reply_carries_subject_and_reference_of_the_question(world):
    """To the sender, "Re: <subject>", In-Reply-To and References to
    the identifier of the question, "From" the account, the text is the reply text."""
    incoming = _question(world, subject="Stand", identifier="<frage-7@beispiel.test>")
    assert _answers(world, BOSS, incoming) == BOSS
    (message,) = world.smtp.messages
    assert message["To"] == BOSS and message["From"] == ACCOUNT
    assert message["Subject"] == "Re: Stand"
    assert message["In-Reply-To"] == "<frage-7@beispiel.test>"
    assert message["References"] == "<frage-7@beispiel.test>"
    assert message.get_content() == "4711 läuft.\n"


def test_reply_goes_to_the_checked_target_not_to_the_sender(world):
    """Question from the first authorized person, checked target the second ->
    "To" and envelope are the second, exactly this one address."""
    incoming = _question(world)
    _answers(world, SECONDARY, incoming)
    assert world.smtp.messages[0]["To"] == SECONDARY
    assert world.smtp.envelopes == [(ACCOUNT, (SECONDARY,))]


def test_without_own_sender_the_login_name_is_the_sender(world):
    """`mail.smtp.sender` empty -> "From" is the login name at the outbox;
    otherwise the configured one."""
    incoming = _question(world)
    _answers(world, BOSS, incoming)
    world.a_places({"mail": {"smtp": {"sender": "antwort@beispiel.test"}}})
    _answers(world, BOSS, incoming)
    assert [n["From"] for n in world.smtp.messages] == [ACCOUNT, "antwort@beispiel.test"]


def test_outbox_only_directly_encrypted_with_deadline_from_the_setting(world):
    """19 s, port 465, checked
    certificate, password `SMTP_PASS`."""
    world.a_places({"mail": {"smtp": {"deadline_s": 19}}})
    _answers(world, BOSS, _question(world))
    (connection,) = world.smtp.connections
    assert (connection.type, connection.port, connection.deadline) == ("ssl", 465, 19)
    assert connection.context.check_hostname
    assert connection.context.verify_mode is ssl.CERT_REQUIRED
    assert connection.login == (ACCOUNT, "Smtp-W0rt!")


def test_no_reply_to_a_foreign_address(world):
    """To an address outside the list no reply is built."""
    incoming = _question(world)
    with pytest.raises(interface.TargetNotAllowed):
        _answers(world, FOREIGN, incoming)
    assert world.smtp.messages == [] and world.smtp.connections == []


def test_recipient_is_normalized(world):
    """ "Chef@Beispiel.TEST" -> "chef@beispiel.test" in the header."""
    incoming = _question(world)
    assert _answers(world, "  Chef@Beispiel.TEST ", incoming) == BOSS
    assert world.smtp.messages[0]["To"] == BOSS


@pytest.mark.parametrize(
    "subject, expected",
    [
        ("Stand 4711", "Re: Stand 4711"),
        ("Re: Stand 4711", "Re: Stand 4711"),
        ("RE: Stand 4711", "RE: Stand 4711"),
        ("", "Re:"),
    ],
)
def test_subject_gets_re_exactly_once(subject, expected):
    """ "Re: " in front if missing; never "Re: Re:"."""
    assert channel.answer_subject(subject) == expected


def test_permanently_rejected_recipient_is_an_error_of_the_message(world):
    """550 -> `UnitError` (the watcher
    skips the message and advances)."""
    incoming = _question(world)
    world.smtp.refuse[BOSS] = (550, "5.1.1 gibt es nicht")
    with pytest.raises(domain.UnitError, match=BOSS):
        _answers(world, BOSS, incoming)


def test_login_failure_at_the_outbox_stays_temporary(world):
    """535 is environment, not an error of
    the message - the watcher waits until the deadline."""
    incoming = _question(world)
    world.smtp.reject = "5.7.8 Anmeldung abgelehnt"
    with pytest.raises(domain.Environment) as error:
        _answers(world, BOSS, incoming)
    assert not isinstance(error.value, domain.UnitError)
    assert isinstance(error.value, mail_dispatch.NotSend)


def test_add_on_name_and_channel_name_are_equal():
    assert addon.ADDON == channel.CHANNEL == "mail"
