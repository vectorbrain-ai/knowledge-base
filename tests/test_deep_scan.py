"""Tests of `tasks.deep_scan`: read a case that was ingested completely, write analyses and
placeholders into the dossier, clean up, set `deep_scan_state`.

Every test ingests real cases (`case_read`) and then scans them deeply. Reading uses the real
reader for text files (`txt`); where something should fail, `Replacement` replaces the reader.
The clock is fixed.
"""

import dataclasses
import itertools
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment import places
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import checksum, clock
from vbkb.config import settings
from vbkb.storage import (
    analyses,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    ledger,
    manifest,
    text_cache,
)
from vbkb.tasks import attempt, case_read, deep_scan, dossier_assignment, read_pipeline, reader

PATTERN = r"^(?P<number>\d{4,5})[ _](?P<name>.+)$"
TIME = datetime(2030, 3, 4, 10, 20, 30)
START = datetime(2030, 6, 1, 3, 0, 0)
READ = domain.AttemptType.READ
_RUNS = itertools.count(1)


def _run(kind: str = "case") -> str:
    return f"{kind}-20300604T{next(_RUNS):06d}-a1b2c3"


@dataclasses.dataclass
class World:
    location: test_locations.Locations
    book: ledger.Ledger
    general: Path
    fake_clock: FakeClock

    @property
    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.location.config))

    def extensions(self, *extensions: str) -> None:
        self.location.config_change({"features": {"deep_scan": {"extensions": list(extensions)}}})

    def case(self, rel_path: str, files: dict[str, str | bytes], kind: str = "Projekt") -> Path:
        return self.location.case_create(kind, rel_path, files, time=TIME)

    def unit(self, rel_path: str, files: dict[str, str]) -> Path:
        folder = self.general.joinpath(*rel_path.split("/"))
        folder.mkdir(parents=True)
        for name, content in files.items():
            (folder / name).write_bytes(content.encode())
        return folder

    def assignment(self, kind: str, rel_path: str) -> dossier_assignment.Assignment:
        root = self.general if kind == "Allgemein" else self.location.volume(kind)
        path = root.joinpath(*rel_path.split("/"))
        listed = {o.name: o for o in file_store.subfolder(path.parent)}
        folder = dossier_assignment.Folder(
            type=kind, folder_name=rel_path, path=path, identifier=listed[path.name].identifier
        )
        (assignment,) = dossier_assignment.assign([folder], round_=self.round, book=self.book)
        return assignment

    def ingest(self, kind: str, rel_path: str) -> dossier_assignment.Assignment:
        """Ingests the case (or the unit) as the sweep would."""
        round_ = self.round
        assignment = self.assignment(kind, rel_path)
        items = case_read.list_files(assignment.folder, round_=round_)
        case_read.read(
            assignment,
            items,
            round_=round_,
            book=self.book,
            run=_run(),
            features=case_read.Features(),
        )
        return assignment

    def scan(self, assignment: dossier_assignment.Assignment) -> deep_scan.Result:
        return deep_scan.scan(assignment, round_=self.round, book=self.book, run=_run("depth"))

    def depth(self, rel_path: str = "1001_Halle", files: dict | None = None):
        """An ingested case, deep-scanned, with extension `txt`."""
        self.extensions("txt")
        self.case(rel_path, files or {"Brief.txt": "Brief an die Halle\n"})
        assignment = self.ingest("Projekt", rel_path)
        return assignment, self.scan(assignment)

    def attempts(self, kind: domain.AttemptType) -> list[domain.Attempt]:
        return ledger.attempts(self.book, types=[kind])


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def world(tmp_path: Path, fake_clock: FakeClock):
    sources = [
        {
            "type": kind,
            "number_pattern": PATTERN,
            "name_underscores": False,
            "collection_folder": [{"pattern": r"^Archiv (?P<year>\d{4})$"}],
        }
        for kind in ("Projekt", "Angebot")
    ] + [{"type": "Allgemein", "only_text": True}]
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"storage": {"sources": sources}, "machine": {"worker": 2}},
        example=False,
    )
    general = location.file_store / "Allgemein"
    general.mkdir()
    volumes = [{"type": kind, "path": str(location.volume(kind))} for kind in location.types]
    volumes.append({"type": "Allgemein", "path": str(general)})
    location.config_change({"machine": {"volumes": volumes}})
    book = ledger.open_ledger(location.log_folder)
    yield World(location=location, book=book, general=general, fake_clock=fake_clock)
    ledger.close(book)


