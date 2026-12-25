"""Replacement for the mailbox: intercepts every connection through `imaplib`, without a network.

`insert` replaces `imaplib.IMAP4_SSL` (directly encrypted) for the duration of the test; the
unencrypted `imaplib.IMAP4` then fails at once, so that a fallback would be noticed. The mailbox
has a folder (`folder`) with mails under fixed numbers (UID), an identifier of the number
sequence (`valid`, UIDVALIDITY; `None` = the server names none) and an arrival time per mail in
seconds (`None` = the server names none). Answers have the form `imaplib` returns.

Fault points, changeable between two runs:
- `relocate(valid)`: new number sequence, all mails renumbered from 1 (mailbox move);
- `load_not`: UIDs whose content does not arrive within the deadline (timeout);
- `broken`: UIDs whose answer carries no content (the mail cannot be parsed);
- `reject`: the login fails with this text;
- `fault`: even connecting fails (server gone);
- `time_back`: the server puts the arrival time after the content.

Recorded are `connections` (host, port, deadline, context, login, whether opened read-only,
whether logged out) and every command in `commands`. Modifying commands (STORE, COPY, MOVE,
EXPUNGE, APPEND, DELETE) do not exist in the replacement — whoever calls them fails.
"""

import dataclasses
import imaplib
import re
from datetime import UTC, datetime

import pytest

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def internaldate(seconds: int) -> str:
    """The arrival time in the IMAP form ("12-Dec-2026 08:00:00 +0000")."""
    moment = datetime.fromtimestamp(seconds, UTC)
    return f"{moment.day:02d}-{MONTHS[moment.month - 1]}-{moment.year} {moment:%H:%M:%S} +0000"


@dataclasses.dataclass
class PostMail:
    uid: int
    raw: bytes
    incoming: int | None


@dataclasses.dataclass
class Connection:
    host: str
    port: int
    deadline: float | None
    context: object
    login: tuple[str, str] | None = None
    folder: str | None = None
    only_read: bool | None = None
    logout: bool = False


