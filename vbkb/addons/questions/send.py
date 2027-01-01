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
- **The way as the AI knows it** (`_places`): it sees the folders of the memory and the paths of the
  server in the pages, and mixes them. In front may stand a place it knows: the folder of the
  memory, that of a source in the memory, the last parts of the path of a volume. The rest is read
  as a way from the volume and as one in the memory: a dossier leads to the place in its key; a
  free folder has no key, on a further volume it has the name of the volume in front. All readings
  count, different files give the list. Only a dossier with its dossier folder in front means
  nothing but the place in its key (its way from the volume, if the drive has changed since). The
  key is trusted no more than the AI: its place must lie under a volume, and everything below
  applies to it too.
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
  **None** → say where it was searched and why each path did not count. If only some paths bring
  nothing, they follow the hit or the list with their reason.
- **Upper limit:** at most `questions.send.per_day` files per identifier and calendar day,
  counted from the table `questions_dispatch`; above that only a hint.
- **Off:** `questions.send.enabled` off, or a channel without size limit (it sends no files):
  the paths are ignored; the watcher only says that files are not sent.

The file store is read only through `storage.file_store`. Sending happens only through the
channel interface (`answer`, latch d) — the watcher does that; after sending, `remark` enters
every file with checksum into `questions_dispatch` and writes a line into the daemon log.
Unreachable volumes or files and an unreadable memory are `domain.Environment` (the message waits).
"""

import dataclasses
import os
import re
from collections.abc import Sequence
from pathlib import Path, PurePath
from typing import Any

from vbkb import domain
from vbkb.addons import questions
from vbkb.addons.questions import channel, state, wording
from vbkb.base import checksum, clock, log, rel_path_text
from vbkb.config import locations
from vbkb.rules import name_rule
from vbkb.storage import dossier_key, file_store, ledger, own_folders
from vbkb.tasks import dossier_assignment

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
    file; `found`: the same path has another file that counts."""

    rel_path: str
    reason: str
    code: str
    security: bool = False
    found: bool = False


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


def blocked(round_: Any, path: Path, *, own_only: bool = False) -> bool:
    """Whether reading in leaves out the file `path`, because the company blocked it or it is the
    program's own: a folder above it is on the exclusion list or blocklist of its volume or is an
    own folder (memory, inbox …), or its name is one to ignore. The volume is the deepest one that
    contains the file, as when reading in; if several are the same folder, the blocks of all
    count. The file need not exist, and it is not touched if a block hits its folder. If a volume
    is not readable: `domain.Environment` (then nobody knows).

    `own_only`, for whoever wants to store something there: only the own folders count, without the
    blocks of the company and the names to ignore. Then a volume in an own folder counts too, and
    if it cannot be told for one of the volumes whether an own folder lies there:
    `domain.Environment`."""
    rules = () if own_only else round_.value("storage.sources")
    # Not `volumes`: there each path stands once, but two types may share it with their own blocks.
    all_ = {volume for source in locations.compose(round_).sources for volume in source.volumes}
    locks = () if own_only else round_.value("storage.blocklist")
    checkers = []
    by_company = False
    for volume in all_:
        by_company |= name_rule.checker(volume.type, volume.path, rules, locks) is not None
        # A volume that is gone does not stop the files of the others, unless the company blocked
        # something: then `folders_to` raises below.
        below = path.is_relative_to(volume.path)
        own = own_folders.own(round_, volume.type, volume.path, sure=own_only or below)
        checker = name_rule.checker(volume.type, volume.path, rules, [*locks, *own])
        if checker is not None:
            checkers.append((volume.path, checker))
    if checkers:
        # Own folders alone: only the volumes they lie on are asked.
        asked = {volume.path for volume in all_} if by_company else {root for root, _ in checkers}
        for folder in file_store.folders_to(asked, path):
            for root, checker in checkers:
                if root != folder.volume:
                    continue
                # A lock by identifier cannot be ruled out if the folder does not show its own.
                if checker(folder) or (folder.denied and checker.lock_identifiers):
                    return True
    if own_only:
        location = locations.compose(round_)
        places = (location.memory, location.work_dir, location.log_folder, location.inbox)
        # One that is not entered yet lies nowhere. The same four as `own_folders._folders`.
        entered = [place for place in places if place.is_absolute()]
        return any(own_folders.lies_in(path.parent, place) for place in entered)
    return file_store.ignored(path, round_.value("read.ignore_file_names"))


