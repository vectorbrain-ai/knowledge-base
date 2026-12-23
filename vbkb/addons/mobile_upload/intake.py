"""Accept attachments from on the road and store them in the file store.

The watcher of `questions` gives every message of an authorized sender with attachments to the
add-on (fixed name `ATTACHMENTS`, which unpacks the `watcher.AttachmentJob`) and sends the text
that `accept` returns to the sender. The way:

1. **Locked identifier** (`mobile_upload.locked`, compared like the latch): nothing
   accepted, no AI.
2. **Per file without AI** (`file_check`): file type, macros, executables, size. What may not
   gets a line with the reason.
3. **Upper limit** `mobile_upload.per_day` per identifier, channel and calendar day, counted from
   the successful storages. If it is already reached, the AI is not asked.
4. **AI** via `questions.answer.inquiry` (task type `inquiry`, category request): it proposes
   a target for all files of the message, the line `folder:` in the block `=== target` — an
   existing folder from the folder directory of the memory. It only counts if the answer is
   complete and names it exactly once; otherwise no target was named, nothing stored. Not
   reachable: `domain.Environment` passes through (the message waits in the watcher); too long:
   reason, nothing stored.
5. **Check the target without AI:** like the paths when sending (`send.rel_path_read`: not
   absolute, no drive, no `..`), then a folder that really exists under a volume of the file
   store (from the volume or from the root of its volume or its share; the first one in
   the order of the config). A folder is never created.
6. **Store** via `file_store.store` under the name as it came, as an attempt of the add-on type
   `mobile_upload_storage` (identifier, channel, source, target, checksum). If something is
   already there, it is never overwritten; if write rights are missing, the answer says so.

Every storage and every rejection goes into the daemon's log with channel and identifier; a
target that points out of the file store, as a warning.
"""

import dataclasses
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.mobile_upload import file_check, key, wording
from vbkb.addons.questions import answer, latch, send
from vbkb.base import checksum, clock, log
from vbkb.rules import answer_lines
from vbkb.storage import file_store, ledger, web_folder
from vbkb.tasks import attempt

_log = log.logger(__name__)

_TARGET = answer_lines.Head(
    name="target",
    fields=(
        # All lines are collected, so that a second folder shows
        answer_lines.Field(
            name="folder", shape=answer_lines.Shape.LINES, hint=wording.FOLDER_HINT, once=True
        ),
    ),
)


@dataclasses.dataclass(frozen=True, kw_only=True)
class Storage:
    """A successful storage as it stands in the ledger: number and beginning of the attempt,
    identifier, channel, source (name as sent), target (full path) and checksum."""

    id: int
    time: datetime
    identifier: str
    channel: str
    source: str
    target: str
    checksum: str


@dataclasses.dataclass(frozen=True, kw_only=True)
class _Message:
    round: Any
    connector: domain.AiConnector | None
    book: ledger.Ledger
    run: str
    channel: str
    identifier: str
    text: str


# --- Ledger -----------------------------------------------------------------------------------


def storage(book: ledger.Ledger) -> list[Storage]:
    """All successful storages in the order of the ledger."""
    find = []
    for entry in ledger.attempts(book, types=[key.STORAGE]):
        if entry.result is not domain.Result.OK:
            continue
        values = dict(entry.unit.values)
        find.append(
            Storage(
                id=entry.id,
                time=entry.beginning,
                identifier=values[key.IDENTIFIER],
                channel=values[key.CHANNEL],
                source=values[key.SOURCE],
                target=values[key.TARGET],
                checksum=values[key.CHECKSUM],
            )
        )
    return find


def today_store(book: ledger.Ledger, channel: str, identifier: str) -> int:
    """How many storages this identifier had over this channel today (calendar day of the clock)."""
    today = clock.now().date()
    return sum(
        1
        for storage in storage(book)
        if storage.channel == channel
        and storage.identifier == identifier
        and storage.time.date() == today
    )


def locked(round_: Any, identifier: str) -> bool:
    """Is the identifier (compared like the latch) in `mobile_upload.locked`?"""
    search = latch.identifier(identifier)
    return bool(search) and search in {latch.identifier(k) for k in round_.value(key.LOCKED)}


# --- Accept -----------------------------------------------------------------------------------


def accept(
    round_: Any,
    connector: domain.AiConnector | None,
    book: ledger.Ledger,
    *,
    run: str,
    channel: str,
    identifier: str,
    text: str,
    files: Sequence[Path],
) -> str:
    """Accepts the attachments `files` of a message from the checked `identifier` (text `text`,
    channel `channel`, run of the watcher `run`) and gives the answer to the sender: per file
    "Abgelegt: <full path>" or "Nicht abgelegt: <name> — <reason>"."""
    message = _Message(
        round=round_,
        connector=connector,
        book=book,
        run=run,
        channel=channel,
        identifier=latch.identifier(identifier),
        text=text,
    )
    if locked(round_, message.identifier):
        _log.warning(
            wording.LOG_LOCKED.format(
                channel=channel, identifier=message.identifier, count=len(files)
            )
        )
        return wording.text("mobile_upload.locked")
    lines: list[str] = []
    accept: list[Path] = []
    for file in files:
        reason = file_check.reason(
            file,
            message.round.value(key.FILE_TYPE),
            message.round.value(key.MAX_MB),
        )
        if reason:
            lines.append(_refuse(message, Path(file), reason))
        else:
            accept.append(Path(file))
    if accept:
        lines += _store(message, accept)
    return "\n".join(lines)


