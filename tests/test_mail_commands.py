"""Add-on `mail`, commands: `vbkb mail-read-pointer [--new]` and `vbkb mail-check`
instead of "create read pointer" and "check connection" in the administration.

The connection check checks the certificate; the rules of creating (newest message, empty
mailbox, existing one only with `--new`, only with complete setup) and "working right now".
Against the replacement servers.
"""

import logging
import ssl

import pytest

from tests.environment.mail_world import ACCOUNT, SECRETS, T0, MailWorld
from vbkb.addons import mail
from vbkb.addons.mail import channel, cli
from vbkb.addons.questions import state
from vbkb.base import locks
from vbkb.storage import ledger


@pytest.fixture
def world(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=cli.__name__)
    world = MailWorld.create(tmp_path, monkeypatch)
    yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


def _lines(caplog, level: str | None = None) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == cli.__name__ and (level is None or r.levelname == level)
    ]


def _read_pointer(world: MailWorld) -> state.ReadPointer | None:
    book = ledger.open_ledger(
        world.locations.log_folder, addons=mail.ADDON_TYPES, tables=mail.TABLES
    )
    try:
        return state.read_pointer(book, mail.TABLES[0])
    finally:
        ledger.close(book)


def _command(function, world: MailWorld, *further: str) -> int:
    return function(["--config", str(world.locations.config), *further])


# --- vbkb mail-read-pointer ----------------------------------------------------------------------


def test_read_pointer_jumps_to_the_newest_mail(world, caplog):
    """Creating jumps to the newest mail; everything up to then stays unanswered.
    The message names the mark."""
    world.store(uid=4, incoming=T0)
    world.store(uid=7, incoming=T0 + 30)
    assert _command(cli.read_pointer, world) == 0
    assert _read_pointer(world).mark == f"7:555:{T0 + 30}"
    (line,) = _lines(caplog)
    assert "angelegt" in line and f"7:555:{T0 + 30}" in line and "unbeantwortet" in line
    assert world.imap.connections[0].only_read is True
    assert world.smtp.connections == []


def test_read_pointer_with_an_empty_mailbox_starts_at_zero(world):
    assert _command(cli.read_pointer, world) == 0
    assert _read_pointer(world).mark == "0:555:"


def test_existing_read_pointer_stays_without_new(world, caplog):
    """Recreating an existing one only works explicitly (`--new`)."""
    world.store(uid=4)
    _command(cli.read_pointer, world)
    world.store(uid=5, incoming=T0 + 5)
    caplog.clear()
    assert _command(cli.read_pointer, world) == 0
    assert _read_pointer(world).mark.startswith("4:")
    exists, how = _lines(caplog)
    assert "besteht schon" in exists and "--new" not in exists
    assert "vbkb mail-read-pointer --new" in how
    assert _command(cli.read_pointer, world, "--new") == 0
    assert _read_pointer(world).mark == f"5:555:{T0 + 5}"


def test_read_pointer_only_with_a_complete_setup(world, caplog):
    """Otherwise the message what is missing - nothing created, nothing
    connected."""
    world.secrets({k: v for k, v in SECRETS.items() if k != "GEHEIMCODE"})
    assert _command(cli.read_pointer, world) == 1
    assert _read_pointer(world) is None and world.imap.connections == []
    (line,) = _lines(caplog, "ERROR")
    assert "GEHEIMCODE" in line
    assert line.startswith("Kanal mail ist nicht vollständig eingerichtet — ")
    assert "Channel" not in line  # the sentence of the exception does not appear twice in it


def test_incomplete_read_pointer_in_the_language_of_the_config(world, caplog):
    """The frame of the message comes from the add-on catalog; the reason stays English in it."""
    world.a_places({"language": "en"})
    world.secrets({k: v for k, v in SECRETS.items() if k != "GEHEIMCODE"})
    assert _command(cli.read_pointer, world) == 1
    (line,) = _lines(caplog, "ERROR")
    frame = mail.WORDING.per_language["en"]["mail.cli.incomplete"]
    assert line.startswith(frame.split("{reason}")[0]) and "GEHEIMCODE" in line


