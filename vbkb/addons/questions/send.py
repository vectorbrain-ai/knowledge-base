"""Send originals from the file store to the asker (tier B) — checked without AI.

The AI names paths in `files` of its answer; what goes out of them is decided by this
module alone, never by the AI and never by a similarity:

- **Reading the path** (`base.rel_path_text`): empty, absolute (also `\\\\computer\\…` and
  `/…`), with a drive ("C:a") or with `..` never counts. `\\` and `/` separate alike.
- **Where it is searched:** under every volume of the file store (`machine.volumes`). "Root of
  the file store" is the volume itself or the root of its volume or its share (as with the
  links of the web page); only what then really lies under a volume counts
  (`file_store.file_under`, also after links). A file above the size limit of the channel does
  not count.
- **What reading in does not touch never goes out** (`blocked`): folders on the exclusion list of
  a source (`exclude`) or on the blocklist (`storage.blocklist`), decided by the checker of
  reading in (`name_rule.checker`), and file names of `read.ignore_file_names`. The way as
  written and the resolved one count. As when reading in, the blocks of the deepest volume that
  contains the file apply (of all, if several are the same folder); which one is the deepest is
  decided by the real folder, not by the spelling. This is checked before the file is touched:
  a blocked file is answered like a missing one, even if the account may not read its folder;
  only the log names it (`blocked`, as a warning, also if there is no such file). Checked anew
  when a number of the list is chosen and before a remembered answer goes out (`watcher`). A new
  block applies from the next cycle on: a running one keeps the config it started with.
- **Exactly one hit** → attach; the text names case, file name and date, so that a wrongly
  heard number is noticed at once. **Several** → attach nothing, numbered list (name, date,
  folder), remembered per channel and identifier; a message starting with a number of
  this list (whatever follows: signature, header, quote) sends that file within
  `questions.send.selection_min` minutes, without AI.
  **None** → say where it was searched and why each path did not count.
- **Upper limit:** at most `questions.send.per_day` files per identifier and calendar day,
  counted from the table `questions_dispatch`; above that only a hint.
- **Off:** `questions.send.enabled` off, or a channel without size limit (it sends no files):
  the paths are ignored.

The file store is read only through `storage.file_store`. Sending happens only through the
channel interface (`answer`, latch d) — the watcher does that; after sending, `remark` enters
every file with checksum into `questions_dispatch` and writes a line into the daemon log.
Unreachable volumes or files are `domain.Environment` (the message waits).
"""

import dataclasses
import os
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from vbkb.addons import questions
from vbkb.addons.questions import channel, state, wording
from vbkb.base import checksum, clock, log, rel_path_text
from vbkb.config import locations
from vbkb.rules import name_rule
from vbkb.storage import file_store, ledger

MB = 1_000_000

_SEPARATOR = re.compile(r"[\\/]")
_NUMBER = re.compile(r"(\d{1,3})\.?(?=\s|$)")
_log = log.logger(__name__)


@dataclasses.dataclass(frozen=True, kw_only=True)
class Occurrence:
    """A checked file: full path, the volume it lies under, date and size."""

    path: Path
    volume: locations.Volume
    file: file_store.File

    @property
    def case(self) -> str:
        """The folder of the first level under the volume (empty if it lies directly in it)."""
        parts = self.file.rel_path.split("/")
        return parts[0] if len(parts) > 1 else ""

    @property
    def date(self) -> str:
        return wording.text("questions.date", time=self.file.date)


@dataclasses.dataclass(frozen=True, kw_only=True)
class Refuse:
    """A path of the AI that does not count; `reason` is the catalog text for the answer, `code` the
    English keyword for the log; `security`: it pointed out of the file store or to a blocked
    file."""

    rel_path: str
    reason: str
    code: str
    security: bool = False


@dataclasses.dataclass(frozen=True, kw_only=True)
class Dispatch:
    """What is added to the answer: a sentence for the sender and the files to attach."""

    text: str = ""
    files: tuple[Path, ...] = ()


