"""The bot of the Telegram channel: HTTP via the standard library, encrypted only, without a
permanent connection.

- **Only via HTTPS** to the fixed address of Telegram, with a checked certificate and the
  time limit from the setting (`telegram.deadline_s`) per call. Every call is its own request.
- **Fetch** (`fetch`): the waiting messages, at most 100 per poll (limit of Telegram),
  **without** confirming anything. **Confirm** (`confirm`) is a call of its own: afterwards
  Telegram no longer hands out anything under the given number. When to confirm is decided
  by the channel.
- **Send** (`send`): plain text in pieces of at most 4096 characters, preferably at line
  ends (`pieces`); a piece of only whitespace does not go out, an empty text not at all.
- **Document** (`document`): send a file (an original) to a chat, as a form.
- **File** (`file`): fetch a file of the bot (voice message) via its identifier.
- **Who I am** (`i`): query the bot without reading anything (check the connection).

If a call fails (network, time limit, answer with HTTP error, `ok: false`, no readable
answer), it is a `TelegramError`, an environment with the HTTP status (`None` without answer).
How a status is to be judged (when sending 400/403 permanent, when fetching everything
environment) is decided by the channel. The message names call, error type and reason, **never
the key of the bot**, which is in every address: a key with a sign that no key has is not sent at
all, because Python would write it differently in its message, and every piece of the key from
`PART` signs on is taken out of every text.
"""

import http.client
import json
import re
import ssl
import urllib.error
import urllib.request
import uuid
from typing import Any

from vbkb import domain
from vbkb.base import log

BASE_ADDRESS = "https://api.telegram.org"
AT_MOST = 100
PIECE = 4096
ERASE = "***"
# From this length on a piece of the key is taken out of every message.
PART = 6
# The signs of a key at Telegram; except for the colon none of them is written differently in an
# address or in a message of Python.
KEY_SIGNS = re.compile(r"[A-Za-z0-9:_-]*")


class TelegramError(domain.Environment):
    """A call to Telegram has failed; `status` is the HTTP status (none: no answer, such as
    network or time limit)."""

    def __init__(self, text: str, status: int | None = None) -> None:
        super().__init__(text)
        self.status = status


def pieces(text: str, limit: int = PIECE) -> list[str]:
    """The text in pieces of at most `limit` characters, preferably at line ends; a line above
    the limit is cut hard. Together the pieces give exactly the text; a text of only whitespace
    gives none."""
    if not text.strip():
        return []
    pieces_: list[str] = []
    piece = ""
    for line in text.splitlines(keepends=True):
        while len(line) > limit:
            if piece:
                pieces_.append(piece)
                piece = ""
            pieces_.append(line[:limit])
            line = line[limit:]
        if len(piece) + len(line) > limit:
            pieces_.append(piece)
            piece = ""
        piece += line
    if piece:
        pieces_.append(piece)
    return pieces_


def form(limit: str, fields: dict[str, str], file: tuple[str, str, bytes]) -> bytes:
    """A form `multipart/form-data` with text fields and a file (field, file name, content). The
    file name goes in UTF-8; quotation marks and line breaks in it are replaced, so that it
    does not break the header."""
    parts = [
        f'--{limit}\r\nContent-Disposition: form-data; name="{field}"\r\n\r\n{value}\r\n'.encode()
        for field, value in fields.items()
    ]
    field, name, content = file
    secure = name.replace('"', "%22").replace("\r", " ").replace("\n", " ")
    parts.append(
        f"--{limit}\r\nContent-Disposition: form-data; "
        f'name="{field}"; filename="{secure}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n".encode()
        + content
        + b"\r\n"
    )
    parts.append(f"--{limit}--\r\n".encode())
    return b"".join(parts)


