"""Tests for `flows.permissions` with `tasks.permissions_check`: the permissions check end to end
on real folders and configs. The rights come from a stand-in, those of the system are checked by
`test_access_rights.py`, the pure rules by `test_area_overlap.py`."""

import errno
import importlib
import json
import logging
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

from vbkb import cli, domain
from vbkb.base import access_rights, catalog, clock, processes
from vbkb.base.access_rights import Reader, Rights
from vbkb.flows import permissions
from vbkb.render import permissions_text, wording
from vbkb.render.wording import de, en, en_gb, es
from vbkb.rules import area_overlap
from vbkb.storage import file_store, permissions_folder
from vbkb.tasks import permissions_check

FINISHED = permissions.Outcome.FINISHED
IMPOSSIBLE = permissions.Outcome.IMPOSSIBLE
NOT_DUE = permissions.Outcome.NOT_DUE
VIOLATION = permissions_text.Verdict.VIOLATION
NOTHING = permissions_text.Verdict.NOTHING
NOT_CHECKABLE = permissions_text.Verdict.NOT_CHECKABLE
NOT_READ = permissions_text.Verdict.NOT_READ
CHANGED = permissions_text.Verdict.CHANGED
ALL = "S-1-5-32-545"
OWNER = "S-1-3-4"
CREATOR_GROUP = "S-1-3-1"
BOOKS = "S-1-5-21-1-2-3-1102"
BACKUP = "S-1-5-21-1-2-3-1009"
STAFF = "S-1-5-21-1-2-3-1101"
HR = "S-1-5-21-1-2-3-1103"


def rights(*readers: str, denied: tuple[str, ...] = ()) -> Rights:
    return Rights(tuple(Reader(r, r) for r in readers), tuple(Reader(d, d) for d in denied))


