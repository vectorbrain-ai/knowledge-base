"""Replacement for Telegram: intercepts every request through `urllib.request.urlopen`, without a
network.

`insert` replaces `urllib.request.urlopen` for the duration of the test. The replacement knows
the key of the bot (`key`); every request with another one gets 401. It holds the waiting
updates like Telegram: `getUpdates` returns them ascending by number, at most `limit`; with
`offset` all below it count as confirmed and are gone. Answers have the form of the bot
interface (`{"ok": true, "result": …}`), errors come as `urllib.error.HTTPError` with a JSON
body (`{"ok": false, "error_code", "description"}`).

Messages are created with `text`, `language`, `photo`, `document`, `edit`, `group`,
`without_message`; a photo with `content` comes in two versions (small with other content, large
with `content`), without `content` in one that cannot be fetched. Each gets the next number
(or a fixed one), `new_begin(starting_at)` makes the numbers start over as after a long rest.

Fault points, changeable between two runs:
- `fetch_status` / `fetch_fault`: `getUpdates` fails with this HTTP status or error;
- `file_status` / `file_fault`: file id → status or error when fetching the file
  (`getFile`);
- `send_status`: chat → status for `sendMessage` (400, 403, 429 …), `send_ok_wrong`:
  `sendMessage` answers with HTTP 200 and `ok: false`.

Recorded are `queries` (method, values, deadline, SSL context, address) and
`sent` (chat, text).
"""

import dataclasses
import io
import json
import urllib.error
import urllib.request
from typing import Any

import pytest

KEY = "4711:Probe-Bot-Schluessel"
BOT_NAME = "test_bot"
REASON = "https://api.telegram.org"


@dataclasses.dataclass
class Query:
    method: str
    values: dict[str, Any]
    deadline: float | None
    context: object
    address: str


class _Answer(io.BytesIO):
    status = 200


def _http_error(address: str, status: int, description: str) -> urllib.error.HTTPError:
    body = json.dumps({"ok": False, "error_code": status, "description": description})
    return urllib.error.HTTPError(
        address, status, description, {}, io.BytesIO(body.encode("utf-8"))
    )


