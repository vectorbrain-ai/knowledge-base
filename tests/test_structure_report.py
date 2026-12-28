"""Tests for `render.structure_report`: the short report for the screen and the full one for the
JSON. Which folders are noticed, `test_structure_pattern` checks."""

import json
from pathlib import Path, PurePath

import pytest

from vbkb.config import locations, registry
from vbkb.render import structure_report, wording
from vbkb.rules import structure_pattern
from vbkb.rules.structure_pattern import Finding, Kind, Part, Weight

ROOT = Path("/srv/data/Projekte")
NOTE = "Nur Meldungen. Verdacht kann falsch sein, vor jedem Verschieben mit der Firma klären."
NOT_CHECKABLE = "Nicht prüfbar: Mindestens ein Ordner war nicht lesbar."
OPEN = "Noch offen: Etwas würde fehlen oder falsch gelesen."
EXPLAINED = "Alles erklärt. Bitte bestätigen Sie die Übersicht ‚So legen Sie ab‘."
LIMIT = "Nicht erkennbar: ein einzelner Unterordner oder eine Datei im falschen Vorgang."
NO_STRUCTURE = "Kein gemeinsamer Aufbau: Verschobene Ordner erkennt der Test hier schlechter."
FILING = "So legen Sie ab (stimmt das?)"
SUSPICIOUS = frozenset(list(Kind)[list(Kind).index(Kind.IN_ITSELF) :])


def source(kind="Projekt", **fields):
    values = {name: entry.default for name, entry in registry.PARTS["source"].items()}
    return {**values, "type": kind, "number_pattern": r"^(?P<number>\d{4})", **fields}


def account(**values):
    names = (
        *("case_files", "cases", "free_files", "free_folders", "outside_folders"),
        *("outside_files", "loose_files", "unknown_folders", "unknown_files", "not_read_yet"),
    )
    return structure_pattern.Account(**{**dict.fromkeys(names, 0), **values})


def pattern(*names, cases=120, share=0.9, spellings=(("4711 Halle", 120),)):
    return structure_pattern.Pattern(
        cases=cases,
        usual=structure_pattern.Usual(names=names, share=share),
        spellings=tuple(
            structure_pattern.Spelling(form=name, cases=count, example=name)
            for name, count in spellings
        ),
        places=frozenset(),
        own_forms=frozenset(),
        names=frozenset(),
        numbers=None,
    )


def finding(kind, rel_path, *, weight=Weight.SUSPICION, files=1, part=None, others=(), root=ROOT):
    return Finding(
        part=part or (Part.SUSPICIOUS if kind in SUSPICIOUS else Part.ACCOUNT),
        kind=kind,
        rel_path=rel_path,
        volume=root,
        weight=weight,
        files=files,
        others=tuple(others),
    )


def missing(rel_path, files=1, kind=Kind.UNKNOWN_FOLDER):
    return finding(kind, rel_path, weight=Weight.MISSING, files=files)


def listed(folders=None, kind="Projekt"):
    """`folders`: path to the names of the files directly in it."""
    entries = [
        structure_pattern.TreeFolder(members=tuple(p.split("/")) if p else (), files=tuple(names))
        for p, names in (folders or {}).items()
    ]
    return structure_pattern.Listed(
        volume=locations.Volume(type=kind, path=ROOT, name=""),
        tree=structure_pattern.Tree(entries),
    )


def checked(*findings, **values):
    default = {
        "account": account(case_files=10, cases=2),
        "findings": findings,
        "patterns": {"Projekt": pattern("angebot", "planung")},
        "sources": [source()],
        "volumes": [listed()],
    }
    return structure_report.Checked(**{**default, **values})


def short(*findings, **values):
    return structure_report.short(checked(*findings, **values))


def full(*findings, **values):
    return structure_report.full(checked(*findings, **values))


def section(report, title):
    """The lines of a block below its title."""
    block = next(b for b in report.split("\n\n") if b.split("\n")[0] == title)
    return block.split("\n")[1:]


def places(lines):
    """The first line of each entry."""
    return [line.strip() for line in lines if not line.startswith("   ")]


