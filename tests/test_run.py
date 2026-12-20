"""Tests for `flows.run`, manual run for exactly one case (`vbkb run --case`).

The run takes the read lock, checks the locations (start check), finds the case on the file
store (number, folder name or dossier ID), says "nochmal" and always reads it, even unchanged.
Start and end are in the system log. `RunImpossible` ends here as a result.
"""

import dataclasses
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment import places
from vbkb import domain
from vbkb.base import locks, processes
from vbkb.config import locations, settings
from vbkb.flows import run
from vbkb.storage import dossier_key, dossier_sheets, file_store, ledger
from vbkb.tasks import case_read, dossier_assignment

PATTERN = r"^(?P<number>\d{3,5})[ _](?P<name>.+)$"
RUN_IDENTIFIER = re.compile(r"case-\d{8}T\d{6}-[0-9a-f]{6}")
SIDECAR = case_read.Sidecar(
    file_name="_Logs_and_Images.md",
    title="Protokolle & Bilder",
    name_logs="Protokolle",
    name_images="Bilder",
)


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

    def read(self, search: str, **more) -> run.Result:
        return run.case(self.config, search, **more)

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


def test_features_go_to_the_reading(world):
    world.test_locations.config_change({"read": {"image_folder": ["Fotos"]}})
    world.case("Projekt", "1001_Halle", {"Fotos/Bild.jpg": b"\xff\xd8"})
    features = case_read.Features(sidecar=SIDECAR)

    result = world.read("1001", features=features)

    assert "Bild.jpg" in (result.dossier / SIDECAR.file_name).read_text(encoding="utf-8")


def test_without_features_no_list_of_logs_and_images(world):
    world.test_locations.config_change({"read": {"image_folder": ["Fotos"]}})
    world.case("Projekt", "1001_Halle", {"Fotos/Bild.jpg": b"\xff\xd8"})
    result = world.read("1001")
    assert not (result.dossier / SIDECAR.file_name).exists()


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
    volume of a case type "<volume> – <folder>"; it only gets the document index."""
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
    for unit in (templates.dossier, house_rules.dossier):
        assert sorted(p.name for p in unit.iterdir()) == [dossier_sheets.DOCUMENT_INDEX]
    assert world.dossiers("Projekt") == []
    assert world.read("Hausordnung").outcome is run.Outcome.UNKNOWN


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


def test_read_error_when_listing_without_count_and_without_nochmal(world, monkeypatch):
    """Read error when listing → skipped, without counting; a "nochmal" without an
    attempt does not exist."""
    world.case("Projekt", "1001_Halle")
    places.feed(
        monkeypatch,
        "vbkb.storage.file_store.file_list",
        error=domain.Environment("Datenserver nicht lesbar: X (Zugriff verweigert)"),
    )

    result = world.read("1001")

    assert result.outcome is run.Outcome.FAILED
    assert "Zugriff verweigert" in result.notice
    assert world.attempts() == [] and world.once_more() == []
    assert world.events()[-1].event is domain.Event.RUN_FINISH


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


_KEY_EASTERN = """
from datetime import datetime
from vbkb.flows import run
values = [None, datetime(1970, 1, 2), datetime(1969, 12, 31, 23, 0), datetime(2030, 3, 4)]
print(sorted(range(len(values)), key=lambda i: (*run._newest_initially(values[i]), i)))
"""


def test_order_computes_without_local_time_also_east_of_utc():
    """The order of the due cases does not compute via local time; in
    UTC+1 an empty case (or a time around 1970) does not break anything. The subprocess gets
    the time zone because Windows reads it only at start."""
    environment = {**os.environ, "TZ": "MEZ-1"}
    result = subprocess.run(
        [sys.executable, "-c", _KEY_EASTERN],
        cwd=Path(__file__).resolve().parent.parent,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[3, 1, 2, 0]"
