"""Tests of the facts list: precedence of the notes, revocation, companies, fingerprint, "fehlt"."""

import itertools
from datetime import date, datetime

from vbkb.render.wording import de as wording_de
from vbkb.render.wording import en as wording_en
from vbkb.render.wording import es as wording_es
from vbkb.rules import facts_list as fl

_counter = itertools.count(1)


def _total() -> str:
    return f"{next(_counter):064x}"


def document(date="2026-06-01", kind="Auftrag", rel_path=None, **facts):
    facts = {"document_type": kind, "document_date": date, **facts}
    return fl.Source(checksum=_total(), rel_path=rel_path or f"d{next(_counter)}.pdf", facts=facts)


def note(time=None, day=None, who="Müller", **facts):
    header = fl.NoteHeader(author=who, time=time, date=day or (time.date() if time else None))
    return fl.Source(
        checksum=_total(), rel_path=f"_Notes.md ({next(_counter)})", facts=facts, note=header
    )


TIME1 = datetime(2026, 12, 1, 14, 30)
TIME2 = datetime(2026, 12, 2, 9, 0)


def appointment(kind, from_, change="no", **more):
    return {"type": kind, "from": from_, "until": "", "change": change, "what": "", **more}


def company(role, name, postal_address=""):
    return {"role": role, "name": name, "postal_address": postal_address}


# Legal forms come from the language file; the code has none of its own.
GERMAN_LEGAL_FORMS = tuple(wording_de.DEFAULTS["features.facts.legal_forms"])
ENGLISH_LEGAL_FORMS = tuple(wording_en.DEFAULTS["features.facts.legal_forms"])

# German values as in the config of a German company, set explicitly (the defaults in the
# registry are English).
GERMAN_RULES = {
    "own_roles": ("eigene Firma",),
    "without_fingerprint": ("Sonstiges",),
    "legal_forms": GERMAN_LEGAL_FORMS,
}


def fp(*sources, **rules):
    return fl.compose(sources, fl.Rules(**{**GERMAN_RULES, **rules})).fingerprint


# --- Appointments ------------------------------------------------------------------------------


def test_postponement_youngest_counts():
    old = document("2026-05-01", appointments=[appointment("Zustellung", "2026-07-10")])
    new = document("2026-06-01", appointments=[appointment("Zustellung", "2026-07-17", "yes")])
    items = fl.compose([new, old])
    lines = items.text.splitlines()
    assert any("2026-07-10" in z and "move" in z for z in lines)
    assert any("2026-07-17" in z and "move" not in z for z in lines)
    assert lines.index(next(z for z in lines if "07-10" in z)) < lines.index(
        next(z for z in lines if "07-17" in z)
    )

    without = fl.compose(
        [document("2026-06-01", appointments=[appointment("Zustellung", "2026-07-17")]), old]
    )
    assert any("2026-07-10" in z and "DEVIATES" in z for z in without.text.splitlines())


def test_other_appointments_all_stand_without_contradiction():
    a = document(appointments=[appointment("Sonstiges", "2026-08-01")])
    b = document(appointments=[appointment("Sonstiges", "2026-09-01")])
    text = fl.compose([a, b], fl.Rules(**GERMAN_RULES)).text
    assert "2026-08-01" in text and "2026-09-01" in text and "DEVIATES" not in text


# --- Amounts -----------------------------------------------------------------------------------


def test_amounts_of_the_same_kind_all_stand_without_deviates():
    # Parallel run: versions of a quote are no contradiction; marked as
    # DEVIATES the AI left them out of the dossier.
    total = {"type": "Angebotssumme", "net": "yes"}
    a = document("2025-06-17", amounts=[{**total, "value": "2.206.727,59 €"}])
    b = document("2025-07-23", amounts=[{**total, "value": "1.698.100,30 €"}])
    text = fl.compose([a, b]).text
    assert "2.206.727,59" in text and "1.698.100,30" in text
    assert "DEVIATES" not in text


def test_every_different_service_stands_equal_ones_once():
    # Regression: only the service of the youngest document stayed, the others were silently
    # missing.
    a = document("2025-06-17", performance="Erdarbeiten")
    b = document("2025-07-23", performance="Pflasterarbeiten")
    c = document("2025-08-01", performance="Erdarbeiten")
    items = fl.compose([a, b, c])
    services_rendered = [
        e.content["performance"] for e in items.entries if e.group == "performance"
    ]
    assert sorted(services_rendered) == ["Erdarbeiten", "Pflasterarbeiten"]
    assert "DEVIATES" not in items.text


