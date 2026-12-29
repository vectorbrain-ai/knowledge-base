"""Read pipeline: read the files of a case — checksum, text cache, reader, archives.

Two steps, so that the caller can decide in between what is read (series):

1. `check_totals`: the checksum per file. If path, date and size agree with the last manifest,
   its checksum is adopted, otherwise the file is read once entirely.
2. `read`: the text per content. If it is in the text cache, the file is not opened and
   nothing is written to the ledger. Otherwise the tally rule decides: abandoned contents stay
   where they are, suspects (a crash on them) are read first one by one, the rest in parallel
   (`machine.worker`). Every read attempt stands in `attempt`; the text that was read goes into
   the text cache. Containers — archives and mails with their attachments, both only with building
   block `archives` — and their members are read afterwards one after the other, members like
   loose files under the path `<container> › <path in container>`, nested ones down to
   `features.archives.depth`.
   Without the building block a mail is a loose file.

A file that cannot be read is missing individually (`Without`); the rest is read. A text with
missing pages is read again once the page limit allows more of them (`WasRead.failed`) or, if pages
failed, on a request; it stays if that fails, and losing a page recognized before is a failure.
How it failed is decided by the read pipeline: on the machine (locked, missing, network gone,
program or library missing, tool ended from outside, file just not reachable) it is `Environment`
and never counts; the deadline of a tool is a `Timeout`; any other error with a readable file is an
error of the file. A crash (base exception) goes out unchecked.
"""

import contextlib
import dataclasses
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any, TypeVar

from vbkb import domain
from vbkb.base import log, rel_path_text
from vbkb.config import settings
from vbkb.rules import document_rule, tally_rule
from vbkb.storage import file_store, ledger, text_cache
from vbkb.tasks import archives, attempt, reader

FEATURES_FROM = "feature archive off — content not read"
TOO_DEPTH = "nested too deeply, content not captured"
NOT_REMEMBER = "not remembered, stays open for the next run"
FROM_ARCHIVE = "not readable from the archive"

# Access errors are environment, whether or not the file is reachable again afterwards.
_ACCESS = (PermissionError, FileNotFoundError, TimeoutError, ConnectionError)

_log = log.logger(__name__)
_fixed = dataclasses.dataclass(frozen=True, kw_only=True)
_T = TypeVar("_T")


# --- Data types -------------------------------------------------------------------------------


@_fixed
class Job:
    """A file that is to be read: path in the case (with `/`), full path, checksum."""

    rel_path: str
    path: Path
    checksum: str


@_fixed
class WasRead:
    """The text read from a file or an archive member.

    `from_cache`: from the text cache, the file was not opened. `archive` is the path of the
    archive the member comes from, `member` its entry in the table of contents (path in the
    archive, size, date). `entry.text` is only the beginning (`BEGINNING_CHAR`): the texts of a
    large case together do not fit into memory, the whole one is in the text cache. `with_text`:
    whether the whole one contains anything. `failed`: the text was cut off at a page limit,
    reading more of it failed for this reason and is still to be tried again; empty once it was
    given up.
    """

    rel_path: str
    checksum: str
    entry: text_cache.Entry
    with_text: bool
    from_cache: bool
    archive: str | None = None
    member: text_cache.ArchiveContent | None = None
    failed: str | None = None


@_fixed
class Without:
    """A file without result in this read; the rest counts.

    `error_type`: how this attempt failed (`environment` never counts and is not remembered,
    `error`, `timeout`); empty if no attempt was made because the content is `abandon`
    (then the type of the last failure). `page_late`: the deadline per scanned page was the reason.
    `checksum` is empty if even the checksum could not be formed.
    """

    rel_path: str
    checksum: str | None
    warning: str
    error_type: domain.Result | None = None
    abandon: tally_rule.FailType | None = None
    page_late: bool = False
    archive: str | None = None
    member: text_cache.ArchiveContent | None = None

    @property
    def not_readable(self) -> tally_rule.FailType | None:
        """The type under which the page calls the file "not readable" (index, inventory, number of
        documents): given up, or already the first error at the file itself. Empty after a first
        timeout and a problem of the machine."""
        if self.error_type is domain.Result.ERROR:
            return tally_rule.FailType.ERROR
        return self.abandon

    @property
    def failed(self) -> str | None:
        """Why the next sweep must read the file anew; empty once it was given up."""
        return self.warning if self.abandon is None else None


