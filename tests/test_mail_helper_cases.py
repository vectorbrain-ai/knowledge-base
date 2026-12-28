import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import cases
from vbkb_mail.formats import MailError

WINDOWS = os.name == "nt"


class Office:
    """A small company: memory, file store and `setup.json`."""

    def __init__(self, root: Path) -> None:
        self.memory = root / "memory"
        self.store = root / "store"
        self.setup = root / "setup.json"
        self.volumes: list[tuple[str, str, Path]] = []
        self.memory.mkdir()

    def volume(self, kind: str, scan_path: str) -> Path:
        path = self.store / kind
        path.mkdir(parents=True)
        self.volumes.append((kind, scan_path, path))
        return path

    def case(self, case_id: str, num: str | None, name: str | None, scan_path: str) -> Path:
        """A case page as `vbkb.render.case_page` writes it."""
        folder = self.memory / case_id
        folder.mkdir(parents=True)
        quoted = scan_path.replace("'", "''")
        (folder / "_Project.md").write_text(
            f"---\ntype: {case_id.partition('/')[0]}\n"
            f"num: {json.dumps(num, ensure_ascii=False)}\n"
            f"name: {json.dumps(name, ensure_ascii=False)}\n"
            f"folder_path: '{quoted}'\ncount_documents: 1\ntags: []\n---\n\n# {num} — {name}\n",
            encoding="utf-8",
        )
        return folder

    def original(self, kind: str, relative: str) -> Path:
        path = self.store / kind / relative
        path.mkdir(parents=True)
        return path

    def open(self) -> cases.Company:
        heads = "".join(f"# {kind}\t{scan}\n" for kind, scan, _ in self.volumes)
        (self.memory / "_Folder_Directory.txt").write_text(
            "# Folder directory: type<TAB>path relative to the drive of the type\n"
            f"{heads}Projects\t3715_Riverside\n",
            encoding="utf-8",
        )
        sources = [{"type": kind, "name": "", "path": str(path)} for kind, _, path in self.volumes]
        self.setup.write_text(
            json.dumps({"memory": str(self.memory), "sources": sources}), encoding="utf-8-sig"
        )
        return cases.company(settings(self.setup))


def settings(setup) -> SimpleNamespace:
    return SimpleNamespace(setup=str(setup))


def fails(code: str, call, *args) -> dict:
    with pytest.raises(MailError) as error:
        call(*args)
    assert error.value.code == code
    return error.value.values


@pytest.fixture
def office(tmp_path) -> Office:
    return Office(tmp_path)


@pytest.fixture
def small(office) -> Office:
    office.volume("Projects", r"P:\Projects")
    for folder, num, name in [
        ("3715_Riverside", "3715", "Riverside"),
        ("3715-2_Riverside_Annex", "3715-2", "Riverside Annex"),
        ("3719_Hilltop", "3719", "Hilltop"),
    ]:
        office.case(f"Projects/{folder}", num, name, rf"P:\Projects\{folder}")
        office.original("Projects", folder)
    return office


@pytest.fixture
def riverside(tmp_path) -> cases.Case:
    folder = tmp_path / "store" / "3715_Riverside"
    (folder / "plans").mkdir(parents=True)
    (folder / "plans" / "a.pdf").write_bytes(b"a")
    (tmp_path / "store" / "secret").mkdir()
    return cases.Case("Projects/3715_Riverside", "3715", "Riverside", "Projects", folder)


def link(path: Path, target: Path) -> None:
    """A junction on Windows, where a symbolic link needs special rights."""
    if WINDOWS:
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(path), str(target)], check=True, capture_output=True
        )
    else:
        path.symlink_to(target, target_is_directory=True)


# --- company --------------------------------------------------------------------------------


def test_company(small):
    for name in ("_Requests/x", "Web/Reconcile", "Skills/vbkb-mail", ".git/x"):
        (small.memory / name).mkdir(parents=True)
    (small.memory / "Projects" / "note.txt").write_text("x")
    home = small.open()
    assert home.memory == small.memory
    assert home.sources == {"Projects": small.store / "Projects"}
    assert home.ids == [
        "Projects/3715-2_Riverside_Annex",
        "Projects/3715_Riverside",
        "Projects/3719_Hilltop",
    ]


