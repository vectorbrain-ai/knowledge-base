"""Tests for `flows.run`, manual run for exactly one case (`vbkb run --case`).

The run takes the read lock, checks the locations (start check), finds the case on the file
store (number, folder name or dossier ID), says "nochmal" and always reads it, even unchanged.
Start and end are in the system log. `RunImpossible` ends here as a result.
"""

import dataclasses
import json
import logging
import re
import shutil
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment import places
from vbkb import domain
from vbkb.base import locks, processes
from vbkb.config import locations, module_directory, settings
from vbkb.flows import reconcile, run
from vbkb.rules import name_rule
from vbkb.storage import dossier_key, dossier_sheets, file_store, ledger, manifest
from vbkb.tasks import case_read, dossier_assignment, reader

PATTERN = r"^(?P<number>\d{3,5})[ _](?P<name>.+)$"
RUN_IDENTIFIER = re.compile(r"case-\d{8}T\d{6}-[0-9a-f]{6}")
# The list of logs and images switched on
SIDECAR = "_Logs_and_Images.md"
WITH_SIDECAR = {
    "features": {
        "sidecar": {
            "enabled": True,
            "title": "Protokolle & Bilder",
            "name_logs": "Protokolle",
            "name_images": "Bilder",
        }
    }
}


def _source(kind: str, **more) -> dict:
    return {"type": kind, "number_pattern": PATTERN, "name_underscores": False, **more}


@dataclasses.dataclass
class World:
    test_locations: test_locations.Locations

    @property
    def config(self) -> Path:
        return self.test_locations.config

    @property
    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.test_locations.config))

    def case(self, kind: str, rel_path: str, files: dict | None = None) -> Path:
        return self.test_locations.case_create(kind, rel_path, files or {"a.txt": f"{rel_path}\n"})

    def dossiers(self, kind: str) -> list[str]:
        folder = locations.compose(self.round).dossier_folder(kind)
        if not folder.exists():
            return []
        return sorted(p.name for p in folder.iterdir() if p.is_dir())

    def read(self, search: str) -> run.Result:
        return run.case(self.config, search)

    def book(self) -> ledger.Ledger:
        return ledger.open_ledger(self.test_locations.log_folder)

    def attempts(self) -> list[domain.Attempt]:
        return ledger.attempts(self.book(), types=[domain.AttemptType.CASE])

    def events(self) -> list[domain.SystemEvent]:
        return ledger.events(self.book())

    def once_more(self) -> list[domain.OnceMore]:
        return ledger.once_more_lines(self.book())

    def lock_file(self) -> Path:
        return run.lock_file(self.test_locations.work_dir)


@pytest.fixture
def world(tmp_path):
    config = {
        "storage": {
            "sources": [
                _source("Projekt", collection_folder=[{"pattern": r"^Archiv (?P<year>\d{4})"}]),
                _source("Angebot"),
            ]
        },
        "machine": {"worker": 2},
    }
    location = test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)
    yield World(test_locations=location)
    path = location.log_folder / ledger.FILE_NAME
    if path.exists():
        ledger.close(ledger.open_ledger(location.log_folder))


# === One case is read ============================================================================


def test_case_is_read_with_nochmal_and_system_log(world):
    """Exactly this case, with a manual "nochmal"; start and end of the run in
    the system log (process `hand`, run kind `case`), the attempt in between."""
    world.case("Projekt", "1001_Halle", {"Angebot.txt": "Angebot Halle\n"})

    result = world.read("1001")

    assert result.outcome is run.Outcome.WAS_READ
    assert world.dossiers("Projekt") == ["1001_Halle"]
    assert result.dossier == locations.compose(world.round).dossier_folder("Projekt") / "1001_Halle"
    assert (result.dossier / dossier_sheets.PAGE).is_file()
    assert "1001_Halle" in result.notice
    assert RUN_IDENTIFIER.fullmatch(result.run)

    begin, end = world.events()
    assert (begin.event, end.event) == (
        domain.Event.RUN_BEGIN,
        domain.Event.RUN_FINISH,
    )
    for entry in (begin, end):
        assert entry.process is domain.Process.HAND
        assert entry.run == result.run
        assert entry.run_type == run.RUN_TYPE_CASE
    assert end.text is None

    (once_more,) = world.once_more()
    (attempt,) = world.attempts()
    assert once_more.who == run.FROM_HAND
    assert once_more.dossier_id == attempt.dossier_id == dossier_key.read(result.dossier).dossier_id
    assert begin.id < once_more.id < attempt.id < end.id
    assert attempt.run == result.run
    assert attempt.result is domain.Result.OK
    assert not locks.occupied(world.lock_file())


def test_unchanged_case_is_read_anyway(world):
    """`--case` always reads, even if nothing has changed."""
    world.case("Projekt", "1001_Halle")
    world.read("1001")
    second = world.read("1001")

    assert second.outcome is run.Outcome.WAS_READ
    assert [v.result for v in world.attempts()] == [domain.Result.OK] * 2
    assert len({v.run for v in world.attempts()}) == 2
    assert world.dossiers("Projekt") == ["1001_Halle"]


def test_features_of_the_config_go_to_the_reading(world):
    world.test_locations.config_change({"read": {"image_folder": ["Fotos"]}, **WITH_SIDECAR})
    world.case("Projekt", "1001_Halle", {"Fotos/Bild.jpg": b"\xff\xd8"})

    result = world.read("1001")

    assert "Bild.jpg" in (result.dossier / SIDECAR).read_text(encoding="utf-8")


def test_without_features_no_list_of_logs_and_images(world):
    world.test_locations.config_change({"read": {"image_folder": ["Fotos"]}})
    world.case("Projekt", "1001_Halle", {"Fotos/Bild.jpg": b"\xff\xd8"})
    result = world.read("1001")
    assert not (result.dossier / SIDECAR).exists()


# === Never the dossier of another folder =========================================================


