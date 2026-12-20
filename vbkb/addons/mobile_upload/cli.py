"""The command of the mobile upload at the scan computer (instead of administration in the
browser).

**`vbkb storage-take-back <identifier> --since <time>`:** enters the identifier in
`mobile_upload.locked` (via `write.set_values`, with a reason; if it is already there, no
second entry) and then takes back its storages since the time (`undo`): one line per
removed, changed and missing file, at the end the summary. `--since`
is a date (`YYYY-MM-DD`, from midnight) or a point in time (`YYYY-MM-DDThh:mm[:ss]`).

If the add-on is not in `features.addons` of the named config, it is not readable, the
identifier is missing or the lock cannot be written, the command ends with a message (1) and
takes back nothing. Argument errors are 2, help is 0, as with the commands of the core. What it
reports is in the log of the process.
"""

import argparse
import dataclasses
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.mobile_upload import key, undo, wording
from vbkb.addons.questions import latch
from vbkb.base import clock, log
from vbkb.config import locations, module_directory, settings, write
from vbkb.storage import ledger

TAKE_BACK = "storage-take-back"
HELP_SWITCH = ("--help", "-h")

# The help of a command does not read the config and is therefore fixed English here; what the
# command reports comes from the catalog (`mobile_upload.cli.*`) in the language of the config.
HELP_TAKE_BACK = (
    "Block an identifier for mobile upload and quarantine its uploads since a point in time "
    "(unchanged ones taken out, edited ones only listed)."
)
HELP_IDENTIFIER = "the identifier of the sender (Telegram number, mail address)"
HELP_SINCE = "point in time to take back from: YYYY-MM-DD or YYYY-MM-DDThh:mm[:ss]"
HELP_CONFIG = "Use the config at this location instead of the usual one."
HELP_HELP = "Show this help."

_log = log.logger(__name__)


class _Abort(Exception):
    """The command ends with this message (1)."""


@dataclasses.dataclass(frozen=True)
class _Context:
    start: settings.Start
    round: Any
    directory: module_directory.Directory


def _moment(text: str) -> datetime:
    """`--since` as local time without zone; otherwise an argument error."""
    try:
        moment = datetime.fromisoformat(text.strip())
    except ValueError as error:
        raise argparse.ArgumentTypeError(wording.SINCE_INVALID.format(text=text)) from error
    if moment.tzinfo is not None:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment


def take_back(arguments: Sequence[str]) -> int:
    """`vbkb storage-take-back <identifier> --since <time>`: lock and take back."""
    reader = argparse.ArgumentParser(
        prog=f"vbkb {TAKE_BACK}", description=HELP_TAKE_BACK, add_help=False
    )
    reader.add_argument(*HELP_SWITCH, action="help", help=HELP_HELP)
    reader.add_argument("identifier", help=HELP_IDENTIFIER)
    reader.add_argument("--since", required=True, type=_moment, help=HELP_SINCE)
    reader.add_argument("--config", metavar="FILE", help=HELP_CONFIG)
    try:
        values = reader.parse_args(list(arguments))
    except SystemExit as end:
        return end.code if isinstance(end.code, int) else 2
    try:
        _take_back(values)
    except _Abort as error:
        _log.error(str(error))
        return 1
    return 0


def _context(values: argparse.Namespace) -> _Context:
    """Start, round and directory; `_Abort` if the config is not readable or the add-on in it
    is off."""
    location = Path(values.config).absolute() if values.config else locations.config_default()
    try:
        start = settings.start(location)
        round_, directory = module_directory.read(start)
    except domain.RunImpossible as error:
        reason = log.error_text(error) or type(error).__name__
        raise _Abort(wording.text("mobile_upload.cli.not_readable", reason=reason)) from error
    if key.ADDON not in {addon.name for addon in directory.addons}:
        raise _Abort(
            wording.text("mobile_upload.cli.not_enabled", setting=module_directory.ENABLED)
        )
    return _Context(start, round_, directory)


def _take_back(values: argparse.Namespace) -> None:
    identifier = latch.identifier(values.identifier)
    if not identifier:
        raise _Abort(wording.text("mobile_upload.cli.identifier_empty"))
    context = _context(values)
    _locks(context, identifier)
    book = ledger.open_ledger(
        context.start.log_folder,
        addons=context.directory.addon_types,
        tables=context.directory.tables,
    )
    try:
        result = undo.take_back(context.round, book, identifier, values.since)
    finally:
        ledger.close(book)
    for storage, new in result.remove:
        _log.info(wording.text("mobile_upload.cli.remove", path=storage.target, new=new))
    for storage in result.change:
        _log.warning(wording.text("mobile_upload.cli.change", path=storage.target))
    for storage in result.missing:
        _log.info(wording.text("mobile_upload.cli.missing", path=storage.target))
    _log.info(
        wording.text(
            "mobile_upload.cli.summary",
            identifier=identifier,
            since=clock.time_fact(values.since),
            out=len(result.remove),
            folder=result.folder,
            change=len(result.change),
            missing=len(result.missing),
        )
    )


def _locks(context: _Context, identifier: str) -> None:
    """Enters the identifier in `mobile_upload.locked` if it is still missing there."""
    items = list(context.round.value(key.LOCKED))
    if identifier in {latch.identifier(entry) for entry in items}:
        _log.info(
            wording.text(
                "mobile_upload.cli.already_locked", identifier=identifier, setting=key.LOCKED
            )
        )
        return
    try:
        write.set_values(
            context.start.config,
            {key.LOCKED: [*items, identifier]},
            wording.REASON_LOCK.format(identifier=identifier),
            addons=context.directory.settings,
        )
    except (ValueError, domain.RunImpossible) as error:
        reason = log.error_text(error) or type(error).__name__
        raise _Abort(wording.text("mobile_upload.cli.not_written", reason=reason)) from error
    _log.info(
        wording.text("mobile_upload.cli.locked_new", identifier=identifier, setting=key.LOCKED)
    )