@dataclasses.dataclass(frozen=True, kw_only=True)
class Query:
    """For whom it is sent: round, ledger (with `questions_dispatch`), log folder, channel and
    its size limit, the checked identifier."""

    round: Any
    book: ledger.Ledger
    log_folder: Path
    channel: str
    identifier: str
    attachment_mb: int

    @property
    def limit(self) -> int:
        return self.attachment_mb * MB


# --- Whether at all ---------------------------------------------------------------------------


def active(round_: Any, attachment_mb: int | None) -> bool:
    """Does this channel send originals now? Only with `questions.send.enabled` and if the channel
    sends files (it then names its size limit)."""
    return attachment_mb is not None and bool(round_.value(questions.SEND))


# --- Searching --------------------------------------------------------------------------------


def volumes(round_: Any) -> tuple[locations.Volume, ...]:
    """The volumes of the file store in the order of the config, each once."""
    seen: dict[Path, locations.Volume] = {}
    for source in locations.compose(round_).sources:
        for volume in source.volumes:
            seen.setdefault(volume.path, volume)
    return tuple(seen.values())


def rel_path_check(text: str) -> tuple[str, str]:
    """The path of the AI as a way with `/` and empty keyword — or empty way and the English
    keyword why it never counts (`empty`, `absolute`, `outside`, `up`). Reads no file."""
    raw = text.strip()
    if not raw:
        return "", "empty"
    if rel_path_text.absolute(raw) or raw[0] in "\\/":
        return "", "absolute"
    if rel_path_text.volume(raw):
        return "", "outside"
    parts = [part for part in _SEPARATOR.split(raw) if part not in ("", ".")]
    if ".." in parts:
        return "", "up"
    return "/".join(parts), ""


def rel_path_read(text: str) -> tuple[str, str]:
    """Like `rel_path_check`, but with the reason as catalog text for the human."""
    rel_path, code = rel_path_check(text)
    return rel_path, wording.text(f"questions.reason.{code}") if code else ""


def blocked(round_: Any, path: Path) -> bool:
    """Whether reading in leaves out the file `path` because the company blocked it: a folder above
    it is on the exclusion list or blocklist of its volume, or its name is one to ignore. The
    volume is the deepest one that contains the file, as when reading in; if several are the same
    folder, the blocks of all count. The file need not exist, and it is not touched if a block
    hits its folder. If a volume is not readable: `domain.Environment` (then nobody knows)."""
    rules = round_.value("storage.sources")
    blocklist = round_.value("storage.blocklist")
    # Not `volumes`: there each path stands once, but two types may share it with their own blocks.
    all_ = {volume for source in locations.compose(round_).sources for volume in source.volumes}
    checkers = [
        (volume.path, checker)
        for volume in all_
        if (checker := name_rule.checker(volume.type, volume.path, rules, blocklist)) is not None
    ]
    if checkers:
        for folder in file_store.folders_to({volume.path for volume in all_}, path):
            for root, checker in checkers:
                if root != folder.volume:
                    continue
                # A lock by identifier cannot be ruled out if the folder does not show its own.
                if checker(folder) or (folder.denied and checker.lock_identifiers):
                    return True
    return file_store.ignored(path, round_.value("read.ignore_file_names"))


def _under(path: Path, volume: locations.Volume) -> Occurrence | None:
    file = file_store.file_under(volume.path, path)
    if file is None:
        return None
    return Occurrence(path=path, volume=volume, file=file)


def _candidates(
    round_: Any, rel_path: str, all_: Sequence[locations.Volume]
) -> tuple[list[Occurrence], bool]:
    """The files for a way: from each volume and from the root of its volume or its share, only
    under a volume, each once — and whether one of these places is blocked (there it is not
    even looked up whether the file exists)."""
    if os.name == "nt" and ":" in rel_path:
        return [], False  # no name has a colon there; it would be a second spelling of a folder
    find: dict[Path, Occurrence] = {}
    barred: set[Path] = set()
    for volume in all_:
        for base in (volume.path, Path(volume.path.anchor)):
            path = base.joinpath(*rel_path.split("/"))
            if path in find or path in barred or not path.is_relative_to(volume.path):
                continue
            if blocked(round_, path):
                barred.add(path)
                continue
            occurrence = _under(path, volume)
            if occurrence is not None:
                find[path] = occurrence
    return list(find.values()), bool(barred)


