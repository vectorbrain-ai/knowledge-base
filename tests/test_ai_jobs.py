"""Tests of the AI jobs: text of every job, corrections, company and skill, bundle, occurrences."""

import re
from datetime import date, datetime
from pathlib import PurePath

import pytest

from vbkb.base import catalog
from vbkb.config import page_shape
from vbkb.render import ai_jobs as aj
from vbkb.rules import facts_list
from vbkb.storage import manifest

DOSSIER_ID = "a1b2c3d4e5f6a7b8"
COMPANY = aj.Company(name="Muster GmbH", tag="muster")


def field(name, kind="text", value_list="", instruction="", header=False, under=()):
    return page_shape.Field(
        name=name,
        type=kind,
        value_list=value_list,
        instruction=instruction,
        caption=name.title(),
        header=header,
        subfields=tuple(under),
    )


def snippet(part, fields, instruction="Schreibe.", update=True, section="Abschnitt"):
    return page_shape.Snippet(
        part=part,
        instruction=instruction,
        update=update,
        fields=tuple(fields),
        section=section,
    )


def section(title, source, *snippet_):
    return page_shape.Section(
        title=title, source=source, script="", text="", links=False, snippet=tuple(snippet_)
    )


STATUS = snippet(
    "status",
    [
        field("state", "value", "levels", "Wie weit ist der Vorgang?"),
        field("open", "texts"),
    ],
    instruction="Beschreibe den Stand.",
    section="Status",
)
ABOUT_WHAT = snippet(
    "about_what",
    [field("short", "text", instruction="Ein Satz.")],
    instruction="Worum geht es?",
    update=False,
    section="Worum es geht",
)
APPOINTMENTS = snippet("appointments", [field("begin", "date")], section="Termine (Angaben)")
SHAPE = page_shape.PageShape(
    sections=(
        section("Worum es geht", "ai", ABOUT_WHAT),
        section("Status", "ai", STATUS),
        section("Termine", "facts", APPOINTMENTS),
    ),
    header_fields=(field("type", "value", "types", "Art des Vorgangs"), field("title", "text")),
    value_lists={"levels": ("open", "finished"), "types": ("Angebot", "Auftrag")},
    error=(),
)
STATUS_TODAY = {"state": "open", "open": ["Zahlung"]}
HEADER_TODAY = {"type": "Angebot", "title": "Anbau"}


def dossier(**more):
    facts = {
        "number": "4711",
        "shape": SHAPE,
        "index_file": "_Document_Index.md",
        "core_document_file": "core_documents.md",
        "company": COMPANY,
        "skill": "{tag}-erst",
    }
    return aj.Dossier(**{**facts, **more})


# --- Dossier jobs ------------------------------------------------------------------------------


def test_initial_fill_names_number_index_core_documents_and_page():
    text = aj.initial_fill(dossier())
    assert "case 4711" in text
    assert "`core_documents.md`" in text
    assert "`_Document_Index.md`" in text and "never read it in full" in text
    assert "The script sets `_Project.md`" in text
    assert "manifest" not in text.casefold()


def test_jobs_leave_inventory_and_page_to_the_script_and_forbid_inventing():
    for text in (aj.initial_fill(dossier()), aj.refill(dossier(), missing=["status"])):
        assert (
            "The script sets the inventory, the number of documents, the ingest status and the "
            "links" in text
        )
        assert "invent nothing" in text.casefold()


def test_jobs_forbid_further_files():
    for text in (
        aj.initial_fill(dossier()),
        aj.update(dossier(), parts={}, header=None),
    ):
        assert "Do not create any other files" in text


def test_jobs_let_the_index_only_be_searched():
    for text in (aj.initial_fill(dossier()), aj.update(dossier(), parts={}, header=None)):
        assert re.search(r"only search it for a\s+specific document", text)
        assert "never read it in full" in text


def test_dossier_jobs_name_the_number_not_the_dossier_id():
    jobs = (
        aj.initial_fill(dossier(number=DOSSIER_ID[:4])),
        aj.update(dossier(), parts={"status": STATUS_TODAY}, header=HEADER_TODAY),
        aj.refill(dossier(), missing=["status"]),
    )
    for text in jobs:
        assert "case " in text
        assert DOSSIER_ID not in text and "dossier ID" not in text
    assert "case 4711" in jobs[2]


