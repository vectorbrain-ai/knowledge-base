"""Tests of the facts list: precedence of the notes, revocation, companies, fingerprint, "fehlt"."""

import dataclasses
import itertools
import re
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
    assert "- Gesamtdauer: 12 Wochen (Document 1)" in lines
    assert "- Gesamtdauer: 14 Wochen (Document 2)" in lines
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


def test_document_without_date_has_its_path_in_the_list():
    without = document(
        "", rel_path="Angebot/Kalkulation_250610.xlsx", numbers=[{"type": "Nr", "value": "1"}]
    )
    items = fl.compose([without])
    assert [(d.rel_path, d.date) for d in items.documents] == [
        ("Angebot/Kalkulation_250610.xlsx", "")
    ]
    assert "- Nr: 1 (Document 1)" in items.text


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
    for documents in ([young], [old], [young, old]):
        items = fl.compose([*documents, n])
        lines = [z for z in items.text.splitlines() if z.startswith("- Zustellung")]
        [from_note] = [z for z in lines if "a note says otherwise" not in z]
        assert "2026-08-01" in from_note and "Müller, 2026-12-01 14:30" in from_note
        assert len(lines) == len(documents) + 1
        assert "DEVIATES" not in items.text and "move" not in items.text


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
        assert [e.content["value"] for e in items.entries] == ["C"]  # older notes are settled
    assert fl.compose([without, day]).entries[0].content["value"] == "B"


def test_party_from_note_takes_precedence_over_younger_document():
    d = document("2026-11-01", parties=[company("Auftraggeber", "Alpha GmbH", "Alte Straße 1")])
    n = note(TIME1, parties=[company("Auftraggeber", "Alpha GmbH", "Neue Straße 2")])
    text = fl.compose([d, n]).text
    assert "- Auftraggeber: Alpha GmbH, Neue Straße 2 (1 docs) [according to Note by" in text
    assert "Alpha GmbH, Alte Straße 1 (1 docs) [a note says otherwise, Document 1]" in text


def _party_lines(items):
    return [
        (e.content["name"], e.content["postal_address"], e.remark, e.note, e.count, e.documents)
        for e in items.entries
        if e.group == "party"
    ]


def test_other_address_of_the_same_company_stays_visible_beside_a_note():
    def client(address):
        return {"parties": [company("Auftraggeber", "Alpha GmbH", address)]}

    n = note(TIME1, **client("Weg 1"))
    same = document("2026-10-01", **client("weg 1"))
    without = document("2026-10-02", **client(""))
    later = document("2026-12-20", **client("Weg 12"))
    again = document("2026-12-21", **client("Weg 12"))
    third = document("2026-12-22", **client("Weg 3"))
    for rules in (fl.Rules(), fl.Rules(single_role=("Auftraggeber",))):
        confirmed = fl.compose([same, without, n], rules)
        assert _party_lines(confirmed) == [("Alpha GmbH", "Weg 1", "", True, 3, (2, 1))]
        one = fl.compose([same, without, n, later, again], rules)
        assert one.contradictions == ()
        assert _party_lines(one) == [
            ("Alpha GmbH", "Weg 1", "", True, 3, (2, 1)),
            ("Alpha GmbH", "Weg 12", fl.NOTE_DIFFERS, False, 2, (4, 3)),
        ]
        two = fl.compose([same, without, n, later, again, third], rules)
        assert [line[1] for line in _party_lines(two)] == ["Weg 1", "Weg 3", "Weg 12"]
        # The second deviating address makes the case due too, a repeated one does not.
        assert len({i.fingerprint for i in (confirmed, one, two)}) == 3
        assert one.fingerprint == fl.compose([same, n, later], rules).fingerprint


def test_address_of_a_document_applies_where_no_note_names_one():
    old = document("2026-01-01", parties=[company("Auftraggeber", "Alpha GmbH", "Weg 1")])
    new = document("2026-02-01", parties=[company("Auftraggeber", "Alpha GmbH", "Weg 2")])
    n = note(TIME1, parties=[company("Auftraggeber", "Alpha")])
    assert _party_lines(fl.compose([old, new])) == [
        ("Alpha GmbH", "Weg 2", "", False, 2, (2, 1)),
    ]
    assert _party_lines(fl.compose([old, new, n])) == [("Alpha", "Weg 2", "", True, 3, (2, 1))]


