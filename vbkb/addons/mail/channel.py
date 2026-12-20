"""The mail channel: the channel interface of `questions` above the mailbox and the mail dispatch
of the core.

- **Access for the watcher** (`access`): list of the authorized from `mail.whitelist`, the
  secret code (`GEHEIMCODE`, mandatory in the text of every question), what the setup lacks
  (`gaps`: mandatory values, a list entry without identifier, the three secrets — never a
  value) and how the channel is opened. Mail does not remember unknown senders.
- **Read pointer** (`Mark`): "UID:validity:arrival time" of the last completed mail (validity
  empty if the server names none; arrival time in seconds, empty if none is known). Reading
  goes by UID. If the server has renumbered (different validity), reading continues by
  arrival time; if it is missing in the read pointer, by UID — both with a warning
  `READ POINTER` in the log. An empty mark reads from the start; any other form aborts loudly
  (`ValueError`), nothing is guessed. If a mail lacks the arrival time, its mark carries that of
  its predecessor.
- **Fetch:** every mail after the read pointer, whole, in order. If it cannot be split up,
  it comes as `UNREADABLE` without sender (warning with reason in the log); without a text part as
  `WITHOUT_TEXT` — neither stops the channel.
- **Attachments:** the attachments of a split mail are put by the channel via `watcher.file_put`
  into an intermediate folder that comes into being with the channel and vanishes with it; the
  watcher hands them to the add-on that accepts attachments.
- **Answer** (`_send`, only via `answer`, latch d): simple text mail via
  `storage.mail_dispatch` to the checked identifier — header and envelope —, subject "Re: …",
  with reference to the identifier of the question. Sender is `mail.smtp.sender`, otherwise
  the login name. A permanently rejected recipient is a `domain.UnitError`
  (skipped), any other fault stays environment (wait until the deadline). Sent mail is not
  stored in the mailbox.
- **Originals** (`_send_with_attachment`): the same answer with the files as an attachment; the
  size limit (`mail.attachment_mb`) is passed to the watcher by the access.
"""

import dataclasses
import functools
import re
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.mail import imap_mailbox, wording
from vbkb.addons.questions import channel, latch, watcher
from vbkb.base import clock, log
from vbkb.config import secret_store
from vbkb.storage import mail_dispatch

CHANNEL = "mail"
DAEMON = f"channel_{CHANNEL}"
RUNNING = "running"

WHITELIST = "mail.whitelist"
IMAP_HOST = "mail.imap.host"
IMAP_USER = "mail.imap.user"
IMAP_PORT = "mail.imap.port"
IMAP_FOLDER = "mail.imap.folder"
IMAP_DEADLINE = "mail.imap.deadline_s"
SMTP_HOST = "mail.smtp.host"
SMTP_USER = "mail.smtp.user"
SMTP_PORT = "mail.smtp.port"
SMTP_SENDER = "mail.smtp.sender"
SMTP_DEADLINE = "mail.smtp.deadline_s"
ATTACHMENT_MB = "mail.attachment_mb"
FORWARDING_PREFIX = "mail.forwarding_prefix"
DEFAULT_PREFIX = ("WG:", "Fwd:", "FW:", "Wtr:", "TR:")
REQUIRED = (IMAP_HOST, IMAP_USER, SMTP_HOST, SMTP_USER)

IMAP_PASS = "IMAP_PASS"
SMTP_PASS = "SMTP_PASS"
SECRET_CODE = "GEHEIMCODE"
# Secret → key in the add-on's catalog, what it is for.
SECRETS = {
    IMAP_PASS: "mail.secret.imap_pass",
    SMTP_PASS: "mail.secret.smtp_pass",
    SECRET_CODE: "mail.secret.secret_code",
}

# Raw data of a message for the reference of the answer: never an address.
SUBJECT = "subject"
IDENTIFIER = "identifier"
ANSWER_PREFIX = "Re: "

_MARK = re.compile(r"(\d+):(\d*):(\d*)\Z")

_log = log.logger(__name__)


def lock_file(work_dir: Path) -> Path:
    """The daemon's lock in the work directory: `running\\channel_mail.lock`; while a
    pass holds it, no second one starts and no command that opens the channel."""
    return Path(work_dir) / RUNNING / f"{DAEMON}.lock"


# --- Setup ------------------------------------------------------------------------------------


