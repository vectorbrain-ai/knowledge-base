"""Tests for `storage.own_folders`: the memory lies in the share that is read in, and the program
never reads itself in. Whole sweeps on real folders; the single places that ask for the locks of a
volume follow after them.
"""

import importlib
import json
import os
import shutil
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.addons.questions import send
from vbkb.base import access_rights, clock
from vbkb.config import locations, module_directory, settings
from vbkb.flows import permissions, reconcile, run, structure_check
from vbkb.render import permissions_text
from vbkb.storage import file_store, manifest, own_folders, web_folder
from vbkb.tasks import case_read, clean_up, folder_directory, overall_check

NAME = "Gedaechtnis_hier"
CASES = {
    "type": "Projekt",
    "number_pattern": test_locations.NUMBER_PATTERN,
    "name_underscores": True,
    "collection_folder": [{"pattern": "^Archiv$", "depth": 1}],
}
TEXTS = {"type": "Allgemein", "only_text": True}
# Where the memory lies, from the volume.
PLACES = {
    "at the top": NAME,
    "in a collection folder": f"Archiv/{NAME}",
    "in a case": f"1000_Halle/{NAME}",
    "deep in a case": f"1000_Halle/Intern/{NAME}",
}


class World:
    """One volume with two cases (or free folders) and the memory in it."""

    def __init__(self, root: Path, source: dict, place: str, **machine: str) -> None:
        self.kind = source["type"]
        self.location = test_locations.fresh_locations(
            root,
            config={
                "storage": {"sources": [source]},
                "features": {"folder_directory": {"enabled": True}},
                "ai": {"connector": ""},
            },
            example=False,
        )
        self.volume = root / "share"
        self.file("1000_Halle/Brief.txt")
        self.file("Archiv/1001_Turm/Plan.txt")
        self.memory = self.volume.joinpath(*place.split("/"))
        self.memory.mkdir(parents=True)
        none = {name: "" for name in ("tesseract", "pdftotext", "soffice", "tar")}
        volumes = [{"type": self.kind, "path": str(self.volume)}]
        values = {"memory": str(self.memory), "volumes": volumes, **none, **machine}
        self.location.config_change({"machine": values})

    def file(self, rel_path: str, text: str = "Inhalt\n") -> Path:
        file = self.volume.joinpath(*rel_path.split("/"))
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        return file

    @property
    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.location.config))

    def sweep(self) -> run.Iteration:
        result = run.sweep(self.location.config)
        assert result.outcome is run.Outcome.FINISHED, result.notice
        return result

    def read_files(self) -> set[str]:
        """Every file in the stock, from the volume."""
        work_dir = self.location.work_dir
        found = set()
        for dossier_id, entry in manifest.stock(work_dir).items():
            folder = entry.header.folder_path.relative_to(self.volume).as_posix()
            found |= {f"{folder}/{f.rel_path}" for f in manifest.read(work_dir, dossier_id).files}
        return found

    def about_itself(self) -> list[str]:
        """What stands in the memory about the memory: names and texts with its name. The page of
        the settings names it rightly."""
        found = []
        for file in self.memory.rglob("*"):
            if file.name == web_folder.CUSTOMIZATION:
                continue
            rel_path = file.relative_to(self.memory).as_posix()
            if NAME in rel_path or (file.is_file() and NAME.encode() in file.read_bytes()):
                found.append(rel_path)
        return found

    def texts(self) -> dict[str, bytes]:
        """Every file in the memory."""
        files = (file for file in self.memory.rglob("*") if file.is_file())
        return {f.relative_to(self.memory).as_posix(): f.read_bytes() for f in files}

    def own(self) -> list[str]:
        return [lock["rel_path"] for lock in own_folders.own(self.round, self.kind, self.volume)]


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(datetime(2030, 6, 1, 3, 0, 0))
    posed.insert(monkeypatch, clock)
    return posed


READ = {"1000_Halle/Brief.txt", "Archiv/1001_Turm/Plan.txt"}


# --- Whole sweeps -------------------------------------------------------------------------------


