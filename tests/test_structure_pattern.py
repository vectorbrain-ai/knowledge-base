"""Tests for `rules.structure_pattern`: the tree of names and the account before the first reading
in. Pure computation; folders and files are only names."""

import random
import unicodedata
from pathlib import Path

import pytest

from vbkb.config import locations, registry
from vbkb.rules import structure_pattern
from vbkb.rules.structure_pattern import (
    Finding,
    Kind,
    Listed,
    Part,
    Tree,
    TreeFolder,
    Weight,
    Words,
)

PATTERN = r"^(?P<number>\d{4})\s+(?P<name>.*)$"
ROOT = Path("/srv/data/Projekte")
USUAL = ("01 Angebot", "02 Planung", "03 Rechnung")
YEARS = {"pattern": r"^Archiv (?P<year>\d{4})$", "depth": 1, "starting_at_year": 2024}
CLIENTS = {"pattern": r"^Kunden$", "depth": 2}


def source(kind="Projekt", collection_folder=(), **fields):
    values = {name: entry.default for name, entry in registry.PARTS["source"].items()}
    default = {name: e.default for name, e in registry.PARTS["collection_folder"].items()}
    rules = [{**default, **rule} for rule in collection_folder]
    fixed = {"type": kind, "number_pattern": PATTERN, "without_number": "omit"}
    return {**values, **fixed, "collection_folder": rules, **fields}


CASES = source()
OPEN = source("Allgemein", only_text=True)


def tree(*paths, excluded=(), unreadable=()):
    """`paths` are files; with `/` at the end a folder without files."""
    files: dict[tuple[str, ...], list[str]] = {(): []}
    for path in paths:
        *members, name = path.split("/")
        files.setdefault(tuple(members), []).extend([name] if name else [])
    folders = [TreeFolder(members=m, files=tuple(names)) for m, names in files.items()]
    folders += [TreeFolder(members=tuple(p.split("/")), excluded=True) for p in excluded]
    folders += [TreeFolder(members=tuple(p.split("/")), reason="denied") for p in unreadable]
    return Tree(folders)


def listed(*paths, kind="Projekt", root=ROOT, neighbours=(), **fields):
    volume = locations.Volume(type=kind, path=root, name="")
    return Listed(volume=volume, tree=tree(*paths, **fields), neighbours=neighbours)


def case(name, *, folders=USUAL):
    return [f"{name}/{folder}/a.pdf" for folder in folders]


def cases(count=6, prefix=""):
    return [path for i in range(count) for path in case(f"{prefix}{4711 + i} Halle {i}")]


def total(account):
    return (
        account.case_files
        + account.free_files
        + account.outside_files
        + account.loose_files
        + account.unknown_files
    )


def only(findings):
    assert len(findings) == 1, findings
    return findings[0]


# --- Tree ---------------------------------------------------------------------------------------


def test_tree_names_what_lies_below():
    items = tree("a.pdf", "B/b.pdf", "B/C/D/d1.pdf", "B/C/D/d2.pdf", "A/")
    assert items.children(()) == [("A",), ("B",)]
    assert items.children(("A",)) == []
    assert [f.members for f in items.under(("B",))] == [("B",), ("B", "C"), ("B", "C", "D")]
    assert items.folder(("B", "C", "D")).files == ("d1.pdf", "d2.pdf")
    assert items.file_count(("B",)) == 3
    assert items.file_count(()) == 4


def test_tree_keeps_excluded_and_unreadable_folders():
    items = tree(excluded=["Privat"], unreadable=["Leitung"])
    assert items.folder(("Privat",)).excluded
    assert items.folder(("Leitung",)).reason == "denied"
    assert items.children(()) == [("Leitung",), ("Privat",)]


def test_tree_does_not_depend_on_the_order_of_the_listing():
    folders = [TreeFolder(members=m) for m in [(), ("A",), ("A", "B"), ("A", "C"), ("D",)]]
    expected = list(Tree(folders).under(()))
    assert [f.members for f in expected] == [f.members for f in folders]
    for seed in range(5):
        random.Random(seed).shuffle(folders)
        assert list(Tree(folders).under(())) == expected


def test_very_deep_tree():
    items = tree("/".join(["x"] * 3000) + "/a.pdf")
    assert items.file_count(()) == 1


# --- Account ------------------------------------------------------------------------------------


def test_every_file_lies_in_one_pot():
    rule = source(collection_folder=[YEARS])
    volume = listed(
        *cases(),
        "lose.pdf",
        "Archiv 2024/lose.pdf",
        *case("Archiv 2024/4800 Neu"),
        "Archiv 2023/lose.pdf",
        *case("Archiv 2023/4100 Alt"),
        "Allerlei/tief/a.pdf",
        "Allerlei/b.pdf",
        excluded=["Privat"],
    )
    free = listed("lose.pdf", "Preise/a.pdf", kind="Allgemein", root=ROOT.parent / "Offen")
    account, findings = structure_pattern.account([volume, free], [rule, OPEN])
    assert (account.cases, account.case_files) == (7, 21)
    # the loose files of an open volume are a free folder of their own
    assert (account.free_folders, account.free_files) == (2, 2)
    # the excluded folder and the case on request; the files next to it are left out too
    assert (account.outside_folders, account.outside_files) == (2, 4)
    assert account.loose_files == 2
    assert (account.unknown_folders, account.unknown_files) == (1, 2)
    assert total(account) == volume.tree.file_count(()) + free.tree.file_count(())
    left_over = [f for f in findings if f.weight is Weight.MISSING]
    assert sum(f.files for f in left_over) == account.loose_files + account.unknown_files


def test_clean_filing_has_no_finding():
    account, findings = structure_pattern.account([listed(*cases())], [CASES])
    assert findings == []
    assert (account.cases, account.case_files) == (6, 18)


def test_loose_files():
    rule = source(collection_folder=[CLIENTS])
    volume = listed("a.pdf", "b.pdf", "Kunden/Kunde A/c.pdf", *cases(prefix="Kunden/Kunde A/"))
    _, findings = structure_pattern.account([volume], [rule])
    assert findings == [
        Finding(
            part=Part.ACCOUNT,
            kind=Kind.LOOSE_FILES,
            rel_path=rel_path,
            volume=ROOT,
            weight=Weight.MISSING,
            files=files,
        )
        for rel_path, files in [("", 2), ("Kunden/Kunde A", 1)]
    ]


@pytest.mark.parametrize(
    ("paths", "name", "kind"),
    [
        (["Planung/a.pdf"], "Planung", Kind.SUBFOLDER_BESIDE),
        ([*case("Halle/4801 A"), *case("Halle/4802 B")], "Halle", Kind.UNKNOWN_COLLECTION_FOLDER),
        # recognized by the subfolders, the number is missing there too
        ([*case("Halle/A"), *case("Halle/B")], "Halle", Kind.UNKNOWN_COLLECTION_FOLDER),
        (case("48O1 Halle"), "48O1 Halle", Kind.CASE_WITHOUT_NUMBER),
        (["48O1 Halle/02 Planung/a.pdf"], "48O1 Halle", Kind.CASE_WITHOUT_NUMBER),
        (["Urlaub/a.pdf"], "Urlaub", Kind.UNKNOWN_FOLDER),
        # one case among three folders is no collection folder
        ([*case("X/4801 A"), "X/b/a.pdf", "X/c/a.pdf"], "X", Kind.UNKNOWN_FOLDER),
    ],
)
def test_kind_of_a_left_over_folder(paths, name, kind):
    _, findings = structure_pattern.account([listed(*cases(), *paths)], [CASES])
    finding = only(findings)
    assert (finding.rel_path, finding.kind) == (name, kind)
    assert (finding.weight, finding.files) == (Weight.MISSING, len(paths))


def test_one_usual_subfolder_says_nothing_if_the_cases_have_no_common_structure():
    mixed = [f"{4720 + i} Halle/Ordner {'abcdefgh'[i] * 3}/a.pdf" for i in range(8)]
    volume = listed(*cases(5), *mixed, "Allerlei/02 Planung/a.pdf")
    _, findings = structure_pattern.account([volume], [CASES])
    assert only(findings).kind is Kind.UNKNOWN_FOLDER


def test_usual_subfolder_in_other_unicode_form_case_and_numbering():
    paths = [f"{4711 + i} Halle/03 Vergütung/a.pdf" for i in range(5)]
    volume = listed(*paths, unicodedata.normalize("NFD", "7. VERGÜTUNG") + "/a.pdf")
    _, findings = structure_pattern.account([volume], [CASES])
    assert only(findings).kind is Kind.SUBFOLDER_BESIDE


def test_left_over_folder_without_files_is_only_a_hint():
    account, findings = structure_pattern.account([listed(*cases(), "Neu/leer/")], [CASES])
    assert (only(findings).weight, only(findings).files) == (Weight.HINT, 0)
    assert account.unknown_folders == 1


def test_files_of_the_operating_system_count_only_where_everything_is_read():
    system = ("Desktop.ini", ".DS_Store")
    rule = source(collection_folder=[YEARS])
    folders = ("4711 A/Plan", "Archiv 2024", "Archiv 2023/4100 Alt", "Allerlei")
    volume = listed(*system, *(f"{folder}/{name}" for folder in folders for name in system))
    free = listed(*system, "lose.pdf", *(f"Preise/{name}" for name in system), kind="Allgemein")
    account, findings = structure_pattern.account([volume], [rule])
    assert (account.case_files, total(account)) == (2, 2)
    # only a hint: nothing would be missing
    assert (only(findings).rel_path, only(findings).weight) == ("Allerlei", Weight.HINT)
    account, findings = structure_pattern.account([free], [OPEN])
    assert (account.free_folders, account.free_files, findings) == (2, 3, [])


