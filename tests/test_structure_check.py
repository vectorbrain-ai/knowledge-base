"""Tests for `flows.structure_check`: the structure test end to end, on real folders.

What counts as what is checked by `test_structure_pattern.py`, the listing by
`test_file_store.py`; here is what the flow adds: the config, volumes that cannot be read, the
neighbours, and that the cases are the same as when reading in.
"""

import contextlib
import importlib
import json
import logging
import os
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

from tests.environment import access, places
from tests.environment import locations as test_locations
from vbkb.base import clock, processes
from vbkb.flows import run, structure_check
from vbkb.render import structure_report
from vbkb.rules import structure_pattern
from vbkb.storage import file_store, manifest, structure_folder

Kind = structure_pattern.Kind
FINISHED = structure_check.Outcome.FINISHED
IMPOSSIBLE = structure_check.Outcome.IMPOSSIBLE
REPORT = "report.json"
PROJECT = {"type": "Projekt", "number_pattern": test_locations.NUMBER_PATTERN}
GENERAL = {"type": "Allgemein", "only_text": True}


@pytest.fixture
def server(tmp_path: Path) -> Path:
    root = tmp_path / "server"
    root.mkdir()
    return root


def files(folder: Path, *rel_paths: str) -> Path:
    for rel_path in rel_paths:
        (folder / rel_path).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel_path).write_text("x\n", encoding="utf-8")
    return folder


def config(tmp_path: Path, sources: list, volumes: list, **more) -> Path:
    """Only data sources and volumes (type, path): no memory, work or log folder."""
    file = tmp_path / "config.json"
    entries = [{"type": kind, "path": str(path)} for kind, path in volumes]
    machine = {"volumes": entries, **more.pop("machine", {})}
    storage = {"sources": sources, **more.pop("storage", {})}
    values = {"language": "de", "machine": machine, "storage": storage, **more}
    file.write_text(json.dumps(values), encoding="utf-8")
    return file


def finished(config_: Path) -> structure_report.Checked:
    result = structure_check.running(config_, config_.with_name(REPORT))
    assert result.outcome is structure_check.Outcome.FINISHED, result.notice
    assert result.checked is not None
    return result.checked


def content(file: Path) -> dict:
    return json.loads(file.read_text(encoding="ascii"))


def found(result: structure_report.Checked) -> list[tuple[Kind, str, int]]:
    return [(f.kind, f.rel_path, f.files) for f in result.findings]


def junction(link: Path, target: Path) -> None:
    if sys.platform != "win32":
        pytest.skip("Junctions gibt es nur unter Windows")
    importlib.import_module("_winapi").CreateJunction(str(target), str(link))


def other_name(folder: Path, spelling: str) -> Path:
    """The same folder through the administrative share or with the prefix for long paths."""
    text = str(folder)
    if spelling == "share":
        other = Path(f"\\\\localhost\\{text[0]}${text[2:]}")
    else:
        other = Path(f"\\\\?\\{text}")
    if sys.platform != "win32" or not other.is_dir():
        pytest.skip(f"Diese Schreibweise kennt der Rechner nicht: {spelling}")
    return other


# --- Config -------------------------------------------------------------------------------------


def test_sources_and_volumes_suffice_and_only_the_report_is_created(tmp_path, server):
    files(server / "Projekte", "1001_Halle/a.txt", "1001_Halle/Plan/b.txt", "lose.txt")
    file = config(tmp_path, [PROJECT], [("Projekt", server / "Projekte")])
    before = sorted(tmp_path.rglob("*"))

    result = finished(file)

    assert (result.account.cases, result.account.case_files) == (1, 2)
    assert found(result) == [(Kind.LOOSE_FILES, "", 1)]
    assert result.unreadable == ()
    assert sorted(tmp_path.rglob("*")) == sorted([*before, tmp_path / REPORT])


@pytest.mark.parametrize("sources, kinds", [([PROJECT], []), ([], ["Projekt"]), ([], [])])
def test_without_volume_or_source_impossible(tmp_path, server, sources, kinds):
    file = config(tmp_path, sources, [(kind, server) for kind in kinds])

    result = structure_check.running(file)

    assert result.outcome is IMPOSSIBLE
    assert "Datenquelle" in result.notice and str(file) in result.notice
    assert result.checked is None