@pytest.mark.parametrize("place", PLACES.values(), ids=PLACES)
@pytest.mark.parametrize("source", [CASES, TEXTS], ids=["cases", "only text"])
def test_memory_in_the_volume_is_never_read_in(tmp_path, fake_clock, source, place):
    world = World(tmp_path, source, place)
    assert world.sweep().was_read
    assert world.read_files() == READ

    fake_clock.before_places(timedelta(days=1))
    assert not world.sweep().was_read

    assert world.read_files() == READ
    assert world.about_itself() == []


@pytest.mark.parametrize("place", PLACES.values(), ids=PLACES)
@pytest.mark.parametrize("source", [CASES, TEXTS], ids=["cases", "only text"])
def test_memory_that_read_itself_in_is_cleaned_and_loses_nothing_else(
    tmp_path, fake_clock, monkeypatch, source, place
):
    """As before this rule: two nights read the memory in, the third cleans it up."""
    source = {**source, "without_number": "as_case"} if source is CASES else source
    world = World(tmp_path, source, place)
    world.sweep()
    world.memory.joinpath("Notiz.md").write_text("von Hand\n", encoding="utf-8")
    rightly = world.texts()
    fake_clock.before_places(timedelta(days=1))
    with monkeypatch.context() as before:
        before.setattr(own_folders, "own", lambda *_, **__: [])
        for text in ("Inhalt neu\n", "Inhalt noch neuer\n"):  # another size: the time may be equal
            world.file("1000_Halle/Brief.txt", text)
            world.sweep()
            fake_clock.before_places(timedelta(days=1))
    assert any(NAME in file for file in world.read_files())
    grown = world.texts()

    world.sweep()

    assert world.read_files() == READ
    left = world.texts()
    assert set(grown) - set(left), "the texts about the memory are gone"
    assert set(rightly) <= set(left), "and nothing else"
    sheets = [name for name in rightly if name.endswith((".md", ".html")) and "Web" not in name]
    assert [name for name in sheets if not left[name]] == []
    texts = [file for file in world.memory.rglob("*") if file.is_file()]
    assert any(b"Inhalt noch neuer" in file.read_bytes() for file in texts)
    fake_clock.before_places(timedelta(days=1))
    assert not world.sweep().was_read
    assert set(rightly) <= set(world.texts())
    assert NAME not in _reconcile_report(world)


def test_free_folders_beside_cases_do_not_hold_the_memory(tmp_path, fake_clock):
    """The folders without a number of a volume with cases are read by the source of the others."""
    world = World(tmp_path, CASES, NAME)
    world.file("Vorlagen/Muster.txt")
    sources = [{**CASES, "without_number": "general"}, TEXTS]
    world.location.config_change({"storage": {"sources": sources}})
    world.sweep()
    fake_clock.before_places(timedelta(days=1))
    assert not world.sweep().was_read
    assert world.read_files() == {*READ, "Vorlagen/Muster.txt"}


def test_inbox_and_work_folders_in_the_volume_are_not_read_in(tmp_path, fake_clock):
    share = tmp_path / "share"
    folders = {n: str(share / n) for n in ("exchange", "work_dir", "log_folder")}
    for folder in folders.values():
        Path(folder).mkdir(parents=True)
    world = World(tmp_path, TEXTS, NAME, **folders)
    world.location.work_dir = share / "work_dir"
    world.file("exchange/Anfrage.txt")
    world.sweep()
    assert world.read_files() == READ
    assert world.own() == [NAME, "work_dir", "log_folder", "exchange"]


def _link(link: Path, target: Path) -> None:
    """A link to a folder: a junction on Windows (needs no rights), otherwise a symlink."""
    if sys.platform == "win32":
        importlib.import_module("_winapi").CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize("which", ["memory", "work_dir", "log_folder"])
@pytest.mark.parametrize("ending", ["", "/../{name}"], ids=["same", "over dots"])
def test_inbox_in_an_own_folder_does_not_take_it_away(tmp_path, fake_clock, which, ending):
    """An own folder counts by its role, also if the inbox is entered as the same folder."""
    world = World(tmp_path, TEXTS, NAME)
    folder = world.memory if which == "memory" else world.volume / which
    folder.mkdir(exist_ok=True)
    exchange = f"{folder}{ending.format(name=folder.name)}"
    world.location.config_change({"machine": {which: str(folder), "exchange": exchange}})
    if which == "work_dir":
        world.location.work_dir = folder
    for _ in range(3):
        world.sweep()
        fake_clock.before_places(timedelta(days=1))
    assert world.read_files() == READ
    assert world.own() == list(dict.fromkeys([NAME, folder.name]))


