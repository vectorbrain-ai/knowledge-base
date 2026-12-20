"""A world for the Telegram channel: fresh locations, a config with `questions` and `telegram`,
the secrets file and the Telegram replacement — no real network.

`TelegramWorld.create(tmp_path, monkeypatch)` inserts the replacement. The config can be
changed field by field (`a_places`), the secrets rewritten completely (`secrets`). `round()`
reads the config like a round of the core, including the keys of the enabled add-ons.
"""

import dataclasses
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.environment import locations as test_locations
from tests.environment.telegram_replace import KEY, TelegramReplace
from vbkb.config import module_directory, settings

BOSS = 4711
SECONDARY = 4712
FOREIGN = 9999
SECRETS = {"TELEGRAM_TOKEN": KEY}
ITEMS = [
    {"identifier": str(BOSS), "name": "Chef"},
    {"identifier": str(SECONDARY), "name": "Zweite"},
]
T0 = int(datetime(2026, 12, 12, 8, 0, tzinfo=UTC).timestamp())


@dataclasses.dataclass
class TelegramWorld:
    locations: test_locations.Locations
    secrets_file: Path
    telegram: TelegramReplace

    @classmethod
    def create(cls, root: Path, monkeypatch: pytest.MonkeyPatch) -> "TelegramWorld":
        secrets_file = root / "secret" / "geheimnisse.txt"
        config = {
            "ai": {"connector": ""},
            "features": {"addons": ["questions", "telegram"]},
            "machine": {"secrets_file": str(secrets_file)},
            "telegram": {"whitelist": ITEMS},
        }
        locations = test_locations.fresh_locations(root / "world", config=config, example=False)
        world = cls(
            locations=locations,
            secrets_file=secrets_file,
            telegram=TelegramReplace().insert(monkeypatch),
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
