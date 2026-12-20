"""Tests for `tasks.quote_search`: find the predecessor via shared checksums and note it in the
dossiers.

The first part computes with inventory entries in memory (index, frequency, coverage, candidates),
the second reads real cases and lets the search run.
"""

import dataclasses
import itertools
import logging
import string
from datetime import datetime
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from tests.environment import places
from vbkb.config import settings
from vbkb.render import wording
from vbkb.storage import dossier_key, dossier_parts, dossier_sheets, file_store, ledger, manifest
from vbkb.tasks import case_read, dossier_assignment, dossier_publish, quote_search

PATTERN = r"^(?P<number>\d{4,5})[ _](?P<name>.+)$"
TIME = datetime(2030, 3, 4, 10, 20, 30)
VALUES = quote_search.Values(
    from_="Angebot", to="Projekt", coverage=0.8, min_rarely=5, rarely_limit=5
)
_RUNS = itertools.count(1)


# === Computing with inventory entries ============================================================


def _totals(prefix: str, count: int) -> frozenset[str]:
    return frozenset(f"{prefix}{n:03d}".ljust(64, "0") for n in range(count))


def _entry(
    dossier_id: str, kind: str, totals: frozenset[str], *, dossier: str | None = "Akte"
) -> manifest.StockEntry:
    header = manifest.Header(
        dossier_id=dossier_id,
        dossier=dossier,
        type=kind,
        number=None,
        folder_name=dossier or "Einheit",
        folder_path=Path("x"),
        folder_time=TIME,
        was_read=TIME,
        rating={},
    )
    return manifest.StockEntry(header=header, newest=None, check_totals=totals)


def _id(number: int) -> str:
    return f"{number:012x}"


def test_index_takes_only_quotes_and_never_projects():
    stock = {
        _id(1): _entry(_id(1), "Angebot", _totals("a", 3)),
        _id(2): _entry(_id(2), "Projekt", _totals("b", 3)),
    }

    assert set(quote_search.quote_index(stock, "Angebot")) == {_id(1)}


def test_index_takes_the_type_from_the_head_of_the_manifest():
    """Two types with the same number format stay separate."""
    stock = {
        _id(1): _entry(_id(1), "Angebot", _totals("a", 3)),
        _id(2): _entry(_id(2), "Anfrage", _totals("b", 3)),
    }

    assert set(quote_search.quote_index(stock, "Angebot")) == {_id(1)}
    assert set(quote_search.quote_index(stock, "Anfrage")) == {_id(2)}


def test_index_without_checksums_is_an_empty_quote():
    """Files from archives do not count (the manifest does not list them); without files no
    entry."""
    stock = {_id(1): _entry(_id(1), "Angebot", frozenset())}

    assert quote_search.quote_index(stock, "Angebot") == {}


def test_frequency_counts_over_all_cases_and_a_duplicate_once():
    shared = _totals("g", 2)
    stock = {
        _id(1): _entry(_id(1), "Angebot", shared),
        _id(2): _entry(_id(2), "Projekt", shared | _totals("p", 1)),
        _id(3): _entry(_id(3), "Einheit", shared, dossier=None),
    }

    figure = quote_search.frequency(stock)

    assert {figure[s] for s in shared} == {2}
    assert figure[next(iter(_totals("p", 1)))] == 1


def test_empty_inventory_gives_empty_tables():
    assert quote_search.quote_index({}, "Angebot") == {}
    assert quote_search.frequency({}) == {}


def test_full_copy_in_a_much_larger_project_has_coverage_one():
    quote = _totals("a", 20)
    project = quote | _totals("p", 1000)

    assert quote_search.coverage(quote, project, frequency={}, values=VALUES) == 1.0


def test_extra_files_in_the_project_do_not_lower_the_coverage():
    quote = _totals("a", 10)

    small = quote_search.coverage(quote, quote, frequency={}, values=VALUES)
    large = quote_search.coverage(quote, quote | _totals("p", 500), frequency={}, values=VALUES)

    assert small == large == 1.0


def test_half_copy_is_not_a_candidate():
    quote = _totals("a", 20)
    project = frozenset(sorted(quote)[:10])

    assert quote_search.coverage(quote, project, frequency={}, values=VALUES) is None


