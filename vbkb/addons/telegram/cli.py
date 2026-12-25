"""The commands of the Telegram channel at the scan computer (instead of administration in the
browser).

- **`vbkb telegram-read-pointer [--new]`:** puts the read pointer on the newest message at the
  bot (none: beginning); everything that came in up to then stays unanswered, nothing is
  confirmed. An existing one stays without `--new` (0, with hint). Only with complete setup
  (list with identifier, key of the bot), otherwise the message what is missing (1).
- **`vbkb telegram-check`:** queries the bot (`getMe`), reads and confirms nothing; needs only
  the key. 0 with the name of the bot, otherwise 1 ("key rejected" on 401).
- **`vbkb telegram-look-up`:** whoever wrote by text message and is not on the list:
one line per identifier and an entry in the remember list. Needs only
  the key (also with an empty list, for the first user of the company); never answers and
  never confirms.
- **`vbkb release telegram <identifier> <name>`:** appends `{identifier, name}` to
  `telegram.whitelist` (via `write.set_values`, with reason) and takes the identifier from
  the remember list. If it is already on the list, no second entry is made.

All except `telegram-check` (reads nothing) take the lock of the service; if a watcher is
working at the moment, they end with a hint (1). If the add-on is not in `features.addons` of
the named config or the config is not readable, a command ends with a message (1). What a
command reports is in the log of the process; argument errors are 2, help is 0, as with the
commands of the core. No message names the key of the bot.
"""

import argparse
import dataclasses
import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.questions import latch, state, watcher
from vbkb.addons.telegram import bot, channel, wording
from vbkb.base import locks, log
from vbkb.config import locations, module_directory, secret_store, settings, write
from vbkb.storage import ledger

# Own names per channel: the extension point gives every name to one add-on only.
CHANNEL_CHECK = "telegram-check"
READ_POINTER = "telegram-read-pointer"
LOOK_UP = "telegram-look-up"
RELEASE = "release"
HELP_SWITCH = ("--help", "-h")
NOT_LOGIN = 401

# The help of a command does not read the config and is therefore fixed English here; what the
# command reports comes from the catalog (`telegram.cli.*`) in the language of the config.
HELP_CHANNEL_CHECK = "Check the connection of the telegram channel: queries the bot, reads nothing."
HELP_READ_POINTER = (
    "Create the read pointer of the telegram channel at the newest message (--new: create an "
    "existing one again); anything received until then stays unanswered."
)
HELP_LOOK_UP = (
    "Look up at Telegram who wrote and is not on the list; remembers them, answers and "
    "confirms nothing."
)
HELP_RELEASE = (
    "Put a Telegram identifier with a name on the list (telegram.whitelist) and take it off "
    "the watch list; takes effect from the next run."
)
HELP_CHANNEL = "Name of the channel (telegram)."
HELP_IDENTIFIER = "Telegram identifier (digits)."
HELP_NAME = "Name of the colleague, for people."
HELP_NEW = "Create an existing read pointer again."
HELP_CONFIG = "Use the config at this location instead of the usual one."
HELP_HELP = "Show this help."

_IDENTIFIER = re.compile(r"\d+\Z")

_log = log.logger(__name__)


class _Abort(Exception):
    """The command ends with this message (1)."""


@dataclasses.dataclass(frozen=True)
class _Context:
    start: settings.Start
    round: Any
    directory: module_directory.Directory
    secrets_file: Path | None


# --- Shared -----------------------------------------------------------------------------------


def _reader(
    command: str, description: str, *, with_channel: bool = True
) -> argparse.ArgumentParser:
    reader = argparse.ArgumentParser(
        prog=f"vbkb {command}", description=description, add_help=False
    )
    reader.add_argument(*HELP_SWITCH, action="help", help=HELP_HELP)
    if with_channel:
        reader.add_argument("channel", choices=(channel.CHANNEL,), help=HELP_CHANNEL)
    reader.add_argument("--config", metavar="FILE", help=HELP_CONFIG)
    return reader


def _execute(
    reader: argparse.ArgumentParser,
    arguments: Sequence[str],
    tasks: Callable[[argparse.Namespace], None],
) -> int:
    """Reads the arguments (help 0, error 2) and does the work; an abort is 1."""
    try:
        values = reader.parse_args(list(arguments))
    except SystemExit as end:
        return end.code if isinstance(end.code, int) else 2
    try:
        tasks(values)
    except _Abort as error:
        _log.error(str(error))
        return 1
    return 0


def _context(values: argparse.Namespace) -> _Context:
    """Start, round, directory and secrets file; `_Abort` if the config is not readable or the
    add-on in it is off."""
    location = Path(values.config).absolute() if values.config else locations.config_default()
    try:
        start = settings.start(location)
        round_, directory = module_directory.read(start)
        secrets_file = secret_store.location(round_)
    except domain.RunImpossible as error:
        reason = log.error_text(error) or type(error).__name__
        raise _Abort(wording.text("telegram.cli.not_readable", reason=reason)) from error
    if channel.CHANNEL not in {addon.name for addon in directory.addons}:
        raise _Abort(wording.text("telegram.cli.not_enabled", setting=module_directory.ENABLED))
    return _Context(start, round_, directory, secrets_file)


@contextmanager
def _locked(context: _Context) -> Iterator[None]:
    """Holds the lock of the service; if a watcher is working at the moment, `_Abort`."""
    lock = locks.take(channel.lock_file(context.start.work_dir))
    if lock is None:
        raise _Abort(wording.text("telegram.cli.work_just"))
    try:
        yield
    finally:
        locks.release(lock)


