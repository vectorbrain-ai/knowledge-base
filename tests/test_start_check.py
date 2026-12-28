"""Tests for `tasks.start_check`: memory, work dir, log dir, ledger, volumes."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from tests.environment import access
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.config import locations, settings
from vbkb.render import wording
from vbkb.storage import ledger
from vbkb.tasks import start_check


@pytest.fixture
def open_ones_ledgers():
    """Closes every connection after the test that the check has opened."""
    folder: list[Path] = []
    yield folder
    for log_folder in folder:
        if (log_folder / ledger.FILE_NAME).is_file():
            try:
                ledger.close(ledger.open_ledger(log_folder))
            except ledger.NotReadable:
                pass


def _ready(tmp_path, open_ones_ledgers, config=None):
    test = test_locations.fresh_locations(tmp_path, config=config, example=False)
    open_ones_ledgers.append(test.log_folder)
    return test, locations.compose(settings.for_round(settings.start(test.config)))


def _content(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*"))


def _three_sources(tmp_path):
    """Quote, project (folder without number → general), General with two volumes; the
    project volume is thereby used by two sources."""
    for name in ("A", "P", "V", "T"):
        (tmp_path / name / "folder").mkdir(parents=True)
    return {
        "machine": {
            "volumes": [
                {"type": "Angebot", "path": str(tmp_path / "A")},
                {"type": "Projekt", "path": str(tmp_path / "P")},
                {"type": "Allgemein", "path": str(tmp_path / "V")},
                {"type": "Allgemein", "path": str(tmp_path / "T"), "name": "Technik"},
            ]
        },
        "storage": {
            "sources": [
                {"type": "Angebot", "dossier_folder": "Angebote"},
                {"type": "Projekt", "without_number": "general"},
                {"type": "Allgemein", "only_text": True, "key_prefix": "AL-"},
            ]
        },
    }


def _system_text(line: str, beginning: str) -> str:
    assert line.startswith(beginning), line
    remainder = line[len(beginning) :]
    assert remainder.startswith(" — "), line
    assert remainder[3:].strip(), line
    return remainder[3:]


# --- Passed ----------------------------------------------------------------------------------


def test_passed_without_leftovers(tmp_path, open_ones_ledgers):
    """Everything reachable and writable — no error, no test file is left behind."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    (test.memory / "Projekte").mkdir()
    beforehand = _content(test.memory), _content(test.work_dir)
    assert start_check.check(location) == ()
    assert (_content(test.memory), _content(test.work_dir)) == beforehand
    assert (test.log_folder / ledger.FILE_NAME).is_file()


def test_require_passes_without_exception(tmp_path, open_ones_ledgers):
    _, location = _ready(tmp_path, open_ones_ledgers)
    start_check.require(location)


# --- Company memory --------------------------------------------------------------------------


@pytest.mark.parametrize("volumes", [True, False])
def test_memory_gone(tmp_path, open_ones_ledgers, volumes):
    """Memory not reachable — one error with path and the reason of the system; no
    folder of the memory arises. The AI fails on it just the same."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    with access.rel_path(test.memory):
        (line,) = start_check.check(location, volumes=volumes)
        assert not test.memory.exists()
    _system_text(line, f"Gedächtnis: nicht erreichbar ({test.memory})")


def test_memory_is_not_a_folder(tmp_path, open_ones_ledgers):
    test, location = _ready(tmp_path, open_ones_ledgers)
    test.memory.rmdir()
    test.memory.write_text("kein Ordner", encoding="utf-8")
    (line,) = start_check.check(location)
    assert line == f"Gedächtnis: nicht erreichbar ({test.memory}) — kein Ordner"


def test_memory_not_writable(tmp_path, open_ones_ledgers):
    """Write test fails — a single error, the memory stays untouched."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    (test.memory / "Projekte").mkdir()
    with access.not_writable(test.memory):
        (line,) = start_check.check(location)
        assert _content(test.memory) == ["Projekte"]
    _system_text(line, f"Gedächtnis: lässt sich nicht beschreiben ({test.memory})")


def test_if_removal_fails_the_location_is_not_writable(tmp_path, open_ones_ledgers, monkeypatch):
    """If the test file cannot be removed, the location counts as not
    writable."""
    _, location = _ready(tmp_path, open_ones_ledgers)

    def denied(path, *args, **kwargs):
        raise PermissionError(13, "Zugriff verweigert", str(path))

    monkeypatch.setattr(start_check.os, "remove", denied)
    lines = start_check.check(location, volumes=False)
    assert [z.split(" (")[0] for z in lines] == [
        "Gedächtnis: lässt sich nicht beschreiben",
        "Arbeitsordner: lässt sich nicht beschreiben",
    ]
    assert all(z.endswith(" — Zugriff verweigert") for z in lines)


# --- Work dir and log dir --------------------------------------------------------------------