# --- Conditions and durations ------------------------------------------------------------------


def _criterion(kind, value):
    return {"criteria": [{"type": kind, "value": value}]}


def test_different_conditions_all_stand_equal_ones_once():
    a = document("2025-06-17", **_criterion("Gesamtdauer", "12 Wochen"))
    b = document("2025-07-23", **_criterion("Gesamtdauer", "14 Wochen"))
    items = fl.compose([a, b])
    lines = items.text.split("Conditions and durations:", 1)[1].splitlines()
    assert any(z.startswith("- Gesamtdauer: 12 Wochen (Document dated") for z in lines)
    assert any(z.startswith("- Gesamtdauer: 14 Wochen (Document dated") for z in lines)
    assert "DEVIATES" not in items.text
    equal = fl.compose([a, document("2025-08-01", **_criterion("Gesamtdauer", "12 Wochen"))])
    assert len([e for e in equal.entries if e.group == "criterion"]) == 1


def test_fingerprint_counts_conditions():
    a = document(**_criterion("Zugang", "nach Freigabe"))
    assert fp(a) != fp(document(**_criterion("Zugang", "nach Abnahme")))
    assert fp(a) != fp(document())


def test_revocation_of_a_condition_by_note():
    d = document(**_criterion("Gesamtdauer", "12 Wochen"))
    n = note(TIME1, **_revoke("criterion", "Gesamtdauer", "12 Wochen"))
    items = fl.compose([d, n])
    assert items.entries == ()
    assert "Revoked: Gesamtdauer 12 Wochen — Müller" in items.text


def test_document_without_date_names_its_path():
    # "Dokument ohne Datum" alone does not let the AI tell which version it is.
    without = document(
        "", rel_path="Angebot/Kalkulation_250610.xlsx", numbers=[{"type": "Nr", "value": "1"}]
    )
    text = fl.compose([without]).text
    assert "Angebot/Kalkulation_250610.xlsx" in text


# --- Companies ---------------------------------------------------------------------------------


def test_companies_merged_and_own_company_missing():
    a = document(parties=[company("Auftraggeber", "Alpha GmbH & Co. KG", "Weg 1, 10115 Stadt")])
    b = document(
        parties=[company("Auftraggeber", "Alpha", ""), company("eigene Firma", "Wir GmbH")]
    )
    items = fl.compose([a, b], fl.Rules(**GERMAN_RULES))
    lines = [z for z in items.text.splitlines() if "Alpha" in z]
    assert len(lines) == 1
    assert "(2 docs)" in lines[0] and "Weg 1, 10115 Stadt" in lines[0]
    assert "Wir" not in items.text


def test_company_key_and_same_company():
    forms = GERMAN_LEGAL_FORMS
    assert fl.company_key("Müller Bau GmbH & Co. KG", forms) == "muellerbau"
    assert fl.company_key("Gamma Aktiengesellschaft", forms) == fl.company_key("Gamma AG", forms)
    assert len(fl.company_key("Sehr langer Firmenname " * 5, forms)) == fl.KEY_LENGTH
    assert fl.equal_company("Müller Bau GmbH", "Mueller Bau", 0.85, forms)
    assert fl.equal_company("Alpha Bau", "Alpha Bau Nord GmbH", 0.85, forms)  # substring
    assert fl.equal_company("Gammatech GmbH", "Gamatech GmbH", 0.85, forms)  # typo
    assert not fl.equal_company("", "Alpha", 0.85, forms)
    assert not fl.equal_company("Alpha", "", 0.85, forms)
    assert not fl.equal_company("GmbH", "AG", 0.85, forms)
    assert not fl.equal_company("Alpha GmbH", "Delta GmbH", 0.85, forms)


def test_without_legal_forms_the_legal_form_counts():
    """The code has no legal forms of its own: without a list, "AG" is part of the name."""
    assert fl.Rules().legal_forms == ()
    assert not hasattr(fl, "LEGAL_FORMS")
    assert fl.company_key("Gamma AG", ()) == "gammaag"


def test_single_role_contradiction_exactly_once():
    a = document(parties=[company("Absender", "Alpha GmbH")])
    b = document(parties=[company("Absender", "Delta AG")])
    items = fl.compose([a, b], fl.Rules(single_role=("Absender",)))
    lines = [z for z in items.text.splitlines() if z.startswith("Contradiction")]
    assert len(lines) == 1 and "Alpha" in lines[0] and "Delta" in lines[0]
    without = fl.compose([a, b])
    assert not [z for z in without.text.splitlines() if z.startswith("Contradiction")]


