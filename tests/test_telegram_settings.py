"""Add-on `telegram` at the extension point: `NEED`, add-on type, table, keys, check,
daemon, commands.

The keys are in the config itself
under `telegram.*` (no module file, no `enabled`), what is missing is reported by `check` for
`vbkb check` and by the watcher before fetching; a missing token says so clearly.
"""

import json
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment.telegram_replace import KEY
from tests.environment.telegram_world import ITEMS, TelegramWorld
from vbkb import domain
from vbkb.addons import questions, telegram
from vbkb.addons.questions import latch, state, watcher
from vbkb.addons.telegram import bot, channel, language
from vbkb.base import catalog
from vbkb.config import module_directory, settings
from vbkb.storage import ledger
from vbkb.tasks import overall_check


@pytest.fixture
def world(tmp_path, monkeypatch):
    world = TelegramWorld.create(tmp_path, monkeypatch)
    yield world
    ledger.close(ledger.open_ledger(world.locations.log_folder))


@pytest.fixture(autouse=True)
def speech_recognition_present(monkeypatch):
    """The check reports a missing speech recognition; the cases here assume it is
    installed, the dedicated case below takes it away."""
    monkeypatch.setattr(language, "library_present", lambda: True)


def test_missing_speech_recognition_is_reported(world, monkeypatch):
    """If the library is missing, `check` reports it together with the command to set it up."""
    _read_pointer_create(world)
    monkeypatch.setattr(language, "library_present", lambda: False)
    (text,) = _texts(world)
    assert "Spracherkennung nicht installiert" in text and "uv sync --extra telegram" in text


def test_check_in_english(world, monkeypatch):
    """The messages of the check are in the catalog of the add-on, in the configured
    language."""
    monkeypatch.setattr(language, "library_present", lambda: False)
    world.secrets({})
    world.locations.config_change({"language": "en"})
    texts = _texts(world)
    assert any("(key of the bot for questions by Telegram)" in t for t in texts)
    assert any(
        t.startswith("Secret TELEGRAM_TOKEN is missing from the secrets file ") for t in texts
    )
    assert any(
        t.startswith("Telegram channel: read pointer missing — create it with: ") for t in texts
    )
    assert any("speech recognition not installed" in t for t in texts)


def test_key_of_the_bot_is_resolved_at_the_call():
    assert channel.SECRETS == {"TELEGRAM_TOKEN": "telegram.secret.key"}
    assert channel.for_what() == {"TELEGRAM_TOKEN": "Schlüssel des Bots der Fragen per Telegram"}
    catalog.use("en")
    assert channel.for_what() == {"TELEGRAM_TOKEN": "key of the bot for questions by Telegram"}


def _texts(world: TelegramWorld) -> list[str]:
    return [b.text for b in telegram.check(world.round(), world.secrets_file)]


def _read_pointer_create(world: TelegramWorld) -> None:
    book = ledger.open_ledger(
        world.locations.log_folder, addons=telegram.ADDON_TYPES, tables=telegram.TABLES
    )
    try:
        state.read_pointer_set(book, telegram.TABLES[0], "0:")
    finally:
        ledger.close(book)


# --- What the add-on brings along ---------------------------------------------------------------


def test_addon_brings_along_the_fixed_names(tmp_path):
    assert telegram.ADDON == channel.CHANNEL == "telegram"
    assert telegram.NEED == (questions.ADDON,)
    assert telegram.ADDON_TYPES == (state.message_type("telegram"),)
    assert telegram.ADDON_TYPES[0].name == "telegram_message"
    assert not telegram.ADDON_TYPES[0].with_dossier
    assert telegram.TABLES == (state.read_pointer_table("telegram"),)
    assert telegram.TABLES[0].name == "telegram_read_pointer"
    assert set(telegram.COMMANDS) == {
        "telegram-check",
        "telegram-read-pointer",
        "telegram-look-up",
        "release",
    }
    (daemon,) = telegram.daemons(tmp_path)
    assert (daemon.name, daemon.addon, daemon.module) == (
        "channel_telegram",
        "telegram",
        "vbkb.addons.telegram.daemon",
    )
    assert daemon.lock == tmp_path / "running" / "channel_telegram.lock"
    assert not (tmp_path / "running").exists()


