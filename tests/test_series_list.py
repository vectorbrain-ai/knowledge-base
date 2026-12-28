"""Tests for `rules.series_rule`: name patterns, date folders, thresholds, sample, similarity,
outliers.

The rule reads nothing: the files come as path and date, the texts of the sample are fed in
by the test between the two steps, as the caller does later after reading.
"""

import dataclasses
import unicodedata
from datetime import date, datetime

import pytest

from vbkb.config import registry
from vbkb.render import wording
from vbkb.rules import series_rule
from vbkb.storage import manifest

TEXT_EXTENSIONS = frozenset(
    {"pdf", "msg", "eml", "docx", "xlsx", "xlsm", "xls", "txt", "csv", "doc", "x83", "d81"}
)
ARCHIVE_EXTENSIONS = frozenset({"zip", "rar", "7z", "tar", "tgz", "gz"})
DAY = datetime(2026, 1, 15, 8, 0, 0)

FORM = (
    "Bautagesbericht am Einsatzort Wetter sonnig Temperatur am Morgen Arbeitskräfte am "
    "Einsatzort Geräte im Einsatz Leistung des Tages besondere Vorkommnisse keine Unterschrift "
    "der Projektleitung"
)
VARIOUS = (
    "Leistungsverzeichnis mit Positionen für Erdarbeiten und Abtrag im Abschnitt",
    "Gutachten über die Tragfähigkeit des Baugrunds an der Südseite",
    "Lageplan mit Nordpfeil und Grenzen der Flurstücke im Maßstab",
    "Rechnung über gelieferte Stahlträger für das Dach der Halle",
    "Protokoll der Besprechung mit dem Auftraggeber über Termine",
    "Angebot für Gerüstbau an der Fassade des Wohnhauses",
    "Mängelanzeige wegen Rissen im Estrich des Kellers",
    "Statische Berechnung der Decke über dem Erdgeschoss",
    "Bescheid der Behörde zur Genehmigung des Vorhabens",
    "Schreiben an die Versicherung wegen eines Wasserschadens",
)


def rules(**read) -> series_rule.SeriesRule:
    """Rules from the defaults of the registry; `read` replaces single values under `read.`."""
    values = {key: entry.default for key, entry in registry.ENTRIES.items()}
    values.update({f"read.{name}": value for name, value in read.items()})
    return series_rule.SeriesRule.disabled(
        values.__getitem__, text_extensions=TEXT_EXTENSIONS, archive_extensions=ARCHIVE_EXTENSIONS
    )


def files(*rel_paths: str, date: datetime = DAY) -> list[series_rule.File]:
    return [series_rule.File(rel_path=rel_path, date=date) for rel_path in rel_paths]


def equal(rel_path: str) -> str:
    """Similar content: the same form, only the numbers differ."""
    return f"{FORM} Nummer {len(rel_path)} vom {abs(hash(rel_path)) % 1000}"


def different(rel_path: str) -> str:
    """Different content: a different text per file."""
    return VARIOUS[sum(map(ord, rel_path)) % len(VARIOUS)]


def without_text(rel_path: str) -> None:
    return None


def ingest(
    items: list[series_rule.File], text=equal, r: series_rule.SeriesRule | None = None
) -> tuple[series_rule.Proposal, series_rule.Result]:
    """Both steps: form candidates, "read" the sample, decide."""
    proposal = series_rule.proposal(items, r or rules())
    return proposal, series_rule.decide(
        proposal, {rel_path: text(rel_path) for rel_path in proposal.too_read}
    )


def all_rel_paths(result: series_rule.Result) -> list[str]:
    rel_paths = [member for series in result.series_list for member in series.members]
    for part in (result.single, result.mails, result.without_text, result.archives):
        rel_paths += part
    return rel_paths + list(result.outlier)


def each_exact_once(items: list[series_rule.File], result: series_rule.Result) -> None:
    rel_paths = all_rel_paths(result)
    assert sorted(rel_paths) == sorted(file.rel_path for file in items)
    assert len(rel_paths) == len(set(rel_paths))