def test_with_cases_leaves_out_groups_without_a_case(small):
    for free in ("Archive/Letters", "Archive/Plans", "Projects/3000_No_page"):
        (small.memory / free).mkdir(parents=True)
    home = small.open()
    assert cases.with_cases(home) == [
        "Projects/3000_No_page",
        "Projects/3715-2_Riverside_Annex",
        "Projects/3715_Riverside",
        "Projects/3719_Hilltop",
    ]
    assert home.ids == ["Archive/Letters", "Archive/Plans", *cases.with_cases(home)]


def test_with_cases_without_any_case(office):
    (office.memory / "Archive" / "Letters").mkdir(parents=True)
    home = office.open()
    assert home.ids == ["Archive/Letters"]
    assert cases.with_cases(home) == []


def test_without_a_setup():
    assert fails("no_setup", cases.company, settings("")) == {}


@pytest.mark.parametrize(
    "content",
    [
        None,
        "{",
        "[]",
        "{}",
        '{"memory": 5, "sources": []}',
        '{"memory": "", "sources": []}',
        '{"memory": "C:/memory", "sources": [{"type": "Projects"}]}',
    ],
)
def test_unreadable_setup(tmp_path, content):
    setup = tmp_path / "setup.json"
    if content is not None:
        setup.write_text(content)
    assert fails("setup_unreadable", cases.company, settings(setup)) == {"path": str(setup)}


def test_memory_missing(tmp_path):
    setup = tmp_path / "setup.json"
    memory = str(tmp_path / "memory")
    setup.write_text(json.dumps({"memory": memory, "sources": []}))
    assert fails("folder_missing", cases.company, settings(setup)) == {"folder": memory}


def test_first_volume_of_a_type_counts(tmp_path, small):
    small.volumes.append(("Projects", r"Q:\More", tmp_path / "more"))
    assert small.open().sources == {"Projects": small.store / "Projects"}


@pytest.mark.skipif(not WINDOWS, reason="drive letters")
def test_a_bare_drive_letter_is_the_whole_drive():
    assert cases._root("P:") == Path("P:/")


def test_a_group_that_cannot_be_read_does_not_stop_the_others(small, monkeypatch):
    (small.memory / "Locked" / "1").mkdir(parents=True)
    scandir = os.scandir

    def scan(path):
        if Path(path).name == "Locked":
            raise PermissionError
        return scandir(path)

    monkeypatch.setattr(cases.os, "scandir", scan)
    assert len(small.open().ids) == 3


# --- find -----------------------------------------------------------------------------------


def test_find(small):
    case = cases.find(small.open(), "Projects/3715_Riverside")
    assert case.shown == {"id": "Projects/3715_Riverside", "number": "3715", "name": "Riverside"}
    assert case.type == "Projects"
    assert case.folder == small.store / "Projects" / "3715_Riverside"


@pytest.mark.parametrize("case_id", ["", "Projects", "Projects/9999", "../store/Projects"])
def test_find_unknown(small, case_id):
    assert fails("case_unknown", cases.find, small.open(), case_id) == {"case": case_id}


def test_find_without_a_page(small):
    (small.memory / "Projects" / "fileserver").mkdir()
    values = fails("case_unknown", cases.find, small.open(), "Projects/fileserver")
    assert values == {"case": "Projects/fileserver"}


def test_find_without_the_original(small):
    small.case("Projects/3820_Harbour", "3820", "Harbour", r"P:\Projects\3820_Harbour")
    values = fails("folder_missing", cases.find, small.open(), "Projects/3820_Harbour")
    assert values == {"folder": str(small.store / "Projects" / "3820_Harbour")}


def test_find_without_the_folder_directory(small):
    home = small.open()
    os.replace(small.memory / "_Folder_Directory.txt", small.memory / "moved.txt")
    values = fails("folder_missing", cases.find, home, "Projects/3715_Riverside")
    assert values == {"folder": str(small.memory / "_Folder_Directory.txt")}


