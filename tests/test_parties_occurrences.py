"""Tests for `tasks.parties_occurrences`: postcodes with town and mail addresses in the text."""

import dataclasses
from datetime import date, datetime
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.config import settings
from vbkb.storage import manifest
from vbkb.tasks import parties_occurrences as po

DATE = datetime(2030, 3, 4, 10, 20, 30)
POSTAL_CODE_DE = r"\d{5}"

LETTERHEAD = (
    "Muster Bau GmbH\nHafenstraße 12\n28195 Torfeld\nTel. 0421 123456\ninfo@muster-bau.example\n"
)


def _values(**change) -> po.Values:
    values = po.Values(
        enabled=True,
        context_char=400,
        postal_code_pattern=POSTAL_CODE_DE,
        mail_extensions=("msg", "eml"),
        own_tasks_folder="",
        own_tasks_files="",
        own_tasks_extensions=(),
        without_own_tasks=True,
    )
    return dataclasses.replace(values, **change)


def _file(rel_path: str, *, date: datetime = DATE, **fields) -> domain.ManifestEntry:
    name = rel_path.rpartition("/")[2]
    extension = name.rpartition(".")[2] if "." in name else ""
    return domain.ManifestEntry(
        rel_path=rel_path,
        name=name,
        extension=extension,
        date=date,
        size=10,
        checksum="a" * 64,
        kind=extension or "ohne-endung",
        **fields,
    )


def _find(*files, **values) -> manifest.Occurrences:
    result = po.find(files, values=_values(**values))
    assert result is not None
    return result


# --- Hits ------------------------------------------------------------------------------------


def test_finds_postcode_with_town_name():
    (f,) = _find((_file("Brief.txt"), "Bitte liefern an\n28195 Torfeld, Halle 3")).occurrences
    assert f.anchor == ("postal_code",)
    assert "28195 Torfeld" in f.text


def test_town_name_with_umlaut():
    (f,) = _find((_file("Brief.txt"), "Lieferung nach 27711 Osterwald-Schönbeck")).occurrences
    assert "27711 Osterwald" in f.text
    (f,) = _find((_file("Brief.txt"), "Lieferung nach 89275 Überau bitte")).occurrences
    assert "89275 Überau" in f.text


def test_ignores_five_digit_number_without_town_name():
    text = "Rechnung 12345 vom 3. März\nPosition 40010\n55555\n"
    assert _find((_file("Rechnung.txt"), text)).occurrences == ()


def test_finds_mail_address_without_postal_address():
    text = "Mit freundlichen Grüßen\nErika Beispiel\nTel. 0421 999\nerika.beispiel@planung.example"
    (f,) = _find((_file("Mail.txt"), text)).occurrences
    assert f.anchor == ("mail",)
    assert "erika.beispiel@planung.example" in f.text


def test_empty_postcode_pattern_means_no_postcode_anchor():
    """Empty means off, not „matches everywhere“; the mail stays an anchor."""
    text = "28195 Torfeld\n" + "x" * 1000 + "\nkontakt@firma.example"
    (f,) = _find((_file("Brief.txt"), text), postal_code_pattern="").occurrences
    assert f.anchor == ("mail",)
    assert "28195" not in f.text


def test_postcode_pattern_is_configurable():
    """Austrian pattern: four digits instead of the German five."""
    text_at = "Einsatzort\n1010 Wien\n"
    text_de = "Einsatzort\n28195 Torfeld\n"
    files = [(_file("A.txt"), text_at), (_file("B.txt"), text_de)]
    (f,) = _find(*files, postal_code_pattern=r"\d{4}").occurrences
    assert f.rel_path == "A.txt" and "1010 Wien" in f.text


# --- Surroundings ----------------------------------------------------------------------------


def test_gives_surroundings_before_and_after_the_hit():
    text = "a" * 50 + " 28195 Torfeld " + "b" * 50
    (f,) = _find((_file("Brief.txt"), text), context_char=10).occurrences
    assert f.text == "aaaaaaaaa 28195 Torfeld bbbbbbbbb"


def test_context_char_determines_the_surroundings():
    text = "Vorspann " * 100 + "28195 Torfeld" + " Nachspann" * 100
    (short,) = _find((_file("Brief.txt"), text), context_char=5).occurrences
    (long,) = _find((_file("Brief.txt"), text), context_char=400).occurrences
    assert len(short.text) <= len("28195 Torfeld") + 10
    assert 700 < len(long.text) <= len("28195 Torfeld") + 800