class ImapReplace:
    def __init__(self, valid: str | None = "555", folder: str = "INBOX") -> None:
        self.valid = valid
        self.folder = folder
        self.mails: list[PostMail] = []
        self.load_not: set[int] = set()
        self.broken: set[int] = set()
        self.reject: str | None = None
        self.fault: OSError | None = None
        self.time_back = False
        self.connections: list[Connection] = []
        self.commands: list[tuple[str, ...]] = []

    def insert(self, monkeypatch: pytest.MonkeyPatch) -> "ImapReplace":
        monkeypatch.setattr(imaplib, "IMAP4_SSL", self._category())
        monkeypatch.setattr(imaplib, "IMAP4", _Unencrypted)
        return self

    # --- Mailbox ----------------------------------------------------------------------------

    def store(self, raw: bytes | str, incoming: int | None, uid: int | None = None) -> int:
        """Stores a mail; without `uid` the next number. Returns the UID."""
        if uid is None:
            uid = max((m.uid for m in self.mails), default=0) + 1
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        self.mails.append(PostMail(uid=uid, raw=data, incoming=incoming))
        self.mails.sort(key=lambda m: m.uid)
        return uid

    def relocate(self, valid: str | None) -> None:
        """New number sequence: all mails from 1 again, in their previous order."""
        self.valid = valid
        for new, mail in enumerate(self.mails, start=1):
            mail.uid = new

    def command_with(self, word: str) -> list[tuple[str, ...]]:
        return [b for b in self.commands if word in b]

    # --- Answers like `imaplib` -------------------------------------------------------------

    def _search(self, criteria: tuple[str, ...]) -> list[int]:
        if criteria == ("ALL",):
            return [m.uid for m in self.mails]
        if criteria[0] == "UID":
            from_text, _, until_text = criteria[1].partition(":")
            from_ = int(from_text)
            hit = [m.uid for m in self.mails if m.uid >= from_]
            if until_text == "*" and not hit and self.mails:
                hit = [self.mails[-1].uid]  # "n:*" always matches the highest one (RFC 3501)
            return hit
        if criteria[0] == "SINCE":
            day, month, year = criteria[1].split("-")
            limit = datetime(int(year), MONTHS.index(month) + 1, int(day), tzinfo=UTC).date()
            return [
                m.uid
                for m in self.mails
                if m.incoming is not None
                and datetime.fromtimestamp(m.incoming, UTC).date() >= limit
            ]
        raise imaplib.IMAP4.error(f"SEARCH {criteria!r} kennt der Ersatz nicht")

    def _fetch(self, uid: int, what: str) -> list:
        mail = next((m for m in self.mails if m.uid == uid), None)
        if mail is None:
            return [None]
        if "BODY.PEEK[]" in what and uid in self.load_not:
            raise TimeoutError("timed out")
        date = f' INTERNALDATE "{internaldate(mail.incoming)}"' if mail.incoming is not None else ""
        if "BODY.PEEK[]" not in what or uid in self.broken:
            return [f"1 (UID {uid}{date})".encode()]
        if self.time_back:
            header = f"1 (UID {uid} BODY[] {{{len(mail.raw)}}}".encode()
            return [(header, mail.raw), f"{date})".encode()]
        header = f"1 (UID {uid}{date} BODY[] {{{len(mail.raw)}}}".encode()
        return [(header, mail.raw), b")"]

    def _category(self) -> type:
        replace = self

        class Server:
            def __init__(self, host="", port=993, *, ssl_context=None, timeout=None):
                if replace.fault is not None:
                    raise replace.fault
                self.connection = Connection(host, port, timeout, ssl_context)
                replace.connections.append(self.connection)
                self._choose = False

            def login(self, user, password):
                replace.commands.append(("LOGIN", user))
                f"{user}{password}".encode("ascii")  # like imaplib
                if replace.reject is not None:
                    raise imaplib.IMAP4.error(replace.reject)
                self.connection.login = (user, password)
                return "OK", [b"login"]

            def select(self, folder="INBOX", readonly=False):
                replace.commands.append(("SELECT", folder, str(readonly)))
                if self.connection.login is None:
                    raise imaplib.IMAP4.error("erst anmelden")
                if folder != replace.folder:
                    return "NO", [b"[NONEXISTENT] Ordner gibt es nicht"]
                self.connection.folder = folder
                self.connection.only_read = readonly
                self._choose = True
                return "OK", [str(len(replace.mails)).encode()]

            def response(self, code):
                if code == "UIDVALIDITY" and self._choose and replace.valid is not None:
                    return code, [replace.valid.encode()]
                return code, [None]

            def uid(self, command, *arguments):
                command = command.upper()
                replace.commands.append((command, *(str(a) for a in arguments)))
                if not self._choose:
                    raise imaplib.IMAP4.error("kein Ordner gewählt")
                if command == "SEARCH":
                    criteria = tuple(a for a in arguments if a is not None)
                    hit = replace._search(criteria)
                    return "OK", [" ".join(str(u) for u in hit).encode()]
                if command == "FETCH":
                    quantity, what = arguments
                    return "OK", replace._fetch(int(quantity), what)
                raise imaplib.IMAP4.error(f"{command} gibt es im Ersatz nicht (nur lesend)")

            def logout(self):
                replace.commands.append(("LOGOUT",))
                self.connection.logout = True
                return "BYE", [b"tschuess"]

            def __getattr__(self, name):
                if re.fullmatch(r"store|copy|move|expunge|append|delete|close", name):
                    raise AssertionError(f"{name} verändert das Postfach — nie im Kanal")
                raise AttributeError(name)

        return Server


class _Unencrypted(imaplib.IMAP4):
    """Stands for `imaplib.IMAP4` (unencrypted): `IMAP4.error` stays, connecting fails."""

    def __init__(self, *_, **__):
        raise AssertionError("IMAP nur direkt verschlüsselt (IMAP4_SSL)")