def test_coverage_at_the_threshold_counts():
    quote = _totals("a", 10)
    project = frozenset(sorted(quote)[:8])

    assert quote_search.coverage(quote, project, frequency={}, values=VALUES) == 0.8


def test_quote_made_only_of_templates_is_never_a_candidate():
    quote = _totals("a", 20)
    everywhere = {total: 6 for total in quote}

    assert quote_search.coverage(quote, quote, frequency=everywhere, values=VALUES) is None


def test_four_rare_files_are_not_enough():
    quote = _totals("a", 4)

    assert quote_search.coverage(quote, quote, frequency={}, values=VALUES) is None
    assert (
        quote_search.coverage(
            quote, quote, frequency={}, values=dataclasses.replace(VALUES, min_rarely=4)
        )
        == 1.0
    )


def test_empty_quote_is_skipped():
    assert quote_search.coverage(frozenset(), _totals("p", 5), frequency={}, values=VALUES) is None


def test_limit_zero_makes_every_file_a_commonplace_file():
    quote = _totals("a", 20)
    frequent = {total: 1 for total in quote}
    without = dataclasses.replace(VALUES, rarely_limit=0)

    assert quote_search.coverage(quote, quote, frequency=frequent, values=without) is None
    assert quote_search.coverage(quote, quote, frequency=frequent, values=VALUES) == 1.0


def test_candidates_by_coverage_descending_and_a_tie_stays_one_list():
    project = _totals("a", 30)
    index = {
        _id(1): _totals("a", 10),  # 1,0
        _id(2): frozenset(sorted(_totals("a", 10))[:8]) | _totals("z", 2),  # 0,8
        _id(3): _totals("a", 10),  # 1.0, tied with the first
    }

    find = quote_search.candidates(project, index, frequency={}, values=VALUES)

    assert [(k.dossier_id, k.coverage) for k in find] == [
        (_id(1), 1.0),
        (_id(3), 1.0),
        (_id(2), 0.8),
    ]


def test_without_overlap_there_is_no_candidate():
    index = {_id(1): _totals("a", 10)}

    assert quote_search.candidates(_totals("p", 50), index, frequency={}, values=VALUES) == []


# === Values from the config ======================================================================


def _source(kind: str) -> dict:
    return {"type": kind, "number_pattern": PATTERN, "name_underscores": False}


@dataclasses.dataclass
class World:
    location: test_locations.Locations
    book: ledger.Ledger

    @property
    def round(self) -> settings.Settings:
        return settings.for_round(settings.start(self.location.config))

    def case(self, kind: str, rel_path: str, files: dict[str, str]) -> Path:
        return self.location.case_create(kind, rel_path, files, time=TIME)


@pytest.fixture
def world(tmp_path: Path):
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={
            "storage": {"sources": [_source("Projekt"), _source("Angebot")]},
            "features": {"quote_search": {"enabled": True, "from": "Angebot", "to": "Projekt"}},
            "machine": {"worker": 2},
        },
        example=False,
    )
    book = ledger.open_ledger(location.log_folder)
    yield World(location=location, book=book)
    ledger.close(book)


def test_thresholds_come_from_the_config(world):
    world.location.config_change(
        {"features": {"quote_search": {"coverage": 0.5, "min_rarely": 2, "rarely_limit": 3}}}
    )

    assert quote_search.values(world.round) == quote_search.Values(
        from_="Angebot", to="Projekt", coverage=0.5, min_rarely=2, rarely_limit=3
    )


def test_without_feature_or_without_type_there_are_no_values(world):
    world.location.config_change({"features": {"quote_search": {"to": ""}}})
    assert quote_search.values(world.round) is None

    world.location.config_change(
        {"features": {"quote_search": {"to": "Projekt", "enabled": False}}}
    )
    assert quote_search.values(world.round) is None


# === Searching in real dossiers ==================================================================


def _files(preamble: str, count: int) -> dict[str, str]:
    """Files with different names (no series) and their own content."""
    words = ("".join(pair) for pair in itertools.product(string.ascii_lowercase, repeat=2))
    return {
        f"{preamble} {word}.txt": f"Inhalt {preamble} {word}\n"
        for word in itertools.islice(words, count)
    }


def _folder(world: World, kind: str, rel_path: str) -> dossier_assignment.Folder:
    path = world.location.volume(kind) / rel_path
    listed = {o.name: o for o in file_store.subfolder(path.parent)}
    return dossier_assignment.Folder(
        type=kind, folder_name=rel_path, path=path, identifier=listed[path.name].identifier
    )