class Replace:
    """Replaces `reader.read`: records the calls, lets something happen per file name and, for
    `text`, returns a fixed text instead of the file (for extensions without a real file)."""

    def __init__(self, monkeypatch, effect: dict | None = None, *, text: bool = False) -> None:
        self.real = reader.read
        self.effect = dict(effect or {})
        self.text = text
        self.calls: list[tuple[str, str]] = []
        monkeypatch.setattr(reader, "read", self)

    def __call__(self, path, *, depth, values):
        name = Path(path).name
        self.calls.append((name, depth))
        action = self.effect.get(name)
        if action is not None:
            action()
        if self.text:
            return reader.WasRead(kind="test", text_source="test", text=f"Volltext von {name}")
        return self.real(path, depth=depth, values=values)

    def names(self) -> list[str]:
        return sorted(name for name, _ in self.calls)


def _raises(kind, *arguments):
    def action():
        raise kind(*arguments)

    return action


def _dies():
    raise places.ProcessDies("Prozess stirbt beim Lesen")


def _total(text: str) -> str:
    return checksum.from_bytes(text.encode("utf-8"))


def _rel_paths(dossier: Path) -> list[str]:
    return sorted(a.rel_path for a in analyses.existing_one(dossier))


def _text(dossier: Path, rel_path: str) -> str:
    return analyses.path(dossier, rel_path).read_text(encoding="utf-8")


def _state(dossier: Path) -> dict:
    state = dossier_parts.state_read(dossier)
    assert state is not None
    return state


def _read_error(
    world: World, assignment, rel_path: str, text: str, result: type[Exception]
) -> None:
    """Two unsuccessful read attempts of the ingest on the content, in two runs."""
    for number in (1, 2):
        with pytest.raises(result):
            with attempt.attempt(
                world.book,
                kind=READ,
                dossier_id=assignment.dossier_id,
                run=f"poll-20300304T10{number:02d}00-{number:06x}",
                unit=domain.AttemptFile(rel_path=rel_path, checksum=_total(text)),
            ):
                raise result("broken")


# === What is read ===============================================================================


def test_writes_the_analysis_and_skips_thumbs_db(world):
    """Exactly one analysis (for the readable file); `Thumbs.db` is left out."""
    assignment, result = world.depth(files={"Plan.txt": "Plan der Halle\n", "Thumbs.db": "x"})

    assert _rel_paths(assignment.dossier) == ["Plan.txt"]
    assert result.scanned and result.documents == 1
    assert result.written == ("Plan.txt",)
    text = _text(assignment.dossier, "Plan.txt")
    assert "type: deep_scan" in text and "Plan der Halle" in text


def test_extensions_default_and_setting(world, monkeypatch):
    """With the default pdf, docx, xlsm, txt, md, not csv (Markdown and text go into the full
    text, data files only into the directory); with `csv`, `.PDF` pdf and csv."""
    files = {"a.pdf": "a", "b.docx": "b", "c.XLSM": "c", "d.txt": "d", "e.md": "e", "f.csv": "f"}
    world.case("1001_Halle", files)
    Replace(monkeypatch, text=True)
    assignment = world.ingest("Projekt", "1001_Halle")

    world.scan(assignment)
    assert _rel_paths(assignment.dossier) == ["a.pdf", "b.docx", "c.XLSM", "d.txt", "e.md"]

    world.extensions("csv", ".PDF")
    world.scan(assignment)
    assert "f.csv" in _rel_paths(assignment.dossier)


def test_extensions_without_reader_give_no_analysis(world, monkeypatch):
    """For msg, pptx, jpg, x90 there is no reader of the deep scan, not even an empty analysis.
    The mail is only begun in ingest, never read deeply."""
    world.extensions("msg", "pptx", "jpg", "x90")
    world.case("1001_Halle", {"a.msg": "a", "b.pptx": "b", "c.jpg": "c", "d.x90": "d"})
    replace = Replace(monkeypatch, text=True)
    assignment = world.ingest("Projekt", "1001_Halle")
    depth_beforehand = [a for a in replace.calls if a[1] == text_cache.FULL]

    result = world.scan(assignment)

    assert _rel_paths(assignment.dossier) == []
    assert result.documents == 0
    assert [a for a in replace.calls if a[1] == text_cache.FULL] == depth_beforehand


