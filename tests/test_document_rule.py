"""Tests of `rules.document_rule`: phase, core documents, own work, logs and images, number of
documents.

The rule reads nothing; paths, data and "with text" come with the lines of the manifest.
"""

import unicodedata
from datetime import datetime

import pytest

from vbkb import domain
from vbkb.config import registry
from vbkb.rules import document_rule

DAY = datetime(2026, 3, 1, 9, 0, 0)

PHASES = [
    {"abbreviation": "A", "words": ["angebot"]},
    {"abbreviation": "A→P", "words": ["auftrag"]},
    {"abbreviation": "P", "words": ["ausfuehrung", "projekt"]},
    {"abbreviation": "V", "words": ["vertrag"]},
]


def document(rel_path: str, *, day: int = 1, checksum: str | None = None, **further):
    return entry(
        rel_path,
        checksum=checksum or f"p-{rel_path}",
        **{
            "date": datetime(2026, 3, day, 9, 0, 0),
            "text_source": "text",
            "with_text": True,
            **further,
        },
    )


def entry(rel_path: str, **further) -> domain.ManifestEntry:
    name = rel_path.rpartition("/")[2]
    return domain.ManifestEntry(
        rel_path=rel_path,
        name=name,
        extension=name.rpartition(".")[2],
        size=10,
        kind="text-pdf",
        **{"date": DAY, "checksum": "0" * 64, **further},
    )


# --- Phase ----------------------------------------------------------------------------------


def test_phase_hint():
    assert document_rule.phase("1. Angebot/LV.pdf", PHASES) == "A"
    assert document_rule.phase("Auftragsschreiben.pdf", PHASES) == "A→P"
    assert document_rule.phase("3. Ausfuehrung/Plan.pdf", PHASES) == "P"
    assert document_rule.phase("8. Vertrag/Anlagen/x.pdf", PHASES) == "V"
    assert document_rule.phase("Allgemein/Brief.pdf", PHASES) is None
    # The first matching phase of the list wins; case ignored, no word boundaries.
    assert document_rule.phase("ANGEBOT zum VERTRAG.pdf", PHASES) == "A"
    assert document_rule.phase("Nachtragsangebote/x.pdf", PHASES) == "A"
    assert document_rule.phase("x.pdf", []) is None


def test_a58_phases_setting():
    phases = [{"abbreviation": "X", "words": ["ROHBAU"]}]
    assert document_rule.phase("Bau/Rohbau/Bericht.pdf", phases) == "X"
    assert document_rule.phase("1. Angebot/Bericht.pdf", phases) is None


def test_phase_without_abbreviation_or_words_does_not_count():
    phases = [{"abbreviation": "", "words": ["bau"]}, {"abbreviation": "B", "words": ["", " "]}]
    assert document_rule.phase("Bau/x.pdf", phases) is None


# --- Core documents -------------------------------------------------------------------------


def test_term_in_the_file_name_counts():
    (core,) = document_rule.core_documents([document("Allgemein/Bauvertrag.pdf")], ["vertrag"])
    assert (core.rel_path, core.term, core.rank) == ("Allgemein/Bauvertrag.pdf", "vertrag", 0)


def test_immediate_folder_yes_parent_folder_no():
    documents = [
        document("Vertrag/Anlage.pdf"),
        document("Vertrag/Unterlagen/Brief.pdf"),
        document("Vertrag\\Anlage 2.pdf"),
    ]
    cores = document_rule.core_documents(documents, ["vertrag"])
    assert [core.rel_path for core in cores] == ["Vertrag/Anlage.pdf", "Vertrag\\Anlage 2.pdf"]


def test_case_ignored():
    cores = document_rule.core_documents([document("LEISTUNGSVERZEICHNIS.PDF")], ["Leistungs"])
    assert len(cores) == 1


def test_ranking_by_term_then_newest_first():
    documents = [
        document("Protokoll alt.pdf", day=1),
        document("Vertrag.pdf", day=2),
        document("Protokoll neu.pdf", day=5),
        document("Vertrag und Protokoll.pdf", day=9),
    ]
    cores = document_rule.core_documents(documents, ["vertrag", "protokoll"])
    assert [(core.rel_path, core.rank) for core in cores] == [
        ("Vertrag und Protokoll.pdf", 0),
        ("Vertrag.pdf", 0),
        ("Protokoll neu.pdf", 1),
        ("Protokoll alt.pdf", 1),
    ]


def test_without_text_and_series_drop_out():
    documents = [
        document("Vertrag Scan.pdf", with_text=False),
        document("Vertraege/Vertrag_01.pdf", series="Vertraege"),
        document("Vertrag.pdf"),
    ]
    cores = document_rule.core_documents(documents, ["vertrag"])
    assert [core.rel_path for core in cores] == ["Vertrag.pdf"]


