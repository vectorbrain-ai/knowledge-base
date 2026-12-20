"""Add-on `telegram`, channel: read pointer, confirming, what counts, voice messages, reply
— against the Telegram stand-in, with a stand-in for speech recognition (never a real model).

The mark is "Nummer:Sendezeit" (start "0:" instead of "leer"), the fetch error is
the kind `FETCH_ERROR` of the inbox with a reason, "nicht baubar" means `TargetNotAllowed` or
`terms.UnitError`.
"""

import logging
import urllib.error

import pytest

from tests.environment.telegram_replace import KEY, TelegramReplace
from tests.environment.telegram_world import BOSS, FOREIGN, ITEMS, SECONDARY, T0, TelegramWorld
from vbkb import domain
from vbkb.addons.questions import channel as interface
from vbkb.addons.questions import watcher
from vbkb.addons.telegram import bot, channel

DAY = 24 * 3600
WEEK = 7 * DAY
Type = watcher.Type


class Detect:
    """Stand-in for speech recognition: gives a fixed text or fails; notes every call."""

    def __init__(self, text: str = "Wie ist der Stand bei 4711?", error: Exception | None = None):
        self.text = text
        self.error = error
        self.calls: list[bytes] = []

    def __call__(self, data: bytes) -> str:
        self.calls.append(data)
        if self.error is not None:
            raise self.error
        return self.text


@pytest.fixture
def telegram(monkeypatch):
    return TelegramReplace().insert(monkeypatch)


@pytest.fixture
def detect():
    return Detect()


@pytest.fixture
def open_channel(telegram, detect):
    return channel.TelegramChannel(ITEMS, bot.Bot(KEY, 30), detector=detect, max_duration_s=40)


def _offsets(telegram: TelegramReplace) -> list[int]:
    return [a.values["offset"] for a in telegram.methods("getUpdates") if "offset" in a.values]


# --- Message and mark ---------------------------------------------------------------------------


def test_update_becomes_a_message(telegram, open_channel):
    """The sender is the chat number, the mark is number and
    send time."""
    telegram.text("Stand 4711?", date=T0, number=17)
    (incoming,) = open_channel.fetch("0:")
    assert (incoming.sender, incoming.text, incoming.mark) == (str(BOSS), "Stand 4711?", f"17:{T0}")
    assert incoming.type is Type.TEXT and incoming.name == "@boss" and incoming.time
    assert incoming.reason == ""  # a text message has no fetch error


@pytest.mark.parametrize("mark", ["", "0:", f"10:{T0}"])
def test_fetch_confirms_nothing_before_looking(telegram, open_channel, mark):
    """The first fetch calls `getUpdates` without `offset`; if everything is new, nothing
    is confirmed."""
    telegram.text("one", date=T0 + 60, number=11)
    telegram.text("two", date=T0 + 70, number=12)
    assert len(open_channel.fetch(mark)) == 2
    assert "offset" not in telegram.methods("getUpdates")[0].values
    assert _offsets(telegram) == [] and telegram.numbers == [11, 12]


def test_new_number_sequence_after_rest_is_recognized_by_send_time(telegram, open_channel, caplog):
    """Read pointer 900 on day T, a week later 305 — the new message arrives, nothing
    new is confirmed, warning `READ_POINTER`."""
    caplog.set_level(logging.WARNING, logger=channel.__name__)
    telegram.text("wieder da", date=T0 + WEEK, number=305)
    (incoming,) = open_channel.fetch(f"900:{T0}")
    assert incoming.text == "wieder da" and incoming.mark == f"305:{T0 + WEEK}"
    assert _offsets(telegram) == []
    (line,) = [r.getMessage() for r in caplog.records if r.name == channel.__name__]
    assert "READ POINTER: Telegram has restarted its numbers" in line


def test_old_unconfirmed_of_the_previous_sequence_do_not_come_twice(telegram, open_channel):
    """Read pointer 305; Telegram holds 305, 306 and 900 (old sequence, older by date) —
    only 306 arrives, only what lies below 306 is confirmed."""
    telegram.text("alt beantwortet", date=T0, number=900)
    telegram.text("neu beantwortet", date=T0 + WEEK, number=305)
    telegram.text("neue Frage", date=T0 + WEEK + 60, number=306)
    (incoming,) = open_channel.fetch(f"305:{T0 + WEEK}")
    assert incoming.mark == f"306:{T0 + WEEK + 60}"
    assert _offsets(telegram) == [306] and telegram.numbers == [306, 900]