def test_read_pipeline_picks_files_with_wanted_extension_and_deep_reader():
    now = datetime(2030, 1, 1)
    names = ["a.PDF", "b.txt", "c.msg", "d.docx", "e.jpg", "without"]
    files = [file_store.File(rel_path=f"u/{n}", name=n, date=now, size=1) for n in names]

    choose = read_pipeline.depth_readable(files, ["pdf", ".MSG", "docx", "jpg", "txt"])

    assert [d.name for d in choose] == ["a.PDF", "b.txt", "d.docx"]


def test_office_lock_file_is_not_read(world):
    assignment, _ = world.depth(files={"Plan.txt": "Plan\n", "~$Plan.txt": "Sperre\n"})
    assert _rel_paths(assignment.dossier) == ["Plan.txt"]


def test_analysis_header_carries_start_and_checksum(world):
    """`scanned_at` is the pass's clock, `source_hash` the SHA-256 of the file."""
    assignment, _ = world.depth(files={"Brief.txt": "Brief an die Halle\n"})

    header = analyses.header_read(assignment.dossier, "Brief.txt")
    assert header["scanned_at"] == clock.time_fact(START)
    assert header["source_hash"] == _total("Brief an die Halle\n")
    assert header["source"] == "Brief.txt" and header["type"] == "deep_scan"