Result = WasRead | Without
Known = Mapping[tuple[str, datetime, int], str]


# --- Checksums --------------------------------------------------------------------------------


def check_totals(
    case: Path,
    files: Iterable[file_store.File],
    *,
    known: Known,
    values: settings.Settings,
) -> dict[str, str | Without]:
    """The checksum per path, in parallel; `known` is `manifest.known_check_totals` of the last
    manifest. If a file is not readable, a `Without` stands there (environment, not in the
    ledger)."""
    files = list(files)
    case = Path(case)

    def a(file: file_store.File) -> str | Without:
        adopt = known.get((file.rel_path, file.date, file.size))
        if adopt is not None:
            return adopt
        try:
            return file_store.checksum_read(case / file.rel_path)
        except domain.Environment as error:
            return _without(file.rel_path, None, error)

    totals = _parallel(a, files, values.worker())
    return {file.rel_path: total for file, total in zip(files, totals, strict=True)}


# --- Read -------------------------------------------------------------------------------------


def read(
    jobs: Iterable[Job],
    *,
    book: ledger.Ledger,
    dossier_id: str,
    run: str,
    values: settings.Settings,
    again: bool = False,
) -> dict[str, Result]:
    """Reads the jobs; one result per path in the order of the jobs, archive members
    right behind their archive. Identical contents are read once; only a text that is read again
    and still misses pages is tried anew at each archive it lies in. `again` (a request): texts
    with failed pages are read again."""
    engine = _Engine(book=book, dossier_id=dossier_id, run=run, values=values, again=again)
    jobs = list(jobs)
    first: dict[str, Job] = {}
    for job in jobs:
        first.setdefault(job.checksum, job)
    loose = [a for a in first.values() if not is_container(a.rel_path, values)]
    archives_ = [a for a in first.values() if is_container(a.rel_path, values)]

    results: dict[str, list[Result]] = {}
    open_ = []
    for job in loose:
        cached = engine.look_up(job.rel_path, job.checksum)
        if cached is None:
            open_.append(job)
        else:
            results[job.rel_path] = [cached]
    tallies = engine.tallies([(a.rel_path, a.checksum) for a in open_])
    single, parallel = [], []
    for job in open_:
        tally = tallies[(job.rel_path, job.checksum)]
        if tally.abandon:
            results[job.rel_path] = [_abandon(job.rel_path, job.checksum, tally)]
        elif tally.suspicion:
            single.append(job)
        else:
            parallel.append(job)
    for job in single:
        results[job.rel_path] = [engine.file(job)]
    for job, result in zip(
        parallel, _parallel(engine.file, parallel, values.worker()), strict=True
    ):
        results[job.rel_path] = [result]
    for job in archives_:
        results[job.rel_path] = engine.archive(job)

    output: dict[str, Result] = {}
    for job in jobs:
        first_one = first[job.checksum]
        if first_one is job:
            items = results[job.rel_path]
        elif is_container(job.rel_path, values):
            items = engine.archive(job)
        else:
            items = [dataclasses.replace(results[first_one.rel_path][0], rel_path=job.rel_path)]
        for result in items:
            output[result.rel_path] = engine.keep_cut(result)
    return output


def is_container(rel_path: str, values: settings.Settings) -> bool:
    """Whether a file can have members: an archive or, with building block `archives`, a mail."""
    return archives.is_archive(_extension(rel_path)) or (
        values.enabled("archives") and _is_mail(rel_path, values)
    )


