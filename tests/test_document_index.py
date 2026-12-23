"""Tests of `document_index`: `_Document_Index.md` from the manifest's file lines, the series and
the keywords."""

import hashlib
import random
from datetime import date, datetime

from vbkb import domain
from vbkb.render import document_index, wording
from vbkb.storage import manifest

STATE = datetime(2026, 12, 7, 8, 15, 41)
DATE = datetime(2026, 1, 12, 10, 0, 0)
PHASES = [
    {"abbreviation": "A", "words": ["Angebot"]},
    {"abbreviation": "P", "words": ["Protokoll"]},
    {"abbreviation": "V", "words": ["Muster"]},
]


def _total(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _file(rel_path, *, kind="text-pdf", date=DATE, checksum=None, **further):
    name = rel_path.rsplit(" › ", 1)[-1].rsplit("/", 1)[-1]
    return domain.ManifestEntry(
        rel_path=rel_path,
        name=name,
        extension=name.rpartition(".")[2] if "." in name else "",
        date=date,
        size=10,
        checksum=checksum or _total(rel_path),
        kind=kind,
        **further,
    )


def _series(
    rel_path, pattern, count, *, from_=date(2024, 10, 16), until=date(2024, 11, 7), **further
):
    values = {
        "extension": pattern.rpartition(".")[2],
        "example": (),
        "sample": (),
        "similar": None,
        "without_text": False,
        "remark": None,
        "via_term": False,
        **further,
    }
    return manifest.Series(
        rel_path=rel_path,
        count=count,
        period=manifest.Period(from_=from_, until=until),
        pattern=pattern,
        **values,
    )


def _index(files, *, series_list=(), without_text=(), keywords=None, facts=None, **further):
    """`without_text`: paths of the files without readable text; all others have text."""
    values = {
        "number": "4711",
        "folder_name": "4711 Musterhalle",
        "with_dossier": True,
        "state": STATE,
        "phases": PHASES,
        "group_starting_at": 5,
        "group_names": 5,
        "tag": "company",
        **further,
    }
    return document_index.create(
        files=files,
        series_list=series_list,
        with_text={d.checksum for d in files if d.rel_path not in without_text},
        keywords=keywords or {},
        facts=facts or {},
        **values,
    )


def _section(text, folder):
    parts = text.split(f"\n## {folder}\n", 1)
    assert len(parts) == 2, folder
    return parts[1].split("\n\n", 1)[0].splitlines()


def _figures(text):
    (line,) = [z for z in text.splitlines() if z.startswith("Dateien: ")]
    return line


# --- Form as in the recording -----------------------------------------------------------------


def test_form_as_in_the_recording():
    files = [
        _file("Adressen.docx", kind="docx", date=datetime(2019, 4, 2, 9, 0)),
        _file("Protokoll Abschluss .xlsx", kind="xlsx", date=datetime(2025, 9, 4, 9, 0)),
        _file("MUSTER Mengenliste.xlsx", kind="xlsx", date=datetime(2021, 9, 7)),
        _file("Checkliste Qualitätsmanagement .pdf"),
        _file("Bedarfsmeldung.xlsx", kind="xlsx", date=datetime(2019, 7, 17)),
        *(_file(f"13. Bilder/12.05.2025/IMG_512{i}.JPG", kind="image") for i in range(3, 8)),
        _file("13. Bilder/von Qesku/Video.mp4", kind="video"),
        _file("10. Protokolle/b. Messprotokolle/Messreihe Protokoll.xls", kind="xls"),
    ]
    without = {
        "Checkliste Qualitätsmanagement .pdf",
        "13. Bilder/von Qesku/Video.mp4",
        *(d.rel_path for d in files if d.rel_path.endswith(".JPG")),
    }
    series_list = [_series("10. Protokolle/a. Tagesprotokolle", "#.#.#.pdf", 21)]
    text = _index(
        files,
        series_list=series_list,
        without_text=without,
        number="6440",
        folder_name="6440 Halle Nord",
    )
    assert text == (
        "---\n"
        "tags: [company, document_index, automatic]\n"
        "---\n"
        "# Dokumentindex — 6440 — 6440 Halle Nord\n"
        "[[_Project]]\n"
        "\n"
        "> [!note] Automatisch beim Ingest erzeugt — **nicht von Hand bearbeiten** (wird bei "
        "jedem Lauf neu geschrieben). Je Zeile: Name — Typ · Datum · Phase · Stichwörter.\n"
        "Stand: 2026-12-07T08:15:41\n"
        "Dateien: 12 · Serien: 1 · mit Stichwörtern: 0 · noch ohne Stichwörter: 5 · "
        "ohne Text: 7\n"
        "\n"
        "## (Stammordner)\n"
        "- Adressen.docx — docx · 2019-04-02\n"
        "- Bedarfsmeldung.xlsx — xlsx · 2019-07-17\n"
        "- MUSTER Mengenliste.xlsx — xlsx · 2021-09-07 · V\n"
        "- Protokoll Abschluss .xlsx — xlsx · 2025-09-04 · P\n"
        "- Checkliste Qualitätsmanagement .pdf — ohne Text\n"
        "\n"
        "## 10. Protokolle/a. Tagesprotokolle\n"
        "- Serie: #.#.#.pdf — 21 Dateien · 2024-10-16 – 2024-11-07\n"
        "\n"
        "## 10. Protokolle/b. Messprotokolle\n"
        "- Messreihe Protokoll.xls — xls · 2026-01-12 · P\n"
        "\n"
        "## 13. Bilder/12.05.2025\n"
        "- 5 Dateien ohne Text (.jpg): IMG_5123.JPG, IMG_5124.JPG, IMG_5125.JPG, IMG_5126.JPG, "
        "IMG_5127.JPG\n"
        "\n"
        "## 13. Bilder/von Qesku\n"
        "- Video.mp4 — ohne Text\n"
    )


def test_without_keyword_and_without_number():
    text = _index([_file("a.pdf")], tag="", number=None, folder_name="Vorlagen")
    assert text.startswith(
        "---\ntags: [document_index, automatic]\n---\n# Dokumentindex — Vorlagen\n"
    )


# --- Acceptance cases ---------------------------------------------------------------------------


def test_a1_per_folder_a_heading_and_compact_line():
    files = [
        _file("Vertrag/Bauvertrag.pdf", date=datetime(2026, 2, 1, 7, 0)),
        _file("LV.pdf"),
        _file("Angebot/Kalkulation.xlsx", kind="xlsx"),
        _file("Angebot/Protokoll Angebot.pdf"),
        _file("Protokolle/Sitzung.pdf"),
    ]
    keywords = {
        files[0].checksum: ("Bauvertrag", "Vertragsstrafe"),
        files[1].checksum: ("Trennwand", "Abtrag"),
    }
    text = _index(files, keywords=keywords)
    assert text.startswith("---\ntags: [company, document_index, automatic]\n---\n")
    assert "\n[[_Project]]\n" in text and "\nStand: 2026-12-07T08:15:41\n" in text
    folder = [z[3:] for z in text.splitlines() if z.startswith("## ")]
    assert folder == ["(Stammordner)", "Angebot", "Protokolle", "Vertrag"]
    assert _section(text, "(Stammordner)") == [
        "- LV.pdf — text-pdf · 2026-01-12 · Trennwand, Abtrag"
    ]
    assert _section(text, "Vertrag") == [
        "- Bauvertrag.pdf — text-pdf · 2026-02-01 · Bauvertrag, Vertragsstrafe"
    ]
    assert _section(text, "Angebot") == [
        "- Kalkulation.xlsx — xlsx · 2026-01-12 · A",
        "- Protokoll Angebot.pdf — text-pdf · 2026-01-12 · A",
    ]
    assert _section(text, "Protokolle") == ["- Sitzung.pdf — text-pdf · 2026-01-12 · P"]
    assert "|" not in text


def test_a2_series_is_one_line():
    series = _series("Tagesberichte", "tb_#.#.#.pdf", 120, without_text=True)
    text = _index([_file("Tagesberichte/Übersicht.pdf")], series_list=[series])
    assert _section(text, "Tagesberichte") == [
        "- Übersicht.pdf — text-pdf · 2026-01-12",
        "- Serie: tb_#.#.#.pdf — 120 Dateien · 2024-10-16 – 2024-11-07 · ohne Text",
    ]
    with_remark = _series("", "#.pdf", 8, remark="Stichprobe nur teilweise mit Text")
    assert _section(_index([], series_list=[with_remark]), "(Stammordner)") == [
        "- Serie: #.pdf — 8 Dateien · 2024-10-16 – 2024-11-07 · Stichprobe nur teilweise mit Text"
    ]


def test_series_members_are_not_listed_singly():
    members = [_file(f"TB/tb_{i}.pdf", series="TB") for i in range(8)]
    text = _index([*members, _file("TB/x.pdf")], series_list=[_series("TB", "tb_#.pdf", 8)])
    assert _section(text, "TB") == [
        "- x.pdf — text-pdf · 2026-01-12",
        "- Serie: tb_#.pdf — 8 Dateien · 2024-10-16 – 2024-11-07",
    ]
    assert _figures(text).startswith("Dateien: 1 · Serien: 1 ·")


def test_a3_outlier_with_note():
    files = [
        _file("Plaene/M20 Liste.pdf", remark="liegt vermutlich falsch"),
        _file("Plaene/HUO_GR.pdf", remark="liegt vermutlich falsch"),
        *(_file(f"Plaene/x{i}.pdf") for i in range(5)),
    ]
    text = _index(files, without_text={d.rel_path for d in files[1:]})
    lines = _section(text, "Plaene")
    assert lines[0] == "- M20 Liste.pdf — text-pdf · 2026-01-12 · liegt vermutlich falsch"
    assert "- HUO_GR.pdf — ohne Text · liegt vermutlich falsch" in lines
    assert "- 5 Dateien ohne Text (.pdf): x0.pdf, x1.pdf, x2.pdf, x3.pdf, x4.pdf" in lines


def test_a4_file_without_text_only_name():
    text = _index([_file("Lageplan.dwg", kind="dwg")], without_text={"Lageplan.dwg"})
    assert _section(text, "(Stammordner)") == ["- Lageplan.dwg — ohne Text"]


def test_a5_same_extension_without_text_is_combined():
    dwg = [_file(f"Plaene/p{i}.dwg", kind="dwg") for i in range(7)]
    other = [_file("Plaene/a.tif", kind="image"), _file("Plaene/b.png", kind="image")]
    all_ = [*dwg, *other]
    text = _index(all_, without_text={d.rel_path for d in all_})
    assert _section(text, "Plaene") == [
        "- a.tif — ohne Text",
        "- b.png — ohne Text",
        "- 7 Dateien ohne Text (.dwg): p0.dwg, p1.dwg, p2.dwg, p3.dwg, p4.dwg u. a.",
    ]


def test_config_a57_index_group():
    dwg = [_file(f"Plaene/p{i}.dwg", kind="dwg") for i in range(3)]
    text = _index(dwg, without_text={d.rel_path for d in dwg}, group_starting_at=3, group_names=2)
    assert "- 3 Dateien ohne Text (.dwg): p0.dwg, p1.dwg u. a." in text.splitlines()
    two = _index(
        dwg[:2], without_text={d.rel_path for d in dwg}, group_starting_at=3, group_names=2
    )
    assert _section(two, "Plaene") == ["- p0.dwg — ohne Text", "- p1.dwg — ohne Text"]


def test_group_per_folder_and_extension_case_insensitive():
    files = [_file(f"A/b{i}.JPG") for i in range(3)] + [_file(f"A/c{i}.jpg") for i in range(2)]
    files += [_file(f"B/d{i}.jpg") for i in range(2)]
    text = _index(files, without_text={d.rel_path for d in files})
    assert _section(text, "A") == [
        "- 5 Dateien ohne Text (.jpg): b0.JPG, b1.JPG, b2.JPG, c0.jpg, c1.jpg"
    ]
    assert _section(text, "B") == ["- d0.jpg — ohne Text", "- d1.jpg — ohne Text"]


def test_a6_a7_keywords_open_and_without_from_the_ai():
    files = [_file("offen.pdf"), _file("ohne.pdf"), _file("mit.pdf")]
    keywords = {files[1].checksum: (), files[2].checksum: ("Abtrag",)}
    text = _index(files, keywords=keywords)
    assert _section(text, "(Stammordner)") == [
        "- mit.pdf — text-pdf · 2026-01-12 · Abtrag",
        "- offen.pdf — text-pdf · 2026-01-12",
        "- ohne.pdf — text-pdf · 2026-01-12 · ohne Stichwörter",
    ]
    assert _figures(text) == (
        "Dateien: 3 · Serien: 0 · mit Stichwörtern: 1 · von der KI ohne Stichwörter: 1 · "
        "noch ohne Stichwörter: 1 · ohne Text: 0"
    )


def test_header_counts_documents_without_facts():
    """Counted: with text, asked, nothing stored but empty fields. Not asked, without text and
    series members do not count; the lines of the documents say nothing about it."""
    nothing_found = {
        "document_type": "",
        "document_date": "",
        "reference": "",
        "appointments": [],
        "parties": [],
        "numbers": [],
        "amounts": [],
        "criteria": [],
        "performance": "",
    }
    files = [
        _file("ausgelassen.pdf"),
        _file("bild.jpg"),
        _file("leer.pdf"),
        _file("mit.pdf"),
        _file("nur Art.pdf"),
        _file("offen.pdf"),
        _file("TB/tb_1.pdf", series="TB"),
    ]
    skipped, image, empty, full, only_type, _, member = (d.checksum for d in files)
    facts = {
        skipped: {},
        image: {},
        empty: nothing_found,
        full: {**nothing_found, "numbers": [{"type": "", "value": "4711"}]},
        only_type: {**nothing_found, "document_type": "Vertrag"},
        member: {},
        _total("fremde Akte"): {},
    }
    text = _index(files, without_text={"bild.jpg"}, facts=facts)
    assert _figures(text) == (
        "Dateien: 6 · Serien: 0 · mit Stichwörtern: 0 · noch ohne Stichwörter: 5 · "
        "von der KI ohne Angaben (z. B. Art, Datum, Beteiligte, Beträge): 2 · ohne Text: 1"
    )
    without = _index(files, without_text={"bild.jpg"})
    assert text.split("\n## ", 1)[1] == without.split("\n## ", 1)[1]


def test_header_without_the_number_if_all_have_facts():
    file = _file("mit.pdf")
    facts = {file.checksum: {"document_type": "Vertrag", "appointments": []}}
    assert _index([file], facts=facts) == _index([file])


def test_a8_mail_date_from_the_header():
    mail = _file(
        "Mails/Anfrage.msg",
        kind="msg",
        date=datetime(2026, 3, 1, 12, 0),
        date_mail=datetime(2025, 9, 10, 17, 45),
        subject="Anfrage",
    )
    assert _section(_index([mail]), "Mails") == ["- Anfrage.msg — msg · 2025-09-10"]


def test_a9_numbers_in_the_header():
    files = [_file("mit.pdf"), _file("offen.pdf"), _file("bild.jpg")]
    text = _index(
        files,
        series_list=[_series("TB", "tb_#.pdf", 8)],
        without_text={"bild.jpg"},
        keywords={files[0].checksum: ("Abtrag",), files[2].checksum: ("Foto",)},
    )
    assert _figures(text) == (
        "Dateien: 3 · Serien: 1 · mit Stichwörtern: 1 · noch ohne Stichwörter: 1 · ohne Text: 1"
    )


def test_a11_deterministic_also_with_another_order():
    files = [_file(f"O{i % 3}/d{i}.pdf") for i in range(12)]
    files += [_file(f"O1/b{i}.dwg") for i in range(6)]
    series_list = [
        _series("O2", "s_#.pdf", 9),
        _series("O2", "a_#.pdf", 8),
        _series("", "#.txt", 10),
    ]
    keywords = {files[0].checksum: ("x",)}
    without = {d.rel_path for d in files if d.rel_path.endswith(".dwg")}
    first = _index(files, series_list=series_list, without_text=without, keywords=keywords)
    mixed = list(files)
    random.Random(7).shuffle(mixed)
    secondary = _index(
        mixed, series_list=list(reversed(series_list)), without_text=without, keywords=keywords
    )
    assert secondary == first
    assert _section(first, "O2")[-2:] == [
        "- Serie: a_#.pdf — 8 Dateien · 2024-10-16 – 2024-11-07",
        "- Serie: s_#.pdf — 9 Dateien · 2024-10-16 – 2024-11-07",
    ]


def test_sorted_case_insensitive_umlauts_last():
    files = [_file(n) for n in ("Übersicht.pdf", "mbl.pdf", "BII.pdf", "merkblatt.pdf", "Z.pdf")]
    assert [z.split(" — ")[0] for z in _section(_index(files), "(Stammordner)")] == [
        "- BII.pdf",
        "- mbl.pdf",
        "- merkblatt.pdf",
        "- Z.pdf",
        "- Übersicht.pdf",
    ]


def test_config_a58_phases():
    files = [_file("Bau/Rohbau/Plan.pdf"), _file("1. Angebot/LV.pdf")]
    text = _index(files, phases=[{"abbreviation": "X", "words": ["ROHBAU"]}])
    assert _section(text, "Bau/Rohbau") == ["- Plan.pdf — text-pdf · 2026-01-12 · X"]
    assert _section(text, "1. Angebot") == ["- LV.pdf — text-pdf · 2026-01-12"]


def test_neue_firma_a12_unit_without_reference_to_the_dossier():
    text = _index(
        [_file("Schweißgerät/Prüfbericht.txt", kind="txt")],
        with_dossier=False,
        number=None,
        folder_name="Geräte",
    )
    assert "[[_Project]]" not in text
    assert "# Dokumentindex — Geräte\n" in text
    assert _section(text, "Schweißgerät") == ["- Prüfbericht.txt — txt · 2026-01-12"]


def test_archive_content_under_the_folder_in_the_archive_without_loose_duplicate():
    """As in the recording (golden master): heading `<archive> ›
    <folder in the archive>`, the line names only the file name; a content directly in the
    archive is under the archive's folder, likewise only with its name."""
    loose = _file("Plaene/LV.pdf", checksum=_total("equal"))
    archive = _file("Plaene/alt.zip", kind="zip")
    content = _file("Plaene/alt.zip › Unter/Berechnung.pdf", archive="Plaene/alt.zip")
    top = _file("Plaene/alt.zip › Oben.pdf", archive="Plaene/alt.zip")
    duplicate = _file("Plaene/alt.zip › LV.pdf", archive="Plaene/alt.zip", checksum=_total("equal"))
    text = _index([loose, archive, content, top, duplicate], without_text={"Plaene/alt.zip"})
    assert _section(text, "Plaene") == [
        "- LV.pdf — text-pdf · 2026-01-12",
        "- Oben.pdf — text-pdf · 2026-01-12",
        "- alt.zip — ohne Text",
    ]
    assert _section(text, "Plaene/alt.zip › Unter") == ["- Berechnung.pdf — text-pdf · 2026-01-12"]
    assert _figures(text).startswith("Dateien: 4 ·")


def test_archive_content_in_the_root_folder_and_nested():
    outside = "Ablage.zip"
    inside = f"{outside} › Teil/Innen.rar"
    files = [
        _file(outside, kind="zip"),
        _file(inside, kind="rar", archive=outside),
        _file(f"{inside} › Ordner/Liste.xls", kind="xls", archive=inside),
    ]
    files.append(_file(f"{inside} › Oben.xls", kind="xls", archive=inside))
    text = _index(files, without_text={outside, inside})
    assert _section(text, "Ablage.zip › Teil") == [
        "- Oben.xls — xls · 2026-01-12",
        "- Innen.rar — ohne Text",
    ]
    assert _section(text, "Ablage.zip › Teil/Innen.rar › Ordner") == [
        "- Liste.xls — xls · 2026-01-12"
    ]


def test_archive_content_from_another_archive_only_once():
    """If the content is already in another archive, it is only a duplicate. The least
    nested copy counts, then the first one in the path, also in the same archive (golden master)."""
    total = _total("equal")
    outside = "A/Vorlagen.rar"
    inside = f"{outside} › K/Teil.rar"
    files = [
        _file(f"{inside} › Liste.xls", kind="xls", archive=inside, checksum=total),
        _file(f"{outside} › K/Zweit/Liste.xls", kind="xls", archive=outside, checksum=total),
        _file(f"{outside} › K/Liste.xls", kind="xls", archive=outside, checksum=total),
        _file("B/Teil.rar › Liste.xls", kind="xls", archive="B/Teil.rar", checksum=total),
    ]
    text = _index(files)
    assert _section(text, "A/Vorlagen.rar › K") == ["- Liste.xls — xls · 2026-01-12"]
    assert "Zweit" not in text
    assert "Teil.rar › Liste.xls" not in text
    assert _figures(text).startswith("Dateien: 1 ·")


def test_archive_content_missing_even_if_the_loose_copy_has_no_result():
    """ "Dateien aus Archiven, die auch lose im Vorgang liegen" are not in the index,
    even if the loose file stayed without a result in this reading (`loose`)."""
    total = _total("Gutachten")
    content = _file("Alt.zip › Gutachten.pdf", archive="Alt.zip", checksum=total)
    text = _index([_file("Alt.zip", kind="zip"), content], without_text={"Alt.zip"}, loose={total})
    assert "Gutachten" not in text
    assert _figures(text).startswith("Dateien: 1 ·")


def test_collective_line_names_the_names_in_character_order():
    """Golden master: in the collective line, capital letters before lowercase letters."""
    names = ["x_B.vrb", "x_d.vrb", "x_F.vrb", "x_a.vrb", "x_C.vrb", "x_e.vrb"]
    files = [_file(f"O/{n}", kind="vrb") for n in names]
    text = _index(files, without_text={d.rel_path for d in files})
    assert _section(text, "O") == [
        "- 6 Dateien ohne Text (.vrb): x_B.vrb, x_C.vrb, x_F.vrb, x_a.vrb, x_d.vrb u. a."
    ]


def test_duplicates_are_listed_per_copy_with_the_same_keywords():
    total = _total("equal")
    files = [_file("A/LV.pdf", checksum=total), _file("B/LV.pdf", checksum=total)]
    text = _index(files, keywords={total: ("Trennwand",)})
    assert (
        _section(text, "A")
        == _section(text, "B")
        == ["- LV.pdf — text-pdf · 2026-01-12 · Trennwand"]
    )


def test_empty_case():
    text = _index([])
    assert text.endswith(
        "Dateien: 0 · Serien: 0 · mit Stichwörtern: 0 · noch ohne Stichwörter: 0 · ohne Text: 0\n"
    )
    assert "\n## " not in text


# --- Language -----------------------------------------------------------------------------------


def test_index_english():
    """Under `en`, header, numbers, root folder, notes, collective line and series come out in
    English; data values (tags, state, type, date) stay as they are."""
    wording.use("en")
    files = [
        _file("mit.pdf"),
        _file("ohne.pdf"),
        _file("offen.pdf"),
        _file("Lageplan.dwg", kind="dwg"),
        *(_file(f"Plaene/p{i}.dwg", kind="dwg") for i in range(3)),
    ]
    keywords = {files[0].checksum: ("Abtrag",), files[1].checksum: ()}
    text = _index(
        files,
        series_list=[_series("TB", "tb_#.pdf", 1)],
        without_text={d.rel_path for d in files if d.kind == "dwg"},
        keywords=keywords,
        group_starting_at=3,
        group_names=2,
    )
    assert text == (
        "---\n"
        "tags: [company, document_index, automatic]\n"
        "---\n"
        "# Document index — 4711 — 4711 Musterhalle\n"
        "[[_Project]]\n"
        "\n"
        "> [!note] Created automatically during ingest — **do not edit by hand** (overwritten on "
        "every run). Per line: name — type · date · phase · keywords.\n"
        "As of: 2026-12-07T08:15:41\n"
        "Files: 7 · Series: 1 · with keywords: 1 · no keywords from the AI: 1 · "
        "keywords still open: 1 · without text: 4\n"
        "\n"
        "## (root folder)\n"
        "- mit.pdf — text-pdf · 2026-01-12 · Abtrag\n"
        "- offen.pdf — text-pdf · 2026-01-12\n"
        "- ohne.pdf — text-pdf · 2026-01-12 · no keywords\n"
        "- Lageplan.dwg — without text\n"
        "\n"
        "## Plaene\n"
        "- 3 files without text (.dwg): p0.dwg, p1.dwg and others\n"
        "\n"
        "## TB\n"
        "- Series: tb_#.pdf — 1 file · 2024-10-16 – 2024-11-07\n"
    )