def test_free_folders_that_nobody_reads_are_left_over():
    general = source(without_number="general")
    volume = listed(*cases(), "Preise/a.pdf")
    account, findings = structure_pattern.account([volume], [general])
    assert only(findings).rel_path == "Preise"
    account, findings = structure_pattern.account([volume], [general, OPEN])
    assert (findings, account.free_files) == ([], 1)


# --- Read twice ---------------------------------------------------------------------------------


def test_volume_in_another_is_read_twice():
    outer = listed(
        "Projekte/4711 A/a.pdf",
        "Projekte/4712 B/b.pdf",
        "Projekte/4712 B/c/c.pdf",
        kind="Allgemein",
        root=ROOT.parent,
    )
    inner = listed("4711 A/a.pdf", "4712 B/b.pdf", "4712 B/c/c.pdf")
    for volumes in ([outer, inner], [inner, outer]):
        account, findings = structure_pattern.account(volumes, [CASES, OPEN])
        assert only(findings) == Finding(
            part=Part.ACCOUNT,
            kind=Kind.READ_TWICE,
            rel_path="Projekte",
            volume=ROOT.parent,
            weight=Weight.WRONG,
            files=3,
            others=(ROOT / "4711 A", ROOT / "4712 B"),
        )
        assert total(account) == account.case_files == 3


def test_files_of_the_operating_system_in_two_volumes():
    """Reading in takes them from the free folder, but not as loose files of the inner volume."""
    outer = listed("Offen/desktop.ini", "Offen/a.pdf", kind="Allgemein", root=ROOT.parent)
    inner = listed("desktop.ini", "a.pdf", kind="Allgemein", root=ROOT.parent / "Offen")
    for volumes in ([outer, inner], [inner, outer]):
        account, findings = structure_pattern.account(volumes, [OPEN])
        assert (account.free_files, only(findings).files) == (2, 1)
    # what a volume with cases leaves over, another one reads
    volumes = [listed("Preise/desktop.ini"), listed("Preise/desktop.ini", kind="Allgemein")]
    for order in (volumes, volumes[::-1]):
        account, findings = structure_pattern.account(order, [CASES, OPEN])
        assert (account.free_files, total(account), findings) == (1, 1, [])


def test_volume_written_in_other_case_is_the_same():
    outer = listed("Projekte/4711 A/a.pdf", kind="Allgemein", root=ROOT.parent)
    inner = listed("4711 A/a.pdf", root=ROOT.parent / "PROJEKTE")
    _, findings = structure_pattern.account([outer, inner], [CASES, OPEN])
    assert only(findings).kind is Kind.READ_TWICE


def test_volume_excluded_in_the_outer_one_is_read_once():
    outer = listed("Preise/a.pdf", kind="Allgemein", root=ROOT.parent, excluded=["Projekte"])
    account, findings = structure_pattern.account([outer, listed(*cases())], [CASES, OPEN])
    assert findings == []
    assert total(account) == 19


def test_what_another_volume_reads_is_not_left_over():
    """Two types share a volume, each one recognizes only its own cases."""
    offers = source("Angebot", number_pattern=r"^A(?P<number>\d+)")
    paths = [*cases(), *case("A1 Halle"), "A2 leer/", "Allerlei/a.pdf", "lose.pdf"]
    volumes = [listed(*paths), listed(*paths, kind="Angebot")]
    account, findings = structure_pattern.account(volumes, [CASES, offers])
    assert [(f.kind, f.rel_path) for f in findings] == [
        (Kind.LOOSE_FILES, ""),
        (Kind.UNKNOWN_FOLDER, "Allerlei"),
    ]
    assert account.cases == 8
    assert total(account) == volumes[0].tree.file_count(())


def test_left_over_folder_counts_only_what_no_other_volume_reads():
    outer = listed("Büro/Projekte/4711 A/a.pdf", "Büro/b.pdf", root=ROOT.parent.parent)
    inner = listed("4711 A/a.pdf", root=ROOT.parent.parent / "Büro" / "Projekte")
    account, findings = structure_pattern.account([outer, inner], [CASES])
    assert (only(findings).rel_path, only(findings).files) == ("Büro", 1)
    assert (account.case_files, account.unknown_files) == (1, 1)


# --- Volumes with the same name -----------------------------------------------------------------


def test_same_name_counts_only_what_no_other_volume_reads():
    """The inner folder of the outer volume is the root of the third one, called like the second."""
    top = ROOT.parent
    volumes = [
        listed("x.pdf", kind="Allgemein", root=top / "Offen"),
        listed("Preise/a.pdf", "b.pdf", kind="Allgemein", root=top / "A" / "Daten"),
        listed("Daten/Preise/c.pdf", "Daten/d.pdf", kind="Allgemein", root=top / "B"),
        listed("Preise/c.pdf", "d.pdf", kind="Allgemein", root=top / "B" / "Daten"),
    ]
    account, findings = structure_pattern.account(volumes, [OPEN])
    same = only([f for f in findings if f.kind is Kind.SAME_NAME])
    assert (same.volume, same.weight, same.files) == (top / "B" / "Daten", Weight.HINT, 0)
    assert (account.free_files, total(account)) == (5, 5)


@pytest.mark.parametrize("form, missing", [("NFC", 1), ("NFD", 0)])
def test_same_name_compares_folders_like_reading_in(form, missing):
    """Case does not count, the Unicode form does: in another one both folders are read."""
    name = unicodedata.normalize(form, "BÜRO")
    volumes = [
        listed("x.pdf", kind="Allgemein", root=ROOT.parent / "Offen"),
        listed("Büro/a.pdf", kind="Allgemein", root=ROOT.parent / "A" / "Daten"),
        listed(f"{name}/b.pdf", kind="Allgemein", root=ROOT.parent / "B" / "Daten"),
    ]
    account, findings = structure_pattern.account(volumes, [OPEN])
    assert (only(findings).kind, only(findings).files) == (Kind.SAME_NAME, missing)
    assert (account.free_files, account.unknown_files) == (3 - missing, missing)


def test_same_name_with_an_empty_or_excluded_folder_is_only_a_hint():
    first = listed("Preise/a.pdf", "Privat/", kind="Allgemein", root=ROOT.parent / "A" / "Daten")
    second = listed(
        "Preise/", kind="Allgemein", root=ROOT.parent / "B" / "Daten", excluded=["Privat"]
    )
    offen = listed("x.pdf", kind="Allgemein", root=ROOT.parent / "Offen")
    _, findings = structure_pattern.account([offen, first, second], [OPEN])
    assert [(f.kind, f.weight, f.rel_path) for f in findings] == [(Kind.SAME_NAME, Weight.HINT, "")]


# --- Not given ----------------------------------------------------------------------------------


def test_neighbours_are_only_named():
    names = ("Angebote", "PROJEKTE", "Offen", "Leitung")
    volumes = [
        listed(*cases(), neighbours=names),
        listed("Preise/a.pdf", kind="Allgemein", root=ROOT.parent / "Offen", neighbours=names),
        listed(root=ROOT.parent / "Leitung" / "Projekte"),
    ]
    account, findings = structure_pattern.account(volumes, [CASES, OPEN])
    assert findings == [
        Finding(
            part=Part.ACCOUNT,
            kind=Kind.NOT_GIVEN,
            rel_path="Angebote",
            volume=ROOT.parent,
            weight=Weight.HINT,
            files=0,
        )
    ]
    assert total(account) == 19


def test_neighbour_inside_a_given_volume_is_given():
    outer = listed("Angebote/a.pdf", kind="Allgemein", root=ROOT.parent, excluded=["Projekte"])
    inner = listed(*cases(), neighbours=("Angebote",))
    _, findings = structure_pattern.account([outer, inner], [CASES, OPEN])
    assert findings == []


# --- Small and broken filings -------------------------------------------------------------------


@pytest.mark.parametrize("volumes", [[], [listed()], [listed(kind="Allgemein")]])
def test_nothing_there(volumes):
    account, findings = structure_pattern.account(volumes, [CASES, OPEN])
    assert (total(account), findings) == (0, [])


def test_two_cases_give_no_invented_suspicion():
    volume = listed("4711 A/Plan/a.pdf", "4712 B/Foto/a.pdf", "Foto/a.pdf")
    _, findings = structure_pattern.account([volume], [CASES])
    assert only(findings).kind is Kind.UNKNOWN_FOLDER


def test_unreadable_folder_does_not_stop_the_rest():
    volume = listed(*cases(), "Allerlei/a.pdf", unreadable=["4720 Zu"])
    account, findings = structure_pattern.account([volume], [CASES])
    assert only(findings).rel_path == "Allerlei"
    assert (account.cases, total(account)) == (7, 19)


@pytest.mark.parametrize("fields", [{"excluded": True}, {"reason": "denied"}])
def test_volume_locked_or_unreadable_as_a_whole(fields):
    volume = locations.Volume(type="Projekt", path=ROOT, name="")
    items = Listed(volume=volume, tree=Tree([TreeFolder(members=(), **fields)]))
    account, findings = structure_pattern.account([items], [CASES])
    assert (total(account), findings) == (0, [])
    assert account.outside_folders == (1 if "excluded" in fields else 0)


def test_unknown_source_is_left_over():
    account, findings = structure_pattern.account([listed("4711 A/a.pdf")], [OPEN])
    assert (only(findings).kind, account.unknown_files) == (Kind.UNKNOWN_FOLDER, 1)