def _under(path: Path, volume: locations.Volume) -> Occurrence | None:
    file = file_store.file_under(volume.path, path)
    if file is None:
        return None
    return Occurrence(path=path, volume=volume, file=file)


def _behind(parts: tuple[str, ...], front: Sequence[str]) -> tuple[str, ...]:
    """The parts behind `front`; none if the way does not start with it."""
    start = parts[: len(front)]
    if [os.path.normcase(part) for part in start] != [os.path.normcase(part) for part in front]:
        return ()
    return parts[len(front) :]


def _behind_end(parts: tuple[str, ...], folder: PurePath) -> list[tuple[str, ...]]:
    """The parts behind the last parts of the path of `folder`, if the way starts with some; a
    share and a drive letter are such parts too."""
    drive = [part.rstrip(":") for part in name_rule.parts(folder.drive)]
    names = [*drive, *folder.parts[1:]]
    ends = (names[start:] for start in range(len(names)))
    return [rest for end in ends if (rest := _behind(parts, end))]


def behind_known_places(
    round_: Any, rel_path: str
) -> list[tuple[str, tuple[locations.Volume, ...]]]:
    """What is left of a way if a place stands in front that the AI knows from the memory — the type
    of a source, its folder in the memory or the last parts of the path of a volume — and the
    volumes this place means."""
    parts = tuple(rel_path.split("/"))
    rests = []
    for source in locations.compose(round_).sources:
        rule = round_.source(source.type)
        for front in (rule["type"], rule["dossier_folder"]):
            if front and (rest := _behind(parts, Path(front).parts)):
                rests.append(("/".join(rest), tuple(source.volumes)))
        for volume in source.volumes:
            rests += [("/".join(rest), (volume,)) for rest in _behind_end(parts, volume.path)]
    return rests


def _dossier_places(
    location: locations.Locations, source: locations.Source, way: tuple[str, ...]
) -> list[tuple[locations.Volume, Path]]:
    """The place on the server for a way that starts with a dossier of the source, from its key;
    none without a usable key. After a change of the drive the path in the key lies under no volume
    of the source until the case is read again; then its way from the volume counts, under the
    volumes of the source. If the memory is not readable: `domain.Environment`."""
    name, *rest = way
    # Such a name is no dossier; opening it would look like an unreadable memory.
    if (
        not rest
        or rel_path_text.FORBIDDEN_IN_FILE_NAMES.search(name)
        or rel_path_text.too_long(name)
    ):
        return []
    dossier = source.dossier_folder / name
    try:
        location.memory.stat()  # otherwise a missing memory would be a missing key
        key = dossier_key.read(dossier)
    except dossier_key.Unreadable:
        return []
    except OSError as error:
        if dossier.is_file():
            return []
        raise domain.Environment(
            f"Memory unreadable: {dossier} ({log.error_text(error)})"
        ) from error
    if key is None or key.path is None or ".." in key.path.parts:
        return []
    if os.name == "nt" and any(":" in part for part in key.path.parts[1:]):
        return []  # as in `_candidates`
    own = (volume for volume in source.volumes if key.path.is_relative_to(volume.path))
    if volume := next(own, None):
        return [(volume, key.path.joinpath(*rest))]
    folder, code = rel_path_check(key.folder_name or "")
    if code:
        return []
    return [(volume, volume.path.joinpath(folder, *rest)) for volume in source.volumes]


def _free_places(
    round_: Any, source: locations.Source, way: str
) -> list[tuple[locations.Volume, Path]]:
    """The places on the server for a way below the folder of the free folders: per volume that of
    the folder with this name, and that of a loose file."""
    rule = round_.source(source.type)
    places = []
    for volume in source.volumes:
        front = name_rule.unit(rule, source, volume, "").name
        rest = way.removeprefix(front).split("/")
        # Behind the name of the volume a `..` is new, `rel_path_check` could not see it.
        if way.startswith(front) and ".." not in rest:
            places.append((volume, volume.path.joinpath(*rest)))
    for volume in source.own_volumes:
        folder, _, name = way.rpartition("/")
        if folder == dossier_assignment.loose_name(volume):
            places.append((volume, volume.path / name))
    return places


