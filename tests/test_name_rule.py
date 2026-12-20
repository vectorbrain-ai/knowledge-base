"""Tests of the name rule: case, free folder, collection folder, blocked or nothing;
kind, number, name.

The sources
are mappings with all fields of the registry (as a round delivers them); what a test needs,
it sets. Listing level by level is done by the run; here is the verdict per folder and, where
blocks are concerned, the interplay with the real file store.
"""

import os
from pathlib import Path, PureWindowsPath

import pytest

from vbkb import domain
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


def test_is_case_path_follows_the_config_rules():
    sources = [
        source("Projekt", number_pattern=PROJECT_PATTERN, collection_folder=[ARCHIVE]),
        source("Angebot", number_pattern=QUOTE_PATTERN, without_number="as_case"),
        source("Allgemein", only_text=True),
    ]
    yes = [
        ("Projekt", "Archiv 2022 (6212-6271)\\6215 Torfeldaue"),
        ("Projekt", "Archiv 2022 (6212-6271)/6215 Torfeldaue"),
        ("Projekt", "6437 Torfeld"),
        ("Angebot", "Sonderordner"),
        ("Allgemein", "Vorlagen"),
        ("Gibtesnicht", "irgendwas"),
    ]
    no = [
        ("Projekt", "Archiv 2022 (6212-6271)"),
        ("Projekt", "Vorlagen"),
        ("Projekt", "Archiv 2022 (6212-6271)\\Ablage"),
        ("Projekt", "Archiv 2022 (6212-6271)\\6215 Torfeldaue\\Pläne"),
        ("Projekt", "6437 Torfeld\\Pläne"),
    ]
    for kind, rel_path in yes:
        assert name_rule.is_case_rel_path(kind, rel_path, sources), (kind, rel_path)
    for kind, rel_path in no:
        assert not name_rule.is_case_rel_path(kind, rel_path, sources), (kind, rel_path)


def test_is_case_path_in_collection_folder_with_depth_two_and_before_from_year():
    sources = [
        source(
            "Projekt",
            number_pattern=PROJECT_PATTERN,
            collection_folder=[
                {"pattern": r"^Kunden$", "depth": 2},
                {**ARCHIVE, "starting_at_year": 2024},
            ],
        )
    ]
    assert name_rule.is_case_rel_path("Projekt", "Kunden/Kunde A/1370 Halle", sources)
    assert not name_rule.is_case_rel_path("Projekt", "Kunden/Kunde A", sources)
    assert not name_rule.is_case_rel_path("Projekt", "Kunden/1370 Halle", sources)
    # before `ab_jahr` not read by itself, but a case (a request finds it)
    assert name_rule.is_case_rel_path("Projekt", "Archiv 2021/1370 Halle", sources)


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


def test_checker_gets_the_folder_of_the_file_store(tmp_path):
    checker = name_rule.checker(
        "Projekt", tmp_path, company(exclude=["*/Privat"]), [lock("Projekt", "", "77")]
    )
    assert checker(folder(tmp_path, "6437 Torfeld/Privat"))
    assert checker(folder(tmp_path, "6438 Ostau", "77"))
    assert not checker(folder(tmp_path, "6438 Ostau", "78"))
    # an empty path in the blocklist does not block the whole volume
    assert not checker(folder(tmp_path, "6439 Seehain"))