def test_folder_readable_in_only_one_of_two_volumes_keeps_its_files():
    volumes = [listed("lose.pdf"), listed(kind="Angebot")]
    for order in (volumes, volumes[::-1]):
        account, findings = structure_pattern.account(order, [CASES, source("Angebot")])
        assert (account.loose_files, only(findings).files) == (1, 1)


# --- Learn --------------------------------------------------------------------------------------

NO_WORDS = Words(office=[], template=[])
WORDS = Words(office=["büro", "urlaub*"], template=["muster"])
AS_CASE = source(number_pattern="", without_number="as_case")
PEOPLE = ("Meyer, Anna", "Vogt, Uwe", "Kolb, Eva", "Hahn, Ida", "Arndt, Max", "Pohl, Tim")


def people(names=PEOPLE):
    return [path for name in names for path in case(name)]


def suspicious(*volumes, sources=(CASES,), words=NO_WORDS):
    patterns = structure_pattern.learn(volumes, sources)
    return structure_pattern.suspicious(volumes, sources, patterns, words)


def noticed(*volumes, **fields):
    return [(f.kind, f.rel_path, f.weight) for f in suspicious(*volumes, **fields)]


def test_learn_names_what_the_cases_have_in_common():
    paths = [*cases(), "4711 Halle 0/05 Fotos/a.jpg", "4720 Turm-Nord/02 Planung/2024/a.pdf"]
    pattern = structure_pattern.learn([listed(*paths)], [CASES, OPEN])["Projekt"]
    assert pattern.cases == 7
    assert pattern.usual.names == ("planung", "angebot", "rechnung")  # the most frequent first
    assert (pattern.usual.share, pattern.common_structure) == (1.0, True)
    assert pattern.places == {("angebot",), ("planung",), ("rechnung",)}
    assert [(s.form, s.cases, s.example) for s in pattern.spellings] == [
        ("# w #", 6, "4711 Halle 0"),
        ("# w-w", 1, "4720 Turm-Nord"),
    ]


def test_learn_without_common_structure():
    paths = [f"{4711 + i} Halle/{'abcdefgh'[i] * 3}/a.pdf" for i in range(8)]
    pattern = structure_pattern.learn([listed(*paths)], [CASES])["Projekt"]
    assert (pattern.cases, pattern.usual.names, pattern.common_structure) == (8, (), False)
    assert noticed(listed(*paths)) == []


def test_learn_leaves_out_unreadable_cases():
    denied = [f"{4800 + i} Turm" for i in range(8)]
    pattern = structure_pattern.learn([listed(*cases(8), unreadable=denied)], [CASES])["Projekt"]
    assert (pattern.cases, pattern.usual.share) == (16, 1.0)


@pytest.mark.parametrize(("count", "own"), [(5, set()), (6, {"w_w"})])
def test_spelling_of_the_company_needs_a_twentieth_of_the_cases(count, own):
    """And never one that folders inside a case have too, such as "w #"."""
    paths = [f"Fall {i}/a.pdf" for i in range(120 - count)]
    paths += [f"Haus_{'A' * (i + 1)}/a.pdf" for i in range(count)]
    assert structure_pattern.learn([listed(*paths)], [AS_CASE])["Projekt"].own_forms == own


def test_learn_counts_a_case_once_if_two_volumes_list_it():
    rule = source(collection_folder=[{"pattern": "^Projekte$", "depth": 1}])
    volumes = [listed(*cases()), listed(*cases(prefix="Projekte/"), root=ROOT.parent)]
    assert structure_pattern.learn(volumes, [rule])["Projekt"].cases == 6


@pytest.mark.parametrize(
    "volumes", [[], [listed()], [listed("Preise/a.pdf", kind="Allgemein")], [listed("X/a.pdf")]]
)
def test_learn_from_nothing(volumes):
    patterns = structure_pattern.learn(volumes, [CASES, OPEN])
    assert list(patterns) == ["Projekt"]
    assert (patterns["Projekt"].cases, patterns["Projekt"].common_structure) == (0, False)
    assert structure_pattern.suspicious(volumes, [CASES, OPEN], patterns, WORDS) == []


@pytest.mark.parametrize("rule", [CASES, AS_CASE])
def test_clean_filing_is_not_suspicious(rule):
    assert noticed(listed(*cases()), sources=[rule], words=WORDS) == []


@pytest.mark.parametrize("rule", [CASES, AS_CASE])
def test_two_cases_are_not_suspicious(rule):
    assert noticed(listed("4711 A/Plan/a.pdf", "4712 B/Foto/a.pdf"), sources=[rule]) == []


# --- Words --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "name", "office", "template"),
    [
        ("büro", "BÜRO intern", True, True),
        ("büro", unicodedata.normalize("NFD", "Büro"), True, True),
        ("büro", "Bürobau", False, False),
        ("büro*", "Bürobau", True, True),
        ("büro*", "Neubüro", False, False),
        # `_` joins only for the office words, or real cases would be hit
        ("büro", "Obj_12_Büro", False, True),
        ("büro", "Büro2024", False, False),
        ("bitte kopieren", "00 Bitte kopieren", True, True),
        ("bitte kopieren", "bitte nicht kopieren", False, False),
        ("", "Büro", False, False),
        (" ", "Büro 1", False, False),
        ("*", "Büro", False, False),
        ("a.c", "abc", False, False),
    ],
)
def test_words(entry, name, office, template):
    words = Words(office=[entry], template=[entry])
    assert (words.office(name), words.template(name)) == (office, template)


def test_an_empty_entry_does_not_hide_the_others():
    words = Words(office=["", "*", "büro"], template=[])
    assert words.office("Büro") and not words.office("Halle")
    assert not words.template("Muster")


# --- Case in a case -----------------------------------------------------------------------------


def test_case_in_a_case():
    volume = listed(*cases(), *case("4711 Halle 0/Ablage/Turm"))
    finding = only(suspicious(volume))
    assert finding == Finding(
        part=Part.SUSPICIOUS,
        kind=Kind.CASE_IN_CASE,
        rel_path="4711 Halle 0/Ablage/Turm",
        volume=ROOT,
        weight=Weight.WRONG,
        files=3,
        others=(ROOT / "4711 Halle 0",),
    )


@pytest.mark.parametrize(
    ("name", "folders", "expected"),
    [
        ("Turm", USUAL[:2], [Weight.SUSPICION]),
        ("4715-Turm", USUAL[:2], [Weight.WRONG]),  # the name says it too
        ("Turm", USUAL[:1], []),
        ("alt", USUAL, []),  # an old state of the same case
        ("4711 Halle alt", USUAL, []),  # its own number
    ],
)
def test_case_in_a_case_by_its_subfolders(name, folders, expected):
    spelled = [path for i in range(5) for path in case(f"{4712 + i * 2}-Turm")]
    rule = source(number_pattern=r"^(?P<number>\d{4})[ -](?P<name>.*)$")
    volume = listed(*cases(1), *spelled, *case(f"4711 Halle 0/{name}", folders=folders))
    found = noticed(volume, sources=[rule])
    assert found == [(Kind.CASE_IN_CASE, f"4711 Halle 0/{name}", weight) for weight in expected]


@pytest.mark.parametrize(
    ("name", "expected"),
    [("Lang, Mia", True), ("Lang Mia", False), ("Lang, Mia, alt", False)],
)
def test_case_in_a_case_by_its_spelling(name, expected):
    volume = listed(*people(), f"Meyer, Anna/{name}/a.pdf")
    found = noticed(volume, sources=[AS_CASE])
    place = f"Meyer, Anna/{name}"
    assert found == ([(Kind.CASE_IN_CASE, place, Weight.SUSPICION)] if expected else [])


def test_spelling_with_a_number_counts_only_among_the_numbers_of_the_company():
    rule = source(number_pattern=r"^P(?P<number>\d+)-")
    paths = [path for i in range(5) for path in case(f"P{100 + i * 10}-Halle")]
    volume = listed(*paths, "P100-Halle/P115-Turm/a.pdf", "P100-Halle/P900-Schraube/a.pdf")
    assert noticed(volume, sources=[rule]) == [
        (Kind.CASE_IN_CASE, "P100-Halle/P115-Turm", Weight.SUSPICION)
    ]


@pytest.mark.parametrize(("count", "expected"), [(4, 4), (5, 0)])
def test_the_same_in_five_cases_is_a_habit(count, expected):
    """Differently placed, so that only the number of cases makes it a habit."""
    inside = [
        f"{name}/Ablage {'abcde'[i] * 3}/Lang, Mia/a" for i, name in enumerate(PEOPLE[:count])
    ]
    assert len(noticed(listed(*people(), *inside), sources=[AS_CASE])) == expected


def test_usual_place_is_not_suspicious():
    inside = [path for i in range(5) for path in case(f"{4711 + i} Halle {i}/Nachtrag")]
    assert noticed(listed(*cases(), *inside)) == []


@pytest.mark.parametrize(
    ("inside", "weight"),
    [
        (["Vogt, Uwe/a.pdf"], Weight.SUSPICION),
        (case("Vogt, Uwe", folders=USUAL[:1]), Weight.SUSPICION),
        (case("Vogt, Uwe", folders=USUAL[:2]), Weight.WRONG),
    ],
)
def test_copy_in_a_case(inside, weight):
    volume = listed(*people(), *(f"Meyer, Anna/{path}" for path in inside))
    found = suspicious(volume, sources=[AS_CASE])
    assert [(f.kind, f.rel_path, f.weight) for f in found] == [
        (Kind.COPY_IN_CASE, "Meyer, Anna/Vogt, Uwe", weight)
    ]
    assert found[0].others == (ROOT / "Meyer, Anna", ROOT / "Vogt, Uwe")