def test_work_dir_not_writable(tmp_path, open_ones_ledgers):
    """The same write test for the work dir."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    with access.not_writable(test.work_dir):
        (line,) = start_check.check(location)
        assert _content(test.work_dir) == []
    _system_text(line, f"Arbeitsordner: lässt sich nicht beschreiben ({test.work_dir})")


def test_deleted_work_dir_is_created(tmp_path, open_ones_ledgers):
    """The work dir may be gone at any time; afterwards everything starts normally."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    shutil.rmtree(test.work_dir)
    assert start_check.check(location) == ()
    assert test.work_dir.is_dir()
    assert _content(test.work_dir) == []


def test_work_dir_without_parent_folder(tmp_path, open_ones_ledgers):
    """Only the work dir itself arises; if the location above is missing, it is not reachable."""
    work_dir = tmp_path / "missing" / "tasks"
    _, location = _ready(tmp_path, open_ones_ledgers, {"machine": {"work_dir": str(work_dir)}})
    (line,) = start_check.check(location)
    _system_text(line, f"Arbeitsordner: nicht erreichbar ({work_dir})")
    assert not (tmp_path / "missing").exists()


def test_log_dir_missing(tmp_path, open_ones_ledgers):
    """The log dir must not get lost: it is not created anew, and without it there is only this
    one error, no second one about the ledger."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    test.log_folder.rmdir()
    (line,) = start_check.check(location)
    _system_text(line, f"Log-Ordner: nicht erreichbar ({test.log_folder})")
    assert not test.log_folder.exists()


# --- Ledger ----------------------------------------------------------------------------------


def test_broken_ledger(tmp_path, open_ones_ledgers):
    """Exactly one error "Logbuch …" with
    the location in the log dir; the file stays byte for byte the same."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    file = test.log_folder / ledger.FILE_NAME
    garbage = b"kein SQLite, nur M\xfcll" * 200
    file.write_bytes(garbage)
    (line,) = start_check.check(location)
    assert line.startswith(f"Log-Ordner: Logbuch nicht lesbar — Ledger unreadable: {file}")
    assert wording.affected([line]) == "das Logbuch im Arbeitsordner"
    assert file.read_bytes() == garbage