def gaps(round_: Any, secrets_file: Path | None) -> list[str]:
    """What the setup lacks, in a fixed order: mandatory values, list entries without identifier,
    secrets (only their names and places of discovery, never a value). A completely empty list is
    reported by the watcher itself."""
    missing = [
        wording.text("mail.missing", setting=s) for s in REQUIRED if not round_.value(s).strip()
    ]
    for place, entry in enumerate(round_.value(WHITELIST)):
        if not latch.identifier(entry["identifier"]):
            missing.append(wording.text("mail.missing", setting=f"{WHITELIST}[{place}].identifier"))
    for_what = {name: wording.text(key) for name, key in SECRETS.items()}
    missing += [_secret_text(f) for f in secret_store.missing(secrets_file, for_what)]
    return missing


def _secret_text(found: secret_store.Missing | str) -> str:
    """The display of a missing secret in the configured language; the error text
    of an unreadable secrets file (English, technical) stays as it is."""
    if isinstance(found, str):
        return found
    if found.file is None:
        return wording.text(
            "mail.secret_missing_without_file",
            name=found.name,
            for_what=found.for_what,
            setting=secret_store.KEY,
        )
    return wording.text(
        "mail.secret_missing", name=found.name, for_what=found.for_what, file=found.file
    )


def account(round_: Any, secrets_file: Path | None) -> mail_dispatch.Account:
    """The account of the outgoing mail: directly encrypted only, password `SMTP_PASS`."""
    return mail_dispatch.Account(
        host=round_.value(SMTP_HOST).strip(),
        port=round_.value(SMTP_PORT),
        encryption=mail_dispatch.SSL,
        user=round_.value(SMTP_USER).strip(),
        sender=round_.value(SMTP_SENDER).strip(),
        deadline_s=round_.value(SMTP_DEADLINE),
        secrets_file=secrets_file,
        password_name=SMTP_PASS,
        purpose=wording.PURPOSE_ACCOUNT,
    )


def outgoing_mail_check(round_: Any, secrets_file: Path | None) -> str:
    """Logs in at the outgoing mail without sending; returns the server. If it fails, an
    environment error with the reason (never the password)."""
    account_ = account(round_, secrets_file)
    mail_dispatch.login_check(account_)
    return account_.host


def mailbox_access(round_: Any, secrets_file: Path | None) -> imap_mailbox.Access:
    """The access of the incoming mail; reads `IMAP_PASS` only here."""
    return imap_mailbox.Access(
        host=round_.value(IMAP_HOST).strip(),
        port=round_.value(IMAP_PORT),
        user=round_.value(IMAP_USER).strip(),
        password=secret_store.value(secrets_file, IMAP_PASS) or "",
        folder=round_.value(IMAP_FOLDER),
        deadline_s=round_.value(IMAP_DEADLINE),
    )


def access(round_: Any, secrets_file: Path | None) -> watcher.Access:
    """What the watcher needs about the channel. If the setup lacks something, no secret is
    read; the watcher then ends before fetching."""
    items = tuple(round_.value(WHITELIST))
    missing = gaps(round_, secrets_file)
    secret_code = "" if missing else secret_store.value(secrets_file, SECRET_CODE) or ""
    return watcher.Access(
        channel=CHANNEL,
        items=items,
        open=functools.partial(_open, round_, secrets_file, items),
        with_code=True,
        secret_code=secret_code,
        remember_unknown=False,
        gaps=tuple(missing),
        attachment_mb=round_.value(ATTACHMENT_MB),
    )


@contextmanager
def _open(
    round_: Any, secrets_file: Path | None, items: Sequence[Mapping[str, Any]]
) -> Iterator["MailChannel"]:
    folder = round_.value(IMAP_FOLDER)
    with (
        tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as intermediate_folder,
        imap_mailbox.connection(mailbox_access(round_, secrets_file)) as compartment,
    ):
        yield MailChannel(
            items,
            compartment,
            account(round_, secrets_file),
            folder=folder,
            intermediate_folder=Path(intermediate_folder),
            prefix=tuple(round_.value(FORWARDING_PREFIX)),
        )


# --- Read pointer -----------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Mark:
    """A read pointer of the channel: UID, validity (empty: none known), arrival time in seconds
    (`None`: none known)."""

    uid: int
    valid: str = ""
    incoming: int | None = None

    def text(self) -> str:
        incoming = "" if self.incoming is None else str(self.incoming)
        return f"{self.uid}:{self.valid}:{incoming}"


def pointer_read(text: str) -> Mark:
    """The read pointer from its text; empty means from the start. Any other form: `ValueError`."""
    if not text.strip():
        return Mark(uid=0)
    hit = _MARK.match(text.strip())
    if hit is None:
        raise ValueError(wording.MARK_UNREADABLE.format(mark=text))
    uid, valid, incoming = hit.groups()
    return Mark(uid=int(uid), valid=valid, incoming=int(incoming) if incoming else None)


def _time_text(incoming: int | None) -> str:
    return "" if incoming is None else clock.time_fact(datetime.fromtimestamp(incoming))