def test_initial_fill_names_exactly_the_ai_parts_with_instruction_and_header():
    text = aj.initial_fill(dossier())
    assert "`about_what.json`" in text and "`status.json`" in text
    assert "`appointments.json`" not in text  # source "facts" belongs to the key facts session
    assert "Beschreibe den Stand." in text and "Worum geht es?" in text
    assert "`header.json`" in text and "- type (" in text and "- title (" in text
    assert "inventory" in text  # only as a task of the script
    assert "count" not in text


def test_job_names_json_fields_and_value_list():
    text = aj.initial_fill(dossier())
    assert "- state (one term from the list): Wie weit ist der Vorgang?" in text
    assert "allowed terms: open, finished" in text
    assert "- open (list of texts)" in text
    assert "JSON object" in text and "no Markdown" in text
    assert "Angebot, Auftrag" in text  # value list of the header


def test_job_allows_month_dates_except_for_the_document_date():
    text = "\n".join(aj._facts_part(aj.FactsValue(location=LOCATION), notes=False))
    assert "Write dates as YYYY-MM-DD; if only month and year are given, as YYYY-MM." in text
    assert "only as YYYY-MM-DD" not in text
    assert "- document_date: YYYY-MM-DD or empty" in text
    assert "from, until (YYYY-MM-DD or YYYY-MM)" in text


def test_jobs_name_company_and_skill_with_prefix():
    only_then = aj.initial_fill(dossier())
    assert "Your own company is Muster GmbH." in only_then
    assert "“muster-erst”" in only_then
    on = aj.update(dossier(skill="{tag}-aktuell"), parts={}, header=None)
    assert "“muster-aktuell”" in on
    without = aj.initial_fill(dossier(company=aj.Company(), skill=""))
    assert "own company" not in without and "skill" not in without.casefold()


def test_skill_name_without_keyword_loses_the_separator():
    assert aj.skill_name("{tag}-erst", aj.Company()) == "erst"
    assert aj.skill_name("{tag}-erst", COMPANY) == "muster-erst"
    assert aj.skill_name("fixed", COMPANY) == "fixed"


def test_update_attaches_json_when_asked_extends_and_omits_short_picture():
    text = aj.update(dossier(), parts={"status": STATUS_TODAY}, header=HEADER_TODAY)
    assert "add to it, do not replace it" in text
    assert "Current content:" in text and '"Zahlung"' in text
    assert "Kurzbild" not in text and "Delta" not in text


def test_update_names_only_parts_with_update_flag_and_the_header():
    text = aj.update(
        dossier(),
        parts={"status": STATUS_TODAY, "about_what": {"short": "Anbau"}},
        header=HEADER_TODAY,
    )
    assert "`status.json`" in text
    assert "`about_what.json`" not in text and "Worum geht es?" not in text
    assert "`header.json`" in text and '"title": "Anbau"' in text


def test_update_does_not_name_a_missing_part():
    for parts in ({}, {"status": None}):
        text = aj.update(dossier(), parts=parts, header=HEADER_TODAY)
        assert "`status.json`" not in text


def test_update_does_not_name_an_invalid_part_or_the_header():
    invalid = {"state": "unknown"}
    text = aj.update(dossier(), parts={"status": invalid}, header={"type": "Gibtsnicht"})
    assert "`status.json`" not in text and "`header.json`" not in text
    assert "`header.json`" not in aj.update(dossier(), parts={}, header=None)


def test_update_names_an_existing_empty_part_as_still_empty():
    text = aj.update(dossier(), parts={"status": {}}, header=HEADER_TODAY)
    assert "`status.json`" in text and "Current content: still empty" in text
    empty = {"state": "", "open": []}
    assert "still empty" in aj.update(dossier(), parts={"status": empty}, header=None)


def test_update_names_new_core_documents_index_and_parts_not_the_stock():
    text = aj.update(dossier(), parts={"status": STATUS_TODAY}, header=HEADER_TODAY)
    assert "extracts of the new core documents" in text and "`core_documents.md`" in text
    assert "`_Document_Index.md`" in text
    assert (
        "stock" not in text.casefold() and "Delta" not in text and "manifest" not in text.casefold()
    )