def test_without_new_ones_everything_seen_is_confirmed(telegram, open_channel):
    """No new ones, Telegram holds 10 (read pointer) and 900 (old sequence) → confirmed
    up to 901."""
    telegram.text("old", date=T0 - WEEK, number=900)
    telegram.text("done", date=T0, number=10)
    assert open_channel.fetch(f"10:{T0}") == []
    assert _offsets(telegram) == [901] and telegram.numbers == []


def test_order_by_send_time_not_by_number(telegram, open_channel):
    """901 (old sequence, open) and 300 (new sequence, a week later) → first 901, then
    300."""
    telegram.text("alte Folge", date=T0 + 60, number=901)
    telegram.text("neue Folge", date=T0 + WEEK, number=300)
    marks = [e.mark for e in open_channel.fetch(f"900:{T0}")]
    assert marks == [f"901:{T0 + 60}", f"300:{T0 + WEEK}"]
    # The next run with the read pointer at 300 sees both as done.
    assert open_channel.fetch(f"300:{T0 + WEEK}") == []
    assert telegram.numbers == []


def test_several_updates_stay_ascending(telegram, open_channel):
    for i in range(5):
        telegram.text(f"Frage {i}", date=T0)
    assert [e.text for e in open_channel.fetch("0:")] == [f"Frage {i}" for i in range(5)]


def test_without_send_time_the_mark_carries_the_one_of_its_predecessor(telegram, open_channel):
    """An update without send time carries the one of
    its predecessor (at the start that of the read pointer); a read pointer without send
    time counts by number."""
    telegram.without_message(number=5)
    telegram.text("mit Zeit", date=T0 + 9, number=6)
    marks = [e.mark for e in open_channel.fetch("4:")]
    assert marks == ["5:", f"6:{T0 + 9}"]
    telegram.without_message(number=7)
    assert [e.mark for e in open_channel.fetch(f"6:{T0 + 9}")] == [f"7:{T0 + 9}"]


@pytest.mark.parametrize("mark", ["900", "abc", "9:x", "5:6:7", "-1:"])
def test_broken_mark_aborts_loudly(telegram, open_channel, mark):
    """Do not guess what was meant — a mark with only a number neither."""
    with pytest.raises(ValueError, match="unreadable"):
        open_channel.fetch(mark)
    assert telegram.queries == []


def test_newest_mark_carries_the_send_time_and_confirms_nothing(telegram, open_channel):
    """The youngest message by send time, not by
    number; no `offset`, the updates stay for the run."""
    telegram.text("neue Folge", date=T0 + WEEK, number=3)
    telegram.text("alte Folge", date=T0, number=900)
    mark, time_text = open_channel.newest_mark()
    assert mark == f"3:{T0 + WEEK}" and time_text
    assert _offsets(telegram) == [] and telegram.numbers == [3, 900]


def test_newest_mark_with_empty_inbox_is_the_start(telegram, open_channel):
    """The start "0:" (never empty); every later one
    is new."""
    assert open_channel.newest_mark() == ("0:", "")
    telegram.text("first", date=T0, number=1)
    assert len(open_channel.fetch("0:")) == 1


# --- What counts --------------------------------------------------------------------------------


def test_unusable_ones_come_devalued_with_a_mark(telegram, open_channel, detect):
    """Group, photo of an unknown sender (also with a caption), update without message,
    edited message and voice message of an unknown sender — each comes as unusable, the
    mark advances; none of it is downloaded. (The photo of an authorized sender has been
    a message with an attachment, see "Files".)"""
    telegram.group("Stand?", date=T0)
    telegram.photo(from_=FOREIGN, date=T0, signature="Stand?")
    telegram.without_message()
    telegram.edit("Stand?", date=T0)
    telegram.language(from_=FOREIGN, name="foreign", date=T0)
    incoming_items = open_channel.fetch("0:")
    assert [e.type for e in incoming_items] == [Type.UNUSABLE] * 5
    assert [e.mark.split(":")[0] for e in incoming_items] == ["1", "2", "3", "4", "5"]
    assert detect.calls == [] and telegram.methods("getFile") == []