# --- Notes -------------------------------------------------------------------------------------


def test_note_has_precedence_and_stands_as_source():
    young = document("2026-11-01", appointments=[appointment("Zustellung", "2026-07-10")])
    old = document("2026-01-01", appointments=[appointment("Zustellung", "2026-07-11")])
    n = note(TIME1, appointments=[appointment("Zustellung", "2026-08-01")])
    for sources in ([young, n], [old, n], [young, old, n]):
        items = fl.compose(sources)
        lines = [z for z in items.text.splitlines() if z.startswith("- Zustellung")]
        assert len(lines) == 1
        assert "2026-08-01" in lines[0] and "Müller, 2026-12-01 14:30" in lines[0]


def test_note_time_in_three_forms():
    assert fl.note_text(fl.NoteHeader(author="Müller", time=TIME1)) == (
        "Note by Müller, 2026-12-01 14:30"
    )
    assert fl.note_text(fl.NoteHeader(date=date(2026, 12, 1))) == "Note dated 2026-12-01"
    assert fl.note_text(fl.NoteHeader()) == "Note without date"
    without = note(numbers=[{"type": "Auftrag", "value": "A"}])
    day = note(day=date(2026, 12, 1), numbers=[{"type": "Auftrag", "value": "B"}])
    time = note(TIME1, numbers=[{"type": "Auftrag", "value": "C"}])
    for row in itertools.permutations([without, day, time]):
        items = fl.compose(row)
        assert [e.content["value"] for e in items.entries] == ["C"]
    assert fl.compose([without, day]).entries[0].content["value"] == "B"


def test_party_from_note_takes_precedence_over_younger_document():
    d = document("2026-11-01", parties=[company("Auftraggeber", "Alpha GmbH", "Alte Straße 1")])
    n = note(TIME1, parties=[company("Auftraggeber", "Alpha GmbH", "Neue Straße 2")])
    text = fl.compose([d, n]).text
    assert "Neue Straße 2" in text and "Alte Straße 1" not in text


def test_contradiction_on_single_role_is_decided_by_the_note_and_counts():
    d = document(parties=[company("Absender", "Alpha GmbH")])
    e = document(parties=[company("Absender", "Delta AG")])
    n = note(TIME1, parties=[company("Absender", "Alpha")])
    items = fl.compose([d, e, n], fl.Rules(single_role=("Absender",)))
    assert items.contradictions == ()
    line = next(z for z in items.text.splitlines() if "Alpha" in z)
    assert "(2 docs)" in line and "Delta" not in items.text


def test_place_and_number_from_note_take_precedence_with_remark():
    d = document(
        "2026-11-01",
        site={"street": "Hauptweg 1", "postal_code": "10115", "location": "Stadt"},
        numbers=[{"type": "Auftrag", "value": "A-1"}],
    )
    n = note(
        TIME1,
        site={"street": "Nebenweg 2", "postal_code": "10115", "location": "Stadt"},
        numbers=[{"type": "Auftrag", "value": "A-2"}],
    )
    lines = fl.compose([d, n]).text.splitlines()
    location = [z for z in lines if "10115" in z]
    assert (
        len(location) == 1
        and "Nebenweg 2" in location[0]
        and "according to Note by Müller" in location[0]
    )
    number = [z for z in lines if z.startswith("- Auftrag:")]
    assert len(number) == 1 and "A-2" in number[0] and "according to Note" in number[0]


# --- Revocation --------------------------------------------------------------------------------


def _revoke(group, kind, value=""):
    return {"revokes": [{"group": group, "type": kind, "value": value}]}


def test_revocation_removes_from_documents_and_stands_in_the_text():
    d = document(
        appointments=[appointment("Zustellung", "2026-07-17")],
        parties=[company("Auftraggeber", "Alpha GmbH")],
        amounts=[{"type": "Angebot", "value": "1.000,00 €", "net": "yes"}],
    )
    n = note(
        TIME1,
        revokes=[
            {"group": "appointment", "type": "Zustellung", "value": "2026-07-17"},
            {"group": "party", "type": "Auftraggeber", "value": "Alpha"},
            {"group": "amount", "type": "Angebot", "value": "1000 EUR"},
        ],
    )
    items = fl.compose([d, n])
    assert items.entries == ()
    assert "Revoked: Zustellung 2026-07-17 — Müller, 2026-12-01 14:30" in items.text
    assert len(items.revokes) == 3