# --- Order and verdict --------------------------------------------------------------------------


def test_order_of_the_sections():
    report = short(
        finding(Kind.LOOKS_DIFFERENT, "a"),
        finding(Kind.CASE_IN_CASE, "b/c", weight=Weight.WRONG),
        missing("d"),
    )
    assert [block.split("\n")[0] for block in report.split("\n\n")] == [
        NOTE,
        OPEN,
        "Bestandsrechnung: 10 Dateien, nur Namen gelesen, nichts geändert",
        FILING,
        "Würde fehlen",
        "Würde falsch eingelesen",
        "Bitte ansehen",
        LIMIT,
    ]


def test_empty_sections_are_missing():
    report = short()
    assert "Würde" not in report
    assert "Bitte ansehen" not in report
    assert "\n\n\n" not in report


@pytest.mark.parametrize(
    ("weights", "unreadable", "expected"),
    [
        ((), False, EXPLAINED),
        ((Weight.SUSPICION, Weight.HINT), False, EXPLAINED),
        ((Weight.MISSING,), False, OPEN),
        ((Weight.WRONG, Weight.SUSPICION), False, OPEN),
        ((Weight.MISSING,), True, NOT_CHECKABLE),
        ((), True, NOT_CHECKABLE),
    ],
)
def test_verdict(weights, unreadable, expected):
    found = [finding(Kind.UNKNOWN_FOLDER, f"x{w}", weight=w) for w in weights]
    values = {"unreadable": [(ROOT / "zu", "Zugriff verweigert")] if unreadable else []}
    report = short(*found, **values)
    assert report.split("\n\n")[1].split("\n")[0] == expected
    assert full(*found, **values)["verdict_text"] == expected
    assert "%" not in report


def test_not_checked_folders_stand_below_the_verdict_and_the_rest_is_reported():
    link = "Verknüpfung, nicht geprüft"
    unreadable = [(ROOT / "zu", "Zugriff verweigert"), (ROOT / "link", link)]
    report = short(missing("x"), unreadable=unreadable)
    assert section(report, NOT_CHECKABLE) == [
        f"  {ROOT / 'zu'}: Zugriff verweigert",
        f"  {ROOT / 'link'}: {link}",
    ]
    assert places(section(report, "Würde fehlen")) == [f"{ROOT / 'x'}  (1 Datei)"]


def test_many_not_checked_folders_are_cut():
    lines = section(short(unreadable=[(ROOT / str(i), "zu") for i in range(20)]), NOT_CHECKABLE)
    assert len(lines) == 16
    assert lines[-1] == "  und 5 weitere, siehe vollständiger Bericht"


# --- Account and filing -------------------------------------------------------------------------


def test_account():
    values = account(
        case_files=1234567,
        cases=1200,
        free_files=20,
        free_folders=3,
        outside_files=4,
        outside_folders=2,
        loose_files=5,
        unknown_files=6,
        unknown_folders=1,
    )
    title = "Bestandsrechnung: 1.234.602 Dateien, nur Namen gelesen, nichts geändert"
    assert section(short(account=values), title) == [
        "   1.234.567  in Akten (1.200 Vorgänge)",
        "          20  nur durchsuchbar, in freien Ordnern (3)",
        "           4  nicht eingelesen, weil so eingestellt",
        "          11  würden fehlen",
        "  Ausgenommen oder nur auf Anfrage: 2 Ordner. Dateien in ausgenommenen Ordnern sind nicht "
        "mitgezählt.",
    ]


def test_empty_company():
    nothing = pattern(cases=0, share=0.0, spellings=())
    report = short(account=account(), patterns={"Projekt": nothing})
    assert "Bestandsrechnung: 0 Dateien" in report
    assert section(report, FILING) == ["  Projekt: 0 Vorgänge, erkannt an der Nummer"]


