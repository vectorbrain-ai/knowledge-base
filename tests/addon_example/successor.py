"""Second test add-on `successor`: needs the test add-on `example` and brings along an item list
and the acceptance of incoming attachments.

It stands for an add-on that builds on another one (like a channel on `questions`). What it
provides is found under the fixed names `NEED`, `SETTINGS`, `ATTACHMENTS` and `daemons`; it is
mounted with `addon_example.mounted(successor, name=successor.ADDON)`.
"""

from pathlib import Path
from typing import Any

from tests import addon_example
from vbkb import domain

ADDON = "successor"
KEY = f"{ADDON}.freigaben"
FIELDS = ("identifier", "name")
ACCEPT = "accept"

NEED = (addon_example.ADDON,)
SETTINGS = (
    domain.AddonSettings(
        key=KEY,
        type="object",
        default=[],
        explanation="Freigegebene Absender des Nachfolgepakets, je Eintrag Kennung und Name.",
        fields=(
            domain.AddonSettings(
                key="identifier",
                type="text",
                default="",
                explanation="Kennung des Absenders, etwa seine Nummer.",
            ),
            domain.AddonSettings(
                key="name",
                type="text",
                default="",
                explanation="Name des Absenders in Antworten und Protokoll.",
            ),
        ),
    ),
)


def accept(attachment: Any) -> str:
    """Accepts an incoming attachment (fixed name `ATTACHMENTS`); here only an answer."""
    return ACCEPT


ATTACHMENTS = accept


def daemons(work_dir: Path) -> tuple[domain.Daemon, ...]:
    """The add-on's daemon: like that of the example add-on, under its own name."""
    return (
        domain.Daemon(
            name=ADDON,
            addon=ADDON,
            module=addon_example.MODULE,
            lock=Path(work_dir) / "running" / f"{ADDON}.lock",
        ),
    )