def _too_large(occurrence: Occurrence, query: Query) -> str:
    if occurrence.file.size <= query.limit:
        return ""
    mb = f"{occurrence.file.size / MB:.1f}".replace(".", wording.text("questions.decimal_mark"))
    return wording.text("questions.reason.too_large", mb=mb, limit=query.attachment_mb)


def _too_large_code(occurrence: Occurrence, query: Query) -> str:
    return f"too_large ({occurrence.file.size} bytes > {query.limit})"


def _missing(rel_path: str) -> Refuse:
    return Refuse(
        rel_path=rel_path, reason=wording.text("questions.reason.missing"), code="missing"
    )


def _blocked(rel_path: str) -> Refuse:
    """For the asker the same as `_missing`, for the log a keyword of its own."""
    return dataclasses.replace(_missing(rel_path), code="blocked", security=True)


def _log_refuse(query: Query, entry: Refuse) -> None:
    line = wording.PATH_REFUSE.format(
        channel=query.channel,
        identifier=query.identifier,
        rel_path=entry.rel_path,
        reason=entry.code,
    )
    (_log.warning if entry.security else _log.info)(line)


def search(
    query: Query, files: Sequence[str]
) -> tuple[list[Occurrence], list[Refuse], tuple[locations.Volume, ...]]:
    """The hits for the paths of the AI (each file once, in the order of the paths), the refused
    paths with reason and the volumes under which it was searched. A blocked file stands among the
    refused ones only where a missing one would: if the path has no other candidate."""
    all_ = volumes(query.round)
    hit: dict[Path, Occurrence] = {}
    refuse: list[Refuse] = []
    for text in files:
        rel_path, code = rel_path_check(text)
        if code:
            refuse.append(
                Refuse(
                    rel_path=text.strip(),
                    reason=wording.text(f"questions.reason.{code}"),
                    code=code,
                    security=code != "empty",
                )
            )
            continue
        candidates, barred = _candidates(query.round, rel_path, all_)
        if not candidates:
            refuse.append(_blocked(text.strip()) if barred else _missing(text.strip()))
        elif barred:
            _log_refuse(query, _blocked(text.strip()))
        for occurrence in candidates:
            too_large = _too_large(occurrence, query)
            if too_large:
                refuse.append(
                    Refuse(
                        rel_path=text.strip(),
                        reason=too_large,
                        code=_too_large_code(occurrence, query),
                    )
                )
            else:
                hit.setdefault(occurrence.path, occurrence)
    for entry in refuse:
        _log_refuse(query, entry)
    return list(hit.values()), refuse, all_


# --- Planning ---------------------------------------------------------------------------------


def plan(query: Query, files: Sequence[str]) -> Dispatch:
    """What happens with the paths of the AI: exactly one hit → attach (under the upper limit),
    several → list (remembered), none → where it was searched."""
    hit, refuse, all_ = search(query, files)
    if not hit:
        return Dispatch(text=_none(refuse, all_))
    if len(hit) > 1:
        return _list(query, hit)
    return _one(query, hit[0])


def selection(query: Query, question: str) -> Dispatch | None:
    """Does the question start with a number of the remembered list of this identifier (within
    the deadline) — whatever the mail program appends (signature, header, quote) —, the file
    for it, checked anew, without AI; otherwise `None` (then it is a question)."""
    number = _NUMBER.match(question.strip())
    if number is None:
        return None
    items = state.selection(
        query.log_folder,
        query.channel,
        query.identifier,
        query.round.value(questions.SELECTION_MIN),
    )
    place = int(number.group(1))
    if items is None or not 1 <= place <= len(items):
        return None
    path = Path(items[place - 1])
    all_ = volumes(query.round)
    above = [volume for volume in all_ if path.is_relative_to(volume.path)]
    if above and blocked(query.round, path):
        _log_refuse(query, _blocked(str(path)))
        above = []
    occurrence = next(filter(None, (_under(path, volume) for volume in above)), None)
    if occurrence is None:
        return Dispatch(text=_none([_missing(str(path))], all_))
    too_large = _too_large(occurrence, query)
    if too_large:
        refuse = Refuse(
            rel_path=str(path), reason=too_large, code=_too_large_code(occurrence, query)
        )
        return Dispatch(text=_none([refuse], all_))
    return _one(query, occurrence)