def test_keys_and_defaults():
    """Without `enabled`: list required (empty), deadline 30 s, speech recognition (40 s, de,
    large-v3-turbo, 5, pause detection on)."""
    defaults = {e.key: e.default for e in telegram.SETTINGS}
    assert defaults == {
        "telegram.whitelist": [],
        "telegram.deadline_s": 30,
        "telegram.language.max_duration_s": 40,
        "telegram.language.language": "de",
        "telegram.language.model": "large-v3-turbo",
        "telegram.language.beam": 5,
        "telegram.language.pause_detect": True,
        "telegram.attachment_mb": 50,
    }
    (items,) = [e for e in telegram.SETTINGS if e.key == "telegram.whitelist"]
    assert items.type == "object"
    assert [(f.key, f.type) for f in items.fields] == [("identifier", "text"), ("name", "text")]
    assert all(telegram.WORDING.has(f"config.{e.key}") for e in telegram.SETTINGS)


def test_values_are_read(world):
    """Key from the secrets file, list of objects,
    defaults (30 s, 40 s) — as the channel gets them."""
    round_ = world.round()
    access = channel.access(round_, world.secrets_file)
    assert list(access.items) == ITEMS and access.gaps == ()
    assert (round_.value(channel.DEADLINE), round_.value(channel.MAX_DURATION)) == (30, 40)
    with access.open() as open_:
        open_.newest_mark()
    (query,) = world.telegram.queries
    assert KEY in query.address and query.deadline == 30


def test_values_from_the_config(world):
    """Deadline and longest voice message can be overridden (9
    s, 12 s)."""
    world.a_places({"telegram": {"deadline_s": 9, "language": {"max_duration_s": 12}}})
    round_ = world.round()
    assert (round_.value(channel.DEADLINE), round_.value(channel.MAX_DURATION)) == (9, 12)
    world.telegram.language(duration=13, date=1)
    with channel.access(round_, world.secrets_file).open() as open_:
        (incoming,) = open_.fetch("0:")
    assert incoming.type is watcher.Type.TOO_LONG
    assert world.telegram.queries[0].deadline == 9


def test_identifiers_are_trimmed_entries_without_identifier_are_named(world):
    """As for mail: whitespace
    around the identifier does not count; an entry without an identifier is named with
    its location instead of being silently skipped."""
    world.a_places(
        {"telegram": {"whitelist": [{"identifier": " 4711 ", "name": "Chef"}, {"name": "Leer"}]}}
    )
    access = channel.access(world.round(), world.secrets_file)
    assert access.gaps == ("missing: telegram.whitelist[1].identifier",)
    assert world.round().value(channel.WHITELIST)[0]["identifier"] == " 4711 "
    assert latch.on_list("4711", access.items)


def test_identifier_as_a_number_makes_the_config_unreadable(world):
    """The identifier as text; as a number the channel does not run —
    the config names the place."""
    world.a_places({"telegram": {"whitelist": [{"identifier": 4711, "name": "Chef"}]}})
    with pytest.raises(domain.RunImpossible, match=r"telegram\.whitelist\[0\]"):
        world.round()


def test_list_of_bare_identifiers_does_not_run(world):
    """A list of identifiers only, without `{…}` — there is only the one
    format."""
    world.a_places({"telegram": {"whitelist": ["4711"]}})
    with pytest.raises(domain.RunImpossible, match=r"telegram\.whitelist\[0\]"):
        world.round()


def test_directory_accepts_the_add_on_with_questions(world):
    _, directory = module_directory.read(settings.start(world.locations.config))
    assert [p.name for p in directory.addons] == ["questions", "telegram"]
    assert directory.findings == ()
    assert [d.name for d in directory.daemons] == ["channel_telegram"]


def test_with_mail_both_run(world):
    """Both channels on: neither drops out, one daemon each."""
    world.a_places({"features": {"addons": ["questions", "mail", "telegram"]}})
    _, directory = module_directory.read(settings.start(world.locations.config))
    assert [p.name for p in directory.addons] == ["questions", "mail", "telegram"]
    assert directory.findings == ()
    assert [d.name for d in directory.daemons] == ["channel_mail", "channel_telegram"]