@pytest.mark.parametrize("later", [run.sweep, run.poll])
def test_folder_moved_up_does_not_get_the_dossier_of_the_other(world, later):
    """The run hands the folder time to the assignment: 1001 is gone, 1002 moves up to its name."""
    anna = world.case("Projekt", "1001 Beratung", {"Anna.txt": "Anna\n"})
    max_ = world.case("Projekt", "1002 Beratung", {"Max.txt": "Max\n"})
    test_locations.time_set(max_, test_locations.EXAMPLE_TIME + timedelta(days=1))
    run.sweep(world.config)
    dossiers = locations.compose(world.round).dossier_folder("Projekt")
    of_anna = dossier_key.read(dossiers / "1001 Beratung")
    beforehand = world.dossiers("Projekt")
    anna.rename(world.test_locations.file_store / "weggelegt")
    max_.rename(anna)

    later(world.config)

    assert dossier_key.read(dossiers / "1001 Beratung") == of_anna
    index = (dossiers / "1001 Beratung" / "_Document_Index.md").read_text(encoding="utf-8")
    assert "Anna.txt" in index and "Max.txt" not in index
    (new,) = set(world.dossiers("Projekt")) - set(beforehand)
    index = (dossiers / new / "_Document_Index.md").read_text(encoding="utf-8")
    assert "Max.txt" in index and "Anna.txt" not in index


# === Identifier of unchanged cases in the sweep ==================================================


def _anna_and_max(world: World) -> tuple[Path, Path]:
    """Two cases read once, each with its own folder time and a note in its dossier."""
    anna = world.case("Projekt", "1001 Beratung", {"Anna.txt": "Anna\n"})
    max_ = world.case("Projekt", "1002 Beratung", {"Max.txt": "Max\n"})
    test_locations.time_set(max_, test_locations.EXAMPLE_TIME + timedelta(days=1))
    run.sweep(world.config)
    for case in (anna, max_):
        with (_dossier(world, case.name) / "_Notes.md").open("a", encoding="utf-8") as notes:
            notes.write(f"\nNotiz zu {case.name}\n")
    return anna, max_


def _dossier(world: World, name: str) -> Path:
    return locations.compose(world.round).dossier_folder("Projekt") / name


def _identifiers(world: World) -> dict[str, str]:
    volume = world.test_locations.volume("Projekt")
    return {o.name: o.identifier for o in file_store.subfolder(volume)}


def _in_keys(world: World) -> dict[str, str | None]:
    return {
        name: dossier_key.read(_dossier(world, name)).folder_identifier
        for name in world.dossiers("Projekt")
    }


def _restore_backup(world: World) -> None:
    """Every case folder is a copy with the old times: same names, new identifiers."""
    beforehand = _identifiers(world)
    volume = world.test_locations.volume("Projekt")
    away = world.test_locations.file_store / "alt"
    volume.rename(away)
    shutil.copytree(away, volume)
    now = _identifiers(world)
    assert now.keys() == beforehand.keys()
    assert not set(now.values()) & set(beforehand.values())


def _reconcile_hits(world: World) -> list[tuple[str, str, str]]:
    """The hits of the nightly reconciliation for the projects: identifier, topic, extra."""
    result = reconcile.running(world.config, load=module_directory.connector)
    assert result.outcome is reconcile.Outcome.FINISHED, result.notice
    text = (world.test_locations.memory / "Web" / "_reconcile.js").read_text(encoding="utf-8")
    hits = json.loads(text[text.index("=") + 1 : text.rindex(";")])["findings"]
    return [
        (hit["identifier"], hit["topic"], hit["extra"]) for hit in hits if hit["type"] == "Projekt"
    ]


@pytest.mark.parametrize("later", [run.sweep, run.poll])
@pytest.mark.parametrize("night_between", [False, True])
def test_new_folder_on_the_name_of_a_renamed_one_starts_empty(
    world, monkeypatch, night_between, later
):
    """Meyer becomes "Meyer, Anna", then a new Meyer is created: Anna's notes stay out of it."""
    volume = world.test_locations.volume("Projekt")
    (volume / "_volume_marker").rmdir()
    world.test_locations.config_change(
        {"storage": {"sources": [_source("Projekt", without_number="as_case"), _source("Angebot")]}}
    )
    meyer = world.case("Projekt", "Meyer", {"Anna.txt": "Anna\n"})
    run.sweep(world.config)
    with (_dossier(world, "Meyer") / "_Notes.md").open("a", encoding="utf-8") as notes:
        notes.write("\nNotiz zu Anna\n")

    def content() -> dict[str, bytes]:
        old = _dossier(world, "Meyer")
        names = ("_Notes.md", "_Document_Index.md")
        return {name: (old / name).read_bytes() for name in names}

    of_anna, beforehand = dossier_key.read(_dossier(world, "Meyer")), content()
    meyer.rename(volume / "Meyer, Anna")
    if night_between:
        # Unused for years: the poll sees the renamed folder but does not read it again.
        for path in (volume / "Meyer, Anna" / "Anna.txt", volume / "Meyer, Anna"):
            test_locations.time_set(path, test_locations.EXAMPLE_TIME.replace(year=2020))
        run.sweep(world.config)
        assert ("NL-03", "Meyer", "wohl umbenannt in Meyer, Anna") in _reconcile_hits(world)
    world.case("Projekt", "Meyer", {"Bernd.txt": "Bernd\n"})
    test_locations.time_set(meyer, test_locations.EXAMPLE_TIME + timedelta(days=1))

    listed = []
    real = case_read.list_files
    with monkeypatch.context() as patch:
        patch.setattr(
            case_read, "list_files", lambda f, **m: listed.append(f.folder_name) or real(f, **m)
        )
        result = later(world.config)

    if night_between:
        assert result.was_read == ("Projekt Meyer",) and result.overlooked == ()
        if later is run.poll:
            assert set(listed) == {"Meyer"}

    assert dossier_key.read(_dossier(world, "Meyer")) == of_anna and content() == beforehand
    dossiers = world.dossiers("Projekt")
    (new,) = set(dossiers) - {"Meyer", "Meyer, Anna"}
    assert dossier_key.read(_dossier(world, new)).folder_name == "Meyer"
    assert "Notiz zu Anna" not in (_dossier(world, new) / "_Notes.md").read_text(encoding="utf-8")
    index = (_dossier(world, new) / "_Document_Index.md").read_text(encoding="utf-8")
    assert "Bernd.txt" in index and "Anna.txt" not in index
    expected = [("NL-03", "Meyer", "wohl umbenannt in Meyer, Anna")]
    assert _reconcile_hits(world) == expected

    (meyer / "Neu.txt").write_text("Neu\n", encoding="utf-8")
    assert run.sweep(world.config).was_read
    assert world.dossiers("Projekt") == dossiers and content() == beforehand
    assert "Neu.txt" in (_dossier(world, new) / "_Document_Index.md").read_text(encoding="utf-8")
    assert _reconcile_hits(world) == expected