def test_refill_job_names_only_the_missing_parts():
    text = aj.refill(dossier(), missing=["about_what"])
    assert "`about_what.json`" in text and "Worum geht es?" in text and "- short (" in text
    assert "`status.json`" not in text and "`header.json`" not in text
    assert "add to it" not in text.casefold() and "Current content" not in text


def test_refill_job_with_missing_header_names_header_and_value_list():
    text = aj.refill(dossier(), missing=["about_what"], header_missing=True)
    assert "`header.json`" in text and "allowed terms: Angebot, Auftrag" in text
    assert "current content" not in text.casefold()


def test_refill_job_header_only():
    text = aj.refill(dossier(), missing=[], header_missing=True)
    assert "`header.json`" in text
    assert "`about_what.json`" not in text and "`status.json`" not in text


# --- Corrections from the notes ----------------------------------------------------------------


def test_corrections_go_into_every_dossier_job():
    correct = ("Die Zahlung ist das Wichtigste.", "Der Beginn ist der 3. Mai.")
    a = dossier(corrections=correct)
    jobs = (
        aj.initial_fill(a),
        aj.update(a, parts={"status": STATUS_TODAY}, header=HEADER_TODAY),
        aj.refill(a, missing=["status"]),
    )
    for text in jobs:
        assert "## Corrections from the notes" in text
        assert "precedence over anything the documents say" in text
        assert all(f"- {k}" in text for k in correct)
    assert "Corrections" not in aj.initial_fill(dossier())
    assert "Corrections" not in aj.initial_fill(dossier(corrections=("  ",)))


def test_dossier_hints_are_in_the_job_only_when_set():
    assert "- Immer duzen." in aj.initial_fill(dossier(hints=("Immer duzen.",)))
    assert "Hints" not in aj.initial_fill(dossier())


# --- Fields ------------------------------------------------------------------------------------


def test_description_names_value_list_for_values_and_value_series():
    fields = [
        field("a", "value", "l", "Eins."),
        field("b", "values", "l"),
        field("c", "value", "empty"),
    ]
    text = aj.field_description(fields, {"l": ("x", "y"), "empty": ()})
    assert "- a (one term from the list): Eins. — allowed terms: x, y" in text
    assert "- b (list of terms from the list) — allowed terms: x, y" in text
    assert "- c (one term from the list) — no terms allowed" in text


def test_description_instruction_and_subfield_indent_configurable():
    items = field(
        "lines",
        "entries",
        instruction="Je Zeile ein Eintrag.",
        under=[field("num", instruction="Nummer")],
    )
    without = field("free")
    text = aj.field_description([items, without], {})
    lines = text.splitlines()
    assert lines[0].startswith("- lines (") and lines[0].endswith(": Je Zeile ein Eintrag.")
    assert lines[1] == "  - num (text): Nummer"
    assert lines[2] == "- free (text)"  # no colon without an instruction
    wide = aj.field_description([items], {}, indent=4).splitlines()
    assert wide[1] == "    - num (text): Nummer"


# --- Key facts ---------------------------------------------------------------------------------


def _list():
    source = facts_list.Source(
        checksum="a" * 64,
        rel_path="plan.pdf",
        facts={
            "document_type": "Auftrag",
            "document_date": "2026-06-01",
            "appointments": [{"type": "Beginn", "from": "2026-07-01", "until": "", "change": "no"}],
            "parties": [{"role": "Kunde", "name": "Beispiel AG", "postal_address": ""}],
        },
    )
    return facts_list.compose([source])


def test_key_facts_job_contains_list_parts_and_rules():
    text = aj.key_facts(folder_name="4711 Anbau", shape=SHAPE, items=_list())
    assert "# Key facts for “4711 Anbau”" in text
    assert "Beginn" in text and "Beispiel AG" in text
    assert "`appointments.json`" in text and "`about_what.json`" not in text
    assert "Invent nothing" in text and "calculate nothing" in text
    assert "at most five points" in text and "`uncertain`" in text
    assert "take precedence over facts from documents" in text
    assert "Never enter anything revoked" in text
    assert "not in the allowed list" in text
    assert DOSSIER_ID not in text and "\\" not in text and "dossier ID" not in text
    assert "without Markdown" in text