def test_without_questions_telegram_drops_out(world):
    """`telegram` without `questions` in `features.addons` does not run."""
    world.a_places({"features": {"addons": ["telegram"]}})
    _, directory = module_directory.read(settings.start(world.locations.config))
    assert directory.addons == () and directory.daemons == ()
    (finding,) = directory.findings
    assert "Add-on telegram needs the add-on questions" in finding.text


# --- Check --------------------------------------------------------------------------------------


def test_fully_set_up_without_finding(world):
    _read_pointer_create(world)
    assert _texts(world) == []


def test_missing_key_reports_itself_clearly(world):
    """Without `TELEGRAM_TOKEN` the channel does not
    run, and the message says so — in the check, at the watcher (before fetching) and when
    creating."""
    _read_pointer_create(world)
    world.secrets({})
    (text,) = _texts(world)
    assert text.startswith("Geheimnis TELEGRAM_TOKEN fehlt") and str(world.secrets_file) in text
    book = ledger.open_ledger(
        world.locations.log_folder, addons=telegram.ADDON_TYPES, tables=telegram.TABLES
    )
    try:
        access = channel.access(world.round(), world.secrets_file)
        balance = watcher.cycle(
            access, watcher.Context(round=world.round(), book=book, connector=None)
        )
        assert "TELEGRAM_TOKEN" in balance.abort and "[telegram]" in balance.abort
        with pytest.raises(watcher.Incomplete, match="TELEGRAM_TOKEN"):
            watcher.create_read_pointer(access, book, new=True)
    finally:
        ledger.close(book)
    assert world.telegram.queries == []


def test_empty_list_and_read_pointer_are_named(tmp_path):
    """Only switched on, nothing else → key, list, read pointer together with the command."""
    locations = test_locations.fresh_locations(
        tmp_path / "empty",
        config={"ai": {"connector": ""}, "features": {"addons": ["questions", "telegram"]}},
        example=False,
    )
    round_ = module_directory.for_round(settings.start(locations.config))
    findings = telegram.check(round_, None)
    texts = [b.text for b in findings]
    assert texts[0].startswith("Geheimnis TELEGRAM_TOKEN fehlt")
    assert texts[1] == "missing: telegram.whitelist"
    assert "vbkb telegram-read-pointer" in texts[2] and len(texts) == 3
    assert {b.severity for b in findings} == {domain.Severity.FAULT}
    assert not (locations.log_folder / ledger.FILE_NAME).exists()


def test_secrets_file_not_in_utf8_is_a_message(world):
    _read_pointer_create(world)
    world.secrets_file.write_bytes("TELEGRAM_TOKEN=Ä\n".encode("utf-16"))
    (text,) = _texts(world)
    assert "UTF-8" in text


def test_check_never_names_the_key_and_creates_no_ledger(world):
    texts = _texts(world)
    assert all(KEY not in t for t in texts)
    assert not (world.locations.log_folder / ledger.FILE_NAME).exists()


def test_overall_check_calls_the_check_of_the_add_on(world):
    _read_pointer_create(world)
    world.secrets({})
    texts = [b.text for b in overall_check.check(world.locations.config, programs={})]
    assert any(t.startswith("Geheimnis TELEGRAM_TOKEN fehlt") for t in texts)
    assert not any("vbkb telegram-read-pointer" in t for t in texts)


def test_key_of_the_bot_is_not_a_key_of_the_config():
    """The key of the bot is only in the secrets file."""
    names = json.dumps([e.key.lower() for e in telegram.SETTINGS])
    assert set(channel.SECRETS) == {"TELEGRAM_TOKEN"}
    assert "token" not in names and "secret" not in names


def test_addon_knows_no_connector():
    """No add-on knows `claude`, model names of the AI or its login. (`TELEGRAM_TOKEN` is
    the key of the bot, not a login of the AI.)"""
    for file in Path(telegram.__file__).parent.glob("*.py"):
        text = file.read_text(encoding="utf-8").lower()
        for word in ("claude", "sonnet", "opus", "anthropic", "oauth"):
            assert word not in text, (file.name, word)


def test_base_address_is_https():
    assert bot.BASE_ADDRESS.startswith("https://")