def _places(
    round_: Any, parts: tuple[str, ...]
) -> tuple[list[tuple[locations.Volume, Path]], bool]:
    """The places on the server a way can mean — and whether it is the only one (a dossier with its
    dossier folder in front)."""
    location = locations.compose(round_)
    readings = []
    for source in location.sources:
        rule = round_.source(source.type)
        rest = _behind(parts, Path(rule["dossier_folder"] or rule["type"]).parts)
        if rest and source.dossier_folder and (here := _dossier_places(location, source, rest)):
            return here, True
        readings += [(source, way, source.volumes) for way in (parts, rest) if way]
        for volume in source.volumes:
            readings += [(source, way, (volume,)) for way in _behind_end(parts, volume.path)]
    places = [(volume, Path(volume.path.anchor).joinpath(*parts)) for volume in volumes(round_)]
    for source, way, below in readings:
        places += [(volume, volume.path.joinpath(*way)) for volume in below]
        if source.dossier_folder is None:
            free = _free_places(round_, source, "/".join(way))
            places += [place for place in free if place[0] in below]
        else:
            places += _dossier_places(location, source, way)
    return places, False


def _candidates(round_: Any, rel_path: str) -> tuple[list[Occurrence], bool]:
    """The files for a way, each once — and whether one of the places is blocked (there it is not
    even looked up whether the file exists). If the only place of a way behind the folder of the
    memory has no file, the way still counts as it is written."""
    if os.name == "nt" and ":" in rel_path:
        return [], False  # no name has a colon there; it would be a second spelling of a folder
    parts = tuple(rel_path.split("/"))
    if os.name != "nt" and any(len(part.encode("utf-8", "replace")) > 255 for part in parts):
        return [], False  # no file has such a name there, and looking it up is an error
    places: list[tuple[locations.Volume, Path]] = []
    barred = False
    for way in (*_behind_end(parts, locations.compose(round_).memory), parts):
        here, only = _places(round_, way)
        if not only:
            places += here
            continue
        find, barred_here = _files(round_, here)
        barred = barred or barred_here
        if find or way == parts:
            return find, barred
    find, barred_here = _files(round_, places)
    return find, barred or barred_here


def _files(
    round_: Any, places: Sequence[tuple[locations.Volume, Path]]
) -> tuple[list[Occurrence], bool]:
    """The files at these places, only under their volume, each once, also behind a link — and
    whether a place is blocked."""
    find: dict[Path, Occurrence] = {}
    barred: set[Path] = set()
    for volume, path in dict.fromkeys(places):
        if path in find or path in barred or not path.is_relative_to(volume.path):
            continue
        if blocked(round_, path):
            barred.add(path)
            continue
        occurrence = _under(path, volume)
        if occurrence is not None and _real(occurrence) not in map(_real, find.values()):
            find[path] = occurrence
    return list(find.values()), bool(barred)


def _real(occurrence: Occurrence) -> Path:
    """The file behind links, seen from its volume."""
    return occurrence.volume.path / occurrence.file.rel_path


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
        candidates, barred = _candidates(query.round, rel_path)
        if not candidates:
            refuse.append(_blocked(text.strip()) if barred else _missing(text.strip()))
        elif barred:
            _log_refuse(query, _blocked(text.strip()))
        found = any(not _too_large(occurrence, query) for occurrence in candidates)
        for occurrence in candidates:
            too_large = _too_large(occurrence, query)
            if too_large:
                refuse.append(
                    Refuse(
                        rel_path=text.strip(),
                        reason=too_large,
                        code=_too_large_code(occurrence, query),
                        found=found,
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
    several → list (remembered), none → where it was searched. Below a hit or a list stand the
    paths of which nothing comes."""
    hit, refuse, all_ = search(query, files)
    if not hit:
        return Dispatch(text=_none(refuse, all_))
    dispatch = _list(query, hit) if len(hit) > 1 else _one(query, hit[0])
    text = "\n\n".join(part for part in (dispatch.text, _partly(refuse)) if part)
    return dataclasses.replace(dispatch, text=text)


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
    lines += [_none_line(a) for a in refuse]
    return "\n".join(lines)


def _none_line(refuse: Refuse) -> str:
    return wording.text("questions.none_line", rel_path=refuse.rel_path, reason=refuse.reason)


def _partly(refuse: Sequence[Refuse]) -> str:
    """The refused paths of which no file comes, each line once; empty if there is none."""
    lines = dict.fromkeys(_none_line(a) for a in refuse if a.code != "empty" and not a.found)
    return "\n".join([wording.text("questions.partly"), *lines]) if lines else ""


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