def test_key_facts_rules_demand_completeness_versions_and_wording():
    # Parallel run: the session left out supported facts, treated versions
    # of the same thing as a contradiction and gave appointments another meaning than the wording.
    rules = aj.key_facts(folder_name="x", shape=SHAPE, items=_list()).split("## Rules", 1)[1]
    assert "Take over every supported fact" in rules
    assert re.search(r"appointment, condition, duration\s+and performance", rules)
    assert re.search(r"You may leave out only what has\s+nothing to do with the case", rules)
    assert "Several versions of the same thing" in rules and "not a contradiction" in rules
    assert re.search(r"the same occasion with the same date", rules)
    assert "meaning" in rules and "wording" in rules


def test_key_facts_answer_names_the_keys_without_file_extension():
    # The parts are overwritten as `appointments.json`; without named keys Claude partly
    # answered with "appointments.json" and the check found no part (parallel run).
    text = aj.key_facts(folder_name="4711", shape=SHAPE, items=_list())
    answer = text.split("## Answer", 1)[1]
    assert "`appointments`" in answer
    assert "`about_what`" not in answer and "`status`" not in answer
    assert ".json" in answer  # says explicitly: without `.json`
    assert '"appointments.json"' not in answer


def test_key_facts_addition_from_hints_case_word_and_company():
    text = aj.key_facts(
        folder_name="4711",
        shape=SHAPE,
        items=_list(),
        company=COMPANY,
        case="Projekts einer Firma",
        hints=("Beträge netto lesen.",),
    )
    assert "Your own company is Muster GmbH." in text
    assert "notes of the Projekts einer Firma" in text
    assert "- Beträge netto lesen." in text
    assert "Nummernkern" not in text and DOSSIER_ID not in text
    assert "Hints" not in aj.key_facts(folder_name="x", shape=SHAPE, items=_list())


def test_key_facts_job_without_company_word():
    text = aj.key_facts(folder_name="x", shape=SHAPE, items=facts_list.compose([]))
    for word in ("Auftraggeber", "Einsatzort", "Mess", "Last", "Berechnung", "Auftraggeber"):
        assert word.casefold() not in text.casefold()
    assert "(no facts)" in text


# --- Documents: facts --------------------------------------------------------------------------


def document(num=1, text="Text.", rel_path="a.pdf", **more):
    facts = {
        "checksum": f"{num:064x}",
        "rel_path": rel_path,
        "kind": "pdf",
        "date": "2026-06-01",
        "text": text,
    }
    return aj.Document(**{**facts, **more})


LOCATION = "location_field"


def values(**more):
    return aj.FactsValue(location=LOCATION, **more)


FACTS = values(
    lists=aj.Lists(
        appointment_types=("Beginn", "Ende"),
        roles=("Kunde", "Lieferant"),
        document_type=("Auftrag", "Rechnung"),
        amount_type=("Summe",),
    )
)


def test_facts_job_knows_only_config_and_revokes_only_for_notes():
    text = aj.document_job([document()], facts=FACTS).text
    assert "only Beginn, Ende" in text and "only Kunde, Lieferant" in text
    assert "only Auftrag, Rechnung" in text and "only Summe" in text
    assert "revokes" not in text
    note = aj.document_job([document()], facts=FACTS, notes=True).text
    assert "revokes" in note and "group (appointment, party" in note
    assert re.search(r"amount,\s+criterion or performance", note)
    assert (
        "- criteria: list with type, value — durations, deadlines without a day, conditions; "
        "with a date it belongs under appointments"
    ) in text
    for word in ("Auftraggeber", "Mess", "Last", "Berechnung"):
        assert word.casefold() not in text.casefold()


def test_facts_job_records_whose_appointment_it_is():
    # Regression: "Unser Abgabetermin" of an inquiring company became the appointment of the
    # own company.
    text = aj.document_job([document()], facts=FACTS).text
    assert "whose appointment" in text and "“our”" in text and "sender" in text


def test_facts_job_without_lists_says_free():
    text = aj.document_job([document()], facts=values()).text
    assert "type (free)" in text


def test_facts_job_reference_and_hints_only_when_set():
    empty = aj.document_job([document()], facts=FACTS).text
    assert "- reference:" not in empty and "Hints" not in empty
    with_ = values(reference="Gehört zu einem Nachtrag?", hints=("Summen netto.",))
    text = aj.document_job([document()], facts=with_).text
    assert "- reference: Gehört zu einem Nachtrag?" in text and "- Summen netto." in text