# --- The work of one call ---------------------------------------------------------------------


@dataclasses.dataclass
class _Engine:
    book: ledger.Ledger
    dossier_id: str
    run: str
    values: settings.Settings
    again: bool
    # Texts from the text cache that are to be read again, see `look_up`.
    cut: dict[str, WasRead] = dataclasses.field(default_factory=dict)

    def container_content(self, rel_path: str, path: Path) -> text_cache.Entry:
        """The table of contents of a container; a mail has its reader read it."""
        if _is_mail(rel_path, self.values):
            return _entry(reader.read(path, values=self.values))
        return archives.content(path, values=self.values)

    def look_up(self, rel_path: str, total: str, **more) -> WasRead | None:
        """The text read, in the text cache; a locked entry is an `OSError`. A text that was cut
        off at a page limit counts as missing once `read.ocr_pages` allows more pages, one with
        failed pages if the case is read `again`. An entry "without reader" counts as missing for a
        file that can be read: the same content under an extension added later."""
        entry = text_cache.read(self.values.start.work_dir, total)
        member = more.get("member")
        # The name the reader sees: a member `.pdf` has no extension, unlike its path in the case.
        extension = _extension(member.path if member else rel_path)
        if entry is None or (
            entry.text_source == "ohne-leser"
            and (reader.has_reader(extension) or archives.is_archive(extension))
        ):
            return None
        cached = _was_read(rel_path, total, entry, from_cache=True, **more)
        if not (self.more_allowed(entry) or (self.again and entry.pages_failed)):
            return cached
        self.cut[total] = cached
        return None

    def more_allowed(self, entry: text_cache.Entry) -> bool:
        limit = entry.ocr_limit
        return limit is not None and not 0 < self.values.value("read.ocr_pages") <= limit

    def keep_cut(self, result: Result) -> Result:
        """If reading more of a cut-off text failed or was given up, the text there was so far. The
        case is due again only for pages allowed now, not for failed ones: that takes a request."""
        if isinstance(result, WasRead) or result.checksum not in self.cut:
            return result
        kept = self.cut[result.checksum]
        return dataclasses.replace(
            kept,
            rel_path=result.rel_path,
            archive=result.archive,
            member=result.member,
            failed=result.failed if self.more_allowed(kept.entry) else None,
        )

    def tallies(self, units: Sequence[tuple[str, str]]) -> dict[tuple[str, str], tally_rule.Tally]:
        if not units:
            return {}
        tally = attempt.tallies(
            self.book,
            kind=domain.AttemptType.READ,
            dossier_id=self.dossier_id,
            units=[_unit(rel_path, total) for rel_path, total in units],
            run=self.run,
        )
        return {(rel_path, total): tally[_unit(rel_path, total)] for rel_path, total in units}

    # --- a loose file or a member ---

    def file(self, job: Job) -> Result:
        return self.read_with_reader(
            job.rel_path, job.checksum, test=job.path, file=lambda: job.path
        )

    def read_with_reader(
        self,
        rel_path: str,
        total: str,
        *,
        test: Path,
        file: Callable[[], Path],
        archive: str | None = None,
        member: text_cache.ArchiveContent | None = None,
    ) -> Result:
        entry = self.attempt(
            rel_path,
            total,
            test,
            lambda: self.read_whole(total, file()),
            archive=archive,
            member=member,
        )
        if isinstance(entry, Without):
            return entry
        text_cache.store(self.values.start.work_dir, total, entry)
        return _was_read(rel_path, total, entry, archive=archive, member=member)

    def read_whole(self, total: str, path: Path) -> text_cache.Entry:
        """What the reader delivers. Reading a text again can miss pages recognized before (busy
        machine, lower page limit); that is a failure, so that `keep_cut` keeps the text so far."""
        entry = _entry(reader.read(path, values=self.values))
        before = text_cache.read(self.values.start.work_dir, total) if total in self.cut else None
        if before is not None:
            lost = reader.recognized_pages(before.text) - reader.recognized_pages(entry.text)
            if lost:
                pages = ", ".join(sorted(lost, key=int))
                raise domain.UnitError(f"pages recognized before are missing now: {pages}")
        return entry

    def attempt(
        self,
        rel_path: str,
        total: str,
        test: Path,
        tasks: Callable[[], _T],
        *,
        archive: str | None,
        member: text_cache.ArchiveContent | None,
    ) -> _T | Without:
        """A read attempt in `attempt`; what fails is classified and returned as `Without`.
        The only place that catches everything per file — base exceptions pass through."""
        try:
            with attempt.attempt(
                self.book,
                kind=domain.AttemptType.READ,
                dossier_id=self.dossier_id,
                run=self.run,
                unit=_unit(rel_path, total),
            ):
                try:
                    return tasks()
                except Exception as error:
                    classify = _classify(error, test)
                    if classify is error:
                        raise
                    raise classify from error
        except (domain.Environment, domain.UnitError) as error:
            return _without(rel_path, total, error, archive=archive, member=member)

    # --- Archives ---

    def archive(self, job: Job) -> list[Result]:
        if not self.values.enabled("archives"):
            entry = _without_content(FEATURES_FROM, "baustein-aus")
            return [_was_read(job.rel_path, job.checksum, entry)]
        with contextlib.ExitStack() as stack:
            slot = _Slot(lambda: stack.enter_context(archives.workplace(self.values)))
            return self.archive_read(
                job.rel_path,
                job.checksum,
                test=job.path,
                file=lambda: job.path,
                slot=slot,
                level=1,
            )

    def archive_read(
        self,
        rel_path: str,
        total: str,
        *,
        test: Path,
        file: Callable[[], Path],
        slot: "_Slot",
        level: int,
        archive: str | None = None,
        member: text_cache.ArchiveContent | None = None,
    ) -> list[Result]:
        """An archive and its members; `file` supplies the location of the archive only when it is
        needed (a member of an archive is fetched out for that)."""
        more = {"archive": archive, "member": member}
        if level > self.values.value("features.archives.depth"):
            entry = _without_content(TOO_DEPTH, "zu-tief")
            return [_was_read(rel_path, total, entry, **more)]
        container = self.look_up(rel_path, total, **more)
        if container is None:
            tally = self.tallies([(rel_path, total)])[(rel_path, total)]
            if tally.abandon:
                return [_abandon(rel_path, total, tally, **more)]
            entry = self.attempt(
                rel_path,
                total,
                test,
                lambda: self.container_content(rel_path, file()),
                **more,
            )
            if isinstance(entry, Without):
                return [entry]
            text_cache.store(self.values.start.work_dir, total, entry)
            container = _was_read(rel_path, total, entry, **more)
        members = self.members(rel_path, container.entry.content, test, file, slot, level)
        return [container, *members]

    def members(
        self,
        archive_rel_path: str,
        content: Sequence[text_cache.ArchiveContent],
        test: Path,
        archive_file: Callable[[], Path],
        slot: "_Slot",
        level: int,
    ) -> list[Result]:
        """The members of an archive one after the other; only what is missing in the text cache
        and has a reader is fetched out, all in one go."""
        front = f"{archive_rel_path}{rel_path_text.ARCHIVE_SEPARATOR}"
        rel_paths = {m.path: f"{front}{m.path}" for m in content}
        results: dict[str, list[Result]] = {}
        missing = []
        for m in content:
            if archives.is_archive(_extension(m.path)):
                continue
            cached = self.look_up(rel_paths[m.path], m.checksum, archive=archive_rel_path, member=m)
            if cached is None:
                missing.append(m)
            else:
                results[m.path] = [cached]
        tallies = self.tallies([(rel_paths[m.path], m.checksum) for m in missing])
        too_read = []
        for m in missing:
            tally = tallies[(rel_paths[m.path], m.checksum)]
            if tally.abandon:
                results[m.path] = [
                    _abandon(
                        rel_paths[m.path], m.checksum, tally, archive=archive_rel_path, member=m
                    )
                ]
            else:
                too_read.append(m)
        fetch = _Fetch(
            archive_file,
            slot,
            self.values,
            [m.path for m in too_read if reader.has_reader(_extension(m.path))],
        )
        for m in too_read:
            need_file = reader.has_reader(_extension(m.path))
            results[m.path] = [
                self.read_with_reader(
                    rel_paths[m.path],
                    m.checksum,
                    test=test,
                    # Without a reader the reader does not read the file, it only names it.
                    file=(lambda m=m: fetch.file(m.path))
                    if need_file
                    else (lambda m=m: Path(m.path)),
                    archive=archive_rel_path,
                    member=m,
                )
            ]
        for m in content:
            if archives.is_archive(_extension(m.path)):
                results[m.path] = self.archive_read(
                    rel_paths[m.path],
                    m.checksum,
                    test=test,
                    file=lambda m=m: fetch.file(m.path),
                    slot=slot,
                    level=level + 1,
                    archive=archive_rel_path,
                    member=m,
                )
        return [e for m in content for e in results[m.path]]


