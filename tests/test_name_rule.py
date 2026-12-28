"""Tests of the name rule: case, free folder, collection folder, blocked or nothing;
kind, number, name.

The sources
are mappings with all fields of the registry (as a round delivers them); what a test needs,
it sets. Listing level by level is done by the run; here is the verdict per folder and, where
blocks are concerned, the interplay with the real file store.
"""

import os
import unicodedata
from pathlib import Path, PureWindowsPath

import pytest

from vbkb import domain
from vbkb.base import rel_path_text
from vbkb.config import locations, registry
from vbkb.rules import name_rule
from vbkb.storage import file_store

PROJECT_PATTERN = r"^(?P<number>\d{4})[\s_]+(?P<name>.*)$"
QUOTE_PATTERN = r"^(?P<number>\d{2}_\d{4})_(?P<name>.*)$"
ARCHIVE = {"pattern": r"^Archiv (bis )?(?P<year>\d{4})\b", "depth": 1}


def source(kind: str, **fields):
    """A source with the registry defaults; collection folders completed the same way."""
    values = {name: entry.default for name, entry in registry.PARTS["source"].items()}
    values.update(type=kind, **fields)
    default = {name: e.default for name, e in registry.PARTS["collection_folder"].items()}
    values["collection_folder"] = [{**default, **rule} for rule in values["collection_folder"]]
    return values


def company(**project):
    """Project (rank 0) and quote (rank 1); quotes also without a number."""
    return [
        source("Projekt", number_pattern=PROJECT_PATTERN, **project),
        source(
            "Angebot",
            number_pattern=QUOTE_PATTERN,
            name_underscores=True,
            without_number="as_case",
            order=1,
        ),
    ]


def lock(kind: str, rel_path: str, identifier: str = ""):
    return {"type": kind, "rel_path": rel_path, "identifier": identifier}


def folder(root: Path, rel_path: str, identifier: str | None = None) -> file_store.Folder:
    path = root / rel_path
    return file_store.Folder(name=path.name, path=path, time=None, identifier=identifier)


# --- Splitting: kind, number, display name ------------------------------------------------------


def test_a1_quote_volume_kind_number_and_name():
    name = name_rule.split("28_7041_Musterau_Ost___Nordteil", company(), "Angebot")
    assert name == name_rule.Name(type="Angebot", number="28_7041", name="Musterau Ost – Nordteil")


def test_a2_project_volume_kind_number_and_name():
    name = name_rule.split("6437 Torfeld - Verwaltung", company(), "Projekt")
    assert name == name_rule.Name(type="Projekt", number="6437", name="Torfeld - Verwaltung")


def test_a3_volume_kind_stays_even_without_pattern_match():
    name = name_rule.split("Sonderordner ohne Nummer", company(), "Angebot")
    assert name.type == "Angebot"
    assert name.number is None
    assert name.name == "Sonderordner ohne Nummer"


def test_a4_prefix_comes_before_the_number():
    sources = company(key_prefix="P-")
    name = name_rule.split("6437 Torfeld", sources, "Projekt")
    assert (name.number, name.name) == ("P-6437", "Torfeld")


def test_a5_without_match_underscores_follow_the_source_setting():
    sources = company()
    assert name_rule.split(" Sonder_ordner___A ", sources, "Angebot").name == ("Sonder ordner – A")
    assert name_rule.split(" Sonder_ordner___A ", sources, "Projekt").name == ("Sonder_ordner___A")


def test_a6_pattern_without_name_group_takes_the_rest():
    sources = [source("Projekt", number_pattern=r"^(?P<number>\d{4})\s+")]
    name = name_rule.split("6437 Torfeld Nord", sources, "Projekt")
    assert (name.number, name.name) == ("6437", "Torfeld Nord")


def test_pattern_without_number_group_never_matches():
    sources = [source("Projekt", number_pattern=r"^(?P<name>\d{4}.*)$")]
    assert name_rule.split("6437 Torfeld", sources, "Projekt").number is None
    assert name_rule.split("6437 Torfeld", sources).type == name_rule.UNKNOWN


def test_empty_pattern_never_matches():
    sources = [source("Projekt")]
    assert name_rule.split("6437 Torfeld", sources, "Projekt").number is None


