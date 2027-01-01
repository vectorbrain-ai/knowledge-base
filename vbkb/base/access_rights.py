"""Rights of a folder: who may open it, and whether this process may write in it.

Read are the entries at the folder itself. Not resolved is who belongs to which group, and not seen
are the rights of the share, which can only restrict further. In doubt the answer is `None`; an
empty list of readers comes only from entries that were really read, and means "nobody else".

- Windows: the access list of the folder (`GetNamedSecurityInfoW`).
- Linux, share of a Windows server (CIFS): the same list through the program `getcifsacl`.
- Linux, local file system: owner, group and others from the mode; an extended access list (POSIX
  ACL, NFSv4, that of Samba) is recognized but not evaluated. All other file systems, such as NFS
  and FUSE, and those whose mode may hide such a list (ZFS, overlay): `None`.

Left out as readers are those who get everywhere anyway: system, administrators, domain
administrators, the placeholder for a later owner, root and the own user of this process. On a share
under Linux the own user is not recognized: the identity on the server is not known here.

An entry for "whoever is the owner" (OWNER RIGHTS) counts under Windows for the owner of the folder.
On a share under Linux the owner is not known reliably; there the entry stays a reader of its own.

An entry for "the group of whoever creates something" (CREATOR GROUP) lets nobody into the folder
itself; what is created in it is opened by it to a group not known here.
"""

import ctypes
import enum
import errno
import importlib
import os
import re
import shutil
import stat
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from vbkb.base import files, log, processes, rel_path_text

WINDOWS = os.name == "nt"
OTHER = "other"
NO_DATA = getattr(errno, "ENODATA", 61)
DEADLINE_S = 30.0

_EVERYONE = "S-1-1-0"
OWNER_RIGHTS = "S-1-3-4"
CREATOR_GROUP = "S-1-3-1"
_BROAD = frozenset({"S-1-5-11", "S-1-5-32-545"})  # authenticated users, users
# System, administrators, creator owner, domain administrators.
_HARMLESS = re.compile(r"S-1-5-18|S-1-5-32-544|S-1-3-0|S-1-5-21-\d+-\d+-\d+-512")
# Accounts and groups: service accounts, local and domain ones, built-in groups, services, Entra.
# The group of whoever creates a folder is one of them too.
_ACCOUNT = re.compile(r"S-1-5-(11|19|20|(21|32|80)-[\d-]+)|S-1-12-1-[\d-]+|S-1-3-1")
_GUEST = re.compile(r"S-1-5-32-546|S-1-5-21-\d+-\d+-\d+-(501|514)")

_ALLOWED = 0
_DENIED = 1
_INHERIT_ONLY = 0x8
_INHERITED = 0x10
_FILES_INHERIT = 0x1
_FOLDERS_INHERIT = 0x2
_EVERYTHING_BELOW = _FILES_INHERIT | _FOLDERS_INHERIT
# FILE_LIST_DIRECTORY, GENERIC_READ, GENERIC_ALL.
_LISTS = 0x1 | 0x80000000 | 0x10000000

_SHARES = frozenset({"cifs", "smb3"})
_NFS = frozenset({"nfs", "nfs4"})
_LOCAL = frozenset({"ext2", "ext3", "ext4", "xfs", "btrfs", "f2fs", "jfs", "bcachefs", "tmpfs"})
# Local too, but the mode does not tell everything: good for writing, not for the readers. ZFS may
# carry NFSv4 lists, the others have no owner of their own.
_LOCAL_OTHER_RIGHTS = frozenset({"zfs", "vfat", "exfat", "ntfs3"})
_POSIX_LIST = "system.posix_acl_access"
_POSIX_LIST_BELOW = "system.posix_acl_default"  # Only for what is created in the folder.
_SAMBA_LIST = "security.NTACL"
_ENTRY = re.compile(r"ACL:(S-1-[0-9a-fx-]+):(0x[0-9a-f]+)/(0x[0-9a-f]+)/(0x[0-9a-f]+)", re.I)
_LIST_AND_ENTER = 0o5


