"""Tests of `render.side_sheets`: inventory and processing line
and the list of logs and images."""

import dataclasses
import hashlib
import unicodedata
from datetime import date, datetime
from pathlib import PurePosixPath

import pytest

from vbkb import domain
from vbkb.render import side_sheets, wording
from vbkb.rules import tally_rule
from vbkb.storage import manifest

TYPE = tally_rule.FailType
STATE = datetime(2026, 12, 7, 8, 15, 41)
HINT_INVENTORY = (
    "> [!note] Vom Skript gesetzt: je Ordner die Zahl der Dateien, Serien als Zahl. Gezeigt "
    "werden nur die zwei obersten Ordnerebenen, tiefere Ordner sind dort mitgezählt. Alle "
    "einzelnen Dokumente mit Stichwörtern stehen im [[_Document_Index]]."
)
ONCE_MORE = "Sagen Sie Ihrer KI ‚versuch's nochmal bei Projekt 6437‘."
NEW_SAVE = (
    "Bitte am Arbeitsplatz von Hand öffnen und neu speichern, danach wird sie wieder gelesen."
)


def _file(rel_path, **further):
    name = rel_path.rsplit(" › ", 1)[-1].rsplit("/", 1)[-1]
    return domain.ManifestEntry(
        rel_path=rel_path,
        name=name,
        extension=name.rpartition(".")[2] if "." in name else "",
        date=datetime(2026, 1, 12, 10, 0),
        size=10,
        checksum=hashlib.sha256(rel_path.encode()).hexdigest(),
        kind="text-pdf",
        **further,
    )


def _series(rel_path, count):
    return manifest.Series(
        rel_path=rel_path,
        count=count,
        period=manifest.Period(from_=date(2024, 10, 16), until=date(2024, 11, 7)),
        pattern="#.pdf",
        extension="pdf",
        example=(),
        sample=(),
        similar=None,
        without_text=False,
        remark=None,
        via_term=False,
    )


def _inventory(files=(), series_list=(), not_readable=None, number="6437"):
    return side_sheets.inventory(
        files=files, series_list=series_list, not_readable=not_readable or {}, number=number
    )


def _folder_lines(text):
    return [z for z in text.splitlines() if z.startswith("- ") and " — " in z]


# --- Inventory ----------------------------------------------------------------------------------


def test_inventory_as_in_the_recording():
    files = [
        *(_file(f"Stamm{i}.pdf") for i in range(2)),
        _file("12. Pläne/Plan.pdf"),
        _file("3. Bautagebuch/a. Bautageberichte/TB.pdf"),
        *(_file(f"8. Vertrag/c. Nachträge/NA 1/n{i}.pdf") for i in range(3)),
        _file("Checkliste.pdf"),
    ]
    text = _inventory(files, not_readable={"Checkliste.pdf": TYPE.ERROR}, number="6440")
    assert text == (
        f"{HINT_INVENTORY}\n"
        "\n"
        "Gesamt: 8 Dateien einzeln · 0 Serien mit 0 Dateien\n"
        "\n"
        "- (Stammordner) — 3 Dateien\n"
        "- 12. Pläne — 1 Datei\n"
        "- 3. Bautagebuch/a. Bautageberichte — 1 Datei\n"
        "- 8. Vertrag/c. Nachträge — 3 Dateien (inkl. Unterordner)\n"
        "\n"
        "### Nicht lesbar (1)\n"
        "\n"
        "- Checkliste.pdf — ließ sich nicht lesen\n"
        "\n"
        "Sagen Sie Ihrer KI ‚versuch's nochmal bei Projekt 6440‘.\n"
    )