def test_facts_job_version_follows_the_lists():
    first = aj.document_job([document()], facts=FACTS)
    again = aj.document_job([document(2)], facts=FACTS)
    assert re.fullmatch(r"[0-9a-f]{12}", first.version)
    assert first.version == again.version == aj.version(FACTS)
    more = values(lists=aj.Lists(appointment_types=("Beginn", "Ende", "Abnahme")))
    assert aj.document_job([document()], facts=more).version != first.version


def test_version_covers_the_whole_facts_part():
    edition = aj.version(FACTS)
    assert aj.version(values(lists=FACTS.lists)) == edition
    notes = aj.document_job([document()], facts=FACTS, notes=True)
    both = aj.document_job([document()], keywords=aj.KeywordValue(), facts=FACTS)
    assert notes.version == both.version == edition
    different = [
        values(lists=FACTS.lists, hints=("Summen netto.",)),
        values(lists=FACTS.lists, case="Vorgangs einer Anfrage"),
        values(lists=FACTS.lists, reference="Gehört zu einem Nachtrag?"),
        values(lists=aj.Lists(roles=("Kunde",))),
        aj.FactsValue(location="situation", lists=FACTS.lists),
    ]
    editions = {aj.version(w) for w in different}
    assert len(editions) == len(different) and edition not in editions


def test_case_word_stands_in_the_genitive_of_the_job():
    text = aj.document_job([document()], facts=values(case="Projekts")).text
    assert "facts of the Projekts" in text


# --- Documents: keywords -----------------------------------------------------------------------


def test_excerpt_is_shortened_folded_and_shows_path_type_date():
    long = document(text="Wort  \n\n  " + "x" * 5000, rel_path="ordner/a.pdf")
    assert len(aj.extract(long, 2000)) == 2000
    assert aj.extract(long, 2000).startswith("Wort xxx")
    text = aj.document_job([long], keywords=aj.KeywordValue()).text
    assert "Path: ordner/a.pdf" in text and "Type: pdf" in text and "Date: 2026-06-01" in text
    assert aj.extract(document(text="  a \t b\n c "), 100) == "a b c"


def test_mail_excerpt_has_header_and_text_start_below_the_limit():
    mail = document(
        text="Guten Tag, " + "y" * 3000,
        mail=aj.MailField(from_="a@b.de", enabled="c@d.de", subject="Frage", date="2026-06-02"),
    )
    short = aj.extract(mail, 2000)
    assert short.startswith(
        "From: a@b.de | To: c@d.de | Subject: Frage | Date: 2026-06-02 Guten Tag"
    )
    assert len(short) <= 2000


def test_each_checksum_only_once_in_the_bundle():
    duplicate = [
        document(1, "one", rel_path="a.pdf"),
        document(1, "one", rel_path="kopie.pdf"),
        document(2, "two"),
    ]
    text = aj.document_job(duplicate, keywords=aj.KeywordValue()).text
    assert text.count(f"Checksum: {1:064x}") == 1 and "Entries (2)" in text
    assert "kopie.pdf" not in text


def test_bundling_splits_by_count_and_characters():
    documents = [document(n, "x" * 10, rel_path=f"{n}.pdf") for n in range(1, 8)]
    to_figure = aj.bundle(documents, max_documents=3, max_char=10**6)
    assert [len(b) for b in to_figure] == [3, 3, 1]
    to_char = aj.bundle(documents, max_documents=30, max_char=25)
    assert [len(b) for b in to_char] == [2, 2, 2, 1]
    large = aj.bundle([document(1, "x" * 50), document(2, "y")], max_documents=30, max_char=25)
    assert [len(b) for b in large] == [1, 1]
    assert aj.bundle([], max_documents=3, max_char=10) == []


def test_bundling_drops_duplicate_checksum():
    bundle = aj.bundle(
        [document(1, rel_path="a"), document(1, rel_path="b"), document(2)],
        max_documents=9,
        max_char=99,
    )
    assert [d.rel_path for b in bundle for d in b] == ["a", "a.pdf"]