# --- Name patterns --------------------------------------------------------------------------


def test_pattern_btb():
    assert series_rule.pattern("BTB_06.10.2026.pdf") == "btb_#.#.#.pdf"


def test_pattern_boring_raw_data_with_pile_id_equal():
    assert series_rule.pattern("00001_K-12_2024-10-15.fdl") == series_rule.pattern(
        "00002_K34_2024-10-16.fdl"
    )
    assert series_rule.pattern("00001_K-12_2024.fdl") == "#_#_#.fdl"


def test_pattern_id_with_dot_and_hyphen_equal():
    assert series_rule.pattern("T-94.1.pdf") == "#.#.pdf"
    assert series_rule.pattern("T132.1.pdf") == "#.#.pdf"


def test_pattern_case_insensitive_and_extension_belongs_to_it():
    assert series_rule.pattern("IMG_1000.JPG") == series_rule.pattern("img_2000.jpg") == "img_#.jpg"
    assert series_rule.pattern("IMG_1000.jpg") != series_rule.pattern("IMG_1000.pdf")


def test_pattern_with_casefold_as_in_the_recording():
    """Golden Master: `QB-27-519_Fußleiste_K047.pdf` yields `#-#_fussleiste_#.pdf`."""
    assert series_rule.pattern("QB-27-519_Fußleiste_K047.pdf") == "#-#_fussleiste_#.pdf"
    assert series_rule.pattern("STRASSE_1.pdf") == series_rule.pattern("Straße_2.pdf")


def test_pattern_long_words_stay():
    assert series_rule.pattern("Bautagebericht KW 12.pdf") == "bautagebericht #.pdf"
    assert (
        series_rule.pattern("Messprotokolle_Rest_12.03.2026_4.jpg")
        == "messprotokolle_rest_#.#.#_#.jpg"
    )


def test_pattern_prefix_only_before_a_number():
    # Two letters before a number belong to the number, otherwise they stay.
    assert series_rule.pattern("HUO_5_SP_BW_FU_002_V_0.pdf") == "huo_#_sp_bw_#_#.pdf"
    assert series_rule.pattern("DJI_20250402_0001_D.JPG") == "dji_#_#_d.jpg"
    assert series_rule.pattern("WhatsApp Bild 2025-06-26 um 10.11.12_ab12.jpg") == (
        "whatsapp bild #-#-# #.#.#_#.jpg"
    )


def test_pattern_separators_merged_and_removed_at_the_end():
    assert series_rule.pattern("BTB__01 .pdf") == "btb_#.pdf"
    assert series_rule.pattern("Plan (3).pdf") == "plan #.pdf"
    assert series_rule.pattern("Liste-_-7-.txt") == "liste-#.txt"


def test_pattern_without_extension():
    assert series_rule.pattern("README_2") == "readme_#"


# --- Date and number folders ----------------------------------------------------------------


def test_pool_date_folder_goes_to_the_parent():
    assert series_rule.collection_folder("Messwerte Original/2024.10.15") == "Messwerte Original"


def test_pool_numbered_folder_stays():
    assert series_rule.collection_folder("X/10. Unterlagen") == "X/10. Unterlagen"
    assert series_rule.collection_folder("10. Protokolle") == "10. Protokolle"
    assert series_rule.collection_folder("1. AR") == "1. AR"


def test_pool_recursive_whole_subtree():
    assert series_rule.collection_folder("Plaene/2025.04/Teil A") == "Plaene"
    assert series_rule.collection_folder("2025") == "2025"
    assert series_rule.collection_folder("") == ""