@dataclass(frozen=True)
class Reader:
    """`identity`: under Windows and on a share the SID as text, otherwise `uid:1000`, `gid:1000` or
    `other`. `name`: the readable name if the system knows it, otherwise the identity."""

    identity: str
    name: str


@dataclass(frozen=True)
class Rights:
    """`readers`: who may open the folder, without the harmless ones; `denied`: who is expressly
    refused. `late`: who of the readers is let in before whom of the refused; whoever belongs to
    both gets in. `names_only`: those of the readers whose right is passed on to folders, but not
    to files. `partly`: those whose right does not reach everything below. `entries`: the access
    list all this comes from, where there is one, to recognize the same list elsewhere."""

    readers: tuple[Reader, ...]
    denied: tuple[Reader, ...]
    late: tuple[tuple[Reader, Reader], ...] = ()
    names_only: tuple[Reader, ...] = ()
    partly: tuple[Reader, ...] = field(default=(), compare=False)
    entries: tuple[tuple[str, int, int], ...] = field(default=(), compare=False, repr=False)


@dataclass(frozen=True)
class _Entry:
    identity: str
    kind: int
    flags: int
    mask: int


# --- For every system ------------------------------------------------------------------------


def rights(folder: Path, *, inside: bool = False) -> Rights | None:
    """Who may open the folder; `None` if this cannot be determined here. `inside`: instead who may
    open a new folder in it by the entries passed on. They can differ from those of the folder, and
    under Windows nobody needs the folder above to get to one in it. A local file system under Linux
    passes nothing on that would lead past the folder itself: there nobody."""
    try:
        if not os.path.isdir(files.long(folder)):
            return None
        return (_windows_rights if WINDOWS else _linux_rights)(folder, inside=inside)
    except (OSError, processes.Timeout):
        return None


def may_write(folder: Path) -> bool | None:
    """Whether this process may create something in the folder, without creating anything; `None`
    if this cannot be determined. Under Linux a "yes" counts only on a local file system: on a
    mount of a server it does not prove that the server allows it."""
    if not os.path.isdir(files.long(folder)):
        return None
    if WINDOWS:
        return _windows_may_write(folder)
    if not os.access(folder, os.W_OK | os.X_OK):
        return False
    try:
        kind = _mounted(folder)[1]
    except OSError:
        return None
    return True if kind in _LOCAL | _LOCAL_OTHER_RIGHTS else None


def covered(reader: Reader, by: Rights) -> bool:
    """Whether `by` lets the reader in too, by the identities alone. A refusal in `by` that hits
    only a part of the reader (a member of the group) is not seen. An entry of his own helps against
    the refusal of a broader group that comes later, if it reaches everything below."""
    if refused(reader, by) and (
        reader.identity == OWNER_RIGHTS
        or reader in by.partly
        or reader not in let_in_before(reader, by)
    ):
        return False
    return any(_includes(entry.identity, reader.identity) for entry in by.readers)


def refused(reader: Reader, by: Rights) -> bool:
    """Whether `by` expressly refuses the reader, by the identities alone."""
    return any(_includes(entry.identity, reader.identity) for entry in by.denied)


def let_in_before(reader: Reader, by: Rights) -> tuple[Reader, ...]:
    """Who is let in by `by` before every refusal that hits the reader."""
    before = [
        [first for first, then in by.late if then == entry]
        for entry in by.denied
        if _includes(entry.identity, reader.identity)
    ]
    return tuple(one for one in before[0] if all(one in some for some in before)) if before else ()


def gets_everywhere(reader: Reader) -> bool:
    """Whether the reader is one of those who are left out of `Rights.readers`: a refusal does not
    keep them out."""
    return _HARMLESS.fullmatch(reader.identity) is not None