class _Slot:
    """Fresh subfolders in the workplace of the archive; the workplace comes into being only when
    something is really fetched out."""

    def __init__(self, open_: Callable[[], Path]) -> None:
        self._open = open_
        self._folder: Path | None = None
        self._number = 0

    def new(self) -> Path:
        if self._folder is None:
            self._folder = self._open()
        self._number += 1
        folder = self._folder / f"h{self._number}"
        folder.mkdir()
        return folder


class _Fetch:
    """Fetches the members of an archive out in one go at the first need; later requests
    one by one. If fetching out fails, every member concerned fails with the same error."""

    def __init__(
        self,
        archive_file: Callable[[], Path],
        slot: _Slot,
        values: settings.Settings,
        desired: list[str],
    ) -> None:
        self._archive_file = archive_file
        self._slot = slot
        self._values = values
        self._desired = list(desired)
        self._fetched: dict[str, Path] = {}
        self._attempt: set[str] = set()
        self._error: dict[str, Exception] = {}

    def file(self, path: str) -> Path:
        if path not in self._attempt:
            selection = list(
                dict.fromkeys([path, *(w for w in self._desired if w not in self._attempt)])
            )
            self._attempt.update(selection)
            try:
                source = self._archive_file()
                fetch = (
                    reader.attachment_fetch
                    if _is_mail(source.name, self._values)
                    else archives.fetch
                )
                self._fetched.update(
                    fetch(source, selection, self._slot.new(), values=self._values)
                )
            except (domain.Environment, domain.UnitError, OSError) as error:
                self._error.update(dict.fromkeys(selection, error))
                raise
        if path in self._error:
            raise self._error[path]
        if path not in self._fetched:
            raise domain.Environment(f"{path}: {FROM_ARCHIVE}")
        return self._fetched[path]


