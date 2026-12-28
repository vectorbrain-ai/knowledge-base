"""The file store: list folders and files, open a file, its checksum — read-only; plus
`store` and `remove` for the mobile upload, the only places that write there.

The only place that touches the file store. Writing is limited to creating exclusively,
renaming and removing, never overwriting. Whatever is unreachable or unreadable raises
`domain.Environment` — never a shorter or empty list, so that nothing goes missing silently. The
callers decide which folders are cases and what is excluded (naming rule, blocklist and
exclusion list); they pass in their checker.

Times are local time without a zone, truncated to the whole second, the way the program's files
carry them. Only the directory is listed, no content.
"""

import errno
import os
import shutil
import stat
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import BinaryIO

from vbkb import domain
from vbkb.base import checksum, long_rel_path, rel_path_text

# Owner marker that Office puts next to an open file; it is not a document.
OFFICE_LOCK_FILE = "~$"
# `NamesOf.reason` of a junction; a reason of the system never reads like this.
JUNCTION = "junction"
# Extension of the file that `store` writes first and renames after the check.
PART = ".part"


class TargetPresent(Exception):
    """Something already exists at the target (file, folder, link); nothing is ever overwritten."""


class Forbidden(Exception):
    """Target or file are not where they are allowed to be: outside the root, folder missing, not a
    file of the file store, removing into the file store."""


class NotWritable(domain.Environment):
    """Writing failed: account permissions, space, a leftover partial file or a checksum that does
    not match after writing. Nothing half-done is left behind."""


@dataclass(frozen=True)
class Folder:
    """A folder on the file store with its own time and its identifier.

    `identifier` is the file system's file ID as text; empty if it supplies none (0).
    """

    name: str
    path: Path
    time: datetime
    identifier: str | None


@dataclass(frozen=True)
class Above:
    """A folder on the way from a volume to a file, for the checker of reading in.

    `path` is its path from `volume`; `identifier` as with `Folder`, also empty if the folder is
    missing. `denied`: the account may not look at the folder, its identifier is unknown.
    """

    volume: Path
    path: Path
    identifier: str | None
    denied: bool


@dataclass(frozen=True)
class File:
    """A file of a case: path in the case (with `/`), name, modification date, size."""

    rel_path: str
    name: str
    date: datetime
    size: int


@dataclass(frozen=True)
class FileList:
    """What a case folder contains, without content.

    `folder_time` is the time of the folder itself, read immediately before the list; `folder` is
    the paths of all subfolders (including empty ones), `files` sorted by path.
    """

    folder_time: datetime
    folder: tuple[str, ...]
    files: tuple[File, ...]


@dataclass(frozen=True)
class NamesOf:
    """The names directly in one folder of a volume, sorted.

    `rel_path` is its path from the volume (with `/`), empty for the volume itself. `excluded`: the
    folder was not entered; `reason`: it could not be read, or `JUNCTION`. Both leave the names
    empty.
    """

    rel_path: str
    folder: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    excluded: bool = False
    reason: str = ""


def subfolder(path: Path) -> tuple[Folder, ...]:
    """The folders directly under `path` (volume, collection folder …), sorted by name.

    Loose files are not included. If `path` is unreachable or unreadable: `Environment`.
    """
    path = Path(path)
    try:
        with os.scandir(long_rel_path.long_if_necessary(path)) as entries:
            names = [e.name for e in entries if e.is_dir(follow_symlinks=False)]
        return tuple(_folder(path / name) for name in sorted(names, key=_sort))
    except OSError as error:
        raise _environment(path, error) from error


def folder(path: Path) -> Folder:
    """A single folder with its time and identifier, without asking the folder above it. If it is
    unreachable: `Environment`."""
    path = Path(path)
    try:
        return _folder(path)
    except OSError as error:
        raise _environment(path, error) from error