@pytest.mark.parametrize(
    ("kind", "scan_path", "relative"),
    [
        ("Projects", r"P:\Projects\3800_X", "3800_X"),
        ("Old", r"P:\Projects_old\3800_X", "3800_X"),
        ("Nested", r"P:\Projects\Nested\3800_X", "3800_X"),
        ("Net", r"\\fileserver\share\2026\3800_X", "2026/3800_X"),
        ("Projects", r"p:\PROJECTS\2026\3800_X", "2026/3800_X"),
        ("Drive", r"S:\3800_X", "3800_X"),
        ("Linux", "/srv/files/3800_X", "3800_X"),
        ("Projects", r"P:\Projects\3800 Anna's Place", "3800 Anna's Place"),
    ],
)
def test_the_volume_of_a_case(office, kind, scan_path, relative):
    office.volume("Projects", r"P:\Projects")
    office.volume("Old", r"P:\Projects_old")
    office.volume("Nested", r"P:\Projects\Nested")
    office.volume("Net", r"\\fileserver\share")
    office.volume("Drive", "S:\\")
    office.volume("Linux", "/srv/files")
    office.case("Cases/3800", "3800", "X", scan_path)
    folder = office.original(kind, relative)
    case = cases.find(office.open(), "Cases/3800")
    assert (case.type, case.folder) == (kind, folder)


@pytest.mark.parametrize("scan_path", [r"X:\3800", r"P:\Projects", r"P:\Projects\..\3800", ""])
def test_a_path_on_no_volume(office, scan_path):
    office.volume("Projects", r"P:\Projects")
    office.case("Projects/3800", "3800", "X", scan_path)
    values = fails("folder_missing", cases.find, office.open(), "Projects/3800")
    assert values == {"folder": scan_path or "Projects/3800"}


def test_header_values(office):
    office.volume("Projects", r"P:\Projects")
    office.case("Projects/Yard", None, 'The "Yard" \\ Müller: 2', r"P:\Projects\Yard")
    office.case("Projects/Pier", None, None, r"P:\Projects\Pier")
    office.original("Projects", "Yard")
    office.original("Projects", "Pier")
    home = office.open()
    yard = cases.find(home, "Projects/Yard")
    assert (yard.number, yard.name) == ("", 'The "Yard" \\ Müller: 2')
    assert cases.find(home, "Projects/Pier").name == "Pier"


def test_header_as_an_editor_saves_it(small):
    page = small.memory / "Projects" / "3715_Riverside" / "_Project.md"
    lines = ["---", "num: '3715'", "name: Riverside", r"folder_path: 'P:\Projects\3715_Riverside'"]
    page.write_bytes(b"\xef\xbb\xbf" + "\r\n".join([*lines, "---", "num: 1"]).encode())
    case = cases.find(small.open(), "Projects/3715_Riverside")
    assert (case.number, case.name) == ("3715", "Riverside")


# --- named_in -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("3715", ["3715"]),
        ("Plans for 3715.", ["3715"]),
        ("3715_Riverside.pdf", ["3715"]),
        ("3715-Riverside", ["3715"]),
        ("Projects/3715_Riverside", ["3715"]),
        ("3715-2", ["3715-2"]),
        ("3715 and 3715-2", ["3715-2", "3715"]),
        ("3719/3715", ["3715", "3719"]),
        ("13715", []),
        ("37150", []),
        ("A3715", []),
        ("3715b", []),
        ("3715-9", []),
        ("3715.50 EUR", []),
        ("Riverside", []),
        ("", []),
    ],
)
def test_named_in(small, text, numbers):
    assert [case.number for case in cases.named_in(small.open(), text)] == numbers


def test_named_in_with_letters_in_the_number(office):
    office.volume("Projects", r"P:\Projects")
    for number in ("P-2026-014", "3715", "3715-A"):
        office.case(f"Projects/{number} X", number, "X", rf"P:\Projects\{number} X")
        office.original("Projects", f"{number} X")
    home = office.open()

    def named(text: str) -> list[str]:
        return [case.number for case in cases.named_in(home, text)]

    assert named("Re: p-2026-014, plans") == ["P-2026-014"]
    assert named("in 2026") == []
    assert named("3715-A") == ["3715-A"]