def test_document_index_a27_counts_per_folder_without_single_files():
    files = [
        _file("1. Vertrag/Bauvertrag.pdf"),
        _file("1. Vertrag/Nachtrag.pdf"),
        _file("LV.pdf"),
        *(
            _file(f"10. Protokolle/a. Mess/p{i}.pdf", series="10. Protokolle/a. Mess")
            for i in range(52)
        ),
        *(_file(f"13. Ortsbilder/b{i}.jpg", series="13. Ortsbilder") for i in range(300)),
    ]
    series_list = [
        _series("10. Protokolle/a. Mess", 40),
        _series("10. Protokolle/a. Mess", 12),
        _series("13. Ortsbilder", 300),
    ]
    text = _inventory(files, series_list)
    assert _folder_lines(text) == [
        "- (Stammordner) — 1 Datei",
        "- 1. Vertrag — 2 Dateien",
        "- 10. Protokolle/a. Mess — 2 Serien mit 52 Dateien",
        "- 13. Ortsbilder — 1 Serie mit 300 Dateien",
    ]
    assert "Bauvertrag" not in text and "Thumbs" not in text
    assert "[[_Document_Index]]" in text


def test_document_index_a28_two_levels_deeper_ones_included():
    files = [
        _file("8. Vertrag/e. Kalkulation/Rev 3/Mai/k.xlsx"),
        _file("8. Vertrag/e. Kalkulation/Rev 2/k.xlsx"),
        _file("8. Vertrag/e. Kalkulation/k.xlsx"),
    ]
    text = _inventory(files, [_series("8. Vertrag/e. Kalkulation/Rev 3", 9)])
    assert _folder_lines(text) == [
        "- 8. Vertrag/e. Kalkulation — 3 Dateien · 1 Serie mit 9 Dateien (inkl. Unterordner)"
    ]
    assert "Rev" not in text and "Mai" not in text


def test_document_index_a29_series_in_the_second_level_without_addition():
    text = _inventory(series_list=[_series("10. Protokolle/a. Mess", 21)])
    assert _folder_lines(text) == ["- 10. Protokolle/a. Mess — 1 Serie mit 21 Dateien"]


def test_document_index_a30_root_folder_and_first_level_not_mixed():
    files = [_file("a.pdf"), _file("Vertrag/b.pdf"), _file("Vertrag/Anlagen/c.pdf")]
    assert _folder_lines(_inventory(files)) == [
        "- (Stammordner) — 1 Datei",
        "- Vertrag — 1 Datei",
        "- Vertrag/Anlagen — 1 Datei",
    ]


def test_document_index_a31_total_line_reference_and_note():
    files = [_file(f"O{i % 2}/d{i}.pdf") for i in range(7)]
    series_list = [_series("O0", 10), _series("O1", 8), _series("O1/Tief/Tiefer", 4)]
    text = _inventory(files, series_list)
    assert text.startswith(
        HINT_INVENTORY + "\n\nGesamt: 7 Dateien einzeln · 3 Serien mit 22 Dateien\n"
    )
    assert "zwei obersten Ordnerebenen" in text


def test_document_index_a32_without_deeper_folders_no_addition():
    text = _inventory([_file("a.pdf"), _file("A/b.pdf"), _file("A/B/c.pdf")], [_series("A", 8)])
    assert "Unterordner)" not in text


def test_archive_contents_of_the_index_count_at_the_folder_in_the_archive():
    """Golden Master: "- download_….zip › Unterlagen — 10 Dateien"; a content
    that also lies loose does not count twice."""
    loose = _file("LV.pdf")
    files = [
        loose,
        _file("a.zip"),
        _file("a.zip › Plaene/x.pdf", archive="a.zip"),
        _file("a.zip › Plaene/y.pdf", archive="a.zip"),
        dataclasses.replace(_file("a.zip › LV.pdf", archive="a.zip"), checksum=loose.checksum),
    ]
    text = _inventory(files)
    assert "Gesamt: 4 Dateien einzeln · 0 Serien mit 0 Dateien" in text
    assert _folder_lines(text) == ["- (Stammordner) — 2 Dateien", "- a.zip › Plaene — 2 Dateien"]
    without_loose = side_sheets.inventory(
        files=files[1:],
        series_list=(),
        not_readable={},
        number="1",
        loose={files[2].checksum},
    )
    assert "Gesamt: 3 Dateien einzeln" in without_loose  # a.zip, y.pdf, LV.pdf from the archive


