"""Read and write files: three-valued reading, atomic writing, exclusive creation.

Reading knows three results: the value, `None` for "missing" and an `OSError` for "unreadable"
(locked, broken, location not checkable). Unreadable is never empty and never "missing";
"missing" applies only if the nearest existing location above is a folder. A file that another
thread or process is just putting in its place (Windows refuses a plain `open` for that moment)
is read all the same, without waiting.

Writing atomically means: first into an intermediate file next to it (`<name>.<process
number>.tmp`), force it to disk, then replace in one step. If a reader keeps the file open for
a moment, the replacing is repeated a few times. If writing fails, the target stays unchanged
and the intermediate file is removed. Nobody creates folders here; the owner of the file does.

Under Windows all paths go through `long` (prefix for long paths), so that deep folders work too.
"""

import codecs
import contextlib
import ctypes
import errno
import importlib
import json
import os
import shutil
import stat
from collections.abc import Mapping
from pathlib import Path, PurePath
from typing import Any

from vbkb.base import clock, long_rel_path

PathLike = str | os.PathLike[str]

WINDOWS = os.name == "nt"
REPLACE_ATTEMPTS = 10
REPLACE_PAUSE_S = 0.2
PROGRAM_REL_PATH_MAX = 259  # MAX_PATH without the terminating null character

_GENERIC_READ = 0x80000000
_SHARE_READ_WRITE_DELETE = 0x7
_OPEN_EXISTING = 3
_FILE_ATTRIBUTE_NORMAL = 0x80
_INVALID_HANDLE = ctypes.c_void_p(-1).value
_REPLACEFILE_IGNORE_MERGE_ERRORS = 0x2


class Unreadable(OSError):
    """The file is there or its location is not checkable, but its content cannot be read."""


# --- Paths ---------------------------------------------------------------------------------


def long(path: PathLike) -> str:
    """Path with prefix for long paths (Windows), absolute, without `.`/`..`; else unchanged.

    The work is in `long_rel_path`; here the switch `WINDOWS` of this module applies.
    """
    return long_rel_path.long(path, windows=WINDOWS)


def for_program(path: PathLike) -> str:
    """Path without the prefix for long paths, as foreign programs understand it."""
    text = os.fspath(path)
    if text.startswith(long_rel_path.PREFIX_UNC):
        return "\\\\" + text[len(long_rel_path.PREFIX_UNC) :]
    if text.startswith(long_rel_path.PREFIX):
        return text[len(long_rel_path.PREFIX) :]
    return text


def program_suitable(path: PathLike) -> bool:
    """Whether a foreign program without support for long paths (pdftotext, LibreOffice) can open
    the path: under Windows at most `PROGRAM_REL_PATH_MAX` characters and every character in the
    ANSI character set; on other systems always."""
    if not WINDOWS:
        return True
    text = for_program(long(path))
    if len(text) > PROGRAM_REL_PATH_MAX:
        return False
    try:
        text.encode("mbcs")
    except UnicodeEncodeError:
        return False
    return True


# --- three-valued reading ------------------------------------------------------------------


def read_bytes(path: PathLike) -> bytes | None:
    """Content of the file, `None` if it is missing; otherwise `OSError`."""
    try:
        try:
            with open(long(path), "rb") as file:
                return file.read()
        except PermissionError as refused:
            if not WINDOWS:
                raise
            try:
                with open(long(path), "rb", opener=_open_beside_replace) as file:
                    return file.read()
            except PermissionError:
                raise refused from None
    except FileNotFoundError as error:
        if _location_above_is_folder(path):
            return None
        raise Unreadable(
            errno.ENOENT, "location above cannot be checked", os.fspath(path)
        ) from error