def test_every_appointment_of_the_newest_note_applies():
    def on(*days):
        return {"appointments": [appointment("Zustellung", day) for day in days]}

    older = note(TIME1, **on("2026-08-20"))
    n = note(TIME2, **on("2026-08-03", "2026-08-17"))
    confirms = document("2026-11-01", **on("2026-08-03"))
    other = document("2026-11-02", **on("2026-08-09"))
    items = fl.compose([older, n, confirms, other])
    assert [(e.content["from"], e.remark, e.note, e.documents) for e in items.entries] == [
        ("2026-08-09", fl.NOTE_DIFFERS, False, (2,)),
        ("2026-08-03", "", True, (1,)),
        ("2026-08-17", "", True, ()),
    ]


def test_postponement_within_a_note_is_a_move():
    n = note(
        TIME1,
        appointments=[
            appointment("Zustellung", "2026-08-03"),
            appointment("Zustellung", "2026-08-17", "yes"),
        ],
    )
    d = document("2026-11-01", appointments=[appointment("Zustellung", "2026-08-03")])
    items = fl.compose([d, n])
    assert [(e.content["from"], e.remark, e.note, e.documents) for e in items.entries] == [
        ("2026-08-03", "move", True, (1,)),
        ("2026-08-17", "", True, ()),
    ]


def test_every_amount_and_number_of_the_newest_note_applies():
    for group, kind in (("amounts", "Abschlag"), ("numbers", "Auftrag")):

        def values(*given, group=group, kind=kind):
            return {group: [{"type": kind, "value": value} for value in given]}

        older = note(TIME1, **values("400"))
        n = note(TIME2, **values("100", "200"))
        confirms = document("2026-11-01", **values("100"))
        other = document("2026-11-02", **values("300"))
        items = fl.compose([older, n, confirms, other])
        assert [(e.content["value"], e.remark, e.note, e.documents) for e in items.entries] == [
            ("100", "", True, (1,)),
            ("200", "", True, ()),
            ("300", fl.NOTE_DIFFERS, False, (2,)),
        ]


def test_two_companies_of_a_single_role_in_one_note_both_apply():
    n = note(TIME2, parties=[company("Absender", "Alpha"), company("Absender", "Delta")])
    older = note(TIME1, parties=[company("Absender", "Omikron")])
    d = document("2026-01-01", parties=[company("Absender", "Delta AG")])
    e = document("2026-02-01", parties=[company("Absender", "Gamma")])
    rules = fl.Rules(single_role=("Absender",), legal_forms=GERMAN_LEGAL_FORMS)
    items = fl.compose([n, older, d, e], rules)
    assert items.contradictions == ()
    assert _party_lines(items) == [
        ("Alpha", "", "", True, 1, ()),
        ("Delta", "", "", True, 2, (1,)),
        ("Gamma", "", fl.NOTE_DIFFERS, False, 1, (2,)),
    ]


def test_contradiction_on_single_role_is_decided_by_the_note_and_counts():
    d = document(parties=[company("Absender", "Alpha GmbH")])
    e = document(parties=[company("Absender", "Delta AG")])
    n = note(TIME1, parties=[company("Absender", "Alpha")])
    items = fl.compose([d, e, n], fl.Rules(single_role=("Absender",)))
    assert items.contradictions == ()
    line = next(z for z in items.text.splitlines() if "Alpha" in z)
    assert "(2 docs)" in line and "Document 1" in line


def test_single_role_decided_by_a_note_is_no_contradiction():
    d = document("2026-01-01", parties=[company("Absender", "Alpha GmbH")])
    e = document("2026-02-01", parties=[company("Absender", "Delta AG")])
    older = note(TIME1, parties=[company("Absender", "Delta"), company("Absender", "Gamma")])
    newer = note(TIME2, parties=[company("Absender", "Alpha")])
    rules = fl.Rules(single_role=("Absender",))
    items = fl.compose([d, e, older, newer], rules)
    assert items.contradictions == () and "Contradiction" not in items.text
    # The older note is settled by the newer one, the value of the document stays.
    assert [(p.content["name"], p.remark, p.note, p.count) for p in items.entries] == [
        ("Alpha", "", True, 2),
        ("Delta AG", fl.NOTE_DIFFERS, False, 1),
    ]
    assert "- Absender: Delta AG (1 docs) [a note says otherwise, Document 2]" in items.text
    assert items.fingerprint != fl.compose([d, older, newer], rules).fingerprint
    assert not fl.not_adopt(items, ["Alpha"], rules)