def test_revocation_of_a_party_uses_the_legal_forms_of_the_config():
    """The revocation compares company names with the legal forms of the rules, here English
    ones; there is no German list in the code."""
    d = document(parties=[company("Client", "Kappa Ltd")])
    n = note(TIME1, **_revoke("party", "Client", "Kappa Limited"))
    english = fl.Rules(legal_forms=ENGLISH_LEGAL_FORMS)
    assert fl.compose([d, n], english).entries == ()
    kept = fl.compose([d, n], fl.Rules(legal_forms=GERMAN_LEGAL_FORMS))
    assert [e.content["name"] for e in kept.entries] == ["Kappa Ltd"]


def test_newer_correction_cancels_older_one_changing_back():
    d = document(parties=[company("Auftraggeber", "Alpha GmbH")])
    n1 = note(
        TIME1,
        who="Müller",
        parties=[company("Auftraggeber", "Beta AG")],
        **_revoke("party", "Auftraggeber", "Alpha"),
    )
    n2 = note(
        TIME2,
        who="Weber",
        parties=[company("Auftraggeber", "Alpha GmbH")],
        **_revoke("party", "Auftraggeber", "Beta"),
    )
    items = fl.compose([n2, d, n1])
    assert [e.content["name"] for e in items.entries] == ["Alpha GmbH"]
    assert "Revoked: Auftraggeber Alpha — Müller, 2026-12-01 14:30" in items.text
    assert "Revoked: Auftraggeber Beta — Weber, 2026-12-02 09:00" in items.text


def test_revocation_in_document_is_ignored():
    d = document(appointments=[appointment("Zustellung", "2026-07-17")])
    w = document("2026-12-01", **_revoke("appointment", "Zustellung"))
    items = fl.compose([d, w])
    assert len(items.entries) == 1 and items.revokes == ()


def test_revocation_applies_regardless_of_order_and_block():
    d = document(appointments=[appointment("Zustellung", "2026-07-17")])
    n = note(TIME1, **_revoke("appointment", "Zustellung"))
    # Moved into "übernommen": same checksum, same list.
    results = {fl.compose(row).fingerprint for row in itertools.permutations([d, n])}
    assert len(results) == 1
    assert fl.compose([n, d]).entries == ()


# --- Fingerprint -------------------------------------------------------------------------------


def test_fingerprint_same_for_mail_without_fact_and_repetition():
    a = document(appointments=[appointment("Zustellung", "2026-07-17")])
    mail = document("2026-06-05", kind="Mail")
    equal = document(
        "2026-06-05", kind="Auftrag", appointments=[appointment("Zustellung", "2026-07-17")]
    )
    new = document("2026-06-06", appointments=[appointment("Zustellung", "2026-07-18")])
    base = fp(a)
    assert len(base) == 64
    assert fp(a, mail) == base and fp(a, equal) == base
    assert fp(a, new) != base


def test_fingerprint_without_other_and_service():
    a = document(appointments=[appointment("Zustellung", "2026-07-17")])
    base = fp(a)
    assert fp(a, document(appointments=[appointment("Sonstiges", "2026-09-01")])) == base
    assert fp(a, document(performance="Eine freie Beschreibung")) == base
    assert fp(a, document(kind="Sonstiges", numbers=[{"type": "Auftrag", "value": "9"}])) == base
    assert fp(a, document(kind="", numbers=[{"type": "Auftrag", "value": "9"}])) == base
    assert fp(a, document(numbers=[{"type": "Auftrag", "value": "9"}])) != base


def test_own_company_not_in_list_and_fingerprint():
    a = document(parties=[company("Auftraggeber", "Alpha GmbH")])
    own = document(parties=[company("eigene Firma", "Wir GmbH")])
    assert fp(a, own) == fp(a)
    assert fp(a, document(parties=[company("Anderes", "Wir GmbH")])) != fp(a)
    assert fp(a, own, own_roles=("Auftraggeber",)) != fp(a, own)