def test_sort_order_as_in_the_recording():
    files = [_file(f"{o}/x.pdf") for o in ("Rutschke", "3. Bau", "13. Bilder/von Q", "13. Bilder")]
    assert _folder_lines(_inventory(files)) == [
        "- 13. Bilder — 1 Datei",
        "- 13. Bilder/von Q — 1 Datei",
        "- 3. Bau — 1 Datei",
        "- Rutschke — 1 Datei",
    ]


def test_document_index_a33_block_not_readable():
    not_readable = {
        "Vertrag/abgestuerzt.pdf": TYPE.CRASHED,
        "Vertrag/lang.pdf": TYPE.TIMEOUT,
        "kaputt.docx": TYPE.ERROR,
        "Plaene/alt.zip › Unter/Berechnung.pdf": TYPE.ERROR,
    }
    text = _inventory([_file("a.pdf")], not_readable=not_readable)
    block = text.split("### Nicht lesbar (4)\n\n", 1)[1]
    assert block == (
        "- kaputt.docx — ließ sich nicht lesen\n"
        "- Plaene/alt.zip › Unter/Berechnung.pdf — ließ sich nicht lesen\n"
        "- Vertrag/abgestuerzt.pdf — hat das Einlesen zweimal abstürzen lassen\n"
        "- Vertrag/lang.pdf — hat zweimal zu lange gebraucht\n"
        "\n"
        f"{NEW_SAVE}\n"
        "\n"
        f"{ONCE_MORE}\n"
    )
    only_crash = _inventory(not_readable={"x.pdf": TYPE.CRASHED})
    assert NEW_SAVE in only_crash and "Sagen Sie Ihrer KI" not in only_crash
    only_long = _inventory(not_readable={"x.pdf": TYPE.TIMEOUT})
    assert only_long.count(ONCE_MORE) == 1 and NEW_SAVE not in only_long


def test_document_index_a34_without_errors_without_block():
    text = _inventory([_file("a.pdf")])
    assert "Nicht lesbar" not in text and "Sagen Sie Ihrer KI" not in text
    assert text.endswith("- (Stammordner) — 1 Datei\n")


def test_inventory_same_with_a_different_order():
    files = [_file(f"O{i % 3}/S/d{i}.pdf") for i in range(9)]
    series_list = [_series("O1", 8), _series("O2/S", 9)]
    not_ = {"b.pdf": TYPE.ERROR, "a.pdf": TYPE.ERROR}
    first = _inventory(files, series_list, not_)
    assert (
        _inventory(list(reversed(files)), list(reversed(series_list)), dict(reversed(not_.items())))
        == first
    )


# --- Processing line ----------------------------------------------------------------------------


def test_processing_wording_as_specified():
    assert side_sheets.edit(
        at=date(2026, 12, 5), reason=TYPE.TIMEOUT, papers_from=date(2026, 11, 27)
    ) == (
        "Nicht möglich: Unterlagen vom 27.11. am 05.12. zweimal nicht eingearbeitet — "
        "die KI hat zu lange gebraucht.\n"
    )
    assert side_sheets.edit(at=date(2026, 12, 5), reason=TYPE.ERROR, papers_from=None) == (
        "Nicht möglich: Akte am 05.12. zweimal nicht aufbereitet — "
        "die KI-Sitzung ist mit einem Fehler abgebrochen.\n"
    )
    crashed = side_sheets.edit(at=date(2026, 12, 5), reason=TYPE.CRASHED, papers_from=None)
    assert crashed.startswith("Nicht möglich: Akte am 05.12. zweimal nicht aufbereitet — ")