def test_copy_in_a_case_names_at_most_three_places():
    roots = [ROOT.with_name(f"Projekte {i}") for i in range(4)]
    volumes = [listed(*people(), root=root) for root in roots]
    without = [name for name in PEOPLE if name != "Vogt, Uwe"]
    volumes[0] = listed(*people(without), *case("Meyer, Anna/Vogt, Uwe"), root=roots[0])
    found = suspicious(*volumes, sources=[AS_CASE])
    copy = only([f for f in found if f.kind is Kind.COPY_IN_CASE])
    assert copy.others == (
        roots[0] / "Meyer, Anna",
        roots[1] / "Vogt, Uwe",
        roots[2] / "Vogt, Uwe",
    )


def test_copy_in_a_case_names_only_the_original_of_the_same_client():
    clients = [f"{name} {'A' * i}" for i in range(1, 8) for name in PEOPLE]
    paths = [p for c in clients for year in (2023, 2024) for p in case(f"{c}/Steuer {year}")]
    copied = clients[-4:]  # from five on the name counts as a usual subfolder
    copies = [p for c in copied for p in case(f"{c}/Steuer 2024/Steuer 2023")]
    found = suspicious(listed(*paths, *copies), sources=[BY_CLIENT])
    assert {f.kind for f in found} == {Kind.COPY_IN_CASE}
    assert {f.rel_path: f.others for f in found} == {
        f"{c}/Steuer 2024/Steuer 2023": (ROOT / c / "Steuer 2024", ROOT / c / "Steuer 2023")
        for c in copied
    }


def test_copy_in_a_case_is_not_its_own_original():
    """Another volume reads the copy as a case."""
    without = [name for name in PEOPLE if name != "Vogt, Uwe"]
    old = ROOT.with_name("Projekte alt")
    volumes = [
        listed(*people(without), *case("Meyer, Anna/Vogt, Uwe")),
        listed(*case("Vogt, Uwe"), root=ROOT / "Meyer, Anna"),
        listed(*people(), root=old),
    ]
    found = suspicious(*volumes, sources=[AS_CASE])
    copy = only([f for f in found if f.kind is Kind.COPY_IN_CASE])
    assert copy.others == (ROOT / "Meyer, Anna", old / "Vogt, Uwe")


@pytest.mark.parametrize("place", ["Lohnabrechnungen", "02 Planung/Ablage/LOHN_2024"])
def test_payroll_folder_in_a_case_is_a_subfolder_like_any_other(place):
    """It is not reported itself, and what lies below it is compared."""
    folder = f"4711 Halle 0/{place}"
    assert noticed(listed(*cases(), f"{folder}/a.pdf"), words=WORDS) == []
    assert noticed(listed(*cases(), *case(f"{folder}/Turm")), words=WORDS) == [
        (Kind.CASE_IN_CASE, f"{folder}/Turm", Weight.WRONG)
    ]


@pytest.mark.parametrize(
    ("name", "expected"), [("Meyer, Anna", True), ("MEYER, ANNA", True), ("Meyer", False)]
)
def test_case_in_itself(name, expected):
    volume = listed(*people(), *case(f"Meyer, Anna/Ablage/{name}", folders=USUAL[:1]))
    found = suspicious(volume, sources=[AS_CASE])
    assert [(f.kind, f.rel_path, f.weight, f.others) for f in found] == [
        (
            Kind.IN_ITSELF,
            f"Meyer, Anna/Ablage/{name}",
            Weight.SUSPICION,
            (ROOT / "Meyer, Anna",),
        )
    ] * expected


def test_copy_at_a_usual_place():
    """The same in five cases, but each one is a whole case."""
    inside = [p for name in PEOPLE if name != "Vogt, Uwe" for p in case(f"{name}/Vogt, Uwe")]
    found = noticed(listed(*people(), *inside), sources=[AS_CASE])
    assert [kind for kind, _, _ in found].count(Kind.COPY_IN_CASE) == 5


@pytest.mark.parametrize(("folders", "expected"), [(("X",), 0), (USUAL[:1], 1)])
def test_copy_of_a_case_with_a_rare_spelling(folders, expected):
    inside = case("Meyer, Anna/Lang-Mia", folders=folders)
    found = noticed(listed(*people(), *case("Lang-Mia"), *inside), sources=[AS_CASE])
    assert [kind for kind, _, _ in found] == [Kind.COPY_IN_CASE] * expected


@pytest.mark.parametrize(("form", "form_inside"), [("NFC", "NFD"), ("NFD", "NFC")])
def test_copy_in_other_unicode_form(form, form_inside):
    names = [*PEOPLE[:5], unicodedata.normalize(form, "Müller, Jürgen")]
    inside = case(unicodedata.normalize(form_inside, "Meyer, Anna/MÜLLER, Jürgen"))
    found = noticed(listed(*people(names), *inside), sources=[AS_CASE])
    assert [(kind, weight) for kind, _, weight in found] == [(Kind.COPY_IN_CASE, Weight.WRONG)]


def test_the_same_on_different_levels_is_no_habit():
    inside = [
        f"{name}/{'Ablage/' * (i % 2)}Lang, {'ABCDEF'[i] * 3}/a" for i, name in enumerate(PEOPLE)
    ]
    assert len(noticed(listed(*people(), *inside), sources=[AS_CASE])) == 6


@pytest.mark.parametrize(("above", "expected"), [("a/b/c/d", 1), ("a/b/c/d/e", 0)])
def test_only_five_levels_of_a_case_are_compared(above, expected):
    inside = case(f"4711 Halle 0/{above}/Turm")
    assert len(noticed(listed(*cases(), *inside))) == expected


def test_excluded_folder_in_a_case_is_not_suspicious():
    volume = listed(*people(), excluded=["Meyer, Anna/Vogt, Uwe"])
    assert noticed(volume, sources=[AS_CASE]) == []


# --- Collection folder or subfolder as a case ---------------------------------------------------


def test_collection_folder_as_case():
    inside = [*case("4800 Halle Nord/Turm"), *case("4800 Halle Nord/Steg")]
    finding = only(suspicious(listed(*cases(), *inside)))
    assert (finding.kind, finding.weight) == (Kind.COLLECTION_FOLDER_AS_CASE, Weight.WRONG)
    assert (finding.rel_path, finding.files) == ("4800 Halle Nord", 6)
    assert finding.others == (ROOT / "4800 Halle Nord/Steg", ROOT / "4800 Halle Nord/Turm")


@pytest.mark.parametrize(
    ("folders", "beside", "kind", "weight"),
    [
        (USUAL, (), Kind.COLLECTION_FOLDER_AS_CASE, Weight.WRONG),
        (USUAL[:2], (), Kind.COLLECTION_FOLDER_AS_CASE, Weight.SUSPICION),
        (USUAL[:2], ("X",), Kind.COLLECTION_FOLDER_AS_CASE, Weight.SUSPICION),
        # less than half of its folders, or a usual subfolder of its own: a case
        (USUAL, ("X", "Y"), Kind.CASE_IN_CASE, Weight.WRONG),
        (USUAL, ("01 Angebot",), Kind.CASE_IN_CASE, Weight.WRONG),
    ],
)
def test_collection_folder_with_one_case(folders, beside, kind, weight):
    inside = case("4800 Nord/Turm", folders=folders)
    volume = listed(*cases(), *inside, *(f"4800 Nord/{name}/a.pdf" for name in beside))
    found = only(suspicious(volume))
    assert (found.kind, found.weight) == (kind, weight)


OLD = ("Beck, Jan", "Kern, Ute", "Lang, Mia", "Wolf, Lea")


def per_year(years, names, prefix=""):
    """Other names in every year, so that none becomes a usual subfolder."""
    return [
        f"{prefix}{2012 + i}/{name.replace('@', 'abcdefgh'[i])}/a.pdf"
        for i in range(years)
        for name in names
    ]


@pytest.mark.parametrize("years", [4, 5, 8])
@pytest.mark.parametrize("folders", [(), USUAL[:1]])
def test_years_full_of_cases_are_no_habit(years, folders):
    """As many as they may be: each year would become one case."""
    old = per_year(years, ["/".join((f"{name}@", *folders)) for name in OLD])
    found = {f.rel_path: f for f in suspicious(listed(*people(), *old), sources=[AS_CASE])}
    if years < 5:  # each one by itself, as before
        assert {f.kind for path, f in found.items() if "/" in path} == {Kind.CASE_IN_CASE}
        return
    assert sorted(found) == [f"{2012 + i}" for i in range(years)]
    assert {(f.kind, f.weight) for f in found.values()} == {
        (Kind.COLLECTION_FOLDER_AS_CASE, Weight.SUSPICION)
    }
    assert found["2012"].others == tuple(ROOT / "2012" / f"{name}a" for name in OLD)


@pytest.mark.parametrize(
    ("inside", "expected"),
    [
        (("Lang, Mia@", "Beck, Jan@", "X@", "Y@"), True),
        (("Lang, Mia@", "Beck, Jan@", "X@", "Y@", "Z@"), False),  # less than half of its folders
        (("Lang, Mia@",), False),
        (("Lang, Mia@", "Beck, Jan@", "01 Angebot"), False),  # a usual subfolder: a case
        (("Personen@/Lang, Mia@", "Personen@/Beck, Jan@"), False),  # not directly in it
    ],
)
def test_habit_with_or_without_a_collection_folder(inside, expected):
    # Not only a year as the name: that alone is a suspicion.
    paths = per_year(5, inside, prefix="Archiv ")
    found = noticed(listed(*people(), *paths), sources=[AS_CASE])
    kinds = [kind for kind, path, _ in found if "/" not in path]
    assert (kinds == [Kind.COLLECTION_FOLDER_AS_CASE] * 5) == expected