def test_fingerprint_parties_only_role_and_company_key():
    a = document(parties=[company("Auftraggeber", "Müller Bau GmbH", "Weg 1")])
    base = fp(a)
    later = document("2026-09-01", parties=[company("Auftraggeber", "Mueller Bau", "Weg 2")])
    assert fp(a, later) == base
    assert fp(a, document(parties=[company("Auftraggeber", "Delta AG")])) != base
    assert fp(a, document(parties=[company("Planer", "Müller Bau GmbH")])) != base


def test_fingerprint_parties_independent_of_the_reference():
    without = document(parties=[company("Auftraggeber", "Alpha GmbH")], reference="Hauptauftrag")
    with_ = document(parties=[company("Auftraggeber", "Alpha GmbH")], reference="Nachtrag 1")
    assert fp(without) == fp(with_)
    t1 = document(appointments=[appointment("Zustellung", "2026-07-17")], reference="Hauptauftrag")
    t2 = document(appointments=[appointment("Zustellung", "2026-07-17")], reference="Nachtrag 1")
    assert fp(t1) != fp(t2)


def test_fingerprint_note_confirms_value_from_document():
    d = document(appointments=[appointment("Zustellung", "2026-07-17")])
    n = note(TIME1, appointments=[appointment("Zustellung", "2026-07-17")])
    assert fp(d, n) != fp(d)


def test_fingerprint_note_counts_with_or_without_other_as_kind():
    facts = {"numbers": [{"type": "Auftrag", "value": "9"}]}
    assert fp(note(TIME1, **facts)) != fp()
    assert fp(note(TIME1, document_type="Sonstiges", **facts)) != fp()
    assert fp(document(kind="Sonstiges", **facts)) == fp()


def test_fingerprint_note_without_key_fact_changes_nothing():
    d = document(appointments=[appointment("Zustellung", "2026-07-17")])
    assert fp(d, note(TIME1, performance="nur Freitext")) == fp(d)
    assert fp(d, note(TIME1)) == fp(d)


def test_fingerprint_same_note_from_other_time_or_person_is_equal():
    facts = {"appointments": [appointment("Zustellung", "2026-07-17")]}
    assert fp(note(TIME1, who="Müller", **facts)) == fp(note(TIME2, who="Weber", **facts))
    assert fp(note(day=date(2026, 1, 1), **facts)) == fp(note(TIME2, **facts))


def test_fingerprint_amount_notation_irrelevant_other_amount_not():
    def amount(value, kind="Angebot", net="no"):
        return document(amounts=[{"type": kind, "value": value, "net": net}])

    base = fp(amount("1234,50 EUR"))
    assert fp(amount("1.234,50 €")) == base
    assert fp(amount("1234.50", net="yes")) == base
    assert fp(amount("1.234,50 € netto")) == base
    assert fp(amount("1.234,51 €")) != base
    assert fp(amount("1.234,50 €", kind="Rechnung")) != base
    assert fl.amount_normal("12.345") == "12345.00"
    assert fl.amount_normal("12,5") == "12.50"


def test_fingerprint_texts_case_and_punctuation_irrelevant():
    def with_(number, location, reference):
        return document(
            numbers=[{"type": "Auftrag", "value": number}],
            site={"street": "", "postal_code": "", "location": location},
            reference=reference,
        )

    base = fp(with_("AB-12/3", "Bad Musterstadt", "Nachtrag 1"))
    assert fp(with_("ab 12 3", "bad-musterstadt", "NACHTRAG, 1")) == base
    assert fp(with_("AB-12/4", "Bad Musterstadt", "Nachtrag 1")) != base
    assert fp(with_("AB-12/3", "Anderswo", "Nachtrag 1")) != base
    assert fp(with_("AB-12/3", "Bad Musterstadt", "Nachtrag 2")) != base


def test_fingerprint_does_not_depend_on_the_order():
    sources = [
        document("2026-01-01", appointments=[appointment("Zustellung", "2026-07-10")]),
        document("2026-02-01", appointments=[appointment("Zustellung", "2026-07-17", "yes")]),
        note(TIME1, numbers=[{"type": "Auftrag", "value": "A"}]),
    ]
    assert len({fl.compose(r).fingerprint for r in itertools.permutations(sources)}) == 1
    assert len({fl.compose(r).text for r in itertools.permutations(sources)}) == 1


# --- fehlt, value lists, nicht übernommen ------------------------------------------------------


