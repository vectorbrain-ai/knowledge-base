"""The Telegram channel: the channel interface of `questions` on top of the bot.

- **Access for the watcher** (`access`): list of authorized persons from `telegram.whitelist`
  (identifier as text), no secret code (the identifier is assigned by Telegram), unknown
  senders are remembered; what the setup lacks (`gaps`: an entry without identifier,
  `TELEGRAM_TOKEN` — never a value).
- **Read pointer** (`Mark`): "number:send time" of the last settled message (send time in
  seconds, empty if none is known; beginning "0:"). New is what came after the send time of
  the read pointer, with equal send time after the number; without send time only after the
  number. So after a longer rest, when Telegram starts the numbers anew, the new messages
  arrive (warning `NEW_BEGIN`), and unconfirmed old ones of the previous sequence do not come
  twice. New ones come ordered by send time, with equal send time by number. If a message
  lacks the send time, it carries that of its predecessor. Every other form of the mark
  aborts loudly (`ValueError`).
- **Confirm only at the next run:** fetching confirms nothing. Afterwards the channel
  confirms what is already settled — everything under the smallest new number, without new
  ones everything seen.
- **What counts:** only single chats; text, or a voice message, a document or a photo of an
  authorized person. Group, edited message, sticker, location, an update without message, and
  voice message, document or photo of an unknown sender are unusable — silent, their mark
  advances; nothing of it is loaded.
- **Files** (document, photo in the largest version as `photo_<number>.jpg`) of an authorized
  person are loaded when fetching and placed in the intermediate folder via
  `watcher.file_put`, which arises with the channel and vanishes with it; the caption is the
  text. Error rule as with the voice message: 400/404 → "not retrievable", any other
  fault → `FETCH_ERROR`.
- **Voice messages**, all when fetching, before the first answer: too long
  (`telegram.language.max_duration_s`) → hint without download; Telegram permanently does not
  hand out the file (400, 404) → hint "not retrievable"; nothing recognized → hint; any other
  fault in the retrieval or the recognition → the message could not be fetched (waits until
  the deadline), with error type and without the key of the bot. Recognition is done via
  `detector` with the speech recognition (`language`, values from `telegram.language.*`) — if
  it is missing, that is an error of the message (`SpeechRecognitionMissing`), never silent.
- **Answer** (`_send`, only via `answer`, latch d): to the checked identifier as chat, in
  pieces. If Telegram rejects permanently (400 chat not found, 403 bot blocked), that is a
  `domain.UnitError` (skipped); everything else stays environment (wait until the deadline).
  Originals go after the text as a document (`sendDocument`) to the same chat; the size limit
  (`telegram.attachment_mb`) is passed by the access to the watcher.
- **Look up unknown** (`unknown`): whoever wrote by text message and is not on the list, once
  per identifier; confirms nothing, never answers.
"""

import dataclasses
import functools
import re
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.questions import channel, latch, watcher
from vbkb.addons.telegram import bot, language, wording
from vbkb.base import clock, log
from vbkb.config import secret_store

CHANNEL = "telegram"
DAEMON = f"channel_{CHANNEL}"
RUNNING = "running"

WHITELIST = "telegram.whitelist"
DEADLINE = "telegram.deadline_s"
MAX_DURATION = "telegram.language.max_duration_s"
LANGUAGE = "telegram.language.language"
MODEL = "telegram.language.model"
BEAM = "telegram.language.beam"
PAUSE_DETECT = "telegram.language.pause_detect"
ATTACHMENT_MB = "telegram.attachment_mb"

KEY = "TELEGRAM_TOKEN"
# Secret → key in the catalog of the add-on, what it is for.
SECRETS = {KEY: "telegram.secret.key"}

SINGLE_CHAT = "private"
NOT_RETRIEVABLE = frozenset({400, 404})
PERMANENT_REJECT = frozenset({400, 403})
BEGINNING = "0:"

_MARK = re.compile(r"(\d+):(\d*)\Z")

_log = log.logger(__name__)

# Recognizes the text of a voice message from its content; fails with a
# `language.DetectError`.
Detector = Callable[[bytes], str]


class DetectError(language.DetectError):
    """Failed recognition of a detector other than the speech recognition of the add-on (such as
    a replacement); the channel treats it like its error."""


def lock_file(work_dir: Path) -> Path:
    """The lock of the service in the work folder: `running\\channel_telegram.lock`; while a cycle
    holds it, no second one starts and no command that uses the channel."""
    return Path(work_dir) / RUNNING / f"{DAEMON}.lock"


# --- Setup ------------------------------------------------------------------------------------