def _store(message: _Message, files: Sequence[Path]) -> list[str]:
    """Asks the AI for the target and stores the files, up to the upper limit."""
    round_, book = message.round, message.book
    limit = round_.value(key.PER_DAY)
    already = today_store(book, message.channel, message.identifier)
    if already >= limit:
        upper_limit = wording.text("mobile_upload.reason.upper_limit", limit=limit)
        return [_refuse(message, file, upper_limit) for file in files]
    try:
        raw = answer.inquiry(round_, message.connector, _job(message, files))
    except domain.Timeout:
        too_long = wording.text(
            "mobile_upload.reason.too_long", seconds=round_.value(questions.ANSWER_TIME)
        )
        return [_refuse(message, file, too_long) for file in files]
    target, reason = _target(message, raw)
    if target is None:
        return [_refuse(message, file, reason) for file in files]
    folder, volume = target
    lines = []
    for file in files:
        if already >= limit:
            upper_limit = wording.text("mobile_upload.reason.upper_limit", limit=limit)
            lines.append(_refuse(message, file, upper_limit))
            continue
        line, succeeded = _a(message, file, folder / file.name, volume)
        lines.append(line)
        already += succeeded
    return lines


def _job(message: _Message, files: Sequence[Path]) -> str:
    round_ = message.round
    job = wording.JOB.format(
        company=round_.value(answer.COMPANY),
        text=message.text.strip() or wording.WITHOUT_TEXT,
        files=", ".join(file.name for file in files),
        directory=web_folder.FOLDER_DIRECTORY,
        memory=round_.value(answer.MEMORY),
    )
    section = answer_lines.block_section((_TARGET,), which=wording.ANSWER_RULES)
    return "\n".join([job, "", *section])


def _folder(raw: str) -> str:
    """The folder from the answer of the AI, empty if it names none unambiguously: exactly one
    line `folder:` with content, the closing line, an undamaged block, nothing in a wrong place and
    no unusable head (`=== target 1001/Contracts`)."""
    try:
        answer_ = answer_lines.read_blocks(raw, (_TARGET,))
    except domain.UnitError:  # No format line at all: passed on, the message would be tried again
        return ""
    if not answer_.end or answer_.misplaced or any(block.damaged for block in answer_.blocks):
        return ""
    if any("==" in line for line in answer_.dropped):
        return ""
    folders = [folder for data in answer_.of(_TARGET.name) for folder in data.get("folder", ())]
    return folders[0] if len(folders) == 1 else ""


def _target(message: _Message, raw: str) -> tuple[tuple[Path, Any] | None, str]:
    """The folder that the AI names, together with its volume — or `None` and the reason."""
    target = _folder(raw)
    if not target:
        return None, wording.text("mobile_upload.reason.none_target")
    rel_path, code = send.rel_path_check(target)
    _, reason = send.rel_path_read(target)
    log_reason = code or wording.LOG_REASON_NONE_TARGET
    if not code and not rel_path:
        reason = wording.text("mobile_upload.reason.none_target")
    if reason:
        _log.warning(
            wording.LOG_TARGET_REFUSE.format(
                channel=message.channel,
                identifier=message.identifier,
                target=target,
                reason=log_reason,
            )
        )
        return None, wording.text("mobile_upload.reason.target", target=target, reason=reason)
    all_ = send.volumes(message.round)
    for volume in all_:
        for base in (volume.path, Path(volume.path.anchor)):
            folder = base.joinpath(*rel_path.split("/"))
            if folder.is_relative_to(volume.path) and file_store.folder_under(volume.path, folder):
                return (folder, volume), ""
    locations = ", ".join(str(volume.path) for volume in all_) or wording.text(
        "mobile_upload.none_volume"
    )
    return None, wording.text(
        "mobile_upload.reason.folder_missing", rel_path=rel_path, locations=locations
    )


def _a(message: _Message, file: Path, target: Path, volume: Any) -> tuple[str, int]:
    """Stores a file as an attempt of the add-on type; returns the line of the answer and whether it
    succeeded."""
    total = checksum.from_file(file)
    unit = domain.AttemptAddon(
        values=(
            (key.IDENTIFIER, message.identifier),
            (key.CHANNEL, message.channel),
            (key.SOURCE, file.name),
            (key.TARGET, str(target)),
            (key.CHECKSUM, total),
        )
    )
    try:
        with attempt.attempt(
            message.book,
            kind=key.STORAGE.name,
            dossier_id=None,
            run=message.run,
            unit=unit,
        ):
            full = file_store.store(file, target, root=volume.path)
    except file_store.TargetPresent:
        return _refuse(message, file, wording.text("mobile_upload.reason.present", path=target)), 0
    except file_store.Forbidden as error:
        reason = wording.text("mobile_upload.reason.forbidden", reason=log.error_text(error))
        return _refuse(message, file, reason), 0
    except file_store.NotWritable as error:
        reason = wording.text("mobile_upload.reason.write_permission", reason=log.error_text(error))
        return _refuse(message, file, reason), 0
    _log.info(
        wording.LOG_STORE.format(
            channel=message.channel,
            identifier=message.identifier,
            source=file.name,
            target=full,
            checksum=total,
        )
    )
    return wording.text("mobile_upload.store", path=full), 1


def _refuse(message: _Message, file: Path, reason: str) -> str:
    _log.info(
        wording.LOG_NOT_STORE.format(
            channel=message.channel, identifier=message.identifier, source=file.name, reason=reason
        )
    )
    return wording.text("mobile_upload.not_store", name=file.name, reason=reason)