def test_config_missing_or_volume_path_incomplete_impossible(tmp_path):
    assert structure_check.running(tmp_path / "weg.json").outcome is IMPOSSIBLE

    result = structure_check.running(config(tmp_path, [PROJECT], [("Projekt", "Projekte")]))

    assert result.outcome is IMPOSSIBLE
    assert "machine.volumes[0].path" in result.notice


def test_volume_of_an_unknown_type_is_not_silently_missing(tmp_path, server):
    """Reading in passes it over: everything in it would be missing."""
    files(server / "Projekte", "1001_Halle/a.txt")
    files(server / "Extra", "Mappe/b.txt")
    volumes = [("Projekt", server / "Projekte"), ("Projekte", server / "Extra")]

    result = finished(config(tmp_path, [PROJECT], volumes))

    assert found(result) == [(Kind.UNKNOWN_FOLDER, "Mappe", 1)]


# --- Where the full report goes -----------------------------------------------------------------


@pytest.fixture
def one_volume(tmp_path, server):
    """The config with one volume, and with these locations of the program."""
    volume = files(server / "Projekte", "1001_Halle/a.txt", "lose.txt")
    return lambda **machine: config(tmp_path, [PROJECT], [("Projekt", volume)], machine=machine)


def refused(config_: Path, report: Path | None, monkeypatch) -> str:
    """The sentence of a test that ends before anything is listed."""
    with monkeypatch.context() as patch:
        places.trap(patch, "vbkb.storage.file_store.names")
        result = structure_check.running(config_, report)
    assert (result.outcome, result.checked) == (IMPOSSIBLE, None)
    return result.notice


def test_report_goes_into_the_work_folder_and_overwrites_nothing(tmp_path, one_volume):
    work = tmp_path / "work"
    work.mkdir()
    config_ = one_volume(work_dir=str(work))

    first = structure_check.running(config_)
    (file,) = (work / "structure").iterdir()
    before = file.read_bytes()
    second = structure_check.running(config_)

    assert [entry.name for entry in work.iterdir()] == ["structure"]
    other = file.with_name(f"{file.stem}_2.json")
    assert sorted((work / "structure").iterdir()) == sorted([file, other])
    assert file.read_bytes() == before
    assert first.notice.endswith(str(file)) and second.notice.endswith(str(other))
    assert first.notice.startswith(structure_report.short(first.checked))
    assert content(file) == content(other)
    assert content(file)["findings"][0]["file_names"] == ["lose.txt"]


def test_named_report_leaves_the_work_folder_alone(tmp_path, one_volume):
    work = tmp_path / "work"
    work.mkdir()

    finished(one_volume(work_dir=str(work)))

    assert list(work.iterdir()) == []
    assert content(tmp_path / REPORT)["account"]["cases"] == 1


@pytest.mark.parametrize("work_dir", ["", "work", "{tmp_path}/work"])
def test_without_work_folder_the_place_must_be_named(tmp_path, one_volume, monkeypatch, work_dir):
    """Not entered, no full path, or not there: the folder itself is never created."""
    config_ = one_volume(work_dir=work_dir.format(tmp_path=tmp_path.as_posix()))

    assert "--report" in refused(config_, None, monkeypatch)
    assert not (tmp_path / "work").exists()


def test_report_never_overwrites_and_needs_its_folder(tmp_path, one_volume, monkeypatch):
    mine = files(tmp_path, "mine.json") / "mine.json"

    assert str(mine) in refused(one_volume(), mine, monkeypatch)
    assert str(tmp_path / "weg") in refused(one_volume(), tmp_path / "weg" / "x.json", monkeypatch)
    assert mine.read_text(encoding="utf-8") == "x\n"
    assert not (tmp_path / "weg").exists()


@pytest.mark.parametrize("place", ["memory/Projekt", "server/Projekte/1001_Halle", "way"])
def test_report_never_into_memory_or_volume(tmp_path, server, one_volume, monkeypatch, place):
    (tmp_path / "memory" / "Projekt").mkdir(parents=True)
    config_ = one_volume(memory=str(tmp_path / "memory"))
    if place == "way":
        junction(tmp_path / "way", server / "Projekte")

    report = tmp_path / place / "x.json"

    assert str(report) in refused(config_, report, monkeypatch)
    assert not report.exists()


def test_report_never_into_a_volume_without_a_data_source(tmp_path, server, monkeypatch):
    volume = files(server / "Projekte", "1001_Halle/a.txt")
    extra = files(server / "Extra", "Mappe/b.txt")
    config_ = config(tmp_path, [PROJECT], [("Projekt", volume), ("Fotos", extra)])

    report = extra / "Mappe" / "x.json"

    assert str(report) in refused(config_, report, monkeypatch)
    assert not report.exists()


