"""Tests for the purely additive functions in `storage.mail_dispatch`: a reply with
reference to exactly one recipient (with attachments) and the login check without sending.

A simple text mail to the sender, subject 'Re:...', linked as a reply to his mail. Cases: the
checked target is the envelope, 550 becomes an error of the message, a failed login stays temporary,
the certificate is checked. Sending goes only to the SMTP replacement of the test environment.
"""

import dataclasses
import ssl

import pytest

from tests.environment.smtp_transcript import SmtpTranscript
from vbkb import domain
from vbkb.storage import mail_dispatch

PASSWORD = "Kenn-W0rt!"
BOSS = "chef@beispiel.test"
IDENTIFIER = "<frage-4711@beispiel.test>"


@pytest.fixture
def replace(monkeypatch) -> SmtpTranscript:
    return SmtpTranscript().insert(monkeypatch)


@pytest.fixture
def account(tmp_path) -> mail_dispatch.Account:
    file = tmp_path / "geheimnisse.txt"
    file.write_text(f"SMTP_PASS={PASSWORD}\n", encoding="utf-8")
    return mail_dispatch.Account(
        host="smtp.example.test",
        port=465,
        encryption=mail_dispatch.SSL,
        user="fragen@beispiel.test",
        sender="",
        deadline_s=19,
        secrets_file=file,
        password_name="SMTP_PASS",
        purpose="outgoing mail account for questions by mail",
    )


def _answers(account, **further):
    values = {
        "recipient": BOSS,
        "subject": "Re: Stand",
        "text": "4711 läuft.\n",
        "reference": IDENTIFIER,
    }
    mail_dispatch.answer_send(account, **{**values, **further})


def test_reply_has_reference_sender_and_exactly_one_envelope_recipient(replace, account):
    """ "To" and envelope are exactly the recipient, "From"
    the login name without own sender, In-Reply-To and References the identifier of the
    question; the text is the reply text, as a simple text mail."""
    _answers(account)
    (message,) = replace.messages
    assert message["To"] == BOSS and message["From"] == "fragen@beispiel.test"
    assert message["Subject"] == "Re: Stand"
    assert message["In-Reply-To"] == IDENTIFIER and message["References"] == IDENTIFIER
    assert message.get_content_type() == "text/plain"
    assert message.get_content() == "4711 läuft.\n"
    assert replace.envelopes == [("fragen@beispiel.test", (BOSS,))]


def test_own_sender_is_in_header_and_envelope(replace, account):
    _answers(dataclasses.replace(account, sender="antwort@beispiel.test"))
    assert replace.messages[0]["From"] == "antwort@beispiel.test"
    assert replace.envelopes[0][0] == "antwort@beispiel.test"


def test_without_reference_no_reference_lines(replace, account):
    _answers(account, reference="")
    (message,) = replace.messages
    assert message["In-Reply-To"] is None and message["References"] is None


def test_only_directly_encrypted_with_checked_certificate_and_deadline(replace, account):
    """Encrypted right away,
    certificate and hostname checked, timeout from the account (19 s)."""
    _answers(account)
    (connection,) = replace.connections
    assert connection.type == "ssl" and not connection.starttls
    assert isinstance(connection.context, ssl.SSLContext)
    assert connection.context.check_hostname
    assert connection.context.verify_mode is ssl.CERT_REQUIRED
    assert connection.deadline == 19
    assert connection.login == ("fragen@beispiel.test", PASSWORD)


def test_attachments_come_along(replace, account):
    """Attachments as name and content; the text stays the first part."""
    _answers(account, attachments=[("Vertrag 4711.pdf", b"%PDF-1.4 x"), ("Liste.txt", b"a;b\n")])
    (message,) = replace.messages
    assert message.get_body(preferencelist=("plain",)).get_content() == "4711 läuft.\n"
    attachments = list(message.iter_attachments())
    assert [a.get_filename() for a in attachments] == ["Vertrag 4711.pdf", "Liste.txt"]
    assert attachments[0].get_content_type() == "application/pdf"
    assert attachments[0].get_content() == b"%PDF-1.4 x"


def test_permanently_rejected_recipient_is_its_own_kind(replace, account):
    """`smtp_550_wird_zu_wertfehler...`: 550 at the recipient is permanent - its own kind, so that
    the channel can say "skipped"; the reason names the address, never the password."""
    replace.refuse[BOSS] = (550, "5.1.1 gibt es nicht")
    with pytest.raises(mail_dispatch.RecipientReject) as error:
        _answers(account)
    assert isinstance(error.value, mail_dispatch.NotSend)
    assert BOSS in str(error.value) and PASSWORD not in str(error.value)
    assert replace.messages == []


def test_temporarily_rejected_recipient_stays_environment(replace, account):
    """A 4xx at the recipient (mailbox full, greylist) is not a permanent no."""
    replace.refuse[BOSS] = (451, "später")
    with pytest.raises(mail_dispatch.NotSend) as error:
        _answers(account)
    assert not isinstance(error.value, mail_dispatch.RecipientReject)


def test_login_failure_stays_temporary(replace, account):
    """535 does not concern the recipient -
    a disturbance of the environment, not a permanent no."""
    replace.reject = "5.7.8 Anmeldung abgelehnt"
    with pytest.raises(mail_dispatch.NotSend) as error:
        _answers(account)
    assert not isinstance(error.value, mail_dispatch.RecipientReject)
    assert isinstance(error.value, domain.Environment)


def test_server_gone_is_environment(replace, account):
    replace.fault = ConnectionRefusedError("Verbindung abgelehnt")
    with pytest.raises(mail_dispatch.NotSend, match="abgelehnt"):
        _answers(account)


def test_without_password_no_connection_is_made(replace, account, tmp_path):
    (tmp_path / "geheimnisse.txt").write_text("ANDERES=x\n", encoding="utf-8")
    with pytest.raises(mail_dispatch.NotSend, match="SMTP_PASS"):
        _answers(account)
    assert replace.connections == []


def test_without_recipient_no_connection_is_made(replace, account):
    with pytest.raises(mail_dispatch.NotSend):
        _answers(account, recipient="")
    assert replace.connections == []


def test_login_check_sends_nothing(replace, account):
    """Connection check: log in with checked certificate, send nothing."""
    mail_dispatch.login_check(account)
    (connection,) = replace.connections
    assert connection.login == ("fragen@beispiel.test", PASSWORD)
    assert connection.context.verify_mode is ssl.CERT_REQUIRED and connection.context.check_hostname
    assert replace.mails == []


def test_login_check_reports_rejection(replace, account):
    replace.reject = "5.7.8 Anmeldung abgelehnt"
    with pytest.raises(mail_dispatch.NotSend, match="Anmeldung abgelehnt"):
        mail_dispatch.login_check(account)