@pytest.fixture
def prefixed(office) -> cases.Company:
    """A type whose number gets a prefix that is not in the folder name."""
    office.volume("Projects", r"P:\Projects")
    office.volume("Offers", r"O:\Offers")
    office.case("Projects/3715_Riverside", "3715", "Riverside", r"P:\Projects\3715_Riverside")
    office.case("Offers/3715_Hall", "AN-3715", "Hall", r"O:\Offers\3715_Hall")
    office.case("Offers/3716-A Mill", "AN-3716-A", "Mill", r"O:\Offers\3716-A Mill")
    office.case("Offers/3717-2._Part_Quay", "AN-3717", "Quay", r"O:\Offers\3717-2._Part_Quay")
    return office.open()


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("3715: plans", ["Hall", "Riverside"]),
        ("AN-3715: plans", ["Hall"]),
        ("an-3715 and 3715", ["Hall", "Riverside"]),
        ("3716-A", ["Mill"]),
        ("3716", []),
        ("AN-3717", ["Quay"]),
        ("3717", ["Quay"]),
        ("3717-2", ["Quay"]),
        ("3717-3", []),
    ],
)
def test_named_in_by_the_number_in_the_folder_name(prefixed, text, names):
    assert [case.name for case in cases.named_in(prefixed, text)] == names


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("3716: plan", ["Hilltop", "Hilltop Annex"]),
        ("3716-2: plan", ["Hilltop Annex"]),
        ("3716-3: plan", []),
        ("3718", ["Quay"]),
        ("26-3718", ["Quay"]),
        ("26", []),
        ("3720", ["Mill"]),
        ("3720b", ["Mill"]),
        ("014", []),
        ("2026", []),
        ("14.03.2026", []),
        ("2026-014", ["Yearly"]),
    ],
)
def test_named_in_with_more_than_the_number_in_the_folder_name(office, text, names):
    office.volume("Projects", r"P:\Projects")
    for folder, num, name in [
        ("2026-014_Yearly", "2026-014", "Yearly"),
        ("26-3718_Quay", "3718", "Quay"),
        ("3716_Hilltop", "3716", "Hilltop"),
        ("3716-2._Part_Hilltop", "3716", "Hilltop Annex"),
        ("3720b_Mill", "3720", "Mill"),
    ]:
        office.case(f"Projects/{folder}", num, name, rf"P:\Projects\{folder}")
    found = [case.name for case in cases.named_in(office.open(), text)]
    assert sorted(found) == names


def test_named_in_does_not_guess_the_number_of_an_unreadable_page(small):
    page = small.case("Projects/2026-014_Bad", "2026-014", "Bad", "") / "_Project.md"
    page.write_bytes(b"")
    home = small.open()
    assert cases.named_in(home, "in 2026") == []
    assert [case.id for case in cases.named_in(home, "2026-014")] == ["Projects/2026-014_Bad"]


def test_named_in_names_a_case_whose_original_is_missing(small):
    small.volume("Old", r"O:\Old")
    small.case("Old/3715_Mill", "3715", "Mill", r"O:\Old\3715_Mill")
    home = small.open()
    mill, riverside = cases.named_in(home, "3715")
    assert (mill.name, riverside.name) == ("Mill", "Riverside")
    assert (mill.type, mill.folder) == ("Old", small.store / "Old" / "3715_Mill")
    values = fails("folder_missing", cases.find, home, mill.id)
    assert values == {"folder": str(mill.folder)}


def test_named_in_names_a_case_on_no_volume(small):
    small.case("Projects/3715_Far", "3715", "Far", r"X:\3715_Far")
    home = small.open()
    far, riverside = cases.named_in(home, "3715")
    assert (far.name, far.type, riverside.name) == ("Far", "", "Riverside")
    assert not far.folder.exists()
    fails("not_in_case", cases.inside, far, ".")
    fails("folder_missing", cases.find, home, far.id)