@pytest.mark.parametrize("place", ["memory/Projekt", "server/Projekte/1001_Halle"])
@pytest.mark.parametrize("spelling", ["share", "prefix"])
def test_report_never_there_under_another_name(tmp_path, one_volume, monkeypatch, place, spelling):
    """The same folder, although the text of the path is a different one."""
    (tmp_path / "memory" / "Projekt").mkdir(parents=True)
    config_ = one_volume(memory=str(tmp_path / "memory"))
    folder = other_name(tmp_path / place, spelling)

    assert str(folder) in refused(config_, folder / "x.json", monkeypatch)
    assert not (tmp_path / place / "x.json").exists()


def test_report_next_to_a_volume_under_another_name_is_allowed(tmp_path, one_volume):
    report = other_name(tmp_path, "prefix") / REPORT

    assert structure_check.running(one_volume(), report).outcome is FINISHED
    assert (tmp_path / REPORT).is_file()


def test_unreachable_volume_does_not_stop_the_check_of_the_place(tmp_path, server, monkeypatch):
    """Neither the call nor the comparison with the volumes after it."""
    volume = files(server / "Projekte", "1001_Halle/a.txt")
    config_ = config(tmp_path, [PROJECT], [("Projekt", server / "weg"), ("Projekt", volume)])

    assert structure_check.running(config_, tmp_path / REPORT).outcome is FINISHED
    assert "x.json" in refused(config_, volume / "x.json", monkeypatch)


def test_work_folder_without_place_for_the_report_is_noticed_first(
    tmp_path, one_volume, monkeypatch
):
    work = files(tmp_path / "work", "structure")

    notice = refused(one_volume(work_dir=str(work)), None, monkeypatch)

    assert str(work / "structure") in notice and "--report" in notice


def test_folder_not_writable_is_noticed_first(tmp_path, one_volume, monkeypatch):
    folder = tmp_path / "locked"
    folder.mkdir()
    work = tmp_path / "work"
    (work / "structure").mkdir(parents=True)

    with access.not_writable(folder), access.not_writable(work / "structure"):
        named = refused(one_volume(), folder / "x.json", monkeypatch)
        default = refused(one_volume(work_dir=str(work)), None, monkeypatch)

    assert str(folder / "x.json") in named and "--report" in named
    assert str(work / "structure") in default
    assert list(folder.iterdir()) == list((work / "structure").iterdir()) == []