def test_inbox_beside_the_memory_over_dots_is_not_read_in(tmp_path, fake_clock):
    world = World(tmp_path, TEXTS, NAME)
    world.file("Austausch/Anfrage.txt")
    inside = f"{world.memory}/Web/../_Requests"
    for exchange, own in ((f"{world.memory}/../Austausch", [NAME, "Austausch"]), (inside, [NAME])):
        world.location.config_change({"machine": {"exchange": exchange}})
        assert world.own() == own
        located = own_folders.own_by_path(_location(world), world.kind, world.volume)
        assert [lock["rel_path"] for lock in located] == own
        if own != [NAME]:
            world.sweep()
            assert world.read_files() == READ


def test_work_folder_that_is_also_the_inbox_stays_a_work_folder(tmp_path):
    """Only the inbox stops nothing if it is gone."""
    gone = str(tmp_path / "gone" / "work")
    world = World(tmp_path, TEXTS, NAME, log_folder=gone, exchange=gone)
    with pytest.raises(domain.Environment):
        world.own()


# --- The same folder over a mount of its own (Linux) --------------------------------------------

only_linux = pytest.mark.skipif(sys.platform == "win32", reason="Einhängetabelle nur unter Linux")


class Mounted(World):
    """The memory under a mount of its own beside the volume. Nobody can mount without being root:
    the table is posed, and `show` puts what the memory holds to its place in the volume."""

    def __init__(self, root: Path, source: dict, monkeypatch, *table: str) -> None:
        root = Path(os.path.realpath(root))
        super().__init__(root, source, NAME)
        self.place = self.memory
        self.memory = root / "own"
        self.memory.mkdir()
        self.location.config_change({"machine": {"memory": str(self.memory)}})
        lines = ["259:2 / / ext4 /dev/sda1", *table]
        fields = (line.split(" ") for line in lines)
        text = "".join(f"1 1 {d} {r} {p} rw - {k} {s} rw\n" for d, r, p, k, s in fields)
        text = text.format(volume=self.volume, own=self.memory, name=NAME)
        self.tables = 0

        def mounts() -> str:
            self.tables += 1
            return text

        monkeypatch.setattr(access_rights, "mounts", mounts)

    def show(self) -> None:
        shutil.copytree(self.memory, self.place, dirs_exist_ok=True)


TABLES = {
    "only the memory": [
        "0:63 / {volume} cifs //srv/Files",
        "0:64 /{name} {own} cifs //srv/Files/{name}",
    ],
    "the share twice": [
        "0:63 /Area {volume} cifs //srv/Files",
        "0:64 /Area/{name} {own} cifs //srv/Files",
    ],
    "bind mount": ["259:2 {volume}/{name} {own} ext4 /dev/sda1"],
    "nfs": ["0:63 / {volume} nfs4 srv:/f", "0:63 / {own} nfs4 srv:/f/{name}"],
}


@only_linux
@pytest.mark.parametrize("table", TABLES.values(), ids=TABLES)
@pytest.mark.parametrize(
    "source", [{**CASES, "without_number": "as_case"}, TEXTS], ids=["cases", "only text"]
)
def test_memory_over_its_own_mount_is_never_read_in(
    tmp_path, fake_clock, monkeypatch, source, table
):
    world = Mounted(tmp_path, source, monkeypatch, *table)
    for night in range(4):
        world.show()
        assert bool(world.sweep().was_read) is (night == 0)
        fake_clock.before_places(timedelta(days=1))
        assert world.read_files() == READ
    assert send.blocked(world.round, world.place / "Seite.md")


@only_linux
def test_memory_on_another_share_locks_nothing(tmp_path, fake_clock, monkeypatch):
    table = ["0:63 / {volume} cifs //srv/Files", "0:64 /{name} {own} cifs //srv/Other/{name}"]
    world = Mounted(tmp_path, TEXTS, monkeypatch, *table)
    world.file(f"{NAME}/Echt.txt")
    world.sweep()
    assert world.own() == []
    assert world.read_files() == {*READ, f"{NAME}/Echt.txt"}