def of_a_list(reader: Reader) -> bool:
    """Whether the identity comes from an access list (SID), not from the mode of a local file
    system under Linux. The two kinds cannot be compared."""
    return reader.identity.startswith("S-1-")


def own_user_hidden(rights_: Rights) -> bool:
    """Whether the own user of this process may be among the readers without being recognized: on a
    share under Linux."""
    # `nameless_account` asks nearly the same for one reader; kept apart because here the whole
    # answer stays open, there only a sentence is added to a violation.
    return not WINDOWS and any(of_a_list(reader) for reader in rights_.readers)


def nameless_account(reader: Reader) -> bool:
    """Whether this is an account or group of a computer or a domain whose name is not known here.
    It may be the own user: a server without a domain knows him by another identity."""
    # See `own_user_hidden`.
    return reader.name == reader.identity and reader.identity.startswith("S-1-5-21-")


class Obstacle(enum.StrEnum):
    """Why there is no answer to who may open a folder."""

    NO_FOLDER = "no_folder"  # missing or out of reach
    REFUSED = "refused"  # this process may not read the rights
    FILE_SYSTEM = "file_system"  # its rights cannot be read from here; the detail is its kind
    NO_PROGRAM = "no_program"  # `getcifsacl` is missing
    SERVER_LIST = "server_list"  # `getcifsacl` gives no list, or one that is not understood
    EXTENDED_LIST = "extended_list"  # a list besides the mode
    ENTRY = "entry"  # an entry of a kind that is not evaluated
    ERROR = "error"  # the detail is the reason of the system


def obstacle(folder: Path) -> tuple[Obstacle, str]:
    """Why `rights` had no answer for this folder, and a detail; asked afterwards."""
    try:
        if not os.path.isdir(files.long(folder)):
            return Obstacle.NO_FOLDER, ""
        if WINDOWS:
            _windows_rights(folder)
            return Obstacle.ENTRY, ""
        path, kind = _mounted(folder)
        if kind in _SHARES:
            missing = shutil.which("getcifsacl") is None
            return Obstacle.NO_PROGRAM if missing else Obstacle.SERVER_LIST, ""
        return _mode_obstacle(path, kind) or (Obstacle.ENTRY, "")
    except PermissionError:
        return Obstacle.REFUSED, ""
    except OSError as error:
        return Obstacle.ERROR, log.error_text(error)


def mount_kind(folder: Path) -> str | None:
    """Under Linux the kind of the file system of the folder; `None` if unknown and elsewhere."""
    if WINDOWS:
        return None
    try:
        return _mounted(folder)[1]
    except OSError:
        return None


def path_by_mount(outer: Path, folder: Path) -> str | None:
    """Under Linux the path of `folder` from `outer` if both lead to the same origin over different
    mounts, which no comparison of the folders above shows; empty if they are the same folder.
    `None` if it lies elsewhere, if the mount table does not tell, and under Windows."""
    if WINDOWS:
        return None
    try:
        root, place = _entered(outer), _entered(folder)
        rel_path = path_below(mounts(), root, place)
        if rel_path:
            # Another mount may cover the place in `outer`; then something else lies there.
            seen = _entered(Path(root, rel_path))
            if path_below(mounts(), seen, place) != "":
                return None
        return rel_path
    except (OSError, ValueError):
        return None


def closed_above(folder: Path) -> Path | None:
    """Under Linux the nearest folder above that does not let everyone pass: then the rights of the
    folder itself do not tell who gets there. Under Windows nobody is stopped above by default, and
    on a share the server decides, not the folders above the mount."""
    if WINDOWS or mount_kind(folder) in _SHARES:
        return None
    for above in Path(os.path.realpath(folder)).parents:
        try:
            if not os.stat(above).st_mode & stat.S_IXOTH:
                return above
        except OSError:
            return above
    return None


