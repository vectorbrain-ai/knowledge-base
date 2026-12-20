"""The SMTP replacement with a full transcript: every accepted message in full (header,
text, attachments) and a recipient that the server permanently rejects.

Besides `mails` of the replacement, every message stands as `email.message.EmailMessage` in
`messages`, with the envelope in `envelopes` (sender, recipient). `refuse` names addresses that
the server rejects at the recipient with a 5xx error (e.g. 550 "does not exist").
"""

import smtplib
from email.message import EmailMessage

from tests.environment.smtp_replace import Mail, SmtpReplace


class SmtpTranscript(SmtpReplace):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[EmailMessage] = []
        self.envelopes: list[tuple[str, tuple[str, ...]]] = []
        self.refuse: dict[str, tuple[int, str]] = {}

    def _category(self, kind: str) -> type:
        replace = self
        base = super()._category(kind)

        class Server(base):
            def send_message(self, message: EmailMessage, from_addr=None, to_addrs=None, **__):
                if self.connection.login is None:
                    raise smtplib.SMTPSenderRefused(530, b"erst anmelden", from_addr)
                recipient = tuple(to_addrs or ())
                reject = {
                    address: (code, text.encode("utf-8"))
                    for address, (code, text) in replace.refuse.items()
                    if address in recipient
                }
                if reject and len(reject) == len(recipient):
                    raise smtplib.SMTPRecipientsRefused(reject)
                replace.messages.append(message)
                replace.envelopes.append((from_addr or str(message["From"]), recipient))
                replace.mails.append(
                    Mail(
                        sender=from_addr or str(message["From"]),
                        recipient=recipient,
                        from_=str(message["From"]),
                        enabled=str(message["To"]),
                        subject=str(message["Subject"]),
                        text=_text(message),
                        connection=self.connection,
                    )
                )
                return {}

        return Server


def _text(message: EmailMessage) -> str:
    """The text part of the message, even if it carries attachments."""
    part = message.get_body(preferencelist=("plain",))
    return part.get_content() if part is not None else ""