# --- List of logs and images --------------------------------------------------------------------


CASE = PurePosixPath("/daten/6405 Eichum")


def _sidecar(files, gives_it=False, **further):
    values = {
        "number": "6405",
        "name": "Eichum Mitte",
        "case_path": CASE,
        "state": STATE,
        "log_words": ["Messbericht", "Protokoll"],
        "image_names": ["13. Ortsbilder", "Fotos", "Fotodokumentation"],
        "title": "Protokolle und Bilder",
        "name_logs": "Messbücher",
        "name_images": "Ortsfotos",
        "group_folder": "",
        "identifier_pattern": "",
        "name_identifier": "Prüfnummer",
        "tag": "company",
        **further,
    }
    return side_sheets.sidecar(files=[_file(w) for w in files], gives_it=gives_it, **values)


def _blocks(text, section):
    part = text.split(f"\n## {section}\n\n", 1)[1].split("\n## ", 1)[0]
    return part.strip("\n").split("\n\n")


def test_sidecar_head_as_in_the_recording():
    text = _sidecar(["Fotos/a.jpg"])
    assert text == (
        "---\ntags: [company, stock, automatic]\n---\n"
        "# Protokolle und Bilder — 6405 — Eichum Mitte\n"
        "[[_Project]]\n\n"
        "> [!note] Automatisch beim Ingest erzeugt — **nicht von Hand bearbeiten** (wird bei jedem "
        "Lauf überschrieben). Reine Existenz-Liste (welche Dateien da sind), kein Inhalt.\n"
        "Stand: 2026-12-07T08:15:41\n\n"
        "## Ortsfotos\n\n"
        "**/daten/6405 Eichum/Fotos** — 1 Datei\n"
        "a.jpg\n"
    )


def test_list_a1_one_block_per_subfolder_with_full_path():
    text = _sidecar(
        [
            "10. Protokolle/a. Messberichte/Messwerte Feld A/A1.prf",
            "10. Protokolle/a. Messberichte/Messwerte Feld A/A10.prf",
            "10. Protokolle/a. Messberichte/Messwerte Feld B/A1.prf",
            "Messbericht.pdf",
            "Vertrag/LV.pdf",
        ],
        log_words=["Messbericht"],
    )
    assert _blocks(text, "Messbücher") == [
        "**/daten/6405 Eichum/10. Protokolle/a. Messberichte/Messwerte Feld A** — 2 Dateien\n"
        "A1.prf, A10.prf",
        "**/daten/6405 Eichum/10. Protokolle/a. Messberichte/Messwerte Feld B** — 1 Datei\nA1.prf",
    ]
    assert "LV.pdf" not in text


def test_list_a2_files_of_one_check_grouped():
    text = _sidecar(
        ["Messberichte/MB40311.CFG", "Messberichte/MB40311.SCE", "Messberichte/MB40312.CFG"],
        group_folder="messbericht",
        identifier_pattern=r"^(MB\d+)\.",
    )
    assert _blocks(text, "Messbücher") == [
        "**/daten/6405 Eichum/Messberichte** — 3 Dateien\n"
        "MB40311: MB40311.CFG, MB40311.SCE; MB40312: MB40312.CFG"
    ]


def test_list_a3_without_group_folder_no_grouping():
    text = _sidecar(
        ["Messberichte/MB40311.CFG", "Messberichte/MB40312.CFG"],
        identifier_pattern=r"^(MB\d+)\.",
    )
    assert _blocks(text, "Messbücher") == [
        "**/daten/6405 Eichum/Messberichte** — 2 Dateien\nMB40311.CFG, MB40312.CFG"
    ]


