"""Making access fail: locked, not writable, gone.

- `locked(path)`: file or folder is there, but cannot be used right now (like a file open at
  a workstation). Opening and listing fail with `PermissionError`; existence and size stay
  visible.
  - Windows: someone else holds it open exclusively. Replacing and deleting fail too.
  - Linux: all permissions are withdrawn (`chmod 000`) and given back afterwards. Replacing
    and deleting still work there, because under Linux a program that has a file open does
    not lock it; a test that needs this to fail runs only under Windows.
- `being_renamed(path)`: Windows only, the moment in which another thread or process puts the
  file in its place (`os.replace`): its handle may delete, so a plain `open` fails.
- `not_listable(folder)`: listing the folder fails with `PermissionError`, but what lies in it
  can still be reached by its name. Windows: like `locked`; Linux: only `x` stays
  (`chmod 111`), because `chmod 000` would also block reaching the entries.
- `not_writable(folder)`: nothing can be created or changed in the folder and below it;
  reading works. Windows: permission list via `icacls`; Linux: `chmod -R a-w`, afterwards
  each entry gets its old mode back.
- Under Linux as root permissions do not take effect; then the test is skipped.
- `rel_path(folder)`: memory or volume is not there, like a disconnected network drive;
  afterwards back again, with all its content. Also in the middle of a run (`immediately=False`,
  then `leave` as the action of a place).
"""

import ctypes
import os
import stat
import subprocess
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

import pytest

WINDOWS = sys.platform == "win32"

_GENERIC_READ = 0x80000000
_DELETE = 0x00010000
_SHARE_ALL = 0x7
_OPEN_EXISTING = 3
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_EACH = "*S-1-1-0"


def _handle_open(path: Path, access: int = _GENERIC_READ, share: int = 0) -> int:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    open_ = kernel32.CreateFileW
    open_.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    open_.restype = wintypes.HANDLE
    handle = open_(
        str(path), access, share, None, _OPEN_EXISTING, _FILE_FLAG_BACKUP_SEMANTICS, None
    )
    if handle is None or handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def _close(handle: int) -> None:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    if not kernel32.CloseHandle(handle):
        raise ctypes.WinError(ctypes.get_last_error())


def _not_as_root() -> None:
    if os.geteuid() == 0:
        pytest.skip("als root wirken Rechte nicht")


def _mode(path: Path) -> int:
    return stat.S_IMODE(os.stat(path, follow_symlinks=False).st_mode)


@contextmanager
def locked(path: Path) -> Iterator[None]:
    """Opening and listing fail for the duration of the block; see the module text for what
    differs between Windows and Linux."""
    if WINDOWS:
        handle = _handle_open(path)
        try:
            yield
        finally:
            _close(handle)
        return
    beforehand = _mode(path)
    _not_as_root()
    os.chmod(path, 0)
    try:
        yield
    finally:
        os.chmod(path, beforehand)


@contextmanager
def being_renamed(path: Path) -> Iterator[None]:
    """Holds the file open as Windows does while renaming it, for the duration of the block."""
    handle = _handle_open(path, _DELETE, _SHARE_ALL)
    try:
        yield
    finally:
        _close(handle)


@contextmanager
def not_listable(folder: Path) -> Iterator[None]:
    """Listing the folder fails for the duration of the block; its entries stay reachable by
    name. See the module text."""
    if WINDOWS:
        with locked(folder):
            yield
        return
    beforehand = _mode(folder)
    _not_as_root()
    os.chmod(folder, stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    try:
        yield
    finally:
        os.chmod(folder, beforehand)


def _icacls(folder: Path, *arguments: str) -> None:
    subprocess.run(
        ["icacls", str(folder), *arguments, "/q"],
        check=True,
        capture_output=True,
    )


@contextmanager
def not_writable(folder: Path) -> Iterator[None]:
    """Denies everyone writing in the folder and below it, for the duration of the block."""
    if WINDOWS:
        # Individual rights instead of `W`: `W` also denies SYNCHRONIZE and with it any opening.
        _icacls(folder, "/deny", f"{_EACH}:(OI)(CI)(WD,AD,WEA,WA)")
        try:
            yield
        finally:
            _icacls(folder, "/remove:d", _EACH)
        return
    beforehand = {folder: _mode(folder)}
    for parent, folders, names in os.walk(folder):
        for name in (*folders, *names):
            entry = Path(parent) / name
            if not entry.is_symlink():
                beforehand[entry] = _mode(entry)
    _not_as_root()
    write = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH
    try:
        for entry, mode in beforehand.items():
            os.chmod(entry, mode & ~write)
        yield
    finally:
        for entry, mode in beforehand.items():
            os.chmod(entry, mode)


class Removal:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._hiding_place = folder.parent / f".{folder.name}.rel_path-{uuid.uuid4().hex[:8]}"
        self.is_rel_path = False

    def leave(self) -> None:
        if self.is_rel_path:
            raise RuntimeError(f"schon weg: {self.folder}")
        self.folder.rename(self._hiding_place)
        self.is_rel_path = True

    def return_again(self) -> None:
        if not self.is_rel_path:
            raise RuntimeError(f"nicht weg: {self.folder}")
        self._hiding_place.rename(self.folder)
        self.is_rel_path = False

    def __enter__(self) -> "Removal":
        if not self.is_rel_path:
            self.leave()
        return self

    def __exit__(self, *_: object) -> None:
        if self.is_rel_path:
            self.return_again()


def rel_path(folder: Path, *, immediately: bool = True) -> Removal:
    removal = Removal(folder)
    if immediately:
        removal.leave()
    return removal