@pytest.mark.parametrize("later", [run.sweep, run.poll])
def test_same_identifier_on_another_volume_is_no_rename(world, monkeypatch, later):
    """Every file system counts its own identifiers: 1001 is restored, 2001 was always there."""
    second = world.test_locations.file_store / "Zweites"
    volumes = world.test_locations.config_read()["machine"]["volumes"]
    world.test_locations.config_change(
        {"machine": {"volumes": [*volumes, {"type": "Projekt", "path": str(second)}]}}
    )
    halle = world.case("Projekt", "1001 Halle")
    (second / "2001 Lager").mkdir(parents=True)
    (second / "2001 Lager" / "a.txt").write_text("Lager\n", encoding="utf-8")
    for path in (second / "2001 Lager" / "a.txt", second / "2001 Lager"):
        test_locations.time_set(path, test_locations.EXAMPLE_TIME.replace(year=2020))
    identifiers = {"1001 Halle": "257", "2001 Lager": "257"}
    real = file_store.subfolder
    monkeypatch.setattr(
        file_store,
        "subfolder",
        lambda path: tuple(
            dataclasses.replace(o, identifier=identifiers.get(o.name, o.identifier))
            for o in real(path)
        ),
    )
    run.sweep(world.config)
    dossiers = world.dossiers("Projekt")
    identifiers["1001 Halle"] = "300"
    test_locations.time_set(halle, test_locations.EXAMPLE_TIME + timedelta(days=1))

    later(world.config)

    assert world.dossiers("Projekt") == dossiers
    assert _in_keys(world)["1001 Halle"] == "300"


def test_all_folders_restored_with_new_identifiers_and_times_keep_their_dossiers(world):
    cases = _anna_and_max(world)
    names = world.dossiers("Projekt")
    _restore_backup(world)
    for days, case in enumerate(cases, start=5):
        test_locations.time_set(case, test_locations.EXAMPLE_TIME + timedelta(days=days))

    run.sweep(world.config)

    assert world.dossiers("Projekt") == names
    assert _in_keys(world) == {name: _identifiers(world)[name] for name in names}


def _swap_identifiers(monkeypatch, one: str, other: str) -> None:
    """A new server that gives each of the two folders the number the other one had."""
    real = file_store.subfolder
    new = {one: other, other: one}
    monkeypatch.setattr(
        file_store,
        "subfolder",
        lambda path: tuple(
            dataclasses.replace(o, identifier=new.get(o.identifier, o.identifier))
            for o in real(path)
        ),
    )


@pytest.mark.parametrize("swap", [False, True])
def test_after_a_restored_backup_the_sweep_restores_the_protection(world, swap):
    anna, max_ = _anna_and_max(world)
    _restore_backup(world)

    assert run.sweep(world.config).was_read == ()

    keys = _in_keys(world)
    assert keys == {name: _identifiers(world)[name] for name in (anna.name, max_.name)}
    beforehand = {name: dossier_key.read(_dossier(world, name)) for name in keys}
    anna.rename(world.test_locations.file_store / "weggelegt")
    max_.rename(anna)
    if swap:
        (world.test_locations.file_store / "weggelegt").rename(max_)

    result = run.sweep(world.config)

    assert len(result.was_read) == (2 if swap else 1)
    assert {name: dossier_key.read(_dossier(world, name)) for name in keys} == beforehand
    new = set(world.dossiers("Projekt")) - set(keys)
    assert len(new) == len(result.was_read)
    for name in new:
        assert "Notiz zu" not in (_dossier(world, name) / "_Notes.md").read_text(encoding="utf-8")


def test_after_a_move_with_overlapping_identifiers_the_dossiers_stay(world, monkeypatch):
    anna, max_ = _anna_and_max(world)
    dossier_ids = {
        case.name: dossier_key.read(_dossier(world, case.name)).dossier_id for case in (anna, max_)
    }
    old = _identifiers(world)
    _swap_identifiers(monkeypatch, old[anna.name], old[max_.name])

    assert run.sweep(world.config).was_read == ()
    assert _in_keys(world) == {anna.name: old[max_.name], max_.name: old[anna.name]}

    for case in (anna, max_):
        (case / "Neu.txt").write_text("Neu\n", encoding="utf-8")
    assert len(run.sweep(world.config).was_read) == 2
    assert {
        name: dossier_key.read(_dossier(world, name)).dossier_id
        for name in world.dossiers("Projekt")
    } == dossier_ids


@pytest.mark.parametrize("same_time", [False, True])
def test_identifier_of_a_due_folder_does_not_go_into_the_dossier_on_its_path(
    world, monkeypatch, same_time
):
    """Moved up right after the restore: other files, so the folder proves nothing by itself."""
    anna, max_ = _anna_and_max(world)
    _restore_backup(world)
    of_anna = dossier_key.read(_dossier(world, anna.name))
    anna.rename(world.test_locations.file_store / "weggelegt")
    max_.rename(anna)
    if same_time:
        test_locations.time_set(anna, test_locations.EXAMPLE_TIME)

    def not_read(*_args, **_more):
        raise domain.Environment("nicht lesbar")

    monkeypatch.setattr(case_read, "read", not_read)

    assert len(run.sweep(world.config).failed) == 1
    assert dossier_key.read(_dossier(world, anna.name)) == of_anna