def test_keyword_job_demands_only_json_and_carries_all_excerpts_in_order():
    entries = [document(n, f"Inhalt {n}", rel_path=f"d{n}.pdf") for n in (3, 1, 2)]
    text = aj.document_job(entries, keywords=aj.KeywordValue()).text
    assert "Answer only with JSON, without Markdown" in text
    places = [text.index(f"Inhalt {n}") for n in (3, 1, 2)]
    assert places == sorted(places)
    assert text.index("Entry 1") < text.index("Entry 2") < text.index("Entry 3")
    assert '"keywords"' in text


def test_keyword_job_industry_words_from_the_config():
    standard = aj.document_job([document()], keywords=aj.KeywordValue()).text
    assert "again in the dossiers" in standard and "topics" not in standard
    own = aj.KeywordValue(dossier_type="Mappen", theme="Rechnungen, Verträge", max_keywords=5)
    text = aj.document_job([document()], keywords=own).text
    assert "again in the Mappen" in text and "up to 5 keywords" in text
    assert "Pay special attention to these topics: Rechnungen, Verträge" in text


def test_facts_off_but_keywords_on_is_the_pure_keyword_job():
    text = aj.document_job([document()], keywords=aj.KeywordValue())
    assert text.version == ""
    assert "fact" not in text.text.casefold()
    for part in ("appointments", "amounts", "document_type", LOCATION):
        assert part not in text.text
    both = aj.document_job([document()], keywords=aj.KeywordValue(), facts=FACTS).text
    assert '"keywords"' in both and '"facts"' in both


def test_facts_only_has_no_keywords():
    text = aj.document_job([document()], facts=FACTS).text
    assert "keyword" not in text.casefold() and '"keywords"' not in text


def test_job_without_keywords_and_facts_is_an_error():
    with pytest.raises(ValueError):
        aj.document_job([document()])


def test_marks_count_per_bundle_and_date_fields_are_counted():
    read_day = date(2026, 12, 10)
    change = date(2026, 6, 1)
    entries = [
        document(1, "Stand 09.12.2026 und Vertrag vom 01.03.2026", change=change),
        document(2, "Heute 10.12.2026", change=change),
    ]
    only_then = aj.document_job(entries, keywords=aj.KeywordValue(), read_day=read_day)
    assert "09.12.2026 [K1: not a real date]" in only_then.text
    assert "10.12.2026 [K2: not a real date]" in only_then.text
    assert "01.03.2026 [" not in only_then.text and only_then.date_fields == 2
    second = aj.document_job(entries[1:], keywords=aj.KeywordValue(), read_day=read_day)
    assert "10.12.2026 [K1: not a real date]" in second.text and second.date_fields == 1


def test_date_near_read_day_but_before_the_change_is_genuine():
    read_day = date(2026, 12, 10)
    real = document(1, "Frist 09.12.2026", change=date(2026, 12, 9))
    without = document(2, "Frist 09.12.2026")
    for entry in (real, without):
        job = aj.document_job([entry], keywords=aj.KeywordValue(), read_day=read_day)
        assert job.date_fields == 0 and "[K" not in job.text.split("## Entries")[1]


# --- Parties -----------------------------------------------------------------------------------


def place(rel_path, day, text="Muster AG\nHauptstr. 1\n12345 Ort", **more):
    facts = {
        "rel_path": rel_path,
        "name": rel_path,
        "date": day,
        "anchor": ("postal_code",),
        "text": text,
        "count": 1,
        "further_occurrence_locations": (),
    }
    return manifest.Occurrence(**{**facts, **more})


def mail_header(rel_path, time, sender="a@b.de", subject="Frage"):
    return manifest.MailHeader(rel_path=rel_path, sender=sender, subject=subject, date=time)


PARTIES_FIELDS = (field("role", "value", "roles", "Rolle"), field("company", "text"))
VALUES = {"roles": ("Kunde", "Lieferant")}


def parties(**more):
    standard = {
        "number": "4711",
        "template": "# Beteiligte\n| Rolle | Firma |",
        "occurrences": [],
        "mail_headers": [],
        "fields": PARTIES_FIELDS,
        "value_lists": VALUES,
    }
    return aj.parties(**{**standard, **more})