def folder_if_present(path: Path) -> Folder | None:
    """The folder on `path` as `subfolder` lists it, without asking the folders next to it; none if
    there is none. If the folder above is not readable or `path` does not answer: `Environment`."""
    path = Path(path)
    name = os.path.normcase(path.name)
    # The names of the folder above decide: Windows also reports a lost server as "not found".
    try:
        with os.scandir(long_rel_path.long_if_necessary(path.parent)) as entries:
            present = any(
                os.path.normcase(e.name) == name and e.is_dir(follow_symlinks=False)
                for e in entries
            )
    except OSError as error:
        raise _environment(path.parent, error) from error
    return folder(path) if present else None


def loose_files(path: Path, *, ignore: Iterable[str] = ()) -> tuple[File, ...]:
    """Only the files directly in `path`, sorted by name, from a single listing; `ignore`, Office
    lock files and symlinks as in `file_list`. If `path` is not readable: `Environment`."""
    path = Path(path)
    without = {rel_path_text.comparable(name) for name in ignore}
    try:
        with os.scandir(long_rel_path.long_if_necessary(path)) as entries:
            files = [_file(e, e.name) for e in entries if _counts(e, without)]
    except OSError as error:
        raise _environment(path, error) from error
    return tuple(sorted(files, key=lambda file: _sort(file.rel_path)))


def file_list(
    case: Path,
    *,
    ignore: Iterable[str] = (),
    excluded: Callable[[Folder], bool] | None = None,
) -> FileList:
    """All files under a case folder with date and size, without reading content.

    `ignore` are file names that do not exist for reading in (case and Unicode form irrelevant);
    Office lock files `~$…` are always missing, symlinks too (no part of the filing; never
    followed). A subfolder for which `excluded` says yes is not entered and is missing along with
    everything below it. If a folder is not readable: `Environment`.
    """
    case = Path(case)
    without = {rel_path_text.comparable(name) for name in ignore}
    folder: list[str] = []
    files: list[File] = []
    open_: list[tuple[Path, str]] = [(case, "")]
    current = case
    try:
        folder_time = _time(os.stat(long_rel_path.long_if_necessary(case)))
        while open_:
            current, rel_path = open_.pop()
            with os.scandir(long_rel_path.long_if_necessary(current)) as stream:
                entries = list(stream)
            for entry in entries:
                mobile = f"{rel_path}{entry.name}"
                if entry.is_dir(follow_symlinks=False):
                    under = current / entry.name
                    if excluded is not None and excluded(_folder(under)):
                        continue
                    folder.append(mobile)
                    open_.append((under, f"{mobile}/"))
                elif _counts(entry, without):
                    files.append(_file(entry, mobile))
    except OSError as error:
        raise _environment(current, error) from error
    return FileList(
        folder_time=folder_time,
        folder=tuple(sorted(folder, key=_sort)),
        files=tuple(sorted(files, key=lambda file: _sort(file.rel_path))),
    )