def test_poll_neither_reads_nor_writes_the_key_of_an_unchanged_case(world, monkeypatch):
    _anna_and_max(world)
    _restore_backup(world)
    beforehand = _in_keys(world)
    listed = []
    real = case_read.list_files
    monkeypatch.setattr(case_read, "list_files", lambda *a, **m: listed.append(1) or real(*a, **m))

    def forbidden(*_args, **_more):
        raise AssertionError("kein Zugriff erwartet")

    with monkeypatch.context() as patch:
        for name in ("read", "read_all", "write"):
            patch.setattr(dossier_key, name, forbidden)
        result = run.poll(world.config)

    assert result.outcome is run.Outcome.FINISHED and len(listed) == 2
    assert _in_keys(world) == beforehand


def test_key_not_writable_costs_a_log_line_the_next_case_goes_on(world, monkeypatch, caplog):
    anna, max_ = _anna_and_max(world)
    _restore_backup(world)
    old = _in_keys(world)
    real = dossier_key.write

    def write(dossier, key):
        if dossier.name == anna.name:
            raise PermissionError(13, "Zugriff verweigert")
        return real(dossier, key)

    monkeypatch.setattr(dossier_key, "write", write)

    with caplog.at_level(logging.WARNING):
        result = run.sweep(world.config)

    assert result.outcome is run.Outcome.FINISHED
    assert _in_keys(world) == {
        anna.name: old[anna.name],
        max_.name: _identifiers(world)[max_.name],
    }
    (line,) = [r.getMessage() for r in caplog.records if "identifier" in r.getMessage()]
    assert anna.name in line and "Zugriff verweigert" in line


def test_sweep_passes_over_an_unchanged_free_folder(world):
    general = _free_folder_config(world)
    (general / "Vorlagen").mkdir()
    (general / "Vorlagen" / "Kopf.txt").write_text("Briefkopf\n", encoding="utf-8")
    world.case("Projekt", "1001_Halle")
    assert len(run.sweep(world.config).was_read) == 2

    result = run.sweep(world.config)

    assert result.outcome is run.Outcome.FINISHED and result.was_read == ()
    unit = world.test_locations.memory / "Allgemein" / "Vorlagen"
    assert unit.is_dir() and not dossier_key.file(unit).exists()


# === Looking up the case =========================================================================


def test_number_folder_name_and_dossier_id_find_exactly_one(world):
    """Number, full folder name or dossier ID."""
    for rel_path in ("1370 A Halle", "1370 B Halle", "6437 Ostau"):
        world.case("Projekt", rel_path)

    ostau = world.read("6437")
    assert ostau.outcome is run.Outcome.WAS_READ
    assert world.dossiers("Projekt") == ["6437 Ostau"]

    hall = world.read("1370 B Halle")
    assert hall.outcome is run.Outcome.WAS_READ
    assert world.dossiers("Projekt") == ["1370 B Halle", "6437 Ostau"]

    dossier_id = dossier_key.read(ostau.dossier).dossier_id
    again = world.read(dossier_id)
    assert again.outcome is run.Outcome.WAS_READ
    assert again.dossier == ostau.dossier
    assert {v.dossier_id for v in world.attempts()} == {
        dossier_id,
        dossier_key.read(hall.dossier).dossier_id,
    }


def test_finding_by_number_name_and_dossier_id(world):
    """All hits by name, none → empty; the dossier ID of a dossier (key) and of a folder without a
    case, which only its manifest knows."""
    general = _free_folder_config(world)
    (general / "Geräte").mkdir()
    (general / "Geräte" / "Liste.txt").write_text("Liste\n", encoding="utf-8")
    world.case("Projekt", "1370 B")
    world.case("Projekt", "1370 A")
    run.sweep(world.config)
    round_ = module_directory.for_round(settings.start(world.config))
    location = locations.compose(round_)

    def find(search: str) -> list[str]:
        return [k.case.folder_name for k in run.find(round_, location, search)]

    assert find("1370") == ["1370 A", "1370 B"]
    assert find("1370 B") == ["1370 B"]
    dossier_id = dossier_key.read(location.dossier_folder("Projekt") / "1370 B").dossier_id
    assert find(dossier_id) == ["1370 B"]
    stock = manifest.stock(world.test_locations.work_dir).values()
    (unit,) = [e for e in stock if e.header.type == "Allgemein"]
    assert find(unit.header.dossier_id) == ["Geräte"]
    assert find("4711") == []
    result = world.read(unit.header.dossier_id)
    assert result.outcome is run.Outcome.WAS_READ
    assert result.dossier.name == "Geräte"


def test_ambiguous_number_names_the_folders_and_reads_nothing(world):
    """Ambiguous → the folder names (never a dossier ID), nothing runs."""
    for rel_path in ("1370 A Halle", "1370 B Halle"):
        world.case("Projekt", rel_path)
    world.read("1370 A Halle")
    dossier_id = dossier_key.read(
        locations.compose(world.round).dossier_folder("Projekt") / "1370 A Halle"
    ).dossier_id

    result = world.read("1370")

    assert result.outcome is run.Outcome.AMBIGUOUS
    assert result.hit == ("1370 A Halle", "1370 B Halle")
    assert "1370 A Halle" in result.notice and "1370 B Halle" in result.notice
    assert dossier_id not in result.notice
    assert len(world.attempts()) == 1
    assert len(world.once_more()) == 1
    assert world.dossiers("Projekt") == ["1370 A Halle"]


def test_unknown_case_names_the_input(world):
    """No hit → message with the input; nothing is read or created."""
    world.case("Projekt", "1001_Halle")

    result = world.read("9999")

    assert result.outcome is run.Outcome.UNKNOWN
    assert result.notice == "Den Vorgang 9999 gibt es nicht."
    assert world.attempts() == [] and world.once_more() == []
    assert world.dossiers("Projekt") == []
    begin, end = world.events()
    assert end.text == result.notice


def test_unknown_case_message_in_english(world):
    """With `language: en` the message for `--case` comes in English."""
    world.case("Projekt", "1001_Halle")
    world.test_locations.config_change({"language": "en"})

    result = world.read("9999")

    assert result.outcome is run.Outcome.UNKNOWN
    assert result.notice == "There is no case 9999."