@pytest.mark.parametrize(("listed", "server"), [("NFC", "NFD"), ("NFD", "NFC")])
def test_group_folder_hits_the_other_unicode_form(listed, server):
    name = unicodedata.normalize(server, "Geräte")
    text = _sidecar(
        [f"{name}/G7_a.csv", f"{name}/G7_b.csv"],
        log_words=["ger"],
        group_folder=unicodedata.normalize(listed, "geräte"),
        identifier_pattern=r"^G(\d+)_",
    )
    assert "\n7: G7_a.csv, G7_b.csv" in text
    assert f"/{name}**" in text  # shown as on the server


def test_list_a4_names_from_the_config():
    text = _sidecar(
        ["Geraete/G7_a.csv", "Geraete/G7_b.csv", "Geraete/x.csv"],
        log_words=["Geraete"],
        title="Messungen & Fotos",
        name_logs="Messungen",
        name_images="Fotos",
        group_folder="Geraete",
        identifier_pattern=r"^G(\d+)_",
        name_identifier="Kennung",
    )
    assert "\n# Messungen & Fotos — 6405 — Eichum Mitte\n" in text
    assert _blocks(text, "Messungen") == [
        "**/daten/6405 Eichum/Geraete** — 3 Dateien\n7: G7_a.csv, G7_b.csv; (ohne Kennung): x.csv"
    ]


def test_list_a5_rest_without_id_at_the_end():
    text = _sidecar(
        ["Messberichte/alt.txt", "Messberichte/MB1.CFG", "Messberichte/MB2.CFG"],
        group_folder="messbericht",
        identifier_pattern=r"^(MB\d+)\.",
    )
    assert _blocks(text, "Messbücher")[0].endswith(
        "MB1: MB1.CFG; MB2: MB2.CFG; (ohne Prüfnummer): alt.txt"
    )


def test_id_pattern_without_group_takes_the_hit():
    text = _sidecar(
        ["Messberichte/MB1.CFG", "Messberichte/MB1.SCE"],
        group_folder="messbericht",
        identifier_pattern=r"^MB\d+",
    )
    assert _blocks(text, "Messbücher")[0].endswith("MB1: MB1.CFG, MB1.SCE")


def test_list_a6_images_with_folder_date():
    text = _sidecar(
        [
            "13. Ortsbilder/2025.07.22 Aufnahme/a.jpg",
            "13. Ortsbilder/2025.07.22 Aufnahme/b.jpg",
        ]
    )
    assert _blocks(text, "Ortsfotos") == [
        "**/daten/6405 Eichum/13. Ortsbilder/2025.07.22 Aufnahme** — 2 Dateien "
        "(Datum 22.07.2025)\na.jpg, b.jpg"
    ]


def test_image_folder_of_eight_digits_has_a_date():
    """Golden Master: an image folder of eight digits (`YYYYMMDD`) carries its date;
    the form `DD.MM.YYYY` in the folder name is not recognized by the recording either."""
    text = _sidecar(["Fotos/20250624/a.jpg", "Fotos/12.06.2025/b.jpg"], image_names=["Fotos"])
    assert _blocks(text, "Ortsfotos") == [
        "**/daten/6405 Eichum/Fotos/12.06.2025** — 1 Datei\nb.jpg",
        "**/daten/6405 Eichum/Fotos/20250624** — 1 Datei (Datum 24.06.2025)\na.jpg",
    ]


def test_date_in_the_file_name_only_for_logs():
    """Golden Master: logs carry the date of their file name, never that of their folder;
    images that of their folder, never that of the file name."""
    text = _sidecar(
        [
            "Fotos/IMG_20250721_1234.jpg",
            "Fotos/Bild 2025-07-28.jpg",
            "Messberichte/2024.10.15/20241015_001.txt",
            "Messberichte/2024.10.15/x.txt",
        ]
    )
    assert _blocks(text, "Ortsfotos") == [
        "**/daten/6405 Eichum/Fotos** — 2 Dateien\nBild 2025-07-28.jpg, IMG_20250721_1234.jpg"
    ]
    assert _blocks(text, "Messbücher") == [
        "**/daten/6405 Eichum/Messberichte/2024.10.15** — 2 Dateien\n"
        "20241015_001.txt (15.10.2024), x.txt"
    ]