def test_list_comes_from_its_own_field(tmp_path, monkeypatch):
    """The whitelist comes from the Telegram field, not from the mail whitelist; Telegram demands
    no secret code, also with a memo list."""
    world = TelegramWorld.create(tmp_path, monkeypatch)
    world.a_places({"features": {"addons": ["questions", "mail", "telegram"]}})
    world.a_places({"mail": {"whitelist": [{"identifier": "chef@beispiel.test", "name": "Chef"}]}})
    access = channel.access(world.round(), world.secrets_file)
    assert [e["identifier"] for e in access.items] == [str(BOSS), str(SECONDARY)]
    assert access.channel == "telegram" and access.with_code is False and access.secret_code == ""
    assert access.remember_unknown is True and access.gaps == ()


def test_opening_the_channel_does_not_talk_to_telegram(tmp_path, monkeypatch):
    """The channel is created with cleanup, without a call."""
    world = TelegramWorld.create(tmp_path, monkeypatch)
    access = channel.access(world.round(), world.secrets_file)
    with access.open() as open_channel:
        assert isinstance(open_channel, channel.TelegramChannel)
    assert world.telegram.queries == []


# --- Voice messages -----------------------------------------------------------------------------


def test_voice_message_of_an_authorized_sender_is_recognized(telegram, open_channel, detect):
    """Downloaded, recognized, the text is what was recognized (whitespace collapsed)."""
    detect.text = "  Wie ist der Stand\n bei 4711?  "
    telegram.language(b"Ton-1", duration=12, date=T0)
    (incoming,) = open_channel.fetch("0:")
    assert incoming.type is Type.LANGUAGE and incoming.text == "Wie ist der Stand bei 4711?"
    assert detect.calls == [b"Ton-1"]


def test_voice_message_of_an_unauthorized_sender_is_neither_downloaded_nor_recognized(
    telegram, open_channel, detect
):
    telegram.language(from_=FOREIGN, name="foreign", date=T0)
    (incoming,) = open_channel.fetch("0:")
    assert incoming.type is Type.UNUSABLE and incoming.sender == str(FOREIGN)
    assert detect.calls == [] and telegram.methods("getFile") == []


def test_text_message_never_calls_the_recognition(telegram, open_channel, detect):
    telegram.text("Stand?", date=T0)
    open_channel.fetch("0:")
    assert detect.calls == []


def test_too_long_voice_message_without_download(telegram, open_channel, detect):
    """Over 40 s → notice "zu lang", neither downloaded nor recognized."""
    telegram.language(duration=41, date=T0)
    (incoming,) = open_channel.fetch("0:")
    assert incoming.type is Type.TOO_LONG
    assert detect.calls == [] and telegram.methods("getFile") == []


def test_exactly_at_the_limit_is_still_recognized(telegram, open_channel, detect):
    telegram.language(duration=40, date=T0)
    (incoming,) = open_channel.fetch("0:")
    assert incoming.type is Type.LANGUAGE and len(detect.calls) == 1


def test_empty_result_means_nothing_understood(telegram, open_channel, detect):
    detect.text = "  \n "
    telegram.language(date=T0)
    (incoming,) = open_channel.fetch("0:")
    assert incoming.type is Type.NOTHING_UNDERSTOOD and incoming.text == ""


@pytest.mark.parametrize("status", [400, 404])
def test_file_permanently_unavailable_gives_the_notice(telegram, open_channel, detect, status):
    """400 or 404 → notice "nicht abrufbar"; the batch goes on, and so does the mark."""
    telegram.text("beforehand", date=T0)
    number = telegram.language(date=T0 + 1)
    telegram.text("afterwards", date=T0 + 2)
    telegram.file_status[f"stimme-{number}"] = status
    incoming_items = open_channel.fetch("0:")
    assert [e.type for e in incoming_items] == [Type.TEXT, Type.NOT_RETRIEVABLE, Type.TEXT]
    assert detect.calls == []


@pytest.mark.parametrize("status", [401, 403, 500])
def test_fault_while_fetching_holds_up_only_this_message(telegram, open_channel, status, caplog):
    """401, 403, 500 → no voice notice, but a fetch error on this message (with
    status, without key), the sender stays; the watcher then waits out the deadline."""
    caplog.set_level(logging.WARNING, logger=channel.__name__)
    number = telegram.language(date=T0)
    telegram.file_status[f"stimme-{number}"] = status
    (incoming,) = open_channel.fetch("0:")
    assert incoming.type is Type.FETCH_ERROR and incoming.sender == str(BOSS)
    assert f"HTTP {status}" in incoming.reason and KEY not in incoming.reason
    assert any("not evaluated" in r.getMessage() for r in caplog.records)