@pytest.mark.parametrize(
    ("folder", "counts_toward"),
    [
        ("2024/Buchhaltung", "2024/Buchhaltung"),
        ("FY 2024", "FY 2024"),
        ("2024_alt", "2024_alt"),
        ("2024-25", "2024-25"),
        ("2024-2025", "2024-2025"),
        ("1999-00", "1999-00"),
        ("2011-12", "2011-12"),
        ("Buchhaltung/2026/01_Eingang/2026-03", "Buchhaltung/2026/01_Eingang"),
        ("Eingang/2025/2025-03-12", "Eingang/2025"),
        ("A/2024-12", "A"),
        ("A/2024.10.15", "A"),
        ("A/190104", "A"),
        ("A/KW 12", "A"),
        ("A/FY24", "A"),
        ("A/24-25", "A"),
        ("A/1899", "A"),
        ("A/2100", "A"),
    ],
)
def test_year_folder_is_an_ordinary_folder(folder, counts_toward):
    assert series_rule.collection_folder(folder) == counts_toward


def test_two_years_give_two_series():
    items = files(
        *(f"{year}/Buchhaltung/BWA_{i:02}.pdf" for year in (2023, 2024) for i in range(12))
    )
    _, result = ingest(items)
    assert [(series.rel_path, series.count) for series in result.series_list] == [
        ("2023/Buchhaltung", 12),
        ("2024/Buchhaltung", 12),
    ]
    each_exact_once(items, result)


def test_a_document_next_to_a_year_series_is_no_outlier():
    items = files(
        *(f"2024/Buchhaltung/BWA_{i:02}.pdf" for i in range(12)), "2024/Bescheide/Bescheid.txt"
    )
    _, result = ingest(items)
    assert len(result.series_list) == 1
    assert result.outlier == () and result.single == ("2024/Bescheide/Bescheid.txt",)


def test_switch_off_gives_no_series_and_no_outlier():
    items = files(
        *(f"Messdaten/Mess_{i:02}.pdf" for i in range(20)),
        *(f"Bilder/IMG_{i:02}.jpg" for i in range(20)),  # no text reader: a series without sample
        "Messdaten/AW Termin.msg",
    )
    proposal, result = ingest(items, r=rules(series_enabled=False))
    assert proposal.too_read == () and result.series_list == () and result.outlier == ()
    assert len(result.single) == len(result.without_text) == 20
    assert result.mails == ("Messdaten/AW Termin.msg",)
    each_exact_once(items, result)


def test_pool_only_folders_that_are_almost_all_digits():
    for name in ("KW 12", "T100", "2024-10-15 BT", "2024.10.15"):
        assert series_rule.collection_folder(f"Bilder/{name}") == "Bilder", name


def test_pool_named_folders_with_date_stay():
    for name in ("Neue Unterlagen 12.06.2025", "Objekt 10_Nordseite", "Fotos"):
        assert series_rule.collection_folder(f"A/{name}") == f"A/{name}", name


def test_pool_limits_named():
    assert series_rule.LARGEST_REMAINDER == 1
    assert series_rule.LARGEST_LETTERS == 3
    assert series_rule.collection_folder("A/ABC 12") == "A"  # three letters
    assert series_rule.collection_folder("A/ABCD 12") == "A/ABCD 12"  # four
    assert series_rule.collection_folder("A/KW 12 BT") == "A/KW 12 BT"  # two remainder pieces


def test_pool_letters_count_only_in_the_remainder_piece():
    """ "at most one remainder piece with at most 3 letters" — letters in a piece
    with a digit do not count (Golden Master: `QRSTabc120-45,00` and
    `Feld14_26.05.2026` belong to the folder above)."""
    for name in ("QRSTabc120-45,00", "Feld14_26.05.2026", "Abschnitt2"):
        assert series_rule.collection_folder(f"A/{name}") == "A", name
    for name in ("QR160-45,00 inkl. Zubehör", "0001_input", "17 Einzelmessungen"):
        assert series_rule.collection_folder(f"A/{name}") == f"A/{name}", name


def test_pool_separators_of_both_kinds():
    assert series_rule.collection_folder("Messwerte\\2024.10.15") == "Messwerte"