@only_linux
def test_the_mount_table_is_asked_once_per_round(tmp_path, monkeypatch):
    world = Mounted(tmp_path, TEXTS, monkeypatch, *TABLES["only the memory"])
    round_ = world.round
    own_folders.own(round_, world.kind, world.volume)
    asked = world.tables
    assert asked
    for _ in range(50):
        assert own_folders.own(round_, world.kind, world.volume)
    assert world.tables == asked


@only_linux
def test_permissions_check_sees_the_memory_of_another_area_over_its_own_mount(
    tmp_path, monkeypatch
):
    other = Mounted(tmp_path / "two", TEXTS, monkeypatch, *TABLES["only the memory"])
    (tmp_path / "one").mkdir()
    one = World(tmp_path / "one", TEXTS, NAME)
    volumes = [{"type": "Allgemein", "path": str(other.volume)}]
    one.location.config_change({"machine": {"volumes": volumes}})
    found = _violations(one.location.config, other.location.config)
    assert [reason for reason in found if str(other.memory) in reason]


# --- The same folder under another name ---------------------------------------------------------


@pytest.mark.skipif(sys.platform != "win32", reason="Schreibweisen von Windows")
@pytest.mark.parametrize("spelling", ["share", "long", "case", "drive"])
def test_memory_under_another_name(tmp_path, fake_clock, spelling):
    world = World(tmp_path, TEXTS, NAME)
    text = str(world.memory)
    other = {
        "share": f"\\\\localhost\\{text[0]}${text[2:]}",
        "long": f"\\\\?\\{text}",
        "case": text.upper(),
        "drive": text[0].lower() + text[1:],
    }[spelling]
    if not Path(other).is_dir():
        pytest.skip(f"Diese Schreibweise kennt der Rechner nicht: {spelling}")
    world.location.config_change({"machine": {"memory": other}})
    world.sweep()
    assert world.read_files() == READ


def test_memory_over_a_link(tmp_path, fake_clock):
    world = World(tmp_path, TEXTS, NAME)
    link = tmp_path / "link"
    _link(link, world.volume)
    world.location.config_change({"machine": {"memory": str(link / NAME)}})
    world.sweep()
    assert world.read_files() == READ


@pytest.mark.skipif(sys.platform != "win32", reason="Reading in follows only junctions")
def test_junction_to_the_memory_is_left_to_the_permissions_check(tmp_path):
    """Own folders are locked by the path alone: an identifier may also be that of a real folder,
    on another file system or in an old dossier key."""
    world = World(tmp_path, TEXTS, f"Archiv/{NAME}")
    link = world.volume / "1000_Halle" / "Verweis"
    assert _violations(world.location.config) == []
    _link(link, world.memory)
    assert _violations(world.location.config)


def test_own_locks_carry_no_identifier(tmp_path):
    world = World(tmp_path, TEXTS, NAME)
    locks = own_folders.own(world.round, world.kind, world.volume)
    assert locks and {lock["identifier"] for lock in locks} == {""}


def test_same_path_on_another_volume_of_the_type_stays(tmp_path, fake_clock):
    """Only the volume the memory lies on leaves it out."""
    world = World(tmp_path, TEXTS, NAME)
    other = tmp_path / "other"
    (other / NAME).mkdir(parents=True)
    (other / NAME / "Echt.txt").write_text("Echt\n", encoding="utf-8")
    volumes = [
        {"type": "Allgemein", "path": str(world.volume)},
        {"type": "Allgemein", "path": str(other), "name": "Zwei"},
    ]
    world.location.config_change({"machine": {"volumes": volumes}})
    world.sweep()
    names = {e.header.folder_name for e in manifest.stock(world.location.work_dir).values()}
    assert f"Zwei – {NAME}" in names and NAME not in names


@pytest.mark.parametrize("which", ["exchange", "memory"])
def test_folder_read_before_it_became_an_own_one_keeps_what_a_person_wrote(
    tmp_path, fake_clock, caplog, which
):
    """Nobody locked it, only a path was entered. Without such files its texts go."""
    world = World(tmp_path, TEXTS, NAME)
    for name in ("Austausch", "Leer"):
        world.file(f"{name}/Vertrag.txt")
    world.sweep()
    texts = world.memory / "Allgemein"
    (texts / "Austausch" / "Notiz.md").write_text("von Hand\n", encoding="utf-8")
    for name, stays in (("Leer", False), ("Austausch", True)):
        folder = world.volume / name
        if which == "memory":
            shutil.copytree(world.memory, folder, dirs_exist_ok=True)
            texts = folder / "Allgemein"
        world.location.config_change({"machine": {which: str(folder)}})
        fake_clock.before_places(timedelta(days=1))
        caplog.clear()
        world.sweep()
        assert (texts / name).exists() is stays
        assert ("holds files that the program did not write" in caplog.text) is stays
    assert (texts / "Austausch" / "Notiz.md").read_text(encoding="utf-8") == "von Hand\n"