def test_excluded_folder_is_not_read(world):
    """Analyses only for files outside "Privat", and nothing arises there in the dossier."""
    world.extensions("txt")
    world.case("1001_Halle", {"Plan.txt": "Plan\n", "Privat/geheim.txt": "Geheim\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    world.location.config_change({"storage": {"sources": _source_with_exclude()}})

    world.scan(assignment)

    assert _rel_paths(assignment.dossier) == ["Plan.txt"]
    assert not (assignment.dossier / "Privat" / "Analysis_geheim.txt.md").exists()


def _source_with_exclude() -> list[dict]:
    source = {"number_pattern": PATTERN, "name_underscores": False}
    return [
        {"type": "Projekt", "exclude": ["*/Privat"], **source},
        {"type": "Angebot", **source},
        {"type": "Allgemein", "only_text": True},
    ]


def test_analysis_lies_in_the_dossier_of_the_manifest_with_parenthesis(world):
    """The analysis lies in the dossier with the parenthesis suffix, not under the last
    element."""
    world.extensions("txt")
    world.case("4711_X", {"Brief.txt": "Brief eins\n"})
    world.case("Archiv 2022/4711_X", {"8. Vertrag/LV.txt": "Leistungsverzeichnis\n"})
    world.ingest("Projekt", "4711_X")
    assignment = world.ingest("Projekt", "Archiv 2022/4711_X")
    assert assignment.dossier_name == "4711_X (Archiv 2022)"

    world.scan(assignment)

    assert _rel_paths(assignment.dossier) == ["8. Vertrag/LV.txt"]
    assert analyses.path(assignment.dossier, "8. Vertrag/LV.txt").parent == (
        assignment.dossier / "8. Vertrag"
    )
    assert sorted(p.name for p in assignment.dossier.parent.iterdir()) == [
        "4711_X",
        "4711_X (Archiv 2022)",
    ]


# === Text cache and already current ==============================================================


def test_second_pass_does_not_read_again(world, monkeypatch):
    """A current analysis with text in the cache is not touched, but counted."""
    replace = Replace(monkeypatch)
    assignment, first = world.depth()
    location = analyses.path(assignment.dossier, "Brief.txt")
    world.fake_clock.before_places(timedelta(hours=1))
    beforehand = location.stat().st_mtime_ns
    depth_calls = [a for a in replace.calls if a[1] == text_cache.FULL]

    second = world.scan(assignment)

    assert second.documents == 1 and second.written == ()
    assert location.stat().st_mtime_ns == beforehand
    assert [a for a in replace.calls if a[1] == text_cache.FULL] == depth_calls
    assert first.written == ("Brief.txt",)


def test_same_content_is_read_once_and_every_copy_gets_an_analysis(world, monkeypatch):
    replace = Replace(monkeypatch)
    assignment, result = world.depth(files={"a.txt": "Gleich\n", "Unter/b.txt": "Gleich\n"})

    assert _rel_paths(assignment.dossier) == ["Unter/b.txt", "a.txt"]
    assert len([a for a in replace.calls if a[1] == text_cache.FULL]) == 1
    assert result.documents == 2


def test_without_entry_in_the_text_cache_it_is_rewritten(world, monkeypatch):
    """The analysis already carries the checksum, but the cache no longer knows the content: read
    again, rewrite the analysis."""
    replace = Replace(monkeypatch)
    assignment, _ = world.depth()
    full = world.location.work_dir / text_cache.FOLDER / text_cache.FULL
    for file in full.iterdir():
        file.unlink()
    depth_beforehand = len([a for a in replace.calls if a[1] == text_cache.FULL])

    result = world.scan(assignment)

    assert result.written == ("Brief.txt",)
    assert len([a for a in replace.calls if a[1] == text_cache.FULL]) == depth_beforehand + 1


def test_changed_file_gets_a_new_analysis(world):
    assignment, _ = world.depth()
    file = world.location.volume("Projekt") / "1001_Halle" / "Brief.txt"
    file.write_bytes(b"Ganz anderer Brief\n")
    world.fake_clock.before_places(timedelta(hours=1))

    result = world.scan(assignment)

    assert result.written == ("Brief.txt",)
    header = analyses.header_read(assignment.dossier, "Brief.txt")
    assert header["source_hash"] == _total("Ganz anderer Brief\n")
    assert "Ganz anderer Brief" in _text(assignment.dossier, "Brief.txt")


# === Manifest =====================================================================================


def test_without_manifest_the_folder_is_skipped_and_no_manifest_created(world, monkeypatch):
    """The deep scan does not determine the dossier itself and creates no manifest."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    manifest.delete(world.location.work_dir, assignment.dossier_id)
    replace = Replace(monkeypatch)

    result = world.scan(assignment)

    assert not result.scanned and result.reason == deep_scan.WITHOUT_MANIFEST
    assert manifest.read(world.location.work_dir, assignment.dossier_id) is None
    assert _rel_paths(assignment.dossier) == []
    assert replace.calls == []
    assert world.attempts(domain.AttemptType.DEPTH_CASE) == []
    assert _state(assignment.dossier)["deep_scan_state"] is None


def test_reads_only_the_manifest_of_the_case_never_the_stock(world, monkeypatch):
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")

    def forbidden(*_, **__):
        raise AssertionError("der ganze Bestand wurde gelesen")

    monkeypatch.setattr(manifest, "stock", forbidden)

    assert world.scan(assignment).scanned


def test_folder_without_case_gets_analyses_in_the_unit_folder_without_state(world):
    """A unit (folder without a case) gets its analysis in the folder in the memory."""
    world.extensions("txt")
    world.unit("AL-Technik – Maschinen", {"Liste.txt": "Maschinenliste\n"})
    assignment = world.ingest("Allgemein", "AL-Technik – Maschinen")
    assert assignment.dossier_name is None

    result = world.scan(assignment)

    assert result.scanned and result.written == ("Liste.txt",)
    assert "Maschinenliste" in _text(assignment.dossier, "Liste.txt")
    assert dossier_parts.state_read(assignment.dossier) is None


# === State of the dossier ========================================================================


def test_state_is_in_the_parts_once_and_on_the_sheet(world):
    """`deep_scan_state` with the start; `incorporated_until` stays unchanged."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    dossier_parts.change(
        assignment.dossier,
        lambda _: dossier_parts.Change(state={"incorporated_until": "2030-02-01"}),
    )

    result = world.scan(assignment)

    state = _state(assignment.dossier)
    assert state["deep_scan_state"] == clock.time_fact(START)
    assert state["incorporated_until"] == "2030-02-01"
    assert result.begin == START
    page = (assignment.dossier / dossier_sheets.PAGE).read_text(encoding="utf-8")
    assert page.count("deep_scan_state") == 1
    assert clock.time_fact(START) in page


def test_state_is_the_start_not_the_end(world):
    world.fake_clock = world.fake_clock  # the clock only runs when it is set
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    world.fake_clock.before_places(timedelta(hours=2))

    world.scan(assignment)

    assert _state(assignment.dossier)["deep_scan_state"] == clock.time_fact(
        START + timedelta(hours=2)
    )


def test_without_sheet_and_parts_no_crash_and_no_parts(world):
    """If the dossier lacks every sheet and every part, the analyses arise anyway."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    parts = dossier_parts.parts_folder(assignment.dossier)
    for file in sorted(parts.rglob("*"), reverse=True):
        file.unlink() if file.is_file() else file.rmdir()
    parts.rmdir()
    (assignment.dossier / dossier_sheets.PAGE).unlink()

    result = world.scan(assignment)

    assert result.written == ("Brief.txt",)
    assert _rel_paths(assignment.dossier) == ["Brief.txt"]
    assert not parts.exists()
    assert not (assignment.dossier / dossier_sheets.PAGE).exists()


# === Clean-up =====================================================================================


def test_after_the_scan_only_analyses_of_existing_originals_remain(world):
    """An analysis without an original goes, one with an original stays, what was created by
    hand stays."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n", "Plan.txt": "Plan\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    world.scan(assignment)
    (world.location.volume("Projekt") / "1001_Halle" / "Plan.txt").unlink()
    from_hand = assignment.dossier / "Analysis_Notiz.md"
    from_hand.write_text("Meine eigene Analyse\n", encoding="utf-8")
    assignment = world.ingest("Projekt", "1001_Halle")

    result = world.scan(assignment)

    assert result.cleaned_up == ("Plan.txt",)
    assert _rel_paths(assignment.dossier) == ["Brief.txt"]
    assert from_hand.is_file()


# === Attempts and counting ========================================================================


def test_a_pass_is_one_case_attempt_and_each_file_one_in_the_ledger(world):
    assignment, _ = world.depth(files={"a.txt": "Alpha\n", "b.txt": "Beta\n"})

    (case,) = world.attempts(domain.AttemptType.DEPTH_CASE)
    assert case.result is domain.Result.OK and case.dossier_id == assignment.dossier_id
    assert case.unit.folder_name == "1001_Halle"
    files = world.attempts(domain.AttemptType.DEPTH)
    assert {(v.unit.rel_path, v.unit.checksum) for v in files} == {
        ("a.txt", _total("Alpha\n")),
        ("b.txt", _total("Beta\n")),
    }


def test_case_after_two_failures_at_the_same_state_is_not_touched(world, monkeypatch):
    """Two passes that end at the same state with a program error: given up."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")

    def broken(*_, **__):
        raise RuntimeError("Programmfehler")

    monkeypatch.setattr(analyses, "write", broken)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            world.scan(assignment)
    monkeypatch.undo()
    Replace(monkeypatch)

    result = world.scan(assignment)

    assert not result.scanned and result.abandon is not None
    assert _rel_paths(assignment.dossier) == []


def test_crashed_twice_the_third_pass_is_a_placeholder(world, monkeypatch):
    """The deep scan dies twice on the same file; the third round no longer touches it,
    writes the placeholder with the current checksum and sets the state."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n", "Gut.txt": "Gut\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    replace = Replace(monkeypatch, {"Brief.txt": _dies})
    for _ in range(2):
        with pytest.raises(places.ProcessDies):
            world.scan(assignment)
    calls = len(replace.calls)

    result = world.scan(assignment)

    assert result.scanned and result.documents == 2
    assert [a for a in replace.calls[calls:] if a[0] == "Brief.txt"] == []
    text = _text(assignment.dossier, "Brief.txt")
    assert "zweimal abstürzen" in text
    assert "## Volltext" not in text
    assert analyses.header_read(assignment.dossier, "Brief.txt")["source_hash"] == _total("Brief\n")
    assert analyses.header_read(assignment.dossier, "Brief.txt")["reason"] == "crashed"
    assert _state(assignment.dossier)["deep_scan_state"] is not None


# === Placeholder ==================================================================================


def test_file_given_up_by_ingest_is_not_read_but_a_placeholder(world, monkeypatch):
    """Failed twice according to the ledger: placeholder with the reason, counts as done, no
    new attempt. If the file is saved anew, it is read again."""
    world.extensions("txt")
    world.case("1001_Halle", {"Kaputt.txt": "Kaputt\n", "Gut.txt": "Gut\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    _read_error(world, assignment, "Kaputt.txt", "Kaputt\n", domain.UnitError)
    replace = Replace(monkeypatch)
    depth_beforehand = len(world.attempts(domain.AttemptType.DEPTH))

    result = world.scan(assignment)

    assert result.documents == 2 and result.placeholder == ("Kaputt.txt",)
    assert replace.names() == ["Gut.txt"]
    assert len(world.attempts(domain.AttemptType.DEPTH)) == depth_beforehand + 1
    text = _text(assignment.dossier, "Kaputt.txt")
    assert "ließ sich nicht lesen" in text and "nochmal" in text
    assert analyses.header_read(assignment.dossier, "Kaputt.txt")["reason"] == "error"

    (world.location.volume("Projekt") / "1001_Halle" / "Kaputt.txt").write_bytes(
        b"Neu gespeichert\n"
    )
    world.fake_clock.before_places(timedelta(hours=1))
    world.scan(assignment)
    assert "Neu gespeichert" in _text(assignment.dossier, "Kaputt.txt")


def test_placeholder_replaces_an_old_analysis_with_full_text(world):
    """The file has changed and is given up: the placeholder carries the new checksum, the old
    full text is gone."""
    assignment, _ = world.depth(files={"Brief.txt": "Alter Brief\n"})
    (world.location.volume("Projekt") / "1001_Halle" / "Brief.txt").write_bytes(b"Neuer Brief\n")
    _read_error(world, assignment, "Brief.txt", "Neuer Brief\n", domain.UnitError)
    world.fake_clock.before_places(timedelta(hours=1))

    world.scan(assignment)

    text = _text(assignment.dossier, "Brief.txt")
    assert "Alter Brief" not in text and "## Volltext" not in text
    assert analyses.header_read(assignment.dossier, "Brief.txt")["source_hash"] == _total(
        "Neuer Brief\n"
    )


def test_placeholder_is_replaced_by_the_real_reading(world, monkeypatch):
    """ "Currently not readable" gives way to the analysis with text as soon as the environment
    is back. The environment never counts."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    Replace(monkeypatch, {"Brief.txt": _raises(domain.Environment, "Netz weg")})

    world.scan(assignment)

    assert "gerade nicht lesbar" in _text(assignment.dossier, "Brief.txt")
    assert analyses.header_read(assignment.dossier, "Brief.txt")["reason"] == "environment"
    monkeypatch.undo()
    world.fake_clock.before_places(timedelta(hours=1))

    world.scan(assignment)

    assert "Brief" in _text(assignment.dossier, "Brief.txt")
    assert "reason" not in analyses.header_read(assignment.dossier, "Brief.txt")


def test_first_timeout_is_a_provisional_placeholder(world, monkeypatch):
    """After the first timeout there is a provisional placeholder."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    Replace(monkeypatch, {"Brief.txt": _raises(domain.Timeout, "Frist")})

    result = world.scan(assignment)

    text = _text(assignment.dossier, "Brief.txt")
    assert "gerade nicht lesbar" in text and "neu versucht" in text
    assert analyses.header_read(assignment.dossier, "Brief.txt")["reason"] == "timeout"
    assert result.documents == 1


def test_second_timeout_gives_the_file_up(world, monkeypatch):
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    Replace(monkeypatch, {"Brief.txt": _raises(domain.Timeout, "Frist")})
    world.scan(assignment)
    world.fake_clock.before_places(timedelta(hours=1))

    world.scan(assignment)

    assert "zweimal zu lange gebraucht" in _text(assignment.dossier, "Brief.txt")
    assert analyses.header_read(assignment.dossier, "Brief.txt")["reason"] == "timeout"


def test_error_on_the_file_is_a_placeholder_with_the_reason_error(world, monkeypatch):
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    Replace(monkeypatch, {"Brief.txt": _raises(domain.UnitError, "broken")})

    result = world.scan(assignment)

    assert result.placeholder == ("Brief.txt",)
    assert "ließ sich nicht lesen" in _text(assignment.dossier, "Brief.txt")


def test_unchanged_placeholder_is_not_rewritten_a_different_reason_is(world, monkeypatch):
    """Same content and same reason: identical in bytes and time; different reason: new."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    Replace(monkeypatch, {"Brief.txt": _raises(domain.Environment, "Netz weg")})
    world.scan(assignment)
    location = analyses.path(assignment.dossier, "Brief.txt")
    beforehand = (location.read_bytes(), location.stat().st_mtime_ns)
    world.fake_clock.before_places(timedelta(hours=1))

    second = world.scan(assignment)

    assert second.placeholder == ()
    assert (location.read_bytes(), location.stat().st_mtime_ns) == beforehand
    monkeypatch.undo()
    Replace(monkeypatch, {"Brief.txt": _raises(domain.UnitError, "broken")})
    world.fake_clock.before_places(timedelta(hours=1))

    third = world.scan(assignment)

    assert third.placeholder == ("Brief.txt",)
    assert location.read_bytes() != beforehand[0]


def test_file_noted_by_ingest_without_result_is_taken_over_provisionally(world, monkeypatch):
    """6.1: A file that the ingest could not read for now (manifest, "ohne Ergebnis") is not
    touched; the next pass tries again."""
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n", "Gut.txt": "Gut\n"})
    assignment = world.ingest("Projekt", "1001_Halle")
    old_ones = manifest.read(world.location.work_dir, assignment.dossier_id)
    manifest.write(
        world.location.work_dir,
        dataclasses.replace(
            old_ones,
            without_result=(manifest.WithoutResult(rel_path="Brief.txt", reason="geöffnet"),),
        ),
    )
    replace = Replace(monkeypatch)

    world.scan(assignment)

    assert replace.names() == ["Gut.txt"]
    assert "gerade nicht lesbar" in _text(assignment.dossier, "Brief.txt")


# === Request ======================================================================================


def test_scan_of_a_current_case_runs_anyway(world):
    """A case whose deep scan is already current is scanned too: new start in the
    state, new attempt `depth_case`, nothing doubled in the work folder."""
    assignment, _ = world.depth()
    beforehand = sorted(p.name for p in world.location.work_dir.rglob("*") if p.is_file())
    world.fake_clock.before_places(timedelta(hours=1))

    result = world.scan(assignment)

    assert result.scanned and result.documents == 1
    assert _state(assignment.dossier)["deep_scan_state"] == clock.time_fact(
        START + timedelta(hours=1)
    )
    assert len(world.attempts(domain.AttemptType.DEPTH_CASE)) == 2
    assert sorted(p.name for p in world.location.work_dir.rglob("*") if p.is_file()) == beforehand


def test_without_dossier_or_unit_is_a_program_error(world):
    world.extensions("txt")
    world.case("1001_Halle", {"Brief.txt": "Brief\n"})
    assignment = world.assignment("Projekt", "1001_Halle")
    without = dataclasses.replace(assignment, dossier_id=None, dossier=None, dossier_name=None)

    with pytest.raises(ValueError):
        world.scan(without)


def test_deep_scan_sheet_en(world, monkeypatch):
    """Under `en`, the deep scan's sheet has no German text: title, source line, heading of the full
    text and placeholder (final with note, provisional)."""
    world.location.config_change({"language": "en"})
    world.extensions("txt")
    world.case(
        "1001_Hall",
        {
            "Plan.txt": "Plan\n",
            "Letter.txt": "Letter\n",
            "Note.txt": "Note\n",
        },
    )
    assignment = world.ingest("Projekt", "1001_Hall")
    Replace(
        monkeypatch,
        {
            "Letter.txt": _raises(domain.UnitError, "broken"),
            "Note.txt": _raises(domain.Timeout, "deadline"),
        },
    )

    world.scan(assignment)

    sheets = [_text(assignment.dossier, a) for a in _rel_paths(assignment.dossier)]
    assert len(sheets) >= 3
    for text in sheets:
        assert not set(text) & set("äöüÄÖÜß"), text
        title = next(line for line in text.splitlines() if line.startswith("# "))
        assert title.startswith("# Deep scan – "), title
        assert "Source: `" in text
    letter = _text(assignment.dossier, "Letter.txt")
    assert "It could not be read." in letter and "1001" in letter
    assert "could not be read, so" not in letter
    assert "## Full text" in _text(assignment.dossier, "Plan.txt")


def test_key_of_the_dossier_stays_untouched(world):
    assignment, _ = world.depth()
    key = dossier_key.read(assignment.dossier)
    assert key is not None and key.dossier_id == assignment.dossier_id
    assert os.path.isdir(assignment.dossier)