def test_case_in_collection_folder_and_with_underscore(world):
    """By the number, exactly the folder in the archive is
    found, by the other number exactly the underscore folder; the dossier lies flat."""
    world.case("Projekt", "Archiv 2022 (6212-6271)/6215 Torfeldaue - Lager")
    world.case("Projekt", "6347_Haldburg -Umbau Nord")

    archive = world.read("6215")
    new = world.read("6347")

    assert archive.outcome is new.outcome is run.Outcome.WAS_READ
    assert world.dossiers("Projekt") == [
        "6215 Torfeldaue - Lager",
        "6347_Haldburg -Umbau Nord",
    ]
    key = dossier_key.read(archive.dossier)
    assert key.folder_name == "Archiv 2022 (6212-6271)/6215 Torfeldaue - Lager"
    assert dossier_key.read(new.dossier).folder_name == "6347_Haldburg -Umbau Nord"


def test_cutoff_date_does_not_apply_to_the_manual_run(world):
    """`only_known`
    and `starting_at_year` only mean "not by itself"; `--case` also reads an unknown
    case from such a collection folder."""
    world.test_locations.config_change(
        {
            "storage": {
                "sources": [
                    _source(
                        "Projekt",
                        collection_folder=[
                            {"pattern": r"^Archiv (?P<year>\d{4})", "only_known": True},
                            {"pattern": r"^Alt (?P<year>\d{4})", "starting_at_year": 2020},
                        ],
                    ),
                    _source("Angebot"),
                ]
            }
        }
    )
    world.case("Projekt", "Archiv 2022/300 Alt")
    world.case("Projekt", "Alt 2010/301 Uralt")

    assert world.read("300").outcome is run.Outcome.WAS_READ
    assert world.read("301").outcome is run.Outcome.WAS_READ
    assert world.dossiers("Projekt") == ["300 Alt", "301 Uralt"]


def test_quote_is_found_on_its_volume(world):
    world.case("Angebot", "25001_Anfrage")
    result = world.read("25001")
    assert result.outcome is run.Outcome.WAS_READ
    assert world.dossiers("Angebot") == ["25001_Anfrage"]
    assert world.dossiers("Projekt") == []


def test_blocked_and_excluded_case_does_not_exist(world):
    """Blocklist by path and by ID (also after renaming) and exclusion list: no case, no dossier, no
    manifest."""
    world.case("Projekt", "1001_Halle")
    world.case("Projekt", "1002_Lager")
    world.case("Projekt", "1003_Werk")
    identifier = {
        o.name: o.identifier for o in file_store.subfolder(world.test_locations.volume("Projekt"))
    }["1003_Werk"]
    world.test_locations.config_change(
        {
            "storage": {
                "blocklist": [
                    {"type": "Projekt", "rel_path": "1001_Halle"},
                    {"type": "Projekt", "rel_path": "", "identifier": identifier},
                ],
                "sources": [
                    _source("Projekt", exclude=["1002_lager"]),
                    _source("Angebot"),
                ],
            }
        }
    )
    volume = world.test_locations.volume("Projekt")
    (volume / "1003_Werk").rename(volume / "1004_Werk")

    for number in ("1001", "1002", "1004"):
        result = world.read(number)
        assert result.outcome is run.Outcome.UNKNOWN, number
    assert world.dossiers("Projekt") == []
    assert world.attempts() == []
    assert not (world.test_locations.work_dir / "manifests").exists()


def _free_folder_config(world: World) -> Path:
    general = world.test_locations.file_store / "Allgemein"
    general.mkdir()
    # The tests create the project folders they read; no placeholder as a free folder.
    (world.test_locations.volume("Projekt") / "_volume_marker").rmdir()
    world.test_locations.config_change(
        {
            "machine": {
                "volumes": [
                    {"type": "Projekt", "path": str(world.test_locations.volume("Projekt"))},
                    {"type": "Angebot", "path": str(world.test_locations.volume("Angebot"))},
                    {"type": "Allgemein", "path": str(general)},
                ]
            },
            "storage": {
                "sources": [
                    _source("Projekt", without_number="general"),
                    _source("Angebot"),
                    {"type": "Allgemein", "only_text": True},
                ]
            },
        }
    )
    return general


def test_free_folder_is_found_under_its_name(world):
    """Folder without a case: on the own volume the free folder is named like its folder, on the
    volume of a case type "<volume> – <folder>"; it only gets the document index and the
    full-text sheets."""
    general = _free_folder_config(world)
    (general / "Vorlagen").mkdir()
    (general / "Vorlagen" / "Kopf.txt").write_text("Briefkopf\n", encoding="utf-8")
    world.case("Projekt", "Hausordnung", {"Regeln.txt": "Hausordnung\n"})
    world.case("Projekt", "1001_Halle")

    templates = world.read("Vorlagen")
    house_rules = world.read("Projekte – Hausordnung")

    memory = world.test_locations.memory / "Allgemein"
    assert templates.outcome is house_rules.outcome is run.Outcome.WAS_READ
    assert templates.dossier == memory / "Vorlagen"
    assert house_rules.dossier == memory / "Projekte – Hausordnung"
    for unit, sheet in (
        (templates.dossier, "Analysis_Kopf.txt.md"),
        (house_rules.dossier, "Analysis_Regeln.txt.md"),
    ):
        assert {p.name for p in unit.iterdir()} == {dossier_sheets.DOCUMENT_INDEX, sheet}
    assert world.dossiers("Projekt") == []
    assert world.read("Hausordnung").outcome is run.Outcome.UNKNOWN