def names(
    path: Path,
    *,
    ignore: Iterable[str] = (),
    excluded: Callable[[Folder], bool] | None = None,
) -> Iterator[NamesOf]:
    """The names in `path` and in every folder below it, each folder before its subfolders, from
    one listing per folder and no query per file; `ignore` and Office lock files as in `file_list`.

    An excluded folder is named but not entered. A folder that is not readable, or whose
    exclusion cannot be checked, comes with the reason and the rest goes on; only `path` itself
    raises `Environment`, at the first step of the iteration. Symlinks are missing as in
    `file_list`. A junction comes with the reason `JUNCTION` and is not entered: reading in follows
    it and stops at an error, but here two that lead to a folder above themselves would double the
    folders at every level. `excluded` is asked for every folder except `path`; time and identifier
    of the folder are only fetched if it reads them.
    """
    path = Path(path)
    without = {rel_path_text.comparable(name) for name in ignore}
    open_: list[tuple[Path, str, bool]] = [(path, "", False)]
    while open_:
        current, rel_path, junction = open_.pop()
        folder: list[str] = []
        junctions: set[str] = set()
        files: list[str] = []
        try:
            if rel_path and excluded is not None and excluded(_LazyFolder(current)):
                yield NamesOf(rel_path, excluded=True)
                continue
            if junction:
                yield NamesOf(rel_path, reason=JUNCTION)
                continue
            with os.scandir(long_rel_path.long_if_necessary(current)) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        folder.append(entry.name)
                        if entry.is_junction():
                            junctions.add(entry.name)
                    elif _counts(entry, without):
                        files.append(entry.name)
        except OSError as error:
            if not rel_path:
                raise _environment(path, error) from error
            yield NamesOf(rel_path, reason=JUNCTION if junction else _reason(error))
            continue
        folder.sort(key=_sort)
        files.sort(key=_sort)
        yield NamesOf(rel_path, folder=tuple(folder), files=tuple(files))
        prefix = f"{rel_path}/" if rel_path else ""
        open_.extend(
            (current / name, f"{prefix}{name}", name in junctions) for name in reversed(folder)
        )


def file_under(volume: Path, path: Path) -> File | None:
    """The file `path` with date and size, if it is an ordinary file and really lies under the
    folder `volume` — also after resolving `..` and links; `rel_path` is its path from the volume
    (with `/`). If it is missing, is a folder, lies outside or the file system does not know the
    name: `None`. If the volume itself is not readable or the file not accessible: `Environment`.
    Reads no content."""
    volume, path = Path(volume), Path(path)
    try:
        if not stat.S_ISDIR(os.stat(long_rel_path.long_if_necessary(volume)).st_mode):
            raise NotADirectoryError(errno.ENOTDIR, "not a folder")
        root = os.path.realpath(volume)
    except OSError as error:
        raise _environment(volume, error) from error
    try:
        real = os.path.realpath(path)
        state = os.stat(long_rel_path.long_if_necessary(path))
    except ValueError:
        return None
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        if _name_invalid(error):
            return None
        raise _environment(path, error) from error
    if not stat.S_ISREG(state.st_mode) or not _beneath(real, root):
        return None
    return File(
        rel_path=Path(os.path.relpath(real, root)).as_posix(),
        name=path.name,
        date=_time(state),
        size=state.st_size,
    )


def folders_to(volumes: Iterable[Path], path: Path) -> Iterator[Above]:
    """The folders between the file `path` and the deepest of the `volumes` that contains it, so
    that the callers can put them to their checker like the subfolders of a list; none if the file
    lies under no volume. If several volumes are that same folder, each folder comes once per
    volume, with the path it has from there.

    Three ways count, each with its own deepest volume: the path as it is written, the one with
    its folder resolved (links, short names) and the resolved one. They come one after the other:
    whoever stops at a hit of the first two has not touched the file. A volume is recognized by
    its path or by its identity in the file system, so also if `path` reaches it over another
    drive letter or another share; the spelling does not decide which one is the deepest.

    A folder that is missing or refused is no error, so that nobody can tell the two apart. If a
    volume or the network is gone: `Environment`. Reads no content.
    """
    path = Path(path)
    roots = [(Path(volume), *_identity(Path(volume))) for volume in volumes]
    seen: set[Path] = set()
    for step in (
        lambda: path,
        lambda: _resolved(path.parent) / path.name,
        lambda: _resolved(path),
    ):
        way = step()
        if way not in seen:
            seen.add(way)
            yield from _above(roots, way)


def _identity(volume: Path) -> tuple[os.stat_result, frozenset[str]]:
    """State and spellings of a volume; not readable: `Environment`."""
    try:
        state = os.stat(long_rel_path.long_if_necessary(volume))
        names = (volume, os.path.realpath(volume))
    except OSError as error:
        raise _environment(volume, error) from error
    return state, frozenset(os.path.normcase(name) for name in names)