# --- Classify ---------------------------------------------------------------------------------


def _classify(error: Exception, test: Path) -> Exception:
    """Classifies an error when reading a file: `Environment`, `Timeout` or
    an error of the file (`UnitError`)."""
    if isinstance(error, (domain.Environment, domain.Timeout)):
        return error
    text = log.error_text(error)
    text = f"{type(error).__name__}: {text}" if text != type(error).__name__ else text
    if isinstance(error, reader.ToolError) and error.from_outside:
        return domain.Environment(f"tool terminated from outside — {text}")
    if isinstance(error, _ACCESS):
        return domain.Environment(f"access failed — {text}")
    if not _reachable(test):
        return domain.Environment(f"file not reachable — {text}")
    if isinstance(error, domain.UnitError):
        return error
    return domain.UnitError(text)


def _reachable(path: Path) -> bool:
    """Whether the file on the file store can be opened and read right now; a read error after
    opening counts like an error when opening."""
    try:
        with file_store.open_file(path) as stream:
            stream.read(1)
    except (domain.Environment, OSError):
        return False
    return True


# --- Helpers ----------------------------------------------------------------------------------


def _parallel(function: Callable[[Any], _T], inputs: list, worker: int) -> list[_T]:
    """Results in the order of the inputs; if one ends with a base exception (crash),
    nothing new begins any more, and it goes out."""
    if not inputs:
        return []
    with ThreadPoolExecutor(max_workers=max(1, min(worker, len(inputs)))) as pool:
        futures = [pool.submit(function, input_) for input_ in inputs]
        try:
            return [future.result() for future in futures]
        finally:
            for future in futures:
                future.cancel()