def test_several_underscores_give_one_space_as_in_the_recording():
    """Golden master: `29_7237_Seewalde___Umbau_Nord__u_Suedteil` is called „Seewalde –
    Umbau Nord u Suedteil“, `29_7819_Flussheim____WXYZ_Hofteil_` „Flussheim – WXYZ
    Hofteil“."""
    sources = company()
    assert name_rule.split("29_7237_Seewalde___Umbau_Nord__u_Sued", sources).name == (
        "Seewalde – Umbau Nord u Sued"
    )
    assert name_rule.split("29_7819_Flussheim____WXYZ_Hofteil_", sources).name == (
        "Flussheim – WXYZ Hofteil"
    )


def test_without_kind_the_pattern_recognizes_a_quote_folder():
    name = name_rule.split("29_7802_Halle_am_See___Dach", company())
    assert name == name_rule.Name(type="Angebot", number="29_7802", name="Halle am See – Dach")


def test_without_kind_the_pattern_recognizes_a_project_folder():
    name = name_rule.split("6437 Torfeld", company())
    assert (name.type, name.number, name.name) == ("Projekt", "6437", "Torfeld")


def test_without_kind_and_without_match_unknown_with_folder_name():
    name = name_rule.split("Vorlagen", company())
    assert name == name_rule.Name(type=name_rule.UNKNOWN, number=None, name="Vorlagen")


def test_without_kind_the_lower_order_wins_not_the_list_position():
    sources = [
        source("Angebot", number_pattern=r"^(?P<number>\d+)", order=2),
        source("Projekt", number_pattern=r"^(?P<number>\d{4})", order=1),
    ]
    assert name_rule.split("6437 Torfeld", sources).type == "Projekt"


def test_unknown_kind_falls_back_to_the_pattern():
    assert name_rule.split("6437 Torfeld", company(), "Gibtesnicht").type == "Projekt"
    assert name_rule.split("Vorlagen", company(), "Gibtesnicht").type == name_rule.UNKNOWN


def test_without_sources_everything_is_unknown():
    name = name_rule.split("6437 Torfeld", [])
    assert name == name_rule.Name(type=name_rule.UNKNOWN, number=None, name="6437 Torfeld")


def test_number_follows_the_kind_pattern_empty_without_number():
    sources = company()
    assert name_rule.split("28_7041_Musterau", sources, "Angebot").number == "28_7041"
    assert name_rule.split("28_7041_Musterau", sources, "Projekt").number is None
    assert name_rule.split("Ablage", sources, "Projekt").number is None


def test_legacy_project_is_split_at_the_last_segment():
    sources = company()
    for rel_path in (
        "Archiv 2022 (6212-6271)\\6215 Torfeldaue",
        "Archiv 2022 (6212-6271)/6215 Torfeldaue",
    ):
        name = name_rule.split(rel_path, sources, "Projekt")
        assert (name.number, name.name) == ("6215", "Torfeldaue")


def test_project_number_with_underscore_stays_project_quote_stays_quote():
    sources = company()
    assert name_rule.split("6347_Haldburg -Umbau Nord", sources).type == "Projekt"
    assert name_rule.split("0003_Bruecke_Nord", sources).number == "0003"
    quote = name_rule.split("29_7864_Brunnfeld", sources)
    assert (quote.type, quote.number) == ("Angebot", "29_7864")


def test_four_kinds_with_their_own_number_systems():
    sources = [
        source("Auftrag", number_pattern=r"^(?P<name>.+?)\s+(?P<number>\d{7})$"),
        source("Wartung", number_pattern=r"^(?P<number>\d{9})\s+(?P<name>.*)$"),
        source(
            "Anfrage",
            number_pattern=r"^(?P<number>\d{3})\s+(?P<name>.*)$",
            key_prefix="AN-",
        ),
        source(
            "Ausschreibung",
            number_pattern=r"^(?P<number>\d{3})_(?P<name>.*)$",
            key_prefix="AU-",
            name_underscores=True,
        ),
    ]
    assert name_rule.split("Halle Nord 1234567", sources, "Auftrag") == name_rule.Name(
        type="Auftrag", number="1234567", name="Halle Nord"
    )
    assert name_rule.split("123456789 Pumpe", sources, "Wartung").number == "123456789"
    assert name_rule.split("1234567 Pumpe", sources, "Wartung").number is None
    query = name_rule.split("100 Dach", sources, "Anfrage")
    tender = name_rule.split("100_Neues_Dach", sources, "Ausschreibung")
    assert (query.number, tender.number) == ("AN-100", "AU-100")
    assert tender.name == "Neues Dach"
    # what does not fit the pattern of its kind is not a case
    assert name_rule.classify("Halle Nord", sources[0]) is name_rule.Verdict.WITHOUT_NUMBER


# --- Classifying: case, free folder or nothing --------------------------------------------------


