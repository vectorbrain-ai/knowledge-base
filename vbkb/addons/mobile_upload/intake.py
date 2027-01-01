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
   absolute, no drive, no `..`; of a full path under a volume the way from there), then a folder
   that really exists under a volume of the file store (from the volume or from the root of its
   volume or its share). All volumes are searched;
   a folder reached over several of them counts once. If it exists in several places, the text of
   the message decides (`_meant`), not the AI, even if the AI names a drive: if the text does not
   name exactly one of them, nothing is stored, and the answer names the places. The program's own
   folders (memory, inbox, work and log folder) are never a target, and with
   `mobile_upload.blocked_folders` off no folder blocked for reading in (`send.blocked`): such a
   folder counts as missing, and only the log names the reason; if the message names its place, a
   free folder of the same name is not taken instead. If it cannot be told whether a folder is an
   own one: `domain.Environment`, the message waits.
   A folder is never created.
6. **Store** via `file_store.store` under the name as it came, as an attempt of the add-on type
   `mobile_upload_storage` (identifier, channel, source, target, checksum). Right before, it is
   asked once more whether the folder is blocked. If something is already there, it is never
   overwritten; if write rights are missing, the answer says so.

Every storage and every rejection goes into the daemon's log with channel and identifier; a
target that points out of the file store, as a warning.
"""

import dataclasses
import os
import re
import unicodedata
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


@dataclasses.dataclass(kw_only=True)
class _Hit:
    """An existing folder for the target and the volume it lies under; `ways`: every path that
    leads to it, `drives`: the names of the volumes it was found under. The blocked places are one
    hit together, without folder and volume."""

    folder: Path | None = None
    volume: Any = None
    ways: list[str] = dataclasses.field(default_factory=list)
    drives: list[str] = dataclasses.field(default_factory=list)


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
    all_ = send.volumes(message.round)
    way = _from_volume(target, all_)
    rel_path, code = send.rel_path_check(way)
    _, reason = send.rel_path_read(way)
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
    hits, barred = _hits(message.round, [rel_path], all_)
    if not hits and not barred.ways:
        hits, barred = _behind_place(message.round, rel_path, all_)
    if barred.ways:
        _log_blocked(message, target)
    drives = [str(volume.path) for volume in all_]
    text = _without_quote(message.text, [str(hit.folder) for hit in hits], drives)
    # A full path to a missing folder is no reason to take one of another drive.
    if way != target and not any(Path(target) == Path(w) for h in (*hits, barred) for w in h.ways):
        hits = []
    if barred.ways and barred in _meant(text, [*hits, barred]):
        hits = []
    meant = hits if len(hits) == 1 else _meant(text, hits)
    if len(meant) == 1:
        return (meant[0].folder, meant[0].volume), ""
    if hits:
        return None, wording.text(
            "mobile_upload.reason.several_folders",
            rel_path=hits[0].folder.relative_to(hits[0].volume.path).as_posix(),
            places=_PLACES.join(str(hit.folder) for hit in hits),
        )
    return None, _folder_missing(rel_path, all_)


def _log_blocked(message: _Message, target: str) -> None:
    _log.warning(
        wording.LOG_TARGET_REFUSE.format(
            channel=message.channel,
            identifier=message.identifier,
            target=target,
            reason=wording.LOG_REASON_BLOCKED,
        )
    )


def _folder_missing(rel_path: str, all_: Sequence[Any]) -> str:
    """The reason for a missing folder, and for a blocked one: the sender cannot tell them apart."""
    return wording.text(
        "mobile_upload.reason.folder_missing",
        rel_path=rel_path,
        locations=_DRIVES.join(str(volume.path) for volume in all_)
        or wording.text("mobile_upload.none_volume"),
    )


def _from_volume(target: str, all_: Sequence[Any]) -> str:
    """Of a full path under a volume the way from the deepest one, anything else unchanged. Only by
    the text; what is left is checked like every way."""
    roots = [volume.path for volume in all_ if Path(target).is_relative_to(volume.path)]
    if not roots:
        return target
    return str(Path(target).relative_to(max(roots, key=lambda root: len(root.parts))))


def _behind_place(round_: Any, rel_path: str, all_: Sequence[Any]) -> tuple[list[_Hit], _Hit]:
    """`_hits` for a way with a place in front that the AI sees in the memory: the type, the folder
    of the source or the end of the drive. The folder must be there at the place named; then the
    same folder of the other volumes counts too: the AI must not pick the drive."""
    ways = []
    for rest, named in send.behind_known_places(round_, rel_path):
        hits, barred = _hits(round_, [rest], named)
        if hits or barred.ways:
            ways.append(rest)
    return _hits(round_, list(dict.fromkeys(ways)), all_)


def _hits(round_: Any, rel_paths: Sequence[str], all_: Sequence[Any]) -> tuple[list[_Hit], _Hit]:
    """The folders for the ways under all volumes, each once — and the blocked places that must not
    be used (there it is not even looked up whether the folder exists). A way from the root of a
    drive also counts from its volume on, under all volumes: the AI must not pick the drive."""
    hits: list[_Hit] = []
    barred = _Hit()
    # Under Windows no name has a colon; it would be a second spelling of a folder.
    ways = [Path(way) for way in rel_paths if os.name != "nt" or ":" not in way]
    for way in ways:  # grows while it runs
        for volume in all_:
            for base in dict.fromkeys((volume.path, Path(volume.path.anchor))):
                folder = base / way
                if not folder.is_relative_to(volume.path):
                    continue
                if _blocked(round_, folder):
                    hit = barred
                elif file_store.folder_under(volume.path, folder):
                    hit = next((hit for hit in hits if _same(hit.folder, folder)), None)
                    if hit is None:
                        hit = _Hit(folder=folder, volume=volume)
                        hits.append(hit)
                else:
                    continue
                hit.ways.append(str(folder))
                hit.drives.append(volume.name)
                short = folder.relative_to(volume.path)
                if short.parts and short not in ways:
                    ways.append(short)
    return hits, barred


def _blocked(round_: Any, folder: Path) -> bool:
    """Whether nothing may be stored in the folder: always in the program's own ones, in those
    blocked for reading in only if the setting says so."""
    place = folder / _ANY_FILE
    if send.blocked(round_, place, own_only=True):
        return True
    return not round_.value(key.BLOCKED_FOLDERS) and send.blocked(round_, place)


def _same(one: Path, other: Path) -> bool:
    """Whether both paths are the same folder, also over two drive letters or shares."""
    if one == other:
        return True
    # A place in `one` lies under both only if both are the same folder.
    way = file_store.folders_to((one, other), one / _ANY_FILE / _ANY_FILE)
    return other in {above.volume for above in way}


# --- Which place the message means ------------------------------------------------------------

# Between the places and between the drives in the answer.
_PLACES = "; "
_DRIVES = ", "
# A file name that only stands for "in this folder".
_ANY_FILE = "upload"
# A mail or web address, as in a signature: it names no folder.
_ADDRESS = re.compile(r"@|://|www\.")
# Words of a text without addresses (each stands as "@"), in this order: a date as a whole (its
# year names no folder), a drive letter with colon ("P:", but not "P: 030 …" as before a phone
# number or a mail address), letters and digits.
_WORD = re.compile(r"\d+(?:[.,:/-]\d+)+|(?<![\w.])[a-z]:(?!\s*[+(\d@])|[^\W_]+")
_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})


def _meant(text: str, hits: Sequence[_Hit]) -> list[_Hit]:
    """The hits that the text names: by a full path, otherwise by a part of the path (or the name of
    the drive) that only one hit has. Whole words count, without case and form of the umlauts; a
    name inside a longer one that also occurs in the paths ("Nord" in "Nord alt") does not count."""
    line = _line(text)
    copied = [hit for hit in hits if any(_copied(line, _line(way)) for way in hit.ways)]
    if copied:
        return copied
    parts = [
        {
            words
            for name in (*hit.drives, *(part for way in hit.ways for part in _split(way)))
            # A single letter is no name: "a" stands in too many sentences.
            if (words := _words(name)) and (len(words) > 1 or len(words[0]) > 1)
        }
        for hit in hits
    ]
    said = _words(text)
    found = {
        (start, start + len(part)): part
        for part in set().union(*parts)
        for start in range(len(said) - len(part) + 1)
        if said[start : start + len(part)] == part
    }
    named = {
        part
        for (start, end), part in found.items()
        if not any(a <= start and end <= b and (a, b) != (start, end) for a, b in found)
    }
    return [
        hit
        for number, hit in enumerate(hits)
        if named & parts[number].difference(*parts[:number], *parts[number + 1 :])
    ]


def _without_quote(text: str, *quoted: Sequence[str]) -> str:
    """The text without the lists of an earlier answer (places, drives): whoever replies to it may
    quote them all. A single entry is no list, it may be the place the sender names."""
    line = _line(text)
    for entries, separator in zip(quoted, (_PLACES, _DRIVES), strict=True):
        if len(entries) > 1:
            line = line.replace(_line(separator.join(entries)), " ")
    return line


def _line(text: str) -> str:
    """The text in one line for a comparison: without case and Unicode form, separators as `/`."""
    text = unicodedata.normalize("NFC", unicodedata.normalize("NFC", text).casefold())
    return " ".join(text.replace("\\", "/").split())


def _copied(line: str, way: str) -> bool:
    """Whether the path stands in the line, and not only as the beginning of a longer one."""
    return re.search(rf"(?<!\w){re.escape(way)}(?![/-]?\w)", line) is not None


def _split(way: str) -> list[str]:
    return re.split(r"[\\/]", way)


def _words(text: str) -> tuple[str, ...]:
    pieces = _line(text).translate(_UMLAUTS).split()
    return tuple(_WORD.findall(" ".join("@" if _ADDRESS.search(p) else p for p in pieces)))


# --- Store ------------------------------------------------------------------------------------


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
    # Since the choice of the target a link may have changed.
    if _blocked(message.round, target.parent):
        _log_blocked(message, str(target.parent))
        rel_path = target.parent.relative_to(volume.path).as_posix()
        reason = _folder_missing(rel_path, send.volumes(message.round))
        return _refuse(message, file, reason), 0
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
