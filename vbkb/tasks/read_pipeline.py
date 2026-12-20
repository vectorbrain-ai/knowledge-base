"""Read pipeline: read the files of a case — checksum, text cache, reader, archives.

Two steps, so that the caller can decide in between what is read (series):

1. `check_totals`: the checksum per file. If path, date and size agree with the last manifest,
   its checksum is adopted, otherwise the file is read once entirely.
2. `read`: the text per content. If it is in the text cache, the file is not opened and
   nothing is written to the ledger. Otherwise the tally rule decides: abandoned contents stay
   where they are, suspects (a crash on them) are read first one by one, the rest in parallel
   (`machine.worker`, in the deep scan `machine.worker_depth`). Every read attempt stands in
   `attempt`; the text that was read goes into the text cache. Containers — archives and mails
   with their attachments, both only when reading in and with building block `archives` — and
   their members are read afterwards one after the other, members like loose files under the
   path `<container> › <path in container>`, nested ones down to `features.archives.depth`.
   Without the building block a mail is a loose file.

A file that cannot be read is missing individually (`Without`); the rest is read. How it
failed is decided by the read pipeline: on the machine (locked, missing, network gone, program
or library missing, tool ended from outside, file just not reachable) it is `Environment` and
never counts; the deadline of a tool is a `Timeout`; any other error with a readable file is an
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
from vbkb.base import log
from vbkb.config import settings
from vbkb.rules import tally_rule
from vbkb.storage import file_store, ledger, text_cache
from vbkb.tasks import archives, attempt, reader

ARCHIVE_SEPARATOR = " › "
FEATURES_FROM = "feature archive off — content not read"
TOO_DEPTH = "nested too deeply, content not captured"
NOT_REMEMBER = "not remembered, stays open for the next run"
FROM_ARCHIVE = "not readable from the archive"
# Return values of a tool that was ended from outside (Ctrl+C, abort of the debugger).
FROM_OUTSIDE_FINISH = frozenset({0xC000013A, 0x40010004})

_TYPE = {
    text_cache.BEGINNING: domain.AttemptType.READ,
    text_cache.FULL: domain.AttemptType.DEPTH,
}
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
    archive, size, date). `ocr_pages` and `dimension_inch` exist only when freshly read.
    """

    rel_path: str
    checksum: str
    entry: text_cache.Entry
    from_cache: bool
    archive: str | None = None
    member: text_cache.ArchiveContent | None = None
    ocr_pages: tuple[int, ...] = ()
    dimension_inch: tuple[float, float] | None = None


@_fixed
class Without:
    """A file without result in this read; the rest counts.

    `error_type`: how this attempt failed (`environment` never counts and is not remembered,
    `error`, `timeout`); empty if no attempt was made because the content is `abandon`
    (then the type of the last failure). `checksum` is empty if even the checksum could not be
    formed.
    """

    rel_path: str
    checksum: str | None
    warning: str
    error_type: domain.Result | None = None
    abandon: tally_rule.FailType | None = None
    archive: str | None = None
    member: text_cache.ArchiveContent | None = None


Result = WasRead | Without
Known = Mapping[tuple[str, datetime, int], str]


def depth_readable(
    files: Iterable[file_store.File], extensions: Iterable[str]
) -> list[file_store.File]:
    """The files whose extension is in `extensions` (dot and case do not matter) and for which
    there is a reader of depth `text_cache.FULL`; the order stays."""
    desired = {extension.lower().lstrip(".") for extension in extensions}
    return [
        file
        for file in files
        if _extension(file.name) in desired
        and reader.has_reader(_extension(file.name), text_cache.FULL)
    ]


# --- Checksums --------------------------------------------------------------------------------


def check_totals(
    case: Path,
    files: Iterable[file_store.File],
    *,
    known: Known,
    values: settings.Settings,
    depth: str = text_cache.BEGINNING,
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

    totals = _parallel(a, files, _worker(values, depth))
    return {file.rel_path: total for file, total in zip(files, totals, strict=True)}


# --- Read -------------------------------------------------------------------------------------


def read(
    jobs: Iterable[Job],
    *,
    book: ledger.Ledger,
    dossier_id: str,
    run: str,
    values: settings.Settings,
    depth: str = text_cache.BEGINNING,
) -> dict[str, Result]:
    """Reads the jobs; one result per path in the order of the jobs, archive members
    right behind their archive. Identical contents are read once."""
    engine = _Engine(book=book, dossier_id=dossier_id, run=run, values=values, depth=depth)
    jobs = list(jobs)
    first: dict[str, Job] = {}
    for job in jobs:
        first.setdefault(job.checksum, job)
    loose = [a for a in first.values() if not engine.is_archive(a.rel_path)]
    archives_ = [a for a in first.values() if engine.is_archive(a.rel_path)]

    results: dict[str, list[Result]] = {}
    open_ = []
    for job in loose:
        entry = engine.look_up(job.checksum)
        if entry is None:
            open_.append(job)
        else:
            results[job.rel_path] = [engine.remember(job.rel_path, job.checksum, entry)]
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
        parallel, _parallel(engine.file, parallel, _worker(values, depth)), strict=True
    ):
        results[job.rel_path] = [result]
    for job in archives_:
        results[job.rel_path] = engine.archive(job)

    output: dict[str, Result] = {}
    for job in jobs:
        first_one = first[job.checksum]
        if first_one is job:
            items = results[job.rel_path]
        elif engine.is_archive(job.rel_path):
            items = engine.archive(job)
        else:
            items = [dataclasses.replace(results[first_one.rel_path][0], rel_path=job.rel_path)]
        for result in items:
            output[result.rel_path] = result
    return output