def test_filing_with_the_three_most_frequent_names_and_six_subfolders():
    spellings = (("4711 Halle", 1000), ("4711_Halle", 5), ("P-4711", 2), ("x", 1))
    names = ("angebot", "garantie YEAR", "plan #", "d", "e", "f", "g")
    report = short(patterns={"Projekt": pattern(*names, cases=1008, spellings=spellings)})
    assert section(report, FILING) == [
        "  Projekt: 1.008 Vorgänge, erkannt an der Nummer",
        "    heißen wie „4711 Halle“ (1.000), „4711_Halle“ (5), „P-4711“ (2)",
        "    darin meist angebot, garantie [Jahr], plan [Zahl], d, e, f",
    ]


def test_filing_without_common_structure():
    report = short(patterns={"Projekt": pattern("angebot", share=0.59)})
    assert section(report, FILING)[-1].strip() == NO_STRUCTURE
    assert "darin meist" not in report


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"number_pattern": "", "without_number": "as_case"}, "ohne Nummern"),
        ({"without_number": "as_case"}, "mit oder ohne Nummer"),
        ({"without_number": "general"}, "erkannt an der Nummer"),
    ],
)
def test_how_cases_are_recognized(fields, expected):
    assert f"  Projekt: 120 Vorgänge, {expected}\n" in short(sources=[source(**fields)])


def test_only_free_folders_have_no_overview_to_confirm():
    values = {"sources": [source("Ablage", only_text=True)], "patterns": {}}
    report = short(**values)
    assert "So legen Sie ab" not in report
    assert report.split("\n\n")[1] == "Alles erklärt."
    assert full(**values)["sources"][0].keys() == {"setting", "volumes"}


# --- Bundles ------------------------------------------------------------------------------------


def test_two_alike_in_one_folder_stay_two_entries():
    lines = section(short(missing("A/x", 2), missing("A/y")), "Würde fehlen")
    assert places(lines) == [f"{ROOT / 'A/x'}  (2 Dateien)", f"{ROOT / 'A/y'}  (1 Datei)"]


def test_three_alike_in_one_folder_are_one_entry():
    found = [missing(f"A/{n}", files) for n, files in (("w", 1), ("x", 9), ("y", 5), ("z", 3))]
    assert section(short(*found), "Würde fehlen") == [
        f"  {ROOT / 'A'}  (18 Dateien)",
        "      4 Ordner: x, y, z …",
        "      Keine Regel passt, und es sieht nicht nach einem Vorgang aus.",
        "      → Prüfen Sie zuerst, ob das Muster (number_pattern) und die Sammelordner in der "
        "Einstellung zu Ihrer Ablage passen. Passen sie, nehmen Sie den Ordner aus oder lesen Sie "
        "ihn als freien Ordner ein. Fehlt einem Vorgang nur die Nummer, ergänzen Sie sie.",
    ]
    assert places(section(short(*found[:3]), "Würde fehlen")) == [f"{ROOT / 'A'}  (15 Dateien)"]


def test_a_bundle_has_its_heaviest_weight():
    found = [finding(Kind.UNKNOWN_FOLDER, f"A/{i}", weight=Weight.HINT, files=0) for i in range(2)]
    report = short(missing("A/x", 7), *found)
    assert places(section(report, "Würde fehlen")) == [f"{ROOT / 'A'}  (7 Dateien)"]
    assert "Bitte ansehen" not in report


@pytest.mark.parametrize(("count", "bundled"), [(9, False), (10, True), (800, True)])
def test_a_habit_in_many_places_is_one_entry(count, bundled):
    found = [missing(f"M{i:03}/lose", kind=Kind.LOOSE_FILES) for i in range(count)]
    lines = section(short(*found), "Würde fehlen")
    if not bundled:
        assert len(places(lines)) == count
        return
    assert lines[0] == f"  an vielen Stellen  ({count} Dateien)"
    examples = ", ".join(str(ROOT / f"M00{i}" / "lose") for i in range(3))
    assert lines[1] == f"      {count} Ordner: {examples} …"
    assert len(lines) == 4


def test_bundles_in_many_places_count_every_folder():
    found = [missing(f"M{i}/{j}", 2) for i in range(10) for j in range(3)]
    lines = section(short(*found), "Würde fehlen")
    assert lines[0] == "  an vielen Stellen  (60 Dateien)"
    assert lines[1].startswith("      30 Ordner: ")


