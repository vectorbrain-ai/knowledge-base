"""Archives: recognize, look inside and fetch single members — never on the file store.

Looking inside delivers the text cache entry for the archive: kind `archive`, no text of its
own, the table of contents with path, size, date and checksum per file (folders are dropped).
ZIP and TAR (also compressed) are read by the program itself, RAR, 7z and ZIP with rare methods
through `tar` (`machine.tar`), unpacked into a folder of their own under
`<work_dir>\\running\\archives\\`, which disappears afterwards. Only what is requested is fetched,
with its name preserved.

A broken archive is no error: empty table of contents and the warning `archives.not_readable`
("Gepackte Datei nicht lesbar (…)"). Encrypted members are dropped with a warning. If `tar` is
missing, that is `Environment`; if it exceeds its deadline (`features.archives.deadline_s`), a
`Timeout`. If the feature `archives` is off, the module opens no archive (`FeatureDisabled`).
"""

import contextlib
import gzip
import lzma
import os
import re
import secrets
import shutil
import stat
import tarfile
import zipfile
import zlib
from collections.abc import Iterator, Sequence
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

from vbkb import domain
from vbkb.base import checksum, files, log, processes, rel_path_text
from vbkb.config import settings
from vbkb.render import wording
from vbkb.storage import file_store, text_cache

EXTENSIONS = frozenset({"zip", "rar", "7z", "tar", "tgz", "gz"})
KIND = "archive"
# Former beginnings of the warning `archives.not_readable`: it stays in the memory in the words
# of its time until the file changes and is read again.
FORMER_NOT_READABLE = ("Archiv nicht lesbar (", "Archive not readable (")
SOURCE_ZIP = "zipfile"
SOURCE_TAR = "tarfile"
SOURCE_PROGRAM = "tar"

RUNNING = "running"
ARCHIVE_FOLDER = "archives"

REPLACE_NAME = "file"
"""Stored name of a member whose last name part is empty, `.` or `..`."""
TAR_MISSING = "tar missing (machine.tar: {}) — set it up on the machine"

_UTF8_INDICATOR = 0x800
_ENCRYPTION_INDICATOR = 0x1
_BROKEN = (
    zipfile.BadZipFile,
    tarfile.TarError,
    zlib.error,
    EOFError,
    gzip.BadGzipFile,
    lzma.LZMAError,
)
_UMLAUTS = frozenset("äöüÄÖÜß")
_ITSELF_ZIP = frozenset({"zip"})
_ITSELF_TAR = frozenset({"tar", "tgz", "gz"})

_log = log.logger(__name__)


class FeatureDisabled(RuntimeError):
    """An archive was supposed to be opened although the feature `archives` is off."""


# --- Recognize ----------------------------------------------------------------------------------


def not_readable_prefix() -> tuple[str, ...]:
    """The beginnings of the warning `archives.not_readable` before the reason, in the configured
    language and in its former words — that is how the reconcile recognizes an unreadable
    archive."""
    marker = "\x00"
    now = wording.text("archives.not_readable", reason=marker).partition(marker)[0]
    return (now, *FORMER_NOT_READABLE)


def is_archive(extension: str) -> bool:
    """Whether the extension (with or without dot, case-insensitive) names an archive."""
    return extension.strip().lstrip(".").lower() in EXTENSIONS