def _unit(rel_path: str, total: str) -> domain.AttemptFile:
    return domain.AttemptFile(rel_path=rel_path, checksum=total)


def _extension(rel_path: str) -> str:
    return Path(rel_path.rpartition("/")[2]).suffix[1:].lower()


def _is_mail(rel_path: str, values: settings.Settings) -> bool:
    extensions = {e.strip().lstrip(".").lower() for e in values.value("read.mail_extensions")}
    return _extension(rel_path) in extensions


def _entry(was_read: reader.WasRead) -> text_cache.Entry:
    return text_cache.Entry(
        kind=was_read.kind,
        text_source=was_read.text_source,
        text=was_read.text,
        truncated=was_read.truncated,
        warning=was_read.warning or None,
        subject=was_read.subject or None,
        sender=was_read.sender or None,
        date_mail=was_read.date_mail,
        attachments=tuple(was_read.attachments),
        content=tuple(was_read.content),
        ocr_limit=was_read.ocr_limit,
        pages_failed=was_read.pages_failed,
    )


def _was_read(
    rel_path: str, total: str, entry: text_cache.Entry, *, from_cache: bool = False, **more
) -> WasRead:
    return WasRead(
        rel_path=rel_path,
        checksum=total,
        entry=dataclasses.replace(entry, text=entry.text[: document_rule.BEGINNING_CHAR]),
        with_text=document_rule.has_text(entry.text),
        from_cache=from_cache,
        **more,
    )


def _without_content(warning: str, source: str) -> text_cache.Entry:
    """An archive that was not looked into; never goes into the text cache."""
    return text_cache.Entry(
        kind=archives.KIND, text_source=source, text="", truncated=False, warning=warning
    )


def _without(
    rel_path: str,
    total: str | None,
    error: Exception,
    *,
    archive: str | None = None,
    member: text_cache.ArchiveContent | None = None,
) -> Without:
    reason = log.error_text(error)
    if isinstance(error, domain.Timeout):
        kind, warning = domain.Result.TIMEOUT, f"took too long — {reason}"
    elif isinstance(error, domain.Environment):
        kind, warning = domain.Result.ENVIRONMENT, f"{reason} — {NOT_REMEMBER}"
    else:
        kind, warning = domain.Result.ERROR, f"could not be read — {reason}"
    _log.warning("Read: %s — %s", rel_path, warning)
    return Without(
        rel_path=rel_path,
        checksum=total,
        warning=warning,
        error_type=kind,
        page_late=reader.PAGE_DEADLINE in reason,
        archive=archive,
        member=member,
    )


def _abandon(
    rel_path: str,
    total: str,
    tally: tally_rule.Tally,
    *,
    archive: str | None = None,
    member: text_cache.ArchiveContent | None = None,
) -> Without:
    last = tally.failures[-1]
    return Without(
        rel_path=rel_path,
        checksum=total,
        warning=f"unreadable — given up after {tally.unsuccessful} unsuccessful attempts "
        f"({last.type})",
        abandon=last.type,
        page_late=reader.PAGE_DEADLINE in (last.reason or ""),
        archive=archive,
        member=member,
    )