class TelegramReplace:
    def __init__(self, key: str = KEY) -> None:
        self.key = key
        self.update: list[dict[str, Any]] = []
        self.files: dict[str, bytes] = {}
        self.next = 1
        self.fetch_status: int | None = None
        self.fetch_fault: Exception | None = None
        self.file_status: dict[str, int] = {}
        self.file_fault: dict[str, Exception] = {}
        self.send_status: dict[str, int] = {}
        self.send_ok_wrong = False
        self.queries: list[Query] = []
        self.sent: list[tuple[str, str]] = []

    def insert(self, monkeypatch: pytest.MonkeyPatch) -> "TelegramReplace":
        monkeypatch.setattr(urllib.request, "urlopen", self._open)
        return self

    # --- Create messages --------------------------------------------------------------------

    def _update(self, content: dict[str, Any], number: int | None) -> int:
        if number is None:
            number = self.next
        self.next = max(self.next, number + 1)
        self.update.append({"update_id": number, **content})
        self.update.sort(key=lambda u: u["update_id"])
        return number

    @staticmethod
    def _message(from_: int, name: str, date: int | None, chat_kind: str = "private") -> dict:
        message: dict[str, Any] = {
            "message_id": 1,
            "from": {"id": from_, "is_bot": False, "first_name": name.title(), "username": name},
            "chat": {"id": from_ if chat_kind == "private" else -1000 - from_, "type": chat_kind},
        }
        if date is not None:
            message["date"] = date
        return message

    def text(
        self,
        text: str,
        *,
        from_: int = 4711,
        name: str = "boss",
        date: int | None = None,
        number: int | None = None,
    ) -> int:
        message = self._message(from_, name, date)
        message["text"] = text
        return self._update({"message": message}, number)

    def language(
        self,
        content: bytes = b"OggS-Ton",
        *,
        duration: int = 5,
        from_: int = 4711,
        name: str = "boss",
        date: int | None = None,
        number: int | None = None,
        file: str | None = None,
    ) -> int:
        identifier = file or f"stimme-{self.next if number is None else number}"
        self.files[identifier] = content
        message = self._message(from_, name, date)
        message["voice"] = {"file_id": identifier, "duration": duration, "mime_type": "audio/ogg"}
        return self._update({"message": message}, number)

    def photo(
        self,
        *,
        from_: int = 4711,
        date: int | None = None,
        signature: str = "",
        content: bytes | None = None,
        name: str = "boss",
    ) -> int:
        message = self._message(from_, name, date)
        if content is None:
            message["photo"] = [{"file_id": "foto-1", "width": 90, "height": 90}]
        else:
            small, large = f"foto-klein-{self.next}", f"foto-{self.next}"
            self.files[small] = b"small"
            self.files[large] = content
            message["photo"] = [
                {"file_id": small, "width": 90, "height": 90},
                {"file_id": large, "width": 1280, "height": 960},
            ]
        if signature:
            message["caption"] = signature
        return self._update({"message": message}, None)

    def document(
        self,
        content: bytes = b"%PDF-1.4 Probe",
        *,
        file_name: str = "vertrag.pdf",
        from_: int = 4711,
        name: str = "boss",
        date: int | None = None,
        signature: str = "",
        file: str | None = None,
    ) -> int:
        identifier = file or f"dokument-{self.next}"
        self.files[identifier] = content
        message = self._message(from_, name, date)
        message["document"] = {"file_id": identifier, "file_name": file_name}
        if signature:
            message["caption"] = signature
        return self._update({"message": message}, None)

    def edit(self, text: str, *, from_: int = 4711, date: int | None = None) -> int:
        message = self._message(from_, "boss", date)
        message["text"] = text
        message["edit_date"] = (date or 0) + 5
        return self._update({"edited_message": message}, None)

    def group(self, text: str, *, from_: int = 4711, date: int | None = None) -> int:
        message = self._message(from_, "boss", date, chat_kind="group")
        message["text"] = text
        return self._update({"message": message}, None)

    def without_message(self, number: int | None = None) -> int:
        return self._update({"my_chat_member": {"chat": {"id": 4711, "type": "private"}}}, number)

    def new_begin(self, starting_at: int) -> None:
        """Telegram starts the numbers over (after a long rest)."""
        self.next = starting_at

    @property
    def numbers(self) -> list[int]:
        return [u["update_id"] for u in self.update]

    def methods(self, name: str) -> list[Query]:
        return [a for a in self.queries if a.method == name]

    # --- Answers like the bot interface -----------------------------------------------------

    def _open(self, query, timeout=None, context=None):
        address = query.full_url if isinstance(query, urllib.request.Request) else query
        if not address.startswith(REASON + "/"):
            raise AssertionError(f"Telegram nur über {REASON}: {address}")
        rel_path = address[len(REASON) + 1 :]
        if rel_path.startswith("file/bot"):
            return self._file(address, rel_path, timeout, context)
        key, _, method = rel_path.removeprefix("bot").partition("/")
        data = query.data if isinstance(query, urllib.request.Request) else None
        values = json.loads(data.decode("utf-8")) if data else {}
        self.queries.append(Query(method, values, timeout, context, address))
        if key != self.key:
            raise _http_error(address, 401, "Unauthorized")
        if method == "sendMessage" and self.send_ok_wrong:
            return _Answer(json.dumps({"ok": False, "description": "nicht gesendet"}).encode())
        result = getattr(self, f"_{method}")(address, values)
        return _Answer(json.dumps({"ok": True, "result": result}).encode("utf-8"))

    def _getMe(self, address: str, values: dict) -> dict:  # noqa: N802 — Name der Methode
        return {"id": 1, "is_bot": True, "first_name": "Probe", "username": BOT_NAME}

    def _getUpdates(self, address: str, values: dict) -> list:  # noqa: N802
        if self.fetch_fault is not None:
            raise self.fetch_fault
        if self.fetch_status is not None:
            raise _http_error(address, self.fetch_status, "Forbidden")
        offset = values.get("offset")
        if offset is not None:
            self.update = [u for u in self.update if u["update_id"] >= offset]
        return self.update[: values.get("limit", 100)]

    def _getFile(self, address: str, values: dict) -> dict:  # noqa: N802
        identifier = values["file_id"]
        if identifier in self.file_fault:
            raise self.file_fault[identifier]
        if identifier in self.file_status:
            raise _http_error(address, self.file_status[identifier], "Bad Request: file")
        if identifier not in self.files:
            raise _http_error(address, 400, "Bad Request: invalid file_id")
        return {"file_id": identifier, "file_path": f"voice/{identifier}.oga"}

    def _sendMessage(self, address: str, values: dict) -> dict:  # noqa: N802
        chat = str(values["chat_id"])
        if chat in self.send_status:
            raise _http_error(address, self.send_status[chat], "Forbidden: bot was blocked")
        self.sent.append((chat, values["text"]))
        return {"message_id": len(self.sent), "chat": {"id": int(chat)}}

    def _file(self, address: str, rel_path: str, timeout, context):
        self.queries.append(Query("file", {}, timeout, context, address))
        key, _, remainder = rel_path.removeprefix("file/bot").partition("/")
        if key != self.key:
            raise _http_error(address, 401, "Unauthorized")
        identifier = remainder.removeprefix("voice/").removesuffix(".oga")
        return _Answer(self.files[identifier])

    def sent_to(self, chat: str) -> list[str]:
        return [text for target, text in self.sent if target == chat]