def _includes(group: str, identity: str) -> bool:
    if group == _EVERYONE:
        return True
    if group == OWNER_RIGHTS:
        return False  # Each folder has an owner of its own.
    if identity == group:
        return True
    if group == OTHER:
        return identity.startswith(("uid:", "gid:"))
    return (
        group in _BROAD
        and _ACCOUNT.fullmatch(identity) is not None
        and _GUEST.fullmatch(identity) is None
    )


# --- Access list -----------------------------------------------------------------------------


def _evaluated(entries: Iterable[_Entry], *, inside: bool = False) -> Rights | None:
    """The rights by these entries, with the identities as names. The system goes through the
    entries in order, so the first one decides. `None` for an entry of an unknown kind, such as one
    with a condition."""
    readers: list[str] = []
    denied: list[str] = []
    late: list[tuple[str, str]] = []
    passed_on: dict[str, int] = {}  # To what the entries so far that let someone in are passed on.
    elsewhere: list[str] = []  # Refused so far, but not for what is asked here.
    partly: set[str] = set()
    listed: list[tuple[str, int, int]] = []

    def fully(one: str, hit: str, below: int) -> bool:
        """Whether `one` is let in to everything a refusal now would keep `hit` from."""
        before = any(_includes(group, hit) for group in elsewhere)
        return not before and not below & ~passed_on[one]

    for entry in entries:
        if not entry.mask & _LISTS:
            continue
        below = entry.flags & _EVERYTHING_BELOW
        if entry.kind == _ALLOWED:
            passed_on[entry.identity] = passed_on.get(entry.identity, 0) | below
        listed.append((entry.identity, entry.kind, entry.flags & ~_INHERITED))
        if not _counts(entry, inside=inside):
            if entry.kind == _DENIED:
                elsewhere.append(entry.identity)
            continue
        if entry.kind not in (_ALLOWED, _DENIED):
            return None
        if _EVERYONE in denied or entry.identity in readers or entry.identity in denied:
            continue
        if entry.kind == _ALLOWED:
            readers.append(entry.identity)
            continue
        hit = entry.identity
        # Without effect if all it hits were let in before.
        if any(_includes(one, hit) and fully(one, hit, below) for one in readers):
            continue
        denied.append(hit)
        late += [(one, hit) for one in readers]
        partly |= {one for one in readers if _includes(hit, one) and not fully(one, one, below)}
    shown = {one: Reader(one, one) for one in (*readers, *denied)}
    others = [one for one in readers if not _HARMLESS.fullmatch(one)]
    return Rights(
        tuple(shown[one] for one in others),
        tuple(shown[one] for one in denied),
        tuple((shown[first], shown[then]) for first, then in late if first in others),
        tuple(shown[one] for one in others if passed_on[one] == _FOLDERS_INHERIT),
        tuple(shown[one] for one in others if one in partly or passed_on[one] != _EVERYTHING_BELOW),
        tuple(listed),
    )


def _counts(entry: _Entry, *, inside: bool) -> bool:
    """Whether the entry is for the folder itself or, with `inside`, for new folders in it."""
    if entry.identity == CREATOR_GROUP:
        # Nobody at the folder itself. Its files count too: they are open without the folder.
        return inside and bool(entry.flags & _EVERYTHING_BELOW)
    return bool(entry.flags & _FOLDERS_INHERIT if inside else not entry.flags & _INHERIT_ONLY)


def of_getcifsacl(text: str, *, inside: bool = False) -> Rights | None:
    """The rights from the output of `getcifsacl -r`. The program is silent about a list it cannot
    read, so a list without entries is `None` too."""
    entries: list[_Entry] = []
    in_list = False
    for line in text.split("\n"):  # `splitlines` would also cut at rare characters.
        if not line.strip(" "):
            continue
        if line == "DACL:":
            in_list = True
        elif line in ("SACL:", "No SACL"):
            in_list = False
        elif in_list:
            match = _ENTRY.fullmatch(line)
            if match is None:
                return None
            kind, flags, mask = (int(number, 16) for number in match.groups()[1:])
            entries.append(_Entry(match[1], kind, flags, mask))
    return _evaluated(entries, inside=inside) if entries else None


