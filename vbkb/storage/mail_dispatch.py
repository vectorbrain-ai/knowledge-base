"""Mail dispatch: send a mail via SMTP, with the standard library, nothing else.

The account is passed in — server, port, encryption (`ssl`: encrypted from the start;
`starttls`: connect first, then encrypt), login name, sender (empty = login name),
time limit — together with the name of its password in the secrets file; `account` reads it
from a section of the config that the caller names. Only the dispatch reads the password,
through `secret_store`; no text of this module names it. Encryption is always used, with a
verified certificate.

If the dispatch fails — server, login name, recipient or password missing, the server is
not reachable, the login is rejected —, that is `NotSend` with a reason for people
(environment, not a program error); what follows from it is decided by the caller.

In addition, for replies to incoming mails: `answer_send` — a reply to exactly one
recipient (header and envelope), with a reference to the mail it replies to (`In-Reply-To`,
`References`), optionally with attachments as name and content; if the server permanently
rejects the recipient (5xx), that is the separate type `RecipientReject`. And `login_check` —
log in without sending (connection test).
"""

import dataclasses
import mimetypes
import smtplib
import ssl
from collections.abc import Iterable, Sequence
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

from vbkb import domain
from vbkb.base import log
from vbkb.config import secret_store, settings

SSL = "ssl"
STARTTLS = "starttls"
ENCRYPTION = (SSL, STARTTLS)


class NotSend(domain.Environment):
    """The mail did not go out; the text is the reason, without password."""


class RecipientReject(NotSend):
    """The mail server permanently rejected the recipient (5xx); a new attempt with the
    same address changes nothing."""


@dataclasses.dataclass(frozen=True, kw_only=True)
class Account:
    """The mail account of a dispatch. `password_name`: name of the password in the secrets file
    `secrets_file` (empty: none entered); `purpose`: what the account is for, for the message
    when the password is missing."""

    host: str
    port: int
    encryption: str
    user: str
    sender: str = ""
    deadline_s: float = 30
    secrets_file: Path | None = None
    password_name: str
    purpose: str


def account(
    round_: settings.Settings, section: str, *, password_name: str, purpose: str
) -> Account:
    """The account from the config section (`<section>.host`, `.port`,
    `.encryption`, `.user`, `.sender`, `.deadline_s`) and the secrets file that the
    config names."""

    def value(name: str):
        return round_.value(f"{section}.{name}")

    return Account(
        host=value("host"),
        port=value("port"),
        encryption=value("encryption"),
        user=value("user"),
        sender=value("sender"),
        deadline_s=value("deadline_s"),
        secrets_file=secret_store.location(round_),
        password_name=password_name,
        purpose=purpose,
    )


def send(account: Account, recipient: Iterable[str], subject: str, text: str) -> None:
    """Sends a text mail to all recipients in one dispatch; `NotSend` if it does not go
    out. Without server, login name, recipient or password there is no connection at all."""
    recipient = tuple(recipient)
    if account.encryption not in ENCRYPTION:
        raise ValueError(f"Unknown encryption {account.encryption!r}")
    if not account.host:
        raise NotSend("Mail server missing (smtp.host is empty)")
    if not account.user:
        raise NotSend("Login name missing (smtp.user is empty)")
    if not recipient:
        raise NotSend("No recipients entered")
    missing = secret_store.missing(account.secrets_file, {account.password_name: account.purpose})
    if missing:
        raise NotSend(_password_missing(missing[0]))
    password = secret_store.value(account.secrets_file, account.password_name) or ""
    sender = account.sender or account.user
    message = _message(sender, recipient, subject, text)
    try:
        _send(account, password, sender, recipient, message)
    except (OSError, smtplib.SMTPException) as error:
        raise NotSend(_reason(error)) from error


def _message(sender: str, recipient: tuple[str, ...], subject: str, text: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = ", ".join(recipient)
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=True)
    message.set_content(text)
    return message