def _above(roots: list[tuple[Path, os.stat_result, frozenset[str]]], way: Path) -> Iterator[Above]:
    """The folders above `way` up to the first one that is a volume."""
    below: list[tuple[str, os.stat_result | None, bool]] = []
    for folder in way.parents:
        name = os.path.normcase(folder)
        state, denied = _state(folder)
        hits = [
            (volume, root)
            for volume, root, names in roots
            if name in names or _same_folder(state, root)
        ]
        for volume, root in hits:
            for number, (_, under, refused) in enumerate(below):
                inode = under.st_ino if under is not None else 0
                yield Above(
                    volume=volume,
                    path=volume.joinpath(*(part for part, _, _ in reversed(below[number:]))),
                    identifier=str(inode) if inode else None,
                    # Windows shows a refused folder without its file ID.
                    denied=refused or (under is not None and not inode and bool(root.st_ino)),
                )
        if hits:
            return
        below.append((folder.name, state, denied))


def _state(folder: Path) -> tuple[os.stat_result | None, bool]:
    """The state of a folder and whether it was refused; none if it is missing or refused."""
    try:
        return os.stat(long_rel_path.long_if_necessary(folder)), False
    except PermissionError:
        return None, True
    except (ValueError, FileNotFoundError, NotADirectoryError):
        return None, False
    except OSError as error:
        if _name_invalid(error):
            return None, False
        raise _environment(folder, error) from error


def _same_folder(state: os.stat_result | None, root: os.stat_result) -> bool:
    """Whether both states are the same folder; without an identity (0): no."""
    return state is not None and bool(root.st_ino) and os.path.samestat(state, root)


def _resolved(path: Path) -> Path:
    """The path after resolving links and short names, as far as it can be followed."""
    try:
        return Path(os.path.realpath(path))
    except (ValueError, FileNotFoundError, NotADirectoryError, PermissionError):
        return path
    except OSError as error:
        if _name_invalid(error):
            return path
        raise _environment(path, error) from error


def ignored(path: Path, ignore: Iterable[str]) -> bool:
    """Whether `file_list` with the same `ignore` leaves out the file `path` because of its name;
    the name after resolving links and short names counts too."""
    path = Path(path)
    without = {rel_path_text.comparable(name) for name in ignore}
    return not (_apply(path.name, without) and _apply(_resolved(path).name, without))


def folder_under(volume: Path, path: Path) -> bool:
    """Whether `path` is a folder that, also after resolving `..` and links, lies under the folder
    `volume` or is the volume itself. If it is missing or is a file: no. If the volume is not
    readable or the folder not accessible: `Environment`. Read-only."""
    root = _root(Path(volume))
    path = Path(path)
    try:
        state = os.stat(long_rel_path.long_if_necessary(path))
    except (ValueError, FileNotFoundError, NotADirectoryError):
        return False
    except OSError as error:
        if _name_invalid(error):
            return False
        raise _environment(path, error) from error
    return stat.S_ISDIR(state.st_mode) and _equal_or_beneath(os.path.realpath(path), root)


_NETWORK_ERROR = frozenset({59, 64, 121})
"""Windows errors of a network drive (SMB) that arrive as EINVAL: unexpected network error,
network name no longer available, timeout."""


def _name_invalid(error: OSError) -> bool:
    """EINVAL means "the file system does not know the name" — unless it is a network error that
    Windows reports as EINVAL; that one is the environment."""
    return error.errno == errno.EINVAL and getattr(error, "winerror", None) not in _NETWORK_ERROR


def _beneath(path: str, root: str) -> bool:
    path, root = os.path.normcase(path), os.path.normcase(root)
    try:
        return path != root and os.path.commonpath([path, root]) == root
    except ValueError:  # different volumes
        return False


def open_file(path: Path) -> BinaryIO:
    """Opens a file of the file store for reading only (binary); not readable: `Environment`."""
    try:
        return open(long_rel_path.long_if_necessary(path), "rb")
    except OSError as error:
        raise _environment(Path(path), error) from error