def test_report_not_writable_the_short_one_remains(tmp_path, one_volume, monkeypatch):
    def full_disk(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(structure_folder, "write_to", full_disk)

    result = structure_check.running(one_volume(), tmp_path / REPORT)

    assert result.outcome is structure_check.Outcome.FINISHED
    assert result.notice.startswith(structure_report.short(result.checked))
    last = result.notice.splitlines()[-1]
    assert "No space left on device" in last and str(tmp_path / REPORT) in last


def test_work_folder_full_names_the_folder(tmp_path, one_volume, monkeypatch):
    def full_disk(*_):
        raise OSError(28, "No space left on device")

    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setattr(structure_folder, "write", full_disk)

    result = structure_check.running(one_volume(work_dir=str(work)))

    assert str(work / "structure") in result.notice.splitlines()[-1]


def test_comparison_uses_the_words_of_the_config(tmp_path, server):
    volume = files(server / "Projekte", "1001_Entwurf/a.txt", "1002_Muster/b.txt")
    words = {"structure": {"template_words": ["entwurf"]}}

    result = finished(config(tmp_path, [PROJECT], [("Projekt", volume)], **words))

    assert found(result) == [(Kind.NO_CASE, "1001_Entwurf", 1)]


def test_payroll_folder_in_a_case_is_not_reported(tmp_path, server):
    """What must not be read is excluded or locked by whoever sets it up."""
    volume = files(server / "Projekte", "1001_Halle/Lohnabrechnungen/a.txt", "1002_Kita/b.txt")

    result = finished(config(tmp_path, [PROJECT], [("Projekt", volume)]))

    assert found(result) == []
    assert result.account.case_files == 2


# --- By the interval ----------------------------------------------------------------------------


@pytest.fixture
def holds(monkeypatch) -> list[str]:
    """What happened in which order: taking and releasing the awake hold, listing a volume."""
    events = []

    @contextlib.contextmanager
    def held():
        events.append("take")
        yield
        events.append("release")

    names = file_store.names

    def listed(*args, **more):
        events.append("list")
        return names(*args, **more)

    monkeypatch.setattr(processes, "awake_held", held)
    monkeypatch.setattr(file_store, "names", listed)
    return events


def by_interval(tmp_path: Path, server: Path, today: str, monkeypatch, **structure) -> Path:
    """A config with a work folder and the check switched on; the clock stands at `today`."""
    monkeypatch.setattr(clock, "now", lambda: datetime.fromisoformat(f"{today}T05:45:00"))
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    files(server / "Projekte", "1001_Halle/a.txt")
    return config(
        tmp_path,
        [PROJECT],
        [("Projekt", server / "Projekte")],
        machine={"work_dir": str(work_dir)},
        structure={"check_enabled": True, **structure},
    )


def reports(tmp_path: Path) -> list[str]:
    return sorted(file.name for file in (tmp_path / "work" / "structure").glob("*"))


def test_when_due_and_switched_off_nothing_happens(tmp_path, server, monkeypatch, holds):
    file = by_interval(tmp_path, server, "2026-12-31", monkeypatch, check_enabled=False)

    result = structure_check.running(file, when_due=True)

    assert result.outcome is structure_check.Outcome.NOT_DUE
    assert result.notice and "\n" not in result.notice
    assert (reports(tmp_path), holds) == ([], [])


def test_switched_off_needs_no_volume_and_no_folder(tmp_path):
    """The task is always there, also where nothing is set up yet."""
    result = structure_check.running(config(tmp_path, [], []), when_due=True)

    assert result.outcome is structure_check.Outcome.NOT_DUE


def test_when_due_runs_only_after_the_interval(tmp_path, server, monkeypatch, holds):
    file = by_interval(tmp_path, server, "2026-12-30", monkeypatch, check_every_days=7)
    files(tmp_path / "work" / "structure", "Structure_2026-12-24.json")

    result = structure_check.running(file, when_due=True)

    assert result.outcome is structure_check.Outcome.NOT_DUE
    assert "2026-12-24" in result.notice and "\n" not in result.notice
    assert (reports(tmp_path), holds) == (["Structure_2026-12-24.json"], [])

    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 31, 5, 45))

    assert structure_check.running(file, when_due=True).outcome is FINISHED
    assert reports(tmp_path) == ["Structure_2026-12-24.json", "Structure_2026-12-31.json"]


def test_when_due_keeps_the_computer_awake_by_hand_not(tmp_path, server, monkeypatch, holds):
    file = by_interval(tmp_path, server, "2026-12-31", monkeypatch)

    assert structure_check.running(file, when_due=True).outcome is FINISHED
    assert (holds[0], holds[-1]) == ("take", "release")
    assert "list" in holds

    holds.clear()
    assert structure_check.running(file).outcome is FINISHED
    assert holds and set(holds) == {"list"}


def test_when_due_names_nothing_from_the_sources(tmp_path, server, monkeypatch, caplog):
    """The output of a task ends in a log: only by hand does the short report go there."""
    file = by_interval(tmp_path, server, "2026-12-31", monkeypatch)
    volume = files(server / "Projekte", "Geheim/b.txt", "Streng.txt")
    files(server / "Nachbar", "c.txt")

    with caplog.at_level(logging.DEBUG), access.locked(volume / "Geheim"):
        result = structure_check.running(file, when_due=True)

    assert result.outcome is FINISHED
    report = tmp_path / "work" / "structure" / "Structure_2026-12-31.json"
    assert str(report) in result.notice and "\n" not in result.notice
    for name in ("Halle", "Geheim", "Streng", "Nachbar", "Projekte"):
        assert name not in result.notice + caplog.text


@pytest.mark.parametrize(
    "more",
    [
        {"volumes": [{"type": "Projekt", "path": "Geheim"}]},  # not a full path
        {"volumes": [{"type": "Projekt", "path": ["Geheim"]}]},  # wrong type
    ],
)
def test_when_due_with_a_wrong_config_quotes_no_value(tmp_path, more):
    machine = {"work_dir": str(tmp_path), **more}
    file = config(tmp_path, [PROJECT], [], machine=machine, structure={"check_enabled": True})

    result = structure_check.running(file, when_due=True)

    assert result.outcome is IMPOSSIBLE
    assert str(file) in result.notice and "\n" not in result.notice
    assert "Geheim" not in result.notice