def test_surroundings_cut_off_cleanly_at_the_text_start():
    (f,) = _find((_file("Brief.txt"), "28195 Torfeld ist der Ort")).occurrences
    assert f.text == "28195 Torfeld ist der Ort"


def test_postcode_town_name_does_not_grow_unbounded():
    text = "28195 B" + "r" * 2000 + " Ende"
    (f,) = _find((_file("Brief.txt"), text), context_char=5).occurrences
    assert len(f.text) < 100


def test_mail_pattern_does_not_reach_back_unbounded():
    text = "Absatz " + "x" * 3000 + "@firma.example weiter"
    result = _find((_file("Brief.txt"), text), context_char=5).occurrences
    assert all(len(f.text) < 120 for f in result)


# --- Merging ---------------------------------------------------------------------------------


def test_merges_overlapping_occurrences():
    (f,) = _find((_file("Brief.txt"), LETTERHEAD)).occurrences
    assert f.anchor == ("mail", "postal_code")
    assert "28195 Torfeld" in f.text and "info@muster-bau.example" in f.text


def test_does_not_merge_over_a_long_distance():
    text = "28195 Torfeld\n" + "Text " * 400 + "\nkontakt@firma.example"
    result = _find((_file("Brief.txt"), text), context_char=50).occurrences
    assert [f.anchor for f in result] == [("postal_code",), ("mail",)]


def test_merges_same_address_from_several_files():
    """The same address block from 15 plan headers becomes one occurrence; the first origin stays,
    the others are listed under the further locations, the count is the weight."""
    files = [
        (_file(f"Plaene/Plan {n:02}.txt"), f"Plan {n}, Maßstab 1:{n}00\n\n{LETTERHEAD}Index {n}")
        for n in range(1, 16)
    ]
    (f,) = _find(*files).occurrences
    assert f.rel_path == "Plaene/Plan 01.txt" and f.name == "Plan 01.txt"
    assert f.count == 15
    assert f.further_occurrence_locations == tuple(f"Plaene/Plan {n:02}.txt" for n in range(2, 16))


def test_single_hit_has_count_one():
    (f,) = _find((_file("Brief.txt"), LETTERHEAD)).occurrences
    assert f.count == 1 and f.further_occurrence_locations == ()


def test_different_companies_in_different_places_stay_separate():
    a = "Muster Bau GmbH\nHafenstraße 12\n28195 Torfeld"
    b = "Beispiel Planung\nRingweg 3\n20095 Haldburg"
    result = _find((_file("A.txt"), a), (_file("B.txt"), b)).occurrences
    assert [f.rel_path for f in result] == ["A.txt", "B.txt"]


def test_same_postcode_other_company_stays_separate():
    a = "Muster Bau GmbH\nHafenstraße 12\n28195 Torfeld"
    b = "Beispiel Planung\nAm Markt 1\n28195 Torfeld"
    result = _find((_file("A.txt"), a), (_file("B.txt"), b)).occurrences
    assert len(result) == 2


def test_occurrence_carries_the_date_of_the_source_file():
    """Mail: sent date; otherwise the modification time."""
    letter = _file("Brief.txt", date=datetime(2029, 5, 6, 7, 8, 9))
    mail = _file("Anfrage.msg", date=datetime(2030, 1, 1), date_mail=datetime(2028, 2, 3, 4, 5, 6))
    result = _find((letter, "28195 Torfeld"), (mail, "kontakt@firma.example")).occurrences
    assert [f.date for f in result] == [date(2028, 2, 3), date(2029, 5, 6)]


def test_sent_date_counts_for_a_mail_whose_extension_is_not_listed():
    """As everywhere else: the send date the manifest knows counts, not the list of extensions."""
    sent = datetime(2028, 2, 3, 4, 5, 6)
    mail = _file("Anfrage.txt", date=datetime(2030, 1, 1), date_mail=sent)
    (f,) = _find((mail, "28195 Torfeld")).occurrences
    assert f.date == date(2028, 2, 3)


def test_merged_block_carries_the_newest_date():
    old = _file("A.txt", date=datetime(2027, 1, 1))
    new = _file("B.txt", date=datetime(2029, 9, 9))
    (f,) = _find((old, LETTERHEAD), (new, LETTERHEAD)).occurrences
    assert f.rel_path == "A.txt" and f.date == date(2029, 9, 9)


# --- Files -----------------------------------------------------------------------------------


