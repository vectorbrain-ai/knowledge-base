"""Tests for the SMTP replacement: it records, requires login and can be disturbed."""

import smtplib
from email.message import EmailMessage

import pytest

from tests.environment.smtp_replace import SmtpReplace


@pytest.fixture
def replace(monkeypatch) -> SmtpReplace:
    return SmtpReplace().insert(monkeypatch)


def _message() -> EmailMessage:
    message = EmailMessage()
    message["From"] = "scan@example.org"
    message["To"] = "admin@example.org"
    message["Subject"] = "Prüfung"
    message.set_content("Grüße")
    return message


def test_records_connection_login_and_mail(replace):
    with smtplib.SMTP_SSL("mail.example.org", 465, timeout=5) as server:
        server.login("scan", "secret")
        server.send_message(_message(), "scan@example.org", ["admin@example.org"])
    (connection,) = replace.connections
    assert (connection.type, connection.host, connection.port, connection.deadline) == (
        "ssl",
        "mail.example.org",
        465,
        5,
    )
    assert connection.login == ("scan", "secret")
    (mail,) = replace.mails
    assert (mail.subject, mail.text.strip(), mail.recipient) == (
        "Prüfung",
        "Grüße",
        ("admin@example.org",),
    )


def test_no_login_without_starttls_and_no_mail_without_login(replace):
    with smtplib.SMTP("mail.example.org", 587) as server:
        with pytest.raises(smtplib.SMTPNotSupportedError):
            server.login("scan", "secret")
        with pytest.raises(smtplib.SMTPSenderRefused):
            server.send_message(_message(), "scan@example.org", ["admin@example.org"])
        server.starttls()
        server.login("scan", "secret")
    assert replace.connections[0].starttls and replace.mails == []


def test_fault_and_rejected_login(replace):
    replace.fault = ConnectionRefusedError("Server weg")
    with pytest.raises(ConnectionRefusedError):
        smtplib.SMTP_SSL("mail.example.org", 465)
    replace.fault = None
    replace.reject = "Anmeldung abgelehnt"
    with smtplib.SMTP_SSL("mail.example.org", 465) as server:
        with pytest.raises(smtplib.SMTPAuthenticationError):
            server.login("scan", "wrong")
    assert len(replace.connections) == 1 and replace.mails == []