def test_one_source_only_folders_with_number_are_cases():
    project = company()[0]
    assert name_rule.classify("1370 Halle", project) is name_rule.Verdict.CASE
    assert name_rule.classify("Vorlagen", project) is name_rule.Verdict.WITHOUT_NUMBER


def test_a1_quote_volume_every_folder_is_a_case():
    quote = company()[1]
    assert name_rule.classify("29_7003_Halle", quote) is name_rule.Verdict.CASE
    assert name_rule.classify("Sonderordner ohne Nummer", quote) is (name_rule.Verdict.CASE)


def test_without_number_as_general_case_or_skip():
    for setting, verdict in (
        ("as_case", name_rule.Verdict.CASE),
        ("general", name_rule.Verdict.FREE_FOLDER),
        ("omit", name_rule.Verdict.WITHOUT_NUMBER),
    ):
        project = source("Projekt", number_pattern=PROJECT_PATTERN, without_number=setting)
        assert name_rule.classify("Sonstiges", project) is verdict
        assert name_rule.classify("1370 Halle", project) is name_rule.Verdict.CASE


def test_text_only_every_folder_is_a_free_folder():
    general = source("Allgemein", only_text=True, number_pattern=PROJECT_PATTERN)
    assert name_rule.classify("Vorlagen", general) is name_rule.Verdict.FREE_FOLDER
    assert name_rule.classify("1370 Halle", general) is name_rule.Verdict.FREE_FOLDER


# --- Collection folders -------------------------------------------------------------------------


def test_recognize_archive_folders():
    project = source("Projekt", number_pattern=PROJECT_PATTERN, collection_folder=[ARCHIVE])
    for name in ("Archiv 2022 (6212-6271)", "Archiv 1991 (1205-1260)", "Archiv bis 1990 (1204)"):
        assert name_rule.collection_folder(name, project) == name_rule.CollectionFolder(
            depth=1, only_known=False, from_itself=True
        )
    for name in ("6437 Torfeld", "Halle 2022", "Vorlagen", "Archivierung"):
        assert name_rule.collection_folder(name, project) is None


def test_collection_folder_first_matching_rule_case_insensitive_no_rules_never():
    project = source(
        "Projekt",
        collection_folder=[
            {"pattern": r"^kunde", "depth": 2, "only_known": True},
            {"pattern": r"^Kunde A", "depth": 3},
        ],
    )
    rule = name_rule.collection_folder("KUNDE A", project)
    assert (rule.depth, rule.only_known) == (2, True)
    assert name_rule.collection_folder("Kunde A", source("Projekt")) is None


def test_from_year_older_collection_folders_not_by_themselves():
    project = source("Projekt", collection_folder=[{**ARCHIVE, "starting_at_year": 2022}])
    assert not name_rule.collection_folder("Archiv 2021", project).from_itself
    assert name_rule.collection_folder("Archiv 2022", project).from_itself
    assert name_rule.collection_folder("Archiv 2025", project).from_itself


def test_from_year_without_group_year_or_zero_the_collection_folder_applies():
    without_group = source(
        "Projekt", collection_folder=[{"pattern": r"^Archiv \d{4}", "starting_at_year": 2024}]
    )
    null = source("Projekt", collection_folder=[{**ARCHIVE, "starting_at_year": 0}])
    assert name_rule.collection_folder("Archiv 2001", without_group).from_itself
    assert name_rule.collection_folder("Archiv 2001", null).from_itself


@pytest.mark.parametrize(
    ("members", "expected"),
    [
        ((), (None, True)),
        (("1370 Halle",), (name_rule.Verdict.CASE, True)),
        (("Allerlei",), (name_rule.Verdict.WITHOUT_NUMBER, True)),
        (("1370 Halle", "Pläne"), (None, True)),
        (("Archiv 2024",), (None, True)),
        (("Archiv 2024", "1370 Halle"), (name_rule.Verdict.CASE, True)),
        (("Archiv 2024", "Ablage"), (name_rule.Verdict.WITHOUT_NUMBER, True)),
        (("Archiv 2024", "1370 Halle", "Pläne"), (None, True)),
        # Collection folder and intermediate level say themselves that they are not read
        (("Archiv 2021",), (None, False)),
        (("Archiv 2021", "1370 Halle"), (name_rule.Verdict.CASE, False)),
        (("Altbestand",), (None, False)),
        (("Altbestand", "Kunde A"), (None, False)),
        (("Altbestand", "1370 Halle"), (None, False)),
        (("Altbestand", "Kunde A", "1370 Halle"), (name_rule.Verdict.CASE, False)),
    ],
)
def test_place_says_what_a_folder_is_and_whether_it_is_read_by_itself(members, expected):
    rule = source(
        "Projekt",
        number_pattern=PROJECT_PATTERN,
        without_number="omit",
        collection_folder=[
            {**ARCHIVE, "starting_at_year": 2024},
            {"pattern": r"^Altbestand$", "depth": 2, "only_known": True},
        ],
    )
    assert name_rule.place(members, rule) == expected