@pytest.mark.parametrize("cases_first", [True, False])
def test_two_sources_on_one_path_each_exclude_the_folders_of_the_other(world, cases_first):
    """One volume for everything, in both orders of the sources: every folder is read completely,
    and the next run reads nothing anew."""
    path = world.test_locations.file_store / "Ganz"
    projects = _source("Projekt", collection_folder=[{"pattern": "^Projekte$"}])
    sources = [
        {**projects, "exclude": ["Verwaltung"]},
        {"type": "Allgemein", "only_text": True, "exclude": ["Projekte"]},
    ]
    world.test_locations.config_change(
        {
            "machine": {"volumes": [{"type": s["type"], "path": str(path)} for s in sources]},
            "storage": {"sources": sources if cases_first else sources[::-1]},
        }
    )
    _write(path, "Projekte/4711 Halle/Brief.txt", "Projekte/4711 Halle/Plan/g.txt")
    _write(path, "Verwaltung/V.txt", "Verwaltung/Unter/u.txt")

    run.sweep(world.config)
    note = world.test_locations.memory / "Allgemein" / "Verwaltung" / "Notiz.md"
    note.write_text("von Hand\n", encoding="utf-8")

    for _ in range(2):
        assert run.sweep(world.config).was_read == ()
        assert note.is_file()
    work_dir = world.test_locations.work_dir
    files = {
        entry.header.folder_name: [d.rel_path for d in manifest.read(work_dir, dossier_id).files]
        for dossier_id, entry in manifest.stock(work_dir).items()
    }
    assert files == {
        "Projekte/4711 Halle": ["Brief.txt", "Plan/g.txt"],
        "Verwaltung": ["Unter/u.txt", "V.txt"],
    }


# === Loose files in open volumes =================================================================


def _open_volumes(world: World, *names: str, **project) -> list[Path]:
    """The volumes `names` (paths below the file store) without cases, next to that of the cases."""
    (world.test_locations.volume("Projekt") / "_volume_marker").rmdir()
    world.case("Projekt", "1001_Halle")
    volumes = [world.test_locations.file_store.joinpath(*name.split("/")) for name in names]
    for volume in volumes:
        volume.mkdir(parents=True, exist_ok=True)
    projects = {"type": "Projekt", "path": str(world.test_locations.volume("Projekt"))}
    own = [{"type": "Allgemein", "path": str(volume)} for volume in volumes]
    world.test_locations.config_change(
        {
            "machine": {"volumes": [projects, *own]},
            "storage": {
                "sources": [
                    _source("Projekt", **project),
                    {"type": "Allgemein", "only_text": True},
                ]
            },
        }
    )
    return volumes


def _write(folder: Path, *names: str) -> None:
    for name in names:
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"Inhalt von {name}\n", encoding="utf-8")


def _stock(world: World) -> dict[str, list[str]]:
    """Per free folder the paths of its files, from the manifests."""
    work_dir = world.test_locations.work_dir
    return {
        entry.header.folder_name: [d.rel_path for d in manifest.read(work_dir, dossier_id).files]
        for dossier_id, entry in manifest.stock(work_dir).items()
        if entry.header.dossier is None
    }


def test_loose_files_in_an_open_volume_become_one_more_free_folder(world):
    (volume,) = _open_volumes(world, "Austausch")
    _write(volume, "Preisliste.txt", "Notiz.txt", "Rechnungen/R1.txt")
    _write(volume, "Thumbs.db", "~$Brief.docx")

    assert len(run.sweep(world.config).was_read) == 3

    assert _stock(world) == {
        "Austausch (lose Dateien)": ["Notiz.txt", "Preisliste.txt"],
        "Rechnungen": ["R1.txt"],
    }
    unit = world.test_locations.memory / "Allgemein" / "Austausch (lose Dateien)"
    assert (unit / dossier_sheets.DOCUMENT_INDEX).is_file()
    assert run.sweep(world.config).was_read == ()
    assert run.poll(world.config).was_read == ()
    assert world.read("Austausch (lose Dateien)").outcome is run.Outcome.WAS_READ


def test_only_system_files_make_no_entry(world):
    (volume,) = _open_volumes(world, "Austausch")
    _write(volume, "Thumbs.db", "desktop.ini", ".DS_Store", "~$Brief.docx", "Rechnungen/R1.txt")
    run.sweep(world.config)
    assert list(_stock(world)) == ["Rechnungen"]


@pytest.mark.parametrize("without_number", ["omit", "general"])
def test_loose_files_next_to_cases_make_no_entry(world, without_number):
    (volume,) = _open_volumes(world, "Austausch", without_number=without_number)
    _write(volume, "Rechnungen/R1.txt")
    _write(world.test_locations.volume("Projekt"), "Lose.txt")
    run.sweep(world.config)
    assert list(_stock(world)) == ["Rechnungen"]


def test_loose_files_of_a_second_volume_are_named_only_after_it(world):
    first, second = _open_volumes(world, "Austausch", "Scans")
    _write(first, "Rechnungen/R1.txt")
    _write(second, "S1.txt", "Neu/S2.txt")
    run.sweep(world.config)
    assert _stock(world) == {
        "Rechnungen": ["R1.txt"],
        "Scans – Neu": ["S2.txt"],
        "Scans (lose Dateien)": ["S1.txt"],
    }


def _name_volumes(world: World, *names: str) -> None:
    """Gives the open volumes these names in the config."""
    projects, *own = world.test_locations.config_read()["machine"]["volumes"]
    named = [{**volume, "name": name} for volume, name in zip(own, names, strict=True)]
    world.test_locations.config_change({"machine": {"volumes": [projects, *named]}})


@pytest.mark.parametrize(
    "name, label",
    [
        ("P:", "P_"),
        ('Büro "Süd"?', "Büro _Süd__"),
        ("\\\\srv\\Daten", "__srv_Daten"),
        ("../x", ".._x"),
    ],
)
def test_volume_name_with_forbidden_characters_stops_no_run(world, name, label):
    first, second = _open_volumes(world, "Austausch", "Scans")
    _name_volumes(world, name, f"{name}2")
    _write(first, "Lose.txt", "Rechnungen/R1.txt")
    _write(second, "S1.txt", "Neu/S2.txt")

    result = run.sweep(world.config)

    assert result.outcome is run.Outcome.FINISHED, result.notice
    assert world.dossiers("Projekt") == ["1001_Halle"]
    assert _stock(world) == {
        f"{label} (lose Dateien)": ["Lose.txt"],
        "Rechnungen": ["R1.txt"],
        f"{label}2 – Neu": ["S2.txt"],
        f"{label}2 (lose Dateien)": ["S1.txt"],
    }
    assert run.sweep(world.config).was_read == ()