# --- Thresholds and exclusions --------------------------------------------------------------


def test_a1_series_pooled_across_date_folders():
    items = files(
        *(f"Messwerte Original/2024.10.15/0000{i}_K-{i}_2024.fdl" for i in range(1, 5)),
        *(f"Messwerte Original/2024.10.16/0000{i}_K-{i}_2024.fdl" for i in range(5, 9)),
    )
    _, result = ingest(items)
    (series,) = result.series_list
    assert (series.rel_path, series.count, series.without_text) == ("Messwerte Original", 8, True)
    each_exact_once(items, result)


def test_a2_numbered_subfolder_is_not_pooled():
    items = files(
        *(f"X/10. Unterlagen/Blatt_{i}.pdf" for i in range(4)),
        *(f"X/Blatt_{i}.pdf" for i in range(4)),
    )
    proposal, result = ingest(items)
    assert result.series_list == () and proposal.too_read == ()
    assert len(result.single) == 8


def test_a3_btb_eight_is_a_series():
    items = files(*(f"Allgemein/BTB_0{i}.10.2026.pdf" for i in range(1, 9)))
    _, result = ingest(items)
    (series,) = result.series_list
    assert (series.rel_path, series.pattern, series.extension, series.count) == (
        "Allgemein",
        "btb_#.#.#.pdf",
        "pdf",
        8,
    )
    assert result.single == ()


def test_a4_btb_seven_is_not_a_series():
    items = files(*(f"Allgemein/BTB_0{i}.10.2026.pdf" for i in range(1, 8)))
    proposal, result = ingest(items)
    assert result.series_list == () and proposal.too_read == ()
    assert len(result.single) == 7


def test_a5_btb_three_in_a_series_folder_is_a_series():
    items = files(*(f"10. Protokolle/a. Tagesberichte/BTB_0{i}.10.2026.pdf" for i in (1, 2, 3)))
    _, result = ingest(items, r=rules(series_folder=["protokoll"]))
    (series,) = result.series_list
    assert series.count == 3


def test_a6_series_file_word_lowers_the_threshold():
    items = files(*(f"Daten/0000{i}_K-{i}_2024.fdl" for i in range(3)))
    _, result = ingest(items, r=rules(series_file_word=["fdl"]))
    (series,) = result.series_list
    assert series.count == 3
    _, without_word = ingest(items)
    assert without_word.series_list == ()


def test_a7_200_mails_never_a_series():
    items = files(*(f"Post/AW: Bautagebericht KW 12 ({i}).msg" for i in range(200)))
    proposal, result = ingest(items)
    assert result.series_list == () and proposal.too_read == ()
    assert len(result.mails) == 200


def test_a8_eml_is_mail():
    items = files(*(f"Post/Nachricht_{i}.eml" for i in range(10)))
    _, result = ingest(items)
    assert len(result.mails) == 10 and result.without_text == () and result.series_list == ()


def test_a9_never_series_file_word():
    items = files(*(f"Allgemein/Nachtrag_{i:02}.pdf" for i in range(10)))
    proposal, result = ingest(items, r=rules(never_series_file_word=["nachtrag"]))
    assert result.series_list == () and proposal.too_read == ()
    assert len(result.single) == 10


@pytest.mark.parametrize(("listed", "server"), [("NFC", "NFD"), ("NFD", "NFC")])
def test_words_hit_the_other_unicode_form(listed, server):
    word = [unicodedata.normalize(listed, "prüfung")]
    name = unicodedata.normalize(server, "Prüfung")
    in_folder = files(*(f"{name}/Blatt_{i:02}.pdf" for i in range(10)))
    in_name = files(*(f"Allgemein/{name}_{i:02}.pdf" for i in range(10)))
    assert ingest(in_folder, r=rules(always_ingest=word))[1].series_list == ()
    assert ingest(in_name, r=rules(never_series_file_word=word))[1].series_list == ()
    for items, setting in ((in_folder, "series_folder"), (in_name, "series_file_word")):
        (series,) = ingest(items[:3], r=rules(**{setting: word}))[1].series_list
        assert series.members == tuple(file.rel_path for file in items[:3])


