"""Rights of a folder: who may open it, who is refused, and whether this process may write in it.

Under Windows with real folders and `icacls`, by identities and never by names, because those are
localized. The parts that only Linux uses are pure functions and run everywhere.
"""

import ctypes
import errno
import os
import subprocess
from pathlib import Path

import pytest

from tests.environment import access
from vbkb.base import access_rights, processes
from vbkb.base.access_rights import Reader, Rights

only_windows = pytest.mark.skipif(not access.WINDOWS, reason="nur unter Windows gibt es icacls")
only_linux = pytest.mark.skipif(access.WINDOWS, reason="nur Linux hat Eigentümer und Modus")

EVERYONE = "S-1-1-0"
ANONYMOUS = "S-1-5-7"
AUTHENTICATED = "S-1-5-11"
SYSTEM = "S-1-5-18"
OWNER_RIGHTS = "S-1-3-4"
CREATOR_GROUP = "S-1-3-1"
ADMINISTRATORS = "S-1-5-32-544"
USERS = "S-1-5-32-545"
GUESTS = "S-1-5-32-546"
DOMAIN = "S-1-5-21-1111111111-2222222222-3333333333"
GROUP = f"{DOMAIN}-1006"
OTHER_GROUP = f"{DOMAIN}-1007"
LIST = "0x1200a9"

# As cifs-utils 7.4 prints it with `-r` for a share of a Windows machine.
SHARE = f"""# filename: /mnt/share
REVISION:0x1
CONTROL:0x9404
OWNER:S-1-0x49400000000
GROUP:S-1-0x49400000000
DACL:
ACL:{GROUP}:0x0/0x3/0x1200a9
ACL:{DOMAIN}-1004:0x0/0x3/0x1301bf
ACL:{ADMINISTRATORS}:0x0/0x3/0x1f01ff
ACL:{SYSTEM}:0x0/0x3/0x1f01ff
No SACL

"""


def reader(identity: str) -> Reader:
    return Reader(identity, identity)


def of(readers: tuple[str, ...], denied: tuple[str, ...] = ()) -> Rights:
    return Rights(tuple(map(reader, readers)), tuple(map(reader, denied)))


def identities(entries: tuple[Reader, ...]) -> list[str]:
    return [entry.identity for entry in entries]


def share(*entries: str) -> str:
    lines = "".join(f"ACL:{entry}\n" for entry in entries)
    return f"# filename: /mnt/share\nREVISION:0x1\nDACL:\n{lines}No SACL\n"


# --- Windows ---------------------------------------------------------------------------------


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """A folder that only the own user, SYSTEM and the administrators may open."""
    place = tmp_path / "folder"
    place.mkdir()
    if access.WINDOWS:
        own = f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}"
        icacls(place, "/inheritance:r", "/grant", f"{own}:(OI)(CI)F")
        icacls(place, "/grant", f"*{SYSTEM}:(OI)(CI)F", f"*{ADMINISTRATORS}:(OI)(CI)F")
    return place


def icacls(folder: Path, *arguments: str) -> None:
    subprocess.run(["icacls", str(folder), *arguments, "/q"], check=True, capture_output=True)


def set_list(folder: Path, sddl: str) -> None:
    """Replaces the access list by the one described in the text form of Windows."""
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    descriptor = ctypes.c_void_p()
    if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        ctypes.c_wchar_p(sddl), 1, ctypes.byref(descriptor), None
    ) or not advapi32.SetFileSecurityW(ctypes.c_wchar_p(str(folder)), 0x4, descriptor):
        raise ctypes.WinError(ctypes.get_last_error())
    ctypes.WinDLL("kernel32").LocalFree(descriptor)


@only_windows
def test_harmless_ones_and_the_own_user_are_left_out(folder: Path) -> None:
    icacls(folder, "/grant", "*S-1-3-0:(OI)(CI)F", f"*{OWNER_RIGHTS}:F")
    assert access_rights.rights(folder) == Rights((), ())


@only_windows
@pytest.mark.parametrize("right", ["(RD)", "R", "RX", "F", "(GR)", "(GA)"])
def test_who_may_list_the_folder_is_a_reader(folder: Path, right: str) -> None:
    icacls(folder, "/grant", f"*{EVERYONE}:{right}")
    assert identities(access_rights.rights(folder).readers) == [EVERYONE]


@only_windows
def test_who_may_only_write_or_traverse_is_no_reader(folder: Path) -> None:
    icacls(folder, "/grant", f"*{EVERYONE}:(X)", f"*{USERS}:(WD)")
    assert access_rights.rights(folder) == Rights((), ())


@only_windows
def test_an_inherited_entry_counts(folder: Path) -> None:
    icacls(folder, "/grant", f"*{USERS}:(OI)(CI)RX")
    below = folder / "below"
    below.mkdir()
    assert identities(access_rights.rights(below).readers) == [USERS]


@only_windows
def test_an_entry_only_for_what_lies_below_does_not_count(folder: Path) -> None:
    icacls(folder, "/grant", f"*{USERS}:(OI)(CI)(IO)RX")
    assert access_rights.rights(folder) == Rights((), ())


@only_windows
def test_who_is_refused_is_in_denied(folder: Path) -> None:
    icacls(folder, "/grant", f"*{EVERYONE}:RX")
    icacls(folder, "/deny", f"*{GUESTS}:(RD)")
    found = access_rights.rights(folder)
    assert identities(found.readers) == [EVERYONE]
    assert identities(found.denied) == [GUESTS]