def _open_beside_replace(path: str, flags: int) -> int:
    """Windows: opens for reading and lets others rename and delete meanwhile. The handle with which
    `os.replace` puts a file in its place may delete, and `open` does not allow that beside itself:
    it fails until that handle is closed. Really locked or without permission fails here too, at
    once."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel32.CreateFileW
    create.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
    ]
    create.restype = ctypes.c_void_p
    handle = create(
        path,
        _GENERIC_READ,
        _SHARE_READ_WRITE_DELETE,
        None,
        _OPEN_EXISTING,
        _FILE_ATTRIBUTE_NORMAL,
        None,
    )
    if handle == _INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    return importlib.import_module("msvcrt").open_osfhandle(handle, flags)


def read_text(path: PathLike) -> str | None:
    """Text of a file of the program: UTF-8, a BOM is allowed."""
    data = read_bytes(path)
    if data is None:
        return None
    return _decipher(path, data, "utf-8-sig")


def read_human_text(path: PathLike) -> str | None:
    """Text of a file written by humans: UTF-8 with or without BOM, UTF-16 with BOM, otherwise ANSI
    (cp1252); line endings as `\\n`."""
    data = read_bytes(path)
    if data is None:
        return None
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        text = _decipher(path, data, "utf-16")
    elif data.startswith(codecs.BOM_UTF8):
        text = _decipher(path, data, "utf-8-sig")
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = _decipher(path, data, "cp1252")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_json(path: PathLike) -> Any | None:
    """JSON value of the file; broken JSON and a document of only `null` are unreadable."""
    text = read_text(path)
    if text is None:
        return None
    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise Unreadable(errno.EINVAL, f"not JSON ({error})", os.fspath(path)) from error
    if value is None:
        raise Unreadable(errno.EINVAL, "JSON without a value", os.fspath(path))
    return value


def _decipher(path: PathLike, data: bytes, charset: str) -> str:
    try:
        return data.decode(charset)
    except UnicodeDecodeError as error:
        raise Unreadable(errno.EILSEQ, f"not {charset}", os.fspath(path)) from error


def _location_above_is_folder(path: PathLike) -> bool:
    for ancestor in Path(os.path.abspath(path)).parents:
        try:
            facts = os.stat(long(ancestor))
        except FileNotFoundError:
            continue
        return stat.S_ISDIR(facts.st_mode)
    return False


# --- atomic writing ------------------------------------------------------------------------


def write_bytes(path: PathLike, data: bytes, *, permission_keep: bool = False) -> None:
    """Writes atomically; with `permission_keep` an existing file keeps its permission list
    (Linux: its mode bits)."""
    target = Path(path)
    between = _intermediate_name(target)
    replace = False
    try:
        _file_write(between, data, "wb")
        _replace(between, target, permission_keep=permission_keep)
        replace = True
    finally:
        if not replace:
            _remove(between)


def write_text(path: PathLike, text: str, *, permission_keep: bool = False) -> None:
    """Writes text atomically as UTF-8, exactly as passed (line endings are not converted)."""
    write_bytes(path, _encoding(text), permission_keep=permission_keep)


def write_json(path: PathLike, value: Any, *, permission_keep: bool = False) -> None:
    """Writes JSON atomically: two-space indentation, umlauts verbatim, line ending at the end."""
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    write_text(path, text, permission_keep=permission_keep)


def _encoding(text: str) -> bytes:
    # Single surrogate characters (from Windows paths) go out as escape `\udc80`.
    return text.encode("utf-8", "backslashreplace")


def _as_bytes(data: bytes | str) -> bytes:
    return data if isinstance(data, bytes) else _encoding(data)


def _intermediate_name(target: Path) -> Path:
    return target.with_name(f"{target.name}.{os.getpid()}.tmp")


def _file_write(path: Path, data: bytes, mode: str) -> None:
    with open(long(path), mode) as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def _replace(source: Path, target: Path, *, permission_keep: bool) -> None:
    for attempt in range(1, REPLACE_ATTEMPTS + 1):
        try:
            if permission_keep and WINDOWS and os.path.lexists(long(target)):
                _replace_with_permission(source, target)
            else:
                if permission_keep and not WINDOWS:
                    _mode_take_over(source, target)
                os.replace(long(source), long(target))
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS:
                raise
        clock.sleep(REPLACE_PAUSE_S)


def _mode_take_over(source: Path, target: Path) -> None:
    """Linux: the intermediate file gets the mode bits of the old file; without an old file the
    default mode stays. The owner is not changed (the program never runs as root)."""
    try:
        facts = os.stat(long(target))
    except FileNotFoundError:
        return
    os.chmod(long(source), stat.S_IMODE(facts.st_mode))


def _replace_with_permission(source: Path, target: Path) -> None:
    """Windows `ReplaceFileW`: the replaced file keeps permission list and properties."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    replace = kernel32.ReplaceFileW
    replace.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    replace.restype = ctypes.c_int
    if not replace(long(target), long(source), None, _REPLACEFILE_IGNORE_MERGE_ERRORS, None, None):
        raise ctypes.WinError(ctypes.get_last_error())


def _remove(path: Path) -> None:
    with contextlib.suppress(FileNotFoundError):
        os.remove(long(path))


# --- exclusive creation --------------------------------------------------------------------


def create(path: PathLike, data: bytes | str) -> bool:
    """Creates the file completely if it is missing; an existing one stays untouched (`False`)."""
    target = Path(path)
    between = _intermediate_name(target)
    try:
        _file_write(between, _as_bytes(data), "wb")
        try:
            if WINDOWS:
                os.rename(long(between), long(target))
            else:
                os.link(long(between), long(target))
        except FileExistsError:
            return False
        return True
    finally:
        _remove(between)


def folder_create(target: PathLike, content: Mapping[str, bytes | str]) -> None:
    """Creates a folder with files and subfolders completely or not at all.

    `content` assigns their content to paths below the folder (with `/`). An existing folder is
    never overwritten (`FileExistsError`).
    """
    folder = Path(target)
    files = {_rel_path_beneath(rel_path): _as_bytes(data) for rel_path, data in content.items()}
    if os.path.lexists(long(folder)):
        raise FileExistsError(errno.EEXIST, "folder already exists", os.fspath(folder))
    between = _intermediate_name(folder)
    os.mkdir(long(between))
    finished = False
    try:
        for rel_path, data in files.items():
            file = between / rel_path
            os.makedirs(long(file.parent), exist_ok=True)
            _file_write(file, data, "xb")
        os.rename(long(between), long(folder))
        finished = True
    finally:
        if not finished and os.path.lexists(long(between)):
            shutil.rmtree(long(between))


def _rel_path_beneath(rel_path: str) -> PurePath:
    part = PurePath(rel_path)
    if not rel_path or not part.parts or part.anchor or ".." in part.parts:
        raise ValueError(f"not a path below the folder: {rel_path!r}")
    return part
