"""The mailbox of the mail channel: IMAP via the standard library, read-only, one folder.

- **Directly encrypted only** (`IMAP4_SSL`, usually 993) with checked certificate and host name;
  there is no STARTTLS. Deadline per connection from the setting.
- **Read-only:** the folder is selected with `readonly`, contents fetched with `BODY.PEEK[]`
  (nothing is marked as read); `Mailbox` offers reading only — nothing to move, mark,
  delete. On leaving `connection` it logs out.
- **Numbers:** every mail has its UID, the folder the identifier of the number sequence
  (UIDVALIDITY; empty if the server names none), every mail its arrival time (INTERNALDATE, in
  seconds; `None` if the server names none — also found behind the content). How the read
  pointer is made from it is decided by the channel.
- **Which text counts** (`split`): in a multipart mail the first text part (`text/plain`,
  also an attachment or the text part of an attached mail); HTML only means no text. A
  single-part text mail is its content (also HTML as source text); a single PDF, image or a
  single forwarded mail means no text. An unknown character set is read as UTF-8,
  unreadable parts are replaced — a mail never stops the fetch.
- **Attachments** (`split`): every part that `iter_attachments()` returns, with name and content;
  a part without a name is called `attachment_<n>` (n from 1). An attached mail ("forwarded as
  attachment") is its raw content, a finished mail file: without a name it is named like its
  subject, and it always ends in `.eml`, so that the mobile upload accepts it. Its own
  attachments follow it individually (one level deep), so that they lie next to the mail and are
  read.

If the mailbox fails (server gone, login rejected, folder missing, a mail does not load within
the deadline), that is `MailboxError`, an environment error: the run ends before the first
answer, without a deadline. The message names server and reason, never the password.
"""

import codecs
import dataclasses
import email
import email.errors
import email.policy
import imaplib
import re
import ssl
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone
from email.message import EmailMessage, Message
from email.utils import parseaddr
from typing import Any

from vbkb import domain
from vbkb.base import log

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
VALID = "UIDVALIDITY"
ONLY_TIME = "(INTERNALDATE)"
WHOLE = "(UID INTERNALDATE BODY.PEEK[])"
_INCOMING = re.compile(
    rb'INTERNALDATE "\s?(\d{1,2})-([A-Za-z]{3})-(\d{4}) (\d\d):(\d\d):(\d\d) ([+-])(\d\d)(\d\d)"'
)
_REPLACE_CHARSET = "utf-8"
ATTACHMENT_WITHOUT_NAMES = "attachment_"
MAIL_EXTENSION = ".eml"

_log = log.logger(__name__)


class MailboxError(domain.Environment):
    """The mailbox is not reachable or does not answer as expected."""


class Split(ValueError):
    """A mail cannot be split into sender, subject and text."""


@dataclasses.dataclass(frozen=True, kw_only=True)
class Access:
    """What the mailbox needs to connect; the password never appears in a message."""

    host: str
    port: int
    user: str
    password: str = dataclasses.field(repr=False)
    folder: str
    deadline_s: float


@dataclasses.dataclass(frozen=True)
class RawMail:
    """A fetched mail: UID, content (`None` if the answer carried none) and arrival time."""

    uid: int
    raw: bytes | None
    incoming: int | None


@dataclasses.dataclass(frozen=True)
class Mail:
    """A split mail: address of the sender (empty: none), subject, the text that counts, the
    message identifier (for the reference of the answer) and the attachments (name, content)."""

    sender: str
    subject: str
    text: str
    identifier: str
    attachments: tuple[tuple[str, bytes], ...] = ()


# --- Connection -------------------------------------------------------------------------------