def _one(query: Query, occurrence: Occurrence) -> Dispatch:
    limit = query.round.value(questions.SEND_PER_DAY)
    count = today_send(query.book, query.channel, query.identifier)
    if count >= limit:
        _log.info(
            wording.UPPER_LIMIT_REACHABLE.format(
                channel=query.channel, identifier=query.identifier, count=count, limit=limit
            )
        )
        return Dispatch(text=wording.text("questions.upper_limit", count=count, limit=limit))
    if occurrence.case:
        origin = wording.text(
            "questions.origin_case",
            type=occurrence.volume.type,
            case=occurrence.case,
            folder=occurrence.path.parent,
        )
    else:
        origin = wording.text("questions.origin_folder", folder=occurrence.path.parent)
    text = wording.text(
        "questions.hit", name=occurrence.path.name, date=occurrence.date, origin=origin
    )
    return Dispatch(text=text, files=(occurrence.path,))


def _list(query: Query, hit: Sequence[Occurrence]) -> Dispatch:
    state.selection_remember(
        query.log_folder, query.channel, query.identifier, [str(f.path) for f in hit]
    )
    _log.info(
        wording.SELECTION_REMEMBER.format(
            channel=query.channel, identifier=query.identifier, count=len(hit)
        )
    )
    lines = [wording.text("questions.several", minutes=query.round.value(questions.SELECTION_MIN))]
    lines += [
        wording.text(
            "questions.several_line",
            number=number,
            name=f.path.name,
            date=f.date,
            folder=f.path.parent,
        )
        for number, f in enumerate(hit, start=1)
    ]
    return Dispatch(text="\n".join(lines))


def _none(refuse: Sequence[Refuse], all_: Sequence[locations.Volume]) -> str:
    search = ", ".join(str(volume.path) for volume in all_) or wording.text("questions.none_volume")
    lines = [wording.text("questions.none", locations=search)]
    lines += [
        wording.text("questions.none_line", rel_path=a.rel_path, reason=a.reason) for a in refuse
    ]
    return "\n".join(lines)


# --- Count, read, remark ----------------------------------------------------------------------


def today_send(book: ledger.Ledger, channel_name: str, identifier: str) -> int:
    """How many files went today (calendar day of the clock) via this channel to this identifier."""
    today = clock.now().date()
    count = 0
    for line in ledger.addon_lines(book, questions.DISPATCH):
        values = dict(line.values)
        if values["channel"] != channel_name or values["identifier"] != identifier:
            continue
        if clock.time_fact_read(values["time"] or "").date() == today:
            count += 1
    return count


def read(files: Sequence[Path]) -> tuple[channel.Attachment, ...]:
    """The files as attachments (name and content), read via the file store; not readable —
    even if reading breaks off only after opening: `domain.Environment`."""
    return tuple(
        channel.Attachment(name=Path(path).name, content=file_store.content_read(path))
        for path in files
    )


def remark(
    book: ledger.Ledger,
    *,
    channel_name: str,
    identifier: str,
    mark: str,
    files: Sequence[Path],
    attachments: Sequence[channel.Attachment],
) -> None:
    """Enters every sent file with the checksum of what was sent into `questions_dispatch` and
    writes a line into the daemon log."""
    time_fact = clock.time_fact(clock.now())
    for path, attachment in zip(files, attachments, strict=True):
        total = checksum.from_bytes(attachment.content)
        ledger.addon_line_enter(
            book,
            questions.DISPATCH,
            {
                "channel": channel_name,
                "identifier": identifier,
                "path": str(path),
                "checksum": total,
                "time": time_fact,
            },
        )
        _log.info(
            wording.SEND.format(
                channel=channel_name, mark=mark, identifier=identifier, path=path, checksum=total
            )
        )