def for_what() -> dict[str, str]:
    """Secret → what it is for, in the configured language (the keys in `SECRETS` are resolved
    only at the call)."""
    return {name: wording.text(key) for name, key in SECRETS.items()}


def gaps(round_: Any, secrets_file: Path | None) -> list[str]:
    """What the setup lacks, in fixed order: entries of the list without identifier, then the key
    of the bot (only name and location, never a value). A completely empty list is reported by
    the watcher itself."""
    missing = [
        wording.text("telegram.missing", setting=f"{WHITELIST}[{place}].identifier")
        for place, entry in enumerate(round_.value(WHITELIST))
        if not latch.identifier(entry["identifier"])
    ]
    return missing + missing_secrets(secrets_file)


def missing_secrets(secrets_file: Path | None) -> list[str]:
    """The missing secrets of the channel (only name and location, never a value), shown in the
    configured language; the error text of an unreadable secrets file (English, technical)
    stays as it is."""
    return [_secret_text(f) for f in secret_store.missing(secrets_file, for_what())]


def _secret_text(found: secret_store.Missing | str) -> str:
    if isinstance(found, str):
        return found
    if found.file is None:
        return wording.text(
            "telegram.secret_missing_without_file",
            name=found.name,
            for_what=found.for_what,
            setting=secret_store.KEY,
        )
    return wording.text(
        "telegram.secret_missing", name=found.name, for_what=found.for_what, file=found.file
    )


def bot_for(round_: Any, secrets_file: Path | None) -> bot.Bot:
    """The bot with the key from the secrets and the time limit of the config."""
    return bot.Bot(secret_store.value(secrets_file, KEY) or "", round_.value(DEADLINE))


def detector(round_: Any) -> Detector:
    """The speech recognition of the channel with the values of the config; loads nothing yet."""
    return language.Detect(
        language.Setting(
            language=round_.value(LANGUAGE),
            model=round_.value(MODEL),
            beam=round_.value(BEAM),
            pause_detect=round_.value(PAUSE_DETECT),
        )
    )


def access(round_: Any, secrets_file: Path | None) -> watcher.Access:
    """What the watcher needs about the channel. If the setup lacks something, no secret is
    read; the watcher then ends before fetching."""
    items = tuple(round_.value(WHITELIST))
    return watcher.Access(
        channel=CHANNEL,
        items=items,
        open=functools.partial(_open, round_, secrets_file, items),
        with_code=False,
        remember_unknown=True,
        gaps=tuple(gaps(round_, secrets_file)),
        attachment_mb=round_.value(ATTACHMENT_MB),
    )


