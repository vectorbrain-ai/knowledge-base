"""Replacement for the mail server: intercepts every connection through `smtplib` and records.

No mail leaves the test. `insert` replaces `smtplib.SMTP` and `smtplib.SMTP_SSL` for the
duration of the test. Every connection is in `connections` (encrypted from the start or only
after STARTTLS, with deadline and login), every accepted mail in `mails`. With `fault`
even connecting fails (e.g. "server gone"), with `reject` the login; both can be changed
between two attempts.
"""

import dataclasses
import smtplib
from email.message import EmailMessage

import pytest

SSL = "ssl"
CLEAR = "clear"


@dataclasses.dataclass
class Connection:
    """A connection to the replacement: `type` is `ssl` (encrypted from the start) or `clear`
    (connect first; `starttls` says whether it was encrypted afterwards)."""

    type: str
    host: str
    port: int
    deadline: float | None
    context: object = None
    starttls: bool = False
    login: tuple[str, str] | None = None


@dataclasses.dataclass(frozen=True)
class Mail:
    """An accepted mail: envelope (sender, recipient) and header and text of the message."""

    sender: str
    recipient: tuple[str, ...]
    from_: str
    enabled: str
    subject: str
    text: str
    connection: Connection


class SmtpReplace:
    def __init__(self) -> None:
        self.connections: list[Connection] = []
        self.mails: list[Mail] = []
        self.fault: OSError | None = None
        self.reject: str | None = None

    def insert(self, monkeypatch: pytest.MonkeyPatch) -> "SmtpReplace":
        monkeypatch.setattr(smtplib, "SMTP", self._category(CLEAR))
        monkeypatch.setattr(smtplib, "SMTP_SSL", self._category(SSL))
        return self

    def subjects(self) -> list[str]:
        return [mail.subject for mail in self.mails]

    def _category(self, kind: str) -> type:
        replace = self

        class Server:
            def __init__(self, host="", port=0, *_, timeout=None, context=None, **__):
                if replace.fault is not None:
                    raise replace.fault
                self.connection = Connection(kind, host, port, timeout, context=context)
                replace.connections.append(self.connection)

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def ehlo(self, *_, **__):
                return 250, b"ok"

            def starttls(self, *_, context=None, **__):
                if kind != CLEAR:
                    raise smtplib.SMTPNotSupportedError("schon verschlüsselt")
                self.connection.starttls = True
                self.connection.context = context
                return 220, b"ok"

            def login(self, user, password, **__):
                if replace.reject is not None:
                    raise smtplib.SMTPAuthenticationError(535, replace.reject.encode("utf-8"))
                if kind == CLEAR and not self.connection.starttls:
                    raise smtplib.SMTPNotSupportedError("Anmeldung nur verschlüsselt")
                self.connection.login = (user, password)
                return 235, b"ok"

            def send_message(self, message: EmailMessage, from_addr=None, to_addrs=None, **__):
                if self.connection.login is None:
                    raise smtplib.SMTPSenderRefused(530, b"erst anmelden", from_addr)
                replace.mails.append(
                    Mail(
                        sender=from_addr or message["From"],
                        recipient=tuple(to_addrs or ()),
                        from_=str(message["From"]),
                        enabled=str(message["To"]),
                        subject=str(message["Subject"]),
                        text=message.get_content(),
                        connection=self.connection,
                    )
                )
                return {}

            def quit(self):
                return 221, b"ok"

            def close(self):
                pass

        return Server