def test_place_on_an_open_volume_and_without_a_source():
    general = source("Allgemein", only_text=True)
    assert name_rule.place(("Vorlagen",), general) == (name_rule.Verdict.FREE_FOLDER, True)
    assert name_rule.place(("1370 Halle",), None) == (None, True)


# --- Free folders -------------------------------------------------------------------------------


def test_free_folders_from_all_volumes_with_fixed_names(tmp_path):
    general = source("Allgemein", only_text=True, key_prefix="AL-")
    administration = locations.Volume(type="Allgemein", path=tmp_path / "Verwaltung", name="")
    technology = locations.Volume(type="Allgemein", path=tmp_path / "Technik", name="Technik")
    projects = locations.Volume(type="Projekt", path=tmp_path / "Projekte", name="")
    location = locations.Source(
        type="Allgemein", dossier_folder=None, volumes=(administration, technology, projects)
    )
    expected = {
        (administration, "Versicherung"): "Versicherung",
        (technology, "Maschinen"): "Technik – Maschinen",
        (projects, "Vorlagen"): "Projekte – Vorlagen",
    }
    for (volume, rel_path), name in expected.items():
        assert name_rule.unit(general, location, volume, rel_path) == name_rule.Name(
            type="Allgemein", number=f"AL-{name}", name=name
        )


@pytest.mark.parametrize(
    ("path", "name", "label"),
    [
        (r"D:\Daten\Scans", "", "Scans"),
        ("\\\\server\\Scans", "", "Scans"),
        ("\\\\server\\Scans\\", "", "Scans"),
        ("S:\\", "", "S"),
        ("S:\\", "Austausch", "Austausch"),
        ("P:\\", "Büro – Süd (alt) & Co. #1", "Büro – Süd (alt) & Co. #1"),
        ("P:\\", "Halle 1/2", "Halle 1/2"),
        ("P:\\", "Halle 1\\2", "Halle 1\\2"),
        ("P:\\", "Daten/", "Daten/"),
        # The memory refuses these as a path: no entry has ever been called so.
        ("P:\\", "\\\\srv\\Daten", "__srv_Daten"),
        ("P:\\", "/Daten", "_Daten"),
        ("P:\\", "a//b", "a__b"),
        ("P:\\", "../x", ".._x"),
    ],
)
def test_volume_label_also_for_a_share_without_a_folder(path, name, label):
    volume = locations.Volume(type="Allgemein", path=PureWindowsPath(path), name=name)
    assert name_rule.volume_label(volume) == label


def test_volume_label_replaces_exactly_what_no_folder_name_may_contain():
    """The memory refuses these characters. Slashes stay: they separate folders there."""
    for char in map(chr, range(0x180)):
        volume = locations.Volume(type="Allgemein", path=PureWindowsPath("P:\\"), name=f"a{char}b")
        invalid = rel_path_text.FORBIDDEN_IN_FILE_NAMES.search(char) and char not in "/\\"
        assert name_rule.volume_label(volume) == ("a_b" if invalid else f"a{char}b")


def _same_label(*volumes: tuple[str, str, str], without_number: str = "general") -> list:
    """Per volume noticed: its path, the earlier ones for its folders, those for its loose files."""
    sources = [
        source("Projekt", number_pattern=PROJECT_PATTERN, without_number=without_number),
        source("Angebot", number_pattern=QUOTE_PATTERN, without_number=without_number),
        source("Allgemein", only_text=True),
    ]
    given = [
        locations.Volume(type=kind, path=PureWindowsPath(path), name=name)
        for kind, path, name in volumes
    ]
    return [
        (
            str(same.volume.path),
            [str(volume.path) for volume in same.folders],
            [str(volume.path) for volume in same.loose_files],
        )
        for same in name_rule.same_label(given, sources)
    ]


@pytest.mark.parametrize(
    "name",
    ["Daten", "DATEN", "Büro", "BÜRO", "P:", "P?"],
)
def test_same_label_of_two_open_volumes(name):
    first = {"d": "daten", "b": "büro", "p": "p_"}[name[0].casefold()]
    volumes = [("Allgemein", "D:\\A", first), ("Allgemein", "D:\\B", name)]
    assert _same_label(*volumes) == [("D:\\B", [], ["D:\\A"])]


