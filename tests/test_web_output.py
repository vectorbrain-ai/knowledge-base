"""Tests for `tasks.web_output`: overview pages, General, dossier structure and the web pages of
the read dossiers, and the page "KI-Kontingent".

The cases are really read in (`case_read`), the clock is fixed. The AI page with the neutral
test connector (core part) and with the Claude connector via the stand-in program (display).
"""

import dataclasses
import email.message
import io
import itertools
import json
import logging
import math
import os
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests import connector_example as example
from tests.environment import access, places
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import clock, files, log, rel_path_text
from vbkb.config import locations, module_directory, settings
from vbkb.render import ai_jobs
from vbkb.rules import document_rule, findings, tally_rule
from vbkb.storage import (
    analyses,
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    human_task,
    inbox,
    ledger,
    manifest,
    web_folder,
)
from vbkb.tasks import (
    archives,
    case_read,
    dossier_assignment,
    dossier_publish,
    heartbeat,
    reader,
    task_list,
    web_output,
)

PATTERN = r"^(?P<number>\d{4,5})[ _](?P<name>.+)$"
TIME = datetime(2030, 3, 4, 10, 20, 30)
START = datetime(2030, 6, 1, 3, 0, 0)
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

    @property
    def web(self) -> Path:
        return self.location.memory / "Web"

    def case(self, kind: str, rel_path: str, files: dict[str, str | bytes] | None = None) -> Path:
        return self.location.case_create(
            kind, rel_path, files or {"Brief.txt": "Brief\n"}, time=TIME
        )

    def unit(self, rel_path: str, files: dict[str, str | bytes]) -> Path:
        folder = self.general.joinpath(*rel_path.split("/"))
        folder.mkdir(parents=True)
        for name, content in files.items():
            (folder / name).write_bytes(test_locations.as_bytes(content))
        return folder

    def ingest(self, kind: str, rel_path: str) -> dossier_assignment.Assignment:
        round_ = self.round
        root = self.general if kind == "Allgemein" else self.location.volume(kind)
        path = root.joinpath(*rel_path.split("/"))
        listed = {o.name: o for o in file_store.subfolder(path.parent)}
        folder = dossier_assignment.Folder(
            type=kind, folder_name=rel_path, path=path, identifier=listed[path.name].identifier
        )
        (assignment,) = dossier_assignment.assign([folder], round_=round_, book=self.book)
        items = case_read.list_files(assignment.folder, round_=round_)
        case_read.read(assignment, items, round_=round_, book=self.book, run=_run())
        return assignment

    def write(self, **values) -> tuple[str, ...]:
        return web_output.overview_write(self.round, book=self.book, **values)

    def page(self, name: str) -> str:
        return (self.web / name).read_text(encoding="utf-8")


def _world(
    tmp_path: Path, fake_clock: FakeClock, sources: list[dict], config: dict | None = None
) -> World:
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={"storage": {"sources": sources}, **(config or {})},
        example=False,
    )
    general = location.file_store / "Allgemein"
    general.mkdir()
    volumes = [{"type": kind, "path": str(location.volume(kind))} for kind in location.types]
    volumes.append({"type": "Allgemein", "path": str(general)})
    location.config_change({"machine": {"volumes": volumes}})
    return World(
        location=location,
        book=ledger.open_ledger(location.log_folder),
        general=general,
        fake_clock=fake_clock,
    )


def _sources(*extra: dict) -> list[dict]:
    reason = [
        {"type": kind, "number_pattern": PATTERN, "name_underscores": False}
        for kind in ("Projekt", "Angebot")
    ]
    return [*reason, *extra]


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def world(tmp_path: Path, fake_clock: FakeClock):
    built = _world(tmp_path, fake_clock, _sources())
    yield built
    ledger.close(built.book)


@pytest.fixture
def world_with_free_folders(tmp_path: Path, fake_clock: FakeClock):
    built = _world(
        tmp_path,
        fake_clock,
        _sources({"type": "Allgemein", "only_text": True}),
    )
    yield built
    ledger.close(built.book)


# --- Overview ---------------------------------------------------------------------------------


def test_start_page_activity_and_one_list_per_source(world):
    """Projects and quotes cleanly separated; each dossier only in the list of its source."""
    world.case("Projekt", "6436 Torfeldaue")
    world.case("Angebot", "25001 Brueckenlager")
    world.ingest("Projekt", "6436 Torfeldaue")
    world.ingest("Angebot", "25001 Brueckenlager")

    written = world.write()

    assert written == ("index.html", "Activity.html", "Projekt.html", "Angebot.html")
    assert "6436 Torfeldaue" in world.page("Projekt.html")
    assert "Brueckenlager" not in world.page("Projekt.html")
    assert "Brueckenlager" in world.page("Angebot.html")
    assert "6436" not in world.page("Angebot.html")


def test_list_shows_number_name_and_links_to_dossier_web_page(world):
    """Relative from the web folder: `../Projekt/<dossier>/_Project.html`."""
    world.case("Projekt", "6436 Torfeldaue")
    world.ingest("Projekt", "6436 Torfeldaue")
    world.write()
    items = world.page("Projekt.html")
    assert "<td>6436</td>" in items
    assert 'href="../Projekt/6436 Torfeldaue/_Project.html"' in items
    assert ">Torfeldaue</a>" in items


def test_start_page_counts_cases_per_source(world):
    world.case("Projekt", "6436 Torfeldaue")
    world.case("Projekt", "6437 Ostau")
    world.ingest("Projekt", "6436 Torfeldaue")
    world.ingest("Projekt", "6437 Ostau")
    world.write()
    start = world.page("index.html")
    assert "2 Vorgänge · durchsuchbar" in start
    assert 'href="Projekt.html"' in start
    assert "Activity.html" in start


def test_start_page_carries_night_run_with_old_from_config(world):
    """The start page loads the file of the night reconcile under the name used by the storage and
    collapses hits from `reconcile.old_starting_at_days`; it does not read the file itself."""
    world.write()
    start = world.page("index.html")
    assert f'<script src="{web_folder.RECONCILE}" charset="utf-8"></script>' in start
    assert 'data-old-starting-at-days="30"' in start

    world.location.config_change({"reconcile": {"old_starting_at_days": 5}})
    world.write()
    assert 'data-old-starting-at-days="5"' in world.page("index.html")
    assert not (world.web / web_folder.RECONCILE).exists()


@pytest.mark.parametrize(
    ("language", "heading"), [("de", "Wissensdatenbank"), ("en", "Knowledge base")]
)
def test_empty_start_page_heading_comes_from_language_file(world, language, heading):
    """`company.page_title` is empty by default; then the text of the chosen language applies."""
    world.location.config_change({"language": language})
    world.write()
    assert f"<h1>{heading}</h1>" in world.page("index.html")


def test_configured_start_page_heading_takes_precedence(world):
    world.location.config_change({"language": "en", "company": {"page_title": "Firmenwissen"}})
    world.write()
    start = world.page("index.html")
    assert "<h1>Firmenwissen</h1>" in start and "Knowledge base</h1>" not in start


def test_empty_ledger_means_no_timeline(world):
    """Without events there is no timeline."""
    world.write()
    assert "<h2" not in world.page("Activity.html")