@pytest.mark.parametrize("content", [b"---\nnum: \xff\n---\n", b"", b"---\nnum: 1\n"])
def test_named_in_names_a_case_with_an_unreadable_page(small, content):
    page = small.case("Projects/3715_Bad", "3715", "Bad", "") / "_Project.md"
    page.write_bytes(content)
    home = small.open()
    assert [case.id for case in cases.named_in(home, "3715")] == [
        "Projects/3715_Bad",
        "Projects/3715_Riverside",
    ]
    assert cases.named_in(home, "A3715") == []
    fails("case_unknown", cases.find, home, "Projects/3715_Bad")


def test_named_in_leaves_out_folders_without_a_case(small):
    (small.memory / "Projects" / "3715_Empty").mkdir()
    assert [case.name for case in cases.named_in(small.open(), "3715")] == ["Riverside"]


def test_named_in_reads_only_the_pages_it_needs(small, monkeypatch):
    home = small.open()
    read = []
    header = cases._header
    monkeypatch.setattr(cases, "_header", lambda home, id_: read.append(id_) or header(home, id_))
    cases.named_in(home, "3719 in 2026")
    assert read == ["Projects/3719_Hilltop"]


# --- match ----------------------------------------------------------------------------------


@pytest.fixture
def twins(office) -> Office:
    """`3715_Riverside` and `3715_Riverside_Annex`, plus one name in two years."""
    office.volume("Projects", r"P:\Projects")
    for folder, original in [
        ("3715_Riverside", "3715_Riverside"),
        ("3715_Riverside_Annex", "3715_Riverside_Annex"),
        ("3800_Quay", "2025/3800_Quay"),
        ("3800_Quay (2026)", "2026/3800_Quay"),
    ]:
        scan_path = "P:\\Projects\\" + original.replace("/", "\\")
        office.case(f"Projects/{folder}", folder[:4], "X", scan_path)
        office.original("Projects", original)
    return office


@pytest.mark.parametrize(
    ("text", "folder"),
    [
        ("Projects/3715_Riverside", "3715_Riverside"),
        ("Projects\\3715_Riverside\\", "3715_Riverside"),
        ("./Projects/3715_Riverside", "3715_Riverside"),
        (r"P:\Projects\3715_Riverside\_Project.md", "3715_Riverside"),
        ("P:\\…\\3715_Riverside\\_Project.md", "3715_Riverside"),
        ("3715 Riverside", "3715_Riverside"),
        ("3715_riverside", "3715_Riverside"),
        ("3715_Riverside_Annex", "3715_Riverside_Annex"),
        ("Projects/3715_Riverside_Annex/_Project.md", "3715_Riverside_Annex"),
        ("Projects/3800_Quay", "3800_Quay"),
        ("Projects/3800_Quay/_Project.md", "3800_Quay"),
        ("3800_Quay (2026)", "3800_Quay (2026)"),
        ("3800_Quay", None),
        (r"P:\Projects\2026\3800_Quay", None),
        ("3715_Riverside, 3715_Riverside_Annex", None),
        ("3715_River", None),
        ("Projects", None),
        ("", None),
    ],
)
def test_match(twins, text, folder):
    case = cases.match(twins.open(), text)
    assert (case and case.id) == (folder and f"Projects/{folder}")


def test_match_with_the_full_path_in_the_memory(twins):
    path = twins.memory / "Projects" / "3800_Quay" / "_Project.md"
    assert cases.match(twins.open(), str(path)).id == "Projects/3800_Quay"


def test_match_one_name_in_two_groups(twins):
    twins.case("Service/3715_Riverside", "3715", "X", r"P:\Projects\3715_Riverside")
    home = twins.open()
    assert cases.match(home, "3715_Riverside") is None
    assert cases.match(home, "Service/3715_Riverside").id == "Service/3715_Riverside"


def test_match_in_a_group_without_this_case(twins):
    twins.case("Service/3900_Mill", "3900", "Mill", r"P:\Projects\3900_Mill")
    home = twins.open()
    assert cases.match(home, "Service/3715_Riverside") is None
    assert cases.match(home, "./Service/3715_Riverside/_Project.md") is None