def test_at_most_fifteen_entries_per_section():
    kinds = (Kind.UNKNOWN_FOLDER, Kind.CASE_WITHOUT_NUMBER)
    found = [missing(f"{k}{i}/x", 100 - i, kind=k) for k in kinds for i in range(9)]
    lines = section(short(*found), "Würde fehlen")
    assert len(places(lines)) == 16
    assert lines[-1] == "  und 3 weitere, siehe vollständiger Bericht"
    assert len(full(*found)["findings"]) == 18


def test_most_files_come_first_whatever_was_found():
    found = [
        finding(Kind.IN_ITSELF, "4711 Halle/4711 Halle", others=[ROOT / "4711 Halle"]),
        finding(Kind.LOOKS_DIFFERENT, "groß", files=900),
        finding(Kind.CASE_IN_CASE, "4712 Dach/4713 Tor", files=5, others=[ROOT / "4712 Dach"]),
    ]
    assert places(section(short(*found), "Bitte ansehen")) == [
        f"{ROOT / 'groß'}  (900 Dateien)",
        f"{ROOT / '4712 Dach/4713 Tor'}  (5 Dateien)",
        f"{ROOT / '4711 Halle/4711 Halle'}  (1 Datei)",
    ]


# --- Entries ------------------------------------------------------------------------------------


def test_a_folder_found_by_both_parts_stands_there_once():
    found = [finding(Kind.LEVEL_TOO_LOW, "A/x"), missing("A/x")]
    assert "Bitte ansehen" not in short(*found)
    assert [entry["kind"] for entry in full(*found)["findings"]] == ["unknown_folder"]


@pytest.mark.parametrize(
    ("weight", "title"),
    [(Weight.WRONG, "Würde falsch eingelesen"), (Weight.SUSPICION, "Bitte ansehen")],
)
def test_client_with_loose_files_and_subfolders_as_cases(weight, title):
    client = "Kunden/Meyer"
    others = [ROOT / client / "Verträge", ROOT / client / "Rechnungen"]
    found = [
        missing(client, 2, kind=Kind.LOOSE_FILES),
        finding(Kind.SUBFOLDER_AS_CASE, client, weight=weight, files=7, others=others),
    ]
    report = short(*found)
    assert "Würde fehlen" not in report
    assert places(section(report, title)) == [f"{ROOT / client}  (7 Dateien)"]
    assert "      darin: Verträge, Rechnungen" in section(report, title)
    assert report.split("\n\n")[1] == OPEN  # the loose files would still be missing
    values = full(*found)
    (entry,) = values["findings"]
    assert (entry["kind"], entry["weight"]) == ("subfolder_as_case", weight.value)
    assert values["verdict"] == "open"


def test_neighbours_are_named_but_not_counted():
    found = finding(Kind.NOT_GIVEN, "Alt", weight=Weight.HINT, files=0, root=ROOT.parent)
    assert section(short(found), "Bitte ansehen")[0] == f"  {ROOT.parent / 'Alt'}"
    assert full(found)["findings"][0]["files"] is None


def test_subfolder_beside_has_two_sentences():
    lost = missing("Planung", kind=Kind.SUBFOLDER_BESIDE)
    read = finding(Kind.SUBFOLDER_BESIDE, "Angebot", part=Part.SUSPICIOUS)
    sentences = [entry["sentence"] for entry in full(lost, read)["findings"]]
    assert "als eigener Vorgang" not in sentences[0]
    assert "als eigener Vorgang" in sentences[1]


def test_copy_of_a_case_in_a_free_folder_has_its_own_sentence():
    alone = finding(Kind.CASE_AS_FREE_FOLDER, "a")
    copy = finding(Kind.CASE_AS_FREE_FOLDER, "b", others=[ROOT / "c"])
    sentences = [entry["sentence"] for entry in full(alone, copy)["findings"]]
    assert "Kopie" not in sentences[0]
    assert "Kopie" in sentences[1]


COLLECTION_KINDS = (Kind.UNKNOWN_COLLECTION_FOLDER, Kind.COLLECTION_FOLDER_AS_CASE)