def test_a10_always_ingest_folder_everything_single_and_inherits():
    items = files(
        *(f"8. Vertrag/Anlagen/Mess_{i:02}.pdf" for i in range(20)),
        "8. Vertrag/Anlagen/AW Termin.msg",
    )
    _, result = ingest(items, r=rules(always_ingest=["vertrag"]))
    assert result.series_list == () and result.outlier == ()
    assert len(result.single) == 20 and result.mails == ("8. Vertrag/Anlagen/AW Termin.msg",)


def test_a11_always_ingest_beats_series_folder():
    items = files(*(f"8. Vertrag/Protokolle/BTB_{i}.pdf" for i in range(5)))
    r = rules(always_ingest=["vertrag"], series_folder=["protokoll"])
    _, result = ingest(items, r=r)
    assert result.series_list == () and len(result.single) == 5


def test_a12_mail_between_boring_pdfs_is_an_outlier():
    items = files(*(f"Messdaten/Mess_{i:02}.pdf" for i in range(20)), "Messdaten/AW Termin.msg")
    _, result = ingest(items)
    (series,) = result.series_list
    assert series.count == 20
    assert result.mails == ()
    assert result.outlier == ("Messdaten/AW Termin.msg",)
    assert wording.text(series_rule.REMARK_OUTLIER) == "einzelne Datei neben einer Serie"
    each_exact_once(items, result)


def test_a13_no_outlier_without_a_majority():
    items = files(
        *(f"Gemischt/Mess_{i:02}.pdf" for i in range(8)),
        *(f"Gemischt/Brief {b}.docx" for b in "abcdefghij"),
    )
    _, result = ingest(items)
    (series,) = result.series_list
    assert series.count == 8
    assert result.outlier == () and len(result.single) == 10


def test_archives_form_no_series():
    items = files(*(f"Plaene/Plan_{i:02}.zip" for i in range(12)))
    proposal, result = ingest(items)
    assert result.series_list == () and proposal.candidates == ()
    assert len(result.archives) == 12


# --- Sample and similarity ------------------------------------------------------------------


def test_sample_first_middle_last_by_name():
    rel_paths = [f"B/BTB_{i:02}.pdf" for i in range(1, 9)]
    proposal = series_rule.proposal(files(*reversed(rel_paths)), rules())
    (candidate,) = proposal.candidates
    assert candidate.sample == ("B/BTB_01.pdf", "B/BTB_05.pdf", "B/BTB_08.pdf")
    assert proposal.too_read == candidate.sample


def test_sample_equal_is_a_series():
    items = files(*(f"B/BTB_{i:02}.pdf" for i in range(10)))
    _, result = ingest(items)
    (series,) = result.series_list
    assert series.similar == pytest.approx(1.0)
    assert series.remark is None and series.without_text is False and series.via_term is False


def test_a14_sample_different_no_series():
    items = files(*(f"B/BTB_{i:02}.10.2026.pdf" for i in range(10)))
    _, result = ingest(items, text=different)
    assert result.series_list == () and len(result.single) == 10
    (reject,) = result.reject
    assert (reject.rel_path, reject.pattern, reject.count) == ("B", "btb_#.#.#.pdf", 10)
    assert reject.similar < 0.6


def test_a15_sample_without_text_series_with_note():
    items = files(*(f"B/BTB_{i:02}.pdf" for i in range(10)))
    _, result = ingest(items, text=without_text)
    (series,) = result.series_list
    assert series.count == 10
    assert wording.text(series.remark) == "Stichprobe ohne Text" and series.similar is None
    assert series.without_text is False


def test_sample_partly_with_text():
    items = files(*(f"B/BTB_{i:02}.pdf" for i in range(10)))
    _, result = ingest(items, text=lambda rel_path: FORM if rel_path.endswith("00.pdf") else "")
    (series,) = result.series_list
    assert (
        wording.text(series.remark) == "Stichprobe nur teilweise mit Text"
        and series.similar is None
    )


