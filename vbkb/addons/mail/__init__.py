"""Questions by mail — the mail channel of the questions from on the road, as an add-on above the
core.

It is switched on only through `features.addons`, together with `questions` (`NEED`); off means
not loaded. At the extension point it brings along under the fixed names:

- `NEED`: `questions` (latch, answer, state, watcher);
- `ADDON_TYPES`: `mail_message`, one attempt per handling of a mail (deadline, result);
- `TABLES`: `mail_read_pointer`, the read pointer (the youngest line counts);
- `SETTINGS`: `mail.whitelist` (item list of identifier and name, mandatory), `mail.imap.*`,
  `mail.smtp.*` (without `an`), `mail.attachment_mb`, the size limit of a
  sent original, and `mail.forwarding_prefix`, by which a forwarding is recognized
  (for the note under the storage answer that the mail itself is not stored);
- `check`: what `vbkb check` reports — missing mandatory values, empty list and entries without
  identifier, missing secrets `IMAP_PASS`, `SMTP_PASS`, `GEHEIMCODE` (never a value) and a
  missing read pointer together with the command to create it;
- `daemons`: the watcher `channel_mail` in the tick (log `_channel_mail.log`, lock
  `running\\channel_mail.lock` in the work directory);
- `COMMANDS`: `vbkb mail-check` and `vbkb mail-read-pointer [--new]` (`cli`), each with the
  key of its short text in the catalog (`mail.cli.<command>.help`);
- `ADMIN_PAGE`: its page in the admin interface, which also runs the two commands;
- `WORDING`: the catalog of the display texts (`wording.CATALOG`, keys `mail.…`).

Loading and `daemons` have no side effect. `check` reads the read pointer only if the
ledger is already there; it registers its table as every pass does. Texts are in
`wording`, the names of the keys and secrets in `channel`.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.mail import channel, cli, wording
from vbkb.addons.questions import state
from vbkb.storage import ledger

# The same name as `channel.CHANNEL` (a test keeps both equal): the extension point reads it here,
# the modules of the add-on there.
ADDON = "mail"
NEED = (questions.ADDON,)
ADDON_TYPES = (state.message_type(ADDON),)
TABLES = (state.read_pointer_table(ADDON),)
WORDING = wording.CATALOG
# The secrets of the channel (name → key of its purpose), for the admin interface.
SECRETS = dict(channel.SECRETS)


def _setting(key: str, kind: str, default: Any, **further: Any):
    return domain.AddonSettings(key=key, type=kind, default=default, **further)


def _port(key: str, default: int) -> domain.AddonSettings:
    return _setting(key, "figure", default, smallest=1, largest=65535)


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
    _setting(channel.IMAP_HOST, "text", ""),
    _setting(channel.IMAP_USER, "text", "", private=True),
    _port(channel.IMAP_PORT, 993),
    _setting(channel.IMAP_FOLDER, "text", "INBOX"),
    _setting(channel.IMAP_DEADLINE, "figure", 30, smallest=1),
    _setting(channel.SMTP_HOST, "text", ""),
    _setting(channel.SMTP_USER, "text", "", private=True),
    _port(channel.SMTP_PORT, 465),
    _setting(channel.SMTP_SENDER, "text", "", private=True),
    _setting(channel.SMTP_DEADLINE, "figure", 30, smallest=1),
    _setting(channel.ATTACHMENT_MB, "figure", 20, smallest=1),
    _setting(
        channel.FORWARDING_PREFIX,
        "list",
        list(channel.DEFAULT_PREFIX),
    ),
)


def _field(key: str, *, advanced: bool = False) -> domain.AdminField:
    return domain.AdminField(key=key, advanced=advanced)


# Its sections only count while the add-on is on.
_ON = ("features.addons", ADDON)
ADMIN_PAGE = domain.AdminPage(
    name=ADDON,
    group="on_the_road",
    order=20,
    sections=(
        domain.AdminSection(
            name="allowed",
            fields=(_field(channel.WHITELIST),),
            condition=_ON,
            secrets=(channel.SECRET_CODE,),
        ),
        domain.AdminSection(
            name="incoming",
            fields=(
                _field(channel.IMAP_HOST),
                _field(channel.IMAP_USER),
                _field(channel.IMAP_PORT),
                _field(channel.IMAP_FOLDER),
                _field(channel.IMAP_DEADLINE, advanced=True),
            ),
            condition=_ON,
            secrets=(channel.IMAP_PASS,),
        ),
        domain.AdminSection(
            name="outgoing",
            fields=(
                _field(channel.SMTP_HOST),
                _field(channel.SMTP_USER),
                _field(channel.SMTP_PORT),
                _field(channel.SMTP_SENDER),
                _field(channel.SMTP_DEADLINE, advanced=True),
            ),
            condition=_ON,
            secrets=(channel.SMTP_PASS,),
        ),
        domain.AdminSection(
            name="attachments",
            fields=(
                _field(channel.ATTACHMENT_MB),
                _field(channel.FORWARDING_PREFIX, advanced=True),
            ),
            condition=_ON,
        ),
        domain.AdminSection(name="actions", condition=_ON, widget="actions"),
    ),
)

COMMANDS = {
    cli.CHANNEL_CHECK: (cli.channel_check, "mail.cli.mail_check.help"),
    cli.READ_POINTER: (cli.read_pointer, "mail.cli.mail_read_pointer.help"),
}


def daemons(work_dir: Path) -> tuple[domain.Daemon, ...]:
    """The channel's watcher for this work directory; creates nothing."""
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
    """The channel's notices for `vbkb check`, one fault each, in a fixed order: mandatory values,
    entries without identifier, secrets, empty list, read pointer. Never names a value."""
    return [
        domain.CheckFinding(text=text, severity=domain.Severity.FAULT)
        for text in _notices(round_, secrets_file)
    ]


def _notices(round_: Any, secrets_file: Path | None) -> Iterator[str]:
    yield from channel.gaps(round_, secrets_file)
    if not round_.value(channel.WHITELIST):
        yield wording.text("mail.missing", setting=channel.WHITELIST)
    if not _read_pointer_present(Path(round_.start.log_folder)):
        yield wording.text("mail.read_pointer_missing")


def _read_pointer_present(log_folder: Path) -> bool:
    """Whether the read pointer exists; without a ledger there is none (none is created)."""
    if not (log_folder / ledger.FILE_NAME).is_file():
        return False
    book = ledger.open_ledger(log_folder, addons=ADDON_TYPES, tables=TABLES)
    return state.read_pointer(book, TABLES[0]) is not None
