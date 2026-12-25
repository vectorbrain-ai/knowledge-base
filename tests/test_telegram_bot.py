"""Add-on `telegram`, bot: HTTP via `urllib` against the Telegram stand-in — never the
real network.

The cases on the network call (key, deadline from the config, HTTPS base address) and on splitting
long replies; judging the status when sending (400/403 permanent, 429 fault) lives in the channel
and is tested there.
"""

import ssl
import urllib.error
import urllib.parse

import pytest

from tests.environment.telegram_replace import BOT_NAME, KEY, TelegramReplace
from vbkb import domain
from vbkb.addons.telegram import bot


@pytest.fixture
def telegram(monkeypatch):
    return TelegramReplace().insert(monkeypatch)


def _bot(deadline: float = 30) -> bot.Bot:
    return bot.Bot(KEY, deadline)


# --- Pieces (at most 4096 characters, preferably at line ends) --------------------------------


def test_short_text_stays_one_piece():
    assert bot.pieces("Wie ist der Stand?") == ["Wie ist der Stand?"]


def test_long_text_is_split_at_line_ends():
    lines = [f"Zeile {i:03d} " + "x" * 90 + "\n" for i in range(100)]
    text = "".join(lines)
    parts = bot.pieces(text)
    assert len(parts) > 1
    assert all(len(t) <= bot.PIECE for t in parts)
    assert all(t.endswith("\n") for t in parts)


def test_overlong_single_line_is_cut_hard():
    parts = bot.pieces("a" * 9000)
    assert [len(t) for t in parts] == [4096, 4096, 808]


@pytest.mark.parametrize("text", ["", "   ", "\n\n\t"])
def test_empty_text_gives_no_pieces(text):
    assert bot.pieces(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "a" * 5000,
        "kurz\n" + "b" * 4100 + "\nende",
        "".join(f"{i}\n" for i in range(3000)),
        "x" * 4095 + "\n" + "y" * 4096 + "\r\nz",
    ],
)
def test_no_character_is_lost_when_splitting(text):
    assert "".join(bot.pieces(text)) == text


def test_many_short_lines_keep_the_limit():
    parts = bot.pieces("ab\n" * 10000, limit=100)
    # Per piece 33 whole lines of 3 characters (99), so 304 pieces.
    assert all(len(t) <= 100 for t in parts) and len(parts) == 304


# --- Calls ---------------------------------------------------------------------------------------


def test_only_https_with_verified_certificate_and_deadline_from_the_setting(telegram):
    _bot(deadline=9).fetch()
    (query,) = telegram.queries
    assert query.address.startswith("https://api.telegram.org/bot")
    assert query.deadline == 9
    assert isinstance(query.context, ssl.SSLContext)
    assert query.context.verify_mode == ssl.CERT_REQUIRED and query.context.check_hostname
    with pytest.raises(ValueError, match="HTTPS"):
        bot.Bot(KEY, 30, base_address="http://api.telegram.org")


def test_key_goes_with_every_call(telegram):
    """A different key is rejected (401)."""
    telegram.text("hello")
    assert len(_bot().fetch()) == 1
    with pytest.raises(bot.TelegramError) as error:
        bot.Bot("1:falsch", 30).fetch()
    assert error.value.status == 401


def test_fetch_confirms_nothing_and_fetches_at_most_a_hundred(telegram):
    for i in range(120):
        telegram.text(f"Frage {i}")
    fetched = _bot().fetch()
    assert len(fetched) == 100 and [u["update_id"] for u in fetched] == list(range(1, 101))
    (query,) = telegram.methods("getUpdates")
    assert "offset" not in query.values and query.values["limit"] == 100
    assert len(telegram.update) == 120


def test_confirm_removes_everything_below(telegram):
    for i in range(5):
        telegram.text(f"Frage {i}")
    _bot().confirm(4)
    assert telegram.numbers == [4, 5]


def test_ok_true_returns_the_result_unchanged(telegram):
    assert _bot().i()["username"] == BOT_NAME


def test_ok_false_is_a_fault(telegram):
    """HTTP 200 with `ok: false` is
    environment."""
    telegram.send_ok_wrong = True
    with pytest.raises(bot.TelegramError, match="ok=false") as error:
        _bot().send("4711", "Antwort")
    assert isinstance(error.value, domain.Environment) and error.value.status is None