def test_activity_names_the_new_case(world):
    world.case("Projekt", "6436 Torfeldaue")
    world.ingest("Projekt", "6436 Torfeldaue")
    world.write()
    page = world.page("Activity.html")
    assert '<span class="badge b-case_new">Neu angelegt</span>' in page
    assert "6436 Torfeldaue" in page


def test_overview_period_from_config(world):
    """`times.overview_days` shows on the start page and the activity page."""
    world.location.config_change({"times": {"overview_days": 7}})
    world.write()
    assert "letzte 7 Tage" in world.page("index.html")
    assert "7 Tage" in world.page("Activity.html")
    assert "30 Tage" not in world.page("Activity.html")


def test_without_lists_only_start_page_and_activity(world):
    """The tick leaves out the expensive lists."""
    world.case("Projekt", "6436 Torfeldaue")
    world.ingest("Projekt", "6436 Torfeldaue")
    assert world.write(with_lists=False) == ("index.html", "Activity.html")
    assert not (world.web / "Projekt.html").exists()


def test_unchanged_pages_are_not_rewritten(world):
    world.case("Projekt", "6436 Torfeldaue")
    world.ingest("Projekt", "6436 Torfeldaue")
    world.write()
    times = {p.name: p.stat().st_mtime_ns for p in world.web.iterdir()}
    assert world.write() == ()
    assert {p.name: p.stat().st_mtime_ns for p in world.web.iterdir()} == times


def test_sources_with_own_page_name_symbol_and_rank(tmp_path, fake_clock):
    """Name from `page`, otherwise dossier folder plus ".html"; tiles by rank, with symbol."""
    sources = [
        {
            "type": "Technik",
            "number_pattern": PATTERN,
            "page": "Technik-Liste.html",
            "icon": "🔧",
            "order": 1,
        },
        {"type": "Vertrieb", "number_pattern": PATTERN, "dossier_folder": "Anfragen", "order": 3},
        {"type": "Service", "number_pattern": PATTERN, "order": 2},
    ]
    location = test_locations.fresh_locations(
        tmp_path / "locations", config={"storage": {"sources": sources}}, example=False
    )
    volumes = []
    for kind in ("Technik", "Vertrieb", "Service"):
        (location.file_store / kind).mkdir()
        volumes.append({"type": kind, "path": str(location.file_store / kind)})
    location.config_change({"machine": {"volumes": volumes}})
    book = ledger.open_ledger(location.log_folder)
    try:
        round_ = settings.for_round(settings.start(location.config))
        written = web_output.overview_write(round_, book=book)
    finally:
        ledger.close(book)

    assert written == (
        "index.html",
        "Activity.html",
        "Technik-Liste.html",
        "Service.html",
        "Anfragen.html",
    )
    start = (location.memory / "Web" / "index.html").read_text(encoding="utf-8")
    # Shape of the record: the tile carries the title of the list (dossier folder, else the type)
    assert start.index("Technik") < start.index("Service") < start.index("Anfragen")
    assert "🔧" in start
    assert not (location.memory / "Web" / "Projekte.html").exists()
    technology = (location.memory / "Web" / "Technik-Liste.html").read_text(encoding="utf-8")
    assert "<title>Technik</title>" in technology
    assert "<h1>Technik</h1>" in technology


def test_list_shows_the_folder_above_the_case(tmp_path, fake_clock):
    collection = [{"pattern": r"^(?P<year>\d{4})$", "depth": 1}]
    sources = [{"type": "Projekt", "number_pattern": PATTERN, "collection_folders": collection}]
    built = _world(tmp_path, fake_clock, sources)
    try:
        for rel_path in ("2024/6378 Rotheck", "6440 Gartenhaus"):
            built.case("Projekt", rel_path)
            built.ingest("Projekt", rel_path)
        built.write()
        items = built.page("Projekt.html")
    finally:
        ledger.close(built.book)
    assert "<th>Abgelegt unter</th>" in items
    assert ">Rotheck</a></td><td>2024</td>" in items
    assert ">Gartenhaus</a></td><td></td>" in items


def test_list_descending_by_number_titled_by_dossier_folder(tmp_path, fake_clock):
    """Shape of the record: "Projekte" as title of tile and list, newest number first, subline
    and start page with the time of the page."""
    sources = [
        {"type": "Projekt", "dossier_folder": "Projekte", "number_pattern": PATTERN},
        {"type": "Angebot", "number_pattern": PATTERN},
    ]
    built = _world(tmp_path, fake_clock, sources)
    try:
        for rel_path in ("6378 Rotheck", "6440 Gartenhaus", "6405 Eichum"):
            built.case("Projekt", rel_path)
            built.ingest("Projekt", rel_path)
        built.write()
        items = built.page("Projekte.html")
        start = built.page("index.html")
    finally:
        ledger.close(built.book)
    assert "<title>Projekte</title>" in items
    assert "<h1>Projekte</h1>" in items
    places = [items.index(f"<td>{num}</td>") for num in ("6440", "6405", "6378")]
    assert places == sorted(places)
    assert "3 Vorgänge · durchsuchbar · erzeugt 01.06.2030 03:00" in items
    assert '<div class="t">Projekte</div>' in start
    assert '<div class="t">Angebot</div>' in start
    assert "Übersicht des Scan-Rechners · erzeugt 01.06.2030 03:00" in start


def test_excluded_dossiers_are_not_in_the_list(world):
    world.case("Projekt", "6436 Torfeldaue")
    assignment = world.ingest("Projekt", "6436 Torfeldaue")
    page = assignment.dossier / dossier_sheets.PAGE
    text = page.read_text(encoding="utf-8")
    assert "excluded: null" not in text
    page.write_text(text.replace("tags:", "excluded: 2030-03-01\ntags:", 1), "utf-8")
    world.write()
    assert "Torfeldaue" not in world.page("Projekt.html")


# --- Update -----------------------------------------------------------------------------------


def test_update_without_processed_cases_writes_nothing(world):
    """The web pages stay identical in bytes and time."""
    world.case("Projekt", "6436 Torfeldaue")
    assignment = world.ingest("Projekt", "6436 Torfeldaue")
    web_output.maintain(world.round, book=world.book, process=[assignment.dossier_id])
    pages = [world.web / n for n in ("index.html", "Activity.html", "Projekt.html")]
    pages.append(assignment.dossier / dossier_sheets.WEB_PAGE)
    beforehand = [(p.read_bytes(), p.stat().st_mtime_ns) for p in pages]

    result = web_output.maintain(world.round, book=world.book, process=[])

    assert result == web_output.Result()
    assert [(p.read_bytes(), p.stat().st_mtime_ns) for p in pages] == beforehand


def test_update_writes_case_web_page_and_overview(world):
    world.case("Projekt", "6436 Torfeldaue")
    assignment = world.ingest("Projekt", "6436 Torfeldaue")

    result = web_output.maintain(
        world.round, book=world.book, process=[assignment.dossier_id], now=START
    )

    assert result.pages == ("index.html", "Activity.html", "Projekt.html", "Angebot.html")
    html = (assignment.dossier / dossier_sheets.WEB_PAGE).read_text(encoding="utf-8")
    assert "6436 — Torfeldaue" in html
    assert "Brief.txt" in html
    assert 'href="../../Web/index.html"' in html