def content_read(path: Path) -> bytes:
    """The whole content of a file of the file store; not readable — on opening as well as on the
    later read: `Environment`."""
    try:
        with open(long_rel_path.long_if_necessary(path), "rb") as stream:
            return stream.read()
    except OSError as error:
        raise _environment(Path(path), error) from error


def checksum_read(path: Path) -> str:
    """Checksum of a file of the file store, read through once; not readable: `Environment`."""
    try:
        with open(long_rel_path.long_if_necessary(path), "rb") as stream:
            return checksum.from_stream(stream)
    except OSError as error:
        raise _environment(Path(path), error) from error


def store(source: Path, target: Path, *, root: Path) -> Path:
    """Stores the file `source` as `target` under the folder `root` and returns the full path.

    `target` is the path from the root or a full path. Its folder must exist and, also after
    resolving `..` and links, lie under the root, otherwise `Forbidden`; if something already
    exists at the target: `TargetPresent`. First `<name>.part` is written, then its checksum is
    compared with the source and it is renamed. If that fails: `NotWritable`, without leftovers;
    a foreign partial file stays in place. If the root is not readable: `Environment`.
    """
    root_real = _root(Path(root))
    target = Path(root) / target
    if target.name in ("", ".", ".."):
        raise Forbidden(f"not a file name: {target}")
    folder = target.parent
    if not _equal_or_beneath(os.path.realpath(folder), root_real):
        raise Forbidden(f"Target outside the file store: {target}")
    if not os.path.isdir(long_rel_path.long_if_necessary(folder)):
        raise Forbidden(f"Folder missing: {folder}")
    if os.path.lexists(long_rel_path.long_if_necessary(target)):
        raise TargetPresent(f"target exists: {target}")
    part = target.with_name(target.name + PART)
    try:
        _create(source, part)
    except FileExistsError as error:
        raise NotWritable(f"partial file already exists: {part}") from error
    except OSError as error:
        raise _not_writable(target, error) from error
    try:
        if _total(part) != _total(source):
            raise NotWritable(f"Checksum after writing differs from the source: {target}")
        _rename(part, target)
    except FileExistsError as error:
        _clean_up(part)
        raise TargetPresent(f"target exists: {target}") from error
    except OSError as error:
        _clean_up(part)
        raise _not_writable(target, error) from error
    except domain.Environment:
        _clean_up(part)
        raise
    return target


def remove(path: Path, to: Path, *, root: Path) -> Path:
    """Moves the file `path` of the file store under `root` into the folder `to` outside the file
    store and returns its new path.

    If `path` is not a file under the root, `to` is missing or lies in the file store:
    `Forbidden`; if a file of that name already exists there: `TargetPresent`. First it is copied
    (exclusively), the checksum compared, then the original removed. If that fails:
    `NotWritable`, the original stays and no copy remains.
    """
    root_real = _root(Path(root))
    path, to = Path(path), Path(to)
    if file_under(root, path) is None:
        raise Forbidden(f"not a file in the file store: {path}")
    if not os.path.isdir(long_rel_path.long_if_necessary(to)):
        raise Forbidden(f"Folder missing: {to}")
    if _equal_or_beneath(os.path.realpath(to), root_real):
        raise Forbidden(f"folder is inside the file store: {to}")
    target = to / path.name
    if os.path.lexists(long_rel_path.long_if_necessary(target)):
        raise TargetPresent(f"target exists: {target}")
    try:
        _create(path, target)
    except FileExistsError as error:
        raise TargetPresent(f"target exists: {target}") from error
    except OSError as error:
        raise _not_writable(path, error) from error
    try:
        if _total(target) != _total(path):
            raise NotWritable(f"Checksum after copying differs from the original: {path}")
        _remove(path)
    except OSError as error:
        _clean_up(target)
        raise _not_writable(path, error) from error
    except domain.Environment:
        _clean_up(target)
        raise
    return target