@contextmanager
def connection(access: Access) -> Iterator["Mailbox"]:
    """Connects, logs in and selects the folder read-only; yields the mailbox and logs out
    on leaving."""
    where = f"Inbox {access.host}:{access.port}"
    context = ssl.create_default_context()
    connection = _call(
        where,
        lambda: imaplib.IMAP4_SSL(
            access.host, access.port, ssl_context=context, timeout=access.deadline_s
        ),
    )
    try:
        login = _call(where, lambda: connection.login(access.user, access.password))
        _ok(where, "login", login)
        _ok(
            where,
            f"folder {access.folder}",
            _call(where, lambda: connection.select(access.folder, readonly=True)),
        )
        yield Mailbox(connection, where)
    finally:
        _logout(connection, where)


def _logout(connection: Any, where: str) -> None:
    """Logging out is part of cleaning up; if it fails, the run is done anyway."""
    try:
        connection.logout()
    except (imaplib.IMAP4.error, OSError) as error:
        _log.warning("%s: logout failed (%s)", where, log.error_text(error))


def _call(where: str, command: Callable[[], Any]) -> Any:
    try:
        return command()
    except (imaplib.IMAP4.error, OSError) as error:
        raise MailboxError(f"{where}: {log.error_text(error)}") from error
    except UnicodeError:  # it carries what could not be sent, such as the password
        raise MailboxError(
            f"{where}: the server name is not valid, or login name, password or folder contain "
            "something other than ASCII characters (no umlauts)"
        ) from None


def _ok(where: str, what: str, answer: tuple[str, list]) -> list:
    kind, data = answer
    if kind != "OK":
        reason = b" ".join(d for d in data if isinstance(d, bytes)).decode("utf-8", "replace")
        raise MailboxError(f"{where}: {what} rejected ({reason or kind})")
    return data


class Mailbox:
    """The selected folder, read-only."""

    def __init__(self, connection: Any, where: str) -> None:
        self._connection = connection
        self._where = where

    def valid(self) -> str:
        """The identifier of the number sequence (UIDVALIDITY); empty if the server names none."""
        _, data = self._connection.response(VALID)
        value = data[0] if data else None
        return value.decode("ascii", "replace").strip() if isinstance(value, bytes) else ""

    def highest_uid(self) -> int:
        """The highest UID in the folder, without loading contents; 0 for an empty folder."""
        return max(self._search("ALL"), default=0)

    def uid_to(self, uid: int) -> list[int]:
        """The UIDs up to `uid`, ascending."""
        return sorted(u for u in self._search("UID", f"{uid + 1}:*") if u > uid)

    def uid_since(self, seconds: int) -> list[int]:
        """The UIDs of the mails that arrived after this time, sorted by arrival time.
        Searched from the previous day on (SINCE knows only days), then exactly by time."""
        day = datetime.fromtimestamp(seconds, UTC) - timedelta(days=1)
        candidates = self._search("SINCE", f"{day.day:02d}-{MONTHS[day.month - 1]}-{day.year}")
        times = {uid: self.incoming_time(uid) for uid in candidates}
        later = [(z, uid) for uid, z in times.items() if z is not None and z > seconds]
        return [uid for _, uid in sorted(later)]

    def incoming_time(self, uid: int) -> int | None:
        """The arrival time of a mail in seconds, without its content; `None` if it does not
        exist or the server names none."""
        _, texts = _parts(self._fetch(uid, ONLY_TIME))
        return _incoming_time(texts)

    def fetch(self, uid: int) -> RawMail:
        """The whole mail with attachments, without marking it as read."""
        raw, texts = _parts(self._fetch(uid, WHOLE))
        return RawMail(uid=uid, raw=raw, incoming=_incoming_time(texts))

    def _search(self, *criteria: str) -> list[int]:
        answer = _call(self._where, lambda: self._connection.uid("SEARCH", None, *criteria))
        data = _ok(self._where, "search", answer)
        return [int(part) for part in b" ".join(d for d in data if d).split()]

    def _fetch(self, uid: int, what: str) -> list:
        answer = _call(self._where, lambda: self._connection.uid("FETCH", str(uid), what))
        return _ok(self._where, f"Mail {uid}", answer)