def test_preparation_sorts_occurrences_newest_first_undated_last():
    places = [place("a", None), place("b", date(2026, 1, 1)), place("c", date(2026, 5, 1))]
    assert [s.rel_path for s in aj.occurrence_sort(places)] == ["c", "b", "a"]
    assert [s.rel_path for s in aj.occurrence_sort(reversed(places))] == ["c", "b", "a"]
    times = [
        mail_header("m3", None),
        mail_header("m2", datetime(2026, 5, 1, 8)),
        mail_header("m1", datetime(2026, 1, 1, 8)),
    ]
    assert [k.rel_path for k in aj.mail_header_sort(times)] == ["m1", "m2", "m3"]


def test_parties_job_carries_template_excerpt_and_answer_form():
    text = parties(occurrences=[place("plan.pdf", date(2026, 5, 1))])
    assert "## Template of the list" in text and "| Rolle | Firma |" in text
    assert "### Occurrence 1: plan.pdf (2026-05-01)" in text and "12345 Ort" in text
    assert "Answer only with JSON, without Markdown" in text and '{"parties": [' in text
    assert "case 4711" in text and "only new" not in text and "not yet on the list" in text


def test_parties_job_names_roles_from_the_value_list():
    text = parties(value_lists={"roles": ("Gutachter", "Planer")})
    assert "allowed terms: Gutachter, Planer" in text and "Kunde" not in text


def test_parties_job_case_word_and_hints_from_the_config():
    text = parties(case="Projekts", hints=("Nur Firmen.",))
    assert "documents of the Projekts" in text and "- Nur Firmen." in text
    assert "of the case" not in text


def test_large_excerpt_goes_whole_into_the_job():
    places = [place(f"d{n:04d}.pdf", date(2020, 1, 1 + n % 28), "x" * 200) for n in range(900)]
    headers = [mail_header(f"m{n}.eml", datetime(2026, 1, 1 + n % 28)) for n in range(300)]
    text = parties(occurrences=places, mail_headers=headers)
    assert len(text) > 150 * 1024
    assert text.count("### Occurrence ") == 900 and text.count("| From: ") == 300
    assert all(f"{s.rel_path} (" in text for s in places)
    assert not re.search(r"upper limit|shortened|truncated|cut off|\d+ more", text)
    assert text == parties(occurrences=places[::-1], mail_headers=headers[::-1])


def test_parties_without_occurrences_and_with_known_ones():
    text = parties(known=("Muster AG",))
    assert "(none)" in text and "## Already on the list" in text and "- Muster AG" in text
    assert "## Mail headers" not in text


def test_occurrence_names_anchor_count_and_further_locations():
    text = parties(
        occurrences=[place("a.pdf", None, count=3, further_occurrence_locations=("b.pdf", "c.pdf"))]
    )
    assert "Anchor: postal_code · found 3× · also found in: b.pdf, c.pdf" in text
    assert "(no date)" in text


@pytest.mark.parametrize("line_break", ["\n", "\r\n"])
def test_template_inserts_company_and_keyword(line_break):
    template = line_break.join(["Firma: {company}", "tags: [{tag}]", "Ende"])
    text = aj.template_insert(template, COMPANY)
    assert text == line_break.join(["Firma: Muster GmbH", "tags: [muster]", "Ende"])
    assert aj.template_insert(template, aj.Company(name="X")) == line_break.join(
        ["Firma: X", "Ende"]
    )


def test_template_day_line_is_dropped_even_at_the_end_without_line_break():
    last = "Firma: {company}\r\ntags: [{tag}]"
    assert aj.template_insert(last, aj.Company(name="X")) == "Firma: X\r\n"
    assert aj.template_insert("tags: [{tag}]\r\nRest", aj.Company()) == "Rest"


def test_parties_job_inserts_the_placeholders():
    text = parties(template="Für {company}\ntags: {tag}\n", company=COMPANY)
    assert "Für Muster GmbH" in text and "tags: muster" in text
    assert "{company}" not in text and "{tag}" not in text
    assert "Your own company is Muster GmbH." in text