def _key_present(context: _Context) -> None:
    """Only the key of the bot must be there; otherwise `_Abort` with name and location."""
    missing = channel.missing_secrets(context.secrets_file)
    if missing:
        raise _Abort(wording.text("telegram.cli.setup_missing", gaps="; ".join(missing)))


# --- vbkb telegram-read-pointer ------------------------------------------------------------------


def read_pointer(arguments: Sequence[str]) -> int:
    """`vbkb telegram-read-pointer [--new]`: create the read pointer, under the service lock."""
    reader = _reader(READ_POINTER, HELP_READ_POINTER, with_channel=False)
    reader.add_argument("--new", action="store_true", help=HELP_NEW)
    return _execute(reader, arguments, _read_pointer)


def _read_pointer(values: argparse.Namespace) -> None:
    context = _context(values)
    with _locked(context):
        book = ledger.open_ledger(
            context.start.log_folder,
            addons=context.directory.addon_types,
            tables=context.directory.tables,
        )
        try:
            access = channel.access(context.round, context.secrets_file)
            pointer = watcher.create_read_pointer(access, book, new=values.new)
            if pointer is None:
                present = state.read_pointer(book, state.read_pointer_table(channel.CHANNEL))
                _log.info(wording.text("telegram.cli.exists", mark=present.mark if present else ""))
                _log.info(
                    wording.text("telegram.cli.exists_command"), extra={log.COMMAND_LINE: True}
                )
            else:
                _log.info(wording.text("telegram.cli.created", mark=pointer.mark))
        except watcher.Incomplete as error:
            raise _Abort(wording.text("telegram.cli.incomplete", reason=error.gaps)) from error
        except bot.TelegramError as error:
            raise _Abort(wording.text("telegram.cli.not_reachable", reason=error)) from error
        finally:
            ledger.close(book)


# --- vbkb telegram-check -------------------------------------------------------------------------


def channel_check(arguments: Sequence[str]) -> int:
    """`vbkb telegram-check`: query the bot without reading anything."""
    reader = _reader(CHANNEL_CHECK, HELP_CHANNEL_CHECK, with_channel=False)
    return _execute(reader, arguments, _check)


def _check(values: argparse.Namespace) -> None:
    context = _context(values)
    _key_present(context)
    try:
        i = channel.bot_for(context.round, context.secrets_file).i()
    except bot.TelegramError as error:
        if error.status == NOT_LOGIN:
            raise _Abort(wording.text("telegram.cli.key_reject", reason=error)) from error
        raise _Abort(wording.text("telegram.cli.bot_failed", reason=error)) from error
    name = i.get("username") if isinstance(i, dict) else None
    _log.info(
        wording.text("telegram.cli.bot_ok", name=name or wording.text("telegram.cli.without_name"))
    )


# --- vbkb telegram-look-up -----------------------------------------------------------------------


def look_up(arguments: Sequence[str]) -> int:
    """`vbkb telegram-look-up`: look up unknown senders at Telegram and remember them."""
    reader = _reader(LOOK_UP, HELP_LOOK_UP, with_channel=False)
    return _execute(reader, arguments, _look_up)


def _look_up(values: argparse.Namespace) -> None:
    context = _context(values)
    _key_present(context)
    with _locked(context):
        try:
            find = channel.unknown(
                channel.bot_for(context.round, context.secrets_file),
                context.round.value(channel.WHITELIST),
            )
        except bot.TelegramError as error:
            raise _Abort(wording.text("telegram.cli.not_reachable", reason=error)) from error
        for identifier, name in find:
            state.unknown_remember(context.start.log_folder, channel.CHANNEL, identifier, name)
            _log.info(
                wording.text(
                    "telegram.cli.unknown",
                    identifier=identifier,
                    name=name or wording.text("telegram.cli.without_name"),
                )
            )
    _log.info(wording.text("telegram.cli.unknown_figure", figure=len(find)))
    if find:
        _log.info(wording.text("telegram.cli.unknown_command"), extra={log.COMMAND_LINE: True})


# --- vbkb release telegram <identifier> <name> ---------------------------------------------------


def release(arguments: Sequence[str]) -> int:
    """`vbkb release telegram <identifier> <name>`: onto the list, out of the remember list."""
    reader = _reader(RELEASE, HELP_RELEASE)
    reader.add_argument("identifier", help=HELP_IDENTIFIER)
    reader.add_argument("name", help=HELP_NAME)
    return _execute(reader, arguments, _release)


def _release(values: argparse.Namespace) -> None:
    identifier, name = values.identifier.strip(), " ".join(values.name.split())
    if not _IDENTIFIER.match(identifier):
        raise _Abort(wording.text("telegram.cli.identifier_invalid", identifier=values.identifier))
    if not name:
        raise _Abort(wording.text("telegram.cli.name_empty"))
    context = _context(values)
    with _locked(context):
        items = [dict(entry) for entry in context.round.value(channel.WHITELIST)]
        if latch.on_list(identifier, items):
            _log.info(wording.text("telegram.cli.already_release", identifier=identifier))
        else:
            _list_write(
                context, [*items, {"identifier": identifier, "name": name}], identifier, name
            )
            _log.info(wording.text("telegram.cli.release", identifier=identifier, name=name))
        state.unknown_forget(context.start.log_folder, channel.CHANNEL, identifier)


def _list_write(context: _Context, items: list[dict[str, Any]], identifier: str, name: str) -> None:
    try:
        write.set_values(
            context.start.config,
            {channel.WHITELIST: items},
            wording.REASON_RELEASE.format(identifier=identifier, name=name),
            addons=context.directory.settings,
        )
    except (ValueError, domain.RunImpossible) as error:
        reason = log.error_text(error) or type(error).__name__
        raise _Abort(wording.text("telegram.cli.not_written", reason=reason)) from error