def _read(world: World, kind: str, rel_path: str) -> quote_search.WasRead:
    round_ = world.round
    (assignment,) = dossier_assignment.assign(
        [_folder(world, kind, rel_path)], round_=round_, book=world.book
    )
    items = case_read.list_files(assignment.folder, round_=round_)
    case_read.read(
        assignment,
        items,
        round_=round_,
        book=world.book,
        run=f"vorgang-20300304T{next(_RUNS):06d}-a1b2c3",
        features=case_read.Features(),
    )
    return quote_search.WasRead(dossier_id=assignment.dossier_id, new=assignment.new)


def _dossier(world: World, kind: str, rel_path: str) -> Path:
    (assignment,) = dossier_assignment.assign(
        [_folder(world, kind, rel_path)], round_=world.round, book=world.book
    )
    return assignment.dossier


def _remarks(dossier: Path) -> list[str]:
    return dossier_parts.state_read(dossier)["remarks"]


def _fill(world: World, dossier: Path, dossier_id: str) -> None:
    """Gives the dossier something to show, so that the page shows its boxes."""
    dossier_publish.change(
        dossier,
        lambda _: dossier_parts.Change(parts={"about_what": {"summary": "Musterdorf"}}),
        dossier_id=dossier_id,
        values=dossier_publish.values(world.round),
    )


def _quote_and_project(world: World, *, shared: int = 20, more: int = 30):
    equal = _files("Gemeinsam", shared)
    world.case("Angebot", "25001_Musterdorf", equal)
    world.case("Projekt", "6405_Musterdorf", {**equal, **_files("Eigen", more)})
    quote = _read(world, "Angebot", "25001_Musterdorf")
    project = _read(world, "Projekt", "6405_Musterdorf")
    return quote, project


def test_references_from_the_checksums_in_both_dossiers(world):
    """The project refers to the quote, the quote to the project."""
    quote, project = _quote_and_project(world)
    dossier_quote = _dossier(world, "Angebot", "25001_Musterdorf")
    dossier_project = _dossier(world, "Projekt", "6405_Musterdorf")
    _fill(world, dossier_quote, quote.dossier_id)
    _fill(world, dossier_project, project.dossier_id)

    hit = quote_search.search(world.round, [project])

    assert hit == (
        quote_search.Hit(successor=project.dossier_id, predecessor=(quote.dossier_id,), type="ref"),
    )
    assert _remarks(dossier_project) == [
        "> [!info] hervorgegangen aus Angebot **25001** (Musterdorf) — Notizen dort"
    ]
    assert _remarks(dossier_quote) == ["> [!info] beauftragt als Projekt **6405** (Musterdorf)"]
    assert "hervorgegangen aus Angebot **25001**" in (
        dossier_project / dossier_sheets.PAGE
    ).read_text(encoding="utf-8")
    assert "beauftragt als Projekt **6405**" in (dossier_quote / dossier_sheets.PAGE).read_text(
        encoding="utf-8"
    )
    assert dossier_parts.state_read(dossier_project)["base"] is None  # inherits nothing


def test_second_run_notes_nothing_twice(world):
    _, project = _quote_and_project(world)
    quote_search.search(world.round, [project])
    dossier = _dossier(world, "Projekt", "6405_Musterdorf")
    state = (dossier_parts.parts_folder(dossier) / dossier_parts.STATE).read_bytes()

    assert quote_search.search(world.round, [project]) == ()

    assert (dossier_parts.parts_folder(dossier) / dossier_parts.STATE).read_bytes() == state


def test_remarks_in_the_set_language(world):
    """The boxes come from the language file of the set language, not fixed German."""
    _, project = _quote_and_project(world)
    round_ = world.round  # the start sets the language of the config
    wording.use("en")

    quote_search.search(round_, [project])

    assert _remarks(_dossier(world, "Projekt", "6405_Musterdorf")) == [
        "> [!info] derived from Angebot **25001** (Musterdorf) — notes there"
    ]
    assert _remarks(_dossier(world, "Angebot", "25001_Musterdorf")) == [
        "> [!info] commissioned as Projekt **6405** (Musterdorf)"
    ]