MANY = tuple(f"{last}, {first}" for first in ("Anna", "Uwe") for last in "ABCDEFGHIJKLMNOPQRST")
YEAR_NAMES = [f"{2012 + i}" for i in range(8)]


def in_years(years, names, folders=()):
    """The same names in every year."""
    return [
        f"{year}/{name}/{folder}a.pdf"
        for year in YEAR_NAMES[:years]
        for name in names
        for folder in ([f"{f}/" for f in folders] or [""])
    ]


@pytest.mark.parametrize("years", [5, 8])
@pytest.mark.parametrize("folders", [(), USUAL[:1], USUAL])
@pytest.mark.parametrize(
    "current",
    [MANY, tuple(f"{name}x" for name in MANY), ()],
    ids=["the same clients", "other clients", "only years"],
)
def test_years_with_the_same_clients(years, folders, current):
    """Only the years are named: the current clients are no subfolders of them."""
    now = [path for name in current for path in case(name)]
    volume = listed(*now, *in_years(years, MANY[:30], folders))
    found = noticed(volume, sources=[AS_CASE])
    assert sorted(path for _, path, _ in found) == YEAR_NAMES[:years]
    assert {kind for kind, _, _ in found} == {Kind.COLLECTION_FOLDER_AS_CASE}


def test_years_do_not_teach_usual_subfolders():
    def usual(*paths):
        return structure_pattern.learn([listed(*paths)], [AS_CASE])["Projekt"].usual

    now = [path for name in MANY for path in case(name)]
    assert usual(*now, *in_years(8, MANY)) == usual(*now)
    assert usual(*in_years(8, MANY)).names == ()


def test_year_that_is_a_case_is_only_a_suspicion():
    volume = listed(*people(), *(f"2016/{name}/a.pdf" for name in ("Bilanz", "GuV", "Anhang")))
    found = only(suspicious(volume, sources=[AS_CASE]))
    assert (found.kind, found.rel_path) == (Kind.COLLECTION_FOLDER_AS_CASE, "2016")
    assert found.weight is Weight.SUSPICION
    assert found.others == tuple(ROOT / "2016" / name for name in ("Anhang", "Bilanz", "GuV"))


@pytest.mark.parametrize(
    ("paths", "excluded", "rule"),
    [
        (["2016/Bilanz/a.pdf", "2016/b.pdf"], (), {}),  # only one subfolder
        (["2016/Bilanz/a.pdf"], ("2016/GuV",), {}),
        (["Archiv 2016/Bilanz/a.pdf", "Archiv 2016/GuV/a.pdf"], (), {}),
        (["2016/Bilanz/a.pdf", "2016/GuV/a.pdf"], (), {"number_pattern": r"^(?P<number>\d+)"}),
        (["Kunden/K/2016/Bilanz/a.pdf", "Kunden/K/2016/GuV/a.pdf"], (), {}),
    ],
)
def test_year_that_is_no_collection_folder(paths, excluded, rule):
    fields = {"number_pattern": "", "without_number": "as_case", **rule}
    volume = listed(*people(), *paths, excluded=excluded)
    found = noticed(volume, sources=[source(collection_folder=[CLIENTS], **fields)])
    assert Kind.COLLECTION_FOLDER_AS_CASE not in {kind for kind, _, _ in found}


@pytest.mark.parametrize(
    ("having", "folders", "expected"),
    [
        (4, ("Post", "Bank"), True),
        (5, ("Post", "Bank"), False),
        (5, ("Post", "X"), False),  # half of its folders
        (5, ("Post", "X", "Y"), True),
    ],
)
def test_year_that_many_cases_have_inside_is_a_misplaced_subfolder(having, folders, expected):
    inside = [f"{name}/2016/{f}/a.pdf" for name in MANY[:having] for f in ("Post", "Bank")]
    now = [path for name in MANY for path in case(name)]
    volume = listed(*now, *inside, *(f"2016/{name}/a.pdf" for name in folders))
    kinds = {path: kind for kind, path, _ in noticed(volume, sources=[AS_CASE])}
    assert (kinds.get("2016") is Kind.COLLECTION_FOLDER_AS_CASE) == expected


FORMER = tuple(f"{name}x" for name in MANY[:30])


@pytest.mark.parametrize(
    "names",
    [
        MANY[:30],
        FORMER,
        (MANY[0], *FORMER),
        tuple(name.replace(" ", "_") for name in MANY[:30]),
        tuple(f"01 {name}" for name in MANY[:30]),
        (*MANY[:30], "Post"),  # as in the years of the clients
    ],
    ids=["current", "former", "one still current", "other spelling", "numbered", "with post"],
)
def test_years_with_clients_that_have_years_inside(names):
    """What lies in these years tells that they are no misplaced subfolders."""
    now = [f"{name}/{year}/Post/a.pdf" for name in MANY for year in YEAR_NAMES]
    found = noticed(listed(*now, *in_years(8, names)), sources=[AS_CASE])
    assert sorted(path for _, path, _ in found) == YEAR_NAMES
    assert {kind for kind, _, _ in found} == {Kind.COLLECTION_FOLDER_AS_CASE}


def test_subfolder_as_case():
    rule = source(number_pattern="", without_number="as_case", collection_folder=[CLIENTS])
    paths = [path for i in range(6) for path in case(f"Kunden/Kunde {i}/Fall {i}")]
    volume = listed(*paths, *case("Kunden/Kunde X"))
    finding = only(suspicious(volume, sources=[rule]))
    assert (finding.kind, finding.weight) == (Kind.SUBFOLDER_AS_CASE, Weight.WRONG)
    assert (finding.rel_path, finding.files) == ("Kunden/Kunde X", 3)
    assert finding.others == tuple(ROOT / "Kunden/Kunde X" / name for name in USUAL)