def test_dossier_pages_counts_the_written_ones(world):
    """The number of pages written is right; a second time nothing is written."""
    ids = []
    for rel_path in ("6436 Torfeldaue", "6437 Ostau"):
        world.case("Projekt", rel_path)
        ids.append(world.ingest("Projekt", rel_path).dossier_id)
    first = web_output.dossier_page_write(world.round, ids)
    secondary = web_output.dossier_page_write(world.round, ids)
    assert (first, secondary) == (2, 0)


def test_unread_dossier_has_no_web_page(world):
    assert web_output.dossier_page_write(world.round, ["0123456789ab"]) == 0


# --- General ----------------------------------------------------------------------------------


def _five_free_folders(world: World) -> list[dossier_assignment.Assignment]:
    assignments = []
    for number in range(1, 6):
        rel_path = f"Ordner {number}"
        world.unit(rel_path, {"Notiz.txt": f"Inhalt {number}\n"})
        assignments.append(world.ingest("Allgemein", rel_path))
    world.case("Projekt", "101 Vorgang")
    world.ingest("Projekt", "101 Vorgang")
    return assignments


def test_general_lists_the_free_folders_not_the_cases(world_with_free_folders):
    """Columns Name, Dokumente, Stand; the start page names the number of folders."""
    world = world_with_free_folders
    _five_free_folders(world)
    world.write()

    page = world.page("Allgemein.html")
    for number in range(1, 6):
        assert f"Ordner {number}" in page
    assert "101 Vorgang" not in page
    for header in ("Name", "Dokumente", "Stand"):
        assert f"<th>{header}</th>" in page
    assert "Volltext" not in page
    start = world.page("index.html")
    assert ">5 Ordner<" in start
    assert 'href="Allgemein.html"' in start