def test_same_label_not_in_another_unicode_form():
    """Reading in tells the two apart and reads both."""
    decomposed = unicodedata.normalize("NFD", "BÜRO")
    volumes = [("Allgemein", "D:\\A", "büro"), ("Allgemein", "D:\\B", decomposed)]
    assert _same_label(*volumes) == []


def test_same_label_follows_the_order_of_reading_in():
    """The order of the sources, not that of the volumes, says which one is skipped."""
    volumes = [
        ("Allgemein", "D:\\Offen", ""),
        ("Allgemein", "D:\\Scans", "Projekte"),
        ("Allgemein", "E:\\Scans", "projekte"),
        ("Angebot", "D:\\Service\\Projekte", ""),
        ("Projekt", "D:\\Bau\\Projekte", ""),
    ]
    bau, service, scans = "D:\\Bau\\Projekte", "D:\\Service\\Projekte", "D:\\Scans"
    assert _same_label(*volumes) == [
        (service, [bau], []),
        (scans, [bau, service], []),
        ("E:\\Scans", [bau, service, scans], [scans]),
    ]


def test_same_label_only_where_both_give_the_name():
    cases = ("Projekt", "D:\\Bau\\Daten", "")
    quotes = ("Angebot", "D:\\Service\\Daten", "")
    first, other = ("Allgemein", "D:\\Alt\\Daten", ""), ("Allgemein", "D:\\Neu", "Neu")
    assert _same_label(first, other) == []
    # The label of the first open volume stands only before its loose files.
    assert _same_label(first, cases) == []
    assert _same_label(cases, quotes, without_number="omit") == []
    assert _same_label(cases, quotes, without_number="as_case") == []
    # The same folder twice: what is skipped has been read already.
    assert _same_label(first, first) == []
    assert _same_label(cases, ("Angebot", cases[1], "")) == []


def test_same_label_nothing_without_a_source_of_free_folders():
    cases = source("Projekt", without_number="general")
    given = [
        locations.Volume(type="Projekt", path=PureWindowsPath(path), name="")
        for path in ("D:\\Bau\\Daten", "D:\\Service\\Daten")
    ]
    assert name_rule.same_label(given, [cases]) == []


def test_free_folder_on_a_second_drive_is_named_after_its_letter(tmp_path):
    general = source("Allgemein", only_text=True)
    first = locations.Volume(type="Allgemein", path=tmp_path / "Austausch", name="")
    second = locations.Volume(type="Allgemein", path=PureWindowsPath("S:\\"), name="")
    location = locations.Source(type="Allgemein", dossier_folder=None, volumes=(first, second))
    assert name_rule.unit(general, location, second, "Neu").name == "S – Neu"


def test_a16_text_only_without_own_volume(tmp_path):
    general = source("Allgemein", only_text=True, key_prefix="AL-")
    projects = locations.Volume(type="Projekt", path=tmp_path / "Projekte", name="")
    location = locations.Source(type="Allgemein", dossier_folder=None, volumes=(projects,))
    assert name_rule.unit(general, location, projects, "Vorlagen").name == ("Projekte – Vorlagen")


def test_same_name_of_two_free_folders_second_skipped():
    keep, duplicate = name_rule.without_duplicates(
        [("Technik – Maschinen", 1), ("Versicherung", 2), ("technik – maschinen", 3)]
    )
    assert keep == [1, 2]
    assert duplicate == ["technik – maschinen"]


# --- Ordering and lookup ------------------------------------------------------------------------


def case(kind: str, number: str | None, folder_name: str) -> domain.Case:
    return domain.Case(
        type=kind, number=number, folder_name=folder_name, folder_path=Path("X:/") / folder_name
    )


def test_ordering_by_kind_in_source_order_highest_number_first():
    sources = company()
    items = [
        case("Angebot", "28_7041", "28_7041_Musterau"),
        case("Projekt", "0003", "0003_Bruecke"),
        case("Angebot", None, "Sonderordner"),
        case("Angebot", "29_7864", "29_7864_Brunnfeld"),
        case("Projekt", "6437", "6437 Torfeld"),
        case("Projekt", "6347", "6347_Haldburg"),
    ]
    assert [v.folder_name for v in name_rule.sort(items, sources)] == [
        "6437 Torfeld",
        "6347_Haldburg",
        "0003_Bruecke",
        "29_7864_Brunnfeld",
        "28_7041_Musterau",
        "Sonderordner",
    ]