# --- The work of one call ---------------------------------------------------------------------


@dataclasses.dataclass
class _Engine:
    book: ledger.Ledger
    dossier_id: str
    run: str
    values: settings.Settings
    depth: str

    @property
    def type(self) -> domain.AttemptType:
        return _TYPE[self.depth]

    def is_archive(self, rel_path: str) -> bool:
        """Whether the file is a container: an archive or, with building block `archives`, a mail.
        Containers are opened only when reading in; the deep scan never reads them."""
        if self.depth != text_cache.BEGINNING:
            return False
        return archives.is_archive(_extension(rel_path)) or (
            self.values.enabled("archives") and _is_mail(rel_path, self.values)
        )

    def container_content(self, rel_path: str, path: Path) -> text_cache.Entry:
        """The table of contents of a container; a mail has its reader read it."""
        if _is_mail(rel_path, self.values):
            return _entry(reader.read(path, depth=self.depth, values=self.values), self.depth)
        return archives.content(path, values=self.values)

    def look_up(self, total: str) -> text_cache.Entry | None:
        """The text read, in the text cache; a locked entry is an `OSError`."""
        return text_cache.read(self.values.start.work_dir, self.depth, total)

    def remember(self, rel_path: str, total: str, entry: text_cache.Entry, **more) -> WasRead:
        return WasRead(rel_path=rel_path, checksum=total, entry=entry, from_cache=True, **more)

    def tallies(self, units: Sequence[tuple[str, str]]) -> dict[tuple[str, str], tally_rule.Tally]:
        if not units:
            return {}
        tally = attempt.tallies(
            self.book,
            kind=self.type,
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
        result = self.attempt(
            rel_path,
            total,
            test,
            lambda: reader.read(file(), depth=self.depth, values=self.values),
            archive=archive,
            member=member,
        )
        if isinstance(result, Without):
            return result
        entry = _entry(result, self.depth)
        text_cache.store(self.values.start.work_dir, self.depth, total, entry)
        return WasRead(
            rel_path=rel_path,
            checksum=total,
            entry=entry,
            from_cache=False,
            archive=archive,
            member=member,
            ocr_pages=result.ocr_pages,
            dimension_inch=result.dimension_inch,
        )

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
                kind=self.type,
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
            return [
                WasRead(
                    rel_path=job.rel_path,
                    checksum=job.checksum,
                    entry=entry,
                    from_cache=False,
                )
            ]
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
            return [
                WasRead(rel_path=rel_path, checksum=total, entry=entry, from_cache=False, **more)
            ]
        entry = self.look_up(total)
        if entry is not None:
            results: list[Result] = [self.remember(rel_path, total, entry, **more)]
        else:
            tally = self.tallies([(rel_path, total)])[(rel_path, total)]
            if tally.abandon:
                return [_abandon(rel_path, total, tally, **more)]
            was_read = self.attempt(
                rel_path,
                total,
                test,
                lambda: self.container_content(rel_path, file()),
                **more,
            )
            if isinstance(was_read, Without):
                return [was_read]
            entry = was_read
            text_cache.store(self.values.start.work_dir, self.depth, total, entry)
            results = [
                WasRead(rel_path=rel_path, checksum=total, entry=entry, from_cache=False, **more)
            ]
        return results + self.members(rel_path, entry.content, test, file, slot, level)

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
        rel_paths = {m.path: f"{archive_rel_path}{ARCHIVE_SEPARATOR}{m.path}" for m in content}
        results: dict[str, list[Result]] = {}
        missing = []
        for m in content:
            if archives.is_archive(_extension(m.path)):
                continue
            entry = self.look_up(m.checksum)
            if entry is None:
                missing.append(m)
            else:
                results[m.path] = [
                    self.remember(
                        rel_paths[m.path], m.checksum, entry, archive=archive_rel_path, member=m
                    )
                ]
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
            [m.path for m in too_read if reader.has_reader(_extension(m.path), self.depth)],
        )
        for m in too_read:
            need_file = reader.has_reader(_extension(m.path), self.depth)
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
    if isinstance(error, reader.ToolError) and _from_outside_finish(error.return_value):
        return domain.Environment(f"tool terminated from outside — {text}")
    if isinstance(error, _ACCESS):
        return domain.Environment(f"access failed — {text}")
    if not _reachable(test):
        return domain.Environment(f"file not reachable — {text}")
    if isinstance(error, domain.UnitError):
        return error
    return domain.UnitError(text)


def _from_outside_finish(return_value: int) -> bool:
    return return_value < 0 or (return_value & 0xFFFFFFFF) in FROM_OUTSIDE_FINISH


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


def _worker(values: settings.Settings, depth: str) -> int:
    return values.worker_depth() if depth == text_cache.FULL else values.worker()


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


def _entry(was_read: reader.WasRead, depth: str) -> text_cache.Entry:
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
        ocr_mode=was_read.ocr_mode if depth == text_cache.FULL else None,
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
        archive=archive,
        member=member,
    )