def test_recognition_error_does_not_topple_the_fetch(telegram, open_channel, detect):
    """If the recognition fails between two questions, all three come in order; the
    voice message with error type, sender, without text."""
    detect.error = channel.DetectError("Tondatei unlesbar")
    telegram.text("one", date=T0)
    telegram.language(date=T0 + 1)
    telegram.text("two", date=T0 + 2)
    one, voice, two = open_channel.fetch("0:")
    assert (one.text, two.text) == ("one", "two")
    assert voice.type is Type.FETCH_ERROR and voice.sender == str(BOSS) and voice.text == ""
    assert voice.reason == "DetectError: Tondatei unlesbar"


def test_missing_speech_recognition_is_a_loud_error(tmp_path, monkeypatch):
    """Without speech recognition the message carries "SpeechRecognitionMissing" — never
    silent."""
    world = TelegramWorld.create(tmp_path, monkeypatch)
    world.telegram.language(date=T0)
    with channel.access(world.round(), world.secrets_file).open() as open_channel:
        (incoming,) = open_channel.fetch("0:")
    assert incoming.type is Type.FETCH_ERROR and incoming.reason.startswith(
        "SpeechRecognitionMissing"
    )


def test_fetch_error_does_not_carry_the_key(telegram, open_channel):
    """The fetch fails with an address that contains the key — the error type is in
    the reason, the key never."""
    number = telegram.language(date=T0)
    telegram.file_fault[f"stimme-{number}"] = urllib.error.URLError(
        f"broken: https://api.telegram.org/file/bot{KEY}/voice"
    )
    (incoming,) = open_channel.fetch("0:")
    assert "URLError" in incoming.reason and KEY not in incoming.reason


def test_all_voice_messages_are_recognized_when_fetching(telegram, open_channel, detect):
    """All voice messages of a run right when fetching."""
    telegram.language(b"a", date=T0)
    telegram.text("dazwischen", date=T0 + 1)
    telegram.language(b"b", date=T0 + 2)
    open_channel.fetch("0:")
    assert detect.calls == [b"a", b"b"]


# --- Files (mobile upload) ----------------------------------------------------------------------


@pytest.fixture
def with_folder(telegram, detect, tmp_path):
    """The channel with a temp folder, as `_open` builds it."""
    folder = tmp_path / "between"
    folder.mkdir()
    return channel.TelegramChannel(
        ITEMS,
        bot.Bot(KEY, 30),
        detector=detect,
        max_duration_s=40,
        intermediate_folder=folder,
    )


def test_document_of_an_authorized_sender_is_fetched_and_put_down(telegram, with_folder, tmp_path):
    """A document with a caption: the text is the caption, the file lies with its name in
    the temp folder."""
    telegram.document(b"%PDF-1.4 Vertrag", signature="bitte zu 4711 ablegen", date=T0)
    (incoming,) = with_folder.fetch("0:")
    assert incoming.type is Type.TEXT and incoming.text == "bitte zu 4711 ablegen"
    (file,) = incoming.attachments
    assert file.name == "vertrag.pdf" and file.read_bytes() == b"%PDF-1.4 Vertrag"
    assert (tmp_path / "between") in file.parents


def test_photo_comes_in_largest_version_as_photo_number(telegram, with_folder):
    """Photo with caption (formerly unusable): the largest version as `photo_<number>.jpg`."""
    number = telegram.photo(date=T0, signature="zu 4711", content=b"JPEG-gross")
    (incoming,) = with_folder.fetch("0:")
    assert incoming.type is Type.TEXT and incoming.text == "zu 4711"
    (file,) = incoming.attachments
    assert file.name == f"photo_{number}.jpg" and file.read_bytes() == b"JPEG-gross"
    assert [a.values["file_id"] for a in telegram.methods("getFile")] == [f"foto-{number}"]


def test_file_of_an_unknown_sender_is_not_downloaded(telegram, with_folder):
    telegram.document(from_=FOREIGN, name="foreign", date=T0)
    telegram.photo(from_=FOREIGN, name="foreign", date=T0 + 1, content=b"JPEG")
    incoming_items = with_folder.fetch("0:")
    assert [e.type for e in incoming_items] == [Type.UNUSABLE] * 2
    assert all(e.attachments == () for e in incoming_items)
    assert telegram.methods("getFile") == []