def test_read_pointer_does_not_wait_for_a_running_watcher(world, caplog):
    """If a watcher is working (lock of the service), "try again in a minute";
    nothing created."""
    lock = locks.take(channel.lock_file(world.locations.work_dir))
    try:
        assert _command(cli.read_pointer, world) == 1
    finally:
        locks.release(lock)
    assert "arbeitet gerade" in _lines(caplog, "ERROR")[0]
    assert _read_pointer(world) is None


def test_read_pointer_with_an_unreachable_mailbox(world, caplog):
    world.imap.reject = "[AUTHENTICATIONFAILED] Anmeldung abgelehnt"
    assert _command(cli.read_pointer, world) == 1
    assert "Anmeldung abgelehnt" in _lines(caplog, "ERROR")[0]
    assert _read_pointer(world) is None


def test_command_of_a_switched_off_add_on_ends(world, caplog):
    """Frame, "channel off": if `mail` is not in `features.addons` of the named config, the
    command does nothing (via `vbkb` it would not even be known)."""
    world.a_places({"features": {"addons": ["questions"]}})
    assert _command(cli.read_pointer, world) == 1
    assert "features.addons" in _lines(caplog, "ERROR")[0]
    assert world.imap.connections == []


def test_message_in_the_language_of_the_config(world, caplog):
    """What the command reports in the terminal comes from the add-on catalog in the language of
    the config."""
    world.a_places({"language": "en", "features": {"addons": ["questions"]}})
    assert _command(cli.read_pointer, world) == 1
    english = mail.WORDING.per_language["en"]["mail.cli.not_enabled"]
    assert _lines(caplog, "ERROR") == [english.format(setting="features.addons")]


@pytest.mark.parametrize("arguments, expected", [(["telegram"], 2), (["mail"], 2), (["--help"], 0)])
def test_arguments(arguments, expected, capsys):
    assert cli.read_pointer(arguments) == expected
    assert cli.channel_check(arguments) == expected


# --- vbkb mail-check -----------------------------------------------------------------------------


def test_channel_check_logs_in_at_both_and_sends_nothing(world, caplog):
    """Check connection: inbox read-only, outbox without sending, both with checked certificate."""
    world.store(uid=3)
    assert _command(cli.channel_check, world) == 0
    (imap,) = world.imap.connections
    (smtp,) = world.smtp.connections
    for connection in (imap, smtp):
        assert isinstance(connection.context, ssl.SSLContext)
        assert connection.context.check_hostname
        assert connection.context.verify_mode is ssl.CERT_REQUIRED
    assert imap.only_read is True and imap.logout
    assert smtp.login == (ACCOUNT, SECRETS["SMTP_PASS"])
    assert world.smtp.mails == []
    assert world.imap.command_with("FETCH") == []
    incoming_mail, outgoing_mail = _lines(caplog, "INFO")
    assert "Posteingang imap.example.test" in incoming_mail and "INBOX" in incoming_mail
    assert "Postausgang smtp.example.test" in outgoing_mail and "nichts gesendet" in outgoing_mail
    assert all(value not in " ".join(_lines(caplog)) for value in SECRETS.values())


def test_channel_check_reports_each_side_on_its_own(world, caplog):
    world.imap.reject = "[AUTHENTICATIONFAILED] Anmeldung abgelehnt"
    assert _command(cli.channel_check, world) == 1
    assert "Posteingang" in _lines(caplog, "ERROR")[0]
    assert "Postausgang" in _lines(caplog, "INFO")[0]
    caplog.clear()
    world.imap.reject = None
    world.smtp.reject = "5.7.8 Anmeldung abgelehnt"
    assert _command(cli.channel_check, world) == 1
    assert "Postausgang" in _lines(caplog, "ERROR")[0]


def test_channel_check_needs_all_secrets(world, caplog):
    world.secrets({"IMAP_PASS": "x"})
    assert _command(cli.channel_check, world) == 1
    (line,) = _lines(caplog, "ERROR")
    assert "SMTP_PASS" in line and "GEHEIMCODE" in line
    assert world.imap.connections == [] and world.smtp.connections == []