def test_same_number_stays_recorded_within_a_source_and_across_sources():
    sources = company()
    items = [
        case("Projekt", "1370", "1370 C"),
        case("Projekt", "1370", "1370 A"),
        case("Angebot", "1370", "1370_B"),
    ]
    sort = name_rule.sort(items, sources)
    assert sorted(v.folder_name for v in sort) == ["1370 A", "1370 C", "1370_B"]
    assert [v.folder_name for v in name_rule.find(sort, "1370")] == [
        "1370 A",
        "1370 C",
        "1370_B",
    ]


def test_finding_by_number_folder_name_and_last_segment():
    items = [
        case("Projekt", "6215", "Archiv 2022 (6212-6271)\\6215 Torfeldaue"),
        case("Projekt", "6347", "6347_Haldburg"),
        case("Angebot", None, "Sonderordner"),
        case("Anfrage", "AN-100", "100 Dach"),
        case("Ausschreibung", "AU-100", "100_Dach"),
    ]
    assert [v.number for v in name_rule.find(items, "6215")] == ["6215"]
    assert [v.number for v in name_rule.find(items, "6215 Torfeldaue")] == ["6215"]
    assert [v.folder_name for v in name_rule.find(items, " Sonderordner ")] == ["Sonderordner"]
    assert [v.type for v in name_rule.find(items, "AN-100")] == ["Anfrage"]
    assert [v.type for v in name_rule.find(items, "AU-100")] == ["Ausschreibung"]
    assert name_rule.find(items, "100") == ()
    assert name_rule.find(items, "") == ()


# --- Blocklist and exclusion list ---------------------------------------------------------------


def test_checker_without_entries_is_none():
    sources = company()
    assert name_rule.checker("Projekt", Path("X:/"), sources, []) is None
    assert name_rule.checker("Gibtesnicht", Path("X:/"), sources, []) is None
    # a block of another kind does not apply here
    assert name_rule.checker("Angebot", Path("X:/"), sources, [lock("Projekt", "x")]) is None


@pytest.mark.parametrize("identifier, asked", [("", []), ("7", ["6437 Torfeld", "6438 Ostau"])])
def test_checker_asks_for_the_identifier_only_if_one_is_locked(identifier, asked):
    """Over the network every question costs time; the listing asks only when it is read."""
    read = []

    class Image:
        def __init__(self, name: str) -> None:
            self.path = Path("X:/") / name

        @property
        def identifier(self) -> str:
            read.append(self.path.name)
            return "7" if self.path.name == "6438 Ostau" else "8"

    sources = company(exclude=["Privat"])
    checker = name_rule.checker("Projekt", Path("X:/"), sources, [lock("Projekt", "", identifier)])

    hits = [checker(Image(name)) for name in ("6437 Torfeld", "6438 Ostau")]

    assert read == asked
    assert hits == [False, bool(identifier)]
    assert checker(Image("Privat"))


def test_exclusion_path_parts_case_and_subfolders():
    sources = company(exclude=["6437 Torfeld/Privat"])
    checker = name_rule.checker("Projekt", PureWindowsPath("X:/"), sources, [])
    assert checker.match("6437 Torfeld\\Privat")
    assert checker.match("6437 TORFELD/privat/Fotos/2024")
    assert not checker.match("6437 Torfeld")
    assert not checker.match("6437 Torfeld/Privatsache")
    assert not checker.match("6438 Ostau/Privat")
    assert not checker.match("Archiv/6437 Torfeld/Privat")


def test_exclusion_star_is_exactly_one_folder_name():
    sources = company(exclude=["*\\Privat"])
    checker = name_rule.checker("Projekt", PureWindowsPath("X:/"), sources, [])
    assert checker.match("6437 Torfeld/Privat")
    assert checker.match("6438 Ostau/Privat/Fotos")
    assert not checker.match("Privat")
    assert not checker.match("Archiv 2022/6437 Torfeld/Privat")


def test_exclusion_double_star_is_any_depth():
    """`**` stands for any number of folder levels, including none: a personnel folder stays out,
    no matter how deep it lies in the case or under collection folders."""
    sources = company(exclude=["**/Personal"])
    checker = name_rule.checker("Projekt", PureWindowsPath("X:/"), sources, [])
    assert checker.match("Personal")
    assert checker.match("6437 Torfeld/Personal")
    assert checker.match("6437 Torfeld/Montage/Team/Personal")
    assert checker.match("Archiv 2022/6437 Torfeld/a/b/c/PERSONAL/Lohn.pdf")
    assert not checker.match("6437 Torfeld")
    assert not checker.match("6437 Torfeld/Personalplanung")
    assert not checker.match("6437 Torfeld/Montage")