@only_windows
def test_a_readable_name_is_looked_up_and_an_unknown_identity_stays(folder: Path) -> None:
    # `icacls` refuses an identity without an account.
    set_list(folder, f"D:P(A;;FA;;;{EVERYONE})(A;;FR;;;{GROUP})")
    names = {entry.identity: entry.name for entry in access_rights.rights(folder).readers}
    assert names[GROUP] == GROUP
    assert names[EVERYONE] and names[EVERYONE] != EVERYONE


@only_windows
def test_without_an_access_list_everyone_reads(folder: Path) -> None:
    set_list(folder, "D:NO_ACCESS_CONTROL")
    assert identities(access_rights.rights(folder).readers) == [EVERYONE]


@pytest.fixture
def of_someone_else(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of the own user, seen by a process that runs under another one."""
    icacls(folder, "/setowner", f"{os.environ['USERDOMAIN']}\\{os.environ['USERNAME']}")
    monkeypatch.setattr(access_rights, "_own_sid", lambda: GROUP)
    return folder


@only_windows
def test_owner_rights_make_the_owner_a_reader(of_someone_else: Path) -> None:
    set_list(of_someone_else, "D:P(A;;FA;;;OW)")
    (found,) = access_rights.rights(of_someone_else).readers
    assert found.identity.startswith("S-1-5-21-")
    assert found.name.casefold().endswith("\\" + os.environ["USERNAME"].casefold())


@only_windows
def test_owner_rights_and_an_entry_of_the_owner_name_him_once(of_someone_else: Path) -> None:
    icacls(of_someone_else, "/grant", f"*{OWNER_RIGHTS}:F")
    assert len(access_rights.rights(of_someone_else).readers) == 1


@only_windows
def test_owner_rights_of_a_harmless_owner_name_nobody(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_list(folder, "D:P(A;;FA;;;OW)")
    monkeypatch.setattr(access_rights, "_owner_sid", lambda _: ADMINISTRATORS)
    monkeypatch.setattr(access_rights, "_own_sid", lambda: GROUP)
    assert access_rights.rights(folder) == Rights((), ())


@only_windows
def test_a_junction_shows_the_rights_of_its_target(folder: Path, tmp_path: Path) -> None:
    icacls(folder, "/grant", f"*{EVERYONE}:RX")
    link = tmp_path / "link"
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(folder)], check=True, capture_output=True
    )
    icacls(link, "/grant", f"*{USERS}:RX", "/L")
    assert identities(access_rights.rights(link).readers) == [EVERYONE]


@only_windows
def test_a_deep_folder_works(folder: Path) -> None:
    deep = folder.joinpath(*["a" * 60] * 5)
    os.makedirs("\\\\?\\" + str(deep))
    assert access_rights.rights(deep) == Rights((), ())
    assert access_rights.may_write(deep) is True


# --- Every system: writing by this process ----------------------------------------------------


def test_what_is_no_folder_cannot_be_determined(tmp_path: Path) -> None:
    file = tmp_path / "file.txt"
    file.write_text("x")
    for path in (tmp_path / "missing", file):
        assert access_rights.rights(path) is None
        assert access_rights.may_write(path) is None


def test_own_folder_is_writable_and_stays_empty(folder: Path) -> None:
    assert access_rights.may_write(folder) is True
    assert list(folder.iterdir()) == []


def test_a_folder_without_write_permission_is_not_writable(folder: Path) -> None:
    with access.not_writable(folder):
        assert access_rights.may_write(folder) is False


@only_windows
def test_a_folder_locked_by_someone_else_leaves_writing_open(folder: Path) -> None:
    with access.locked(folder):
        assert access_rights.may_write(folder) is None


# --- Output of getcifsacl ---------------------------------------------------------------------


def test_share_lists_its_readers_without_the_harmless_ones() -> None:
    assert access_rights.of_getcifsacl(SHARE) == of((GROUP, f"{DOMAIN}-1004"))


def test_share_only_with_harmless_ones_has_no_readers() -> None:
    text = share(f"{SYSTEM}:0x0/0x3/0x1f01ff", f"{DOMAIN}-512:0x0/0x3/0x1f01ff")
    assert access_rights.of_getcifsacl(text) == Rights((), ())


@pytest.mark.parametrize("mask", ["0x1", "0x80000000", "0x10000000"])
def test_share_generic_rights_count_as_reading(mask: str) -> None:
    text = share(f"{GROUP}:0x0/0x0/{mask}")
    assert access_rights.of_getcifsacl(text) == of((GROUP,))


def test_share_inherited_counts_and_inherit_only_does_not() -> None:
    text = share(f"{GROUP}:0x0/0x13/{LIST}", f"{OTHER_GROUP}:0x0/0xb/{LIST}")
    assert access_rights.of_getcifsacl(text) == of((GROUP,))


def test_share_owner_rights_stay_a_reader_of_their_own() -> None:
    text = share(f"{OWNER_RIGHTS}:0x0/0x0/{LIST}")
    assert access_rights.of_getcifsacl(text) == of((OWNER_RIGHTS,))


@pytest.mark.parametrize("line", ["", "  "])
def test_share_an_empty_line_hides_no_later_entry(line: str) -> None:
    text = share(f"{SYSTEM}:0x0/0x3/0x1f01ff\n{line}", f"{GROUP}:0x0/0x3/{LIST}")
    assert access_rights.of_getcifsacl(text) == of((GROUP,))


def test_share_the_first_entry_decides_for_the_same_identity() -> None:
    text = share(
        f"{GROUP}:0x1/0x0/{LIST}",
        f"{OTHER_GROUP}:0x0/0x0/{LIST}",
        f"{GROUP}:0x0/0x0/{LIST}",
        f"{OTHER_GROUP}:0x1/0x10/{LIST}",
    )
    assert access_rights.of_getcifsacl(text) == of((OTHER_GROUP,), (GROUP,))


def test_share_after_everyone_is_refused_nobody_else_reads() -> None:
    text = share(f"{EVERYONE}:0x1/0x0/{LIST}", f"{GROUP}:0x0/0x0/{LIST}")
    assert access_rights.of_getcifsacl(text) == of((), (EVERYONE,))


@pytest.mark.parametrize(
    "text",
    [
        "",
        share(),
        SHARE.replace("DACL:\n", "No DACL\n"),
        share(f"{GROUP}:ALLOWED/OI|CI/READ"),
        share(f"BUILTIN\\Users:0x0/0x3/{LIST}"),
        share(f"{SYSTEM}:0x0/0x3/0x1f01ff", "something new"),
        share(f"{GROUP}:0x9/0x3/{LIST}"),
        share(f"{SYSTEM}:0x0/0x3/0x1f01ff\u2028", f"{GROUP}:0x0/0x3/{LIST}"),
    ],
    ids=[
        "empty",
        "no-entry",
        "no-list",
        "not-raw",
        "name",
        "unknown-line",
        "conditional",
        "rare-character",
    ],
)
def test_share_output_that_is_not_understood_is_none(text: str) -> None:
    assert access_rights.of_getcifsacl(text) is None


def allowed(identity: str, flags: str = "0x3") -> str:
    return f"{identity}:0x0/{flags}/{LIST}"


def refusal(identity: str, flags: str = "0x3") -> str:
    return f"{identity}:0x1/{flags}/{LIST}"


def pairs(found: Rights) -> list[tuple[str, str]]:
    return [(first.identity, then.identity) for first, then in found.late]


def test_a_refusal_after_an_entry_that_lets_in_the_same_people_has_no_effect() -> None:
    """An own entry for the users comes before an inherited refusal."""
    for broad in (USERS, AUTHENTICATED, EVERYONE):
        found = access_rights.of_getcifsacl(share(allowed(broad), refusal(GROUP, "0x13")))
        assert found == of((broad,))
    found = access_rights.of_getcifsacl(share(refusal(GROUP), allowed(USERS)))
    assert found == of((USERS,), (GROUP,))


@pytest.mark.parametrize("flags", ["0x0", "0x2"])
def test_a_refusal_that_reaches_further_than_the_entry_before_it_stays(flags: str) -> None:
    """The group may list the folder, but not open the files in it."""
    found = access_rights.of_getcifsacl(share(allowed(USERS, flags), refusal(GROUP)))
    assert identities(found.denied) == [GROUP]
    assert pairs(found) == [(USERS, GROUP)]


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([allowed(GROUP), refusal(USERS)], True),
        ([allowed(USERS), refusal(EVERYONE)], True),
        ([refusal(USERS), allowed(GROUP)], False),
        ([allowed(GROUP), refusal(OTHER_GROUP), refusal(USERS)], True),
        # Let in at the folder alone, or kept from what is below before that
        ([allowed(GROUP, "0x0"), refusal(USERS)], False),
        ([allowed(GROUP, "0x2"), refusal(EVERYONE)], False),
        ([refusal(GROUP, "0xb"), allowed(GROUP), refusal(USERS)], False),
    ],
)
def test_an_entry_of_its_own_helps_against_a_later_refusal(entries, expected: bool) -> None:
    found = access_rights.of_getcifsacl(share(*entries))
    assert access_rights.covered(found.readers[0], found) is expected


def test_owner_rights_before_a_refusal_cover_no_other_owner() -> None:
    found = access_rights.of_getcifsacl(share(allowed(OWNER_RIGHTS), refusal(EVERYONE)))
    assert not access_rights.covered(reader(OWNER_RIGHTS), found)


@pytest.mark.parametrize("before", [GROUP, EVERYONE])
def test_a_refusal_stays_if_one_only_for_below_stands_before_the_entry(before: str) -> None:
    text = share(refusal(before, "0xb"), allowed(USERS), refusal(GROUP, "0x13"))
    assert identities(access_rights.of_getcifsacl(text).denied) == [GROUP]


def test_an_entry_in_two_parts_reaches_as_far_as_both() -> None:
    """Windows splits an entry with general rights: one for the folder, one for what is below."""
    text = share(allowed(USERS, "0x0"), allowed(USERS, "0xb"), refusal(GROUP))
    assert access_rights.of_getcifsacl(text) == of((USERS,))


def test_a_refusal_after_an_entry_for_others_is_remembered_with_them() -> None:
    text = share(allowed(SYSTEM), allowed(ADMINISTRATORS), allowed(GROUP), refusal(OTHER_GROUP))
    found = access_rights.of_getcifsacl(text)
    assert identities(found.denied) == [OTHER_GROUP]
    assert pairs(found) == [(GROUP, OTHER_GROUP)]
    found = access_rights.of_getcifsacl(share(refusal(OTHER_GROUP), allowed(GROUP)))
    assert found.late == ()


def test_who_is_let_in_before_every_refusal_of_a_reader() -> None:
    text = share(refusal(OTHER_GROUP), allowed(GROUP), refusal(USERS))
    found = access_rights.of_getcifsacl(text)
    assert access_rights.let_in_before(reader(OTHER_GROUP), found) == ()
    assert access_rights.let_in_before(reader(f"{DOMAIN}-1008"), found) == (reader(GROUP),)
    assert access_rights.let_in_before(reader(GROUP), of((USERS,))) == ()


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([allowed(USERS)], []),
        ([allowed(USERS, "0x2")], [USERS]),  # "List folder contents"
        ([allowed(USERS, "0x12")], [USERS]),  # inherited
        ([allowed(USERS, "0x0")], []),  # only this folder: to pass through
        ([allowed(USERS, "0x2"), allowed(USERS, "0x9")], []),  # besides, the files
        ([allowed(USERS, "0x0"), allowed(USERS, "0xa")], [USERS]),
        ([allowed(SYSTEM, "0x2")], []),
        ([refusal(USERS, "0x2")], []),
    ],
)
def test_who_may_list_but_gets_no_right_to_the_files(entries: list[str], expected) -> None:
    found = access_rights.of_getcifsacl(share(*entries))
    assert identities(found.names_only) == expected


def test_creator_group_counts_only_for_what_is_created_in_the_folder() -> None:
    text = share(allowed(CREATOR_GROUP), allowed(GROUP))
    assert access_rights.of_getcifsacl(text) == of((GROUP,))
    assert identities(access_rights.of_getcifsacl(text, inside=True).readers) == [
        CREATOR_GROUP,
        GROUP,
    ]
    text = share(allowed(CREATOR_GROUP, "0x0"))
    assert access_rights.of_getcifsacl(text, inside=True) == Rights((), ())
    # Only for the files: nobody else sees the folder, but the files created in it are open.
    text = share(allowed(CREATOR_GROUP, "0x1"))
    found = access_rights.of_getcifsacl(text, inside=True)
    assert identities(found.readers) == [CREATOR_GROUP]


@only_windows
def test_order_and_reach_of_a_real_list(folder: Path) -> None:
    set_list(
        folder,
        f"D:P(A;OICI;FA;;;SY)(A;CI;0x1200a9;;;{GROUP})(D;OICI;FR;;;{OTHER_GROUP})"
        f"(A;OICI;FR;;;{USERS})(D;OICI;FR;;;{DOMAIN}-1008)",
    )
    found = access_rights.rights(folder)
    assert identities(found.readers) == [GROUP, USERS]
    assert identities(found.denied) == [OTHER_GROUP]
    assert pairs(found) == [(GROUP, OTHER_GROUP)]
    assert identities(found.names_only) == [GROUP]


@only_windows
def test_the_own_user_makes_no_refusal_late(folder: Path, monkeypatch) -> None:
    monkeypatch.setattr(access_rights, "_own_sid", lambda: GROUP)
    set_list(folder, f"D:P(A;CI;FA;;;{GROUP})(D;OICI;FR;;;{OTHER_GROUP})")
    found = access_rights.rights(folder)
    assert (found.readers, found.late, found.names_only) == ((), (), ())
    assert identities(found.denied) == [OTHER_GROUP]


# --- Linux ------------------------------------------------------------------------------------

MOUNTS = r"""43 1 259:2 / / rw,relatime shared:1 - ext4 /dev/nvme0n1p2 rw
122 43 0:48 / /mnt/files rw,relatime shared:137 - autofs systemd-1 rw,fd=90
38 122 0:63 / /mnt/files ro,relatime shared:707 - cifs //192.0.2.1/files rw,uid=1000
50 43 0:70 / /mnt/two\040words rw - nfs4 192.0.2.1:/x rw
"""


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/home/a", "ext4"),
        ("/mnt/files", "cifs"),
        ("/mnt/files/a/b", "cifs"),
        ("/mnt/files2", "ext4"),
        ("/mnt/two words/a", "nfs4"),
    ],
)
def test_the_last_and_deepest_mount_counts(path: str, expected: str) -> None:
    assert access_rights.file_system(MOUNTS, path) == expected


@pytest.mark.parametrize("character", ["\u2028", "\x85", "\x0c", "\x1c", "\r", "\udcff"])
def test_a_rare_character_in_a_mount_name_is_part_of_the_name(character: str) -> None:
    table = f"{MOUNTS}51 43 0:71 / /mnt/a{character}b rw - cifs //192.0.2.1/x rw\n"
    assert access_rights.file_system(table, f"/mnt/a{character}b/c") == "cifs"
    assert access_rights.file_system(table, "/home") == "ext4"


def test_a_line_break_in_a_mount_name_is_decoded() -> None:
    table = MOUNTS + "51 43 0:71 / /mnt/a\\012b\\134c rw - cifs //192.0.2.1/x rw\n"
    assert access_rights.file_system(table, "/mnt/a\nb\\c") == "cifs"


@pytest.mark.parametrize("line", ["51 43", "51 43 0:71 / /mnt/a rw", "- cifs x rw"])
def test_a_mount_line_that_is_not_understood_leaves_it_open(line: str) -> None:
    assert access_rights.file_system(f"{MOUNTS}{line}\n", "/home") is None


def mounted(*lines: str) -> str:
    """A mount table: each line as `device root point kind source`."""
    fields = (line.split(" ") for line in ("259:2 / / ext4 /dev/sda1", *lines))
    return "".join(f"1 1 {d} {r} {p} rw shared:1 - {k} {s} rw\n" for d, r, p, k, s in fields)


SHARED = "0:63 / /mnt/share cifs //srv/Files"


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        # The memory alone, mounted for itself: where the path below the share stands.
        ([SHARED, "0:64 /Memory /mnt/own cifs //srv/Files/Memory"], "Memory"),
        ([SHARED, "0:64 / /mnt/own cifs //srv/Files/Memory"], "Memory"),
        ([SHARED, "0:64 /Memory /mnt/own cifs //srv/Files"], "Memory"),
        ([SHARED, "0:64 /A/Memory /mnt/own cifs //srv/Files/A/Memory/"], "A/Memory"),
        # Mounted with equal options both are one file system, with the source of the first one.
        ([SHARED, "0:63 /Memory /mnt/own cifs //srv/Files"], "Memory"),
        (
            [
                "0:63 / /mnt/share cifs //srv/Files/Memory",
                "0:63 /Memory /mnt/own cifs //srv/Files/Memory",
            ],
            "Memory",
        ),
        (
            [
                "0:63 / /mnt/share cifs //srv/Files/Memory",
                "0:63 /Memory /mnt/else cifs //srv/Files/Memory",
                "0:64 /Memory /mnt/own cifs //srv/Files/Memory",
            ],
            "Memory",
        ),
        # The volume is itself a folder of the share.
        (
            [
                "0:63 /Area /mnt/share cifs //srv/Files/Area",
                "0:64 /Area/Memory /mnt/own cifs //srv/Files/Area/Memory",
            ],
            "Memory",
        ),
        (
            [
                "0:63 / /mnt/share cifs //srv/Files/Area",
                "0:64 /Area/Memory /mnt/own cifs //srv/Files/Area/Memory",
            ],
            "Memory",
        ),
        # Spellings: case of a share, masked characters, umlauts in both Unicode forms.
        ([SHARED, "0:64 / /mnt/own smb3 //SRV/files/Memory"], "Memory"),
        ([SHARED, r"0:64 / /mnt/own cifs //srv/Files/My\040Memory"], "My Memory"),
        ([SHARED, r"0:64 / /mnt/own cifs \134\134srv\134Files\134Memory"], "Memory"),
        ([SHARED, "0:64 / /mnt/own cifs //srv/Files/Gedächtnis"], "Gedächtnis"),
        (
            [
                "0:63 / /mnt/share cifs //srv/Files/Büro",
                "0:64 / /mnt/own cifs //srv/Files/Bu\u0308ro/Memory",
            ],
            "Memory",
        ),
        # Automatic mounts below the real ones; the last one counts.
        (
            [
                "0:50 / /mnt/share autofs systemd-1",
                SHARED,
                "0:51 / /mnt/own autofs systemd-1",
                "0:64 / /mnt/own cifs //srv/Files/Memory",
            ],
            "Memory",
        ),
        # NFS never shows a root, not even if both are one file system.
        (
            ["0:63 / /mnt/share nfs4 srv:/files", "0:63 / /mnt/own nfs4 srv:/files/Memory"],
            "Memory",
        ),
        # Bind mounts.
        (["259:2 /mnt/share/Memory /mnt/own ext4 /dev/sda1"], "Memory"),
        (["8:1 /a /mnt/share xfs /dev/sdb1", "8:1 /a/b/c /mnt/own xfs /dev/sdb1"], "b/c"),
        # The same folder.
        ([SHARED, "0:64 / /mnt/own cifs //srv/Files"], ""),
    ],
)
def test_path_below_another_mount(lines: list[str], expected: str) -> None:
    table = mounted(*lines)
    assert access_rights.path_below(table, "/mnt/share", "/mnt/own") == expected
    deeper = f"{expected}/x y" if expected else "x y"
    assert access_rights.path_below(table, "/mnt/share", "/mnt/own/x y") == deeper


@pytest.mark.parametrize(
    "lines",
    [
        [SHARED, "0:64 /Memory /mnt/own cifs //srv/Other/Memory"],
        [SHARED, "0:64 /Memory /mnt/own cifs //other/Files/Memory"],
        [
            "0:63 /Area /mnt/share cifs //srv/Files/Area",
            "0:64 /Area2 /mnt/own cifs //srv/Files/Area2",
        ],
        ["0:63 /Area /mnt/share cifs //srv/Files/Area", "0:64 / /mnt/own cifs //srv/Files"],
        # Whose path the source names cannot be told: an earlier mount of the same file system.
        [
            "0:63 /Area /mnt/share cifs //srv/Files/Gone",
            "0:64 / /mnt/own cifs //srv/Files/Gone/Area/M",
        ],
        [SHARED, "0:64 / /mnt/own cifs //srv"],
        [SHARED, "0:64 / /mnt/own nfs4 srv:/Files/Memory"],
        ["0:63 / /mnt/share nfs4 srv:/files", "0:63 / /mnt/own nfs4 srv:/files2/Memory"],
        ["0:63 / /mnt/share nfs4 srv:/files", "0:64 / /mnt/own nfs4 other:/files/Memory"],
        ["0:63 / /mnt/share tmpfs tmpfs", "0:64 / /mnt/own tmpfs tmpfs"],
        ["0:63 / /mnt/share fuse.x x", "0:64 /Memory /mnt/own fuse.x x"],
        ["0:63 / /mnt/share autofs systemd-1", "0:64 / /mnt/own autofs systemd-1"],
        ["8:1 / /mnt/share ext4 /dev/sdb1", "8:2 /Memory /mnt/own ext4 /dev/sdb2"],
        ["8:1 /A /mnt/share ext4 /dev/sdb1", "8:1 /a/Memory /mnt/own ext4 /dev/sdb1"],
        [],
    ],
)
def test_another_origin_is_not_below(lines: list[str]) -> None:
    assert access_rights.path_below(mounted(*lines), "/mnt/share", "/mnt/own") is None


@pytest.mark.parametrize("line", ["51 43", "51 43 0:71 / /mnt/a rw", "- cifs x rw"])
def test_a_line_that_is_not_understood_leaves_the_path_open(line: str) -> None:
    table = mounted(SHARED, "0:64 / /mnt/own cifs //srv/Files/Memory")
    assert access_rights.path_below(f"{table}{line}\n", "/mnt/share", "/mnt/own") is None
    assert access_rights.path_below("", "/mnt/share", "/mnt/own") is None


def test_under_windows_the_mount_table_is_not_asked(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(access_rights, "WINDOWS", True)
    monkeypatch.setattr(access_rights, "mounts", lambda: pytest.fail("asked"))
    assert access_rights.path_by_mount(tmp_path, tmp_path / "a") is None


@only_linux
def test_without_a_readable_mount_table_the_path_is_open(monkeypatch, tmp_path: Path) -> None:
    def refused() -> str:
        raise PermissionError

    monkeypatch.setattr(access_rights, "mounts", refused)
    assert access_rights.path_by_mount(tmp_path, tmp_path / "a") is None


@only_linux
def test_place_covered_by_another_mount_is_not_the_folder(monkeypatch, tmp_path: Path) -> None:
    share, own = (Path(os.path.realpath(tmp_path)) / name for name in ("share", "own"))
    lines = [f"0:63 / {share} cifs //srv/F", f"0:64 / {own} cifs //srv/F/M"]
    monkeypatch.setattr(access_rights, "mounts", lambda: mounted(*lines))
    assert access_rights.path_by_mount(share, own) == "M"
    lines.append(f"0:65 / {share}/M tmpfs tmpfs")
    assert access_rights.path_by_mount(share, own) is None


@only_linux
def test_a_folder_is_entered_before_the_table_is_read(monkeypatch, tmp_path: Path) -> None:
    """An automatic mount shows only `autofs` until somebody steps in."""
    share, own = (Path(os.path.realpath(tmp_path)) / name for name in ("share", "own"))
    lines = {
        share: f"0:63 / {share} cifs //srv/F",
        own: f"0:64 / {own} cifs //srv/F/M",
    }
    entered: set[str] = set()
    real = os.path.isdir
    monkeypatch.setattr(os.path, "isdir", lambda path: entered.add(str(path)) or real(path))

    def table() -> str:
        return mounted(
            *(f"0:5{n} / {p} autofs systemd-1" for n, p in enumerate(lines)),
            *(line for p, line in lines.items() if f"{p}/." in entered),
        )

    monkeypatch.setattr(access_rights, "mounts", table)
    assert access_rights.path_by_mount(share, own) == "M"


def test_without_a_mount_the_file_system_is_unknown() -> None:
    assert access_rights.file_system("", "/home") is None


@pytest.mark.parametrize(
    ("mode", "readers", "denied"),
    [
        (0o700, ["uid:7"], []),
        (0o750, ["uid:7", "gid:8"], []),
        (0o755, ["uid:7", "gid:8", "other"], []),
        (0o744, ["uid:7"], []),
        (0o711, ["uid:7"], []),
        (0o705, ["uid:7", "other"], ["gid:8"]),
        (0o055, ["gid:8", "other"], ["uid:7"]),
        (0o000, [], []),
    ],
)
def test_mode_names_who_may_list_and_enter(mode: int, readers: list, denied: list) -> None:
    found = access_rights.of_mode(mode, 7, 8, own_uid=1000)
    assert (identities(found.readers), identities(found.denied)) == (readers, denied)


@pytest.mark.parametrize("uid", [0, 1000])
def test_mode_leaves_out_root_and_the_own_user(uid: int) -> None:
    assert access_rights.of_mode(0o700, uid, 8, own_uid=1000) == Rights((), ())


@only_linux
def test_local_folder_by_its_mode(folder: Path) -> None:
    folder.chmod(0o700)
    assert access_rights.rights(folder) == Rights((), ())
    folder.chmod(0o755)
    group = f"gid:{folder.stat().st_gid}"
    assert identities(access_rights.rights(folder).readers) == [group, "other"]


@pytest.fixture
def on_linux(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """The way through Linux with a local file system and without an extended access list."""

    def none_there(*_: object) -> bytes:
        raise OSError(access_rights.NO_DATA, "no data")

    monkeypatch.setattr(access_rights, "WINDOWS", False)
    monkeypatch.setattr(access_rights, "mounts", lambda: "")
    monkeypatch.setattr(access_rights, "file_system", lambda *_: "ext4")
    monkeypatch.setattr(os, "getxattr", none_there, raising=False)
    monkeypatch.setattr(os, "listxattr", lambda _: ["security.selinux", "user.a"], raising=False)
    monkeypatch.setattr(os, "geteuid", lambda: 1000, raising=False)
    return monkeypatch


@pytest.mark.parametrize(
    "kind", ["nfs", "nfs4", "fuse.sshfs", "9p", "autofs", "zfs", "overlay", None]
)
def test_other_file_systems_cannot_be_determined(on_linux, tmp_path: Path, kind) -> None:
    on_linux.setattr(access_rights, "file_system", lambda *_: kind)
    assert access_rights.rights(tmp_path) is None


@pytest.mark.parametrize(
    ("kind", "answer_of_the_system", "expected"),
    [
        ("ext4", True, True),
        ("ext4", False, False),
        ("vfat", True, True),
        ("zfs", True, True),
        ("overlay", True, None),
        ("cifs", True, None),
        ("cifs", False, False),
        ("nfs4", True, None),
        ("nfs4", False, False),
        ("fuse.sshfs", True, None),
        ("autofs", True, None),
        (None, True, None),
    ],
)
def test_only_a_local_file_system_proves_that_writing_is_allowed(
    on_linux, tmp_path: Path, kind, answer_of_the_system: bool, expected: bool | None
) -> None:
    on_linux.setattr(access_rights, "file_system", lambda *_: kind)
    on_linux.setattr(os, "access", lambda *_: answer_of_the_system)
    assert access_rights.may_write(tmp_path) is expected


def test_without_a_mount_table_nothing_is_determined(on_linux, tmp_path: Path) -> None:
    def broken() -> str:
        raise PermissionError("mountinfo")

    on_linux.setattr(access_rights, "mounts", broken)
    assert access_rights.rights(tmp_path) is None
    assert access_rights.may_write(tmp_path) is None


def test_an_extended_access_list_is_not_evaluated(on_linux, tmp_path: Path) -> None:
    assert access_rights.rights(tmp_path) is not None
    on_linux.setattr(os, "getxattr", lambda *_: b"\x02\x00\x00\x00", raising=False)
    assert access_rights.rights(tmp_path) is None


@pytest.mark.parametrize(
    "name", ["system.nfs4_acl", "system.richacl", "system.something_new", "security.NTACL"]
)
def test_an_access_list_of_another_kind_leaves_it_open(on_linux, tmp_path: Path, name) -> None:
    on_linux.setattr(os, "listxattr", lambda _: ["user.a", name], raising=False)
    assert access_rights.rights(tmp_path) is None


def test_a_list_only_for_new_entries_below_does_not_matter(on_linux, tmp_path: Path) -> None:
    on_linux.setattr(os, "listxattr", lambda _: ["system.posix_acl_default"], raising=False)
    assert access_rights.rights(tmp_path) is not None


def test_a_file_system_without_attributes_has_no_access_list(on_linux, tmp_path: Path) -> None:
    def unsupported(*_: object) -> list:
        raise OSError(errno.EOPNOTSUPP, "not supported")

    on_linux.setattr(os, "listxattr", unsupported, raising=False)
    on_linux.setattr(os, "getxattr", unsupported, raising=False)
    assert access_rights.rights(tmp_path) is not None


def test_an_access_list_that_cannot_be_asked_for_leaves_it_open(on_linux, tmp_path: Path) -> None:
    def refused(*_: object) -> bytes:
        raise PermissionError(13, "refused")

    on_linux.setattr(os, "getxattr", refused, raising=False)
    assert access_rights.rights(tmp_path) is None


def answer(result: processes.Result | Exception):
    def run(*_: object, **__: object) -> processes.Result:
        if isinstance(result, Exception):
            raise result
        return result

    return run


@pytest.mark.parametrize("kind", ["cifs", "smb3"])
def test_a_share_is_asked_through_getcifsacl(on_linux, tmp_path: Path, kind: str) -> None:
    on_linux.setattr(access_rights, "file_system", lambda *_: kind)
    result = processes.Result(0, SHARE.encode(), b"WARNING: Insufficient privileges")
    on_linux.setattr(processes, "run_with_deadline", answer(result))
    assert access_rights.rights(tmp_path) == of((GROUP, f"{DOMAIN}-1004"))


@pytest.mark.parametrize(
    "result",
    [
        FileNotFoundError("getcifsacl"),
        processes.Timeout(["getcifsacl"], 30),
        processes.Result(255, SHARE.encode(), b""),
    ],
    ids=["missing", "timeout", "failed"],
)
def test_a_share_without_an_answer_cannot_be_determined(on_linux, tmp_path: Path, result) -> None:
    on_linux.setattr(access_rights, "file_system", lambda *_: "cifs")
    on_linux.setattr(processes, "run_with_deadline", answer(result))
    assert access_rights.rights(tmp_path) is None


# --- Covered ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("identity", "by", "expected"),
    [
        (GROUP, of((GROUP,)), True),
        (GROUP, of((OTHER_GROUP,)), False),
        (GROUP, of(()), False),
        (GROUP, of((GROUP,), (GROUP,)), False),
        (GROUP, of((USERS,), (GROUP,)), False),
        (GROUP, of((USERS,), (AUTHENTICATED,)), False),
        (GROUP, of((EVERYONE,)), True),
        (ANONYMOUS, of((EVERYONE,)), True),
        ("uid:7", of((EVERYONE,)), True),
        (GROUP, of((AUTHENTICATED,)), True),
        (GROUP, of((USERS,)), True),
        (USERS, of((AUTHENTICATED,)), True),
        (AUTHENTICATED, of((USERS,)), True),
        (EVERYONE, of((AUTHENTICATED, USERS)), False),
        (ANONYMOUS, of((AUTHENTICATED, USERS)), False),
        (GUESTS, of((AUTHENTICATED, USERS)), False),
        (f"{DOMAIN}-501", of((AUTHENTICATED, USERS)), False),
        (f"{DOMAIN}-514", of((AUTHENTICATED, USERS)), False),
        ("uid:7", of((USERS,)), False),
        (USERS, of((GROUP,)), False),
        ("uid:7", of(("other",)), True),
        ("gid:8", of(("other",)), True),
        ("gid:8", of(("other",), ("gid:8",)), False),
        ("other", of(("other",)), True),
        ("other", of(("uid:7", "gid:8")), False),
        (GROUP, of(("other",)), False),
        (OWNER_RIGHTS, of((OWNER_RIGHTS,)), False),
        (OWNER_RIGHTS, of((EVERYONE,)), True),
        # An entry of its own helps only before the refusal of the broader group
        (GROUP, of((GROUP,), (USERS,)), False),
        (CREATOR_GROUP, of((USERS,)), True),
        (CREATOR_GROUP, of((AUTHENTICATED,)), True),
        (CREATOR_GROUP, of((GROUP,)), False),
    ],
)
def test_covered(identity: str, by: Rights, expected: bool) -> None:
    assert access_rights.covered(reader(identity), by) is expected


# --- Reasons and what the permissions check asks besides ---------------------------------------

Obstacle = access_rights.Obstacle


@pytest.mark.parametrize(
    ("kind", "program", "extended", "expected"),
    [
        ("nfs4", True, False, (Obstacle.FILE_SYSTEM, "nfs4")),
        (None, True, False, (Obstacle.FILE_SYSTEM, "?")),
        ("cifs", False, False, (Obstacle.NO_PROGRAM, "")),
        ("cifs", True, False, (Obstacle.SERVER_LIST, "")),
        ("ext4", True, True, (Obstacle.EXTENDED_LIST, "")),
        ("ext4", True, False, (Obstacle.ENTRY, "")),
    ],
)
def test_reason_under_linux(tmp_path, monkeypatch, kind, program, extended, expected):
    monkeypatch.setattr(access_rights, "WINDOWS", False)
    monkeypatch.setattr(access_rights, "_mounted", lambda folder: (str(folder), kind))
    monkeypatch.setattr(access_rights.shutil, "which", lambda name: name if program else None)
    monkeypatch.setattr(access_rights, "_extended_list", lambda path: extended)
    assert access_rights.obstacle(tmp_path) == expected


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (PermissionError(errno.EACCES, "x"), (Obstacle.REFUSED, "")),
        (OSError(errno.EIO, "gone"), (Obstacle.ERROR, "gone")),
    ],
)
def test_reason_of_the_system(tmp_path, monkeypatch, error, expected):
    def fails(folder):
        raise error

    monkeypatch.setattr(access_rights, "WINDOWS", False)
    monkeypatch.setattr(access_rights, "_mounted", fails)
    assert access_rights.obstacle(tmp_path) == expected
    assert access_rights.obstacle(tmp_path / "gone") == (Obstacle.NO_FOLDER, "")


@pytest.mark.parametrize("kind", ["ext4", "cifs"])
def test_nearest_folder_above_that_stops_others(tmp_path, monkeypatch, kind):
    folder = tmp_path / "home" / "work"
    folder.mkdir(parents=True)
    real = os.stat

    def state(path, **more):
        found = real(path, **more)
        mode = 0o40750 if Path(path).name == "home" else 0o40755
        return os.stat_result((mode, *found[1:]))

    monkeypatch.setattr(access_rights, "WINDOWS", False)
    monkeypatch.setattr(access_rights, "_mounted", lambda folder: (str(folder), kind))
    monkeypatch.setattr(access_rights.os, "stat", state)
    found = access_rights.closed_above(folder)
    assert (found.name if found else None) == ("home" if kind == "ext4" else None)


def test_refused_harmless_and_hidden(monkeypatch):
    rights = of((USERS,), (GROUP,))
    assert access_rights.refused(Reader(GROUP, GROUP), rights)
    assert not access_rights.refused(Reader(USERS, USERS), rights)
    assert access_rights.gets_everywhere(Reader(ADMINISTRATORS, ""))
    assert not access_rights.gets_everywhere(Reader(GROUP, ""))
    monkeypatch.setattr(access_rights, "WINDOWS", False)
    assert access_rights.own_user_hidden(rights)
    assert not access_rights.own_user_hidden(of(("uid:7",)))
    monkeypatch.setattr(access_rights, "WINDOWS", True)
    assert not access_rights.own_user_hidden(rights)


@only_windows
def test_entries_passed_on_to_the_folders_inside(folder: Path) -> None:
    icacls(folder, "/grant", f"*{USERS}:(OI)(CI)(IO)RX", f"*{GUESTS}:RX")
    (folder / "new").mkdir()
    assert identities(access_rights.rights(folder).readers) == [GUESTS]
    inside = access_rights.rights(folder, inside=True)
    assert identities(inside.readers) == [USERS]
    assert inside == access_rights.rights(folder / "new")


def test_entries_of_a_share_passed_on_to_the_folders_inside() -> None:
    text = share(f"{GROUP}:0x0/0xb/{LIST}", f"{OTHER_GROUP}:0x0/0x0/{LIST}")
    assert access_rights.of_getcifsacl(text) == of((OTHER_GROUP,))
    assert access_rights.of_getcifsacl(text, inside=True) == of((GROUP,))
