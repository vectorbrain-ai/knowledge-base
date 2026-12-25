"""Add-on `telegram`, commands: create the read pointer, check the connection, look up
at Telegram, release — instead of administration in the browser.

Cases: release (no second entry); look up (also with an empty list, never answers, notes,
confirms nothing); "arbeitet gerade" is no success; check Telegram (name of the bot,
"Schlüssel abgelehnt", never the key); create (missing secret, newest mark, new bot "0:").
Against the Telegram stand-in.
"""

import json
import logging

import pytest

from tests.environment.telegram_replace import BOT_NAME, KEY
from tests.environment.telegram_world import BOSS, FOREIGN, ITEMS, T0, TelegramWorld
from vbkb.addons import telegram
from vbkb.addons.questions import state
from vbkb.addons.telegram import channel, cli
from vbkb.base import locks
from vbkb.config import write
from vbkb.storage import ledger


@pytest.fixture
def world(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=cli.__name__)
    world = TelegramWorld.create(tmp_path, monkeypatch)
    yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


def _lines(caplog, level: str | None = None) -> list[str]:
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == cli.__name__ and (level is None or r.levelname == level)
    ]


def _read_pointer(world: TelegramWorld) -> state.ReadPointer | None:
    book = ledger.open_ledger(
        world.locations.log_folder, addons=telegram.ADDON_TYPES, tables=telegram.TABLES
    )
    try:
        return state.read_pointer(book, telegram.TABLES[0])
    finally:
        ledger.close(book)


def _with(world: TelegramWorld, *arguments: str) -> list[str]:
    return [*arguments, "--config", str(world.locations.config)]


# --- vbkb telegram-read-pointer ------------------------------------------------------------------


def test_read_pointer_jumps_to_the_newest_message(world, caplog):
    """The newest message (by send time) becomes the read pointer; nothing confirmed."""
    world.telegram.text("old", date=T0, number=70)
    world.telegram.text("newest", date=T0 + 60, number=77)
    assert cli.read_pointer(_with(world)) == 0
    assert _read_pointer(world).mark == f"77:{T0 + 60}"
    (line,) = _lines(caplog)
    assert "angelegt" in line and f"77:{T0 + 60}" in line and "unbeantwortet" in line
    assert world.telegram.numbers == [70, 77]


def test_new_bot_starts_at_the_beginning(world):
    """Nobody has written yet → "0:"; every later message is new."""
    assert cli.read_pointer(_with(world)) == 0
    assert _read_pointer(world).mark == "0:"


def test_existing_read_pointer_stays_without_new(world, caplog):
    world.telegram.text("old", date=T0, number=4)
    cli.read_pointer(_with(world))
    world.telegram.text("new", date=T0 + 5, number=5)
    caplog.clear()
    assert cli.read_pointer(_with(world)) == 0
    assert _read_pointer(world).mark == f"4:{T0}"
    exists, how = _lines(caplog)
    assert "besteht schon" in exists and "--new" not in exists
    assert "vbkb telegram-read-pointer --new" in how
    assert cli.read_pointer(_with(world, "--new")) == 0
    assert _read_pointer(world).mark == f"5:{T0 + 5}"


def test_read_pointer_without_key_names_it(world, caplog):
    """`TELEGRAM_TOKEN` missing → message with name and channel, nothing created, nothing
    asked."""
    world.secrets({})
    assert cli.read_pointer(_with(world)) == 1
    assert _read_pointer(world) is None and world.telegram.queries == []
    (line,) = _lines(caplog, "ERROR")
    assert "TELEGRAM_TOKEN" in line and "telegram" in line


def test_read_pointer_with_empty_list_does_not_work(world, caplog):
    """Release first, then create the read pointer."""
    world.a_places({"telegram": {"whitelist": []}})
    assert cli.read_pointer(_with(world)) == 1
    assert "fehlt: telegram.whitelist" in _lines(caplog, "ERROR")[0]
    assert _lines(caplog, "ERROR")[0].startswith(
        "Kanal telegram ist nicht vollständig eingerichtet — "
    )
    assert "Channel" not in _lines(caplog, "ERROR")[0]