# --- Linux -----------------------------------------------------------------------------------


def mounts() -> str:
    """The mount table of this process."""
    return os.fsdecode(Path("/proc/self/mountinfo").read_bytes())


@dataclass(frozen=True)
class _Mount:
    """A line of the mount table: `root` is the folder of the file system that is mounted at
    `point`, `source` what was mounted."""

    device: str
    root: str
    point: str
    kind: str
    source: str


def _mounts_of(table: str) -> list[_Mount] | None:
    """The lines of the mount table; `None` if one is not understood."""
    found = []
    for line in table.split("\n"):  # `splitlines` would also cut at characters of a name.
        if not line:
            continue
        mount, separator, origin = line.partition(" - ")
        fields = mount.split(" ")
        if not separator or len(fields) < 6:
            return None
        kind, source = (*origin.split(" "), "")[:2]
        root, point, source = (
            re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), text)
            for text in (fields[3], fields[4], source)
        )
        found.append(_Mount(fields[2], root, point, kind, source))
    return found


def _mount_of(mounts_: Iterable[_Mount], path: str) -> _Mount | None:
    """The mount on which the absolute path lies. The deepest mount point counts, and of several at
    the same place the last one, which covers the others."""
    found = None
    for one in mounts_:
        inside = path == one.point or path.startswith(one.point.rstrip("/") + "/")
        if inside and (found is None or len(one.point) >= len(found.point)):
            found = one
    return found


def file_system(table: str, path: str) -> str | None:
    """The kind of the file system on which the absolute path lies. `None` if there is none or a
    line is not understood."""
    found = _mount_of(_mounts_of(table) or (), path)
    return found.kind if found else None


def path_below(table: str, outer: str, folder: str) -> str | None:
    """The path of `folder` from `outer`, both absolute, by what the mount table says about their
    origin; empty if both are the same folder, `None` if it lies elsewhere or is not known."""
    mounts_ = _mounts_of(table) or []
    above, below = _mount_of(mounts_, outer), _mount_of(mounts_, folder)
    if above is None or below is None:
        return None
    roots, places = _origins(mounts_, above, outer), _origins(mounts_, below, folder)
    for origin, root in roots.items():
        if origin in places:
            place = places[origin]
            inside = _begins_with(place, root, exact=above.kind not in _SHARES)
            return "/".join(place[len(root) :]) if inside else None
    return None


def _origins(mounts_: Iterable[_Mount], mount: _Mount, path: str) -> dict[str, tuple[str, ...]]:
    """Where the path on this mount really lies: the folders from the top of its file system, and
    for a network drive also those from its share or server, because the same share mounted twice
    can be two file systems."""
    root, inside = _names(mount.root), _names(path[len(mount.point) :])
    if mount.kind in _NFS:  # shows `/` as root whatever is mounted; the source is complete
        server, separator, export = mount.source.partition(":/")
        origin = f"{mount.kind} {server.lower()}"
        return {origin: (*_names(export), *root, *inside)} if separator else {}
    found = {mount.device: (*root, *inside)}
    if mount.kind in _SHARES:
        server, share, *rest = (*_names(mount.source.replace("\\", "/")), "", "")
        below = tuple(name for name in rest if name)
        # Usually the root names the folder below the share as well. If no mount of this file system
        # does, the root counts from that folder; with a root of its own besides, the source may be
        # that of an earlier mount, and nobody knows.
        if below and not any(
            _begins_with(_names(one.root), below, exact=False)
            for one in mounts_
            if one.device == mount.device
        ):
            if root:
                return found
            root = below
        if share:
            found[f"//{rel_path_text.comparable(f'{server}/{share}')}"] = (*root, *inside)
    return found


def _names(path: str) -> tuple[str, ...]:
    return tuple(name for name in path.split("/") if name)