@pytest.mark.parametrize("kind", COLLECTION_KINDS)
@pytest.mark.parametrize(
    ("language", "enter", "move"),
    [
        ("de", "als sammelordner ein", "schieben"),
        ("en", "enter it as a collection folder", "move"),
        ("en_gb", "enter it as a collection folder", "move"),
        ("es", "regístrala como carpeta colectiva", "saca"),
    ],
)
def test_further_down_the_setting_is_checked_before_anything_is_moved(kind, language, enter, move):
    wording.use(language)
    top, deeper = full(finding(kind, "Alt", files=2), finding(kind, "2023/Alt"))["findings"]
    assert enter in top["suggestion"].lower()
    assert enter not in deeper["suggestion"].lower()
    setting, moving = deeper["suggestion"].lower().split(". ")
    assert "(depth)" in setting
    assert move not in setting
    assert move in moving


@pytest.mark.parametrize(
    ("language", "usual", "not_cases"),
    [
        ("de", "die üblichen Unterordner", "keine eigenen Vorgänge"),
        ("en", "the usual subfolders", "no separate cases"),
        ("en_gb", "the usual subfolders", "no separate cases"),
        ("es", "las subcarpetas habituales", "ningún caso propio"),
    ],
)
def test_cases_beside_a_subfolder_are_not_moved_into_the_new_folder(language, usual, not_cases):
    wording.use(language)
    client = finding(Kind.SUBFOLDER_AS_CASE, "Adam", others=[ROOT / "Adam/02 Vertrag"])
    (entry,) = full(client)["findings"]
    assert usual in entry["suggestion"]
    assert not_cases in entry["suggestion"]


@pytest.mark.parametrize(
    ("language", "place"),
    [
        ("de", "beim zuständigen Sammelordner in der Einstellung"),
        ("en", "of the matching collection folder in the setting"),
        ("en_gb", "of the matching collection folder in the setting"),
        ("es", "de la carpeta colectiva correspondiente en la configuración"),
    ],
)
def test_a_client_folder_as_case_points_to_the_config_not_to_a_folder_above(language, place):
    wording.use(language)
    client = finding(Kind.SUBFOLDER_AS_CASE, "Adam", others=[ROOT / "Adam/02 Vertrag"])
    (entry,) = full(client)["findings"]
    assert place in entry["suggestion"]


@pytest.mark.parametrize(
    ("language", "correct"),
    [("de", "berichtigen"), ("en", "correct"), ("en_gb", "correct"), ("es", "corrige")],
)
def test_the_number_pattern_is_checked_before_a_number_is_corrected(language, correct):
    wording.use(language)
    (entry,) = full(missing("471 Halle", kind=Kind.CASE_WITHOUT_NUMBER))["findings"]
    setting, correcting = entry["suggestion"].lower().split(". ")
    assert "(number_pattern)" in setting
    assert correct not in setting
    assert correct in correcting


@pytest.mark.parametrize(
    ("language", "shared", "meant"),
    [
        ("de", "nehmen Sie den Ordner aus, wenn er für alle", "wenn es Absicht ist"),
        ("en", "exclude the folder if everyone shares it", "if it is meant to be so"),
        ("en_gb", "exclude the folder if everyone shares it", "if it is meant to be so"),
        ("es", "excluye la carpeta si es común para todos", "si es intencionado"),
    ],
)
def test_a_folder_that_lies_there_on_purpose_need_not_be_moved(language, shared, meant):
    wording.use(language)
    lost = missing("Rechnungen", kind=Kind.SUBFOLDER_BESIDE)
    read = finding(Kind.SUBFOLDER_BESIDE, "Angebot", part=Part.SUSPICIOUS)
    free = finding(Kind.CASE_AS_FREE_FOLDER, "Archiv/4711 Halle")
    texts = {entry["path"]: entry["suggestion"] for entry in full(lost, read, free)["findings"]}
    assert shared in texts[str(ROOT / "Rechnungen")]
    assert shared in texts[str(ROOT / "Angebot")]
    assert meant in texts[str(ROOT / "Archiv/4711 Halle")]


