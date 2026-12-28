"""Mobile upload — put files received by mail or Telegram into the file store after checking them,
as an add-on above the core.

It is switched on only through `features.addons`, together with `questions` (`NEED`); off means
not loaded, and the watcher then silently ignores attachments. Whether the scan computer may
write into the file store is decided by the setup's account; if the right is missing, the answer
says so. At the extension point it brings along under the fixed names:

- `NEED`: `questions` (watcher, latch, answer AI, check of foreign paths);
- `ADDON_TYPES`: `mobile_upload_storage`, one attempt per storage (identifier, channel, source,
  target, checksum; without dossier) — log, upper limit and take-back calculate from it;
- `SETTINGS`: `mobile_upload.file_type` (positive list), `.max_mb`, `.per_day`,
  `.blocked_folders` (whether folders blocked for reading in count), `.locked` (identifiers);
- `ATTACHMENTS`: `intake.accept`, which the watcher calls for every message of an authorized
  sender with attachments;
- `COMMANDS`: `vbkb storage-take-back <identifier> --since <time>` (`cli`);
- `ADMIN_PAGE`: its page in the admin interface; the command is not offered there;
- `WORDING`: the catalog of the display texts (`wording.CATALOG`, keys `mobile_upload.…`).

No daemons (the acceptance runs in the channel's watcher), no check of its own. Loading has no
side effect. Texts are in `wording`, the names in `key`.
"""

from typing import Any

from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.mobile_upload import cli, intake, key, wording

# The same name as `key.ADDON` (a test keeps both equal): the extension point reads it
# here, the modules of the add-on there.
ADDON = "mobile_upload"
NEED = (questions.ADDON,)
ADDON_TYPES = (key.STORAGE,)
WORDING = wording.CATALOG


def _setting(key_name: str, kind: str, default: Any, **further: Any):
    return domain.AddonSettings(key=key_name, type=kind, default=default, **further)


SETTINGS = (
    _setting(
        key.FILE_TYPE,
        "list",
        list(key.DEFAULT_FILE_TYPE),
    ),
    _setting(key.MAX_MB, "figure", 50, smallest=1),
    _setting(key.PER_DAY, "figure", 50, smallest=0),
    _setting(key.BLOCKED_FOLDERS, "switch", True),
    _setting(key.LOCKED, "list", [], private=True),
)

# Its sections only count while the add-on is on.
_ON = ("features.addons", ADDON)
ADMIN_PAGE = domain.AdminPage(
    name=ADDON,
    group="on_the_road",
    order=40,
    sections=(
        domain.AdminSection(
            name="limits",
            fields=(
                domain.AdminField(key=key.MAX_MB),
                domain.AdminField(key=key.PER_DAY),
                domain.AdminField(key=key.FILE_TYPE),
                domain.AdminField(key=key.BLOCKED_FOLDERS),
            ),
            condition=_ON,
        ),
        domain.AdminSection(
            name="locked", fields=(domain.AdminField(key=key.LOCKED),), condition=_ON
        ),
    ),
)


def accept(job: Any) -> str:
    """Accepts the attachments of a message as the watcher gives them (`watcher.AttachmentJob`),
    and gives the answer to the sender — the acceptance is in `intake`."""
    return intake.accept(
        job.round,
        job.connector,
        job.book,
        run=job.run,
        channel=job.channel,
        identifier=job.identifier,
        text=job.text,
        files=job.files,
    )


ATTACHMENTS = accept

COMMANDS = {
    cli.TAKE_BACK: (cli.take_back, "mobile_upload.cli.storage_take_back.help"),
}