def test_occurrence_names_its_file():
    (f,) = _find((_file("Schriftverkehr/Brief Auftraggeber.txt"), LETTERHEAD)).occurrences
    assert f.rel_path == "Schriftverkehr/Brief Auftraggeber.txt"
    assert f.name == "Brief Auftraggeber.txt"


def test_several_files_are_all_searched():
    result = _find(
        (_file("A.txt"), "nothing"),
        (_file("B.txt"), "28195 Torfeld"),
        (_file("C.txt"), "kontakt@firma.example"),
    ).occurrences
    assert [f.rel_path for f in result] == ["B.txt", "C.txt"]


def test_input_order_changes_nothing():
    files = [(_file("B.txt"), LETTERHEAD), (_file("A.txt"), LETTERHEAD)]
    assert _find(*files) == _find(*reversed(files))
    assert _find(*files).occurrences[0].rel_path == "A.txt"


def test_file_without_text_does_not_break():
    result = _find((_file("LV.x83"), None), (_file("Liste.xls"), ""), (_file("Leer.txt"), "  \n"))
    assert result == manifest.Occurrences(occurrences=(), mail_header_data=())


def test_case_without_files_is_an_empty_statement():
    assert po.find([], values=_values()) == manifest.Occurrences(
        occurrences=(), mail_header_data=()
    )


def test_feature_off_returns_nothing():
    assert po.find([(_file("Brief.txt"), LETTERHEAD)], values=_values(enabled=False)) is None


# --- Own work --------------------------------------------------------------------------------


def test_skips_own_work_folder_also_nested():
    result = _find(
        (_file("~ _Kalkulation/Angebot.txt"), LETTERHEAD),
        (_file("Vertrag/Teil 2/~ _intern/Notiz.txt"), LETTERHEAD),
        (_file("Vertrag/Brief.txt"), "28195 Torfeld"),
        own_tasks_folder="~ _",
    ).occurrences
    assert [f.rel_path for f in result] == ["Vertrag/Brief.txt"]


def test_skips_calculation_workbook_and_generated_quote():
    result = _find(
        (_file("Kalkulation 4711.xlsx"), LETTERHEAD),
        (_file("Angebot/Angebot 4711.pdf"), LETTERHEAD),
        own_tasks_files="Kalkulation",
        own_tasks_extensions=("pdf",),
    ).occurrences
    assert result == ()


def test_own_work_via_extensions_and_context():
    """`read.own_tasks_extensions` (here .pdf) and `context_char` (5 instead of 400)."""
    result = _find(
        (_file("Angebot.pdf"), LETTERHEAD),
        (_file("Brief.txt"), "Text davor 28195 Torfeld Text danach"),
        own_tasks_extensions=("pdf",),
        context_char=5,
    ).occurrences
    assert [(f.rel_path, f.text) for f in result] == [("Brief.txt", "avor 28195 Torfeld Text")]


def test_exclusion_of_own_work_can_be_switched_off():
    result = _find(
        (_file("Angebot.pdf"), LETTERHEAD),
        own_tasks_extensions=("pdf",),
        without_own_tasks=False,
    ).occurrences
    assert [f.rel_path for f in result] == ["Angebot.pdf"]


# --- Mails -----------------------------------------------------------------------------------


def _mail(rel_path: str, sent: datetime | None, sender: str = "Erika <e@x.example>"):
    return _file(rel_path, sender=sender, subject=f"Betreff {rel_path}", date_mail=sent)


def test_mail_header_data_come_from_the_fields():
    mail = _mail("Mails/Anfrage.msg", datetime(2028, 2, 3, 4, 5, 6))
    result = _find((mail, "Von: falsch@nicht.example\nBetreff: auch falsch"))
    assert result.mail_header_data == (
        manifest.MailHeader(
            rel_path="Mails/Anfrage.msg",
            sender="Erika <e@x.example>",
            subject="Betreff Mails/Anfrage.msg",
            date=datetime(2028, 2, 3, 4, 5, 6),
        ),
    )


def test_mail_extension_in_capitals_is_the_same_mail():
    result = _find((_mail("Anfrage.MSG", datetime(2028, 1, 1)), "Hallo"))
    assert [m.rel_path for m in result.mail_header_data] == ["Anfrage.MSG"]