def _zip(text: str, **more: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in {"innen.txt": text, **more}.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_general_does_not_call_a_file_unreadable_when_only_its_sheet_is_locked(
    world_with_free_folders,
):
    """Neither a loose file nor an archive because of one of its contents."""
    world = world_with_free_folders
    world.location.config_change({"features": {"archives": {"enabled": True}}})
    case = world.unit("Geräte", {"Notiz.txt": "eins\n", "Paket.zip": _zip("innen eins\n")})
    folder = world.ingest("Allgemein", "Geräte").dossier
    for name, content in (("Notiz.txt", b"zwei\n"), ("Paket.zip", _zip("innen zwei\n"))):
        (case / name).write_bytes(content)
        os.utime(case / name, (TIME.timestamp() + 60, TIME.timestamp() + 60))
    with (
        access.locked(analyses.path(folder, "Notiz.txt")),
        access.locked(analyses.path(folder, "Paket.zip › innen.txt")),
    ):
        assignment = world.ingest("Allgemein", "Geräte")
    was_read = manifest.read(world.location.work_dir, assignment.dossier_id)
    assert {o.rel_path for o in was_read.without_result} == {"Notiz.txt", "Paket.zip"}

    world.write()

    assert "Nicht lesbar" not in world.page("Allgemein.html")


def test_general_names_a_packed_file_with_one_missing_content(world_with_free_folders, monkeypatch):
    """The text of the other content does not hide it, however often it is read; nor does the
    locked sheet of the other content."""
    real = archives.fetch

    def fetch(path, members, target, **more):
        found = real(path, members, target, **more)
        return {name: place for name, place in found.items() if name != "weg.txt"}

    monkeypatch.setattr(archives, "fetch", fetch)
    world = world_with_free_folders
    world.location.config_change({"features": {"archives": {"enabled": True}}})
    case = world.unit("Geräte", {"Paket.zip": _zip("eins\n", **{"weg.txt": "fehlt\n"})})
    for _ in range(4):
        folder = world.ingest("Allgemein", "Geräte").dossier
        world.write()
        page = world.page("Allgemein.html")
        assert "Nicht lesbar (1)" in page
        assert "Paket.zip — ließ sich nicht lesen" in page

    (case / "Paket.zip").write_bytes(_zip("zwei\n", **{"weg.txt": "fehlt\n"}))
    os.utime(case / "Paket.zip", (TIME.timestamp() + 60, TIME.timestamp() + 60))
    with access.locked(analyses.path(folder, "Paket.zip › innen.txt")):
        world.ingest("Allgemein", "Geräte")
    world.write()
    assert "Nicht lesbar (1)" in world.page("Allgemein.html")


def test_general_names_a_mail_with_a_failed_attachment(world_with_free_folders, monkeypatch):
    """The text of the mail itself does not hide it."""
    message = email.message.EmailMessage()
    message["Subject"] = "Unterlagen"
    message.set_content("Anbei die Unterlagen.\n")
    message.add_attachment("Anhang\n", filename="weg.txt")
    real = reader.read

    def read(path, **arguments):
        if Path(path).name == "weg.txt":
            raise domain.Environment("geht nicht")
        return real(path, **arguments)

    monkeypatch.setattr(reader, "read", read)
    world = world_with_free_folders
    world.location.config_change({"features": {"archives": {"enabled": True}}})
    world.unit("Geräte", {"Post.eml": message.as_bytes()})
    for _ in range(2):
        assignment = world.ingest("Allgemein", "Geräte")
    case = manifest.read(world.location.work_dir, assignment.dossier_id)
    assert {f.rel_path: f.with_text for f in case.files} == {"Post.eml": True}

    world.write()

    page = world.page("Allgemein.html")
    assert "Nicht lesbar (1)" in page
    assert "Post.eml — ließ sich nicht lesen" in page


def test_general_does_not_call_a_file_unreadable_when_reading_more_of_it_failed(
    world_with_free_folders, monkeypatch
):
    """The text up to the page limit is there."""
    real = reader.read

    def cut(path, **arguments):
        return dataclasses.replace(real(path, **arguments), truncated=True, ocr_limit=30)

    def fails(path, **arguments):
        raise domain.Environment("geht nicht")

    world = world_with_free_folders
    world.location.config_change({"features": {"archives": {"enabled": True}}})
    world.unit("Geräte", {"Notiz.txt": "eins\n", "Paket.zip": _zip("innen\n")})
    monkeypatch.setattr(reader, "read", cut)
    world.ingest("Allgemein", "Geräte")
    world.location.config_change({"read": {"ocr_pages": 300}})
    monkeypatch.setattr(reader, "read", fails)
    assignment = world.ingest("Allgemein", "Geräte")
    case = manifest.read(world.location.work_dir, assignment.dossier_id)
    assert {o.rel_path for o in case.without_result} == {"Notiz.txt", "Paket.zip"}

    world.write()

    assert "Nicht lesbar" not in world.page("Allgemein.html")


def test_general_links_to_the_cleaned_name_of_a_free_folder(world_with_free_folders, monkeypatch):
    """Linux allows `:` on the server. Windows cannot create it, so `#` stands for it here."""
    forbidden = re.compile(r'[\x00-\x1f<>:"/\\|?*#]')
    monkeypatch.setattr(rel_path_text, "FORBIDDEN_IN_FILE_NAMES", forbidden)
    world = world_with_free_folders
    world.unit("Geräte#1", {"Anleitung.txt": "Anleitung\n"})
    folder = world.ingest("Allgemein", "Geräte#1").dossier
    world.write()
    page = world.page("Allgemein.html")
    assert "#" not in folder.name
    assert f'href="../Allgemein/{folder.name}/{dossier_sheets.WEB_PAGE}"' in page
    assert ">Geräte#1</a>" in page


def test_free_folder_has_web_page_linking_to_general(world_with_free_folders):
    world = world_with_free_folders
    world.unit("Geräte", {"Anleitung.txt": "Anleitung\n"})
    assignment = world.ingest("Allgemein", "Geräte")
    web_output.dossier_page_write(world.round, [assignment.dossier_id])
    html = (assignment.dossier / dossier_sheets.WEB_PAGE).read_text(encoding="utf-8")
    assert "Anleitung.txt" in html
    assert 'href="../../Web/Allgemein.html"' in html
    assert "Projektübersicht" not in html
    assert 'id="view-hub"' not in html


def test_general_lists_files_that_could_not_be_read(world_with_free_folders):
    """ "<file> — ließ sich nicht lesen" with a note about "nochmal"."""
    world = world_with_free_folders
    world.location.config_change({"read": {}})
    world.unit("Geräte", {"Anleitung.txt": "Anleitung\n"})
    assignment = world.ingest("Allgemein", "Geräte")
    case = manifest.read(world.location.work_dir, assignment.dossier_id)
    broken = dataclasses.replace(
        case, without_result=(manifest.WithoutResult(rel_path="kaputt.pdf", reason="error"),)
    )
    manifest.write(world.location.work_dir, broken)

    world.write()

    page = world.page("Allgemein.html")
    assert "Nicht lesbar (1)" in page
    assert "kaputt.pdf — ließ sich nicht lesen" in page
    assert "versuch&#x27;s nochmal bei Projekt Geräte" in page
    assert "Bitte am Arbeitsplatz" not in page


def test_general_lists_files_that_could_not_be_read_in_english(world_with_free_folders):
    """The reason "nicht lesbar" comes from the catalog under `en`, not as a German copy."""
    world = world_with_free_folders
    world.location.config_change({"read": {}, "language": "en"})
    world.unit("Geräte", {"Anleitung.txt": "Anleitung\n"})
    assignment = world.ingest("Allgemein", "Geräte")
    case = manifest.read(world.location.work_dir, assignment.dossier_id)
    broken = dataclasses.replace(
        case, without_result=(manifest.WithoutResult(rel_path="kaputt.pdf", reason="timeout"),)
    )
    manifest.write(world.location.work_dir, broken)

    world.write()

    page = world.page("Allgemein.html")
    assert "kaputt.pdf — took too long twice" in page
    assert "zu lange" not in page


def test_general_keeps_listing_a_file_after_it_was_given_up(world_with_free_folders, monkeypatch):
    """After the second failure the file leaves "without result"; the page still names it, once
    and with the kind of the failure."""
    world = world_with_free_folders
    world.unit("Geräte", {"Anleitung.txt": "Anleitung\n", "lang.txt": "zwei\n"})
    real = reader.read

    def read(path, **arguments):
        if Path(path).name == "lang.txt":
            raise domain.Timeout("Frist überschritten")
        return real(path, **arguments)

    monkeypatch.setattr(reader, "read", read)
    for _ in range(3):
        assignment = world.ingest("Allgemein", "Geräte")
    case = manifest.read(world.location.work_dir, assignment.dossier_id)
    assert case.without_result == ()

    world.write()

    page = world.page("Allgemein.html")
    assert "Nicht lesbar (1)" in page
    assert page.count("lang.txt — hat zweimal zu lange gebraucht") == 1


# --- Dossier structure ------------------------------------------------------------------------

STRUCTURE_CONFIG = {
    "dossier": {
        "header_fields": [
            {"name": "auftraggeber", "type": "text", "caption": "Auftraggeber", "header": True},
            {"name": "condition", "type": "value", "value_list": "conditions"},
        ],
        "value_lists": [{"name": "conditions", "values": ["läuft", "rests", "finished"]}],
        "page": [
            {
                "title": "Kurzbild",
                "source": "ai",
                "snippet": [
                    {
                        "part": "short_image",
                        "instruction": "Ein Satz.",
                        "fields": [{"name": "summary", "type": "text"}],
                    }
                ],
            },
            {
                "title": "Termine",
                "source": "ai",
                "snippet": [
                    {
                        "part": "appointments",
                        "instruction": "Termine.",
                        "fields": [{"name": "begin", "type": "date", "caption": "Beginn"}],
                    }
                ],
                "links": True,
            },
        ],
    }
}


def _structure(world: World) -> dict:
    return json.loads(
        (world.location.memory / "_Dossier_Structure.json").read_text(encoding="utf-8")
    )


def test_dossier_structure_lists_parts_fields_header_and_value_lists(world):
    """Without instructions, without empty keys, without `kopf` marker."""
    world.location.config_change(STRUCTURE_CONFIG)
    world.write()
    structure = _structure(world)

    assert structure["header"]["file"] == "header.json"
    assert structure["header"]["fields"] == [
        {"name": "auftraggeber", "type": "text", "caption": "Auftraggeber"},
        {"name": "condition", "type": "value", "value_list": "conditions"},
    ]
    assert [(s["file"], s["section"]) for s in structure["snippet"]] == [
        ("short_image.json", "Kurzbild"),
        ("appointments.json", "Termine"),
    ]
    assert structure["value_lists"]["conditions"] == ["läuft", "rests", "finished"]
    assert "_Parts" in structure["hint"]
    assert "header.json" in structure["hint"]
    text = json.dumps(structure, ensure_ascii=False)
    assert "instruction" not in text
    assert '"header": true' not in text
    assert '""' not in text
    assert [f["name"] for f in structure["snippet"][0]["fields"]][0] == "summary"


def test_dossier_structure_lists_parties_when_feature_is_on(world):
    """Block `beteiligte` with the file of the list and its fields (without
    instructions), between snippets and value lists."""
    world.location.config_change(STRUCTURE_CONFIG)
    parties = {"enabled": True, "fields": test_locations.GERMAN_PARTY_FIELDS}
    world.location.config_change({"features": {"parties": parties}})
    world.write()
    structure = _structure(world)

    assert list(structure)[1:4] == ["snippet", "parties", "value_lists"]
    assert structure["parties"] == {
        "file": "parties_list.json",
        "fields": [
            {"name": "role", "type": "values", "caption": "Rolle", "value_list": "roles"},
            {"name": "company", "type": "text", "caption": "Firma"},
        ],
    }
    assert "instruction" not in json.dumps(structure, ensure_ascii=False)


def test_dossier_structure_without_parties_when_feature_is_off(world):
    world.location.config_change(STRUCTURE_CONFIG)
    world.write()
    assert "parties" not in _structure(world)


def test_dossier_structure_names_what_the_workstation_needs_for_findings(world):
    """File, folder in the inbox, filter text with checksum and what counts as a contradiction."""
    world.location.config_change({"dossier": {"findings_filter": "Only sums count."}})
    world.write()
    assert _structure(world)["findings"] == {
        "file": "findings.json",
        "inbox": "findings",
        "filter": "Only sums count.",
        "filter_checksum": findings.filter_checksum("Only sums count."),
        "definition": ai_jobs.FINDING_DEFINITION,
    }


def test_dossier_structure_without_filter_text_has_no_filter(world):
    world.write()
    assert list(_structure(world)["findings"]) == ["file", "inbox", "definition"]


def test_dossier_structure_written_only_on_change(world):
    """Same content leaves the file time; a changed one is rewritten."""
    world.location.config_change(STRUCTURE_CONFIG)
    world.write()
    file = world.location.memory / "_Dossier_Structure.json"
    time_beforehand = file.stat().st_mtime_ns

    world.write()
    assert file.stat().st_mtime_ns == time_beforehand

    world.location.config_change(
        {"dossier": {"value_lists": [{"name": "conditions", "values": ["läuft"]}]}}
    )
    world.write()
    assert _structure(world)["value_lists"]["conditions"] == ["läuft"]


def test_error_in_dossier_structure_does_not_stop_the_pages(world, caplog):
    """The remaining pages are written, the warning is in the log."""
    world.location.config_change({"dossier": {"page": []}})
    with caplog.at_level(logging.WARNING):
        written = world.write()
    assert "index.html" in written
    assert not (world.location.memory / web_folder.DOSSIER_STRUCTURE).exists()
    assert any("dossier structure skipped" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    ("language", "shown"), [("de", "Aktenaufbau"), ("en", "Dossier structure")]
)
def test_error_in_dossier_structure_name_comes_from_catalog(world, language, shown):
    """Remainder search R1: the name in the list of failed by-products, in the language."""
    world.location.config_change({"language": language, "dossier": {"page": []}})
    log.forget_by_products()
    world.write()
    assert [what for what, _ in log.failure_by_products()] == [shown]
    log.forget_by_products()


@pytest.mark.parametrize(
    ("language", "shown"),
    [("de", "Webseite von 6436 Torfeldaue"), ("en", "Web page of 6436 Torfeldaue")],
)
def test_failed_dossier_web_page_name_comes_from_catalog(
    world, monkeypatch, caplog, language, shown
):
    """Remainder search R1: display in the language, log line fixed in English."""
    world.case("Projekt", "6436 Torfeldaue")
    assignment = world.ingest("Projekt", "6436 Torfeldaue")
    world.location.config_change({"language": language})

    def breaks(*arguments, **more):
        raise RuntimeError("broken")

    monkeypatch.setattr(dossier_publish, "web_page", breaks)
    log.forget_by_products()
    with caplog.at_level(logging.WARNING):
        written = web_output.dossier_page_write(world.round, [assignment.dossier_id])
    assert written == 0
    assert [what for what, _ in log.failure_by_products()] == [shown]
    assert "web page of 6436 Torfeldaue skipped (broken)" in caplog.text
    log.forget_by_products()


def test_dossier_structure_with_malformed_shape_is_a_unit_error(world):
    world.location.config_change({"dossier": {"page": []}})
    with pytest.raises(domain.UnitError):
        web_output.dossier_structure(world.round)


# --- Changed filter text ----------------------------------------------------------------------

FILTER = "Only sums count."


def _hidden(world: World, name: str, *, show: bool = False) -> Path:
    """A read and filled dossier with one contradiction judged by `FILTER`."""
    world.case("Projekt", name)
    assignment = world.ingest("Projekt", name)
    found = findings.Finding(
        id="a3f9c1",
        kind=findings.UNCLEAR,
        subject="Liefertag",
        places=(findings.Place(checksum="", rel_path="Brief.txt", date="", value="Woche 5"),),
        what="",
        found_by="key_facts",
        found_on="2030-06-01",
        filter=findings.Judgement(show=show, reason="", checksum=findings.filter_checksum(FILTER)),
    )
    parts = {"about_what": {"summary": name}, dossier_parts.FINDINGS: findings.dump([found])}
    dossier_publish.change(
        assignment.dossier,
        lambda _: dossier_parts.Change(state={"base": []}, parts=parts),
        dossier_id=assignment.dossier_id,
        values=dossier_publish.values(world.round),
    )
    return assignment.dossier


def _shows(dossier: Path) -> bool:
    return "Woche 5" in (dossier / dossier_sheets.PAGE).read_text(encoding="utf-8")


def _filter(world: World, text: str) -> None:
    world.location.config_change({"dossier": {"findings_filter": text}})


@pytest.fixture
def filtered(world):
    """The dossier structure stands with the filter text by which the dossiers are judged."""
    _filter(world, FILTER)
    web_output.dossier_structure_write(world.round)
    return world


@pytest.mark.parametrize("text", ["", "Only dates count."])
def test_changed_filter_text_shows_what_was_hidden(filtered, text):
    dossier = _hidden(filtered, "6436 Torfeldaue")
    assert not _shows(dossier)
    _filter(filtered, text)
    assert web_output.dossier_structure_write(filtered.round) is True
    assert _shows(dossier)
    assert "Woche 5" in (dossier / dossier_sheets.WEB_PAGE).read_text(encoding="utf-8")


def test_only_dossiers_with_a_hidden_one_are_rebuilt(filtered, monkeypatch):
    hidden = _hidden(filtered, "6436 Torfeldaue")
    _hidden(filtered, "6437 Ostau", show=True)
    filtered.case("Projekt", "6438 Westau")
    filtered.ingest("Projekt", "6438 Westau")
    built = places.with_write(monkeypatch, "vbkb.tasks.dossier_publish.maintain")
    _filter(filtered, "")
    web_output.dossier_structure_write(filtered.round)
    assert [call.args[0] for call in built.calls] == [hidden]


def test_unchanged_filter_text_reads_no_dossier(filtered, monkeypatch):
    places.trap(monkeypatch, "vbkb.storage.dossier_key.read_all")
    assert web_output.dossier_structure_write(filtered.round) is False
    filtered.location.config_change(STRUCTURE_CONFIG)
    assert web_output.dossier_structure_write(filtered.round) is True


@pytest.mark.parametrize("content", [None, "{broken"])
def test_without_a_usable_dossier_structure_the_text_counts_as_changed(world, content):
    _filter(world, FILTER)
    dossier = _hidden(world, "6436 Torfeldaue")
    if content is not None:
        (world.location.memory / web_folder.DOSSIER_STRUCTURE).write_text(content, "utf-8")
    _filter(world, "")
    web_output.dossier_structure_write(world.round)
    assert _shows(dossier)


def test_a_broken_dossier_does_not_hold_up_the_others(filtered, monkeypatch, caplog):
    """It is reported, not repeated: otherwise every run would read all dossiers."""
    dossiers = [_hidden(filtered, name) for name in ("6436 Torfeldaue", "6437 Ostau")]
    _filter(filtered, "")
    log.forget_by_products()
    with monkeypatch.context() as patch:
        broken = OSError("share gone")
        built = places.feed(patch, "vbkb.tasks.dossier_publish.maintain", error=broken)
        assert web_output.dossier_structure_write(filtered.round) is True
    failed = built.calls[0].args[0]
    assert [_shows(dossier) for dossier in dossiers] == [d != failed for d in dossiers]
    assert [what for what, _ in log.failure_by_products()] == [f"Webseite von {failed.name}"]
    assert f"web page of {failed.name} skipped" in caplog.text
    log.forget_by_products()
    assert "filter" not in _structure(filtered)["findings"]


def test_aborted_rebuild_is_repeated_by_the_next_run(filtered, monkeypatch):
    dossier = _hidden(filtered, "6436 Torfeldaue")
    _filter(filtered, "")
    with monkeypatch.context() as patch:
        places.feed(patch, "vbkb.tasks.dossier_publish.maintain")
        with pytest.raises(places.ProcessDies):
            web_output.dossier_structure_write(filtered.round)
    assert _structure(filtered)["findings"]["filter"] == FILTER
    web_output.dossier_structure_write(filtered.round)
    assert _shows(dossier)


def test_with_a_malformed_shape_the_change_waits(filtered, monkeypatch):
    places.trap(monkeypatch, "vbkb.storage.dossier_key.read_all")
    filtered.location.config_change({"dossier": {"page": [], "findings_filter": ""}})
    with pytest.raises(domain.UnitError):
        web_output.dossier_structure_write(filtered.round)
    assert _structure(filtered)["findings"]["filter"] == FILTER


# --- Customization ----------------------------------------------------------------------------


def _customization(world: World) -> str:
    return (world.location.memory / web_folder.CUSTOMIZATION).read_text(encoding="utf-8")


def test_customization_lies_in_memory_with_the_deviations(world):
    """A changed setting with its value; one at its default is not there."""
    world.location.config_change({"times": {"tick_s": 120}})
    world.write()
    page = _customization(world)
    assert "| `times.tick_s` | `120` |" in page
    assert "times.quiet_window_start" not in page


def test_customization_of_an_unchanged_installation_names_only_what_is_set(world):
    """The default goes through the same normalization as the value of the round: filled-in
    fields of the object lists and resolved `%VAR%` paths are no deviation."""
    world.write()
    page = _customization(world)
    for key in ("dossier.page", "features.parties.fields", "machine.tar"):
        assert f"`{key}`" not in page, key
    assert "| `machine.memory` |" in page


def test_customization_finds_the_add_ons_like_the_round(world, monkeypatch):
    """The module directory gets the same `addon_paths` as in the round (twins are found)."""
    seen = {}
    original = module_directory.directory

    def directory(*arguments, **more):
        seen.update(more)
        return original(*arguments, **more)

    monkeypatch.setattr(module_directory, "directory", directory)
    web_output.customization(world.round)
    assert seen["addon_paths"] == world.round.value(module_directory.ADDON_PATHS)


def test_customization_hides_the_excluded_folders(world):
    world.location.config_change({"storage": {"sources": _sources({"type": "Allgemein"})}})
    sources = world.round.value("storage.sources")
    sources[0]["exclude"] = ["Personalakten"]
    world.location.config_change({"storage": {"sources": sources}})
    world.write()
    page = _customization(world)
    assert "| `storage.sources` |" in page
    assert "Personalakten" not in page


def test_customization_written_only_on_change(world):
    """Same customization leaves the file time; a changed one is rewritten."""
    world.write()
    file = world.location.memory / web_folder.CUSTOMIZATION
    time_beforehand = file.stat().st_mtime_ns

    world.write()
    assert file.stat().st_mtime_ns == time_beforehand

    world.location.config_change({"times": {"tick_s": 120}})
    world.write()
    assert "`times.tick_s`" in _customization(world)


def test_error_in_customization_does_not_stop_the_pages(world, monkeypatch, caplog):
    """The pages and the dossier structure are written, the warning is in the log."""

    def breaks(round_):
        raise RuntimeError("broken")

    monkeypatch.setattr(web_output, "customization", breaks)
    world.location.config_change({"language": "de"})
    log.forget_by_products()
    with caplog.at_level(logging.WARNING):
        written = world.write()
    assert "index.html" in written
    assert (world.location.memory / web_folder.DOSSIER_STRUCTURE).exists()
    assert not (world.location.memory / web_folder.CUSTOMIZATION).exists()
    assert "customization skipped (broken)" in caplog.text
    assert [what for what, _ in log.failure_by_products()] == ["Anpassung"]
    log.forget_by_products()


def test_the_pages_need_a_memory(world):
    """If the memory is missing, the web output does not create it."""
    round_ = world.round
    memory = locations.compose(round_).memory
    for path in sorted(memory.rglob("*"), reverse=True):
        path.rmdir() if path.is_dir() else path.unlink()
    memory.rmdir()
    with pytest.raises(FileNotFoundError):
        web_output.overview_write(round_, book=world.book)
    assert not memory.exists()


def test_all_dossiers_are_found_in_the_directory(world):
    """The links of the activity lead to dossiers that exist."""
    world.case("Projekt", "6436 Torfeldaue")
    assignment = world.ingest("Projekt", "6436 Torfeldaue")
    directory = dossier_key.read_all(locations.compose(world.round))
    assert assignment.dossier_id in directory.dossiers
    world.write()
    assert "../Projekt/6436 Torfeldaue/_Project.html" in world.page("Activity.html")


# --- Page "KI-Kontingent" ---------------------------------------------------------------------

AI_PAGE = "AI-Quota.html"


def _ai(world: World, connector=example.CONNECTOR) -> heartbeat.Ai:
    return heartbeat.Ai(connector=connector, lock=world.location.work_dir / "ai-lock.lock")


def _ai_page(world: World, ai: heartbeat.Ai, round_=None) -> str:
    web_output.ai_page_write(round_ or world.round, book=world.book, ai=ai)
    return world.page(AI_PAGE)


def _request(world: World, case: str, dossier_id: str | None = None) -> None:
    """A dossier request in the inbox; with a dossier ID also read in (`nochmal` line)."""
    box = locations.compose(world.round).inbox
    (box / "hub").mkdir(parents=True, exist_ok=True)
    content = {"case": case, "type": domain.RequestType.HUB.value, "time": "2030-06-01"}
    (box / "hub" / f"{case}.json").write_text(json.dumps(content), encoding="utf-8")
    if dossier_id is not None:
        [request] = [a for a in inbox.requests(box, domain.RequestType.HUB) if a.case == case]
        ledger.once_more_enter(world.book, dossier_id=dossier_id, who="PC-07", request=request.file)


def test_with_ai_round_the_page_comes_last_and_start_page_links_it(world):
    """Start page, activity, lists, then KI-Kontingent;
    the start page carries the card."""
    written = world.write(ai=_ai(world))
    assert written == (
        "index.html",
        "Activity.html",
        "Projekt.html",
        "Angebot.html",
        AI_PAGE,
    )
    assert f'href="{AI_PAGE}"' in world.page("index.html")
    assert "KI-Anschluss: example" in world.page(AI_PAGE)


def test_ai_page_written_only_when_content_changed(world):
    """Five minutes later with the same values it stays as it is; if a value
    changes, it is rewritten."""
    ai = _ai(world)
    assert web_output.ai_page_write(world.round, book=world.book, ai=ai) is True
    file = world.web / AI_PAGE
    beforehand = file.stat().st_mtime_ns
    world.fake_clock.before_places(timedelta(minutes=5))
    assert web_output.ai_page_write(world.round, book=world.book, ai=ai) is False
    assert file.stat().st_mtime_ns == beforehand
    no = _ai(world, example.connector(no=True))
    _request(world, "6223")
    assert web_output.ai_page_write(world.round, book=world.book, ai=no) is True
    assert "6223 · wartet: Beispiel-Anschluss sagt nein" in world.page(AI_PAGE)


def test_without_ai_round_neither_page_nor_card(world):
    """Off means off: an existing page disappears together with the card."""
    world.write(ai=_ai(world))
    world.write()
    assert not (world.web / AI_PAGE).exists()
    assert "KI-Kontingent" not in world.page("index.html")


def test_request_with_dossier_size_and_decline(world):
    """The request already read in, listed by the dossier name with the amount
    of text of its core documents and the connector's decline; one not yet read in, with the
    case as requested."""
    world.location.config_change({"read": {"core_documents": ["vertrag"]}})
    world.case("Projekt", "6223 Ostau", {"Vertrag.txt": "v" * 3000, "Brief.txt": "Brief\n"})
    assignment = world.ingest("Projekt", "6223 Ostau")
    _request(world, "6223", assignment.dossier_id)
    _request(world, "6224")
    until = START + timedelta(hours=2)
    no = example.connector(no=True, until=until, reason="Anbieter lehnt ab")
    page = _ai_page(world, _ai(world, no))
    assert "6223 Ostau · 3 KB · wartet bis 05:00: Anbieter lehnt ab" in page
    assert "6224 · wartet bis 05:00: Anbieter lehnt ab" in page
    assert "2 offen" in page
    assert assignment.dossier_id not in page


def test_parties_to_catch_up_and_old_stock(world):
    """ "1 Beteiligte nachzuholen" (filled dossier, occurrences without list); the
    archived cases with state and forecast only at `ai.legacy_prepare`, otherwise they rest."""
    world.location.config_change(
        {"features": {"parties": {"enabled": True}}, "ai": {"legacy_prepare": False}}
    )
    world.case(
        "Projekt", "6223 Ostau", {"Brief.txt": "Muster GmbH\nHafenweg 1\n24103 Ostau\nGruss\n"}
    )
    assignment = world.ingest("Projekt", "6223 Ostau")
    dossier_parts.change(assignment.dossier, lambda _: dossier_parts.Change(state={"base": []}))

    page = _ai_page(world, _ai(world))
    assert "1 Beteiligte nachzuholen" in page
    assert "Archive ruhen" in page

    world.location.config_change({"ai": {"legacy_prepare": True}})
    page = _ai_page(world, _ai(world))
    assert "1 befüllt, 0 offen; nichts offen" in page  # the files are older than the active days


def _with_parties(world: World, rel_path: str, *, filled: bool) -> dossier_assignment.Assignment:
    """A read-in dossier with occurrences of parties and without a list of them; the feature is
    switched on."""
    world.case("Projekt", rel_path, {"Brief.txt": f"Muster GmbH\nHafenweg 1\n24103 {rel_path}\n"})
    assignment = world.ingest("Projekt", rel_path)
    if filled:
        dossier_parts.change(assignment.dossier, lambda _: dossier_parts.Change(state={"base": []}))
    return assignment


def test_ai_page_reads_only_the_state_and_of_filled_dossiers_the_parties(world, monkeypatch):
    """Built at every tick over all dossiers: no text blocks, and manifest and parties list only
    where parties can be due at all."""
    world.location.config_change({"features": {"parties": {"enabled": True}}})
    filled = _with_parties(world, "6223 Ostau", filled=True)
    unfilled = _with_parties(world, "6224 Westau", filled=False)
    _ai_page(world, _ai(world))  # the stock is remembered from here on
    was_read = []
    original = files.read_bytes

    def read_bytes(path):
        was_read.append(Path(path))
        return original(path)

    monkeypatch.setattr(files, "read_bytes", read_bytes)
    assert "1 Beteiligte nachzuholen" in _ai_page(world, _ai(world))

    def parts(assignment):
        folder = dossier_parts.parts_folder(assignment.dossier)
        return sorted(p.name for p in was_read if p.parent == folder)

    assert parts(filled) == [f"{dossier_parts.PARTIES}.json", dossier_parts.STATE]
    assert parts(unfilled) == [dossier_parts.STATE]
    manifests = world.round.start.work_dir / manifest.MANIFEST_FOLDER
    assert [p.stem for p in was_read if p.parent == manifests] == [filled.dossier_id]


def test_task_list_is_not_asked_without_an_open_resting_case(world, monkeypatch):
    """The page has just counted them: with none open, no dossier is read for the line of the
    initial fills."""
    world.location.config_change({"ai": {"legacy_prepare": True}})
    assignment = _skeleton(world, active=False)
    notes_read = []
    original = human_task.note_read

    def note_read(dossier, blocks):
        notes_read.append(Path(dossier))
        return original(dossier, blocks)

    monkeypatch.setattr(human_task, "note_read", note_read)
    no = _declining(domain.AiCategory.LEGACY, reason="nur im Zeitfenster")
    assert "Archive warten" in _ai_page(world, _ai(world, no))
    assert notes_read == [assignment.dossier]  # only the task list reads the notes
    dossier_parts.change(assignment.dossier, lambda _: dossier_parts.Change(state={"base": []}))
    notes_read.clear()
    page = _ai_page(world, _ai(world, no))
    assert "1 befüllt, 0 offen" in page and "Archive warten" not in page
    assert notes_read == []


def test_parties_list_broken_is_due_and_locked_leaves_the_dossier_out(world):
    """A broken list counts as none. Not readable right now: the dossier does not count at all;
    a locked text block, which the page does not need, changes nothing."""
    world.location.config_change(
        {"features": {"parties": {"enabled": True}}, "ai": {"legacy_prepare": True}}
    )
    assignment = _with_parties(world, "6223 Ostau", filled=True)
    case = manifest.read(world.round.start.work_dir, assignment.dossier_id)
    state = {"parties_base": manifest.occurrence_imprint(case)}
    change = dossier_parts.Change(state=state, parts={dossier_parts.PARTIES: {"parties": []}})
    dossier_parts.change(assignment.dossier, lambda _: change)
    folder = dossier_parts.parts_folder(assignment.dossier)
    listed = folder / f"{dossier_parts.PARTIES}.json"
    page = _ai_page(world, _ai(world))
    assert "0 Beteiligte nachzuholen" in page and "1 befüllt" in page
    with access.locked(listed):
        assert "0 befüllt" in _ai_page(world, _ai(world))
    (folder / "edit.md").write_text("x", encoding="utf-8")
    with access.locked(folder / "edit.md"):
        assert "1 befüllt" in _ai_page(world, _ai(world))
    huge_number = b'{"parties": ' + b"9" * 5000 + b"}"
    for broken in (b"{", b"null", b"[]", b"\xff", huge_number):
        listed.write_bytes(broken)
        page = _ai_page(world, _ai(world))
        assert "1 Beteiligte nachzuholen" in page and "1 befüllt" in page


def _declining(
    *categories: domain.AiCategory, until: datetime | None = None, reason: str
) -> domain.AiConnector:
    """The example connector that refuses only the given categories, like the brake outside
    the time window (`legacy` no, maintenance yes)."""

    def may_launch(
        settings, category: domain.AiCategory, size: int, task_type: str | None
    ) -> domain.AiRelease:
        if category in categories:
            return domain.AiRelease(allowed=False, until=until, reason=reason)
        return domain.AiRelease(allowed=True)

    return dataclasses.replace(example.connector(), may_launch=may_launch)


def _skeleton(world: World, *, active: bool = True) -> dossier_assignment.Assignment:
    """A read-in dossier that is not filled yet; `active`: changed a day ago (its initial fill
    is due), otherwise resting (files of `TIME`, older than the active days)."""
    time = START - timedelta(days=1) if active else TIME
    world.location.case_create("Projekt", "6223 Ostau", {"Brief.txt": "Brief\n"}, time=time)
    return world.ingest("Projekt", "6223 Ostau")


def test_initial_fill_line_missing_when_no_initial_fill_is_open(world):
    """The brake refuses `legacy` (outside the window), maintenance runs; without an open
    initial fill nothing waits → no line "Archive warten", also with a filled dossier."""
    world.location.config_change({"ai": {"legacy_prepare": False}})
    no = _declining(domain.AiCategory.LEGACY, reason="nur im Zeitfenster")
    page = _ai_page(world, _ai(world, no))
    assert "Archive warten" not in page

    assignment = _skeleton(world, active=False)
    dossier_parts.change(assignment.dossier, lambda _: dossier_parts.Change(state={"base": []}))
    page = _ai_page(world, _ai(world, no))
    assert "Archive warten" not in page

    world.location.config_change({"ai": {"legacy_prepare": True}})
    page = _ai_page(world, _ai(world, no))
    assert "Archive warten" not in page


def test_initial_fill_of_a_resting_case_waits_only_with_preparing_the_legacy(world):
    """A resting dossier not yet filled gets its initial fill only with
    `ai.legacy_prepare` (`task_list.build`); without it nothing waits for the brake → no line."""
    world.location.config_change({"ai": {"legacy_prepare": False}})
    _skeleton(world, active=False)
    no = _declining(domain.AiCategory.LEGACY, reason="nur im Zeitfenster")
    page = _ai_page(world, _ai(world, no))
    assert "Archive warten" not in page

    world.location.config_change({"ai": {"legacy_prepare": True}})
    page = _ai_page(world, _ai(world, no))
    assert "<p>Archive warten: nur im Zeitfenster</p>" in page
    assert "0 befüllt, 1 offen" in page


def test_cases_before_the_cutoff_date_count_on_their_own(world):
    """Neither open nor in the forecast, and nothing waits for the brake; the number stands there
    only with a cutoff date. The cutoff date itself (that of the files, `TIME`) counts as new."""
    _skeleton(world, active=False)
    no = _declining(domain.AiCategory.LEGACY, reason="nur im Zeitfenster")
    open_ = "0 befüllt, 1 offen; fertig in etwa: nicht abzuschätzen"
    page = _ai_page(world, _ai(world, no))
    assert open_ in page and "nur Volltext" not in page

    world.location.config_change({"ai": {"legacy_prepare_from": "2030-03-04"}})
    page = _ai_page(world, _ai(world, no))
    assert "0 befüllt, 1 offen, 0 nur Volltext; fertig in etwa: nicht abzuschätzen" in page
    assert "Archive warten" in page

    world.location.config_change({"ai": {"legacy_prepare_from": "2030-03-05"}})
    page = _ai_page(world, _ai(world, no))
    assert "0 befüllt, 0 offen, 1 nur Volltext; nichts offen" in page
    assert "Archive warten" not in page


def test_initial_fill_line_missing_for_a_dossier_without_documents(world):
    """An empty case folder gets a dossier that stays unfilled, but the task list never
    plans its initial fill → no line, also with `ai.legacy_prepare`."""
    world.location.case_create("Projekt", "6223 Ostau", {})
    world.ingest("Projekt", "6223 Ostau")
    world.location.config_change({"ai": {"legacy_prepare": True}})
    no = _declining(domain.AiCategory.LEGACY, reason="nur im Zeitfenster")
    page = _ai_page(world, _ai(world, no))
    assert "Archive warten" not in page


def test_initial_fill_line_missing_when_the_initial_fill_was_given_up(world):
    """An initial fill given up after `LIMIT` failures is no longer on the task list
    → no line; the page counts from the same list as the AI round."""
    assignment = _skeleton(world, active=False)
    world.location.config_change({"ai": {"legacy_prepare": True}})
    no = _declining(domain.AiCategory.LEGACY, reason="nur im Zeitfenster")
    assert "Archive warten" in _ai_page(world, _ai(world, no))

    listed = task_list.build(world.round, world.book, now=START, switch=task_list.Switch())
    [item] = [
        i
        for i in listed.item
        if i.dossier_id == assignment.dossier_id and i.step is domain.AiStep.INITIAL_FILL
    ]
    for number in range(tally_rule.LIMIT):
        attempt = ledger.attempt_begin(
            world.book,
            kind=domain.AttemptType.AI,
            dossier_id=assignment.dossier_id,
            run=f"ki_runde-20300601T00000{number}-aaaaaa",
            unit=domain.AttemptAi(step=domain.AiStep.INITIAL_FILL, inputs=item.inputs),
        )
        ledger.attempt_finish(world.book, attempt.id, domain.Result.ERROR, "kaputt")
    assert "Archive warten" not in _ai_page(world, _ai(world, no))


def test_initial_fill_waits_on_its_own_line_when_one_is_open(world):
    """With an open initial fill of a resting case the refusal of `legacy` stands on its own
    line "Archive warten[ bis …]: <reason>", above the state of the legacy. Maintenance is
    allowed and shows no wait."""
    _skeleton(world, active=False)
    world.location.config_change({"ai": {"legacy_prepare": True}})
    no = _declining(domain.AiCategory.LEGACY, reason="nur im Zeitfenster")
    page = _ai_page(world, _ai(world, no))
    assert "<p>Archive warten: nur im Zeitfenster</p>" in page
    assert page.index("Archive warten") < page.index("0 befüllt, 1 offen")

    until = START + timedelta(hours=2)
    no = _declining(domain.AiCategory.LEGACY, until=until, reason="Tagesanteil voll")
    page = _ai_page(world, _ai(world, no))
    assert "<p>Archive warten bis 05:00: Tagesanteil voll</p>" in page
    assert page.count("Tagesanteil voll") == 1

    page = _ai_page(world, _ai(world))
    assert "Archive warten" not in page


@pytest.mark.parametrize("legacy_prepare", [False, True])
def test_initial_fill_of_a_running_case_shows_no_waiting_line(world, legacy_prepare):
    """The initial fill of a running case is maintenance: a refused `legacy` does not hold
    it → no line "Archive warten"."""
    _skeleton(world)
    world.location.config_change({"ai": {"legacy_prepare": legacy_prepare}})
    no = _declining(domain.AiCategory.LEGACY, reason="nur im Zeitfenster")
    page = _ai_page(world, _ai(world, no))
    assert "Archive warten" not in page
    assert "nur im Zeitfenster" not in page


def test_initial_fill_line_missing_when_only_maintenance_is_refused(world):
    """An open initial fill, but only maintenance is refused → the refusal stands with
    maintenance, no line "Archive warten"."""
    _skeleton(world)
    no = _declining(domain.AiCategory.MAINTENANCE, reason="Pflegefenster voll")
    page = _ai_page(world, _ai(world, no))
    assert "Pflegefenster voll" in page
    assert "Archive warten" not in page


def test_ai_page_without_connector_says_switched_off(world):
    page = _ai_page(world, _ai(world, connector=None))
    assert "KI abgeschaltet: kein KI-Anschluss eingestellt" in page
    assert "KI-Anschluss:" not in page


def test_core_document_kb_counts_the_beginning_only(world):
    world.location.config_change({"read": {"core_documents": ["vertrag"]}})
    world.case("Projekt", "6224 Neuau", {"Vertrag.txt": "a" * 50_000})
    assignment = world.ingest("Projekt", "6224 Neuau")
    kb = web_output.core_document_kb(world.round, assignment.dossier_id)
    assert kb == math.ceil(document_rule.BEGINNING_CHAR / 1024)
