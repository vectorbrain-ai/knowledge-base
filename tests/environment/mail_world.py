"""A world for the mail channel: fresh locations, a config with `questions` and `mail`, the
secrets file and the replacement servers for IMAP and SMTP — no real network.

`MailWorld.create(tmp_path, monkeypatch)` inserts both replacement servers. The config can be
changed field by field (`a_places`), the secrets rewritten completely (`secrets`). `round()`
reads the config like a round of the core, including the keys of the enabled add-ons.
"""

import dataclasses
from datetime import UTC, datetime
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import pytest

from tests.environment import locations as test_locations
from tests.environment.imap_replace import ImapReplace
from tests.environment.smtp_transcript import SmtpTranscript
from vbkb.config import module_directory, settings

BOSS = "chef@beispiel.test"
SECONDARY = "zweite@beispiel.test"
FOREIGN = "fremd@anderswo.test"
ACCOUNT = "fragen@beispiel.test"
CODE = "Sesam4711"
SECRETS = {"IMAP_PASS": "Imap-W0rt!", "SMTP_PASS": "Smtp-W0rt!", "GEHEIMCODE": CODE}
ITEMS = [{"identifier": BOSS, "name": "Chef"}, {"identifier": SECONDARY, "name": "Zweite"}]
T0 = int(datetime(2026, 12, 12, 8, 0, tzinfo=UTC).timestamp())


def mail(
    text: str = f"{CODE} Wie ist der Stand bei 4711?",
    sender: str = BOSS,
    subject: str = "Stand",
    identifier: str = "<frage-1@beispiel.test>",
) -> bytes:
    message = EmailMessage()
    message["From"] = sender
    message["To"] = ACCOUNT
    message["Subject"] = subject
    message["Message-ID"] = identifier
    message.set_content(text)
    return message.as_bytes()


@dataclasses.dataclass
class MailWorld:
    locations: test_locations.Locations
    secrets_file: Path
    imap: ImapReplace
    smtp: SmtpTranscript

    @classmethod
    def create(cls, root: Path, monkeypatch: pytest.MonkeyPatch) -> "MailWorld":
        secrets_file = root / "secret" / "geheimnisse.txt"
        config = {
            "ai": {"connector": ""},
            "features": {"addons": ["questions", "mail"]},
            "machine": {"secrets_file": str(secrets_file)},
            "mail": {
                "whitelist": ITEMS,
                "imap": {"host": "imap.example.test", "user": ACCOUNT},
                "smtp": {"host": "smtp.example.test", "user": ACCOUNT},
            },
        }
        locations = test_locations.fresh_locations(root / "world", config=config, example=False)
        world = cls(
            locations=locations,
            secrets_file=secrets_file,
            imap=ImapReplace().insert(monkeypatch),
            smtp=SmtpTranscript().insert(monkeypatch),
        )
        world.secrets(SECRETS)
        return world

    def secrets(self, values: dict[str, str]) -> None:
        self.secrets_file.parent.mkdir(parents=True, exist_ok=True)
        text = "".join(f"{name}={value}\n" for name, value in values.items())
        self.secrets_file.write_text(text, encoding="utf-8")

    def a_places(self, change: dict[str, Any]) -> None:
        self.locations.config_change(change)

    def round(self) -> Any:
        return module_directory.for_round(settings.start(self.locations.config))

    def store(self, raw: bytes | None = None, incoming: int | None = T0, uid: int | None = None):
        return self.imap.store(mail() if raw is None else raw, incoming, uid=uid)