def test_mail_header_data_eml_and_msg_oldest_first():
    result = _find(
        (_mail("c.eml", datetime(2028, 3, 1)), ""),
        (_mail("a.msg", datetime(2028, 1, 1)), ""),
        (_mail("ohne.msg", None), ""),
        (_mail("b.eml", datetime(2028, 2, 1)), ""),
        (_file("Brief.txt", sender="kein Mailfeld"), ""),
    )
    assert [m.rel_path for m in result.mail_header_data] == ["a.msg", "b.eml", "c.eml", "ohne.msg"]


def test_finds_occurrence_in_the_text_of_a_mail():
    """The read body of a mail is in the text; it is searched like any other."""
    mail = _mail("Anfrage.eml", datetime(2028, 1, 1))
    (f,) = _find((mail, "Guten Tag,\n\n" + LETTERHEAD)).occurrences
    assert f.rel_path == "Anfrage.eml" and f.anchor == ("mail", "postal_code")


def test_mail_signature_yields_the_contact_person():
    sig = (
        "Mit freundlichen Grüßen\n\nMax Beispiel\nProjektleitung\nMobil 0171 2345678\n"
        "max.beispiel@muster-bau.example\n"
    )
    (f,) = _find((_mail("Antwort.msg", datetime(2028, 1, 1)), sig)).occurrences
    assert "Mobil 0171 2345678" in f.text and "Projektleitung" in f.text


def test_empty_mail_text_does_not_break():
    result = _find((_mail("Leer.msg", datetime(2028, 1, 1)), None))
    assert result.occurrences == () and len(result.mail_header_data) == 1


# --- Fingerprint in the manifest -------------------------------------------------------------


def _manifest(
    occurrences: manifest.Occurrences | None, was_read: datetime = DATE
) -> manifest.Manifest:
    header = manifest.Header(
        dossier_id="0123456789ab",
        dossier="4711 Halle",
        type="Projekt",
        number="4711",
        folder_name="4711 Halle",
        folder_path=Path("P:/Projekte/4711 Halle"),
        folder_time=DATE,
        was_read=was_read,
        rating={},
    )
    return manifest.Manifest(header=header, occurrences=occurrences)


def test_fingerprint_without_occurrences_entry_is_none():
    assert manifest.occurrence_imprint(_manifest(None)) is None


def test_fingerprint_independent_of_read_time():
    occurrences = _find((_file("Brief.txt"), LETTERHEAD))
    first = manifest.occurrence_imprint(_manifest(occurrences))
    second = manifest.occurrence_imprint(_manifest(occurrences, was_read=datetime(2031, 1, 1)))
    assert first == second


def test_fingerprint_changes_with_a_new_occurrence():
    beforehand = _find((_file("Brief.txt"), LETTERHEAD))
    afterwards = _find((_file("Brief.txt"), LETTERHEAD), (_file("Neu.txt"), "20095 Haldburg"))
    assert manifest.occurrence_imprint(_manifest(beforehand)) != manifest.occurrence_imprint(
        _manifest(afterwards)
    )


def test_occurrences_pass_through_the_manifest_unchanged(tmp_path):
    occurrences = _find(
        (_file("Brief.txt"), LETTERHEAD), (_mail("Anfrage.msg", datetime(2028, 1, 1)), "")
    )
    header = dataclasses.replace(_manifest(None).header, rating=_rating())
    manifest.write(tmp_path, manifest.Manifest(header=header, occurrences=occurrences))
    assert manifest.read(tmp_path, "0123456789ab").occurrences == occurrences


def _rating():
    return {
        "core_document_terms": [],
        "archives": False,
        "read": {},
        "page_shape": "0" * 64,
        "checksum": "0" * 64,
    }


# --- Values from the round -------------------------------------------------------------------


def test_values_from_the_round(tmp_path):
    location = test_locations.fresh_locations(
        tmp_path / "locations",
        config={
            "read": {
                "own_tasks_folder": "~ _",
                "own_tasks_files": "Kalkulation",
                "own_tasks_extensions": ["xlsm"],
            }
        },
        example=False,
    )
    round_ = settings.for_round(settings.start(location.config))
    values = po.values(round_, enabled=True, context_char=400, postal_code_pattern=POSTAL_CODE_DE)
    assert values == _values(
        own_tasks_folder="~ _",
        own_tasks_files="Kalkulation",
        own_tasks_extensions=("xlsm",),
    )


@pytest.mark.parametrize("char", [-1, True])
def test_nonsensical_surroundings_is_an_error(char):
    with pytest.raises(ValueError):
        po.find([(_file("Brief.txt"), LETTERHEAD)], values=_values(context_char=char))
