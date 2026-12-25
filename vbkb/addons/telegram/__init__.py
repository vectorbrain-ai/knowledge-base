"""Questions via Telegram — the Telegram channel of the questions from the road, as an add-on
on top of the core.

It is switched on only through `features.addons`, together with `questions` (`NEED`); off means
not loaded. At the extension point it brings, under the fixed names:

- `NEED`: `questions` (latch, answer, state, watcher);
- `ADDON_TYPES`: `telegram_message`, one attempt per handling of a message (deadline, result);
- `TABLES`: `telegram_read_pointer`, the read pointer (the youngest row counts);
- `SETTINGS`: `telegram.whitelist` (object list of identifier as text and name, required),
  `telegram.deadline_s`, `telegram.language.*` (without `enabled`) and
  `telegram.attachment_mb`, the size limit of a sent original;
- `check`: what `vbkb check` reports — entries without identifier, the missing key of the bot
  `TELEGRAM_TOKEN` (never a value), an empty list and a missing read pointer with the command;
- `daemons`: the watcher `channel_telegram` in the tick (log `_channel_telegram.log`, lock
  `running\\channel_telegram.lock` in the work folder);
- `COMMANDS`: `vbkb telegram-check`, `vbkb telegram-read-pointer [--new]`, `vbkb telegram-look-up`
  and `vbkb release telegram <identifier> <name>` (`cli`);
- `ADMIN_PAGE`: its page in the admin interface, which also runs the four commands and shows the
  remembered unknown senders;
- `WORDING`: the catalog of the display texts (`wording.CATALOG`, keys `telegram.…`).

Loading and `daemons` have no side effects. `check` reads the read pointer only if the ledger
already exists; in doing so it registers its table like every cycle. Texts are in `wording`,
the names of the keys and of the secret in `channel`.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import state
from vbkb.addons.telegram import channel, cli, language, wording
from vbkb.storage import ledger

# Same name as `channel.CHANNEL` (a test keeps both equal): the extension point reads it here,
# the modules of the add-on there.
ADDON = "telegram"
NEED = (questions.ADDON,)
ADDON_TYPES = (state.message_type(ADDON),)
TABLES = (state.read_pointer_table(ADDON),)
WORDING = wording.CATALOG
# The secrets of the channel (name → key of its purpose), for the admin interface.
SECRETS = dict(channel.SECRETS)


def _setting(key: str, kind: str, default: Any, **further: Any):
    return domain.AddonSettings(key=key, type=kind, default=default, **further)


SETTINGS = (
    _setting(
        channel.WHITELIST,
        "object",
        [],
        fields=(
            _setting("identifier", "text", ""),
            _setting("name", "text", ""),
        ),
        private=True,
    ),
    _setting(channel.DEADLINE, "figure", 30, smallest=1),
    _setting(channel.MAX_DURATION, "figure", 40, smallest=1),
    _setting(channel.LANGUAGE, "text", "de"),
    _setting(channel.MODEL, "text", "large-v3-turbo"),
    _setting(channel.BEAM, "figure", 5, smallest=1),
    _setting(channel.PAUSE_DETECT, "switch", True),
    _setting(channel.ATTACHMENT_MB, "figure", 50, smallest=1),
)


def _field(key: str, *, advanced: bool = False) -> domain.AdminField:
    return domain.AdminField(key=key, advanced=advanced)


def _senders(log_folder: Path) -> list[state.Unknown]:
    """Who wrote without being on the list, newest first."""
    return state.unknown(log_folder, ADDON)


# Its sections only count while the add-on is on.
_ON = ("features.addons", ADDON)
ADMIN_PAGE = domain.AdminPage(
    name=ADDON,
    group="on_the_road",
    order=30,
    sections=(
        domain.AdminSection(
            name="allowed",
            fields=(_field(channel.WHITELIST),),
            condition=_ON,
            widget="senders",
        ),
        domain.AdminSection(
            name="connection",
            fields=(_field(channel.DEADLINE, advanced=True), _field(channel.ATTACHMENT_MB)),
            condition=_ON,
            secrets=(channel.KEY,),
        ),
        domain.AdminSection(
            name="voice",
            fields=(
                _field(channel.MAX_DURATION),
                _field(channel.LANGUAGE),
                _field(channel.MODEL, advanced=True),
                _field(channel.BEAM, advanced=True),
                _field(channel.PAUSE_DETECT, advanced=True),
            ),
            condition=_ON,
        ),
        domain.AdminSection(name="actions", condition=_ON, widget="actions"),
    ),
    senders=_senders,
)

COMMANDS = {
    cli.CHANNEL_CHECK: (cli.channel_check, "telegram.cli.telegram_check.help"),
    cli.READ_POINTER: (cli.read_pointer, "telegram.cli.telegram_read_pointer.help"),
    cli.LOOK_UP: (cli.look_up, "telegram.cli.telegram_look_up.help"),
    cli.RELEASE: (cli.release, "telegram.cli.release.help"),
}


def daemons(work_dir: Path) -> tuple[domain.Daemon, ...]:
    """The watcher of the channel for this work folder; creates nothing."""
    return (
        domain.Daemon(
            name=channel.DAEMON,
            addon=ADDON,
            module=f"{__name__}.daemon",
            lock=channel.lock_file(work_dir),
        ),
    )


# --- Check ------------------------------------------------------------------------------------


def check(round_: Any, secrets_file: Path | None) -> list[domain.CheckFinding]:
    """The messages of the channel for `vbkb check`, one fault each, in a fixed order: entries
    without identifier, key of the bot, empty list, read pointer. Never names a value."""
    return [
        domain.CheckFinding(text=text, severity=domain.Severity.FAULT)
        for text in _notices(round_, secrets_file)
    ]


def _notices(round_: Any, secrets_file: Path | None) -> Iterator[str]:
    yield from channel.gaps(round_, secrets_file)
    if not round_.value(channel.WHITELIST):
        yield wording.text("telegram.missing", setting=channel.WHITELIST)
    if not _read_pointer_present(Path(round_.start.log_folder)):
        yield wording.text("telegram.read_pointer_missing")
    if not language.library_present():
        yield wording.text("telegram.speech_recognition_not_installed")


def _read_pointer_present(log_folder: Path) -> bool:
    """Whether the read pointer exists; without a ledger there is none (none is created)."""
    if not (log_folder / ledger.FILE_NAME).is_file():
        return False
    book = ledger.open_ledger(log_folder, addons=ADDON_TYPES, tables=TABLES)
    return state.read_pointer(book, TABLES[0]) is not None