def test_similarity_measure_pinned_down():
    assert series_rule.WINDOW == 3
    assert series_rule.similar(["eins zwei drei vier", "eins zwei drei fuenf"]) == pytest.approx(
        1 / 3
    )
    # Digits do not count.
    assert series_rule.similar(["Bericht 12 vom Tag", "Bericht 7 vom Tag 2026"]) == 1.0
    # Fewer than two texts give nothing.
    assert series_rule.similar(["nur ein Text hier", None, "", "123 456"]) is None
    # The most dissimilar pair is decisive.
    three = ["a b c d", "a b c d", "x y z w"]
    assert series_rule.similar(three) == 0.0
    r = rules()
    assert (r.sample, r.similar) == (3, 0.6)


def test_sample_and_threshold_from_the_config():
    rel_paths = [f"B/BTB_{i:02}.pdf" for i in range(1, 10)]
    proposal = series_rule.proposal(files(*rel_paths), rules(series_sample=5))
    (candidate,) = proposal.candidates
    assert candidate.sample == tuple(f"B/BTB_{i:02}.pdf" for i in (1, 3, 5, 7, 9))
    # Threshold 0 lets nothing be rejected.
    _, result = ingest(files(*rel_paths), text=different, r=rules(series_similar=0))
    assert len(result.series_list) == 1 and result.reject == ()


def test_sample_larger_than_group_takes_all_once():
    rel_paths = [f"P/C_{i}.pdf" for i in range(3)]
    r = rules(series_folder=["p"], series_sample=5)
    (candidate,) = series_rule.proposal(files(*rel_paths), r).candidates
    assert candidate.sample == tuple(rel_paths)


def test_a16_mail_extensions_from_the_config():
    items = files(*(f"Post/m_{i}.mbox" for i in range(10)))
    _, result = ingest(items, r=rules(mail_extensions=["msg", "eml", "mbox"]))
    assert result.series_list == () and len(result.mails) == 10
    _, without_mbox = ingest(items)
    assert len(without_mbox.series_list) == 1


# --- Terms ----------------------------------------------------------------------------------


def test_a17_term_in_the_series_folder_makes_forms_a_series():
    items = files(*(f"Protokolle/C_{i}.pdf" for i in range(4)))
    _, result = ingest(items, text=different, r=rules(series_folder=["protokoll"]))
    (series,) = result.series_list
    assert (series.count, series.via_term, series.term) == (4, True, "protokoll")
    assert series.similar < 0.6 and len(series.sample) == 3


def test_a18_term_in_the_parent_folder_applies():
    items = files(*(f"Protokolle/Messwerte/C_{i}.pdf" for i in range(4)))
    _, result = ingest(items, text=different, r=rules(series_folder=["protokoll"]))
    (series,) = result.series_list
    assert (series.rel_path, series.term) == ("Protokolle/Messwerte", "protokoll")


def test_equal_forms_need_no_term_note():
    items = files(*(f"Protokolle/C_{i}.pdf" for i in range(4)))
    _, result = ingest(items, r=rules(series_folder=["protokoll"]))
    (series,) = result.series_list
    assert series.via_term is False and series.term is None and series.remark is None


def test_a19_without_a_hint_the_sample_decides():
    items = files(*(f"Sonst/C_{i}.pdf" for i in range(10)))
    _, result = ingest(items, text=different, r=rules(series_folder=["protokoll"]))
    assert result.series_list == () and len(result.single) == 10
    assert len(result.reject) == 1


def test_a20_term_in_the_file_name_makes_a_series():
    items = files(*(f"Sonst/xfdl_{i}.pdf" for i in range(4)))
    _, result = ingest(items, text=different, r=rules(series_file_word=["fdl"]))
    (series,) = result.series_list
    assert (series.count, series.term) == (4, "fdl")


