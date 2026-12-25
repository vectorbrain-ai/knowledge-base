"""The commands of the mail channel at the scan computer (instead of administration in the
browser), at the extension point under `COMMANDS`; the entry point of the core passes the
arguments on to them.

- **`vbkb mail-read-pointer [--new] [--config <file>]`:** puts the read pointer on the newest
  mail (empty mailbox: the start); everything received up to then stays unanswered. An existing
  one stays without `--new` (0, with a note). Only with complete setup, otherwise the message
  of what is missing (1). Takes the daemon's lock; if a watcher is working just now, it ends
  with a note (1).
- **`vbkb mail-check [--config <file>]`:** logs in at the incoming mail and opens the
  folder read-only, then at the outgoing mail, without sending; needs all secrets. 0 if both
  work, otherwise 1.

If the add-on is not in `features.addons` of the named config or it is not readable,
a command ends with a message (1). What a command reports is in the log of the process;
argument errors are 2, help is 0, as with the commands of the core.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.mail import channel, imap_mailbox, wording
from vbkb.addons.questions import state, watcher
from vbkb.base import locks, log
from vbkb.config import locations, module_directory, secret_store, settings
from vbkb.storage import ledger

# Own names per channel: the extension point gives each name to one add-on only.
CHANNEL_CHECK = "mail-check"
READ_POINTER = "mail-read-pointer"
HELP_SWITCH = ("--help", "-h")

# The help of a command does not read the config and is therefore fixed English here; what the
# command reports comes from the catalog (`mail.cli.*`) in the language of the config.
HELP_CHANNEL_CHECK = (
    "Check the connection of a channel: incoming mail (read only) and outgoing mail (without "
    "sending)."
)
HELP_READ_POINTER = (
    "Create the read pointer of a channel at the newest message (--new: create an existing one "
    "again); anything received until then stays unanswered."
)
HELP_NEW = "Create an existing read pointer again."
HELP_CONFIG = "Use the config at this location instead of the usual one."
HELP_HELP = "Show this help."

_log = log.logger(__name__)


def _reader(command: str, description: str) -> argparse.ArgumentParser:
    reader = argparse.ArgumentParser(
        prog=f"vbkb {command}", description=description, add_help=False
    )
    reader.add_argument(*HELP_SWITCH, action="help", help=HELP_HELP)
    reader.add_argument("--config", metavar="FILE", help=HELP_CONFIG)
    return reader


def _evaluate(
    reader: argparse.ArgumentParser, arguments: Sequence[str]
) -> argparse.Namespace | int:
    """The arguments; for help (0) or an argument error (2) the return value."""
    try:
        return reader.parse_args(list(arguments))
    except SystemExit as end:
        return end.code if isinstance(end.code, int) else 2


class _Abort(Exception):
    """The command ends with this message (1)."""


def _round(values: argparse.Namespace) -> tuple[settings.Start, Any, Any, Path | None]:
    """Start, round and directory of the config, plus the secrets file; `_Abort` if it is
    not readable or the add-on in it is off."""
    location = Path(values.config).absolute() if values.config else locations.config_default()
    try:
        start = settings.start(location)
        round_, directory = module_directory.read(start)
        secrets_file = secret_store.location(round_)
    except domain.RunImpossible as error:
        reason = log.error_text(error) or type(error).__name__
        raise _Abort(wording.text("mail.cli.not_readable", reason=reason)) from error
    if channel.CHANNEL not in {addon.name for addon in directory.addons}:
        raise _Abort(wording.text("mail.cli.not_enabled", setting=module_directory.ENABLED))
    return start, round_, directory, secrets_file


# --- vbkb mail-read-pointer ----------------------------------------------------------------------


def read_pointer(arguments: Sequence[str]) -> int:
    """`vbkb mail-read-pointer [--new]`: create the read pointer, under the daemon's lock."""
    reader = _reader(READ_POINTER, HELP_READ_POINTER)
    reader.add_argument("--new", action="store_true", help=HELP_NEW)
    values = _evaluate(reader, arguments)
    if isinstance(values, int):
        return values
    try:
        _read_pointer_create(*_round(values), new=values.new)
    except _Abort as error:
        _log.error(str(error))
        return 1
    return 0


def _read_pointer_create(
    start: settings.Start,
    round_: Any,
    directory: Any,
    secrets_file: Path | None,
    *,
    new: bool,
) -> None:
    lock = locks.take(channel.lock_file(start.work_dir))
    if lock is None:
        raise _Abort(wording.text("mail.cli.busy"))
    try:
        book = ledger.open_ledger(
            start.log_folder, addons=directory.addon_types, tables=directory.tables
        )
        try:
            pointer = watcher.create_read_pointer(
                channel.access(round_, secrets_file), book, new=new
            )
            if pointer is None:
                present = state.read_pointer(book, state.read_pointer_table(channel.CHANNEL))
                _log.info(wording.text("mail.cli.exists", mark=present.mark if present else ""))
                _log.info(wording.text("mail.cli.exists_command"), extra={log.COMMAND_LINE: True})
            else:
                _log.info(wording.text("mail.cli.created", mark=pointer.mark))
        except watcher.Incomplete as error:
            raise _Abort(wording.text("mail.cli.incomplete", reason=error.gaps)) from error
        except imap_mailbox.MailboxError as error:
            raise _Abort(wording.text("mail.cli.mailbox_not_reachable", reason=error)) from error
        finally:
            ledger.close(book)
    finally:
        locks.release(lock)


# --- vbkb mail-check -----------------------------------------------------------------------------


def channel_check(arguments: Sequence[str]) -> int:
    """`vbkb mail-check`: incoming mail read-only, outgoing mail without sending."""
    values = _evaluate(_reader(CHANNEL_CHECK, HELP_CHANNEL_CHECK), arguments)
    if isinstance(values, int):
        return values
    try:
        _, round_, _, secrets_file = _round(values)
        missing = channel.gaps(round_, secrets_file)
        if missing:
            raise _Abort(wording.text("mail.cli.setup_missing", gaps="; ".join(missing)))
    except _Abort as error:
        _log.error(str(error))
        return 1
    incoming = _incoming_mail(round_, secrets_file)
    outcome = _outgoing_mail(round_, secrets_file)
    return 0 if incoming and outcome else 1


def _incoming_mail(round_: Any, secrets_file: Path | None) -> bool:
    access_ = channel.mailbox_access(round_, secrets_file)
    try:
        with imap_mailbox.connection(access_) as compartment:
            valid = compartment.valid() or wording.text("mail.cli.without_fact")
            uid = compartment.highest_uid()
    except imap_mailbox.MailboxError as error:
        _log.error(wording.text("mail.cli.incoming_failed", reason=error))
        return False
    _log.info(
        wording.text(
            "mail.cli.incoming_ok", host=access_.host, folder=access_.folder, valid=valid, uid=uid
        )
    )
    return True


def _outgoing_mail(round_: Any, secrets_file: Path | None) -> bool:
    host = round_.value(channel.SMTP_HOST).strip()
    try:
        channel.outgoing_mail_check(round_, secrets_file)
    except domain.Environment as error:
        _log.error(wording.text("mail.cli.outgoing_failed", host=host, reason=error))
        return False
    _log.info(wording.text("mail.cli.outgoing_ok", host=host))
    return True