def _begins_with(names: tuple[str, ...], first: tuple[str, ...], *, exact: bool) -> bool:
    """Whether the path leads through the folder `first`; on a share (not `exact`) neither case nor
    Unicode form counts."""
    start = names[: len(first)]
    if exact:
        return start == first
    return rel_path_text.comparable_all(start) == rel_path_text.comparable_all(first)


def of_mode(mode: int, uid: int, gid: int, *, own_uid: int) -> Rights:
    """The rights from owner, group and mode. The narrower class decides: whoever is the owner or in
    the group does not get what the others may, and is refused if they may more."""
    others = mode & _LIST_AND_ENTER == _LIST_AND_ENTER
    readers: list[Reader] = []
    denied: list[Reader] = []
    for identity, shift in ((f"uid:{uid}", 6), (f"gid:{gid}", 3)):
        if shift == 6 and uid in (0, own_uid):
            continue
        reader = Reader(identity, _linux_name(identity))
        if mode >> shift & _LIST_AND_ENTER == _LIST_AND_ENTER:
            readers.append(reader)
        elif others:
            denied.append(reader)
    if others:
        readers.append(Reader(OTHER, OTHER))
    return Rights(tuple(readers), tuple(denied))


def _mounted(folder: Path) -> tuple[str, str | None]:
    """The real path of the folder and the kind of its file system."""
    path = _entered(folder)
    return path, file_system(mounts(), path)


def _entered(folder: Path) -> str:
    """The real path of the folder, after a step into it: an automatic mount is only there after
    that, not after asking for it."""
    path = os.path.realpath(folder)
    os.path.isdir(os.path.join(path, "."))
    return path


def _linux_rights(folder: Path, *, inside: bool = False) -> Rights | None:
    path, kind = _mounted(folder)
    if kind in _SHARES:
        result = processes.run_with_deadline(["getcifsacl", "-r", path], deadline_s=DEADLINE_S)
        if result.return_value != 0:
            return None
        return of_getcifsacl(result.output.decode("utf-8", errors="replace"), inside=inside)
    if _mode_obstacle(path, kind) is not None:
        return None
    if inside:
        return Rights((), ())
    found = os.stat(path)
    return of_mode(stat.S_IMODE(found.st_mode), found.st_uid, found.st_gid, own_uid=os.geteuid())


def _mode_obstacle(path: str, kind: str | None) -> tuple[Obstacle, str] | None:
    """Why the mode of a folder that is on no share does not tell its rights; `None` if it does."""
    if kind not in _LOCAL:
        return Obstacle.FILE_SYSTEM, kind or "?"
    return (Obstacle.EXTENDED_LIST, "") if _extended_list(path) else None


def _extended_list(path: str) -> bool:
    """Whether the folder has an access list besides the mode, of whatever kind."""
    try:
        os.getxattr(path, _POSIX_LIST)
        return True
    except OSError as error:
        if error.errno not in (NO_DATA, errno.EOPNOTSUPP):
            raise
    try:
        names = os.listxattr(path)
    except OSError as error:
        if error.errno == errno.EOPNOTSUPP:
            return False
        raise
    return any(
        name == _SAMBA_LIST or (name.startswith("system.") and name != _POSIX_LIST_BELOW)
        for name in names
    )


def _linux_name(identity: str) -> str:
    kind, _, number = identity.partition(":")
    try:
        if kind == "uid":
            return importlib.import_module("pwd").getpwuid(int(number)).pw_name
        return importlib.import_module("grp").getgrgid(int(number)).gr_name
    except (ImportError, KeyError):
        return identity


# --- Windows ---------------------------------------------------------------------------------

_SE_FILE_OBJECT = 1
_OWNER_SECURITY_INFORMATION = 0x1
_DACL_SECURITY_INFORMATION = 0x4
_TOKEN_QUERY = 0x8
_TOKEN_USER = 1
_FILE_ADD_FILE = 0x2
_FILE_ADD_SUBDIRECTORY = 0x4
_SHARE_READ_WRITE_DELETE = 0x7
_OPEN_EXISTING = 3
_FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
_INVALID_HANDLE = ctypes.c_void_p(-1).value
_ERROR_ACCESS_DENIED = 5
_ERROR_WRITE_PROTECT = 19