@pytest.mark.parametrize("names", [None, (), ("lose.txt",)])  # missing, empty, no subfolders
@pytest.mark.parametrize("sources", [[PROJECT], [PROJECT, {**PROJECT, "type": "Geheim"}]])
def test_when_due_a_volume_out_of_reach_ends_before_the_others_are_listed(
    tmp_path, server, monkeypatch, names, sources
):
    """No report: the check would rest for the whole interval after one that says nothing."""
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 31, 5, 45))
    (tmp_path / "work").mkdir()
    files(server / "Projekte", "1001_Halle/a.txt")
    gone = server / "Fort"
    if names is not None:
        gone.mkdir()
        files(gone, *names)
    file = config(
        tmp_path,
        sources,
        [("Projekt", server / "Projekte"), (sources[-1]["type"], gone)],
        machine={"work_dir": str(tmp_path / "work")},
        structure={"check_enabled": True},
    )
    listed = []
    all_names = file_store.names

    def recorded(*args, **more):
        for entry in all_names(*args, **more):
            listed.append(entry.rel_path)
            yield entry

    monkeypatch.setattr(file_store, "names", recorded)

    result = structure_check.running(file, when_due=True)

    assert (result.outcome, result.checked) == (IMPOSSIBLE, None)
    assert result.notice and "\n" not in result.notice
    for name in ("Fort", "Projekte", str(server)):
        assert name not in result.notice
    assert not any(listed)  # at most the top of a volume, never a folder in it
    assert reports(tmp_path) == []

    files(gone, "1002_Tor/b.txt")
    assert structure_check.running(file, when_due=True).outcome is FINISHED
    assert len(reports(tmp_path)) == 1


def test_when_due_report_not_written_is_impossible(tmp_path, server, monkeypatch):
    def full_disk(*_):
        raise OSError(28, "No space left on device")

    file = by_interval(tmp_path, server, "2026-12-31", monkeypatch)
    monkeypatch.setattr(structure_folder, "write", full_disk)

    result = structure_check.running(file, when_due=True)

    assert result.outcome is IMPOSSIBLE
    assert "No space left on device" in result.notice and "\n" not in result.notice
    assert "fertig" not in result.notice
    assert structure_check.running(file).outcome is FINISHED  # by hand the short report remains


def test_when_due_a_program_error_quotes_no_name(tmp_path, server, monkeypatch, caplog):
    file = by_interval(tmp_path, server, "2026-12-31", monkeypatch)

    def broken(*args, **more):
        raise ValueError("Geheim")

    monkeypatch.setattr(structure_pattern, "learn", broken)

    result = structure_check.running(file, when_due=True)

    assert result.outcome is IMPOSSIBLE
    assert "ValueError" in caplog.text
    assert "Geheim" not in result.notice + caplog.text
    with pytest.raises(ValueError):
        structure_check.running(file)


def test_by_hand_always_runs(tmp_path, server, monkeypatch):
    file = by_interval(tmp_path, server, "2026-12-31", monkeypatch, check_enabled=False)
    files(tmp_path / "work" / "structure", "Structure_2026-12-31.json")

    assert structure_check.running(file).outcome is FINISHED
    assert reports(tmp_path) == ["Structure_2026-12-31.json", "Structure_2026-12-31_2.json"]


def test_day_of_the_newest_report(tmp_path):
    today = date(2026, 12, 31)
    assert structure_folder.newest(tmp_path, today) is None  # the folder is missing

    folder = tmp_path / "structure"
    files(
        folder,
        "Structure_2027-01-01.json",  # in the future
        "Structure_2026-12-32.json",  # no day
        "Structure_2026-12-30.json.1a2b3c4d",  # left over from the probe
        "Structure.json",
        "x_Structure_2026-12-30.json",
    )
    (folder / "Structure_2026-12-29.json").mkdir()
    assert structure_folder.newest(tmp_path, today) is None

    files(folder, "Structure_2026-11-05.json", "Structure_2026-12-01_12.json")
    assert structure_folder.newest(tmp_path, today) == date(2026, 12, 1)

    files(folder, "Structure_2026-12-31.json")
    assert structure_folder.newest(tmp_path, today) == today