def test_a21_term_from_the_threshold_series_folder_not_below():
    items = files("Protokolle/C_1.pdf", "Protokolle/C_2.pdf")
    proposal, result = ingest(items, r=rules(series_folder=["protokoll"]))
    assert result.series_list == () and proposal.too_read == ()
    assert len(result.single) == 2


def test_a22_term_in_the_always_ingest_folder_no_series():
    items = files(*(f"8. Vertrag/Protokolle/C_{i}.pdf" for i in range(6)))
    r = rules(always_ingest=["vertrag"], series_folder=["protokoll"])
    _, result = ingest(items, r=r)
    assert result.series_list == () and len(result.single) == 6


def test_a23_term_beats_never_series_word_does_not():
    items = files(*(f"Protokolle/Nachtrag_{i}.pdf" for i in range(6)))
    r = rules(series_folder=["protokoll"], never_series_file_word=["nachtrag"])
    _, result = ingest(items, r=r)
    assert result.series_list == () and len(result.single) == 6


def test_a24_term_series_without_text_stays_with_note():
    items = files(*(f"Protokolle/C_{i}.pdf" for i in range(4)))
    _, result = ingest(items, text=without_text, r=rules(series_folder=["protokoll"]))
    (series,) = result.series_list
    assert wording.text(series.remark) == "Stichprobe ohne Text"
    assert series.via_term is False and series.term is None


# --- Without text and outliers --------------------------------------------------------------


def test_a25_plans_next_to_series_without_text_no_outliers():
    items = files(
        *(f"Plaene/Plan_{i:02}.dwg" for i in range(10)),
        *(f"Plaene/Detail {b}.pdf" for b in "abc"),
    )
    proposal, result = ingest(items)
    (series,) = result.series_list
    assert series.without_text is True and series.sample == () and proposal.too_read == ()
    assert result.outlier == () and len(result.single) == 3


def test_a26_plans_next_to_series_sample_without_text_no_outliers():
    items = files(
        *(f"Plaene/BTB_{i:02}.pdf" for i in range(10)),
        *(f"Plaene/Detail {b}.pdf" for b in "abc"),
    )
    _, result = ingest(items, text=without_text)
    (series,) = result.series_list
    assert wording.text(series.remark) == "Stichprobe ohne Text"
    assert result.outlier == () and len(result.single) == 3


def test_outlier_next_to_series_with_partial_text_also_without_text():
    items = files(
        *(f"Plaene/HUO_5_SP_BW_FU_{i:03}_V_0.pdf" for i in range(8)),
        "Plaene/Merkblatt.pdf",
        "Plaene/Ansicht.dwg",
    )
    _, result = ingest(items, text=lambda rel_path: FORM if "000" in rel_path else None)
    (series,) = result.series_list
    assert wording.text(series.remark) == "Stichprobe nur teilweise mit Text"
    assert result.outlier == ("Plaene/Merkblatt.pdf", "Plaene/Ansicht.dwg")
    assert result.single == () and result.without_text == ()


def test_a27_img_fifty_series_without_text():
    items = files(*(f"13. Ortsbilder/IMG_{1000 + i}.jpg" for i in range(50)))
    _, result = ingest(items)
    (series,) = result.series_list
    assert series.without_text is True and series.count == 50
    assert result.without_text == ()


def test_a28_mixed_images_single_without_text():
    names = ("Abschnitt.jpg", "Ansicht Nord.jpg", "DSC_0001.JPG", "Kran.png", "Panorama.heic")
    items = files(*names)
    _, result = ingest(items)
    assert result.series_list == () and result.without_text == names


def test_a29_images_in_always_ingest_folder_without_text_with_names():
    items = files(*(f"8. Vertrag/IMG_{i}.jpg" for i in range(20)))
    _, result = ingest(items, r=rules(always_ingest=["vertrag"]))
    assert result.series_list == ()
    assert result.without_text == tuple(f"8. Vertrag/IMG_{i}.jpg" for i in range(20))