def test_the_volume_reported_as_second_is_the_one_skipped(world):
    """What `vbkb check` and the structure test say about equal names is what happens."""
    first, second, third = _open_volumes(world, "Offen", "Scans", "Neu", without_number="general")
    _name_volumes(world, "", "projekte", "Daten")
    projects = world.test_locations.volume("Projekt")
    _write(projects, "Vorlagen/P1.txt")
    _write(first, "Muster/M1.txt")
    _write(second, "Vorlagen/S1.txt", "Preise/S2.txt")
    _write(third, "Vorlagen/N1.txt")
    location, rules = locations.compose(world.round), world.round.value("storage.sources")
    volumes = [v for s in location.sources for v in s.volumes if v.type == s.type]

    run.sweep(world.config)

    (same,) = name_rule.same_label(volumes, rules)
    assert (same.volume.path, [v.path for v in same.folders]) == (second, [projects])
    assert _stock(world) == {
        f"{projects.name} – Vorlagen": ["P1.txt"],
        "projekte – Preise": ["S2.txt"],
        "Daten – Vorlagen": ["N1.txt"],
        "Muster": ["M1.txt"],
    }


def test_real_folder_with_the_name_of_the_entry_wins(world, caplog):
    (volume,) = _open_volumes(world, "Austausch")
    _write(volume, "Lose.txt", "Austausch (lose Dateien)/x.txt")
    with caplog.at_level(logging.WARNING):
        result = run.sweep(world.config)
    assert result.outcome is run.Outcome.FINISHED
    assert _stock(world) == {"Austausch (lose Dateien)": ["x.txt"]}
    assert any("FREE FOLDER DUPLICATE" in r.getMessage() for r in caplog.records)


def test_open_volume_inside_another_open_volume(world):
    _, inner = _open_volumes(world, "Daten", "Daten/Scans")
    _write(inner, "S1.txt", "Neu/S2.txt")
    run.sweep(world.config)
    assert _stock(world) == {
        "Scans": ["Neu/S2.txt", "S1.txt"],
        "Scans – Neu": ["S2.txt"],
        "Scans (lose Dateien)": ["S1.txt"],
    }


def test_new_subfolder_does_not_recognize_the_loose_files_again(world, monkeypatch):
    (volume,) = _open_volumes(world, "Austausch")
    _write(volume, "Notiz.txt", "Rechnungen/R1.txt")
    run.sweep(world.config)
    _write(volume, "Neu/N1.txt")
    read = []
    real = reader.read
    monkeypatch.setattr(
        reader, "read", lambda path, *a, **m: read.append(Path(path).name) or real(path, *a, **m)
    )

    run.sweep(world.config)

    assert read == ["N1.txt"]
    assert _stock(world)["Austausch (lose Dateien)"] == ["Notiz.txt"]


def test_volume_excluded_as_a_whole_makes_no_entry(world):
    (volume,) = _open_volumes(world, "Austausch")
    _write(volume, "Notiz.txt", "Rechnungen/R1.txt")
    world.test_locations.config_change(
        {
            "storage": {
                "sources": [
                    _source("Projekt"),
                    {"type": "Allgemein", "only_text": True, "exclude": ["**"]},
                ]
            }
        }
    )
    assert run.sweep(world.config).outcome is run.Outcome.FINISHED
    assert _stock(world) == {}


# === Lock, start check, config ===================================================================


def test_busy_lock_skips_without_nochmal(world):
    """ "Übersprungen", not "fertig mit null"; no
    "nochmal", no attempt, nothing in the system log. After release it runs as usual."""
    world.case("Projekt", "1001_Halle")
    lock = locks.take(world.lock_file())
    try:
        result = world.read("1001")
    finally:
        locks.release(lock)

    assert result.outcome is run.Outcome.OCCUPIED
    assert "Es läuft bereits ein Ingest-Prozess" in result.notice
    assert result.run is None
    assert world.once_more() == [] and world.attempts() == [] and world.events() == []
    assert world.dossiers("Projekt") == []

    assert world.read("1001").outcome is run.Outcome.WAS_READ


def test_failed_start_check_reads_nothing(world):
    """A volume is missing →
    nothing is read, the message names the volume; once it is back, the run goes ahead."""
    world.case("Projekt", "1001_Halle")
    quotes = world.test_locations.volume("Angebot")
    aside = quotes.with_name("Angebote-weg")
    quotes.rename(aside)

    result = world.read("1001")

    assert result.outcome is run.Outcome.IMPOSSIBLE
    assert f"Laufwerk Angebot: nicht erreichbar ({quotes})" in result.notice
    assert world.dossiers("Projekt") == []
    assert world.events() == [] and world.once_more() == []
    assert not locks.occupied(world.lock_file())

    aside.rename(quotes)
    assert world.read("1001").outcome is run.Outcome.WAS_READ


def test_failed_start_check_log_has_no_catalog_lines(world, caplog):
    """The log line names only the number of error lines, not their display text."""
    world.case("Projekt", "1001_Halle")
    quotes = world.test_locations.volume("Angebot")
    quotes.rename(quotes.with_name("Angebote-weg"))
    caplog.set_level(logging.ERROR)

    result = world.read("1001")

    assert "nicht erreichbar" in result.notice
    assert "Manual run not possible: start check failed (1 finding)" in caplog.text
    assert "nicht erreichbar" not in caplog.text


def test_config_missing(world):
    """Message "Die Anpassung fehlt"
    with the location; nothing read, no dossier anywhere."""
    world.case("Projekt", "1001_Halle")
    missing = world.test_locations.root / "gives_it_not" / "config.json"

    result = run.case(missing, "1001")

    assert result.outcome is run.Outcome.IMPOSSIBLE
    assert result.notice == f"The config is missing: {missing}"
    assert list(world.test_locations.memory.iterdir()) == []