def test_later_document_value_stays_visible_beside_a_note():
    def amount(value):
        return {"amounts": [{"type": "Auftragssumme", "value": value, "net": "yes"}]}

    n = note(TIME1, **amount("18.900 €"))
    same = document("2026-11-01", **amount("18.900,00 EUR"))
    later = document("2026-12-20", **amount("19.100 €"))
    before, after = fl.compose([same, n]), fl.compose([same, n, later])
    assert [(e.content["value"], e.remark) for e in before.entries] == [("18.900 €", "")]
    assert [(e.content["value"], e.remark, e.documents) for e in after.entries] == [
        ("18.900 €", "", (1,)),
        ("19.100 €", fl.NOTE_DIFFERS, (2,)),
    ]
    # A contradiction needs two documents: the note's line names the one with its value.
    assert [d.checksum for d in after.documents] == [same.checksum, later.checksum]
    assert "18.900 € net (according to Note by Müller, 2026-12-01 14:30, Document 1)" in after.text
    assert "- Auftragssumme: 19.100 € net (a note says otherwise, Document 2)" in after.text
    assert after.fingerprint != before.fingerprint
    # A document that only confirms the note is no new fact.
    assert before.fingerprint == fl.compose([n]).fingerprint


def test_later_appointment_beside_a_note_leaves_two_documents_to_compare():
    n = note(TIME1, appointments=[appointment("Zustellung", "2026-08-01")])
    same = document("2026-11-01", appointments=[appointment("Zustellung", "2026-08-01")])
    later = document("2026-12-20", appointments=[appointment("Zustellung", "2026-08-15")])
    items = fl.compose([same, n, later])
    assert [(e.content["from"], e.note, e.remark, e.documents) for e in items.entries] == [
        ("2026-08-15", False, fl.NOTE_DIFFERS, (2,)),
        ("2026-08-01", True, "", (1,)),
    ]
    assert [d.checksum for d in items.documents] == [same.checksum, later.checksum]


def test_note_names_the_newest_documents_with_its_value():
    value = {"numbers": [{"type": "Auftrag", "value": "A-1"}]}
    documents = [document(f"2026-0{month}-01", **value) for month in range(1, 6)]
    items = fl.compose([*documents, note(TIME1, **value)])
    assert [e.documents for e in items.entries] == [(3, 2, 1)]
    assert [d.date for d in items.documents] == ["2026-03-01", "2026-04-01", "2026-05-01"]


def test_value_a_note_overrides_is_not_reported_as_not_adopted():
    d = document(
        appointments=[appointment("Zustellung", "2026-07-10")],
        amounts=[{"type": "Angebot", "value": "1.000 €", "net": "no"}],
    )
    n = note(
        TIME1,
        appointments=[appointment("Zustellung", "2026-08-01")],
        amounts=[{"type": "Angebot", "value": "2.000 €", "net": "no"}],
    )
    items = fl.compose([d, n])
    assert len(items.entries) == 4
    missing = fl.not_adopt(items, ["nichts davon"])
    assert missing.appointments == (("Zustellung", "2026-08-01"),)
    assert missing.amounts == ("Angebot 2.000 €",)


def test_fingerprint_counts_that_a_note_differs_for_every_kind():
    site = {"street": "Hauptweg 1", "postal_code": "10115", "location": "Stadt"}
    for facts, other in (
        ({"site": site}, {"site": {**site, "street": "Nebenweg 2"}}),
        ({"numbers": [{"type": "Nr", "value": "1"}]}, {"numbers": [{"type": "Nr", "value": "2"}]}),
        (_criterion("Zugang", "a"), _criterion("Zugang", "b")),
    ):
        # The same document value beside the same note value, once without the note's say on it.
        beside = fl.compose([document(**facts), note(TIME1, **other)]).entries
        plain = [dataclasses.replace(e, remark="") for e in beside]
        assert fl._fingerprint(beside, (), fl.Rules()) != fl._fingerprint(plain, (), fl.Rules())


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
    assert len(location) == 2
    assert "Nebenweg 2" in location[0] and "according to Note by Müller" in location[0]
    assert "Hauptweg 1" in location[1] and "a note says otherwise, Document 1" in location[1]
    number = [z for z in lines if z.startswith("- Auftrag:")]
    assert "A-2" in number[0] and "according to Note" in number[0]
    assert number[1:] == ["- Auftrag: A-1 (a note says otherwise, Document 1)"]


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


def test_revocation_spares_a_company_the_same_note_names():
    """ "X, not Y" with Y only another spelling or a part of the name of X: address and documents
    of X stay, with and without a role in the revocation."""
    rules = fl.Rules(legal_forms=ENGLISH_LEGAL_FORMS)
    right = "Kappa North Ltd"
    for wrong in ("Kapa North Ltd", "Kappa Ltd"):
        for role in ("Client", ""):
            d1 = document("2026-06-01", parties=[company("Client", right, "Way 1")])
            d2 = document("2026-06-02", parties=[company("Client", wrong)])
            n = note(TIME1, parties=[company("Client", right)], **_revoke("party", role, wrong))
            items = fl.compose([d1, d2, n], rules)
            assert _party_lines(items) == [(right, "Way 1", "", True, 3, (2, 1))]
            assert len(items.revokes) == 1