def test_incomplete_read_pointer_in_the_language_of_the_config(world, caplog):
    """The frame of the message comes from the add-on catalog; the reason inside stays English."""
    world.a_places({"language": "en", "telegram": {"whitelist": []}})
    assert cli.read_pointer(_with(world)) == 1
    (line,) = _lines(caplog, "ERROR")
    frame = telegram.WORDING.per_language["en"]["telegram.cli.incomplete"]
    assert line.startswith(frame.split("{reason}")[0])
    assert "missing: telegram.whitelist" in line


def test_read_pointer_waits_for_the_watcher(world, caplog):
    """If a watcher is working, "arbeitet gerade" (1)."""
    lock = locks.take(channel.lock_file(world.locations.work_dir))
    try:
        assert cli.read_pointer(_with(world)) == 1
        assert cli.look_up(_with(world)) == 1
        assert cli.release(_with(world, "telegram", "5555", "Neu")) == 1
    finally:
        locks.release(lock)
    assert all("arbeitet gerade" in z for z in _lines(caplog, "ERROR"))
    assert len(_lines(caplog, "ERROR")) == 3 and world.telegram.queries == []


def test_telegram_not_reachable(world, caplog):
    world.telegram.fetch_status = 500
    assert cli.read_pointer(_with(world)) == 1
    assert "HTTP 500" in _lines(caplog, "ERROR")[0]


# --- vbkb telegram-check -------------------------------------------------------------------------


def test_connection_check_names_the_bot(world, caplog):
    """Telegram answers with the name of the bot; nothing read, nothing confirmed."""
    world.telegram.text("located", date=T0)
    assert cli.channel_check(_with(world)) == 0
    assert f"@{BOT_NAME}" in _lines(caplog)[0]
    assert [a.method for a in world.telegram.queries] == ["getMe"]
    assert len(world.telegram.update) == 1


def test_connection_check_key_rejected(world, caplog):
    """401 → "Schlüssel des Bots abgelehnt"; the key never appears in the message."""
    world.secrets({"TELEGRAM_TOKEN": "1:falsch-geheim"})
    assert cli.channel_check(_with(world)) == 1
    (line,) = _lines(caplog, "ERROR")
    assert "Schlüssel des Bots abgelehnt" in line and "falsch-geheim" not in line


def test_connection_check_without_key(world, caplog):
    world.secrets({})
    assert cli.channel_check(_with(world)) == 1
    assert "TELEGRAM_TOKEN" in _lines(caplog, "ERROR")[0] and world.telegram.queries == []


# --- vbkb telegram-look-up -----------------------------------------------------------------------


def test_look_up_notes_unknown_senders_and_confirms_nothing(world, caplog):
    """ "Unbekannt: 9999 (@foreign)", in the memo list; the read pointer stays, nothing
    confirmed, nothing answered."""
    world.telegram.text("/start", from_=FOREIGN, name="foreign", date=T0)
    world.telegram.text("Stand?", from_=BOSS, date=T0 + 1)
    assert cli.look_up(_with(world)) == 0
    assert _lines(caplog)[0] == f"Unbekannt: {FOREIGN} (@foreign)"
    assert "1 unbekannte(r) Absender" in _lines(caplog)[-2]
    assert "vbkb release telegram" in _lines(caplog)[-1]
    (remember,) = state.unknown(world.locations.log_folder, "telegram")
    assert (remember.identifier, remember.name, remember.count) == (str(FOREIGN), "@foreign", 1)
    assert len(world.telegram.update) == 2 and world.telegram.sent == []
    assert world.telegram.methods("sendMessage") == [] and _read_pointer(world) is None


def test_look_up_with_empty_list(world, caplog):
    """The first user of the company — empty list, no read pointer; only the key must be there.
    Never answers."""
    world.a_places({"telegram": {"whitelist": []}})
    world.telegram.text("/start", from_=BOSS, name="boss", date=T0)
    assert cli.look_up(_with(world)) == 0
    assert _lines(caplog)[0] == f"Unbekannt: {BOSS} (@boss)"
    assert world.telegram.sent == []


def test_look_up_without_key(world, caplog):
    """Without a key it ends with its name."""
    world.secrets({})
    assert cli.look_up(_with(world)) == 1
    assert "TELEGRAM_TOKEN" in _lines(caplog, "ERROR")[0]