def test_has_text_extractor_comes_from_the_caller():
    r = rules()
    assert r.with_text("pdf") and r.with_text("PDF") and r.with_text(".d81")
    assert not r.with_text("jpg") and not r.with_text("")


# --- What a series names --------------------------------------------------------------------


def test_a30_series_carries_period_examples_members():
    items = [
        series_rule.File(rel_path=f"B/BTB_{i:02}.pdf", date=datetime(2026, i, 15, 10, 0))
        for i in range(1, 9)
    ]
    _, result = ingest(items)
    (series,) = result.series_list
    assert series.period == series_rule.Period(from_=date(2026, 1, 15), until=date(2026, 8, 15))
    assert series.example == ("BTB_01.pdf", "BTB_05.pdf", "BTB_08.pdf")
    assert series.members == tuple(f"B/BTB_{i:02}.pdf" for i in range(1, 9))
    assert series.sample == ("B/BTB_01.pdf", "B/BTB_05.pdf", "B/BTB_08.pdf")


def test_a31_every_file_exactly_once():
    items = files(
        *(f"Allgemein/BTB_{i:02}.pdf" for i in range(9)),
        *(f"Post/Mail {b}.msg" for b in "abc"),
        "Bild.jpg",
        "Brief.docx",
        "Messdaten/AW Termin.msg",
        *(f"Messdaten/Mess_{i:02}.pdf" for i in range(10)),
        "Archiv.zip",
    )
    _, result = ingest(items)
    each_exact_once(items, result)
    assert len(result.series_list) == 2 and len(result.mails) == 3
    assert result.outlier == ("Messdaten/AW Termin.msg",)


def test_result_knows_only_its_fields():
    _, result = ingest(files("Brief.docx"))
    with pytest.raises(AttributeError):
        result.series = ()  # typo
    with pytest.raises(TypeError):
        series_rule.Result(series=())


def test_two_step_candidates_then_decide():
    items = files(*(f"B/BTB_{i:02}.pdf" for i in range(10)))
    proposal = series_rule.proposal(items, rules())
    (candidate,) = proposal.candidates
    assert len(candidate.members) == 10 and len(proposal.too_read) == 3
    with pytest.raises(ValueError, match="Sample texts missing: .*BTB_00"):
        series_rule.decide(proposal, {})


def test_series_only_sample_read_nothing_twice():
    items = files(
        *(f"A/BTB_{i:02}.pdf" for i in range(10)),
        *(f"B/BTB_{i:02}.pdf" for i in range(10)),
    )
    proposal = series_rule.proposal(items, rules())
    assert len(proposal.too_read) == len(set(proposal.too_read)) == 6


def test_manifest_entry_has_the_fields_of_the_manifest():
    fields = {field.name for field in dataclasses.fields(series_rule.Series)}
    manifest_fields = {field.name for field in dataclasses.fields(manifest.Series)}
    assert fields - manifest_fields == {"members", "term"}
    assert manifest_fields <= fields
    reject = {field.name for field in dataclasses.fields(series_rule.Reject)}
    assert reject - {field.name for field in dataclasses.fields(manifest.SeriesReject)} == {"count"}


@pytest.mark.parametrize(
    ("language", "texts"),
    [
        (
            "en",
            ("sample without text", "sample only partly has text", "single file next to a series"),
        ),
        (
            "es",
            (
                "muestra sin texto",
                "muestra solo parcialmente con texto",
                "archivo suelto junto a una serie",
            ),
        ),
    ],
)
def test_remarks_are_wording_keys_in_the_set_language(language, texts):
    """The rule names keys, never a German text; the text comes from the language file."""
    keys = (series_rule.REMARK_WITHOUT_TEXT, series_rule.REMARK_PARTIAL, series_rule.REMARK_OUTLIER)
    wording.use(language)
    assert tuple(wording.text(key) for key in keys) == texts