def test_exclusion_double_star_in_the_middle_and_twice():
    sources = company(exclude=["Archiv*/**/Alt", "**/**/Lohn"])
    checker = name_rule.checker("Projekt", PureWindowsPath("X:/"), sources, [])
    # `Archiv*` is not a pattern, just a name
    assert not checker.match("Archiv 2022/6437 Torfeld/Alt")
    sources = company(exclude=["Archiv/**/Alt", "**/**/Lohn"])
    checker = name_rule.checker("Projekt", PureWindowsPath("X:/"), sources, [])
    assert checker.match("Archiv/Alt")
    assert checker.match("Archiv/2022/6437 Torfeld/Alt")
    assert not checker.match("6437 Torfeld/Alt")
    assert checker.match("Lohn")
    assert checker.match("6437 Torfeld/x/Lohn")


def test_exclusion_in_the_path_of_a_collection_folder():
    sources = company(exclude=["Archiv 2022/6215 Torfeldaue"])
    checker = name_rule.checker("Projekt", PureWindowsPath("X:/"), sources, [])
    assert checker.match("Archiv 2022/6215 Torfeldaue")
    assert checker.match("Archiv 2022/6215 Torfeldaue/Pläne")
    assert not checker.match("Archiv 2022/6216 Ostau")
    assert not checker.match("Archiv 2022")


def test_exclusion_empty_list_empty_entries_and_without_source():
    assert name_rule.checker("Projekt", Path("X:/"), company(exclude=[]), []) is None
    assert name_rule.checker("Projekt", Path("X:/"), company(exclude=["", "/"]), []) is None
    assert name_rule.checker("Projekt", Path("X:/"), [], []) is None


def test_exclusion_applies_per_volume_by_the_volume_kind():
    sources = [
        source("Projekt", number_pattern=PROJECT_PATTERN, exclude=["Vorlagen"]),
        source("Allgemein", only_text=True, exclude=["Vorlagen", "Geräte/Schweißgerät"]),
    ]
    projects = name_rule.checker("Projekt", PureWindowsPath("P:/"), sources, [])
    general = name_rule.checker("Allgemein", PureWindowsPath("A:/"), sources, [])
    assert projects.match("Vorlagen") and not projects.match("Geräte/Schweißgerät")
    assert general.match("Vorlagen") and general.match("Geräte/Schweißgerät/alt")
    assert not general.match("Geräte") and not general.match("Maschinen")


def test_a19_blocklist_without_id_blocks_exactly_the_path():
    checker = name_rule.checker(
        "Projekt", PureWindowsPath("X:/"), company(), [lock("Projekt", "6437 Torfeld")]
    )
    assert checker.match("6437 Torfeld", "17")
    assert checker.match("6437 torfeld/Privat")
    assert not checker.match("6438 Ostau", "17")
    assert not checker.match("6437 Torfeld Nord")


def test_a18_a25_blocked_folder_renamed_stays_blocked_via_the_id():
    checker = name_rule.checker(
        "Projekt", PureWindowsPath("X:/"), company(), [lock("Projekt", "6437 Torfeld", "4711")]
    )
    assert checker.match("6437 Torfeld Nord", "4711")
    assert checker.match("3999 Ganz anders", "4711")
    assert not checker.match("3999 Ganz anders", "4712")
    assert not checker.match("3999 Ganz anders")


def test_a22_new_id_on_the_same_path_stays_blocked():
    checker = name_rule.checker(
        "Projekt", PureWindowsPath("X:/"), company(), [lock("Projekt", "6437 Torfeld", "4711")]
    )
    assert checker.match("6437 Torfeld", "9999")


def test_block_applies_only_on_the_volumes_of_its_kind():
    blocklist = [lock("Projekt", "6437 Torfeld", "4711")]
    quotes = name_rule.checker("Angebot", PureWindowsPath("A:/"), company(exclude=["x"]), blocklist)
    assert quotes is None or not quotes.match("6437 Torfeld", "4711")


def under_windows_identifiers(path: Path) -> None:
    if not os.stat(path).st_ino:
        pytest.skip("Das Dateisystem liefert keine Ordnerkennungen.")