def clients(cases_of):
    """200 clients; `cases_of` gives the paths of the cases of a client below its folder."""
    names = [f"Kunde {chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(200)]
    return listed(*(f"Kunden/{n}/{p}" for i, n in enumerate(names) for p in cases_of(i, n)))


def test_name_of_more_cases_than_have_it_inside_is_no_usual_subfolder():
    """The year before was copied into the case of ten clients."""
    rule = source(number_pattern="", without_number="as_case", collection_folder=[CLIENTS])

    def cases_of(i, _):
        inside = ["Steuer 2023/Steuer 2022/a.pdf"] if i < 10 else []
        return [*case("Steuer 2022"), *case("Steuer 2023"), *inside]

    volume = clients(cases_of)
    pattern = structure_pattern.learn([volume], [rule])["Projekt"]
    assert pattern.usual.names == ("angebot", "planung", "rechnung")
    assert suspicious(volume, sources=[rule]) == []


@pytest.mark.parametrize(
    ("without", "expected"),
    [
        (1, 1),
        (100, 100),
        # Accepted limit: from here on more cases are named like the subfolders than have them, and
        # nothing tells the mistake from cases like "Steuer 2022" that also lie in another case.
        (101, 0),
    ],
)
def test_missing_case_folder_is_noticed_up_to_half_of_the_clients(without, expected):
    rule = source(number_pattern="", without_number="as_case", collection_folder=[CLIENTS])
    directly = [f"{folder}/a.pdf" for folder in USUAL]
    volume = clients(lambda i, name: directly if i < without else case(f"Fall {name}"))
    kinds = [kind for kind, *_ in noticed(volume, sources=[rule])]
    assert kinds.count(Kind.SUBFOLDER_AS_CASE) == expected


def test_usual_subfolder_beside_the_cases():
    volume = listed(*people(), "02 Planung/a.pdf")
    finding = only(suspicious(volume, sources=[AS_CASE]))
    assert (finding.kind, finding.rel_path) == (Kind.SUBFOLDER_BESIDE, "02 Planung")
    assert (finding.part, finding.weight) == (Part.SUSPICIOUS, Weight.SUSPICION)


# --- Probably no case ---------------------------------------------------------------------------


@pytest.mark.parametrize(("name", "expected"), [("4700 Muster", True), ("4700 Musterhaus", False)])
def test_template_with_a_number(name, expected):
    found = noticed(listed(*cases(), *case(name)), words=WORDS)
    assert found == ([(Kind.NO_CASE, name, Weight.SUSPICION)] if expected else [])


@pytest.mark.parametrize(
    ("name", "folders", "kinds"),
    [
        ("Urlaubsplan", ("X",), [Kind.NO_CASE]),
        ("Urlaub, Eva", USUAL, []),  # a person of this name
        ("Obj_12_Büro", ("X",), [Kind.LOOKS_DIFFERENT]),
    ],
)
def test_office_folder_as_case(name, folders, kinds):
    volume = listed(*people(), *case(name, folders=folders))
    assert [k for k, _, _ in noticed(volume, sources=[AS_CASE], words=WORDS)] == kinds


@pytest.mark.parametrize(("count", "expected"), [(3, True), (4, False)])
def test_foreign_main_folder_among_five(count, expected):
    rule = source(
        number_pattern="",
        without_number="as_case",
        collection_folder=[{"pattern": ".*", "depth": 1}],
    )
    paths = [p for name in PEOPLE[:count] for i in "ab" for p in case(f"{name}/Fall {i}")]
    found = noticed(listed(*paths, "Drucker-1/Alt/a.pdf"), sources=[rule])
    kind = Kind.LOOKS_DIFFERENT if expected else Kind.NO_CASE
    place = "Drucker-1/Alt" if expected else "Drucker-1"
    assert found == [(kind, place, Weight.SUSPICION)]


@pytest.mark.parametrize(("count", "expected"), [(2, 2), (3, 0)])
def test_three_foreign_main_folders_are_a_habit(count, expected):
    foreign = [f"{name}/Alt/a.pdf" for name in ("Drucker-1", "Keller-1", "Lager-1")[:count]]
    found = noticed(listed(*by_client("2024-{} Fall"), *foreign), sources=[BY_CLIENT])
    assert [kind for kind, _, _ in found].count(Kind.NO_CASE) == expected


@pytest.mark.parametrize(("further", "expected"), [(10, True), (11, False)])
def test_foreign_main_folder_needs_cases_with_usual_subfolders(further, expected):
    """5 of 16 cases have some, or 5 of 17."""
    paths = [path for name in PEOPLE[:5] for path in case(f"{name}/Fall")]
    paths += [f"{PEOPLE[i % 5]}/Kauf {'A' * (i + 1)}/a.pdf" for i in range(further)]
    found = noticed(listed(*paths, "Drucker-1/Alt/a.pdf"), sources=[BY_CLIENT])
    assert ((Kind.NO_CASE, "Drucker-1", Weight.SUSPICION) in found) == expected


def test_words_in_the_name_of_a_case_below_a_client():
    paths = [f"{name}/Fall {name[:3]}/a.pdf" for name in PEOPLE]
    paths += [f"Meyer, Anna/{name}/a.pdf" for name in ("Büro", "Kauf", "Muster")]
    found = noticed(listed(*paths), sources=[BY_CLIENT], words=WORDS)
    assert found == [
        (Kind.LOOKS_DIFFERENT, f"Meyer, Anna/{name}", Weight.SUSPICION)
        for name in ("Büro", "Muster")
    ]


@pytest.mark.parametrize(("without", "expected"), [(5, 5), (6, 0)])
def test_few_cases_without_usual_subfolders_look_different(without, expected):
    paths = [*people(), *people(["Lang, Mia", "Lang, Ben", "Lang, Tom"])]
    paths += [f"Sommer, {'ABCDEF'[i]}/a.pdf" for i in range(without)]
    found = noticed(listed(*paths), sources=[AS_CASE])
    assert [kind for kind, _, _ in found] == [Kind.LOOKS_DIFFERENT] * expected


def test_other_spelling_looks_different_without_common_structure():
    paths = [f"{name}/a.pdf" for name in PEOPLE]
    found = noticed(listed(*paths, "Drucker/a.pdf"), sources=[AS_CASE])
    assert found == [(Kind.LOOKS_DIFFERENT, "Drucker", Weight.SUSPICION)]
    # names of plain words can look like anything
    plain = [f"{name.replace(',', '')}/a.pdf" for name in PEOPLE]
    assert noticed(listed(*plain, "Drucker-1/a.pdf"), sources=[AS_CASE]) == []


def test_unreadable_case_does_not_look_different():
    volume = listed(*people(), unreadable=["Lang, Mia"])
    assert noticed(volume, sources=[AS_CASE]) == []


@pytest.mark.parametrize(("without", "expected"), [(6, 6), (7, 0)])
def test_few_is_a_tenth_in_a_large_company(without, expected):
    paths = people([f"Meyer, {'A' * (i + 1)}" for i in range(60 - without)])
    paths += [f"Sommer, {'A' * (i + 1)}/a.pdf" for i in range(without)]
    assert len(noticed(listed(*paths), sources=[AS_CASE])) == expected


# --- Wrong level --------------------------------------------------------------------------------

BY_CLIENT = source(
    number_pattern="",
    without_number="as_case",
    collection_folder=[{"pattern": ".*", "depth": 1}],
)
BY_CLIENT_NUMBERED = source(collection_folder=[{"pattern": ".*", "depth": 1}])


def by_client(form):
    return [p for i in range(12) for p in case(f"{PEOPLE[i % 6]}/{form.format(10 + i)}")]


def test_folder_named_like_those_further_down():
    volume = listed(*by_client("2024-{} Fall"), "2024-07 Kauf/X/a.pdf")
    finding = only(suspicious(volume, sources=[BY_CLIENT]))
    assert (finding.kind, finding.weight) == (Kind.LEVEL_TOO_HIGH, Weight.SUSPICION)
    assert (finding.rel_path, finding.files) == ("2024-07 Kauf", 1)


@pytest.mark.parametrize(
    ("rule", "form"), [(BY_CLIENT, "2024-{} Fall"), (BY_CLIENT_NUMBERED, "47{} Halle")]
)
def test_folder_named_like_those_further_up(rule, form):
    """Also one that is left over because it has no number."""
    volume = listed(*by_client(form), *case("Meyer, Anna/Vogt, Uwe"))
    assert noticed(volume, sources=[rule]) == [
        (Kind.LEVEL_TOO_LOW, "Meyer, Anna/Vogt, Uwe", Weight.SUSPICION)
    ]


@pytest.mark.parametrize(("rule", "count"), [(BY_CLIENT, 2), (BY_CLIENT_NUMBERED, 1)])
def test_files_of_the_operating_system_count_only_in_a_case(rule, count):
    """As in the account: with the rule for numbers the folder is left over."""
    paths = [f"Meyer, Anna/Vogt, Uwe/{name}" for name in ("a.pdf", "X/.DS_Store")]
    volume = listed(*by_client("47{} Halle"), *paths)
    assert only(suspicious(volume, sources=[rule])).files == count


@pytest.mark.parametrize(
    ("path", "kind"),
    [
        ("Urlaub/X/a.pdf", Kind.NO_CASE),
        ("Urlaub/Kauf/01 Angebot/a.pdf", Kind.LEVEL_TOO_HIGH),  # holds a real case
        ("Kauf/X/a.pdf", Kind.LEVEL_TOO_HIGH),
    ],
)
def test_office_folder_beside_the_clients(path, kind):
    """Written like the cases, but nobody should move it down to them."""
    volume = listed(*by_client("Scheidung"), path)
    found = noticed(volume, sources=[BY_CLIENT], words=WORDS)
    assert found == [(kind, path.split("/")[0], Weight.SUSPICION)]


@pytest.mark.parametrize(
    ("rule", "paths", "unreadable"),
    [
        (BY_CLIENT, [], ["Urlaub/Kauf"]),  # may be a real case
        (BY_CLIENT_NUMBERED, ["Urlaub/X/a.pdf"], []),  # only numbers make a case, none is inside
    ],
)
def test_office_folder_that_is_named_only_by_its_level(rule, paths, unreadable):
    volume = listed(*by_client("Scheidung"), *paths, unreadable=unreadable)
    found = noticed(volume, sources=[rule], words=WORDS)
    assert (Kind.LEVEL_TOO_HIGH, "Urlaub", Weight.SUSPICION) in found


@pytest.mark.parametrize(("count", "expected"), [(2, 2), (3, 0)])
def test_level_says_nothing_if_its_names_are_mixed(count, expected):
    wrong = [f"2024-0{i} Kauf/X/a.pdf" for i in range(count)]
    found = noticed(listed(*by_client("2024-{} Fall"), *wrong), sources=[BY_CLIENT])
    assert [kind for kind, _, _ in found].count(Kind.LEVEL_TOO_HIGH) == expected


@pytest.mark.parametrize(("count", "expected"), [(4, 4), (5, 0)])
def test_the_same_spelling_five_times_on_a_level_is_a_habit(count, expected):
    paths = [p for i in range(40) for p in case(f"{PEOPLE[i % 6]}/2024-{10 + i} Fall")]
    wrong = [p for name in PEOPLE[:count] for p in case(f"{name}/Lang, {name[:3]}")]
    found = noticed(listed(*paths, *wrong), sources=[BY_CLIENT])
    assert [kind for kind, _, _ in found] == [Kind.LEVEL_TOO_LOW] * expected


@pytest.mark.parametrize(("clients", "expected"), [(3, 1), (2, 0)])
def test_three_clients_are_enough_to_know_their_level(clients, expected):
    paths = [p for i in range(12) for p in case(f"{PEOPLE[i % clients]}/2024-{10 + i} Fall")]
    found = noticed(listed(*paths, "2024-90 Kauf/X/a.pdf"), sources=[BY_CLIENT])
    assert [kind for kind, _, _ in found].count(Kind.LEVEL_TOO_HIGH) == expected


@pytest.mark.parametrize(("count", "expected"), [(8, 1), (7, 0)])
def test_spelling_is_usual_on_a_level_from_15_percent(count, expected):
    """8 of 49 folders, or 7 of 48."""
    paths = [p for i in range(40) for p in case(f"{PEOPLE[i % 6]}/2024-{10 + i} Fall")]
    paths += [p for i in range(count) for p in case(f"{PEOPLE[i % 6]}/Akte-{'A' * (i + 1)}")]
    found = noticed(listed(*paths, "Akte-Z/X/a.pdf"), sources=[BY_CLIENT])
    assert [kind for kind, _, _ in found].count(Kind.LEVEL_TOO_HIGH) == expected


# --- Collection folders given by name -----------------------------------------------------------


def with_rules(*patterns, depth=1, **fields):
    rules = [{"pattern": pattern, "depth": depth} for pattern in patterns]
    return source(collection_folder=rules, **{"number_pattern": "", **fields})


def beside_clients(rule, name="Archiv"):
    """What is said about a folder of old cases beside clients with a common structure."""
    old = [f"{name}/Sommer, {'A' * (i + 1)}/a.pdf" for i in range(12)]
    return noticed(listed(*people(), *old), sources=[rule], words=ARCHIVE)


ARCHIVE = Words(office=["archiv*", "büro*", "urlaub*", "zoo", "ek"], template=[])
OFFICE = (Kind.NO_CASE, "Archiv", Weight.SUSPICION)


@pytest.mark.parametrize(
    ("pattern", "name"),
    [
        ("^Archiv$", "Archiv"),
        (r"^(\d{4}|Archiv)$", "Archiv"),
        (r"^(?:Laufend|(?P<x>Archiv))(\s\d+)?$", "Archiv 2019"),
        (r"^Archiv\ alt\b", "Archiv alt"),
        ("^[Aa]rchive?$", "Archiv"),
        ("^archiv", "ARCHIV"),
        ("^Zoo$", "Zoo"),
        ("^Büro$", unicodedata.normalize("NFD", "Büro")),
        (unicodedata.normalize("NFD", "^Büro$"), "Büro"),
    ],
)
def test_collection_folder_given_by_name_is_no_office_folder(pattern, name):
    assert beside_clients(with_rules(pattern, without_number="as_case"), name) == []


@pytest.mark.parametrize(
    "patterns",
    [
        (".*",),
        ("^.",),
        (r"^[\w\s]+$",),
        (r"^(?P<archiv>\D+)$",),  # a name of a group names no folder
        ("^[A-K]",),
        ("^(?!Archiv alt$).*",),  # names only what it leaves out
        (".*", "^Archiv$"),  # the first rule that hits decides
    ],
)
def test_pattern_for_any_folder_names_none(patterns):
    rule = with_rules(*patterns, without_number="as_case")
    paths = [p for name in PEOPLE for i in "ab" for p in case(f"{name}/Fall {i}")]
    volume = listed(*paths, "Archiv/Alt/a.pdf")
    assert OFFICE in noticed(volume, sources=[rule], words=ARCHIVE)


def test_name_without_a_word_is_not_given_by_name():
    paths = [p for name in PEOPLE for i in "ab" for p in case(f"{name}/Fall {i}")]
    rule = with_rules(".*", without_number="as_case")
    found = noticed(listed(*paths, "EK/Alt/a.pdf"), sources=[rule], words=ARCHIVE)
    assert found == [(Kind.NO_CASE, "EK", Weight.SUSPICION)]


def test_rule_with_depth_0_makes_no_collection_folder():
    rule = with_rules("^Archiv$", depth=0, without_number="as_case")
    found = noticed(listed(*people(), "Archiv/a.pdf"), sources=[rule], words=ARCHIVE)
    assert found == [OFFICE]


def test_office_folder_beside_a_named_collection_folder():
    rule = with_rules("^Archiv$", without_number="as_case")
    old = [f"Archiv/Sommer, {'A' * (i + 1)}/a.pdf" for i in range(12)]
    found = noticed(listed(*people(), *old, "Urlaub/a.pdf"), sources=[rule], words=ARCHIVE)
    assert found == [(Kind.NO_CASE, "Urlaub", Weight.SUSPICION)]


@pytest.mark.parametrize("patterns", [("^(Laufend|Archiv)$",), ("^Laufend$", "^Archiv$")])
def test_only_current_and_archive(patterns):
    rule = with_rules(*patterns, without_number="as_case")
    paths = [path for name in PEOPLE for path in case(f"Laufend/{name}")]
    paths += [f"Archiv/Sommer, {'A' * (i + 1)}/a.pdf" for i in range(12)]
    assert noticed(listed(*paths), sources=[rule], words=ARCHIVE) == []


def test_clients_in_a_collection_folder_beside_numbered_cases():
    clients = ("Siemens", "Bosch", "Miele", "Krupp", "Linde", "Bayer")
    paths = [path for i in range(20) for path in case(f"{4700 + i} Halle {i}")]
    paths += [p for i, name in enumerate(clients) for p in case(f"Kunden/{name}/{4600 + i} Umbau")]
    assert noticed(listed(*paths), sources=[source(collection_folder=[CLIENTS])]) == []


# --- There twice --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Vogt, Uwe - Kopie", True),
        ("VOGT, UWE_copy (2)", True),
        ("Vogt, Uwe - Kopietz", False),
        ("Lang, Mia - Kopie", False),  # nothing it could be a copy of
        ("Kopie von Vogt, Uwe", False),
    ],
)
def test_copy_beside_the_case(name, expected):
    # the second one: names that begin with the word are not copies of one another
    volume = listed(*people(), *case(name), *case("Kopie von Hahn, Ida"))
    found = suspicious(volume, sources=[AS_CASE])
    assert [(f.kind, f.rel_path, f.weight, f.files, f.others) for f in found] == [
        (Kind.EXISTS_TWICE, name, Weight.SUSPICION, 3, (ROOT / "Vogt, Uwe",))
    ] * expected