@pytest.mark.parametrize("kind", COLLECTION_KINDS)
def test_collection_folders_of_both_depths_are_bundled_apart(kind):
    found = [finding(kind, f"A{i:02}") for i in range(3)]
    found += [finding(kind, f"{2000 + i}/Alt") for i in range(10)]
    lines = section(short(*found), "Bitte ansehen")
    assert places(lines) == ["an vielen Stellen  (10 Dateien)", f"{ROOT}  (3 Dateien)"]
    deeper, top = (line for line in lines if "→" in line)
    way_out = {
        Kind.UNKNOWN_COLLECTION_FOLDER: (
            "oder nehmen Sie den Ordner aus, wenn sie nicht eingelesen werden sollen."
        ),
        Kind.COLLECTION_FOLDER_AS_CASE: (
            "oder lassen Sie es so, wenn alles darin zu einem einzigen Vorgang gehört."
        ),
    }[kind]
    assert deeper == (
        "      → Prüfen Sie zuerst die Zahl der Ebenen (depth) beim Sammelordner darüber. "
        f"Stimmt sie, schieben Sie die Vorgänge aus dem Ordner heraus neben ihn, {way_out}"
    )
    assert "als Sammelordner ein" in top


def test_other_places_only_where_the_path_does_not_tell_them():
    twice = finding(Kind.EXISTS_TWICE, "4711 Halle", others=[ROOT / "Alt/4711 Halle"])
    level = finding(Kind.SUBFOLDER_AS_CASE, "Meyer", others=[ROOT / "Meyer/Plan"])
    inside = finding(Kind.CASE_IN_CASE, "4712 Dach/4713 Tor", others=[ROOT / "4712 Dach"])
    same = finding(Kind.READ_TWICE, "4714 Hof", others=[ROOT / "4714 Hof"])
    lines = section(short(twice, level, inside, same), "Bitte ansehen")
    assert f"      unter anderem: {ROOT / 'Alt/4711 Halle'}" in lines
    assert "      darin: Plan" in lines
    assert sum(line.strip().startswith(("unter anderem:", "darin:")) for line in lines) == 2


def test_copy_in_a_case_names_the_original():
    others = [ROOT / "4712 Dach", ROOT / "4711 Halle"]
    copy = finding(Kind.COPY_IN_CASE, "4712 Dach/4711 Halle", others=others)
    lines = section(short(copy), "Bitte ansehen")
    assert f"      unter anderem: {ROOT / '4711 Halle'}" in lines
    (entry,) = full(copy)["findings"]
    assert entry["lies_in"] == [str(ROOT / "4712 Dach")]
    assert entry["some_others"] == [str(ROOT / "4711 Halle")]


def test_full_report_keeps_the_surrounding_case_apart_from_other_places():
    copy = finding(Kind.COPY_IN_CASE, "4712 Dach/4711 Halle", others=[ROOT / "4712 Dach"])
    twice = finding(Kind.EXISTS_TWICE, "4711 Halle", others=[ROOT / "Alt/4711 Halle"])
    same = finding(Kind.READ_TWICE, "4714 Hof", others=[ROOT / "4714 Hof"])
    entries = {entry["kind"]: entry for entry in full(copy, twice, same)["findings"]}
    assert {kind: (entry["lies_in"], entry["some_others"]) for kind, entry in entries.items()} == {
        "copy_in_case": ([str(ROOT / "4712 Dach")], []),
        "exists_twice": ([], [str(ROOT / "Alt/4711 Halle")]),
        "read_twice": ([], [str(ROOT / "4714 Hof")]),
    }


@pytest.mark.parametrize(
    "name", ["a\nb", "a\r\nb", "a\x1b[2Jb", "a\u2028b", "a\u202eb", "a\udc80b", "a\x85b"]
)
def test_control_characters_do_not_break_the_reports(name):
    def values(text):
        return {
            "unreadable": [(ROOT / text, f"zu: {text}")],
            "patterns": {"Projekt": pattern("angebot", spellings=((text, 3),))},
        }

    clean = short(missing("ab"), **values("ab"))
    report = short(missing(name), **values(name))
    assert len(report.splitlines()) == len(clean.splitlines())
    assert all(char.isprintable() for char in report.replace("\n", ""))
    assert "a?" in report
    raw = json.dumps(full(missing(name), **values(name)))
    assert json.loads(raw)["findings"][0]["path"] == str(ROOT / name)