def _root(root: Path) -> str:
    """The root after resolving; if it is not a readable folder: `Environment`."""
    try:
        if not stat.S_ISDIR(os.stat(long_rel_path.long_if_necessary(root)).st_mode):
            raise NotADirectoryError(errno.ENOTDIR, "not a folder")
    except OSError as error:
        raise _environment(root, error) from error
    return os.path.realpath(root)


def _equal_or_beneath(path: str, root: str) -> bool:
    return os.path.normcase(path) == os.path.normcase(root) or _beneath(path, root)


def _create(source: Path, target: Path) -> None:
    """Copies `source` to the new file `target` (exclusively); if copying fails, it is gone
    again. If `target` is already there: `FileExistsError`, nothing touched."""
    with open(long_rel_path.long_if_necessary(source), "rb") as read:
        with open(long_rel_path.long_if_necessary(target), "xb") as write:
            try:
                shutil.copyfileobj(read, write)
            except OSError:
                write.close()
                _clean_up(target)
                raise


def _rename(part: Path, target: Path) -> None:
    os.rename(long_rel_path.long_if_necessary(part), long_rel_path.long_if_necessary(target))


def _remove(path: Path) -> None:
    os.unlink(long_rel_path.long_if_necessary(path))


def _clean_up(path: Path) -> None:
    """Removes an own, just created file after a failure; if that is not possible:
    `NotWritable` (the half file then stays visible)."""
    try:
        _remove(path)
    except FileNotFoundError:
        return
    except OSError as error:
        raise _not_writable(path, error) from error


def _total(path: Path) -> str:
    with open(long_rel_path.long_if_necessary(path), "rb") as stream:
        return checksum.from_stream(stream)


def _not_writable(path: Path, error: OSError) -> NotWritable:
    return NotWritable(f"File store not writable: {path} ({_reason(error)})")


def _folder(path: Path) -> Folder:
    state = os.stat(long_rel_path.long_if_necessary(path))
    return Folder(
        name=path.name,
        path=path,
        time=_time(state),
        identifier=str(state.st_ino) if state.st_ino else None,
    )


class _LazyFolder(Folder):
    """A `Folder` that asks the server for time and identifier only when one of them is read."""

    def __init__(self, path: Path) -> None:
        self.__dict__.update(name=path.name, path=path)

    def __getattr__(self, name: str) -> object:  # only for what is not there yet
        if name not in ("time", "identifier"):
            raise AttributeError(name)
        self.__dict__.update(vars(_folder(self.path)))
        return self.__dict__[name]


def _counts(entry: os.DirEntry[str], without: set[str]) -> bool:
    return entry.is_file(follow_symlinks=False) and _apply(entry.name, without)


def _file(entry: os.DirEntry[str], rel_path: str) -> File:
    state = entry.stat()
    return File(rel_path=rel_path, name=entry.name, date=_time(state), size=state.st_size)


def _apply(name: str, without: set[str]) -> bool:
    return not name.startswith(OFFICE_LOCK_FILE) and rel_path_text.comparable(name) not in without


def _sort(text: str) -> tuple[str, str]:
    return text.casefold(), text


def _time(state: os.stat_result) -> datetime:
    """Modification time in local time to the second; also before 1970 (Windows does not convert
    such times, then the offset from 1970 applies)."""
    seconds = state.st_mtime_ns // 1_000_000_000
    if seconds >= 0:
        return datetime.fromtimestamp(seconds)
    return datetime.fromtimestamp(0) + timedelta(seconds=seconds)


def _environment(path: Path, error: OSError) -> domain.Environment:
    return domain.Environment(f"File store unreadable: {path} ({_reason(error)})")


def _reason(error: OSError) -> str:
    return error.strerror or str(error) or type(error).__name__