@pytest.mark.parametrize(
    ("key", "extra"),
    [("memory", "vbkb check"), ("work_dir", "Run data never sits next to the code")],
)
def test_location_missing_in_the_config(world, key, extra, tmp_path, monkeypatch):
    """Without memory or work folder: the message names value and file; no dossier arises anywhere,
    not even here."""
    world.case("Projekt", "1001_Halle")
    world.test_locations.config_change({"machine": {key: ""}})
    here = tmp_path / "here"
    here.mkdir()
    monkeypatch.chdir(here)

    result = world.read("1001")

    assert result.outcome is run.Outcome.IMPOSSIBLE
    assert f"machine.{key}" in result.notice
    assert str(world.config) in result.notice
    assert extra in result.notice
    assert list(here.iterdir()) == []
    assert list(world.test_locations.memory.iterdir()) == []


# === Failing =====================================================================================


def _direct_read(world: World, rel_path: str, number: int) -> None:
    """Reads the case like a run by itself (without "nochmal"), in a run of its own."""
    round_ = world.round
    path = world.test_locations.volume("Projekt") / rel_path
    identifier = {o.name: o.identifier for o in file_store.subfolder(path.parent)}[rel_path]
    folder = dossier_assignment.Folder(
        type="Projekt", folder_name=rel_path, path=path, identifier=identifier
    )
    book = world.book()
    (assignment,) = dossier_assignment.assign([folder], round_=round_, book=book)
    items = case_read.list_files(folder, round_=round_)
    case_read.read(
        assignment, items, round_=round_, book=book, run=f"sweep-20300304T{number:06d}-a1b2c3"
    )


def test_given_up_case_is_reread_by_hand(world, monkeypatch):
    """Failed twice = given up; by hand it is tried
    anyway, the error comes in full with traceback; if it then succeeds, it is
    read. Nothing in the ledger is deleted."""
    world.case("Projekt", "1001_Halle")
    places.feed(
        monkeypatch, "vbkb.storage.manifest.write", error=RuntimeError("broken"), permanent=True
    )
    for number in (1, 2):
        with pytest.raises(RuntimeError):
            _direct_read(world, "1001_Halle", number)

    failed = world.read("1001")

    assert failed.outcome is run.Outcome.FAILED
    assert "broken" in failed.notice
    assert failed.error.startswith("Traceback (most recent call last):")
    assert "RuntimeError: broken" in failed.error
    assert world.events()[-1].text == failed.notice
    assert not locks.occupied(world.lock_file())

    monkeypatch.undo()
    succeeded = world.read("1001")

    assert succeeded.outcome is run.Outcome.WAS_READ
    assert succeeded.error is None
    assert [v.result for v in world.attempts()] == [domain.Result.ERROR] * 3 + [domain.Result.OK]
    assert len(world.once_more()) == 2


def test_read_error_when_listing_without_count_and_without_nochmal(world, monkeypatch, caplog):
    """Read error when listing → skipped, without counting; a "nochmal" without an
    attempt does not exist. The log line names the reason."""
    world.case("Projekt", "1001_Halle")
    places.feed(
        monkeypatch,
        "vbkb.storage.file_store.file_list",
        error=domain.Environment("Datenserver nicht lesbar: X (Zugriff verweigert)"),
    )

    result = world.read("1001")

    assert result.outcome is run.Outcome.FAILED
    assert "Zugriff verweigert" in result.notice
    assert result.error is None
    assert world.attempts() == [] and world.once_more() == []
    assert world.events()[-1].event is domain.Event.RUN_FINISH
    lines = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len([line for line in lines if "Zugriff verweigert" in line]) == 1


def test_run_impossible_mid_run_ends_the_run(world, monkeypatch):
    world.case("Projekt", "1001_Halle")
    places.feed(
        monkeypatch,
        "vbkb.tasks.case_read.read",
        error=domain.RunImpossible("Gedächtnis weg"),
    )

    result = world.read("1001")

    assert result.outcome is run.Outcome.IMPOSSIBLE
    assert result.notice == "Gedächtnis weg"
    end = world.events()[-1]
    assert (end.event, end.text) == (domain.Event.RUN_FINISH, "Gedächtnis weg")
    assert not locks.occupied(world.lock_file())


def test_crash_leaves_the_run_open_and_releases_the_lock(world, monkeypatch):
    """An abort (Ctrl+C, process dies) passes through; the run stays open in the system log."""
    world.case("Projekt", "1001_Halle")
    places.feed(monkeypatch, "vbkb.tasks.case_read.read")

    with pytest.raises(places.ProcessDies):
        world.read("1001")

    assert [e.event for e in world.events()] == [domain.Event.RUN_BEGIN]
    assert not locks.occupied(world.lock_file())


@pytest.mark.skipif(sys.platform != "win32", reason="Wachhalten gibt es nur unter Windows")
def test_machine_is_kept_awake_and_released_after_an_error(world, monkeypatch):
    world.case("Projekt", "1001_Halle")
    depth: list[int] = []
    places.feed(
        monkeypatch,
        "vbkb.tasks.case_read.read",
        error=RuntimeError("broken"),
        action=lambda: depth.append(processes.awake_depth()),
    )

    assert world.read("1001").outcome is run.Outcome.FAILED
    assert depth == [1]
    assert processes.awake_depth() == 0


def test_unreadable_collection_folder_yields_nothing(world, monkeypatch):
    """If a collection folder cannot be listed, it yields nothing in this run; the
    other cases are found."""
    world.case("Projekt", "Archiv 2022/300 Alt")
    world.case("Projekt", "1001_Halle")
    real = file_store.subfolder

    def subfolder(path):
        if Path(path).name == "Archiv 2022":
            raise domain.Environment(f"Datenserver nicht lesbar: {path} (Zugriff verweigert)")
        return real(path)

    monkeypatch.setattr(file_store, "subfolder", subfolder)

    assert world.read("300").outcome is run.Outcome.UNKNOWN
    assert world.read("1001").outcome is run.Outcome.WAS_READ


def test_lock_file_lies_under_running_in_the_work_dir(tmp_path):
    file = run.lock_file(tmp_path)
    assert file.parent == tmp_path / "running"
    assert file.name.endswith(".lock")