def test_broken_ledger_in_english(tmp_path, open_ones_ledgers):
    """Under en: frame from the catalog, place is assigned to the ledger."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    file = test.log_folder / ledger.FILE_NAME
    file.write_bytes(b"no SQLite" * 200)
    wording.use("en")
    (line,) = start_check.check(location, volumes=False)
    assert line.startswith(f"Log folder: ledger not readable — Ledger unreadable: {file}")
    assert wording.affected([line]) == "the ledger in the work folder"


def test_ledger_with_a_different_structure(tmp_path, open_ones_ledgers):
    test, location = _ready(tmp_path, open_ones_ledgers)
    file = test.log_folder / ledger.FILE_NAME
    connection = sqlite3.connect(file)
    connection.execute("CREATE TABLE attempt (id INTEGER PRIMARY KEY, core TEXT)")
    connection.commit()
    connection.close()
    (line,) = start_check.check(location, volumes=False)
    assert line.startswith("Log-Ordner: Logbuch nicht lesbar — Ledger unreadable:")
    assert "attempt" in line


# --- Volumes ---------------------------------------------------------------------------------


def test_volume_of_two_sources_reported_once(tmp_path, open_ones_ledgers):
    """A project volume that two sources use is missing — exactly one line with the text of
    the system."""
    _, location = _ready(tmp_path, open_ones_ledgers, _three_sources(tmp_path))
    with access.rel_path(tmp_path / "P"):
        (line,) = start_check.check(location)
    _system_text(line, f"Laufwerk Projekt: nicht erreichbar ({tmp_path / 'P'})")


def test_one_of_several_volumes_gone(tmp_path, open_ones_ledgers):
    """The second volume of the folders without a case is missing; the line names the kind."""
    _, location = _ready(tmp_path, open_ones_ledgers, _three_sources(tmp_path))
    with access.rel_path(tmp_path / "T"):
        (line,) = start_check.check(location)
    _system_text(line, f"Laufwerk Allgemein: nicht erreichbar ({tmp_path / 'T'})")


def test_empty_volume_counts_as_not_reachable(tmp_path, open_ones_ledgers):
    """A volume without any folder (probably not mounted) gives one line with the reason."""
    _, location = _ready(tmp_path, open_ones_ledgers, _three_sources(tmp_path))
    (tmp_path / "T" / "folder").rmdir()
    (line,) = start_check.check(location)
    reason = _system_text(line, f"Laufwerk Allgemein: nicht erreichbar ({tmp_path / 'T'})")
    assert reason == wording.text("start_check.volume_empty") == "leer"


def test_open_volume_with_only_loose_files_passes(tmp_path, open_ones_ledgers):
    _, location = _ready(tmp_path, open_ones_ledgers, _three_sources(tmp_path))
    (tmp_path / "T" / "folder").rmdir()
    (tmp_path / "T" / "list.pdf").write_bytes(b"x")
    assert start_check.check(location) == ()


@pytest.mark.parametrize("name", [".DS_Store", "Thumbs.db", "desktop.ini", "~$list.docx"])
def test_open_volume_with_only_system_files_is_empty(tmp_path, open_ones_ledgers, name):
    _, location = _ready(tmp_path, open_ones_ledgers, _three_sources(tmp_path))
    (tmp_path / "T" / "folder").rmdir()
    (tmp_path / "T" / name).write_bytes(b"x")
    (line,) = start_check.check(location)
    reason = _system_text(line, f"Laufwerk Allgemein: nicht erreichbar ({tmp_path / 'T'})")
    assert reason == "leer"


def test_volume_with_cases_and_only_loose_files_has_no_subfolders(tmp_path, open_ones_ledgers):
    _, location = _ready(tmp_path, open_ones_ledgers, _three_sources(tmp_path))
    (tmp_path / "A" / "folder").rmdir()
    (tmp_path / "A" / "list.pdf").write_bytes(b"x")
    (line,) = start_check.check(location)
    reason = _system_text(line, f"Laufwerk Angebot: nicht erreichbar ({tmp_path / 'A'})")
    assert reason == wording.text("start_check.volume_without_folders")
    assert reason == "enthält keine Unterordner"


def test_same_path_open_and_with_cases_needs_subfolders(tmp_path, open_ones_ledgers):
    """The open entry comes first; the volume with cases still decides."""
    config = _three_sources(tmp_path)
    config["machine"]["volumes"].insert(
        0, {"type": "Allgemein", "path": str(tmp_path / "A"), "name": "Same"}
    )
    _, location = _ready(tmp_path, open_ones_ledgers, config)
    (tmp_path / "A" / "folder").rmdir()
    (tmp_path / "A" / "list.pdf").write_bytes(b"x")
    (line,) = start_check.check(location)
    assert line.endswith(f"({tmp_path / 'A'}) — enthält keine Unterordner")


def test_volume_with_one_folder_gives_no_line(tmp_path, open_ones_ledgers):
    _, location = _ready(tmp_path, open_ones_ledgers, _three_sources(tmp_path))
    assert start_check.check(location) == ()


def test_ai_checks_no_volumes(tmp_path, open_ones_ledgers):
    """Two volumes are missing; the AI check passes,
    the full check names both."""
    _, location = _ready(tmp_path, open_ones_ledgers, _three_sources(tmp_path))
    with access.rel_path(tmp_path / "A"), access.rel_path(tmp_path / "V"):
        assert start_check.check(location, volumes=False) == ()
        lines = start_check.check(location)
    assert [z.split(" (")[0] for z in lines] == [
        "Laufwerk Angebot: nicht erreichbar",
        "Laufwerk Allgemein: nicht erreichbar",
    ]


def test_volume_back_then_passed(tmp_path, open_ones_ledgers):
    """As soon as the volume is there, the next check passes."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    removal = access.rel_path(test.volume("Angebot"))
    assert len(start_check.check(location)) == 1
    removal.return_again()
    assert start_check.check(location) == ()


def test_all_errors_at_once_in_a_fixed_order(tmp_path, open_ones_ledgers):
    test, location = _ready(tmp_path, open_ones_ledgers)
    with access.rel_path(test.memory), access.rel_path(test.volume("Projekt")):
        lines = start_check.check(location)
    assert [z.split(" (")[0] for z in lines] == [
        "Gedächtnis: nicht erreichbar",
        "Laufwerk Projekt: nicht erreichbar",
    ]


# --- Abort -----------------------------------------------------------------------------------


def test_require_aborts_with_all_lines(tmp_path, open_ones_ledgers):
    """A manual run aborts and reports; only a flow catches it."""
    test, location = _ready(tmp_path, open_ones_ledgers)
    with access.rel_path(test.volume("Projekt")), access.rel_path(test.volume("Angebot")):
        with pytest.raises(domain.RunImpossible) as caught:
            start_check.require(location)
    error = caught.value
    assert isinstance(error, start_check.Failed)
    assert len(error.lines) == 2
    assert str(error) == "Start check failed: " + "; ".join(error.lines)


# --- Language --------------------------------------------------------------------------------


def test_lines_in_english(tmp_path, open_ones_ledgers):
    """Under `en` the lines come in English; only the text of the system stays as it is."""
    test, location = _ready(tmp_path, open_ones_ledgers, {"language": "en"})
    test.memory.rmdir()
    test.memory.write_text("kein Ordner", encoding="utf-8")
    with access.rel_path(test.volume("Projekt")):
        lines = start_check.check(location)
    assert lines[0] == f"Company memory: not reachable ({test.memory}) — not a folder"
    _system_text(lines[1], f"Volume Projekt: not reachable ({test.volume('Projekt')})")
    assert len(lines) == 2