def test_a_remark_in_another_language_still_counts_as_linked(world):
    """Recognition goes by the key in every language — after switching the language the
    search notes nothing a second time."""
    _, project = _quote_and_project(world)
    quote_search.search(world.round, [project])
    round_ = world.round  # the start sets the language of the config
    wording.use("es")

    assert quote_search.search(round_, [project]) == ()
    assert len(_remarks(_dossier(world, "Projekt", "6405_Musterdorf"))) == 1


def test_few_shared_files_give_no_reference(world):
    """A small quote (fewer than `min_rarely` rare files) is never found."""
    _, project = _quote_and_project(world, shared=4)

    assert quote_search.search(world.round, [project]) == ()
    assert _remarks(_dossier(world, "Projekt", "6405_Musterdorf")) == []


def test_several_quotes_give_a_notice_for_a_new_project(world, caplog):
    equal = _files("Gemeinsam", 20)
    world.case("Angebot", "25001_Musterdorf", equal)
    world.case("Angebot", "25002_Musterdorf Variante", equal)
    world.case("Projekt", "6405_Musterdorf", {**equal, **_files("Eigen", 5)})
    former = _read(world, "Angebot", "25001_Musterdorf")
    second = _read(world, "Angebot", "25002_Musterdorf Variante")
    project = _read(world, "Projekt", "6405_Musterdorf")
    assert project.new

    with caplog.at_level(logging.INFO, logger="vbkb"):
        hit = quote_search.search(world.round, [project])

    assert [t.type for t in hit] == ["hint"]
    assert "Quote search: 6405_Musterdorf — hint (2)." in caplog.text
    assert "Angebotssuche:" not in caplog.text
    assert set(hit[0].predecessor) == {former.dossier_id, second.dossier_id}
    (remark,) = _remarks(_dossier(world, "Projekt", "6405_Musterdorf"))
    assert remark.startswith("> [!info] laut Angebotssuche aus einem von: ")
    assert "**25001** (Musterdorf)" in remark
    assert "**25002** (Musterdorf Variante)" in remark
    assert _remarks(_dossier(world, "Angebot", "25001_Musterdorf")) == []


def test_several_quotes_give_nothing_for_an_existing_dossier(world):
    equal = _files("Gemeinsam", 20)
    world.case("Angebot", "25001_Musterdorf", equal)
    world.case("Angebot", "25002_Musterdorf Variante", equal)
    world.case("Projekt", "6405_Musterdorf", {**equal, **_files("Eigen", 5)})
    _read(world, "Angebot", "25001_Musterdorf")
    _read(world, "Angebot", "25002_Musterdorf Variante")
    project = _read(world, "Projekt", "6405_Musterdorf")

    assert quote_search.search(world.round, [dataclasses.replace(project, new=False)]) == ()


def test_without_feature_nothing_happens(world):
    _, project = _quote_and_project(world)
    world.location.config_change({"features": {"quote_search": {"enabled": False}}})

    assert quote_search.search(world.round, [project]) == ()
    assert _remarks(_dossier(world, "Projekt", "6405_Musterdorf")) == []


def test_a_quote_as_the_one_read_is_not_searched(world):
    quote, _ = _quote_and_project(world)

    assert quote_search.search(world.round, [quote]) == ()


def _read_result_manifests(place: places.Place) -> list[str]:
    return [
        Path(a.args[0]).name for a in place.calls if str(a.args[0]).endswith(manifest.EXTENSION)
    ]


def test_quote_search_does_not_reread_unchanged_manifests(world, monkeypatch):
    _, project = _quote_and_project(world)
    quote_search.search(world.round, [project])
    read = places.with_write(monkeypatch, "vbkb.base.files.read_bytes")

    quote_search.search(world.round, [project])

    assert _read_result_manifests(read) == []

    change = _read(world, "Projekt", "6405_Musterdorf")
    read.calls.clear()
    quote_search.search(world.round, [change])
    assert _read_result_manifests(read) == [f"{project.dossier_id}{manifest.EXTENSION}"]


def test_case_outside_the_inventory_drops_out(world):
    quote, project = _quote_and_project(world)
    assert manifest.delete(world.location.work_dir, quote.dossier_id)

    assert quote_search.search(world.round, [project]) == ()
    assert dossier_key.read(_dossier(world, "Projekt", "6405_Musterdorf")) is not None