def test_a21_a23_with_the_file_store_renamed_moved_blocked_copy_free(tmp_path):
    volume = tmp_path / "Projekte"
    private = volume / "6437 Torfeld" / "Privat"
    private.mkdir(parents=True)
    (private / "feier.txt").write_text("x", encoding="utf-8")
    (volume / "6438 Ostau" / "Pläne").mkdir(parents=True)
    under_windows_identifiers(private)
    identifier = file_store.subfolder(volume / "6437 Torfeld")[0].identifier
    blocklist = [lock("Projekt", "6437 Torfeld/Privat", identifier)]

    def items(case: str) -> tuple[str, ...]:
        checker = name_rule.checker("Projekt", volume, company(), blocklist)
        return file_store.file_list(volume / case, excluded=checker).folder

    assert items("6437 Torfeld") == ()
    private.rename(volume / "6437 Torfeld" / "Vertraulich")
    assert items("6437 Torfeld") == ()
    (volume / "6437 Torfeld" / "Vertraulich").rename(volume / "6438 Ostau" / "Vertraulich")
    assert items("6438 Ostau") == ("Pläne",)
    copy = volume / "6438 Ostau" / "Privat Kopie"
    copy.mkdir()
    (copy / "feier.txt").write_text("x", encoding="utf-8")
    assert items("6438 Ostau") == ("Pläne", "Privat Kopie")


COMPOSED = "Vergütung"
DECOMPOSED = unicodedata.normalize("NFD", COMPOSED)
BOTH_WAYS = pytest.mark.parametrize(
    ("entry", "server"), [(COMPOSED, DECOMPOSED), (DECOMPOSED, COMPOSED)]
)


@BOTH_WAYS
def test_exclusion_and_lock_hit_the_other_unicode_form(tmp_path, entry, server):
    rel_path = f"6437 Torfeld/{server}"
    for checker in (
        name_rule.checker("Projekt", tmp_path, company(exclude=[f"**/{entry}"]), []),
        name_rule.checker(
            "Projekt", tmp_path, company(), [lock("Projekt", f"6437 Torfeld/{entry}")]
        ),
    ):
        assert checker.match(rel_path)
        assert checker(folder(tmp_path, rel_path))
        assert not checker.match("6437 Torfeld/Vergutung")


@BOTH_WAYS
def test_number_pattern_and_collection_folder_hit_the_other_unicode_form(entry, server):
    rules = [
        source(
            "Projekt",
            number_pattern=rf"^{entry} (?P<number>ü?\d+) (?P<name>.*)$",
            collection_folder=[{"pattern": rf"^{entry} \d{{4}}$", "depth": 1}],
        )
    ]
    name = f"{server} 12 {server}"
    assert name_rule.split(name, rules, "Projekt").number == "12"
    assert name_rule.classify(name, rules[0]) is name_rule.Verdict.CASE
    assert name_rule.collection_folder(f"{server} 2024", rules[0]) is not None


def test_split_gives_number_and_name_in_normal_form():
    rules = [source("Projekt", number_pattern=r"^(?P<number>\w+-\d+) (?P<name>.*)$")]
    decomposed = unicodedata.normalize("NFD", "Ü-12 Vergütung")
    for kind in ("Projekt", None):
        name = name_rule.split(decomposed, rules, kind)
        assert (name.number, name.name) == ("Ü-12", COMPOSED)
        assert name_rule.split(DECOMPOSED, rules, kind).name == COMPOSED


@BOTH_WAYS
def test_finding_in_the_other_unicode_form_shows_both_folders(entry, server):
    cases = [case("Projekt", "1", entry), case("Projekt", "2", f"Archiv/{server}")]
    assert set(name_rule.find(cases, server)) == set(cases)
    assert name_rule.find(cases, server.lower()) == ()


def test_filed_under():
    assert name_rule.filed_under("2024/Meyer, Anna/Scheidung") == "2024 › Meyer, Anna"
    assert name_rule.filed_under("2024\\Meyer, Anna\\Scheidung") == "2024 › Meyer, Anna"
    assert name_rule.filed_under("4711 Halle") == ""
    assert name_rule.filed_under("") == ""


def test_checker_gets_the_folder_of_the_file_store(tmp_path):
    checker = name_rule.checker(
        "Projekt", tmp_path, company(exclude=["*/Privat"]), [lock("Projekt", "", "77")]
    )
    assert checker(folder(tmp_path, "6437 Torfeld/Privat"))
    assert checker(folder(tmp_path, "6438 Ostau", "77"))
    assert not checker(folder(tmp_path, "6438 Ostau", "78"))
    # an empty path in the blocklist does not block the whole volume
    assert not checker(folder(tmp_path, "6439 Seehain"))