def test_mail_with_text_counts_empty_ones_do_not():
    assert document_rule.has_text("Sehr geehrte Damen und Herren")
    assert not document_rule.has_text(" \n ")
    assert not document_rule.has_text(None)
    documents = [
        document("Post/AW Vertrag.msg", with_text=document_rule.has_text("Anbei der Vertrag")),
        document("Post/Vertrag leer.msg", with_text=document_rule.has_text("")),
    ]
    cores = document_rule.core_documents(documents, ["vertrag"])
    assert [core.rel_path for core in cores] == ["Post/AW Vertrag.msg"]


def test_same_checksum_only_once():
    documents = [
        document("Alt/Vertrag.pdf", day=1, checksum="equal"),
        document("Neu/Vertrag Kopie.pdf", day=7, checksum="equal"),
        document("Vertrag anders.pdf", day=3),
    ]
    cores = document_rule.core_documents(documents, ["vertrag"])
    assert [core.rel_path for core in cores] == ["Neu/Vertrag Kopie.pdf", "Vertrag anders.pdf"]


def test_core_documents_mail_counts_by_its_send_date():
    sent = datetime(2026, 3, 9, 8, 0, 0)
    documents = [
        document("Vertrag.pdf", day=5),
        document("Vertrag.msg", day=1, date_mail=sent),
    ]
    terms = ["vertrag"]
    cores = document_rule.core_documents(documents, terms)
    assert [(core.rel_path, core.date.day) for core in cores] == [
        ("Vertrag.msg", 9),
        ("Vertrag.pdf", 5),
    ]
    assert document_rule.newest_open(documents, terms, []) == "2026-03-09"
    assert document_rule.newest_open(documents, terms, ["p-Vertrag.msg"]) == "2026-03-05"
    assert document_rule.newest_open(documents, terms, ["p-Vertrag.msg", "p-Vertrag.pdf"]) is None


def test_core_documents_only_counted_files():
    """The term stands only in the path of a copy in the archive, which does not count beside the
    loose file; a content that lies only in the archive does."""
    documents = [
        document("Brief.pdf", checksum="equal"),
        document("Paket.zip › Vertrag.pdf", checksum="equal", archive="Paket.zip"),
        document("Paket.zip › Vertrag 2.pdf", archive="Paket.zip"),
    ]
    cores = document_rule.core_documents(documents, ["vertrag"])
    assert [core.rel_path for core in cores] == ["Paket.zip › Vertrag 2.pdf"]


def test_unreadable_loose_file_has_no_text_even_if_a_copy_was_read():
    unread = {"with_text": False, "text_source": None}
    copy = document("Paket.zip › Vertrag.pdf", checksum="equal", archive="Paket.zip")
    documents = [
        document("Vertrag.pdf", checksum="equal", **unread),
        copy,
        document("Vertrag leer.pdf", with_text=False),
        document("Vertrag/Bild.jpg", with_text=False),
        document("Vertrag/Brief.pdf"),
    ]
    assert document_rule.texts(documents) == {"p-Vertrag/Brief.pdf"}
    assert [d.rel_path for d in document_rule.documents(documents)] == ["Vertrag/Brief.pdf"]
    cores = document_rule.core_documents(documents, ["vertrag"])
    assert [core.rel_path for core in cores] == ["Vertrag/Brief.pdf"]
    # An unread copy in a series or in another archive takes nothing away
    series = document("Vertrag/V_01.pdf", checksum="equal", series="Vertrag", **unread)
    other = document("A.zip › Vertrag.pdf", checksum="equal", archive="A.zip", **unread)
    assert document_rule.texts([series, other, copy]) == {"equal"}


def test_documents_once_per_content_without_series():
    documents = [
        document("Alt/Brief.pdf", checksum="equal"),
        document("Neu/Brief.pdf", checksum="equal"),
        document("Serie/S_01.pdf", series="Serie"),
    ]
    assert document_rule.documents(documents) == (documents[0],)


def test_empty_term_list_no_core_documents():
    assert document_rule.core_documents([document("Vertrag.pdf")], []) == ()
    assert document_rule.core_documents([document("Vertrag.pdf")], ["", "  "]) == ()


def test_without_terms_no_session_occasion():
    default = registry.ENTRIES["read.core_documents"].default
    assert document_rule.core_documents([document("Vertrag.pdf")], default) == ()


# --- Own work -------------------------------------------------------------------------------


def test_skips_own_work_folder_also_nested():
    own = dict(folder="~ _", files="", extensions=[])
    assert document_rule.own_tasks("Unterlagen/2025/~ _Kalkulation/LV.pdf", **own)
    assert document_rule.own_tasks("~ _Kalkulation/LV.pdf", **own)
    assert not document_rule.own_tasks("Unterlagen/Kalkulation ~ _/LV.pdf", **own)
    assert not document_rule.own_tasks("~ _Notiz.pdf", **own)  # file, not a folder


def test_skips_calculation_workbook_and_generated_offer():
    own = dict(folder="", files="Kalkulation", extensions=["x83", ".P83"])
    assert document_rule.own_tasks("Angebot/KALKULATION 2025.xlsx", **own)
    assert document_rule.own_tasks("Angebot/Angebot.p83", **own)
    assert not document_rule.own_tasks("Angebot/LV Kalkulation.xlsx", **own)
    assert not document_rule.own_tasks("Angebot/Brief.pdf", **own)