def test_template_is_searched_in_fixed_order():
    rel_paths = aj.template_rel_paths(
        "templates/list.md", COMPANY, work_dir="/arbeit/lauf", user_profile="/profil"
    )
    assert rel_paths == (
        PurePath("/arbeit/lauf") / "templates/list.md",
        PurePath("/arbeit") / "templates/list.md",
        PurePath("/profil") / "templates/list.md",
    )
    absolute = aj.template_rel_paths(
        "/fest/liste.md", COMPANY, work_dir="/arbeit/lauf", user_profile="/profil"
    )
    assert absolute == (PurePath("/fest/liste.md"),)
    windows = aj.template_rel_paths(
        "C:/fest/liste.md", COMPANY, work_dir="/arbeit", user_profile="/profil"
    )
    assert len(windows) == 1


def test_template_path_with_keyword_finds_the_company_skill():
    rel_paths = aj.template_rel_paths(
        ".skills/{tag}-liste/template.md",
        COMPANY,
        work_dir="/arbeit",
        user_profile="/profil",
    )
    assert rel_paths[0] == PurePath("/arbeit") / ".skills/muster-liste/template.md"
    assert all("{" not in str(w) for w in rel_paths)


def test_party_fields_stand_in_the_job_with_indented_subfields():
    fields = (field("kontakte", "entries", under=[field("mail")]),)
    text = parties(fields=fields)
    assert "- kontakte (" in text and "\n  - mail (text)" in text


# --- Calibration -------------------------------------------------------------------------------

LISTS = {"core_documents": ("Vertrag", "Angebot", "Auftrag", "Plan"), "folder": ()}


def cal(**more):
    standard = {
        "folder_name": "4711 Anbau",
        "series_list": [aj.Series(rel_path="fotos", count=40, pattern="IMG_#", similar=0.91)],
        "reject": [aj.Series(rel_path="mails", count=3, pattern="m#", similar=0.5)],
        "folder_term": ["Pläne", "Korrespondenz"],
        "lists": LISTS,
    }
    return aj.calibration(**{**standard, **more})


def test_calibration_takes_the_first_three_without_own_examples():
    text = cal(thresholds={"ähnlichkeit": 0.85})
    assert (
        "Examples: Vertrag, Angebot, Auftrag" in text and "Plan\n" not in text.split("Examples")[1]
    )
    assert "- ähnlichkeit: 0.85" in text
    assert "- folder: (empty)\n  Examples: —" in text
    assert "GmbH" not in text and "Auftraggeber" not in text


def test_calibration_takes_examples_from_the_config_even_with_an_empty_list():
    text = cal(own_example={"folder": ("Skizzen",)})
    assert "- folder: (empty)\n  Examples: Skizzen" in text


def test_own_examples_override_the_list():
    text = cal(own_example={"core_documents": ("Gutachten",)})
    assert "Examples: Gutachten\n" in text and "Examples: Vertrag" not in text
    assert aj.example(LISTS, {"core_documents": ()})["core_documents"] == (
        "Vertrag",
        "Angebot",
        "Auftrag",
    )


def test_calibration_carries_sort_report_and_lists_but_no_file_list():
    text = cal()
    assert "- fotos: 40 files, pattern IMG_#, similarity 0.91" in text
    assert "- mails: 3 files, pattern m#, similarity 0.50" in text
    assert "- Pläne" in text and "- Korrespondenz" in text
    assert "# Calibration on case “4711 Anbau”" in text
    assert "suggested terms" in text and "manifest" not in text.casefold()
    empty = cal(series_list=[], reject=[], folder_term=[])
    assert empty.count("- (none)") == 3


# --- Guards ------------------------------------------------------------------------------------


def test_jobs_name_no_provider():
    texts = [
        aj.initial_fill(dossier()),
        aj.update(dossier(), parts={"status": STATUS_TODAY}, header=HEADER_TODAY),
        aj.refill(dossier(), missing=["status"], header_missing=True),
        aj.key_facts(folder_name="x", shape=SHAPE, items=_list()),
        aj.document_job([document()], keywords=aj.KeywordValue(), facts=FACTS).text,
        parties(),
        cal(),
    ]
    for text in texts:
        for word in ("claude", "opus", "sonnet", "haiku", "token", "anthropic"):
            assert word not in text.casefold()


def test_language_line():
    try:
        catalog.use("de")
        assert aj.language_line() == "Write all text values in German."
        catalog.use("en")
        assert aj.language_line() == "Write all text values in English."
    finally:
        catalog.use("en")
