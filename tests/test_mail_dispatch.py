"""Tests for `storage.mail_dispatch`: SMTP via the standard library, the password only from the
secrets file, never in a text.

Cases: SSL and STARTTLS, login, all recipients; a missing password names the name, never a
value; a server that is gone is an error of the dispatch.
Sending goes only to the SMTP replacement of the test environment.
"""

import dataclasses
import ssl

import pytest

from tests.environment.smtp_replace import SmtpReplace
from vbkb import domain
from vbkb.storage import mail_dispatch

PASSWORD = "Kenn-W0rt!"
PASSWORD_NAME = "STOERMELDUNG_SMTP_PASS"
RECIPIENT = ("admin@example.org", "vertretung@example.org")


@pytest.fixture
def replace(monkeypatch) -> SmtpReplace:
    return SmtpReplace().insert(monkeypatch)


@pytest.fixture
def secrets_file(tmp_path):
    file = tmp_path / "secret" / "geheimnisse.txt"
    file.parent.mkdir()
    file.write_text(f"ANDERES=nicht-dieses\n{PASSWORD_NAME}={PASSWORD}\n", encoding="utf-8")
    return file


@pytest.fixture
def account(secrets_file) -> mail_dispatch.Account:
    return mail_dispatch.Account(
        host="mail.example.org",
        port=465,
        encryption="ssl",
        user="scan@example.org",
        sender="",
        deadline_s=30,
        secrets_file=secrets_file,
        password_name=PASSWORD_NAME,
        purpose="mail account for fault alerts",
    )


def _send(account, recipient=RECIPIENT):
    mail_dispatch.send(account, recipient, "Prüfung – Störung", "Grüße vom Scan-Rechner\n")


def test_ssl_on_port_465_logs_in_and_sends_to_all(replace, account):
    """Port 465 with `ssl` connects encrypted right away (checked certificate), logs in with
    user and password from the secrets file and sends to all recipients."""
    _send(account)
    (connection,) = replace.connections
    assert (connection.type, connection.host, connection.port) == ("ssl", "mail.example.org", 465)
    assert not connection.starttls
    assert isinstance(connection.context, ssl.SSLContext)
    assert connection.context.check_hostname
    assert connection.context.verify_mode is ssl.CERT_REQUIRED
    assert connection.login == ("scan@example.org", PASSWORD)
    assert connection.deadline == 30
    (mail,) = replace.mails
    assert mail.recipient == RECIPIENT
    assert mail.enabled == "admin@example.org, vertretung@example.org"
    assert mail.sender == mail.from_ == "scan@example.org"
    assert mail.subject == "Prüfung – Störung"
    assert mail.text == "Grüße vom Scan-Rechner\n"


def test_starttls_on_port_587_connect_first_then_encrypt(replace, account):
    """With `starttls` first connect unencrypted, then encrypt, then log in."""
    _send(dataclasses.replace(account, port=587, encryption="starttls"))
    (connection,) = replace.connections
    assert (connection.type, connection.port, connection.starttls) == ("clear", 587, True)
    assert isinstance(connection.context, ssl.SSLContext)
    assert connection.login == ("scan@example.org", PASSWORD)
    assert len(replace.mails) == 1


def test_own_sender(replace, account):
    _send(dataclasses.replace(account, sender="stoerung@example.org"))
    assert replace.mails[0].from_ == replace.mails[0].sender == "stoerung@example.org"


def test_unreadable_secrets_file_gives_only_the_cause(replace, account, tmp_path):
    """The reason for an unreadable secrets file is just its cause — no "Password missing —"
    in front, as the password is not known to be missing."""
    location = tmp_path / "kaputt.txt"
    location.write_bytes(b"\xff\xfe\x00\xd8=")
    with pytest.raises(mail_dispatch.NotSend) as error:
        _send(dataclasses.replace(account, secrets_file=location))
    assert str(error.value).startswith("The secrets file ")
    assert not str(error.value).startswith("Password missing")


@pytest.mark.parametrize("file", ["without_entry", "none_file", "not_enter"])
def test_without_password_names_the_name_never_a_value(replace, account, tmp_path, file):
    """If the password is missing, the error clearly says `STOERMELDUNG_SMTP_PASS`, never a
    value; no connection is made at all."""
    location = {
        "without_entry": tmp_path / "andere.txt",
        "none_file": tmp_path / "fehlt.txt",
        "not_enter": None,
    }[file]
    if file == "without_entry":
        location.write_text("ANDERES=nicht-dieses\n", encoding="utf-8")
    with pytest.raises(mail_dispatch.NotSend) as error:
        _send(dataclasses.replace(account, secrets_file=location))
    assert PASSWORD_NAME in str(error.value)
    assert str(error.value).startswith(f"Password missing — Secret {PASSWORD_NAME} is missing")
    assert "Geheimnis" not in str(error.value)
    assert "nicht-dieses" not in str(error.value)
    assert replace.connections == []


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        (ConnectionRefusedError("Server weg"), "Server weg"),
        (TimeoutError(10060, "Netz weg"), "Netz weg"),
    ],
)
def test_server_not_reachable_is_not_sent(replace, account, fault, reason):
    """If the mail server is gone, the dispatch fails with the reason; that is environment,
    not a program error, and the text does not name the password."""
    replace.fault = fault
    with pytest.raises(mail_dispatch.NotSend) as error:
        _send(account)
    assert str(error.value) == reason
    assert isinstance(error.value, domain.Environment)
    assert PASSWORD not in str(error.value)
    assert replace.mails == []


def test_rejected_login_names_the_answer_of_the_server(replace, account):
    replace.reject = "Anmeldung abgelehnt"
    with pytest.raises(mail_dispatch.NotSend, match=r"\AAnmeldung abgelehnt\Z") as error:
        _send(account)
    assert PASSWORD not in str(error.value)


@pytest.mark.parametrize(
    ("different", "reason"),
    [
        ({"host": ""}, "Mail server missing"),
        ({"user": ""}, "Login name missing"),
    ],
)
def test_missing_detail_of_the_account(replace, account, different, reason):
    with pytest.raises(mail_dispatch.NotSend, match=reason):
        _send(dataclasses.replace(account, **different))
    assert replace.connections == []


def test_without_recipient_no_connection_is_made(replace, account):
    with pytest.raises(mail_dispatch.NotSend, match="No recipients"):
        _send(account, recipient=())
    assert replace.connections == []


def test_unreadable_secrets_file_is_not_send(replace, account, tmp_path):
    """An unreadable secrets file means `NotSend`, not `RunImpossible`."""
    folder = tmp_path / "folder_instead_of_file"
    folder.mkdir()
    with pytest.raises(mail_dispatch.NotSend):
        _send(dataclasses.replace(account, secrets_file=folder))