def test_http_error_carries_status_and_reason(telegram):
    telegram.send_status["4711"] = 403
    with pytest.raises(bot.TelegramError) as error:
        _bot().send("4711", "Antwort")
    assert error.value.status == 403 and "HTTP 403" in str(error.value)
    assert "blocked" in str(error.value)


def test_network_error_without_status_and_without_key(telegram):
    """If the key is in the error text (address), it is removed; the error type stays."""
    telegram.fetch_fault = urllib.error.URLError(
        f"kaputt bei https://api.telegram.org/bot{KEY}/getUpdates"
    )
    with pytest.raises(bot.TelegramError) as error:
        _bot().fetch()
    text = str(error.value)
    assert error.value.status is None and "URLError" in text
    assert KEY not in text and bot.ERASE in text
    # The address with the key is not attached to the error as its cause (history in the log).
    assert error.value.__cause__ is None and error.value.__suppress_context__


def test_timeout_is_a_fault(telegram):
    telegram.fetch_fault = TimeoutError("timed out")
    with pytest.raises(bot.TelegramError, match="TimeoutError"):
        _bot().fetch()


def test_send_goes_to_the_chat(telegram):
    """Exactly one `sendMessage` to the chat number with the text."""
    assert _bot().send("4711", "4711 läuft.") == 1
    assert telegram.sent == [("4711", "4711 läuft.")]


def test_long_reply_in_several_messages(telegram):
    """5000 characters → several messages, each at most 4096, together exactly the text."""
    text = "".join(f"Zeile {i}: " + "z" * 40 + "\n" for i in range(100))
    assert len(text) > 5000
    assert _bot().send("4711", text) > 1
    parts = telegram.sent_to("4711")
    assert all(len(t) <= 4096 for t in parts) and "".join(parts) == text


def test_empty_reply_sends_nothing(telegram):
    """A reply made of spaces does not go out."""
    assert _bot().send("4711", "   \n ") == 0
    assert telegram.methods("sendMessage") == []


def test_fetch_file(telegram):
    telegram.language(b"Ton", file="stimme-1")
    assert _bot().file("stimme-1") == b"Ton"
    assert [a.method for a in telegram.queries] == ["getFile", "file"]


def test_file_not_handed_out(telegram):
    telegram.language(b"Ton", file="stimme-1")
    telegram.file_status["stimme-1"] = 404
    with pytest.raises(bot.TelegramError) as error:
        _bot().file("stimme-1")
    assert error.value.status == 404


def test_bot_does_not_name_its_key():
    assert KEY not in repr(_bot())


@pytest.mark.parametrize("sign", ["\t", "\x7f", " ", "\\", "'", "ü", "%", "/", "?", "\u200b"])
def test_key_with_a_sign_no_key_has_is_never_sent(telegram, sign):
    """Python would name the address in its message, the key written in another way."""
    key = f"4711:Abcdefghij{sign}Klmnopqrst"
    for call in (lambda b: b.i(), lambda b: b.document("1", "a", b""), lambda b: b.file("a")):
        with pytest.raises(bot.TelegramError, match="key of the bot") as error:
            call(bot.Bot(key, 30))
        text = f"{error.value} {error.value!r}"
        assert "Abcdef" not in text and "Klmnop" not in text
        assert error.value.__cause__ is None and error.value.status is None
    assert telegram.queries == []


@pytest.mark.parametrize(
    "form",
    [
        KEY,
        urllib.parse.quote(KEY, safe=""),
        KEY.upper(),
        KEY[: len(KEY) - 5],
        KEY[6:],
        KEY[8:20],
        "".join(f"{sign}\n" if sign == ":" else sign for sign in KEY),
    ],
)
def test_no_part_of_the_key_in_a_message(telegram, form):
    telegram.fetch_fault = urllib.error.URLError(f"broken at <{form}> here")
    with pytest.raises(bot.TelegramError) as error:
        _bot().fetch()
    text = str(error.value).lower()
    secret = KEY.partition(":")[2].lower()
    parts = {secret[i : i + bot.PART] for i in range(len(secret) - bot.PART + 1)}
    assert not [part for part in parts if part in text]
    assert "broken at <" in text and "> here" in text


def test_file_path_that_is_no_address_is_a_fault(monkeypatch):
    """The path comes from Telegram; the error of Python would carry the address."""
    monkeypatch.setattr(bot.Bot, "_call", lambda *_: {"file_path": "voice/ü"})
    with pytest.raises(bot.TelegramError) as error:
        _bot().file("a")
    assert "Probe-Bot" not in str(error.value)