def test_every_copy_is_named_with_the_case_beside_it():
    paths = [p for i in range(40) for p in case(f"{PEOPLE[i % 6]} {'A' * (i + 1)}/Steuer 2023")]
    clients = sorted({path.split("/")[0] for path in paths})
    copies = [p for client in clients for p in case(f"{client}/Steuer 2023 - Kopie")]
    found = suspicious(listed(*paths, *copies), sources=[BY_CLIENT])
    assert {f.kind for f in found} == {Kind.EXISTS_TWICE}
    first = [ROOT / client / "Steuer 2023" for client in clients[:3]]
    expected = {}
    for client in clients:
        beside = ROOT / client / "Steuer 2023"
        others = (beside, *[path for path in first if path != beside][:2])
        expected[f"{client}/Steuer 2023 - Kopie"] = others
    assert {f.rel_path: f.others for f in found} == expected


@pytest.mark.parametrize(("count", "expected"), [(1, 1), (4, 4), (5, 0)])
def test_same_name_in_two_volumes(count, expected):
    """In many cases it is a habit."""
    volumes = [listed(*people()), listed(*people(PEOPLE[:count]), root=ROOT.parent / "Alt")]
    found = noticed(*volumes, sources=[AS_CASE])
    assert [kind for kind, _, _ in found] == [Kind.EXISTS_TWICE] * expected


@pytest.mark.parametrize(("names", "expected"), [(100, 5), (99, 0)])
def test_same_name_in_a_twentieth_of_the_cases_is_no_habit(names, expected):
    paths = people([f"Meyer, {'A' * (i + 1)}" for i in range(names)])
    again = people([f"Meyer, {'A' * (i + 1)}" for i in range(5)])
    found = noticed(listed(*paths), listed(*again, root=ROOT.parent / "Alt"), sources=[AS_CASE])
    assert [kind for kind, _, _ in found] == [Kind.EXISTS_TWICE] * expected


def test_same_name_without_a_spelling_of_its_own():
    paths = [p for name in PEOPLE for p in case(f"{name}/Fall {name[:3]}")]
    volume = listed(*paths, *case("Meyer, Anna/Kauf"), *case("Vogt, Uwe/Kauf"))
    assert noticed(volume, sources=[BY_CLIENT]) == []


# --- Case as a free folder ----------------------------------------------------------------------

GENERAL = ROOT.parent / "Allgemein"


@pytest.mark.parametrize(
    ("name", "folders", "weight", "copy"),
    [
        ("4711 Halle 0", USUAL[:2], Weight.WRONG, True),
        ("4711 Halle 0", USUAL[:1], Weight.SUSPICION, True),
        ("4711 Halle 0", ("X",), Weight.SUSPICION, True),
        ("4712 Steg 9", USUAL[:2], Weight.WRONG, False),
        ("Turm", USUAL, Weight.SUSPICION, False),
        ("Turm", USUAL[:2], None, False),
        ("9999 Schraube 1", ("X",), None, False),  # not a number of the company
    ],
)
def test_case_as_free_folder(name, folders, weight, copy):
    paths = case(f"Ablage/{name}", folders=folders)
    volumes = [listed(*cases()), listed(*paths, kind="Allgemein", root=GENERAL)]
    found = suspicious(*volumes, sources=[OPEN, CASES])
    if weight is None:
        assert found == []
        return
    finding = only(found)
    assert (finding.kind, finding.weight) == (Kind.CASE_AS_FREE_FOLDER, weight)
    assert (finding.volume, finding.rel_path) == (GENERAL, f"Ablage/{name}")
    assert finding.others == ((ROOT / name,) if copy else ())


def test_only_a_few_of_many_cases_with_the_same_name_are_named():
    paths = [p for i in range(40) for p in case(f"Meyer, {'A' * (i + 1)}/Steuer 2023")]
    old = listed(*paths, kind="Allgemein", root=GENERAL)
    found = suspicious(listed(*paths), old, sources=[BY_CLIENT, OPEN])
    assert [f.kind for f in found] == [Kind.CASE_AS_FREE_FOLDER] * 40
    first = tuple(ROOT / f"Meyer, {'A' * i}" / "Steuer 2023" for i in (1, 2, 3))
    assert {f.others for f in found} == {first}


def test_name_alone_says_little_without_numbers():
    volumes = [listed(*people()), listed("Vogt, Uwe/a.pdf", kind="Allgemein", root=GENERAL)]
    assert noticed(*volumes, sources=[AS_CASE, OPEN]) == []