def test_a_link_with_the_name_of_a_report_is_none(tmp_path, monkeypatch):
    """The entry is simulated: not everyone may create a link under Windows."""

    class Link:
        name = "Structure_2026-12-30.json"

        def is_file(self, *, follow_symlinks=True):
            return follow_symlinks

    monkeypatch.setattr(os, "scandir", lambda _: contextlib.nullcontext([Link()]))
    assert structure_folder.newest(tmp_path, date(2026, 12, 31)) is None


# --- Not readable -------------------------------------------------------------------------------


def test_volume_not_reachable_the_others_are_reported(tmp_path, server):
    files(server / "Projekte", "1001_Halle/a.txt", "lose.txt")
    volumes = [("Allgemein", server / "weg"), ("Projekt", server / "Projekte")]

    result = finished(config(tmp_path, [PROJECT, GENERAL], volumes))

    ((path, reason),) = result.unreadable
    assert path == server / "weg"
    assert reason and str(server) not in reason
    assert result.account.cases == 1
    assert found(result) == [(Kind.LOOSE_FILES, "", 1)]


@pytest.mark.parametrize(
    "kind, names, reason",
    [
        ("Allgemein", ("Thumbs.db", "Desktop.ini"), "leer"),
        ("Allgemein", ("Desktop.ini", "lose.txt"), None),
        ("Projekt", ("Desktop.ini",), "enthält keine Unterordner"),
        ("Projekt", ("lose.txt",), "enthält keine Unterordner"),
    ],
)
def test_volume_without_content_counts_as_not_reachable(tmp_path, server, kind, names, reason):
    """As in the start check: probably not mounted."""
    volume = files(server / "Ablage", *names)

    result = finished(config(tmp_path, [PROJECT, GENERAL], [(kind, volume)]))

    assert result.unreadable == (((volume, reason),) if reason else ())
    assert result.findings == ()
    assert result.account.free_files == (0 if reason else 1)


def test_unreadable_folder_is_named_and_the_rest_counts(tmp_path, server):
    volume = files(server / "Projekte", "1001_Halle/a.txt", "1001_Halle/Plan/b.txt", "1002_X/c.txt")
    file = config(tmp_path, [PROJECT], [("Projekt", volume)])

    with access.locked(volume / "1001_Halle" / "Plan"):
        result = finished(file)

    ((path, reason),) = result.unreadable
    assert path == volume / "1001_Halle" / "Plan"
    assert reason
    assert (result.account.cases, result.account.case_files) == (2, 2)


def test_junction_is_named_as_a_link_and_not_checked(tmp_path, server):
    """As a case it still is one, like when reading in; its files are unknown."""
    volume = files(server / "Projekte", "1001_Halle/a.txt")
    target = files(tmp_path / "Ziel", "b.txt")
    junction(volume / "1002_Kita", target)
    junction(volume / "1001_Halle" / "Kreis", volume)

    result = finished(config(tmp_path, [PROJECT], [("Projekt", volume)]))

    assert dict(result.unreadable) == {
        volume / "1002_Kita": "Verknüpfung, nicht geprüft",
        volume / "1001_Halle" / "Kreis": "Verknüpfung, nicht geprüft",
    }
    assert (result.account.cases, result.account.case_files) == (2, 1)
    assert found(result) == []


def test_same_folder_in_two_volumes_is_named_once(tmp_path, server):
    volume = files(server / "Projekte", "1001_Halle/a.txt", "1002_X/b.txt")
    file = config(tmp_path, [PROJECT, GENERAL], [("Projekt", volume), ("Allgemein", volume)])

    with access.locked(volume / "1002_X"):
        result = finished(file)

    assert [path for path, _ in result.unreadable] == [volume / "1002_X"]


# --- What counts --------------------------------------------------------------------------------


def test_only_free_folders_only_the_account(tmp_path, server):
    volume = files(server / "Allgemein", "Vorlagen/a.txt", "Normen/b.txt", "lose.txt")

    result = finished(config(tmp_path, [GENERAL], [("Allgemein", volume)]))

    assert result.findings == ()
    assert result.account.cases == 0
    assert (result.account.free_folders, result.account.free_files) == (3, 3)


def test_volume_with_general_folders_is_listed_once(tmp_path, server):
    """The source of the free folders reads this volume too; its cases are not read twice."""
    volume = files(server / "Projekte", "1001_Halle/a.txt", "Formulare/b.txt")
    general = files(server / "Allgemein", "Vorlagen/c.txt")
    sources = [{**PROJECT, "without_number": "general"}, GENERAL]
    volumes = [("Projekt", volume), ("Allgemein", general)]

    result = finished(config(tmp_path, sources, volumes))

    assert result.findings == ()
    assert (result.account.cases, result.account.case_files) == (1, 1)
    assert (result.account.free_folders, result.account.free_files) == (2, 2)