def test_folder_a_person_locked_goes_also_if_it_is_an_own_one(tmp_path, fake_clock):
    world = World(tmp_path, TEXTS, NAME)
    world.file("Austausch/Vertrag.txt")
    world.sweep()
    texts = world.memory / "Allgemein" / "Austausch"
    (texts / "Notiz.md").write_text("von Hand\n", encoding="utf-8")
    lock = {"type": "Allgemein", "rel_path": "Austausch", "identifier": ""}
    exchange = str(world.volume / "Austausch")
    world.location.config_change(
        {"storage": {"blocklist": [lock]}, "machine": {"exchange": exchange}}
    )
    fake_clock.before_places(timedelta(days=1))
    world.sweep()
    assert not texts.exists()


# --- Server gone --------------------------------------------------------------------------------


def _gone(*_, **__):
    raise domain.Environment("gone")
    yield


def test_server_silent_the_path_alone_still_counts(tmp_path, monkeypatch):
    world = World(tmp_path, TEXTS, NAME)
    monkeypatch.setattr(file_store, "folders_to", _gone)
    with pytest.raises(domain.Environment):  # work and log folder: nobody knows
        own_folders.own(world.round, world.kind, world.volume)
    known = own_folders.own(world.round, world.kind, world.volume, sure=False)
    assert {lock["rel_path"] for lock in known} == {NAME}


def test_server_silent_nothing_is_listed(tmp_path, monkeypatch):
    world = World(tmp_path, TEXTS, NAME)
    world.sweep()
    folder = next(iter(run.find(world.round, _location(world), "Archiv"))).folder
    monkeypatch.setattr(file_store, "folders_to", _gone)
    with pytest.raises(domain.Environment):
        case_read.list_files(folder, round_=world.round)
    assert clean_up.in_sweep(world.round) == clean_up.Result()
    assert world.read_files() == READ


def test_own_folder_that_is_gone_with_the_one_above_is_not_called_elsewhere(tmp_path):
    """Under Linux the root always answers: the folder above the own one has to."""
    world = World(tmp_path, TEXTS, NAME)
    world.location.config_change({"machine": {"log_folder": str(tmp_path / "gone" / "log")}})
    with pytest.raises(domain.Environment):
        world.own()


@pytest.mark.parametrize("where", ["folder", "drive"])
def test_inbox_that_is_gone_stops_nothing(tmp_path, fake_clock, caplog, where):
    """A typing error in `machine.exchange` must not stop the program."""
    exchange = tmp_path / "gone" / "Anfragen"
    if where == "drive":
        if sys.platform != "win32":
            pytest.skip("Laufwerke nur unter Windows")
        letter = next(c for c in "QXYZWV" if not os.path.exists(f"{c}:\\"))
        exchange = Path(f"{letter}:\\Anfragen")
    world = World(tmp_path, TEXTS, NAME)
    world.file("Alt/Plan.txt")
    world.sweep()
    world.location.config_change({"machine": {"exchange": str(exchange)}})
    shutil.move(world.volume / "Alt", tmp_path / "Alt")
    world.file("Neu/Plan.txt")
    fake_clock.before_places(timedelta(days=1))
    caplog.clear()

    world.sweep()

    assert world.read_files() == {*READ, "Neu/Plan.txt"}
    assert not (world.memory / "Allgemein" / "Alt").exists()
    assert not send.blocked(world.round, world.volume / "1000_Halle" / "Brief.txt")
    caplog.clear()
    round_ = world.round
    second = tmp_path / "second"
    second.mkdir()
    for root in (world.volume, second, world.volume):
        own_folders.own(round_, world.kind, root)
    assert caplog.text.count("machine.exchange") == 1