def test_revocation_beside_a_named_company_still_removes_the_others():
    """Another company, and the same company in another role than the one the note names."""
    rules = fl.Rules(legal_forms=ENGLISH_LEGAL_FORMS)
    d = document(parties=[company("Client", "Sigma Ltd"), company("Client", "Kappa Ltd")])
    n = note(
        TIME1, parties=[company("Client", "Kappa Ltd")], **_revoke("party", "Client", "Sigma Ltd")
    )
    assert _party_lines(fl.compose([d, n], rules)) == [("Kappa Ltd", "", "", True, 2, (1,))]
    n = note(
        TIME1, parties=[company("Supplier", "Kappa Ltd")], **_revoke("party", "Client", "Kappa Ltd")
    )
    items = fl.compose([d, n], rules)
    assert {(e.content["role"], e.content["name"]) for e in items.entries} == {
        ("Client", "Sigma Ltd"),
        ("Supplier", "Kappa Ltd"),
    }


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


def test_value_key_is_the_comparison_form_of_every_group():
    site = {"street": "Hauptstraße 1", "postal_code": "10115", "location": "Köln"}
    assert fl.value_key("amount", {"value": "1.234,50 €"}) == "1234.50"
    assert fl.value_key("location", site) == "hauptstrasse1|10115|koeln"
    assert fl.value_key("performance", {"performance": "Lieferung, 2 Stück"}) == "lieferung2stueck"
    assert fl.value_key("number", {"value": "A-1"}) == "a1"
    assert fl.value_key("criterion", {}) == ""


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
    assert fl.amount_normal("100,50 Euro") == "100.50"
    assert fl.amount_normal("10050 Euro") == "10050.00"
    assert fl.amount_normal("10.050 euros") == "10050.00"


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


def test_fingerprint_does_not_know_the_numbers():
    known = {
        "appointments": [appointment("Zustellung", "2026-07-17")],
        "parties": [company("Auftraggeber", "Alpha GmbH")],
    }
    a = document("2026-06-01", **known)
    before, after = fl.compose([a]), fl.compose([a, document("2026-01-01", **known)])
    [appointment_before] = [e for e in before.entries if e.group == "appointment"]
    [appointment_after] = [e for e in after.entries if e.group == "appointment"]
    assert (appointment_before.documents, appointment_after.documents) == ((1,), (2,))
    assert after.fingerprint == before.fingerprint


def test_document_list_names_every_number_used():
    client = company("Auftraggeber", "Alpha GmbH")
    sources = [
        document("2026-01-01", rel_path="old.pdf", parties=[client]),
        document("2026-02-01", rel_path="mail.txt"),  # no fact
        document("2026-03-01", rel_path="a.pdf", parties=[client]),
        document("2026-04-01", rel_path="b.pdf", kind="Rechnung", parties=[client]),
        document("2026-05-01", rel_path="c.pdf", parties=[client]),
        document("2026-06-01", rel_path="d.pdf", parties=[company("Absender", "Beta")]),
        document("2026-07-01", rel_path="e.pdf", parties=[company("Absender", "Delta")]),
        note(TIME1, numbers=[{"type": "Nr", "value": "1"}]),
    ]
    items = fl.compose(sources, fl.Rules(single_role=("Absender",)))
    # Parties name their three newest documents, a contradiction its documents too.
    assert [(d.number, d.rel_path) for d in items.documents] == [
        (1, "a.pdf"),
        (2, "b.pdf"),
        (3, "c.pdf"),
        (4, "d.pdf"),
        (5, "e.pdf"),
    ]
    second = items.documents[1]
    assert (second.checksum, second.date, second.kind) == (
        sources[3].checksum,
        "2026-04-01",
        "Rechnung",
    )
    assert "Alpha GmbH (4 docs) [Document 3, Document 2, Document 1]" in items.text
    assert items.contradictions == (
        "Contradiction for Absender: Delta (1 docs) [Document 5] / Beta (1 docs) [Document 4]",
    )
    used = {int(n) for n in re.findall(r"Document (\d+)", items.text)}
    assert used == {d.number for d in items.documents}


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
    assert fl.compose([d]).documents[0].date == "2026-12-15"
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