def test_free_folder_that_is_read_as_a_case_too():
    """`account` already names it as read twice."""
    outer = listed(*cases(prefix="Projekte/"), kind="Allgemein", root=ROOT.parent)
    assert noticed(listed(*cases()), outer, sources=[CASES, OPEN]) == []


def test_excluded_free_folder_is_not_suspicious():
    outer = listed(kind="Allgemein", root=GENERAL, excluded=["Ablage/4711 Halle 0"])
    assert noticed(listed(*cases()), outer, sources=[CASES, OPEN]) == []


# --- Collection folder as a free folder ---------------------------------------------------------

REST_FREE = source(without_number="general")


def archive(count, *, folders=(), name="Archiv"):
    ends = [f"{folder}/a.pdf" for folder in folders] or ["a.pdf"]
    return [f"{name}/{4000 + i} Alt {i}/{end}" for i in range(count) for end in ends]


@pytest.mark.parametrize("folders", [(), USUAL[:2], USUAL])
def test_collection_folder_as_free_folder(folders):
    volume = listed(*cases(), *archive(3, folders=folders))
    finding = only(suspicious(volume, sources=[REST_FREE, OPEN]))
    assert (finding.kind, finding.weight) == (Kind.UNKNOWN_COLLECTION_FOLDER, Weight.SUSPICION)
    assert (finding.rel_path, finding.files) == ("Archiv", 3 * max(1, len(folders)))


def test_collection_folder_as_free_folder_takes_the_heaviest_weight():
    paths = [*archive(2), *case("Archiv/4712 Steg 9", folders=USUAL[:2])]
    assert noticed(listed(*cases(), *paths), sources=[REST_FREE, OPEN]) == [
        (Kind.UNKNOWN_COLLECTION_FOLDER, "Archiv", Weight.WRONG)
    ]


@pytest.mark.parametrize(
    ("count", "others", "expected"),
    [(2, ("X", "Y"), True), (2, ("X", "Y", "Z"), False), (1, (), False)],
)
def test_free_folder_with_some_cases(count, others, expected):
    volume = listed(*cases(), *archive(count), *(f"Archiv/{name}/a.pdf" for name in others))
    found = noticed(volume, sources=[REST_FREE, OPEN])
    assert (found == [(Kind.UNKNOWN_COLLECTION_FOLDER, "Archiv", Weight.SUSPICION)]) == expected


def test_collection_folder_as_free_folder_keeps_what_its_entry_would_not_solve():
    """The name rule does not take this one: entered, the collection folder leaves it out."""
    volume = listed(*cases(), *archive(3), *case("Archiv/Turm"))
    assert noticed(volume, sources=[REST_FREE, OPEN]) == [
        (Kind.UNKNOWN_COLLECTION_FOLDER, "Archiv", Weight.SUSPICION),
        (Kind.CASE_AS_FREE_FOLDER, "Archiv/Turm", Weight.SUSPICION),
    ]


def test_case_with_numbered_subfolders_is_no_collection_folder():
    """It lost its number; its subfolders only look numbered like cases."""
    rule = source(number_pattern=r"^(?P<number>\d+)\s+", without_number="general")
    volume = listed(*cases(), *case("Turm"))
    assert noticed(volume, sources=[rule, OPEN]) == [
        (Kind.CASE_AS_FREE_FOLDER, "Turm", Weight.SUSPICION)
    ]


def test_free_folder_whose_cases_another_volume_reads():
    """Given as a volume of its own: `account` names it as read twice."""
    inside = [path.removeprefix("Archiv/") for path in archive(3)]
    inner = listed(*inside, root=ROOT / "Archiv")
    volume = listed(*cases(), *archive(3))
    assert noticed(volume, inner, sources=[REST_FREE, OPEN]) == []


def test_free_folder_that_another_type_reads_as_a_case():
    other = source("Kunde", number_pattern="", without_number="as_case")
    paths = [*cases(), *archive(3)]
    found = noticed(listed(*paths), listed(*paths, kind="Kunde"), sources=[REST_FREE, other, OPEN])
    assert Kind.UNKNOWN_COLLECTION_FOLDER not in [kind for kind, _, _ in found]


def test_excluded_cases_make_no_collection_folder():
    volume = listed(*cases(), "Archiv/a.pdf", excluded=["Archiv/4000 Alt 0", "Archiv/4001 Alt 1"])
    assert noticed(volume, sources=[REST_FREE, OPEN]) == []


def test_open_volume_has_no_collection_folders():
    volumes = [listed(*cases()), listed(*archive(3), kind="Allgemein", root=GENERAL)]
    assert noticed(*volumes, sources=[REST_FREE, OPEN]) == []


# --- One per folder, order ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("folders", "weight"), [(USUAL, Weight.WRONG), (USUAL[:2], Weight.SUSPICION)]
)
def test_only_the_heaviest_per_folder(folders, weight):
    """A collection folder, an office folder and a copy at once."""
    copy = case("Urlaub, Eva - Kopie/Turm", folders=folders)
    volume = listed(*people(), *case("Urlaub, Eva"), *copy)
    assert noticed(volume, sources=[AS_CASE], words=WORDS) == [
        (Kind.COLLECTION_FOLDER_AS_CASE, "Urlaub, Eva - Kopie", weight)
    ]


def test_subfolders_as_cases_count_before_loose_files():
    rule = source(number_pattern="", without_number="as_case", collection_folder=[CLIENTS])
    paths = [path for i in range(6) for path in case(f"Kunden/Kunde {i}/Fall {i}")]
    volume = listed(*paths, *case("Kunden/Kunde X"), "Kunden/Kunde X/a.pdf", "Kunden/Kunde 1/a.pdf")
    _, findings = structure_pattern.account([volume], [rule])
    findings += suspicious(volume, sources=[rule])
    kept = structure_pattern.one_per_folder(findings)
    assert [(f.kind, f.rel_path) for f in kept] == [
        (Kind.LOOSE_FILES, "Kunden/Kunde 1"),
        (Kind.SUBFOLDER_AS_CASE, "Kunden/Kunde X"),
    ]


@pytest.mark.parametrize("weight", [Weight.WRONG, Weight.SUSPICION])
@pytest.mark.parametrize("other", list(Kind))
def test_only_subfolders_as_cases_count_before_something_heavier(other, weight):
    def found(kind, weight):
        return Finding(
            part=Part.SUSPICIOUS, kind=kind, rel_path="A", volume=ROOT, weight=weight, files=1
        )

    loose, lighter = found(Kind.LOOSE_FILES, Weight.MISSING), found(other, weight)
    expected = lighter if other is Kind.SUBFOLDER_AS_CASE else loose
    assert structure_pattern.one_per_folder([loose, lighter]) == [expected]
    subfolders, heavier = found(Kind.SUBFOLDER_AS_CASE, weight), found(other, Weight.MISSING)
    expected = subfolders if other is Kind.LOOSE_FILES else heavier
    assert structure_pattern.one_per_folder([subfolders, heavier]) == [expected]


def test_order_of_the_listing_changes_nothing():
    paths = [*people(), *case("Pohl, Tim/Kolb, Eva"), "Drucker/a.pdf", "Drucker/Lohn/a.pdf"]
    outer = [f"Projekte/{path}" for path in [*paths, *case("Vogt, Uwe - Kopie")]]
    volumes = [
        listed(*paths),
        listed(*people(PEOPLE[:2]), root=ROOT.parent / "Alt"),
        listed(*case("Meyer, Anna"), kind="Allgemein", root=GENERAL),
        listed(*outer, kind="Weitere", root=ROOT.parent),
    ]
    further = {**BY_CLIENT, "type": "Weitere"}
    sources = [AS_CASE, OPEN, further]
    expected = suspicious(*volumes, sources=sources, words=WORDS)
    assert len(expected) >= 6
    shuffled = random.Random(1)
    for _ in range(10):
        shuffled.shuffle(volumes)
        shuffled.shuffle(sources)
        assert suspicious(*volumes, sources=sources, words=WORDS) == expected


def test_volume_in_another_of_the_same_type_in_any_order():
    rule = source(collection_folder=[{"pattern": "^Projekte$", "depth": 1}])
    paths = [*cases(), *case("4711 Halle 0/Ablage/Turm")]
    outer = listed(*(f"Projekte/{path}" for path in paths), root=ROOT.parent)
    volumes = [listed(*paths), outer]
    found = only(suspicious(*volumes, sources=[rule]))
    assert (found.volume, found.rel_path) == (ROOT, "4711 Halle 0/Ablage/Turm")
    assert suspicious(*volumes[::-1], sources=[rule]) == [found]


@pytest.mark.parametrize("inner_readable", [True, False])
def test_case_readable_in_only_one_of_two_volumes(inner_readable):
    rule = source(collection_folder=[{"pattern": "^Projekte$", "depth": 1}])
    denied = "4711 Halle 0"
    rest = [path for path in cases() if not path.startswith(denied)]
    whole = [*cases(), *case("4711 Halle 0/Ablage/Turm")]
    if inner_readable:
        inner = listed(*whole)
        paths, unreadable = rest, [f"Projekte/{denied}"]
    else:
        inner = listed(*rest, unreadable=[denied])
        paths, unreadable = whole, []
    outer = listed(*(f"Projekte/{p}" for p in paths), root=ROOT.parent, unreadable=unreadable)
    found = only(suspicious(inner, outer, sources=[rule]))
    assert found.volume / found.rel_path == ROOT / "4711 Halle 0/Ablage/Turm"
    assert suspicious(outer, inner, sources=[rule]) == [found]