def _send(
    account: Account,
    password: str,
    sender: str,
    recipient: tuple[str, ...],
    message: EmailMessage,
) -> None:
    context = ssl.create_default_context()
    if account.encryption == SSL:
        connection = smtplib.SMTP_SSL(
            account.host, account.port, timeout=account.deadline_s, context=context
        )
    else:
        connection = smtplib.SMTP(account.host, account.port, timeout=account.deadline_s)
    with connection:
        if account.encryption == STARTTLS:
            connection.ehlo()
            connection.starttls(context=context)
            connection.ehlo()
        connection.login(account.user, password)
        connection.send_message(message, from_addr=sender, to_addrs=list(recipient))


def _reason(error: OSError | smtplib.SMTPException) -> str:
    """The reason for people: the answer of the server, the rejected recipients or the text
    of the system."""
    if isinstance(error, smtplib.SMTPResponseException):
        answer = error.smtp_error
        if isinstance(answer, bytes):
            answer = answer.decode("utf-8", "replace")
        return str(answer) or f"mail server answered {error.smtp_code}"
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return "recipients refused: " + ", ".join(error.recipients)
    return log.error_text(error)


# --- Reply with reference, test of the login --------------------------------------------------


def answer_send(
    account: Account,
    recipient: str,
    subject: str,
    text: str,
    *,
    reference: str = "",
    attachments: Sequence[tuple[str, bytes]] = (),
) -> None:
    """Sends a text mail to exactly `recipient` — in the header and as the only recipient of the
    envelope —, as a reply to the mail with the identifier `reference` (empty: without
    reference), with the attachments as pairs of file name and content. Permanently rejected
    recipient: `RecipientReject`; any other failure `NotSend`."""
    recipient_ = (recipient,) if recipient else ()
    password = _ready(account, recipient_)
    sender = account.sender or account.user
    message = _message(sender, recipient_, subject, text)
    if reference:
        message["In-Reply-To"] = reference
        message["References"] = reference
    for name, content in attachments:
        kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
        main, _, under = kind.partition("/")
        message.add_attachment(content, maintype=main, subtype=under, filename=name)
    try:
        _send(account, password, sender, recipient_, message)
    except smtplib.SMTPRecipientsRefused as error:
        if all(code >= 500 for code, _ in error.recipients.values()):
            raise RecipientReject(_reason(error)) from error
        raise NotSend(_reason(error)) from error
    except (OSError, smtplib.SMTPException) as error:
        raise NotSend(_reason(error)) from error


def login_check(account: Account) -> None:
    """Logs in at the mail server — encrypted as for sending — and out again, without sending
    anything; `NotSend` with the reason if that is not possible."""
    password = _ready(account, None)
    context = ssl.create_default_context()
    try:
        if account.encryption == SSL:
            connection = smtplib.SMTP_SSL(
                account.host, account.port, timeout=account.deadline_s, context=context
            )
        else:
            connection = smtplib.SMTP(account.host, account.port, timeout=account.deadline_s)
        with connection:
            if account.encryption == STARTTLS:
                connection.ehlo()
                connection.starttls(context=context)
                connection.ehlo()
            connection.login(account.user, password)
    except (OSError, smtplib.SMTPException) as error:
        raise NotSend(_reason(error)) from error


def _ready(account: Account, recipient: tuple[str, ...] | None) -> str:
    """Checks what must be settled before connecting (encryption, server, login name, for
    a dispatch the recipients, the password), and returns the password."""
    if account.encryption not in ENCRYPTION:
        raise ValueError(f"Unknown encryption {account.encryption!r}")
    if not account.host:
        raise NotSend("Mail server missing (host is empty)")
    if not account.user:
        raise NotSend("Login name missing (user is empty)")
    if recipient is not None and not recipient:
        raise NotSend("No recipients entered")
    missing = secret_store.missing(account.secrets_file, {account.password_name: account.purpose})
    if missing:
        raise NotSend(_password_missing(missing[0]))
    return secret_store.value(account.secrets_file, account.password_name) or ""


def _password_missing(found: secret_store.Missing | str) -> str:
    """The reason for `NotSend` when the password is missing — an error text, English in the code
    (`secret_store.missing_error`); the display puts it into `{reason}` of its template. An
    unreadable secrets file gives only its cause (the password is not known to be missing)."""
    if isinstance(found, str):
        return found
    return f"Password missing — {secret_store.missing_error(found)}"