def test_list_b_date_recognizes_both_formats():
    assert side_sheets.date_in_names("2024.09.30 Aufnahme") == "30.09.2024"
    assert side_sheets.date_in_names("20250721_134501.jpg") == "21.07.2025"
    assert side_sheets.date_in_names("IMG_20250721_1.jpg") == "21.07.2025"
    assert side_sheets.date_in_names("Foto 2025-07-28.jpg") == "28.07.2025"


def test_list_b_date_ignores_pile_and_position_numbers():
    for name in (
        "Last 1234.56.78.prf",
        "Pos 01.02.2025.03.pdf",
        "2025.13.40 Aufnahme",
        "2025-02-30.jpg",
        "P20250721.jpg",
        "1.2024.09.30.pdf",
        "12024.09.30.pdf",
        "Last 20250721.prf",
        "0001.01.01.pdf",
    ):
        assert side_sheets.date_in_names(name) is None, name


def test_folders_and_names_in_collation_order_as_in_the_recording():
    """Golden Master: digits before capital letters before lower-case letters,
    for folders as for names."""
    text = _sidecar(
        [
            "Messberichte/csv/a.txt",
            "Messberichte/Messwerte/b.txt",
            "Messberichte/4er/c.txt",
            "Fotos/e0.jpg",
            "Fotos/IMG_1.JPEG",
            "Fotos/48.jpg",
        ]
    )
    folder = [z.split("** — ")[0] for z in text.splitlines() if z.startswith("**")]
    assert folder == [
        "**/daten/6405 Eichum/Messberichte/4er",
        "**/daten/6405 Eichum/Messberichte/Messwerte",
        "**/daten/6405 Eichum/Messberichte/csv",
        "**/daten/6405 Eichum/Fotos",
    ]
    assert "\n48.jpg, IMG_1.JPEG, e0.jpg\n" in text


def test_list_a7_never_anything_no_sheet():
    assert _sidecar(["Vertrag/LV.pdf"]) is None
    assert _sidecar([]) is None


def test_list_a9_nothing_left_empty_capture():
    text = _sidecar(["Vertrag/LV.pdf"], gives_it=True)
    assert "Keine Messbücher oder Ortsfotos" in text
    assert "\n## " not in text
    assert text.startswith("---\ntags: [company, stock, automatic]\n---\n")


def test_list_a10_photos_and_photo_documentation_are_image_folders():
    text = _sidecar(["Fotos/a.jpg", "B-II Akte/Fotodokumentation/b.jpg"])
    assert _blocks(text, "Ortsfotos") == [
        "**/daten/6405 Eichum/B-II Akte/Fotodokumentation** — 1 Datei\nb.jpg",
        "**/daten/6405 Eichum/Fotos** — 1 Datei\na.jpg",
    ]


def test_list_a11_photos_as_part_of_a_name_does_not_count():
    assert _sidecar(["Fotosatz Angebot/a.jpg"]) is None


def test_sidecar_series_members_do_not_count_archive_content():
    files = [
        _file("Fotos/a.jpg", series="Fotos"),
        _file("Fotos/alt.zip › b.jpg", archive="Fotos/alt.zip"),
    ]
    text = side_sheets.sidecar(
        files=files,
        gives_it=False,
        number="1",
        name="N",
        case_path=CASE,
        state=STATE,
        log_words=[],
        image_names=["Fotos"],
        title="T",
        name_logs="P",
        name_images="B",
        group_folder="",
        identifier_pattern="",
        name_identifier="K",
        tag="",
    )
    assert _blocks(text, "B") == ["**/daten/6405 Eichum/Fotos** — 1 Datei\na.jpg"]
    assert text.startswith("---\ntags: [stock, automatic]\n---\n# T — 1 — N\n")