def test_match_one_name_in_two_groups_one_without_access(twins, monkeypatch):
    twins.case("Service/3715_Riverside", "3715", "X", r"P:\Projects\3715_Riverside")
    home = twins.open()
    stat = os.stat

    def denied(path, *args, **options):
        if "Service" in str(path):
            raise PermissionError(13, "denied")
        return stat(path, *args, **options)

    monkeypatch.setattr(os, "stat", denied)
    monkeypatch.setattr(os.path, "isfile", lambda path: "Service" not in str(path))
    assert cases.match(home, "3715_Riverside") is None


def test_match_does_not_confuse_a_free_folder_with_a_case(small):
    (small.memory / "Archive" / "3715_Riverside").mkdir(parents=True)
    home = small.open()
    assert cases.match(home, "Archive/3715_Riverside") is None
    assert cases.match(home, "Projects/3715_Riverside").id == "Projects/3715_Riverside"


def test_match_ignores_folders_without_a_case(twins):
    (twins.memory / "Projects" / "fileserver").mkdir()
    case = cases.match(twins.open(), r"\\fileserver\projects\3715_Riverside")
    assert case.id == "Projects/3715_Riverside"


# --- page -----------------------------------------------------------------------------------


def test_page(small):
    home = small.open()
    case = cases.find(home, "Projects/3715_Riverside")
    assert "# 3715 — Riverside" in cases.page(home, case)
    file = small.memory / case.id / "_Project.md"
    file.write_text("ü" * 5000, encoding="utf-8-sig")
    assert cases.page(home, case) == "ü" * 3000
    file.write_bytes(b"\xff")
    assert fails("case_unknown", cases.page, home, case) == {"case": case.id}


# --- subfolders -----------------------------------------------------------------------------


def test_subfolders(riverside):
    (riverside.folder / "mails" / "2026" / "may" / "too deep").mkdir(parents=True)
    link(riverside.folder / "elsewhere", riverside.folder.parent / "secret")
    assert cases.subfolders(riverside) == [".", "mails", "mails/2026", "mails/2026/may", "plans"]


def test_subfolders_prefers_the_upper_levels(riverside):
    for number in range(20):
        for below in range(20):
            (riverside.folder / f"{number:02}" / f"{below:02}").mkdir(parents=True)
    found = cases.subfolders(riverside)
    assert len(found) == 300
    assert found[:3] == [".", "00", "00/00"]
    assert {f"{number:02}" for number in range(20)} < set(found)


def test_subfolders_of_a_missing_folder(riverside, tmp_path):
    case = cases.Case("x/y", "", "y", "x", tmp_path / "gone")
    assert cases.subfolders(case) == ["."]


# --- inside ---------------------------------------------------------------------------------


@pytest.mark.parametrize("relative", [".", "plans", "plans/", "plans/a.pdf"])
def test_inside(riverside, relative):
    assert cases.inside(riverside, relative) == Path(os.path.realpath(riverside.folder / relative))


@pytest.mark.parametrize(
    "relative",
    ["", " ", "..", "../secret", "plans/../../secret", "missing", "/", "//server/x", "a\0b"]
    + (["\\", "C:", "C:plans", "C:\\", "NUL", "plans\\NUL", "CON", "plans/a.pdf::$DATA"] * WINDOWS),
)
def test_not_inside(riverside, relative):
    assert fails("not_in_case", cases.inside, riverside, relative) == {"path": relative}


def test_an_absolute_path_is_not_inside(riverside):
    fails("not_in_case", cases.inside, riverside, str(riverside.folder / "plans"))


def test_a_link_out_of_the_case_is_not_inside(riverside):
    link(riverside.folder / "elsewhere", riverside.folder.parent / "secret")
    fails("not_in_case", cases.inside, riverside, "elsewhere")


def test_a_case_behind_a_link(riverside, tmp_path):
    link(tmp_path / "linked", riverside.folder)
    case = cases.Case("x/y", "", "y", "x", tmp_path / "linked")
    assert cases.inside(case, "plans") == Path(os.path.realpath(riverside.folder / "plans"))
    assert cases.inside(case, ".") == Path(os.path.realpath(riverside.folder))
    assert cases.subfolders(case) == [".", "plans"]