def test_braces_in_names_are_only_text():
    assert "{x}" in short(missing("{x}"))


def test_volume_itself():
    found = missing("", 3, kind=Kind.LOOSE_FILES)
    assert places(section(short(found), "Würde fehlen")) == [f"{ROOT}  (3 Dateien)"]


# --- Full report --------------------------------------------------------------------------------


def test_full_report_names_every_finding_on_its_own():
    report = full(*(missing(f"A/{i}", 2) for i in range(20)))
    assert [entry["number"] for entry in report["findings"]] == list(range(1, 21))
    paths = {entry["path"] for entry in report["findings"]}
    assert paths == {str(ROOT / "A" / str(i)) for i in range(20)}
    first = report["findings"][0]
    assert (first["weight"], first["part"], first["files"]) == ("missing", "account", 2)
    assert first["sentence"] and first["suggestion"]
    assert first["some_others"] == []  # never promised to be complete
    assert "file_names" not in first
    assert (report["note"], report["verdict"], report["limit"]) == (NOTE, "open", LIMIT)
    assert next(iter(report)) == "note"


def test_file_names_only_for_loose_files():
    volumes = [
        listed({"B": ["z.pdf"]}, kind="Anders"),  # the same root, but folder A is excluded
        listed({"": ["r.pdf"], "A": ["b.pdf", "a.pdf"], "A/x": ["geheim.pdf"]}),
    ]
    found = [missing("A", 2, kind=Kind.LOOSE_FILES), missing("A/x", 1)]
    report = full(*found, volumes=volumes)
    assert report["findings"][0]["file_names"] == ["a.pdf", "b.pdf"]
    assert "geheim.pdf" not in json.dumps(report)


def test_full_report_has_settings_usual_subfolders_and_what_was_not_checked():
    setting = source(exclude=["Alt"])
    report = full(
        sources=[setting],
        patterns={"Projekt": pattern("angebot", "garantie YEAR")},
        unreadable=[(PurePath("/srv/zu"), "Zugriff verweigert")],
    )
    entry = report["sources"][0]
    assert entry["setting"] == setting
    assert entry["volumes"] == [str(ROOT)]
    assert (entry["cases"], entry["common_structure"]) == (120, True)
    assert entry["usual_subfolders"] == ["angebot", "garantie [Jahr]"]
    assert entry["spellings"] == [{"example": "4711 Halle", "cases": 120}]
    zu = {"path": str(PurePath("/srv/zu")), "reason": "Zugriff verweigert"}
    assert report["not_checked"] == [zu]
    assert report["account"]["files"] == 10
    assert "not_read_yet" not in report["account"]
    assert json.loads(json.dumps(report))["sources"][0]["setting"]["exclude"] == ["Alt"]


@pytest.mark.parametrize("language", wording.languages())
def test_every_kind_has_its_texts_in_every_language(language):
    wording.use(language)
    found = [finding(kind, f"{kind}/x") for kind in Kind]
    found.append(finding(Kind.SUBFOLDER_BESIDE, "p/x", part=Part.SUSPICIOUS))
    found.append(finding(Kind.CASE_AS_FREE_FOLDER, "c/x", others=[ROOT / "d"]))
    entries = full(*found)["findings"]
    assert len({entry["sentence"] for entry in entries}) == len(Kind) + 2
    assert short(*found)


@pytest.mark.parametrize("language", wording.languages())
def test_the_same_name_is_never_a_reason_to_remove_something_unseen(language):
    wording.use(language)
    found = [
        finding(Kind.COPY_IN_CASE, "a/x"),
        finding(Kind.CASE_AS_FREE_FOLDER, "b/x", others=[ROOT / "d"]),
        finding(Kind.EXISTS_TWICE, "c/x"),
        finding(Kind.IN_ITSELF, "x/x"),
    ]
    for entry in full(*found)["findings"]:
        assert entry["suggestion"].startswith(("Vergleichen Sie", "Compare ", "Compara "))