def test_own_work_extensions_setting():
    own = dict(folder="", files="", extensions=["pdf"])
    assert document_rule.own_tasks("Brief.PDF", **own)
    assert not document_rule.own_tasks("Brief.docx", **own)


def test_without_own_work_nothing_is_own():
    assert not document_rule.own_tasks("~ _x/a.pdf", folder="", files="", extensions=[])


# --- Logs and images ------------------------------------------------------------------------


def test_a10_folder_fotos_counts_as_images():
    names = ["Fotos", "Fotodokumentation"]
    assert document_rule.is_image("Fotos/IMG_1.jpg", names)
    assert document_rule.is_image("B-II Akte\\Fotodokumentation\\IMG_2.jpg", names)
    assert document_rule.is_image("fotos/IMG_3.jpg", names)


def test_a11_fotos_as_part_of_a_name_does_not_count():
    assert not document_rule.is_image("Fotosatz Angebot/IMG_1.jpg", ["Fotos"])
    assert not document_rule.is_image("Fotos.jpg", ["Fotos"])  # file name, not a folder


def test_log_folder_word_part_also_further_up():
    words = ["protokoll"]
    assert document_rule.is_log("Messprotokolle/2026/R_1.pdf", words)
    assert document_rule.is_log("Protokolle/R_1.pdf", words)
    assert not document_rule.is_log("Plaene/Protokoll_1.pdf", words)
    assert not document_rule.is_log("Protokolle/R_1.pdf", [])


# --- Unicode form ---------------------------------------------------------------------------


@pytest.mark.parametrize(("listed", "server"), [("NFC", "NFD"), ("NFD", "NFC")])
def test_word_lists_hit_the_other_unicode_form(listed, server):
    word = unicodedata.normalize(listed, "kündigung")
    name = unicodedata.normalize(server, "Kündigung")
    rel_path = f"{name}/{name}.pdf"
    (core,) = document_rule.core_documents([document(rel_path)], [word])
    assert core.rel_path == rel_path  # as on the server: the file is opened with it
    assert document_rule.phase(rel_path, [{"abbreviation": "K", "words": [word]}]) == "K"
    assert document_rule.own_tasks(rel_path, folder=word, files="", extensions=[])
    assert document_rule.own_tasks(rel_path, folder="", files=word, extensions=[])
    assert document_rule.is_log(rel_path, [word])
    assert document_rule.is_image(rel_path, [word])


# --- Number of documents --------------------------------------------------------------------


def test_number_of_documents_single_series_members_and_archive_contents_of_the_index():
    """Golden master (18 contents of `Nachweise.rar` count): what is counted is the
    single files, all series members and every archive content that is in the document index,
    not if it lies loose or was already in an archive before: the least nested copy counts, then
    the first one in the path, also in the same archive (`ABC-D 410 205-3…` before
    `ABC-D_410_205-3…` in the same folder, `Leitung (A)…` before `Leitung (B)…`)."""
    entries = [
        entry("Brief.pdf", checksum="1" * 64),
        entry("B/BTB_01.pdf", series="B", checksum="2" * 64),
        entry("B/BTB_02.pdf", series="B", checksum="3" * 64),
        entry("Plaene.zip", checksum="4" * 64),
        entry("Plaene.zip › Z/Plan.pdf", archive="Plaene.zip", checksum="5" * 64),
        entry("Plaene.zip › Plan.pdf", archive="Plaene.zip", checksum="5" * 64),
        entry("Plaene.zip › Brief.pdf", archive="Plaene.zip", checksum="1" * 64),
        entry("Plaene.zip › Plan_1.pdf", archive="Plaene.zip", checksum="6" * 64),
        entry("Plaene.zip › Plan 1.pdf", archive="Plaene.zip", checksum="6" * 64),
        entry("X/Spaet.zip › Plan.pdf", archive="X/Spaet.zip", checksum="5" * 64),
        entry("A.zip › Innen.zip › Plan.pdf", archive="A.zip › Innen.zip", checksum="5" * 64),
    ]
    assert [e.rel_path for e in document_rule.tally(entries)] == [
        "Brief.pdf",
        "B/BTB_01.pdf",
        "B/BTB_02.pdf",
        "Plaene.zip",
        "Plaene.zip › Plan.pdf",
        "Plaene.zip › Plan 1.pdf",
    ]
    assert document_rule.count_documents(entries) == 6
    # If the content lies loose but without a result (no file line), the archive copy is ignored.
    tally = document_rule.tally(entries, loose={"5" * 64})
    assert [e.rel_path for e in tally] == [
        "Brief.pdf",
        "B/BTB_01.pdf",
        "B/BTB_02.pdf",
        "Plaene.zip",
        "Plaene.zip › Plan 1.pdf",
    ]
    assert document_rule.count_documents(entries, loose={"5" * 64}) == 5


def test_outer_is_the_part_on_the_server():
    assert document_rule.outer("x/a.zip › b.msg › c.pdf") == "x/a.zip"
    assert document_rule.outer("x/a.pdf") == "x/a.pdf"