def test_ignored_names_do_not_count(tmp_path, server):
    """Reading in leaves out `Desktop.ini` and `Thumbs.db` only as loose files, not in a case; the
    list here replaces the default one, which names `thumbs.db`."""
    names = ("a.txt", "_Notes.md", "Desktop.ini", "Thumbs.db", "~$a.docx", "Liste.tmp")
    volume = files(server / "Projekte", *names, *(f"1001_Halle/{name}" for name in names))
    read = {"ignore_file_names": ["liste.TMP"]}

    result = finished(config(tmp_path, [PROJECT], [("Projekt", volume)], read=read))

    assert (result.account.case_files, result.account.loose_files) == (3, 1)


def test_excluded_and_locked_folders_are_not_entered(tmp_path, server):
    volume = files(server / "Projekte", "1001_Halle/Privat/a.txt", "1002_X/b.txt", "1003_Y/c.txt")
    lock = {"type": "Projekt", "identifier": str((volume / "1002_X").stat().st_ino)}
    source = {**PROJECT, "exclude": ["*/Privat"]}
    file = config(tmp_path, [source], [("Projekt", volume)], storage={"blocklist": [lock]})

    with access.locked(volume / "1001_Halle" / "Privat"):
        result = finished(file)

    assert result.unreadable == ()
    # An excluded folder in a case is part of the case, only the locked case is left out.
    assert (result.account.outside_folders, result.account.case_files) == (1, 1)


def test_loose_files_of_a_locked_volume_do_not_count(tmp_path, server):
    """Reading in leaves them out too, but goes on with the folders."""
    volume = files(server / "Allgemein", "lose.txt", "Vorlagen/a.txt")
    lock = {"type": "Allgemein", "identifier": str(volume.stat().st_ino)}
    blocklist = {"blocklist": [lock]}

    result = finished(config(tmp_path, [GENERAL], [("Allgemein", volume)], storage=blocklist))

    assert (result.account.free_folders, result.account.free_files) == (1, 1)
    assert result.unreadable == ()


def test_same_cases_as_when_reading_in(tmp_path):
    """Every folder has its own power of two as number of files: the same sum is the same
    folders. Files of the operating system count only in cases and free folders."""
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={
            "machine": {"tesseract": "", "pdftotext": "", "soffice": "", "tar": ""},
            "ai": {"connector": ""},
        },
        example=False,
    )
    general = location.file_store / "Allgemein"
    values = location.config_read()
    values["storage"]["sources"][0].update(
        without_number="general",
        exclude=["*/Privat", "9999_Weg"],
        collection_folder=[
            {"pattern": r"Archiv (?P<year>\d{4})", "depth": 1, "starting_at_year": 2019}
        ],
    )
    values["storage"]["sources"].append(GENERAL)
    values["machine"]["volumes"].append({"type": "Allgemein", "path": str(general)})
    location.config_write(values)
    projects, quotes = location.volume("Projekt"), location.volume("Angebot")
    for volume in (projects, quotes):
        (volume / "_volume_marker").rmdir()
    read = {
        projects / "4711_Halle": 1,
        projects / "Archiv 2020" / "4700_Alt": 2,
        quotes / "5001_Kita": 4,
        projects / "Formulare": 8,
        general / "Vorlagen": 16,
        general: 32,
    }
    not_read = {
        projects / "Archiv 2015" / "4600_Uralt": 64,
        quotes / "Ohne Nummer": 128,
        projects / "9999_Weg": 3,
        projects / "4711_Halle" / "Privat": 3,
    }
    for folder, count in {**read, **not_read}.items():
        names = [f"{number}.txt" for number in range(count)]
        if folder in read and folder != general:
            names[:2] = ["desktop.ini", "Plan/.DS_Store"][:count]
        else:
            names += ["desktop.ini", ".DS_Store"]
        files(folder, *names)
    files(projects, "desktop.ini")

    account = finished(location.config).account
    assert run.poll(location.config).outcome is run.Outcome.FINISHED
    stock = list(manifest.stock(location.work_dir).values())
    cases = [card.file_count for card in stock if card.header.dossier is not None]
    free = [card.file_count for card in stock if card.header.dossier is None]

    assert (sorted(cases), sorted(free)) == ([1, 2, 4], [8, 16, 32])
    assert (account.cases, account.case_files) == (len(cases), sum(cases))
    assert (account.free_folders, account.free_files) == (len(free), sum(free))
    assert (account.outside_files, account.unknown_files) == (64, 128)
    assert account.loose_files == 0