def test_fehlt_names_required_fact_in_the_order_of_the_request():
    d = document(
        appointments=[appointment("Zustellung", "2026-07-17")],
        parties=[company("Auftraggeber", "Alpha GmbH")],
    )
    items = fl.compose([d])
    assert items.missing(["Ort", "Auftraggeber", "Zustellung", "Planer", "ort"]) == (
        "Ort",
        "Planer",
    )
    n = note(TIME1, **_revoke("appointment", "Zustellung"))
    assert fl.compose([d, n]).missing(["Zustellung", "Auftraggeber"]) == ("Zustellung",)


def test_required_facts_per_case_type():
    setting = [
        {"type": "Auftrag", "facts": ["Auftraggeber", "Ort"]},
        {"type": "Anfrage", "facts": ["Frist"]},
        {"type": "auftrag", "facts": ["ort", "Zustellung"]},
    ]
    assert fl.required_facts_of_type(setting, "Auftrag") == (
        "Auftraggeber",
        "Ort",
        "Zustellung",
    )
    assert fl.required_facts_of_type(setting, "Unbekannt") == ()


def test_value_lists_and_allowed_terms():
    lists = {"roles": ("Auftraggeber", "Planer")}
    assert fl.allowed(lists, "roles", "auftraggeber")
    assert not fl.allowed(lists, "roles", "Gast") and not fl.allowed(lists, "missing", "x")
    d = document(parties=[company("Auftraggeber", "Alpha"), company("Gast", "Beta")])
    items = fl.compose([d], fl.Rules(roles=("Auftraggeber",)))
    assert [e.content["name"] for e in items.entries] == ["Alpha"]


def test_not_taken_over_company_appointment_amount():
    d = document(
        appointments=[appointment("Zustellung", "2026-07-17")],
        parties=[company("Auftraggeber", "Müller Bau GmbH"), company("Planer", "Gamma AG")],
        amounts=[{"type": "Angebot", "value": "12.345,60 €", "net": "no"}],
    )
    rules = fl.Rules(**GERMAN_RULES)
    items = fl.compose([d], rules)
    inside = "Mueller Bau, Gamma Aktiengesellschaft, 17.07.2026, 12345,60 EUR"
    assert not fl.not_adopt(items, [inside], rules)
    missing = fl.not_adopt(items, ["nichts davon"], rules)
    assert missing.company == ("Müller Bau GmbH", "Gamma AG")
    assert missing.appointments == (("Zustellung", "2026-07-17"),)
    assert missing.amounts == ("Angebot 12.345,60 €",)
    part = fl.not_adopt(items, ["Gamma AG, 2026-07-17"], rules)
    assert part.company == ("Müller Bau GmbH",) and part.appointments == () and part.amounts


def test_not_taken_over_month_appointment_in_german_form():
    items = fl.compose([document(appointments=[appointment("Zustellung", "2025-05")])])
    assert not fl.not_adopt(items, ["Zustellung ab 05.2025"])
    missing = fl.not_adopt(items, ["nichts davon"])
    assert missing.appointments == (("Zustellung", "2025-05"),)


def test_same_content_counts_once():
    a = fl.Source(
        checksum="1" * 64,
        rel_path="a.pdf",
        facts={"document_type": "Auftrag", "parties": [company("Auftraggeber", "Alpha GmbH")]},
    )
    b = fl.Source(checksum="1" * 64, rel_path="kopie/a.pdf", facts=a.facts)
    line = fl.compose([a, b]).entries[0]
    assert line.count == 1


def test_facts_list_dates_iso():
    d = document("2026-12-15", **_criterion("Gesamtdauer", "12 Wochen"))
    assert "Document dated 2026-12-15" in fl.compose([d]).text
    undated = document("", rel_path="a/b.pdf", **_criterion("Gesamtdauer", "12 Wochen"))
    assert "Document without date: a/b.pdf" in fl.compose([undated]).text
    n = note(
        datetime(2026, 12, 15, 7, 45),
        revokes=[{"group": "appointment", "type": "Zustellung", "value": "2026-07-17"}],
    )
    text = fl.compose([n]).text
    assert "Müller, 2026-12-15 07:45" in text
    assert "Zustellung 2026-07-17" in text


def test_spanish_legal_forms_from_the_language_file():
    """Under `es` the legal forms (S.L., S.A.) do not count when comparing company names."""
    forms = tuple(wording_es.DEFAULTS["features.facts.legal_forms"])
    assert fl.company_key("Kappa S.L.", forms) == fl.company_key("Kappa Sociedad Limitada", forms)
    assert fl.company_key("Kappa S.A.", forms) == fl.company_key("Kappa", forms)