# --- vbkb release telegram <identifier> <name> ---------------------------------------------------


def test_release_puts_on_the_list_and_removes_from_the_memo_list(world, caplog):
    """Afterwards 4713 stands behind the existing entries on the list, is off the memo
    list, the message names both; the change log carries the reason. A second release
    creates no second entry."""
    state.unknown_remember(world.locations.log_folder, "telegram", "4713", "@new")
    state.unknown_remember(world.locations.log_folder, "telegram", str(FOREIGN), "@foreign")
    assert cli.release(_with(world, "telegram", "4713", "Neue Kollegin")) == 0
    items = world.locations.config_read()["telegram"]["whitelist"]
    assert items == [*ITEMS, {"identifier": "4713", "name": "Neue Kollegin"}]
    assert [u.identifier for u in state.unknown(world.locations.log_folder, "telegram")] == [
        str(FOREIGN)
    ]
    assert _lines(caplog)[-1] == "4713 (Neue Kollegin) freigeschaltet. Wirkt ab dem nächsten Lauf."
    log = world.locations.config.with_name(write.CHANGE_LOG).read_text("utf-8")
    assert "telegram.whitelist" in log and "release telegram 4713" in log
    assert world.locations.config.with_name("config.json.bak").exists()
    caplog.clear()
    assert cli.release(_with(world, "telegram", "4713", "Noch einmal")) == 0
    assert world.locations.config_read()["telegram"]["whitelist"] == items
    assert "schon auf der Liste" in _lines(caplog)[0]


def test_release_takes_effect_on_the_next_run(world):
    cli.release(_with(world, "telegram", "4713", "Neu"))
    access = channel.access(world.round(), world.secrets_file)
    assert {"identifier": "4713", "name": "Neu"} in [dict(e) for e in access.items]


@pytest.mark.parametrize(
    ("identifier", "name", "part"),
    [("@new", "Neu", "nur Ziffern"), ("-100", "Gruppe", "nur Ziffern"), ("4713", "  ", "Name")],
)
def test_release_with_wrong_input_writes_nothing(world, caplog, identifier, name, part):
    beforehand = world.locations.config.read_bytes()
    assert cli.release(_with(world, "telegram", identifier, name)) == 1
    assert part in _lines(caplog, "ERROR")[0]
    assert world.locations.config.read_bytes() == beforehand


def test_release_with_broken_config_writes_nothing(world, caplog):
    world.locations.config_raw('{"features": ')
    assert cli.release(_with(world, "telegram", "4713", "Neu")) == 1
    assert "nicht lesbar" in _lines(caplog, "ERROR")[0]


# --- Common --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("function", "arguments"),
    [
        (cli.read_pointer, ()),
        (cli.channel_check, ()),
        (cli.look_up, ()),
        (cli.release, ("telegram", "4713", "Neu")),
    ],
)
def test_addon_off_ends_with_message(world, caplog, function, arguments):
    """Channel off means not loaded: unknown via `vbkb`, a message when called by hand (1)."""
    world.a_places({"features": {"addons": ["questions"]}})
    assert function(_with(world, *arguments)) == 1
    assert "nicht in features.addons" in _lines(caplog, "ERROR")[0]
    assert world.telegram.queries == []


def test_message_in_the_language_of_the_config(world, caplog):
    """What the command reports in the terminal comes from the add-on catalog, in the language
    of the config."""
    world.a_places({"language": "en", "features": {"addons": ["questions"]}})
    assert cli.read_pointer(_with(world)) == 1
    english = telegram.WORDING.per_language["en"]["telegram.cli.not_enabled"]
    assert _lines(caplog, "ERROR") == [english.format(setting="features.addons")]


def test_argument_error_and_help(world, capsys):
    assert cli.read_pointer(["mail"]) == 2
    assert cli.release(["telegram", "4713"]) == 2
    assert cli.look_up(["--help"]) == 0
    assert "telegram-look-up" in capsys.readouterr().out


def test_no_command_names_the_key(world, caplog):
    world.telegram.fetch_status = 403
    cli.look_up(_with(world))
    cli.read_pointer(_with(world))
    assert all(KEY not in z for z in _lines(caplog))
    assert json.dumps(_lines(caplog)).count("HTTP 403") == 2