def _parts(data: list) -> tuple[bytes | None, bytes]:
    """From the answer to FETCH: the content (the first literal) and all remaining bytes."""
    raw = None
    texts = []
    for part in data:
        if isinstance(part, tuple):
            texts.append(part[0])
            if raw is None:
                raw = part[1]
        elif isinstance(part, bytes):
            texts.append(part)
    return raw, b" ".join(texts)


def _incoming_time(text: bytes) -> int | None:
    hit = _INCOMING.search(text)
    if hit is None:
        return None
    day, month, year, hour, minute, second, sign, zone_h, zone_m = hit.groups()
    name = month.decode("ascii").capitalize()
    if name not in MONTHS:
        return None
    offset = timedelta(hours=int(zone_h), minutes=int(zone_m))
    zone = timezone(offset if sign == b"+" else -offset)
    moment = datetime(
        int(year),
        MONTHS.index(name) + 1,
        int(day),
        int(hour),
        int(minute),
        int(second),
        tzinfo=zone,
    )
    return int(moment.timestamp())


# --- Which text counts ------------------------------------------------------------------------


def split(raw: bytes) -> Mail:
    """Sender, subject, text, identifier and attachments of a mail; `Split` if that is not
    possible — on every error, since neither disk nor network is touched here."""
    try:
        message = email.message_from_bytes(raw, policy=email.policy.default)
        return Mail(
            sender=parseaddr(_header(message, "From"))[1].strip(),
            subject=_header(message, "Subject"),
            text=_text(message),
            identifier=_header(message, "Message-ID"),
            attachments=_attachments(message),
        )
    except Exception as error:  # only bytes in memory: every error belongs to this mail
        raise Split(log.error_text(error) or type(error).__name__) from error


def _header(message: Message, name: str) -> str:
    value = message.get(name)
    return " ".join(str(value).split()) if value is not None else ""


def _text(message: Message) -> str:
    if message.get_content_maintype() == "multipart":
        for part in message.walk():
            if part.get_content_type() == "text/plain":
                return _was_read(part)
        return ""
    if message.get_content_maintype() == "text":
        return _was_read(message)
    return ""


def _attachments(message: Message, *, depth: bool = True) -> tuple[tuple[str, bytes], ...]:
    """Name and content of every attachment; without a name `attachment_<n>`. An embedded image
    (part of a `multipart/related` with Content-ID, such as the logo of a signature) is not an
    attachment. For a signed mail (`multipart/signed`, S/MIME as well as PGP) only the signed
    content counts, the signature is not an attachment. An attached mail is followed by its own
    attachments individually (`depth`), so that they are stored next to the mail and read — one
    level only."""
    if not isinstance(message, EmailMessage):
        return ()
    if message.get_content_type() == "multipart/signed":
        return _attachments(message.get_payload(0), depth=depth)
    embedded = message.get_content_type() == "multipart/related"
    parts = [t for t in message.iter_attachments() if not (embedded and t["Content-ID"])]
    find = []
    for number, part in enumerate(parts, start=1):
        name = part.get_filename() or ""
        data = part.get_payload(decode=True)
        if data is None:  # an attached mail
            inside = part.get_payload(0) if part.is_multipart() else None
            data = inside.as_bytes() if inside is not None else b""
            if not name and inside is not None:
                name = _header(inside, "Subject")
            if not name.lower().endswith(MAIL_EXTENSION):
                name = f"{name or f'{ATTACHMENT_WITHOUT_NAMES}{number}'}{MAIL_EXTENSION}"
            find.append((name, data))
            if depth and inside is not None:
                find.extend(_attachments(inside, depth=False))
            continue
        find.append((name or f"{ATTACHMENT_WITHOUT_NAMES}{number}", data))
    return tuple(find)


def _was_read(part: Message) -> str:
    """The content of a text part, decoded; an unknown character set counts as UTF-8,
    unreadable parts are replaced."""
    data = part.get_payload(decode=True) or b""
    charset = part.get_content_charset() or _REPLACE_CHARSET
    try:
        codecs.lookup(charset)
    except LookupError:
        charset = _REPLACE_CHARSET
    return data.decode(charset, "replace")