def test_inbox_that_is_gone_still_counts_by_its_path(tmp_path, monkeypatch):
    world = World(tmp_path, TEXTS, NAME)
    exchange = world.volume / "gone" / "Anfragen"
    world.location.config_change({"machine": {"exchange": str(exchange)}})
    assert world.own() == [NAME, "gone/Anfragen"]


def test_inbox_under_another_name_counts_as_soon_as_it_is_there(tmp_path, fake_clock):
    mount = tmp_path / "mount"
    world = World(tmp_path, TEXTS, NAME, exchange=str(mount / "Anfragen"))
    world.file("Anfragen/Frage.txt")
    world.sweep()
    assert world.read_files() == {*READ, "Anfragen/Frage.txt"}
    _link(mount, world.volume)
    assert "Anfragen" in world.own()
    fake_clock.before_places(timedelta(days=1))
    world.sweep()
    assert world.read_files() == READ


def test_a_refusal_is_asked_again_an_answer_is_not(tmp_path, monkeypatch):
    world = World(tmp_path, TEXTS, NAME)
    round_ = world.round
    with monkeypatch.context() as away:
        away.setattr(file_store, "folders_to", _gone)
        with pytest.raises(domain.Environment):
            own_folders.own(round_, world.kind, world.volume)
    real, asked = file_store.folders_to, []

    def count(volumes, path):
        asked.append(path)
        return real(volumes, path)

    monkeypatch.setattr(file_store, "folders_to", count)
    for _ in range(50):
        assert own_folders.own(round_, world.kind, world.volume)
    # Once each for memory, work and log folder (the inbox lies in the memory), however many cases
    # are listed.
    assert len(asked) == 3


# --- Who else asks for the locks ----------------------------------------------------------------


def _location(world: World):
    return locations.compose(world.round)


def _reconcile_report(world: World) -> str:
    """The report of a night, without the path of the memory itself."""
    result = reconcile.running(world.location.config, load=module_directory.connector)
    assert result.outcome is reconcile.Outcome.FINISHED, result.notice
    (report,) = (world.memory / "Web" / "Reconcile").glob("Reconcile_*.md")
    return report.read_text(encoding="utf-8").replace(str(world.memory), "")


@pytest.mark.parametrize("place", list(PLACES.values())[:2], ids=list(PLACES)[:2])
def test_reconcile_does_not_name_the_memory(tmp_path, fake_clock, place):
    world = World(tmp_path, {**CASES, "without_number": "as_case"}, place)
    world.sweep()
    assert NAME not in _reconcile_report(world)
    night = reconcile._Night(world.round, _location(world), None, module_directory.connector)
    night.server()
    assert [e.rel_path for v in night.listed.values() for e in v.folder if e.locked] == []


def test_reconcile_same_path_on_another_volume_of_the_type_is_no_finding(tmp_path, fake_clock):
    world = World(tmp_path, {**CASES, "without_number": "as_case"}, NAME)
    other = tmp_path / "other"
    for folder in (NAME, "2000_Haus"):
        (other / folder).mkdir(parents=True)
        (other / folder / "Echt.txt").write_text("Echt\n", encoding="utf-8")
    volumes = [{"type": "Projekt", "path": str(path)} for path in (world.volume, other)]
    world.location.config_change({"machine": {"volumes": volumes}})
    world.sweep()
    assert f"gesperrten Ordner {NAME}" not in _reconcile_report(world)


def test_structure_check_does_not_name_the_memory(tmp_path, fake_clock):
    world = World(tmp_path, CASES, NAME)
    world.file("Privat/Lohn.txt")
    lock = {"type": "Projekt", "rel_path": "Privat", "identifier": ""}
    world.location.config_change({"storage": {"blocklist": [lock]}})
    world.sweep()
    report = tmp_path / "report.json"
    result = structure_check.running(world.location.config, report)
    assert result.outcome is structure_check.Outcome.FINISHED, result.notice
    volume = json.dumps([f.rel_path for v in result.checked.volumes for f in _folders(v)])
    assert NAME not in volume
    assert NAME not in report.read_text(encoding="utf-8").replace(str(world.memory), "")


def _folders(listed):
    return [
        type("F", (), {"rel_path": "/".join(folder.members)}) for folder in listed.tree.under(())
    ]