class _ListHead(ctypes.Structure):
    _fields_ = [
        ("revision", ctypes.c_uint8),
        ("reserved", ctypes.c_uint8),
        ("size", ctypes.c_uint16),
        ("count", ctypes.c_uint16),
        ("reserved_2", ctypes.c_uint16),
    ]


class _EntryHead(ctypes.Structure):
    """Start of an entry; for the kinds allowed and denied the SID follows."""

    _fields_ = [
        ("kind", ctypes.c_uint8),
        ("flags", ctypes.c_uint8),
        ("size", ctypes.c_uint16),
        ("mask", ctypes.c_uint32),
    ]


def _library(name: str, functions: Iterable[tuple[str, list, object]]):
    library = ctypes.WinDLL(name, use_last_error=True)
    for function_name, arguments, return_value in functions:
        function = getattr(library, function_name)
        function.argtypes = arguments
        function.restype = return_value
    return library


def _libraries():
    pointer, text, number = ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32
    number_out = ctypes.POINTER(number)
    pointer_out = ctypes.POINTER(pointer)
    advapi32 = _library(
        "advapi32",
        (
            (
                "GetNamedSecurityInfoW",
                [
                    text,
                    ctypes.c_int,
                    number,
                    pointer_out,
                    pointer,
                    pointer_out,
                    pointer,
                    pointer_out,
                ],
                number,
            ),
            ("GetAce", [pointer, number, pointer_out], ctypes.c_int),
            ("ConvertSidToStringSidW", [pointer, pointer_out], ctypes.c_int),
            ("ConvertStringSidToSidW", [text, pointer_out], ctypes.c_int),
            (
                "LookupAccountSidW",
                [text, pointer, text, number_out, text, number_out, number_out],
                ctypes.c_int,
            ),
            ("OpenProcessToken", [pointer, number, pointer_out], ctypes.c_int),
            (
                "GetTokenInformation",
                [pointer, ctypes.c_int, pointer, number, number_out],
                ctypes.c_int,
            ),
        ),
    )
    kernel32 = _library(
        "kernel32",
        (
            ("CreateFileW", [text, number, number, pointer, number, number, pointer], pointer),
            ("CloseHandle", [pointer], ctypes.c_int),
            ("GetCurrentProcess", [], pointer),
            ("LocalFree", [pointer], pointer),
        ),
    )
    return advapi32, kernel32


_advapi32, _kernel32 = _libraries() if WINDOWS else (None, None)


def _succeeded(result: int) -> None:
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())


def _windows_rights(folder: Path, *, inside: bool = False) -> Rights | None:
    # Resolved first: the function would show the rights of a junction, not of its target.
    path = files.long(os.path.realpath(folder))
    owner, access_list, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    error = _advapi32.GetNamedSecurityInfoW(
        path,
        _SE_FILE_OBJECT,
        _OWNER_SECURITY_INFORMATION | _DACL_SECURITY_INFORMATION,
        ctypes.byref(owner),
        None,
        ctypes.byref(access_list),
        None,
        ctypes.byref(descriptor),
    )
    if error:
        raise ctypes.WinError(error)
    try:
        if not access_list:  # No list at all: the system lets everyone in.
            return Rights((_windows_reader(_EVERYONE),), ())
        found = _evaluated(_windows_entries(access_list, _owner_sid(owner)), inside=inside)
    finally:
        _kernel32.LocalFree(descriptor)
    if found is None:
        return None
    own = _own_sid()
    named = {one: _windows_reader(one.identity) for one in (*found.readers, *found.denied)}
    return Rights(
        tuple(named[one] for one in found.readers if one.identity != own),
        tuple(named[one] for one in found.denied),
        tuple((named[first], named[then]) for first, then in found.late if first.identity != own),
        tuple(named[one] for one in found.names_only if one.identity != own),
        tuple(named[one] for one in found.partly if one.identity != own),
        tuple(one for one in found.entries if one[0] != own),
    )