class Bot:
    """A bot with its key; every call goes to Telegram individually."""

    def __init__(self, key: str, deadline_s: float, base_address: str = BASE_ADDRESS) -> None:
        if not base_address.startswith("https://"):
            raise ValueError(f"Telegram only over HTTPS: {base_address!r}")
        self._key = key
        self._deadline_s = deadline_s
        self._base_address = base_address
        self._context = ssl.create_default_context()

    def __repr__(self) -> str:
        return f"Bot({self._base_address}, frist_s={self._deadline_s})"

    # --- Calls ----------------------------------------------------------------------------------

    def i(self) -> dict[str, Any]:
        """The bot itself (`getMe`); reads and confirms nothing."""
        return self._call("getMe", {})

    def fetch(self) -> list[dict[str, Any]]:
        """The waiting messages, at most `AT_MOST`, without confirming anything."""
        return list(self._call("getUpdates", {"limit": AT_MOST, "timeout": 0}))

    def confirm(self, until: int) -> None:
        """Confirms everything under the number `until`; Telegram no longer hands it out after
        that."""
        self._call("getUpdates", {"offset": until, "limit": 1, "timeout": 0})

    def send(self, chat: str, text: str) -> int:
        """Sends the text to the chat, piece by piece; returns the number of pieces. If a piece
        fails, the pieces before it stay (the error passes through)."""
        sent = 0
        for piece in pieces(text):
            if piece.strip():
                self._call("sendMessage", {"chat_id": chat, "text": piece})
                sent += 1
        return sent

    def document(self, chat: str, name: str, content: bytes) -> None:
        """Sends a file as a document to the chat (`sendDocument`, as a form)."""
        limit = uuid.uuid4().hex
        query = urllib.request.Request(
            self._address("sendDocument"),
            data=form(limit, {"chat_id": chat}, ("document", name, content)),
            headers={"Content-Type": f"multipart/form-data; boundary={limit}"},
            method="POST",
        )
        self._evaluate("sendDocument", query)

    def file(self, identifier: str) -> bytes:
        """The content of a file of the bot (`getFile`, then the file itself)."""
        facts = self._call("getFile", {"file_id": identifier})
        rel_path = facts.get("file_path") if isinstance(facts, dict) else None
        if not isinstance(rel_path, str) or not rel_path:
            raise TelegramError("Telegram getFile: answer without file path")
        address = f"{self._base_address}/file/bot{self._key}/{rel_path}"
        return self._query("file", urllib.request.Request(address))

    # --- Internals ------------------------------------------------------------------------------

    def _address(self, method: str) -> str:
        return f"{self._base_address}/bot{self._key}/{method}"

    def _call(self, method: str, values: dict[str, Any]) -> Any:
        query = urllib.request.Request(
            self._address(method),
            data=json.dumps(values).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return self._evaluate(method, query)

    def _evaluate(self, method: str, query: urllib.request.Request) -> Any:
        """Sends the request and returns the result of the bot interface (`result`)."""
        raw = self._query(method, query)
        try:
            answer = json.loads(raw.decode("utf-8"))
        except ValueError as error:
            raise TelegramError(self._text(method, error)) from error
        if not isinstance(answer, dict) or answer.get("ok") is not True:
            description = answer.get("description") if isinstance(answer, dict) else None
            raise TelegramError(
                self._erase(f"Telegram {method}: ok=false ({description or 'no reason'})")
            )
        return answer.get("result")

    def _query(self, method: str, query: urllib.request.Request) -> bytes:
        if not KEY_SIGNS.fullmatch(self._key):
            raise TelegramError(
                f"Telegram {method}: the key of the bot contains a sign that no key has (such as a "
                "space or a tab); copy it again"
            )
        try:
            with urllib.request.urlopen(
                query, timeout=self._deadline_s, context=self._context
            ) as answer:
                return answer.read()
        except urllib.error.HTTPError as error:
            raise TelegramError(self._http_text(method, error), error.code) from None
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise TelegramError(self._text(method, error)) from None

    def _http_text(self, method: str, error: urllib.error.HTTPError) -> str:
        """Status and, if Telegram names one, its reason."""
        reason = ""
        try:
            body = json.loads(error.read().decode("utf-8"))
            if isinstance(body, dict) and isinstance(body.get("description"), str):
                reason = f" — {body['description']}"
        except (OSError, ValueError):
            reason = ""
        return self._erase(f"Telegram {method}: HTTP {error.code}{reason}")

    def _text(self, method: str, error: BaseException) -> str:
        reason = log.error_text(error) or "no reason"
        return self._erase(f"Telegram {method}: {type(error).__name__}: {reason}")

    def _erase(self, text: str) -> str:
        """The text without the key of the bot and without any part of it, upper and lower case
        alike."""
        if not self._key:
            return text
        key, low = self._key.lower(), "".join(sign.lower()[0] for sign in text)
        size = min(PART, len(key))
        parts = {key[i : i + size] for i in range(len(key) - size + 1)}
        found, end = [], 0  # up to `end` the text is copied or replaced
        for place in range(len(text) - size + 1):
            if low[place : place + size] in parts:
                if place > end or not found:
                    found += [text[end:place], ERASE]
                end = place + size
        return "".join([*found, text[end:]])