def answer_subject(subject: str) -> str:
    """The answer subject "Re: <subject>"; an existing "Re:" (any case) is not doubled."""
    subject = subject.strip()
    if subject.lower().startswith("re:"):
        return subject
    return f"{ANSWER_PREFIX}{subject}".strip()


# --- The channel --------------------------------------------------------------------------------


class MailChannel(channel.Channel):
    """An opened mailbox with outgoing mail and the intermediate folder for attachments;
    sending only via `answer`."""

    def __init__(
        self,
        items: Sequence[Mapping[str, Any]],
        compartment: imap_mailbox.Mailbox,
        account_: mail_dispatch.Account,
        *,
        folder: str,
        intermediate_folder: Path,
        prefix: Sequence[str] = (),
    ) -> None:
        super().__init__(items)
        self._compartment = compartment
        self._account = account_
        self._folder = folder
        self._intermediate_folder = intermediate_folder
        self._prefix = tuple(v.strip().casefold() for v in prefix if v.strip())

    def fetch(self, mark: str) -> list[watcher.Incoming]:
        pointer = pointer_read(mark)
        valid = self._compartment.valid()
        if pointer.valid and valid and pointer.valid != valid:
            values = {"folder": self._folder, "old": pointer.valid, "new": valid}
            if pointer.incoming is not None:
                _log.warning(wording.NEW_NUMBERED.format(**values))
                uids = self._compartment.uid_since(pointer.incoming)
            else:
                _log.warning(wording.NEW_NUMBERED_WITHOUT_TIME.format(**values))
                uids = self._compartment.uid_to(pointer.uid)
        else:
            uids = self._compartment.uid_to(pointer.uid)
        incoming_items = []
        previous = pointer.incoming
        for uid in uids:
            raw = self._compartment.fetch(uid)
            previous = raw.incoming if raw.incoming is not None else previous
            incoming_items.append(self._incoming(raw, Mark(uid, valid, previous)))
        return incoming_items

    def newest_mark(self) -> tuple[str, str]:
        valid = self._compartment.valid()
        uid = self._compartment.highest_uid()
        incoming = self._compartment.incoming_time(uid) if uid else None
        return Mark(uid, valid, incoming).text(), _time_text(incoming)

    def _incoming(self, raw: imap_mailbox.RawMail, mark: Mark) -> watcher.Incoming:
        time_text = _time_text(mark.incoming)
        try:
            if raw.raw is None:
                raise imap_mailbox.Split(wording.WITHOUT_CONTENT)
            mail = imap_mailbox.split(raw.raw)
        except imap_mailbox.Split as error:
            _log.warning(wording.UNREADABLE.format(uid=raw.uid, reason=error))
            return watcher.Incoming(
                mark=mark.text(),
                sender="",
                text="",
                time=time_text,
                type=watcher.Type.UNREADABLE,
                reason=str(error),
            )
        attachments = tuple(
            watcher.file_put(self._intermediate_folder, mark.text(), number, name, content)
            for number, (name, content) in enumerate(mail.attachments, start=1)
        )
        return watcher.Incoming(
            mark=mark.text(),
            sender=mail.sender,
            text=mail.text,
            time=time_text,
            facts={SUBJECT: mail.subject, IDENTIFIER: mail.identifier},
            type=watcher.Type.TEXT if mail.text.strip() else watcher.Type.WITHOUT_TEXT,
            attachments=attachments,
            forwarding=self._normal_forwarding(mail),
        )

    def _normal_forwarding(self, mail: imap_mailbox.Mail) -> bool:
        """Whether the mail is a forwarding (subject begins with a prefix from
        `mail.forwarding_prefix`, case does not matter) where the original mail is not attached as a
        file — then only the rest is stored, not the mail itself."""
        subject = mail.subject.strip().casefold()
        if not any(subject.startswith(prefix) for prefix in self._prefix):
            return False
        mails = (imap_mailbox.MAIL_EXTENSION, ".msg")
        return not any(name.lower().endswith(mails) for name, _ in mail.attachments)

    def _send(self, target: str, text: str, reference: channel.Message) -> None:
        self._send_with_attachment(target, text, reference, ())

    def _send_with_attachment(
        self,
        target: str,
        text: str,
        reference: channel.Message,
        attachments: tuple[channel.Attachment, ...],
    ) -> None:
        try:
            mail_dispatch.answer_send(
                self._account,
                target,
                answer_subject(reference.facts.get(SUBJECT, "")),
                text,
                reference=reference.facts.get(IDENTIFIER, ""),
                attachments=[(attachment.name, attachment.content) for attachment in attachments],
            )
        except mail_dispatch.RecipientReject as error:
            raise domain.UnitError(log.error_text(error)) from error