class World:
    """Areas under one folder. `rights`: by folder; what is not named has those of the folder
    above, at the top nobody else. `inside`: the same for what lies in a folder, if it differs."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.rights: dict[Path, Rights | None] = {}
        self.inside: dict[Path, Rights | None] = {}

    def of(self, folder: Path, *, inside: bool = False) -> Rights | None:
        if inside and Path(folder) in self.inside:
            return self.inside[Path(folder)]
        for one in (Path(folder), *Path(folder).parents):
            if one in self.rights:
                return self.rights[one]
        return rights()

    def folder(self, *names: str) -> Path:
        folder = self.root.joinpath(*names)
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def area(self, name: str, *volumes: Path, exclude=(), create=True, **more) -> Path:
        places = {n: self.root / name / n for n in ("memory", "work_dir", "log_folder")}
        if create:
            for place in places.values():
                place.mkdir(parents=True, exist_ok=True)
        machine = {
            **{n: str(p) for n, p in places.items()},
            "volumes": [{"type": "Allgemein", "path": str(v)} for v in volumes],
            **more.pop("machine", {}),
        }
        source = {"type": "Allgemein", "only_text": True, "exclude": list(exclude)}
        values = {
            "language": "de",
            "machine": machine,
            "storage": {"sources": [source]},
            "ai": {"connector": ""},
            **more,
        }
        file = self.folder(name) / "config.json"
        file.write_text(json.dumps(values), encoding="utf-8")
        return file


@pytest.fixture
def world(tmp_path, monkeypatch):
    found = World(tmp_path)
    monkeypatch.setattr(access_rights, "rights", found.of)
    monkeypatch.setattr(access_rights, "closed_above", lambda folder: None)
    monkeypatch.setattr(access_rights, "own_user_hidden", lambda rights_: False)
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 5, 10, 5, 30))
    yield found
    catalog.use("en")


def results(*configs: Path, question: int, verdict=VIOLATION) -> list[tuple[int, Path, str]]:
    result = permissions.running(configs, ai_load=cli.ai_connector)
    assert result.outcome is FINISHED, result.notice
    return [
        (e.area, e.path, e.reason)
        for e in result.report.entries
        if e.question == question and e.verdict is verdict
    ]


def files_below(root: Path) -> set[Path]:
    return set(root.rglob("*"))


def junction(link: Path, target: Path) -> None:
    if sys.platform != "win32":
        pytest.skip("Junctions gibt es nur unter Windows")
    importlib.import_module("_winapi").CreateJunction(str(target), str(link))


# --- The whole check ----------------------------------------------------------------------------


def test_general_reads_the_books_too_and_only_the_report_is_new(world):
    """The case of the trial with the AI: the general area reads the folder of the books."""
    server = world.folder("server")
    books = world.folder("server", "Books")
    world.folder("server", "Books", "2026")
    general = world.area("general", server)
    protected = world.area("books", books)
    before = files_below(world.root)

    result = permissions.running([general, protected])

    assert result.outcome is FINISHED
    assert result.notice.splitlines()[0] == "Verstöße: 1."
    (entry,) = [e for e in result.report.entries if e.verdict is VIOLATION]
    assert (entry.area, entry.path) == (0, server)
    assert str(books) in entry.reason and str(protected) in entry.reason
    folder = world.root / "general" / "log_folder" / "permissions"
    report = folder / "Permissions_2026-05-10.md"
    assert files_below(world.root) - before == {folder, report}
    assert str(report) in result.notice
    text = report.read_text(encoding="utf-8")
    assert text.startswith("Verstöße: 1.") and str(books) in text


def test_second_report_of_the_day_and_all_older_ones_stay(world):
    volume = world.folder("server", "a").parent
    config = world.area("one", volume)
    folder = world.folder("one", "log_folder", "permissions")
    for day in range(1, 32):
        (folder / f"Permissions_2026-03-{day:02}.md").write_text("x", encoding="utf-8")
    (folder / "Notes.md").write_text("x", encoding="utf-8")
    before = {file.name for file in folder.iterdir()}
    permissions.running([config])
    permissions.running([config])

    names = {file.name for file in folder.iterdir()}
    assert names - before == {"Permissions_2026-05-10.md", "Permissions_2026-05-10_2.md"}
    assert before <= names


def test_unreadable_config_stops_everything_and_is_named(world):
    volume = world.folder("server", "a").parent
    good, bad = world.area("one", volume), world.area("two", volume)
    bad.write_text("{", encoding="utf-8")
    before = files_below(world.root)

    result = permissions.running([good, bad])

    assert result.outcome is IMPOSSIBLE and str(bad) in result.notice
    assert files_below(world.root) == before


def test_empty_place_in_the_config_is_impossible(world):
    config = world.area("one", world.folder("server"), machine={"memory": ""})
    result = permissions.running([config])
    assert result.outcome is IMPOSSIBLE and "machine.memory" in result.notice


def test_the_same_config_twice_is_one_area(world):
    config = world.area("one", world.folder("server", "a").parent)
    result = permissions.running([config, config])
    assert len(result.report.areas) == 1 and result.report.violations == 0


@pytest.mark.parametrize("where", ["missing", "memory"])
def test_no_place_for_the_report(world, where):
    volume = world.folder("server", "a").parent
    log_folder = {
        "missing": world.root / "gone",
        "memory": world.folder("one", "memory", "log"),
    }[where]
    config = world.area(
        "one",
        volume,
        machine={"log_folder": str(log_folder)},
        permissions={"check_enabled": True},
    )
    before = files_below(world.root)

    by_hand = permissions.running([config])
    by_task = permissions.running([config], when_due=True)

    assert by_hand.outcome is FINISHED and "Kein Bericht gespeichert" in by_hand.notice
    assert by_task.outcome is IMPOSSIBLE
    assert files_below(world.root) == before


def test_log_folder_in_a_volume_holds_the_report_unless_another_area_reads_it(world):
    """An area leaves its own folders out when reading in, but does not know those of another."""
    volume = world.folder("server", "a").parent
    log_folder = world.folder("server", "log")
    one = world.area("one", volume, machine={"log_folder": str(log_folder)})
    other = world.area("two", volume)

    both = permissions.running([one, other])
    assert "Kein Bericht gespeichert" in both.notice and files_below(log_folder) == set()

    alone = permissions.running([one])
    assert "Kein Bericht gespeichert" not in alone.notice
    assert (log_folder / "permissions" / "Permissions_2026-05-10.md").is_file()


def test_no_report_where_a_junction_reads_it_in(world):
    server = world.folder("server", "a").parent
    config = world.area("one", server)
    junction(server / "a" / "link", world.root / "one")
    before = files_below(world.root / "one")
    result = permissions.running([config])
    assert result.report.violations and "Kein Bericht gespeichert" in result.notice
    assert files_below(world.root / "one") == before


def closed_to_the_scan_user(monkeypatch, *folders: Path) -> None:
    """As the system answers without permission: neither state nor content."""
    real_state, real_scan = os.stat, os.scandir

    def check(path):
        text = os.path.normcase(str(path)).removeprefix("\\\\?\\")
        if any(text == os.path.normcase(folder) for folder in folders):
            raise PermissionError(13, "refused", str(path))

    def state(path, *rest, **more):
        if isinstance(path, (str, os.PathLike)):
            check(path)
        return real_state(path, *rest, **more)

    def scan(path="."):
        check(path)
        return real_scan(path)

    monkeypatch.setattr(os, "stat", state)
    monkeypatch.setattr(os, "scandir", scan)


@pytest.mark.parametrize("when_due", [False, True])
def test_junction_the_scan_user_cannot_open_does_not_prevent_the_report(
    world, monkeypatch, when_due
):
    server = world.folder("server", "a").parent
    target = world.folder("else", "closed", "x").parent
    link = server / "a" / "link"
    junction(link, target)
    config = world.area("one", server, permissions={"check_enabled": True})
    closed_to_the_scan_user(monkeypatch, link, target)

    result = permissions.running([config], when_due=when_due)

    assert result.outcome is FINISHED
    (file,) = (world.root / "one" / "log_folder" / "permissions").iterdir()
    assert "Ob der Log-Ordner" in file.read_text(encoding="utf-8")
    of_the_link = [e for e in result.report.entries if e.question == 2 and str(link) in e.reason]
    assert [e.verdict for e in of_the_link] == [NOT_CHECKABLE]
    assert "darf den Ordner nicht öffnen" in of_the_link[0].reason


def test_link_the_system_cannot_resolve_does_not_stop_the_check(world, monkeypatch):
    server = world.folder("server", "a").parent
    link = server / "a" / "link"
    junction(link, world.folder("else", "x"))
    config = world.area("one", server)
    real = os.path.realpath

    def resolve(path, **more):
        if Path(path).is_relative_to(link):
            raise OSError(22, "cannot be resolved")
        return real(path, **more)

    monkeypatch.setattr(os.path, "realpath", resolve)
    assert link in [path for _, path, _ in results(config, question=3, verdict=NOT_CHECKABLE)]


# --- Question 1 ---------------------------------------------------------------------------------


def test_places_the_scan_user_does_not_reach(world, monkeypatch):
    empty = world.folder("empty")
    config = world.area("one", empty, world.root / "gone", machine={"work_dir": str(empty / "w")})
    monkeypatch.setattr(access_rights, "may_write", lambda f: False if f.name == "memory" else None)

    open_ = results(config, question=1, verdict=NOT_CHECKABLE)
    refused = results(config, question=1)

    assert [path.name for _, path, _ in open_] == ["empty", "gone", "w", "log_folder"]
    assert "eingebunden?" in open_[0][2] and "legt ihn an" in open_[2][2]
    assert [path.name for _, path, _ in refused] == ["memory"]
    assert not (empty / "w").exists()


def test_volume_the_scan_user_may_not_open_is_a_violation(world, monkeypatch):
    volume = world.folder("server", "a").parent
    config = world.area("one", volume)
    real = file_store.names

    def names(path, **more):
        if Path(path) == volume:
            raise file_store.domain.Environment("x") from PermissionError(13, "x")
        return real(path, **more)

    monkeypatch.setattr(file_store, "names", names)
    assert [path for _, path, _ in results(config, question=1)] == [volume]
    assert results(config, question=3, verdict=NOTHING)[-1][1] != volume


def test_empty_volume_leaves_question_3_open(world):
    empty = world.folder("empty")
    config = world.area("one", empty)
    assert empty in [path for _, path, _ in results(config, question=3, verdict=NOT_CHECKABLE)]


# --- Question 2 ---------------------------------------------------------------------------------


def test_excluded_folder_of_the_other_area_is_fine(world):
    server, books = world.folder("server"), world.folder("server", "Books", "x").parent
    one = world.area("one", server, exclude=["Books"])
    assert results(one, world.area("two", books), question=2) == []


def test_same_volume_twice_is_a_violation_on_both_sides(world):
    server = world.folder("server", "a").parent
    one = world.area("one", server, exclude=["**"])
    found = results(one, world.area("two", server), question=2)
    assert [(area, path) for area, path, _ in found] == [(0, server), (1, server)]


def test_volume_leaves_its_own_places_out_and_lies_in_a_work_folder(world):
    config = world.area("one", world.root / "one", world.folder("one", "work_dir", "v", "x").parent)
    found = results(config, question=2)
    assert [reason for _, path, reason in found if path == world.root / "one"] == []
    (inside,) = [reason for _, path, reason in found if path.name == "v"]
    assert inside.startswith("Liegt in: Arbeitsordner")


def test_shared_places(world):
    volume = world.folder("server", "a").parent
    one = world.area("one", volume)
    nested = world.folder("one", "memory", "two")
    two = world.area(
        "two",
        world.folder("other", "a").parent,
        machine={"memory": str(nested), "log_folder": str(world.root / "one" / "log_folder")},
    )
    found = results(one, two, question=2)
    assert [(area, path.name) for area, path, _ in found] == [
        (0, "memory"),
        (0, "log_folder"),
        (1, "two"),
        (1, "log_folder"),
    ]


def test_other_volume_out_of_reach_is_not_nothing_found(world):
    one = world.area("one", world.folder("server", "a").parent)
    two = world.area("two", world.root / "gone")
    open_ = results(one, two, question=2, verdict=NOT_CHECKABLE)
    assert [(area, path.name) for area, path, _ in open_] == [(0, "server"), (1, "gone")]


def test_volume_under_another_name(world):
    books = world.folder("server", "Books", "x").parent
    text = str(books)
    share = Path(f"\\\\localhost\\{text[0]}${text[2:]}")
    if sys.platform != "win32" or not share.is_dir():
        pytest.skip("Diese Schreibweise kennt der Rechner nicht")
    one, two = world.area("one", world.root / "server"), world.area("two", share)
    assert [area for area, _, _ in results(one, two, question=2)] == [0]


def test_junction_leads_into_the_other_area(world):
    books = world.folder("else", "Books", "x").parent
    server = world.folder("server", "a").parent
    junction(server / "a" / "link", books)
    one, two = world.area("one", server), world.area("two", books)

    ((area, path, reason),) = results(one, two, question=2)
    assert (area, path) == (0, server) and "Verknüpfung" in reason
    assert results(world.area("one", server, exclude=["**/link"]), two, question=2) == []
    below = results(world.area("one", server), two, question=3, verdict=NOT_CHECKABLE)
    assert server / "a" / "link" in [path for _, path, _ in below]


def test_volume_type_without_a_data_source(world):
    server = world.folder("server", "a").parent
    config = world.area("one", machine={"volumes": [{"type": "Other", "path": str(server)}]})
    assert [path for _, path, _ in results(config, question=2, verdict=NOT_CHECKABLE)] == [server]


@pytest.mark.parametrize("blocked", [True, False])
def test_uploads_into_an_excluded_folder_of_the_other_area(world, blocked):
    server, books = world.folder("server"), world.folder("server", "Books", "x").parent
    one = world.area(
        "one",
        server,
        exclude=["Books"],
        features={"addons": ["questions", "telegram", "mobile_upload"]},
        mobile_upload={"blocked_folders": blocked},
    )
    found = results(one, world.area("two", books), question=2)
    assert [(area, path) for area, path, _ in found] == ([(0, server)] if blocked else [])
    assert all("Von unterwegs" in reason for _, _, reason in found)


# --- Question 3 ---------------------------------------------------------------------------------


@pytest.fixture
def one(world) -> Path:
    """An area whose memory and volume all may open."""
    server = world.folder("server")
    for name in ("A/Buchhaltung/2026", "B/Buchhaltung", "B/Plans", "C"):
        world.folder("server", *name.split("/"))
    world.rights[server] = rights(ALL)
    world.rights[world.root / "one" / "memory"] = rights(ALL)
    return world.area("one", server)


def test_subfolders_fewer_may_open_are_reported_once(world, one):
    for name in "AB":
        world.rights[world.root / "server" / name / "Buchhaltung"] = rights(BOOKS)

    result = permissions.running([one])

    found = [e.path for e in result.report.entries if e.verdict is VIOLATION]
    assert found == [world.root / "server" / name / "Buchhaltung" for name in "AB"]
    assert "Buchhaltung: in 2 Ordnern" in result.notice
    assert result.notice.count("Wege für Unterordner") == 1
    assert result.report.timings[0].folders == 8


def test_violation_above_does_not_hide_the_folders_below(world, one):
    """An account of its own at the memory: the volume is reported for it, the books for all."""
    server = world.root / "server"
    world.rights[world.root / "one" / "memory"] = rights(ALL, BACKUP)
    world.rights[server] = rights(BOOKS, ALL, denied=(BACKUP,))
    world.rights[server / "A" / "Buchhaltung"] = rights(BOOKS)

    at_volume, at_books = results(one, question=3)

    assert at_volume[1] == server and BACKUP in at_volume[2] and ALL not in at_volume[2]
    assert at_books[1] == server / "A" / "Buchhaltung"
    assert ALL in at_books[2] and BACKUP in at_books[2]


@pytest.mark.parametrize("no_memory", [False, True])
def test_folder_below_is_named_although_nobody_is_new(world, no_memory):
    """The group at the memory is not entered at the volume, so it is reported there already."""
    domain_users = "S-1-5-21-1-2-3-513"
    server = world.folder("server")
    books = world.folder("server", "A", "Books", "2026").parent
    config = world.area("one", server, create=not no_memory)
    world.rights[world.root / "one" / "memory"] = rights(STAFF)
    world.rights[server] = rights(domain_users, BOOKS, BACKUP)
    verdict = CHANGED if no_memory else VIOLATION

    without = results(config, question=3, verdict=verdict)
    world.rights[books] = rights(BOOKS, BACKUP)
    world.rights[books / "2026"] = rights(BACKUP)
    found = results(config, question=3, verdict=verdict)

    assert [path for _, path, _ in without] == ([] if no_memory else [server])
    assert found[: len(without)] == without
    at_books, at_year = found[len(without) :]
    assert at_books[1] == books and (BOOKS if no_memory else STAFF) in at_books[2]
    assert at_year[1] == books / "2026" and (BACKUP if no_memory else STAFF) in at_year[2]


def test_folder_below_that_lets_in_all_of_the_memory_is_not_named(world, one):
    """Other rights than the one above, but all who get into the memory may open it."""
    server = world.root / "server"
    world.rights[world.root / "one" / "memory"] = rights(BOOKS)
    world.rights[server] = rights(BACKUP)
    world.rights[server / "A"] = rights(BOOKS)
    assert [path for _, path, _ in results(one, question=3)] == [server]


@pytest.mark.parametrize("at_volume", [(), (BACKUP,)])
def test_first_run_below_a_volume_hardly_anyone_may_open(world, at_volume):
    """The volume only for the administrators, the projects in it for all, the books for a few."""
    server = world.folder("server")
    books = world.folder("server", "Projects", "Books", "2026").parent
    world.rights[server] = rights(*at_volume)
    world.rights[books.parent] = rights(ALL, *at_volume)
    world.rights[books] = rights(BOOKS, *at_volume)
    at_projects, at_books = results(
        world.area("one", server, create=False), question=3, verdict=CHANGED
    )
    assert at_projects[1] == books.parent and ALL in at_projects[2]
    assert at_books[1] == books and BOOKS in at_books[2] and ALL not in at_books[2]


@pytest.mark.parametrize("memory", [True, False])
@pytest.mark.parametrize(
    ("few", "personnel", "named"),
    [
        ((), None, False),  # inherited
        ((), (), False),  # not inherited, but the same rights
        ((), (HR,), True),
        ((BACKUP,), None, False),
        ((BACKUP,), (), True),
        ((BACKUP,), (HR,), True),
        ((BACKUP,), (HR, BACKUP), True),
    ],
)
def test_locked_folder_beside_an_open_one_in_a_closed_volume(world, few, personnel, named, memory):
    """The projects are open to all, the volume itself is not. What is not named has the rights of
    the volume, and the line of the volume says so."""
    server = world.folder("server")
    books = [world.folder("server", "Projects", name, "Buchhaltung") for name in ("P1", "P2")]
    for folder in books:
        world.folder("server", "Projects", folder.parent.name, "Plans")
        world.rights[folder] = rights(BOOKS, *few)
    world.rights[world.root / "one" / "memory"] = rights(STAFF)
    world.rights[server] = rights(*few)
    world.rights[server / "Projects"] = rights(STAFF, *few)
    world.folder("server", "Personnel")
    if personnel is not None:
        world.rights[server / "Personnel"] = rights(*personnel)
    config = world.area("one", server, create=memory)

    entries = [e for e in permissions.running([config]).report.entries if e.question == 3]

    below = {e.path: e for e in entries if e.below}
    expected = [server / "Personnel"] if named else []
    expected += [*([] if memory else [server / "Projects"]), *books]
    assert list(below) == expected
    assert {e.verdict for e in below.values()} == {VIOLATION if memory else CHANGED}
    (at_volume,) = [e for e in entries if e.path == server]
    assert at_volume.verdict is (VIOLATION if memory else NOT_CHECKABLE)
    assert "darunter mit denselben Rechten" in at_volume.reason
    if not memory:
        assert all(one in at_volume.reason for one in few)


def test_company_in_order_has_no_line_for_a_subfolder(world):
    """Rights of their own, but all who get into the memory may open the folders."""
    server = world.folder("server")
    world.folder("server", "Projects", "P1", "Plans")
    world.folder("server", "Buchhaltung", "2026")
    world.rights[server] = world.rights[world.root / "one" / "memory"] = rights(STAFF)
    world.rights[server / "Projects"] = rights(STAFF, BACKUP)
    world.rights[server / "Projects" / "P1"] = rights(ALL)
    world.rights[server / "Buchhaltung"] = rights(BOOKS)
    result = permissions.running([world.area("one", server, exclude=["Buchhaltung"])])
    assert [e for e in result.report.entries if e.below] == []
    assert result.report.violations == 0
    assert "Rechten" not in result.notice and "ändern" not in result.notice


@pytest.mark.parametrize("memory", [True, False])
def test_same_readers_but_another_refusal(world, memory):
    server = world.folder("server", "A", "B").parent.parent
    config = world.area("one", server, create=memory)
    world.rights[world.root / "one" / "memory"] = world.rights[server] = rights(ALL)
    world.rights[server / "A"] = rights(ALL, denied=(HR,))
    ((_, path, reason),) = results(config, question=3, verdict=VIOLATION if memory else CHANGED)
    assert path == server / "A" and "ausgesperrt" in reason and HR in reason


@pytest.mark.parametrize("memory", [True, False])
def test_folder_below_one_with_an_entry_for_the_owner_is_named(world, memory):
    """Whoever owns the folder above is not known; that hides nothing below it."""
    server = world.folder("server")
    world.folder("server", "A", "Books", "2026")
    config = world.area("one", server, create=memory)
    world.rights[world.root / "one" / "memory"] = rights(ALL)
    world.rights[server] = rights(ALL, BOOKS)
    world.rights[server / "A"] = rights(OWNER)
    world.rights[server / "A" / "Books"] = rights(BOOKS)
    found = results(config, question=3, verdict=VIOLATION if memory else CHANGED)
    assert [path.name for _, path, _ in found] == ["A", "Books"]


def test_let_in_again_and_shut_out_again_is_new(world, one):
    folder = world.root / "server" / "A"
    world.rights[folder] = world.rights[folder / "Buchhaltung" / "2026"] = rights(BOOKS)
    world.rights[folder / "Buchhaltung"] = rights(ALL)
    found = [path for _, path, _ in results(one, question=3)]
    assert found == [folder, folder / "Buchhaltung" / "2026"]


def test_first_run_without_a_memory_shows_where_the_rights_change(world):
    """300 projects open to all, each with its locked books: few lines, and no violation."""
    server = world.folder("server")
    world.rights[server] = rights(BACKUP)
    world.rights[server / "Projects"] = rights(ALL)
    books = [world.folder("server", "Projects", f"P{n:03}", "Buchhaltung") for n in range(300)]
    for folder in books:
        world.rights[folder] = rights(BOOKS)
    world.folder("one", "log_folder")
    result = permissions.running([world.area("one", server, create=False)])

    found = [e.path for e in result.report.entries if e.verdict is CHANGED]
    assert found == [server / "Projects", *books]
    lines = result.notice.splitlines()
    assert lines[0] == "Verstöße: 0. Stellen, an denen sich die Rechte ändern: 301."
    start = lines.index("#### Hier ändern sich die Rechte")
    assert "in ein Gedächtnis sollen" in lines[start + 2] and "noch einmal" in lines[start + 2]
    (line,) = [one for one in lines[start:] if "Buchhaltung: in 300 Ordnern" in one]
    assert BOOKS in line and ALL not in line
    assert "Wege für Unterordner" not in result.notice
    of_question_3 = [e for e in result.report.entries if e.question == 3 and e.path == server]
    assert [e.verdict for e in of_question_3] == [NOT_CHECKABLE]
    assert "noch einmal" in of_question_3[0].reason
    assert len(lines) < 40
    report = next((world.root / "one" / "log_folder" / "permissions").iterdir(), None)
    assert report is not None and report.read_text(encoding="utf-8").count("P299") == 1


def test_overview_comes_together_by_name_and_readers(world):
    server = world.folder("server")
    world.rights[server] = rights(ALL)
    for name, who in (("A", (BOOKS,)), ("B", (HR,)), ("C", (HR, BOOKS)), ("D", (BOOKS, HR))):
        world.rights[world.folder("server", name, "Buchhaltung")] = rights(*who)
    notice = permissions.running([world.area("one", server, create=False)]).notice
    lines = [line for line in notice.splitlines() if "Buchhaltung: in" in line]
    assert len(lines) == 3
    assert "in 2 Ordnern" in lines[0] and BOOKS in lines[0] and HR in lines[0]


def test_first_run_below_rights_not_readable_the_last_known_ones_count(world):
    server = world.folder("server")
    for name in ("Same", "Books"):
        world.folder("server", "A", name)
    world.rights[server] = world.rights[server / "A" / "Same"] = rights(ALL)
    world.rights[server / "A"] = None
    world.rights[server / "A" / "Books"] = rights(BOOKS)
    config = world.area("one", server, create=False)
    assert [p.name for _, p, _ in results(config, question=3, verdict=CHANGED)] == ["Books"]
    assert server / "A" in [p for _, p, _ in results(config, question=3, verdict=NOT_CHECKABLE)]


def test_first_run_junction_names_who_may_open_its_target(world):
    server = world.folder("server", "a").parent
    world.rights[server] = rights(ALL)
    for name in ("same", "other"):
        junction(server / "a" / name, world.folder("else", name, "x").parent)
    world.rights[server / "a" / "other"] = rights(BOOKS)
    config = world.area("one", server, create=False)
    ((_, path, reason),) = results(config, question=3, verdict=CHANGED)
    assert path.name == "other" and BOOKS in reason and "Verknüpfung" in reason
    open_ = results(config, question=3, verdict=NOT_CHECKABLE)
    assert [p.name for _, p, _ in open_ if p and p.parent.name == "a"] == ["same"]


@pytest.mark.parametrize("side", ["memory", "volume", "volume_without_memory"])
def test_a_side_that_cannot_be_read_is_one_line_per_volume(world, one, monkeypatch, side):
    server = world.root / "server"
    if side == "volume_without_memory":
        one = world.area("two", server, create=False)
    world.rights[world.root / "one" / "memory" if side == "memory" else server] = None
    asked = []
    of = world.of
    monkeypatch.setattr(
        access_rights, "rights", lambda folder, **more: asked.append(folder) or of(folder, **more)
    )
    found = results(one, question=3, verdict=NOT_CHECKABLE)
    ((_, path, reason),) = [one for one in found if one[1] and one[1].is_relative_to(server)]
    assert path == server and "nicht einzeln geprüft" in reason
    assert not [folder for folder in asked if server in Path(folder).parents]


def test_subfolders_not_checkable_come_together_by_their_reason(world, one):
    for number in range(20):
        world.rights[world.folder("server", "C", f"Project {number}")] = None
    notice = permissions.running([one]).notice
    (line,) = [one for one in notice.splitlines() if "20 Ordner" in one and "prüfbar" in one]
    assert line.startswith("- nicht prüfbar: 20 Ordner — ")
    assert len(re.findall(r"^    - .*Project", notice, re.MULTILINE)) == permissions_text.EXAMPLES
    report = next((world.root / "one" / "log_folder" / "permissions").iterdir())
    assert report.read_text(encoding="utf-8").count("Project") == 20


def test_accounts_of_another_kind_are_named_once_and_where_fewer_get_in(world, one):
    """A local group at the memory, accounts of the server at the volume."""
    server = world.root / "server"
    world.rights[world.root / "one" / "memory"] = rights("gid:7")
    world.rights[server] = rights(BACKUP, BOOKS)
    world.rights[server / "A" / "Buchhaltung"] = rights(BOOKS)
    found = [path for _, path, _ in results(one, question=3, verdict=NOT_CHECKABLE)]
    assert found == [server, server / "A" / "Buchhaltung"]


def test_junction_to_a_folder_fewer_may_open(world, one):
    target = world.folder("else", "Buchhaltung", "x").parent
    link = world.root / "server" / "C" / "link"
    junction(link, target)
    world.rights[link] = rights(BOOKS)
    ((_, path, reason),) = results(one, question=3)
    assert path == link and ALL in reason and "Verknüpfung" in reason


def test_rights_passed_on_by_the_memory_count(world, one):
    """Nobody else may list the memory itself, but all may open the folders in it."""
    memory = world.root / "one" / "memory"
    world.rights[memory], world.inside[memory] = rights(), rights(ALL)
    world.rights[world.root / "server" / "A" / "Buchhaltung"] = rights(BOOKS)
    assert [path.name for _, path, _ in results(one, question=3)] == ["Buchhaltung"]


def allow(identity: str, flags: int = 3) -> str:
    return f"ACL:{identity}:0x0/{flags:#x}/0x1200a9"


def deny(identity: str, flags: int = 3) -> str:
    return f"ACL:{identity}:0x1/{flags:#x}/0x1200a9"


def set_entries(world, folder: Path, *entries: str) -> None:
    """The folder has this access list, read as from a share under Linux."""
    text = "\n".join(("DACL:", *entries, "No SACL"))
    world.rights[folder] = access_rights.of_getcifsacl(text)
    world.inside[folder] = access_rights.of_getcifsacl(text, inside=True)


ONLY_HERE, FOLDERS, FILES_AND_FOLDERS = 0, 2, 3
WITHOUT_EFFECT = (
    "aber nicht oder nicht wirksam (die Sperre steht dort hinter einer Erlaubnis oder gilt nur für"
    " den Ordner selbst): " + BOOKS
)
SHUT_OUT = "ausgesperrt, am Gedächtnis " + WITHOUT_EFFECT
TOO_LATE = "hinter einer Erlaubnis für andere"
NAMES = "gilt aber nicht für die Dateien darin"


@pytest.mark.parametrize(
    ("memory", "original", "verdict", "said"),
    [
        # An entry of its own at the memory before the inherited refusal
        ([allow(ALL), deny(BOOKS)], [deny(BOOKS), allow(ALL)], VIOLATION, [SHUT_OUT]),
        ([allow(ALL, ONLY_HERE), deny(BOOKS)], [deny(BOOKS), allow(ALL)], VIOLATION, [SHUT_OUT]),
        ([allow(STAFF), deny(BOOKS)], [deny(BOOKS), allow(ALL)], NOT_CHECKABLE, [TOO_LATE, BOOKS]),
        ([deny(BOOKS), allow(ALL)], [deny(BOOKS), allow(ALL)], NOTHING, []),
        # A refusal at the original that has no effect there
        ([allow(ALL)], [allow(ALL), deny(BOOKS)], NOTHING, []),
        # The group gets in before the refusal of all users, at the original it does not
        (
            [allow(STAFF), deny(ALL)],
            [deny(ALL), allow(STAFF)],
            VIOLATION,
            ["dürfen diesen Ordner aber nicht öffnen: " + STAFF, TOO_LATE],
        ),
        ([allow(STAFF)], [allow(STAFF, ONLY_HERE), deny(ALL)], VIOLATION, [STAFF]),
        # A refusal only for what is below, before the entry that lets them in
        ([allow(ALL)], [deny(BOOKS, 11), allow(ALL), deny(BOOKS)], VIOLATION, [SHUT_OUT]),
        # At both refused at the folder, at the original for its files too
        (
            [deny(BOOKS, ONLY_HERE), allow(ALL)],
            [deny(BOOKS, 1), allow(ALL)],
            VIOLATION,
            [SHUT_OUT],
        ),
        # It keeps them from the files all the same: as before, a violation
        ([allow(ALL)], [allow(ALL, ONLY_HERE), deny(BOOKS)], VIOLATION, [SHUT_OUT]),
        ([allow(ALL)], [allow(ALL, FOLDERS), deny(BOOKS)], VIOLATION, [SHUT_OUT, NAMES]),
        # Refused at the memory folder alone
        ([deny(BOOKS, ONLY_HERE), allow(ALL)], [deny(BOOKS), allow(ALL)], VIOLATION, [SHUT_OUT]),
        # That, and too late besides
        (
            [allow(STAFF), deny(BOOKS, ONLY_HERE)],
            [deny(BOOKS), allow(ALL)],
            VIOLATION,
            [SHUT_OUT],
        ),
        # At the folder in time, for what is in it too late
        (
            [deny(BOOKS, ONLY_HERE), allow(STAFF), deny(BOOKS)],
            [deny(BOOKS), allow(ALL)],
            NOT_CHECKABLE,
            [TOO_LATE],
        ),
        # Nobody gets further than the memory folder
        ([deny(BOOKS, ONLY_HERE), allow(ALL, ONLY_HERE)], [deny(BOOKS), allow(ALL)], NOTHING, []),
        # The original shows only the names
        ([allow(ALL)], [allow(ALL, FOLDERS)], NOT_CHECKABLE, [NAMES, ALL]),
        ([allow(ALL)], [allow(ALL, FOLDERS), allow(ALL, 9)], NOTHING, []),
        ([allow(ALL)], [allow(ALL, ONLY_HERE)], NOTHING, []),
        # Besides, all users may pass through
        ([allow(STAFF)], [allow(ALL, ONLY_HERE), allow(STAFF, FOLDERS)], NOT_CHECKABLE, [NAMES]),
        # That, and a refusal that comes too late at the memory
        (
            [allow(STAFF), deny(BOOKS)],
            [deny(BOOKS), allow(ALL, FOLDERS)],
            NOT_CHECKABLE,
            [NAMES, TOO_LATE],
        ),
        (
            [allow(ALL), deny(BOOKS)],
            [deny(BOOKS), allow(ALL, FOLDERS)],
            VIOLATION,
            [SHUT_OUT, NAMES],
        ),
        # Whoever creates a folder in the memory brings his group along
        ([allow(CREATOR_GROUP)], [allow(BOOKS)], NOT_CHECKABLE, ["ERSTELLERGRUPPE"]),
        ([allow(CREATOR_GROUP)], [allow(ALL)], NOTHING, []),
        ([allow(CREATOR_GROUP, ONLY_HERE)], [allow(BOOKS)], NOTHING, []),
        (
            [allow(CREATOR_GROUP), allow(STAFF)],
            [allow(BOOKS)],
            VIOLATION,
            [STAFF, "ERSTELLERGRUPPE"],
        ),
    ],
)
def test_access_list_of_the_memory_against_the_original(
    world, one, memory, original, verdict, said
):
    server = world.root / "server"
    set_entries(world, world.root / "one" / "memory", *memory)
    set_entries(world, server, *original)
    (entry,) = [
        e for e in permissions.running([one]).report.entries if e.question == 3 and e.path == server
    ]
    assert entry.verdict is verdict, entry.reason
    assert [text for text in said if text not in entry.reason] == []
    for text in (SHUT_OUT, TOO_LATE, NAMES, "ERSTELLERGRUPPE"):
        assert text in said or text not in entry.reason


SAME_LISTS = [
    [allow(ALL), deny(BOOKS)],
    [allow(STAFF), deny(BOOKS)],
    [allow(ALL, ONLY_HERE), deny(BOOKS)],
    [deny(BOOKS, ONLY_HERE), allow(ALL)],
    [allow(STAFF), deny(BOOKS, ONLY_HERE)],
    [allow(STAFF, 10), deny(BOOKS), allow(ALL)],  # before the refusal only below
    [allow(ALL, FOLDERS)],
    [allow(ALL, FOLDERS), deny(BOOKS)],
    [deny(ALL), allow(STAFF)],
    [allow(STAFF), deny(ALL)],
    [deny(ALL, ONLY_HERE), allow(STAFF), deny(BOOKS)],
    [deny(BOOKS, 11), allow(ALL), deny(BOOKS)],
]


@pytest.mark.parametrize("entries", SAME_LISTS)
def test_the_same_access_list_at_memory_and_original_is_nothing(world, one, entries):
    """Also where a refusal is too late or only for the folder itself: it is so at both."""
    server = world.root / "server"
    for folder in (world.root / "one" / "memory", server):
        set_entries(world, folder, *entries)
    found = [e for e in permissions.running([one]).report.entries if e.question == 3]
    assert {e.verdict for e in found if e.path == server} == {NOTHING}


@pytest.mark.parametrize(
    ("entries", "narrower", "said"),
    [
        # A group only for what is below the folder
        ([allow(STAFF), allow(BOOKS, 11)], [allow(STAFF)], BOOKS),
        # Refused at the folder alone, further down at everything
        ([deny(BOOKS, ONLY_HERE), allow(ALL)], [deny(BOOKS), allow(ALL)], SHUT_OUT),
    ],
)
def test_narrower_folder_below_the_same_access_list_is_named(world, one, entries, narrower, said):
    """Its readers look like those of the volume, which is fine only by having the same list."""
    server = world.root / "server"
    personal = world.folder("server", "Personal", "2026").parent
    for folder in (world.root / "one" / "memory", server):
        set_entries(world, folder, *entries)
    set_entries(world, personal, *narrower)
    ((_, path, reason),) = results(one, question=3)
    assert path == personal and said in reason


def test_folders_that_inherit_the_same_access_list_have_no_line(world, one):
    """The system enters the owner for the placeholder, so their list is not quite the same."""
    creator, administrators, inherited = "S-1-3-0", "S-1-5-32-544", 0x10
    server = world.root / "server"
    for folder in (world.root / "one" / "memory", server):
        set_entries(world, folder, allow(STAFF), allow(creator, 11))
    for name in ("A", "B", "C"):
        passed_on = [allow(administrators, inherited), allow(creator, 11 | inherited)]
        set_entries(world, server / name, allow(STAFF, 3 | inherited), *passed_on)
    entries = permissions.running([one]).report.entries
    assert [e.verdict for e in entries if e.path == server and e.question == 3] == [NOTHING]
    assert [e for e in entries if e.below] == []


def test_folder_that_shows_only_names_below_an_open_one_is_named(world, one):
    """The same people as above, only the files are kept from them."""
    folder = world.root / "server" / "A"
    set_entries(world, world.root / "server", allow(ALL))
    set_entries(world, folder, allow(ALL, FOLDERS))
    found = results(one, question=3, verdict=NOT_CHECKABLE)
    ((_, path, reason),) = [entry for entry in found if entry[1] == folder]
    assert path == folder and NAMES in reason
    assert results(one, question=3) == []


@pytest.mark.parametrize("mode", [0o700, 0o750, 0o705])
def test_local_rights_under_linux_as_before(world, one, mode):
    """A local folder passes nothing on; its refusals count all the same."""
    memory, server = world.root / "one" / "memory", world.root / "server"
    world.rights[memory] = world.rights[server] = access_rights.of_mode(mode, 7, 8, own_uid=1000)
    world.inside[memory] = world.inside[server] = Rights((), ())
    assert results(one, question=3) == []
    found = results(one, question=3, verdict=NOT_CHECKABLE)
    assert server not in [path for _, path, _ in found]
    world.rights[memory] = access_rights.of_mode(0o755, 7, 8, own_uid=1000)
    violated = [path for _, path, _ in results(one, question=3)]
    assert violated == [server]


UNKNOWN = "kann der Scan-Benutzer selbst sein"


def test_account_without_a_name_may_be_the_scan_user(world, one):
    """Still a violation, with the entry that ends it if it is him."""
    memory, server = world.root / "one" / "memory", world.root / "server"
    world.rights[server] = rights(BOOKS)
    for who, said in (
        (Reader(BACKUP, BACKUP), True),
        (Reader(BACKUP, "FIRM\\backup"), False),
        (Reader(ALL, ALL), False),
        (Reader("gid:7", "gid:7"), False),
    ):
        world.rights[memory] = Rights((who,), ())
        found = results(one, question=3) + results(one, question=3, verdict=NOT_CHECKABLE)
        (reason,) = [reason for _, path, reason in found if path == server]
        assert (UNKNOWN in reason) is said
    world.rights[memory] = rights(BACKUP, BOOKS)
    world.rights[server] = rights(BOOKS, BACKUP)
    assert results(one, question=3) == []


def test_work_folder_with_creator_group(world, one):
    """In a folder only for the scan user whoever else gets in is one too many."""
    work = world.root / "one" / "work_dir"
    set_entries(world, work, allow(CREATOR_GROUP, ONLY_HERE))
    assert results(one, question=3) == []
    set_entries(world, work, allow(CREATOR_GROUP))
    assert [path for _, path, _ in results(one, question=3)] == [work]


def test_excluded_subfolder_does_not_count(world):
    server = world.folder("server", "Buchhaltung").parent
    world.rights[server] = world.rights[world.root / "one" / "memory"] = rights(ALL)
    world.rights[server / "Buchhaltung"] = rights(BOOKS)
    assert results(world.area("one", server, exclude=["Buchhaltung"]), question=3) == []


def test_folder_the_scan_user_cannot_open_is_named_but_no_violation(world, one, monkeypatch):
    closed = world.root / "server" / "B" / "Plans"
    world.rights[closed] = rights(BOOKS)
    real = file_store.names

    def names(path, **more):
        if Path(path) == closed:
            raise file_store.domain.Environment("x") from PermissionError(13, "x")
        return real(path, **more)

    monkeypatch.setattr(file_store, "names", names)
    assert results(one, question=3) == []
    assert [path for _, path, _ in results(one, question=3, verdict=NOT_READ)] == [closed]


def test_rights_not_readable_are_not_checkable_and_the_search_goes_on(world, one):
    folder = world.root / "server" / "A"
    world.rights[folder] = None
    world.rights[folder / "Buchhaltung"] = rights(BOOKS)
    assert [p for _, p, _ in results(one, question=3)] == [folder / "Buchhaltung"]
    open_ = results(one, question=3, verdict=NOT_CHECKABLE)
    assert [p for _, p, _ in open_] == [folder] and open_[0][2]


def test_memory_rights_not_readable(world, one):
    world.rights[world.root / "one" / "memory"] = None
    open_ = results(one, question=3, verdict=NOT_CHECKABLE)
    assert world.root / "server" in [p for _, p, _ in open_]
    assert results(one, question=3) == []


def test_closed_folder_above_leaves_it_open(world, one, monkeypatch):
    monkeypatch.setattr(access_rights, "closed_above", lambda folder: world.root)
    world.rights[world.root / "server" / "C"] = rights(BOOKS)
    world.rights[world.root / "one" / "work_dir"] = rights(ALL)
    assert results(one, question=3) == []
    open_ = {p.name for _, p, _ in results(one, question=3, verdict=NOT_CHECKABLE)}
    assert {"server", "C", "work_dir"} <= open_


def test_work_and_log_folder_only_for_the_scan_user(world, one, monkeypatch):
    world.rights[world.root / "one" / "work_dir"] = rights(ALL)
    assert [p.name for _, p, _ in results(one, question=3)] == ["work_dir"]
    monkeypatch.setattr(access_rights, "own_user_hidden", lambda rights_: True)
    assert results(one, question=3) == []
    ((_, path, reason),) = results(one, question=3, verdict=NOT_CHECKABLE)
    assert path.name == "work_dir" and ALL in reason


def test_folder_for_old_logs_counts_like_the_log_folder(world, monkeypatch):
    old = world.folder("server", "old")
    server = world.folder("server", "a").parent
    one = world.area("one", server, machine={"log_archive": str(old)})
    two = world.area("two", world.folder("other", "a").parent, machine={"log_archive": str(old)})
    world.rights[old] = rights(ALL)

    of_old = [(area, reason) for area, path, reason in results(one, two, question=2) if path == old]
    assert [area for area, _ in of_old] == [0, 1]
    assert all("Alte Protokolle" in reason for _, reason in of_old)
    assert "Alte Protokolle" in results(one, question=2)[0][2]  # the volume reads it in
    assert [(path, ALL in reason) for _, path, reason in results(one, question=3)] == [(old, True)]
    monkeypatch.setattr(access_rights, "may_write", lambda folder: folder != old)
    assert [path for _, path, _ in results(one, question=1)] == [old]


@pytest.mark.parametrize("when_due", [False, True])
@pytest.mark.parametrize("text", ["old", "~/old", " "])
def test_incomplete_path_for_old_logs_is_one_line_and_stops_nothing(
    world, monkeypatch, text, when_due
):
    """The rest of the program runs with it, so the other areas must not go without a report."""
    volume = world.folder("server", "a").parent
    on = {"permissions": {"check_enabled": True}}
    one = world.area("one", volume, machine={"log_archive": text}, **on)
    two = world.area("two", world.folder("other", "a").parent, **on)
    world.folder("here", "old")
    monkeypatch.chdir(world.root / "here")
    asked = []
    for name in ("rights", "may_write"):
        real = getattr(access_rights, name)
        monkeypatch.setattr(
            access_rights, name, lambda f, real=real, **more: asked.append(f) or real(f, **more)
        )

    result = permissions.running([one, two], when_due=when_due)

    assert result.outcome is FINISHED
    (entry,) = [e for e in result.report.entries if e.label == "Alte Protokolle"]
    assert (entry.area, entry.question, entry.path) == (0, 3, None)
    assert entry.verdict is NOT_CHECKABLE and "machine.log_archive" in entry.reason
    assert not [e for e in result.report.entries if e.path and not e.path.is_absolute()]
    assert asked and all(Path(folder).is_absolute() for folder in asked)
    assert result.report.violations == 0


@pytest.mark.parametrize("name", ["memory", "work_dir", "log_folder"])
def test_incomplete_path_of_a_required_place_is_impossible(world, name):
    volume = world.folder("server", "a").parent
    result = permissions.running([world.area("one", volume, machine={name: "old"})])
    assert result.outcome is IMPOSSIBLE and f"machine.{name}" in result.notice


# --- Question 3: the exchange folder outside the memory -----------------------------------------


@pytest.fixture
def moved(world) -> tuple[Path, Path, Path]:
    """Config, memory and exchange folder of an area whose exchange folder is set."""
    inbox = world.folder("exchange")
    volume = world.folder("server", "a").parent
    config = world.area("one", volume, machine={"exchange": str(inbox)})
    memory = world.root / "one" / "memory"
    world.rights[volume] = world.rights[memory] = world.rights[inbox] = rights(BOOKS)
    return config, memory, inbox


def of_the_inbox(config: Path, inbox: Path) -> tuple[permissions_text.Verdict, str]:
    """The one line of question 3 for the exchange folder."""
    report = permissions.running([config]).report
    ((verdict, reason),) = [
        (e.verdict, e.reason) for e in report.entries if e.question == 3 and e.path == inbox
    ]
    return verdict, reason


def test_exchange_folder_in_the_memory_by_default_has_no_line(world, one):
    report = permissions.running([one]).report
    assert "Briefkasten" not in [entry.label for entry in report.entries]


def test_exchange_folder_more_may_open_than_the_memory(world, moved):
    config, _, inbox = moved
    assert of_the_inbox(config, inbox) == (NOTHING, "")
    world.rights[inbox] = rights(BOOKS, STAFF)
    verdict, reason = of_the_inbox(config, inbox)
    assert verdict is VIOLATION
    assert "in den Briefkasten" in reason and STAFF in reason and BOOKS not in reason


def test_exchange_folder_rights_passed_on_count(world, moved):
    config, _, inbox = moved
    world.inside[inbox] = rights(STAFF)
    verdict, reason = of_the_inbox(config, inbox)
    assert verdict is VIOLATION and STAFF in reason


def test_exchange_folder_without_the_refusal_of_the_memory(world, moved):
    config, memory, inbox = moved
    world.rights[memory] = rights(BOOKS, denied=(HR,))
    verdict, reason = of_the_inbox(config, inbox)
    assert verdict is VIOLATION and HR in reason and "ausgesperrt" in reason


@pytest.mark.parametrize("in_memory", [True, False])
@pytest.mark.parametrize("same", [rights(BOOKS), rights(BOOKS, denied=(ALL,)), rights()])
def test_exchange_folder_with_the_rights_of_the_memory(world, moved, in_memory, same):
    """Also where a refusal hits a reader: by the entries alone he would not get into either."""
    config, memory, inbox = moved
    if in_memory:
        inbox = world.folder("one", "memory", "inbox")
        config = world.area("one", world.root / "server", machine={"exchange": str(inbox)})
    world.rights[memory] = world.rights[inbox] = same
    assert of_the_inbox(config, inbox) == (NOTHING, "")


@pytest.mark.parametrize("readers", [(), (BOOKS,)])
@pytest.mark.parametrize("missing", ["memory", "exchange", "memory_rights", "exchange_rights"])
def test_exchange_folder_not_comparable(world, moved, missing, readers):
    config, memory, inbox = moved
    world.rights[memory] = world.rights[inbox] = rights(*readers)
    if missing == "memory":
        memory.rename(world.root / "gone")
    elif missing == "exchange":
        inbox.rename(world.root / "gone")
    else:
        world.rights[memory if missing == "memory_rights" else inbox] = None
    verdict, reason = of_the_inbox(config, inbox)
    assert verdict is NOT_CHECKABLE and reason
    assert ("Gedächtnis" in reason) is missing.startswith("memory")


def test_exchange_folder_with_accounts_of_another_kind(world, moved):
    config, memory, inbox = moved
    world.rights[memory] = rights("gid:7")
    verdict, reason = of_the_inbox(config, inbox)
    assert verdict is NOT_CHECKABLE
    assert "Am Briefkasten und am Gedächtnis" in reason and BOOKS in reason


@pytest.mark.parametrize(
    ("inbox_list", "memory_list", "verdict", "said"),
    [
        (
            [allow(ALL), deny(BOOKS)],
            [deny(BOOKS), allow(ALL)],
            VIOLATION,
            "Briefkasten " + WITHOUT_EFFECT,
        ),
        ([allow(STAFF), deny(BOOKS)], [deny(BOOKS), allow(ALL)], NOT_CHECKABLE, "Am Briefkasten"),
        ([allow(ALL)], [allow(ALL, FOLDERS)], NOT_CHECKABLE, "In den Briefkasten kommen sie"),
        ([allow(CREATOR_GROUP)], [allow(BOOKS)], NOT_CHECKABLE, "im Briefkasten"),
        ([allow(STAFF), deny(ALL)], [deny(ALL), allow(STAFF)], VIOLATION, STAFF),
        ([allow(STAFF)], [deny(ALL), allow(STAFF, 10), deny(ALL, 10)], VIOLATION, STAFF),
        # Refused first at both, only differently far
        ([deny(ALL), allow(STAFF, FOLDERS)], [deny(ALL, ONLY_HERE), allow(STAFF)], NOTHING, ""),
        ([allow(ALL)], [deny(BOOKS, 11), allow(ALL), deny(BOOKS)], VIOLATION, BOOKS),
        # Refused at the one folder alone, at either side
        (
            [deny(BOOKS, ONLY_HERE), allow(ALL)],
            [deny(BOOKS), allow(ALL)],
            VIOLATION,
            "Briefkasten " + WITHOUT_EFFECT,
        ),
        (
            [allow(ALL)],
            [deny(BOOKS, ONLY_HERE), allow(ALL)],
            VIOLATION,
            "Briefkasten " + WITHOUT_EFFECT,
        ),
    ],
)
def test_access_list_of_the_exchange_folder(world, moved, inbox_list, memory_list, verdict, said):
    config, memory, inbox = moved
    set_entries(world, inbox, *inbox_list)
    set_entries(world, memory, *memory_list)
    found, reason = of_the_inbox(config, inbox)
    assert found is verdict and said in reason
    assert UNKNOWN not in reason


@pytest.mark.parametrize("entries", [*SAME_LISTS, [allow(CREATOR_GROUP), allow(BOOKS)]])
def test_exchange_folder_with_the_access_list_of_the_memory(world, moved, entries):
    config, memory, inbox = moved
    for folder in (memory, inbox):
        set_entries(world, folder, *entries)
    assert of_the_inbox(config, inbox) == (NOTHING, "")


def test_exchange_folder_says_nothing_about_an_unknown_account(world, moved):
    """There it is measured by the memory, and an entry at the memory would be the wrong advice."""
    config, _, inbox = moved
    world.rights[inbox] = rights(BOOKS, BACKUP)
    verdict, reason = of_the_inbox(config, inbox)
    assert verdict is VIOLATION and BACKUP in reason and UNKNOWN not in reason


def test_exchange_folder_with_an_entry_for_the_owner(world, moved):
    """The same entry at both, but each folder has an owner of its own."""
    config, memory, inbox = moved
    world.rights[memory] = world.rights[inbox] = rights(OWNER)
    verdict, reason = of_the_inbox(config, inbox)
    assert verdict is NOT_CHECKABLE and "Eigentümer" in reason


@pytest.mark.parametrize(
    ("closed", "at_inbox", "expected"),
    [
        ("memory", (BOOKS,), NOT_CHECKABLE),  # who really gets into the memory is not known
        ("memory", (STAFF,), VIOLATION),  # they do not get in either way
        ("memory", (), NOTHING),
        ("exchange", (BOOKS,), NOTHING),  # only fewer than entered can get there
        ("exchange", (STAFF,), NOT_CHECKABLE),
        ("both", (BOOKS,), NOTHING),  # the same folder stops the same people
        ("both", (STAFF,), NOT_CHECKABLE),
    ],
)
def test_exchange_folder_and_a_closed_folder_above(
    world, moved, monkeypatch, closed, at_inbox, expected
):
    config, memory, inbox = moved
    world.rights[inbox] = rights(*at_inbox)
    above = {
        "memory": {memory: memory.parent},
        "exchange": {inbox: world.root},
        "both": {memory: world.root, inbox: world.root},
    }[closed]
    monkeypatch.setattr(access_rights, "closed_above", above.get)
    verdict, reason = of_the_inbox(config, inbox)
    assert verdict is expected
    if verdict is NOT_CHECKABLE:
        assert str(above[memory if closed == "memory" else inbox]) in reason


def test_closed_folder_above_the_exchange_folder_names_those_it_is_about(world, moved, monkeypatch):
    config, memory, inbox = moved
    monkeypatch.setattr(access_rights, "closed_above", {inbox: world.root}.get)
    world.rights[memory] = rights(BOOKS, denied=(HR,))
    verdict, reason = of_the_inbox(config, inbox)
    assert verdict is NOT_CHECKABLE and str(world.root) in reason
    assert HR in reason and BOOKS not in reason


def test_two_areas_with_the_same_exchange_folder(world, moved):
    one, _, inbox = moved
    volume = world.folder("other", "a").parent
    two = world.area("two", volume, machine={"exchange": str(inbox)})
    found = results(one, two, question=2)
    assert [(area, path) for area, path, _ in found] == [(0, inbox), (1, inbox)]
    beside = world.area("two", volume, machine={"exchange": str(world.folder("exchange2"))})
    assert results(one, beside, question=2) == []


def test_session_folder_of_the_ai(world):
    sessions = world.folder("claude", "projects")
    world.rights[sessions] = rights(ALL)
    volume = world.folder("server", "a").parent
    config = world.area(
        "one", volume, ai={"connector": "claude"}, ai_claude={"folder": str(sessions.parent)}
    )
    assert [p for _, p, _ in results(config, question=3)] == [sessions]


def test_connector_that_does_not_name_its_folder(world):
    volume = world.folder("server", "a").parent
    config = world.area("one", volume, ai={"connector": "opencode"})
    ((_, path, reason),) = results(config, question=3, verdict=NOT_CHECKABLE)
    assert path is None and "opencode" in reason


# --- By the interval ----------------------------------------------------------------------------


def by_interval(*configs: Path) -> permissions.Result:
    return permissions.running(configs, when_due=True)


def test_switched_off_everywhere(world):
    volume = world.folder("server", "a").parent
    before = {world.area("one", volume), *files_below(world.root)}
    assert by_interval(world.root / "one" / "config.json").outcome is NOT_DUE
    assert files_below(world.root) == before


def test_one_area_is_enough_and_the_smallest_interval_of_those_switched_on_counts(world):
    volumes = [world.folder(n, "a").parent for n in ("s1", "s2", "s3")]
    first = world.area("one", volumes[0], permissions={"check_every_days": 1})
    on = [
        world.area(name, volume, permissions={"check_enabled": True, "check_every_days": days})
        for name, volume, days in (("two", volumes[1], 9), ("three", volumes[2], 5))
    ]
    # The newest report of any area counts, not only of the first one.
    folder = world.folder("three", "log_folder", "permissions")
    (folder / "Permissions_2026-05-06.md").write_text("x", encoding="utf-8")
    assert by_interval(first, *on).outcome is NOT_DUE

    (folder / "Permissions_2026-05-06.md").rename(folder / "Permissions_2026-05-05.md")
    (folder / "Permissions_2027-01-01.md").write_text("x", encoding="utf-8")  # wrong clock
    assert by_interval(first, *on).outcome is FINISHED
    assert by_interval(first, *on).outcome is NOT_DUE


def test_by_interval_one_line_without_names(world, one, caplog):
    world.rights[world.root / "server" / "B" / "Plans"] = rights(BOOKS)
    world.area("one", world.root / "server", permissions={"check_enabled": True})
    with caplog.at_level(logging.DEBUG):
        result = by_interval(one)
    assert result.outcome is FINISHED
    assert result.notice.startswith("Verstöße: 1. Nicht prüfbar: 0. Vollständiger Bericht: ")
    assert len(result.notice.splitlines()) == 1
    for name in ("Plans", "server", BOOKS):
        assert name not in result.notice.replace(str(world.root), "") + caplog.text


def test_by_interval_the_moved_places_are_not_named_either(world, moved, caplog):
    _, _, inbox = moved
    old = world.folder("old")
    world.rights[inbox] = world.rights[old] = rights(STAFF)
    config = world.area(
        "one",
        world.root / "server",
        machine={"exchange": str(inbox), "log_archive": str(old)},
        permissions={"check_enabled": True},
    )
    with caplog.at_level(logging.DEBUG):
        result = by_interval(config)
    assert result.notice.startswith("Verstöße: 2. Nicht prüfbar: 0. Vollständiger Bericht: ")
    assert len(result.notice.splitlines()) == 1
    for name in (str(inbox), str(old), STAFF):
        assert name not in result.notice + caplog.text


@pytest.mark.parametrize("language", ["de", "en", "en_gb", "es"])
def test_by_interval_the_line_counts_what_could_not_be_checked(world, one, language):
    world.rights[world.root / "server"] = None
    world.area("one", world.root / "server", permissions={"check_enabled": True}, language=language)
    result = by_interval(one)
    open_ = result.report.not_checkable
    assert open_ and wording.text("permissions.report.not_checkable", count=open_) in result.notice
    assert len(result.notice.splitlines()) == 1


@pytest.mark.parametrize("when", ["before", "meanwhile"])
def test_by_interval_a_memory_out_of_reach_leaves_no_report(world, monkeypatch, when):
    """Otherwise question 3 would rest for the whole interval. That of any area counts; by hand
    the overview without a memory stays."""
    volumes = [world.folder(name, "Personnel").parent for name in ("s1", "s2")]
    first = world.area("one", volumes[0], permissions={"check_enabled": True})
    second = world.area("two", volumes[1])
    memory = world.root / "two" / "memory"
    real = permissions_check.check

    def check(areas):
        found = real(areas)
        memory.rename(world.root / "away")
        return found

    with monkeypatch.context() as patched:
        if when == "before":
            memory.rename(world.root / "away")
        else:
            patched.setattr(permissions_check, "check", check)
        result = by_interval(first, second)
    assert result.outcome is IMPOSSIBLE and "Gedächtnis" in result.notice
    assert len(result.notice.splitlines()) == 1
    assert "Personnel" not in result.notice and str(world.root) not in result.notice
    assert not list(world.root.rglob("Permissions_*.md"))
    assert permissions.running([first, second]).outcome is FINISHED


@pytest.mark.parametrize("when", ["before", "meanwhile"])
def test_by_interval_a_volume_out_of_reach_leaves_no_report(world, monkeypatch, when):
    volume = world.folder("server", "a").parent
    config = world.area("one", volume, permissions={"check_enabled": True})
    if when == "before":
        (volume / "a").rmdir()
    else:
        real = permissions_check.check

        def check(areas):
            found = real(areas)
            (volume / "a").rmdir()
            return found

        monkeypatch.setattr(permissions_check, "check", check)
    result = by_interval(config)
    assert result.outcome is IMPOSSIBLE and str(volume) not in result.notice
    assert not list((world.root / "one" / "log_folder").rglob("*.md"))


def test_by_interval_an_error_quotes_nothing(world, monkeypatch, caplog):
    volume = world.folder("server", "a").parent
    config = world.area("one", volume, permissions={"check_enabled": True})

    def fails(areas):
        raise ValueError("Geheim")

    monkeypatch.setattr(permissions_check, "check", fails)
    result = by_interval(config)
    assert result.outcome is IMPOSSIBLE
    assert "Geheim" not in result.notice + caplog.text


def test_by_interval_the_computer_stays_awake(world, monkeypatch):
    volume = world.folder("server", "a").parent
    config = world.area("one", volume, permissions={"check_enabled": True})
    seen = []
    real = permissions_check.check
    monkeypatch.setattr(
        permissions_check,
        "check",
        lambda areas: (seen.append(processes._awake_depth), real(areas))[1],
    )
    by_interval(config)
    permissions.running([config])
    assert seen == [1, 0]


def test_device_not_ready_is_out_of_reach_and_not_refused(tmp_path, monkeypatch):
    """Windows raises `PermissionError` for both; only 5 is "access denied"."""

    def state(code):
        error = PermissionError(errno.EACCES, "failed")
        error.winerror = code

        def names(folder):
            raise domain.Environment("x") from error

        monkeypatch.setattr(file_store, "names", names)
        return permissions_check.state(tmp_path)[0]

    assert state(5) is permissions_check.State.REFUSED
    assert state(21) is permissions_check.State.ERROR


def test_newest_report(tmp_path):
    assert permissions_folder.newest(tmp_path, date(2026, 5, 10)) is None
    (tmp_path / "permissions").mkdir()
    for name in ("Permissions_2026-05-01.md", "Permissions_2026-05-02_3.md", "Permissions_x.md"):
        (tmp_path / "permissions" / name).write_text("x", encoding="utf-8")
    (tmp_path / "permissions" / "Permissions_2026-02-31.md").write_text("x", encoding="utf-8")
    assert permissions_folder.newest(tmp_path, date(2026, 5, 10)) == date(2026, 5, 2)


# --- Wording and command ------------------------------------------------------------------------


@pytest.mark.parametrize("language", [de, en, en_gb, es])
def test_nothing_is_called_safe(language):
    """The check only says what it found; "nothing found" is not "all is well"."""
    word = re.compile(
        r"\b(un)?sicher|in ordnung|geschützt|\b(un)?safe|\bsecur|\bok\b|in order\b|all right"
        r"|protected|\bsegur|en orden|correct|protegid|\bbien\b",
        re.IGNORECASE,
    )
    texts = {k: v for k, v in language.TEXTS.items() if k.startswith(("permissions.", "cli.permi"))}
    assert len(texts) > 60
    assert [key for key, text in texts.items() if word.search(text)] == []


@pytest.mark.parametrize("language", [de, en, en_gb, es])
@pytest.mark.parametrize("doubt", list(area_overlap.Doubt))
def test_every_doubt_has_its_sentence_for_both_comparisons(language, doubt):
    keys = [f"permissions.reason.doubt.{doubt.value}"]
    if doubt is not area_overlap.Doubt.OWNER:  # names neither of the two folders
        keys.append(f"permissions.reason.exchange.doubt.{doubt.value}")
    assert [key for key in keys if key not in language.TEXTS] == []


@pytest.mark.parametrize("language", [de, en, en_gb, es])
@pytest.mark.parametrize("place", ["exchange", "log_archive"])
def test_a_place_that_can_be_moved_is_called_as_in_the_administration(language, place):
    texts = language.TEXTS
    assert texts[f"permissions.label.{place}"] == texts[f"admin.label.machine.{place}"]


def test_command(world, capsys):
    server, books = world.folder("server"), world.folder("server", "Books", "x").parent
    one, two = world.area("one", server), world.area("two", books)
    arguments = ["permissions", "--config", str(one), "--config", str(two)]

    assert cli.main(arguments) == 0  # also with violations
    assert capsys.readouterr().out.startswith("Verstöße: 1.")
    assert cli.main([*arguments, "--when-due"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1
    assert cli.main(["permissions", "--config", str(world.root / "gone.json")]) == 1
    assert cli.main(["permissions", "--report", "x"]) == 2