# --- Volumes with the same name -----------------------------------------------------------------


def verdict(config_: Path) -> str:
    return content(config_.with_name(REPORT))["verdict"]


def test_loose_files_of_two_volumes_with_the_same_name(tmp_path, server):
    first = files(server / "alt" / "Daten", "a.txt", "Preise/b.txt")
    second = files(server / "neu" / "Daten", "c.txt", "d.txt", "Preise/e.txt")
    file = config(tmp_path, [GENERAL], [("Allgemein", first), ("Allgemein", second)])

    result = finished(file)

    # Only the folders of the second one carry the name of the volume: they are read.
    assert found(result) == [(Kind.SAME_NAME, "", 2)]
    assert (result.findings[0].volume, result.findings[0].others) == (second, (first,))
    assert (result.account.free_files, result.account.loose_files) == (3, 2)
    assert verdict(file) == "open"
    assert "Würde fehlen" in structure_report.short(result)


@pytest.mark.parametrize("folder, missing", [("vorlagen", 2), ("Muster", 0)])
def test_folders_of_two_volumes_with_the_same_name(tmp_path, server, folder, missing):
    """Without a folder in both nothing is missing yet, but the name is to be looked at."""
    building = files(server / "Bau" / "Projekte", "1001_Halle/a.txt", "Vorlagen/a.txt")
    service = files(server / "Service" / "Projekte", f"{folder}/b.txt", f"{folder}/Alt/c.txt")
    sources = [{**PROJECT, "without_number": "general"}, GENERAL]
    sources.insert(1, {**sources[0], "type": "Service"})
    file = config(tmp_path, sources, [("Service", service), ("Projekt", building)])

    result = finished(file)

    assert found(result) == [(Kind.SAME_NAME, "", missing)]
    assert result.findings[0].volume == service
    assert (result.account.free_files, result.account.unknown_files) == (3 - missing, missing)
    assert verdict(file) == ("open" if missing else "explained")
    assert ("Würde fehlen" in structure_report.short(result)) == bool(missing)


# --- Neighbours and log -------------------------------------------------------------------------


def test_neighbours_are_named_but_not_entered(tmp_path, server):
    volume = files(server / "Projekte", "1001_Halle/a.txt")
    files(server / "Archiv", "Tief/b.txt", "c.txt")
    files(server, "lose.txt")
    file = config(tmp_path, [PROJECT], [("Projekt", volume)])

    with access.locked(server / "Archiv"):
        result = finished(file)

    assert found(result) == [(Kind.NOT_GIVEN, "Archiv", 0)]
    assert result.findings[0].volume == server
    assert result.unreadable == ()


def test_neighbours_without_own_locations_and_system_folders(tmp_path, server):
    volume = files(server / "Projekte", "1001_Halle/a.txt")
    for name in ("Wissen/Akten", "log", "$RECYCLE.BIN", "System Volume Information", "Archiv"):
        (server / name).mkdir(parents=True)
    machine = {"memory": str(server / "Wissen" / "Akten"), "log_folder": str(server / "log")}

    result = finished(config(tmp_path, [PROJECT], [("Projekt", volume)], machine=machine))

    assert found(result) == [(Kind.NOT_GIVEN, "Archiv", 0)]


def test_unreadable_folder_above_a_volume_changes_nothing(tmp_path, server):
    volume = files(server / "Projekte", "1001_Halle/a.txt")
    file = config(tmp_path, [PROJECT], [("Projekt", volume)])

    with access.not_listable(server):
        result = finished(file)

    assert result.findings == () and result.unreadable == ()
    assert result.account.cases == 1


def test_no_folder_name_in_the_log(tmp_path, server, caplog):
    volume = files(server / "Projekte", "1001_Halle/a.txt", "Geheim/b.txt", "Streng.txt")
    files(server / "Nachbar", "c.txt")
    file = config(tmp_path, [PROJECT], [("Projekt", volume), ("Projekt", server / "Fort")])

    with caplog.at_level(logging.DEBUG), access.locked(volume / "Geheim"):
        finished(file)

    for name in ("Halle", "Geheim", "Streng", "Nachbar", "Fort"):
        assert name not in caplog.text