@contextmanager
def _open(
    round_: Any, secrets_file: Path | None, items: Sequence[Mapping[str, Any]]
) -> Iterator["TelegramChannel"]:
    """Telegram needs no connection: the channel arises without talking to Telegram. Plus an
    intermediate folder for fetched files, which vanishes with the channel."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as intermediate_folder:
        yield TelegramChannel(
            items,
            bot_for(round_, secrets_file),
            detector=detector(round_),
            max_duration_s=round_.value(MAX_DURATION),
            intermediate_folder=Path(intermediate_folder),
        )


# --- Read pointer -----------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Mark:
    """A read pointer of the channel: number of the message at Telegram and its send time in
    seconds (`None`: none known)."""

    number: int
    send_time: int | None = None

    def text(self) -> str:
        return f"{self.number}:{'' if self.send_time is None else self.send_time}"

    def ordering(self) -> tuple[int, int]:
        return (-1 if self.send_time is None else self.send_time, self.number)


def pointer_read(text: str) -> Mark:
    """The read pointer from its text; empty means from the start. Every other form is
    `ValueError`."""
    if not text.strip():
        return Mark(number=0)
    hit = _MARK.match(text.strip())
    if hit is None:
        raise ValueError(wording.MARK_UNREADABLE.format(mark=text))
    number, send_time = hit.groups()
    return Mark(number=int(number), send_time=int(send_time) if send_time else None)


def is_new(mark: Mark, pointer: Mark) -> bool:
    """Did the message come after the read pointer? By send time, with equal send time by number;
    if a send time is missing, only by number."""
    if mark.send_time is None or pointer.send_time is None:
        return mark.number > pointer.number
    return mark.ordering() > pointer.ordering()


def _time_text(send_time: int | None) -> str:
    return "" if send_time is None else clock.time_fact(datetime.fromtimestamp(send_time))


@dataclasses.dataclass(frozen=True)
class _Update:
    """An update with its mark (send time, if need be that of the predecessor)."""

    mark: Mark
    raw: Mapping[str, Any]

    @property
    def message(self) -> Mapping[str, Any] | None:
        """The message of a single chat, otherwise none (group, edited, without message)."""
        message = self.raw.get("message")
        if not isinstance(message, Mapping):
            return None
        chat = message.get("chat")
        if not isinstance(chat, Mapping) or chat.get("type") != SINGLE_CHAT:
            return None
        return message


def _update(raw: Sequence[Mapping[str, Any]], beforehand: int | None) -> list[_Update]:
    """The updates by number, each with mark; if the send time is missing, that of the
    predecessor counts (at the start that of the read pointer)."""
    update = []
    for entry in sorted(raw, key=lambda u: u["update_id"]):
        send_time = _send_time(entry)
        beforehand = send_time if send_time is not None else beforehand
        update.append(_Update(mark=Mark(int(entry["update_id"]), beforehand), raw=entry))
    return update


def _send_time(entry: Mapping[str, Any]) -> int | None:
    for kind in ("message", "edited_message", "channel_post", "edited_channel_post"):
        message = entry.get(kind)
        if isinstance(message, Mapping) and isinstance(message.get("date"), int):
            return message["date"]
    return None


def _sender(message: Mapping[str, Any]) -> tuple[str, str]:
    """Identifier (the chat) and name (the @username, otherwise first and last name)."""
    chat = message["chat"]
    from_ = message.get("from") if isinstance(message.get("from"), Mapping) else chat
    user = from_.get("username")
    if isinstance(user, str) and user:
        name = f"@{user}"
    else:
        parts = (from_.get("first_name"), from_.get("last_name"))
        name = " ".join(t for t in parts if isinstance(t, str) and t)
    return str(chat["id"]), name


def _file(message: Mapping[str, Any], mark: Mark) -> tuple[str, str] | None:
    """Identifier and name of the file of a message: a document with its name, a photo in the
    largest version as `photo_<number>.jpg`; none if the message carries none."""
    document = message.get("document")
    if isinstance(document, Mapping) and isinstance(document.get("file_id"), str):
        name = document.get("file_name")
        return document["file_id"], name if isinstance(name, str) else ""
    editions = message.get("photo")
    if isinstance(editions, list):
        usable = [
            f for f in editions if isinstance(f, Mapping) and isinstance(f.get("file_id"), str)
        ]
        if usable:
            largest = max(usable, key=_surface)
            return largest["file_id"], f"photo_{mark.number}.jpg"
    return None


def _surface(edition: Mapping[str, Any]) -> int:
    width, height = edition.get("width"), edition.get("height")
    if isinstance(width, int) and isinstance(height, int):
        return width * height
    return 0


# --- Unknown ----------------------------------------------------------------------------------


def unknown(bot_: bot.Bot, items: Sequence[Mapping[str, Any]]) -> list[tuple[str, str]]:
    """Whoever wrote by text message in a single chat and is not on the list: identifier and name,
    once per identifier, in the order of their first message. Confirms nothing."""
    find: dict[str, str] = {}
    for update in _update(bot_.fetch(), None):
        message = update.message
        if message is None or not isinstance(message.get("text"), str):
            continue
        identifier, name = _sender(message)
        if not latch.on_list(identifier, items) and identifier not in find:
            find[identifier] = name
    return list(find.items())


# --- The channel ------------------------------------------------------------------------------


class TelegramChannel(channel.Channel):
    """The bot with the list of authorized persons, the speech recognition and the intermediate
    folder for fetched files (none: files cannot be placed, `ValueError`); dispatch only via
    `answer`."""

    def __init__(
        self,
        items: Sequence[Mapping[str, Any]],
        bot_: bot.Bot,
        *,
        detector: Detector,
        max_duration_s: float,
        intermediate_folder: Path | None = None,
    ) -> None:
        super().__init__(items)
        self._list = tuple(items)
        self._bot = bot_
        self._detector = detector
        self._max_duration_s = max_duration_s
        self._intermediate_folder = intermediate_folder

    def fetch(self, mark: str) -> list[watcher.Incoming]:
        pointer = pointer_read(mark)
        update = _update(self._bot.fetch(), pointer.send_time)
        new = [u for u in update if is_new(u.mark, pointer)]
        if pointer.send_time is not None and any(u.mark.number < pointer.number for u in new):
            smallest = min(u.mark.number for u in new)
            _log.warning(wording.NEW_BEGIN.format(old=pointer.number, new=smallest))
        self._done_confirm(update, new)
        new.sort(key=lambda u: u.mark.ordering())
        return [self._incoming(u) for u in new]

    def newest_mark(self) -> tuple[str, str]:
        update = _update(self._bot.fetch(), None)
        if not update:
            return BEGINNING, ""
        newest = max(update, key=lambda u: u.mark.ordering()).mark
        return newest.text(), _time_text(newest.send_time)

    def _done_confirm(self, update: list[_Update], new: list[_Update]) -> None:
        """Confirms what is already settled: everything under the smallest new number, without new
        ones everything seen. If there is nothing below, it is not called."""
        if not update:
            return
        if new:
            until = min(u.mark.number for u in new)
        else:
            until = max(u.mark.number for u in update) + 1
        if until > min(u.mark.number for u in update):
            self._bot.confirm(until)

    def _incoming(self, update: _Update) -> watcher.Incoming:
        mark = update.mark
        base = {"mark": mark.text(), "time": _time_text(mark.send_time)}
        message = update.message
        if message is None:
            return watcher.Incoming(**base, sender="", text="", type=watcher.Type.UNUSABLE)
        sender, name = _sender(message)
        if isinstance(message.get("text"), str):
            return watcher.Incoming(**base, sender=sender, text=message["text"], name=name)
        voice = message.get("voice") if isinstance(message.get("voice"), Mapping) else None
        file = _file(message, mark)
        if (voice is None and file is None) or not latch.on_list(sender, self._list):
            return watcher.Incoming(
                **base, sender=sender, text="", name=name, type=watcher.Type.UNUSABLE
            )
        if voice is not None:
            kind, text, reason = self._language(mark, voice)
            return watcher.Incoming(
                **base, sender=sender, text=text, name=name, type=kind, reason=reason
            )
        signature = message.get("caption")
        text = signature if isinstance(signature, str) else ""
        kind, reason, attachments = self._fetch(mark, *file)
        return watcher.Incoming(
            **base,
            sender=sender,
            text=text,
            name=name,
            type=kind,
            reason=reason,
            attachments=attachments,
        )

    def _fetch(
        self, mark: Mark, identifier: str, file_name: str
    ) -> tuple[watcher.Type, str, tuple[Path, ...]]:
        """Type, reason and the placed file of a document or photo of an authorized person."""
        if self._intermediate_folder is None:
            raise ValueError(wording.WITHOUT_INTERMEDIATE_FOLDER)
        try:
            data = self._bot.file(identifier)
        except bot.TelegramError as error:
            if error.status in NOT_RETRIEVABLE:
                return watcher.Type.NOT_RETRIEVABLE, "", ()
            reason = f"{type(error).__name__}: {log.error_text(error)}"
            _log.warning(wording.FILE_FETCH_ERROR.format(mark=mark.text(), reason=reason))
            return watcher.Type.FETCH_ERROR, reason, ()
        rel_path = watcher.file_put(self._intermediate_folder, mark.text(), 1, file_name, data)
        return watcher.Type.TEXT, "", (rel_path,)

    def _language(self, mark: Mark, voice: Mapping[str, Any]) -> tuple[watcher.Type, str, str]:
        """Type, recognized text and reason of a voice message of an authorized person."""
        duration = voice.get("duration")
        if isinstance(duration, (int, float)) and duration > self._max_duration_s:
            return watcher.Type.TOO_LONG, "", ""
        try:
            data = self._bot.file(str(voice.get("file_id", "")))
        except bot.TelegramError as error:
            if error.status in NOT_RETRIEVABLE:
                return watcher.Type.NOT_RETRIEVABLE, "", ""
            return self._fetch_error(mark, error)
        try:
            text = self._detector(data)
        except language.DetectError as error:
            return self._fetch_error(mark, error)
        if not text.strip():
            return watcher.Type.NOTHING_UNDERSTOOD, "", ""
        return watcher.Type.LANGUAGE, " ".join(text.split()), ""

    def _fetch_error(self, mark: Mark, error: Exception) -> tuple[watcher.Type, str, str]:
        reason = f"{type(error).__name__}: {log.error_text(error)}"
        _log.warning(wording.LANGUAGE_FETCH_ERROR.format(mark=mark.text(), reason=reason))
        return watcher.Type.FETCH_ERROR, "", reason

    def _send(self, target: str, text: str, reference: channel.Message) -> None:
        self._send_with_attachment(target, text, reference, ())

    def _send_with_attachment(
        self,
        target: str,
        text: str,
        reference: channel.Message,
        attachments: tuple[channel.Attachment, ...],
    ) -> None:
        """First the text, then each file as a document to the same chat."""
        try:
            self._bot.send(target, text)
            for attachment in attachments:
                self._bot.document(target, attachment.name, attachment.content)
        except bot.TelegramError as error:
            if error.status in PERMANENT_REJECT:
                raise domain.UnitError(log.error_text(error)) from error
            raise