# --- Language -----------------------------------------------------------------------------------


def test_side_sheets_in_english():
    """Under `en` inventory, processing line and list come in English, date as ISO day; the
    prefix "Not possible:" under `en` (language file)."""
    wording.use("en")
    text = _inventory(
        [_file("a.pdf"), _file("O/S/T/b.pdf")],
        [_series("O", 3)],
        {"x.pdf": TYPE.CRASHED, "y.pdf": TYPE.ERROR},
    )
    assert text.startswith("> [!note] Set by the script: the number of files per folder")
    assert "Total: 2 files individually · 1 series with 3 files" in text
    assert "- (root folder) — 1 file\n" in text
    assert "- O/S — 1 file (incl. subfolders)\n" in text
    assert "### Not readable (2)\n\n- x.pdf — made reading crash twice\n" in text
    assert "- y.pdf — could not be read\n" in text
    assert "\n\nPlease open it by hand at your workstation and save it again;" in text
    assert "Tell your AI “try again for project 6437”." in text
    assert "Datei" not in text and "Nicht lesbar" not in text and "Stammordner" not in text
    assert side_sheets.not_readable_text(TYPE.TIMEOUT) == "took too long twice"
    assert side_sheets.edit(
        at=date(2026, 12, 5), reason=TYPE.TIMEOUT, papers_from=date(2026, 11, 27)
    ) == (
        "Not possible: incorporating papers from 2026-11-27 failed twice on 2026-12-05 — "
        "the AI took too long.\n"
    )
    sheet = _sidecar(["13. Ortsbilder/2025.07.22 Aufnahme/a.jpg"])
    assert "(date 2025-07-22)" in sheet and "— 1 file" in sheet
    assert "Created automatically" in sheet and "As of: 2026-12-07T08:15:41" in sheet
    empty = _sidecar([], gives_it=True)
    assert "No Messbücher or Ortsfotos left in the case." in empty
    assert "Keine" not in empty


@pytest.mark.parametrize("language", ["de", "en"])
def test_not_possible_prefix_per_language(language):
    """The line begins with the prefix of the set language (literal). The round trip through a
    real round is in `test_ai_round.py::test_not_possible_round_trip`."""
    wording.use(language)
    try:
        line = side_sheets.edit(at=date(2026, 12, 5), reason=TYPE.TIMEOUT, papers_from=None)
        prefix = {"de": "Nicht möglich:", "en": "Not possible:"}[language]
        assert line.startswith(prefix + " ")
    finally:
        wording.use("en")


@pytest.mark.parametrize("language", ["de", "en", "en_gb", "es"])
def test_errors_line_per_language(language):
    """One line without file names, singular and plural, and never taken for "Not possible:"."""
    wording.use(language)
    try:
        lines = [
            side_sheets.errors(count=count, at=date(2026, 12, 22), reason=reason)
            for count in (1, 12)
            for reason in TYPE
        ]
        prefix = side_sheets.not_possible()
        for line in lines:
            assert line.count("\n") == 1 and line.endswith("\n") and "{" not in line
            assert not line.startswith(prefix) and prefix not in line
        assert len(set(lines)) == 6
        assert "12" in lines[3] and "22" in lines[3]
    finally:
        wording.use("en")


def test_errors_line_in_german():
    wording.use("de")
    try:
        one = side_sheets.errors(count=1, at=date(2026, 12, 22), reason=TYPE.TIMEOUT)
    finally:
        wording.use("en")
    assert one == (
        "Nicht ausgewertet: 1 Dokument oder Notiz. Die Auswertung dieser Akte ist zweimal "
        "gescheitert (22.12.2026, die KI hat zu lange gebraucht) und ruht deshalb. Stichwörter und "
        "Angaben daraus fehlen. Bitte einmal anfordern, dass der Vorgang neu gelesen wird. Kommt "
        "diese Zeile danach wieder, bitte den Administrator informieren.\n"
    )