@pytest.mark.parametrize("status", [400, 404])
def test_file_permanently_unavailable_means_not_retrievable(telegram, with_folder, status):
    """As with the voice message: 400/404 → notice "nicht abrufbar", no file."""
    telegram.document(date=T0, file="dok-weg")
    telegram.file_status["dok-weg"] = status
    (incoming,) = with_folder.fetch("0:")
    assert incoming.type is Type.NOT_RETRIEVABLE and incoming.attachments == ()


@pytest.mark.parametrize("status", [401, 403, 500])
def test_fault_while_fetching_a_file_is_a_fetch_error(telegram, with_folder, status, caplog):
    """Any other fault → fetch error with status, without key, and a line in the log."""
    caplog.set_level(logging.WARNING, logger=channel.__name__)
    telegram.document(date=T0, file="dok-kaputt")
    telegram.file_status["dok-kaputt"] = status
    (incoming,) = with_folder.fetch("0:")
    assert incoming.type is Type.FETCH_ERROR and incoming.attachments == ()
    assert f"HTTP {status}" in incoming.reason and KEY not in incoming.reason
    assert any("File mark=" in r.getMessage() for r in caplog.records)


def test_temp_folder_disappears_with_the_channel(tmp_path, monkeypatch):
    """`_open` puts the files into a temp folder that is gone on closing."""
    world = TelegramWorld.create(tmp_path, monkeypatch)
    world.telegram.document(b"%PDF-1.4", date=T0)
    with channel.access(world.round(), world.secrets_file).open() as open_channel:
        (incoming,) = open_channel.fetch("0:")
        (file,) = incoming.attachments
        assert file.read_bytes() == b"%PDF-1.4"
    assert not file.exists() and not file.parent.parent.exists()


# --- Reply --------------------------------------------------------------------------------------


def _reference(sender: int = BOSS) -> interface.Message:
    return interface.Message(mark=f"1:{T0}", sender=str(sender), text="Stand?")


def test_reply_goes_to_the_chat_number(telegram, open_channel):
    assert open_channel.answer(str(BOSS), "4711 läuft.", _reference()) == str(BOSS)
    assert telegram.sent == [(str(BOSS), "4711 läuft.")]


def test_no_sending_outside_the_list(telegram, open_channel):
    """A target outside the list — refused, nothing sent."""
    with pytest.raises(interface.TargetNotAllowed):
        open_channel.answer(str(FOREIGN), "Antwort", _reference(FOREIGN))
    assert telegram.queries == []


def test_reply_goes_to_the_verified_target(telegram, open_channel):
    """The question came from the first one, the verified target is the second — to
    the second."""
    open_channel.answer(f" {SECONDARY} ", "Antwort", _reference(BOSS))
    assert telegram.sent == [(str(SECONDARY), "Antwort")]


@pytest.mark.parametrize("status", [400, 403])
def test_permanently_rejected_is_a_unit_error(telegram, open_channel, status):
    """`sende_403_…`, `sende_400_…`: bot blocked, chat not found — skipped."""
    telegram.send_status[str(BOSS)] = status
    with pytest.raises(domain.UnitError):
        open_channel.answer(str(BOSS), "Antwort", _reference())


@pytest.mark.parametrize("status", [401, 429, 500])
def test_temporarily_rejected_stays_environment(telegram, open_channel, status):
    """`sende_429_bleibt_…`: rate limit, login, server — the message waits."""
    telegram.send_status[str(BOSS)] = status
    with pytest.raises(bot.TelegramError) as error:
        open_channel.answer(str(BOSS), "Antwort", _reference())
    assert not isinstance(error.value, domain.UnitError)
    assert isinstance(error.value, domain.Environment)


# --- Unknown senders ----------------------------------------------------------------------------


def test_unknown_only_strangers_once_each_without_confirming(telegram):
    """Only strangers by text message, with names, each identifier once; nothing confirmed."""
    telegram.text("/start", from_=FOREIGN, name="foreign", date=T0)
    telegram.text("Stand?", from_=BOSS, date=T0 + 1)
    telegram.text("noch mal", from_=FOREIGN, name="foreign", date=T0 + 2)
    telegram.language(from_=1234, name="sprecher", date=T0 + 3)
    telegram.group("hello", from_=5678, date=T0 + 4)
    assert channel.unknown(bot.Bot(KEY, 30), ITEMS) == [(str(FOREIGN), "@foreign")]
    assert _offsets(telegram) == [] and len(telegram.update) == 5