def _owner_sid(owner: ctypes.c_void_p) -> str:
    """The owner; if the folder has none, the entry for the owner stays as it is."""
    return _sid_text(owner.value) if owner else OWNER_RIGHTS


def _windows_entries(access_list: ctypes.c_void_p, owner: str) -> list[_Entry]:
    """The entries in their order; one for the owner carries the identity of the owner."""
    entries = []
    for index in range(_ListHead.from_address(access_list.value).count):
        place = ctypes.c_void_p()
        _succeeded(_advapi32.GetAce(access_list, index, ctypes.byref(place)))
        head = _EntryHead.from_address(place.value)
        # Other kinds carry something else before the SID; `_evaluated` does not use theirs.
        plain = head.kind in (_ALLOWED, _DENIED)
        sid = _sid_text(place.value + ctypes.sizeof(_EntryHead)) if plain else ""
        identity = owner if sid == OWNER_RIGHTS else sid
        entries.append(_Entry(identity, head.kind, head.flags, head.mask))
    return entries


def _sid_text(sid: int) -> str:
    text = ctypes.c_void_p()
    _succeeded(_advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)))
    try:
        return ctypes.wstring_at(text.value)
    finally:
        _kernel32.LocalFree(text)


def _own_sid() -> str:
    handle = ctypes.c_void_p()
    process = _kernel32.GetCurrentProcess()
    _succeeded(_advapi32.OpenProcessToken(process, _TOKEN_QUERY, ctypes.byref(handle)))
    try:
        size = ctypes.c_uint32()
        _advapi32.GetTokenInformation(handle, _TOKEN_USER, None, 0, ctypes.byref(size))
        # Pointer-aligned: the answer starts with the pointer to the SID.
        data = (ctypes.c_void_p * (size.value // ctypes.sizeof(ctypes.c_void_p) + 1))()
        _succeeded(
            _advapi32.GetTokenInformation(handle, _TOKEN_USER, data, size, ctypes.byref(size))
        )
        return _sid_text(data[0])
    finally:
        _kernel32.CloseHandle(handle)


def _windows_reader(identity: str) -> Reader:
    """With `DOMAIN\\name`; if the system does not know the name, with the identity."""
    sid = ctypes.c_void_p()
    _succeeded(_advapi32.ConvertStringSidToSidW(identity, ctypes.byref(sid)))
    try:
        length = 256  # More than names of accounts and domains may have.
        name, domain = ctypes.create_unicode_buffer(length), ctypes.create_unicode_buffer(length)
        known = _advapi32.LookupAccountSidW(
            None,
            sid,
            name,
            ctypes.byref(ctypes.c_uint32(length)),
            domain,
            ctypes.byref(ctypes.c_uint32(length)),
            ctypes.byref(ctypes.c_uint32()),
        )
    finally:
        _kernel32.LocalFree(sid)
    if not known or not name.value:
        return Reader(identity, identity)
    return Reader(identity, f"{domain.value}\\{name.value}" if domain.value else name.value)


def _windows_may_write(folder: Path) -> bool | None:
    handle = _kernel32.CreateFileW(
        files.long(folder),
        _FILE_ADD_FILE | _FILE_ADD_SUBDIRECTORY,
        _SHARE_READ_WRITE_DELETE,
        None,
        _OPEN_EXISTING,
        _FILE_FLAG_BACKUP_SEMANTICS,
        None,
    )
    if handle == _INVALID_HANDLE:
        refused = ctypes.get_last_error() in (_ERROR_ACCESS_DENIED, _ERROR_WRITE_PROTECT)
        return False if refused else None
    _kernel32.CloseHandle(handle)
    return True