def test_folder_directory_does_not_name_the_memory(tmp_path, fake_clock):
    world = World(tmp_path, TEXTS, NAME)
    assert folder_directory.maintain(world.round) is folder_directory.Outcome.WRITTEN
    text = (world.memory / web_folder.FOLDER_DIRECTORY).read_text(encoding="utf-8")
    assert "1000_Halle" in text and NAME not in text


def test_originals_go_out_and_the_memory_does_not(tmp_path):
    world = World(tmp_path, TEXTS, NAME)
    world.memory.joinpath("Seite.md").write_text("x", encoding="utf-8")
    assert not send.blocked(world.round, world.volume / "1000_Halle" / "Brief.txt")
    assert send.blocked(world.round, world.memory / "Seite.md")


def test_a_volume_that_is_gone_stops_only_its_own_originals(tmp_path):
    """As before, when nothing at all is locked."""
    world = World(tmp_path, TEXTS, NAME)
    gone = tmp_path / "gone"
    volumes = [
        {"type": "Allgemein", "path": str(world.volume)},
        {"type": "Allgemein", "path": str(gone), "name": "Weg"},
    ]
    elsewhere = tmp_path / "elsewhere"
    shutil.move(world.memory, elsewhere)
    world.location.config_change({"machine": {"volumes": volumes, "memory": str(elsewhere)}})
    assert not send.blocked(world.round, world.volume / "1000_Halle" / "Brief.txt")
    with pytest.raises(domain.Environment):
        send.blocked(world.round, gone / "a.txt")
    lock = {"type": "Allgemein", "rel_path": "Privat", "identifier": ""}
    world.location.config_change({"storage": {"blocklist": [lock]}})
    with pytest.raises(domain.Environment):  # its blocks may hit the file under another name
        send.blocked(world.round, world.volume / "1000_Halle" / "Brief.txt")


def test_memory_in_a_volume_does_not_hold_the_originals_if_another_volume_is_gone(tmp_path):
    """The recommended place of the memory; nobody locked anything."""
    world = World(tmp_path, TEXTS, NAME)
    volumes = [
        {"type": "Allgemein", "path": str(world.volume)},
        {"type": "Allgemein", "path": str(tmp_path / "gone"), "name": "Weg"},
    ]
    world.location.config_change({"machine": {"volumes": volumes}})
    assert not send.blocked(world.round, world.volume / "1000_Halle" / "Brief.txt")
    assert send.blocked(world.round, world.memory / "Seite.md")


def _violations(*configs: Path) -> list[str]:
    result = permissions.running(configs, ai_load=module_directory.connector)
    assert result.outcome is permissions.Outcome.FINISHED, result.notice
    return [
        e.reason
        for e in result.report.entries
        if e.question == permissions_text.Question.PLACE
        and e.verdict is permissions_text.Verdict.VIOLATION
    ]


def test_permissions_check_own_memory_is_fine_that_of_another_area_is_not(tmp_path):
    world = World(tmp_path / "one", TEXTS, NAME)
    assert _violations(world.location.config) == []
    other = World(tmp_path / "two", TEXTS, NAME)
    foreign = world.volume / "Fremdes"
    foreign.mkdir()
    other.location.config_change({"machine": {"memory": str(foreign)}})
    found = _violations(world.location.config, other.location.config)
    assert [reason for reason in found if str(foreign) in reason]
    assert not [reason for reason in found if str(world.memory) in reason]


# --- vbkb check ---------------------------------------------------------------------------------


def _in_memory(world: World) -> list[domain.CheckFinding]:
    found = overall_check.check(world.location.config, ai_load=module_directory.connector)
    return [one for one in found if "liest sich das Gedächtnis selbst ein" in one.text]


@pytest.mark.parametrize("volume", [".", "Daten"], ids=["the memory itself", "in the memory"])
def test_volume_in_the_memory_is_a_warning(tmp_path, volume):
    world = World(tmp_path, TEXTS, NAME)
    assert _in_memory(world) == []
    path = world.memory / volume
    (path / "Ordner").mkdir(parents=True)
    volumes = [{"type": "Allgemein", "path": str(path)}]
    world.location.config_change({"machine": {"volumes": volumes}})
    (found,) = _in_memory(world)
    assert found.severity is domain.Severity.WARNING
    assert str(path) in found.text and str(world.memory) in found.text