def name(raw: bytes) -> str:
    """Name of a ZIP member without a UTF-8 flag: UTF-8, otherwise CP850 or CP1252 — the
    reading with more umlauts and letters wins, in a tie CP850 (Explorer ZIP)."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    variant = []
    for charset in ("cp850", "cp1252"):
        with contextlib.suppress(UnicodeDecodeError):
            variant.append(raw.decode(charset))
    return max(variant, key=_scoring)


def _scoring(text: str) -> int:
    return sum(2 if z in _UMLAUTS else 1 if z.isalpha() else 0 for z in text if ord(z) > 127)


# --- Look inside --------------------------------------------------------------------------------


def content(path: Path, *, values: settings.Settings) -> text_cache.Entry:
    """The table of contents of the archive as a text cache entry.

    If the file is missing or not readable, the `OSError` goes out; whether that is down to the
    file or the machine is decided by the caller.
    """
    _features(values)
    path = Path(path)
    extension = _extension(path)
    if extension in _ITSELF_ZIP:
        try:
            return _zip_content(path)
        except NotImplementedError:
            return _program_content(path, values)
    if extension in _ITSELF_TAR:
        return _tar_content(path)
    return _program_content(path, values)


def _zip_content(path: Path) -> text_cache.Entry:
    members = []
    encryption = 0
    try:
        with zipfile.ZipFile(files.long(path)) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                if info.flag_bits & _ENCRYPTION_INDICATOR:
                    encryption += 1
                    continue
                with archive.open(info) as stream:
                    total = checksum.from_stream(stream)
                members.append(
                    text_cache.ArchiveContent(
                        path=_zip_name(info),
                        size=info.file_size,
                        date=datetime(*info.date_time),
                        checksum=total,
                    )
                )
    except _BROKEN as error:
        return _broken(SOURCE_ZIP, log.error_text(error))
    warning = wording.text("archives.encrypted", count=encryption) if encryption else None
    return _entry(SOURCE_ZIP, members, warning)


def _zip_name(info: zipfile.ZipInfo) -> str:
    if info.flag_bits & _UTF8_INDICATOR:
        return info.filename
    # Without a flag zipfile read the bytes as CP437; that is reversible.
    return name(info.filename.encode("cp437"))


def _tar_content(path: Path) -> text_cache.Entry:
    members = []
    try:
        with tarfile.open(files.long(path), "r:*") as archive:
            for info in archive:
                if not info.isfile():
                    continue
                stream = archive.extractfile(info)
                with stream:
                    total = checksum.from_stream(stream)
                members.append(
                    text_cache.ArchiveContent(
                        path=info.name,
                        size=info.size,
                        date=datetime.fromtimestamp(int(info.mtime)),
                        checksum=total,
                    )
                )
    except _BROKEN as error:
        return _broken(SOURCE_TAR, log.error_text(error))
    return _entry(SOURCE_TAR, members, None)


def _program_content(path: Path, values: settings.Settings) -> text_cache.Entry:
    """Unpack completely through `tar` into a folder of its own, count there and form checksums."""
    program = _program(values)
    with workplace(values) as folder:
        unpacked = folder / SOURCE_PROGRAM
        os.mkdir(files.long(unpacked))
        source = _suitable(path, folder)
        result = _run(program, ["-xf", str(source), "-C", str(unpacked)], values)
        if result.return_value != 0:
            return _broken(SOURCE_PROGRAM, _notice(result))
        members = []
        links = 0
        for file in file_store.file_list(unpacked).files:
            member = unpacked / file.rel_path
            if not _real_file(member):
                links += 1
                continue
            members.append(
                text_cache.ArchiveContent(
                    path=file.rel_path,
                    size=file.size,
                    date=file.date,
                    checksum=checksum.from_file(member),
                )
            )
    warning = wording.text("archives.links", count=links) if links else None
    return _entry(SOURCE_PROGRAM, members, warning)


def _entry(
    source: str, members: list[text_cache.ArchiveContent], warning: str | None
) -> text_cache.Entry:
    return text_cache.Entry(
        kind=KIND,
        text_source=source,
        text="",
        truncated=False,
        warning=warning,
        content=tuple(sorted(members, key=lambda m: (m.path.casefold(), m.path))),
    )


def _broken(source: str, reason: str) -> text_cache.Entry:
    return _entry(source, [], wording.text("archives.not_readable", reason=reason))


# --- Fetch --------------------------------------------------------------------------------------


def fetch(
    path: Path, members: Sequence[str], target: Path, *, values: settings.Settings
) -> dict[str, Path]:
    """Unpacks only the requested members (paths in the archive with `/`) under `target`, each with
    its name; the ones found come back. Whatever is missing in the archive is missing in the
    result."""
    _features(values)
    path, target = Path(path), Path(target)
    desired = list(dict.fromkeys(members))
    extension = _extension(path)
    if extension in _ITSELF_ZIP:
        try:
            return _zip_fetch(path, desired, target)
        except NotImplementedError:
            return _program_fetch(path, desired, target, values)
    if extension in _ITSELF_TAR:
        return _tar_fetch(path, desired, target)
    return _program_fetch(path, desired, target, values)


def _zip_fetch(path: Path, desired: list[str], target: Path) -> dict[str, Path]:
    with zipfile.ZipFile(files.long(path)) as archive:
        infos: dict[str, zipfile.ZipInfo] = {}
        for info in archive.infolist():
            if not info.is_dir() and not info.flag_bits & _ENCRYPTION_INDICATOR:
                infos.setdefault(_zip_name(info), info)
        fetched = {}
        for number, rel_path in enumerate(desired):
            if rel_path in infos:
                with archive.open(infos[rel_path]) as stream:
                    fetched[rel_path] = _store(stream, target, number, rel_path)
    return fetched


def _tar_fetch(path: Path, desired: list[str], target: Path) -> dict[str, Path]:
    with tarfile.open(files.long(path), "r:*") as archive:
        infos: dict[str, tarfile.TarInfo] = {}
        for info in archive:
            if info.isfile():
                infos.setdefault(info.name, info)
        fetched = {}
        for number, rel_path in enumerate(desired):
            if rel_path in infos:
                with archive.extractfile(infos[rel_path]) as stream:
                    fetched[rel_path] = _store(stream, target, number, rel_path)
    return fetched


def _store(stream: BinaryIO, target: Path, number: int, rel_path: str) -> Path:
    """A member into a subfolder of its own, under its name (the extension stays).

    Only the last name part after `/`, `\\` and `:` is stored, as a valid file name; if nothing
    of it is left, the file is called `REPLACE_NAME`. So every member stays in its own subfolder,
    whatever its name in the archive says."""
    folder = target / str(number)
    os.mkdir(files.long(folder))
    name = rel_path_text.file_name(re.split(r"[/\\:]", rel_path)[-1])
    file = folder / (name or REPLACE_NAME)
    with open(files.long(file), "wb") as disabled:
        shutil.copyfileobj(stream, disabled)
    return file


def _program_fetch(
    path: Path, desired: list[str], target: Path, values: settings.Settings
) -> dict[str, Path]:
    program = _program(values)
    folder = target / SOURCE_PROGRAM
    os.makedirs(files.long(folder), exist_ok=True)
    source = _suitable(path, target)
    result = _run(program, ["-xf", str(source), "-C", str(folder)], values)
    if result.return_value != 0:
        _log.warning("Archive %s: tar ended with %s", path, _notice(result))
    fetched = {}
    for rel_path in desired:
        file = folder.joinpath(*rel_path.split("/"))
        if _real_file(file):
            fetched[rel_path] = file
    return fetched


def _real_file(path: Path) -> bool:
    """Whether `tar` unpacked a plain file of its own: no symlink (not followed) and no hardlink
    (`st_nlink == 1`), so that never a file of this machine is read as a member. Not
    examinable (`OSError`) counts as left out, like a link."""
    try:
        status = os.lstat(files.long(path))
    except OSError:
        return False
    return stat.S_ISREG(status.st_mode) and status.st_nlink == 1


def _suitable(path: Path, folder: Path) -> Path:
    """The archive path for `tar`: as it is if `tar` can open it (`files.program_suitable`), else
    a copy with a short name in `folder` (the own working folder); it disappears with it."""
    if files.program_suitable(path):
        return path
    copy = folder / f"source{path.suffix.lower()}"
    shutil.copyfile(files.long(path), files.long(copy))
    return copy


# --- Workplace ----------------------------------------------------------------------------------


def working_root(values: settings.Settings) -> Path:
    """The folder under which archives are unpacked; it belongs to `running\\`."""
    return Path(values.start.work_dir) / RUNNING / ARCHIVE_FOLDER


@contextlib.contextmanager
def workplace(values: settings.Settings) -> Iterator[Path]:
    """A fresh folder of its own for unpacking; afterwards it is gone, also after an error."""
    root = working_root(values)
    os.makedirs(files.long(root), exist_ok=True)
    folder = root / f"tasks_{os.getpid()}_{secrets.token_hex(4)}"
    os.mkdir(files.long(folder))
    try:
        yield folder
    finally:
        _clean_up(folder)


def _clean_up(folder: Path) -> None:
    """Removes the own folder; if someone still holds it, it stays (means nothing)."""
    try:
        shutil.rmtree(files.long(folder))
    except FileNotFoundError:
        pass
    except OSError as error:
        _log.warning(
            "Archive: %s not cleaned up (%s); left in place", folder, log.error_text(error)
        )


# --- Helpers ------------------------------------------------------------------------------------


def _features(values: settings.Settings) -> None:
    if not values.enabled("archives"):
        raise FeatureDisabled("Feature archives off — no archive is opened")


def _extension(path: Path) -> str:
    extension = path.suffix[1:].lower()
    if extension not in EXTENSIONS:
        raise ValueError(f"not an archive: {path}")
    return extension


def _program(values: settings.Settings) -> str:
    value = values.value("machine.tar")
    find = processes.program_find(value)
    if find is None:
        raise domain.Environment(TAR_MISSING.format(value or "empty"))
    return find


def _run(program: str, arguments: list[str], values: settings.Settings) -> processes.Result:
    deadline_s = values.value("features.archives.deadline_s")
    try:
        return processes.run_with_deadline([program, *arguments], deadline_s=deadline_s)
    except processes.Timeout as error:
        raise domain.Timeout(f"tar: deadline of {deadline_s:g} s exceeded") from error
    except FileNotFoundError as error:
        raise domain.Environment(TAR_MISSING.format(program)) from error


def _notice(result: processes.Result) -> str:
    text = result.error_output.decode("utf-8", "replace").strip()[:300]
    return text or f"return value {result.return_value}"
