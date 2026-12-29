"""Tests of the list of contradictions: recognizing, inserting, resolving and reading."""

import dataclasses
import json
import re
from datetime import datetime
from types import SimpleNamespace

import pytest

from vbkb.rules import findings
from vbkb.rules.findings import (
    CONTRADICTION,
    UNCLEAR,
    Finding,
    Judgement,
    Kind,
    Place,
    Resolved,
    State,
)

CONTRACT, SUPPLEMENT, LETTER, PLAN = "contract.pdf", "supplement.pdf", "letter.pdf", "plan.pdf"
RESOLVED = Resolved(rel_path=PLAN, reason="names the sum that applies", on="2026-12-20")
TOUCHED = Resolved(rel_path=LETTER, reason="mentions the sum", on="2026-12-21")
SHOW = Judgement(show=True, reason="concerns money", checksum="a" * 64)
HIDE = Judgement(show=False, reason="a spelling", checksum="b" * 64)


def place(rel_path, value, checksum=None):
    checksum = f"sum of {rel_path}" if checksum is None else checksum
    return Place(checksum=checksum, rel_path=rel_path, date="2026-03-09", value=value)


def finding(first, second, subject="Contract sum", **more):
    """A contradiction; `first` and `second` are path, value and perhaps the checksum."""
    return Finding(
        kind=CONTRADICTION,
        subject=subject,
        places=(place(*first), place(*second)),
        what="The two documents differ.",
        found_by="key_facts",
        found_on="2026-12-28",
        **more,
    )


def unclear(where, subject="Delivery", **more):
    return Finding(
        kind=UNCLEAR,
        subject=subject,
        places=(place(*where),),
        what="Can be read in two ways.",
        found_by="key_facts",
        found_on="2026-12-28",
        **more,
    )


def inserted(*new):
    return findings.insert((), new)


SUM = finding((CONTRACT, "18.200 €"), (SUPPLEMENT, "18.900 EUR"))


# --- The same entry ---------------------------------------------------------------------------


def test_same_values_and_one_shared_document_is_the_same():
    again = finding((SUPPLEMENT, "18.900,00 €"), (LETTER, "18.200,00 €"))
    first = inserted(SUM)
    assert findings.insert(first, [again]) == first
    assert len(inserted(SUM, again)) == 1


@pytest.mark.parametrize(
    "shared", [(CONTRACT, "18.200 €", "new sum"), ("moved.pdf", "18.200 €", f"sum of {CONTRACT}")]
)
def test_path_or_checksum_makes_a_document_shared(shared):
    again = finding(shared, (LETTER, "18.900 €"))
    assert len(inserted(SUM, again)) == 1


def test_spelled_out_euro_is_the_same_amount():
    again = finding((CONTRACT, "18.200 Euro"), (LETTER, "18.900,00 EURO"))
    assert len(inserted(SUM, again)) == 1


def test_missing_checksums_are_no_shared_document():
    first = finding((CONTRACT, "18.200 €", ""), (SUPPLEMENT, "18.900 €", ""))
    other = finding((LETTER, "18.200 €", ""), (PLAN, "18.900 €", ""))
    assert len(inserted(first, other)) == 2


def test_dates_count_in_every_full_notation():
    first = finding((CONTRACT, "2026-03-09"), (SUPPLEMENT, "2026-04-01"), subject="Start")
    again = finding((CONTRACT, "9.3.2026"), (SUPPLEMENT, "01.04.2026"), subject="start")
    assert len(inserted(first, again)) == 1


def test_other_value_is_a_new_finding():
    other = finding((CONTRACT, "18.200 €"), (LETTER, "19.100 €"))
    items = inserted(SUM, other)
    assert [f.places for f in items] == [SUM.places, other.places]
    assert items[0].id != items[1].id


@pytest.mark.parametrize(
    "values", [("3", "4"), ("18.200 €", "18.900 €"), ("14.03.2026", "21.03.2026")]
)
def test_same_values_of_another_subject_stay_apart(values):
    """Otherwise the second would be settled with the first."""
    places = tuple(zip((CONTRACT, SUPPLEMENT), values, strict=True))
    pumps, doors = finding(*places, subject="Pumps"), finding(*places, subject="Doors")
    items = inserted(pumps, doors, dataclasses.replace(pumps, subject="pumps "))
    assert [f.subject for f in items] == ["Pumps", "Doors"]
    assert inserted(pumps)[0].id != inserted(doors)[0].id


@pytest.mark.parametrize(
    ("value", "other"),
    [
        ("1,5 m", "15 m"),
        ("1.12.26", "11.2.26"),
        ("-5 °C", "5 °C"),
        ("€12,500", "€12,504"),  # English thousands; read as decimals both would be 12.50
        ("да", "нет"),  # nothing is left of either in the plain form
    ],
)
def test_values_only_alike_in_plain_letters_stay_apart(value, other):
    first = finding((CONTRACT, value), (SUPPLEMENT, "100"))
    assert len(inserted(first, finding((CONTRACT, other), (SUPPLEMENT, "100")))) == 2


def test_subjects_without_plain_letters_stay_apart():
    first = finding((CONTRACT, "3"), (SUPPLEMENT, "4"), subject="насосы")
    assert len(inserted(first, dataclasses.replace(first, subject="двери"))) == 2


def test_other_values_ignore_case_and_characters():
    first = finding((CONTRACT, "Müller & Co."), (SUPPLEMENT, "Meier"), subject="Client")
    again = finding((CONTRACT, "MUELLER & CO"), (SUPPLEMENT, "meier"), subject="client")
    assert len(inserted(first, again)) == 1


def test_same_values_in_other_documents_stay_apart():
    other = finding((LETTER, "18.200 €"), (PLAN, "18.900 €"))
    assert len(inserted(SUM, other)) == 2


def test_unclear_is_recognized_by_its_one_place():
    first = unclear((CONTRACT, "in two weeks"))
    items = inserted(first, unclear((CONTRACT, "In two weeks.")), unclear((LETTER, "in two weeks")))
    assert [f.places[0].rel_path for f in items] == [CONTRACT, LETTER]


# --- Insert and resolve --------------------------------------------------------------------------


def test_insert_never_removes():
    items = inserted(SUM, unclear((CONTRACT, "soon")))
    assert findings.insert(items, []) == items
    more = findings.insert(items, [unclear((PLAN, "later"))])
    assert more[:2] == items and len(more) == 3
    assert findings.resolve(items, []) == items


def test_reported_again_opens_a_resolved_one():
    items = inserted(SUM)
    resolved = findings.resolve(items, [(items[0].id, RESOLVED)])
    assert resolved[0].resolved == RESOLVED
    assert findings.insert(resolved, [SUM]) == items


def test_resolve_finds_every_id_and_keeps_the_first_reason():
    items = inserted(dataclasses.replace(SUM, id="aaaaaa", also=("bbbbbb",)))
    resolved = findings.resolve(items, [("bbbbbb", RESOLVED), ("cccccc", RESOLVED)])
    assert [f.resolved for f in resolved] == [RESOLVED]
    later = dataclasses.replace(RESOLVED, reason="another one")
    assert findings.resolve(resolved, [("aaaaaa", later)]) == resolved


def test_touch_names_the_document_until_another_one_does():
    items = inserted(dataclasses.replace(SUM, id="aaaaaa", also=("bbbbbb",)))
    touched = findings.touch(items, [("bbbbbb", TOUCHED), ("cccccc", TOUCHED)])
    assert touched == (dataclasses.replace(items[0], touched=TOUCHED),)
    again = dataclasses.replace(TOUCHED, reason="in other words", on="2026-12-24")
    assert findings.touch(touched, [("aaaaaa", again)]) == touched
    other = dataclasses.replace(again, rel_path=PLAN)
    assert findings.touch(touched, [("aaaaaa", other)])[0].touched == other


def test_reported_again_keeps_the_document_that_touches_it():
    items = findings.touch(inserted(SUM), [(inserted(SUM)[0].id, TOUCHED)])
    assert findings.insert(items, [SUM]) == items


def test_judgement_brought_along_applies():
    items = findings.insert(inserted(SUM), [dataclasses.replace(SUM, filter=HIDE)])
    assert items[0].filter == HIDE
    items = findings.insert(items, [dataclasses.replace(SUM, filter=SHOW)])
    assert items[0].filter == SHOW
    assert findings.insert(items, [SUM]) == items


# --- Ids -----------------------------------------------------------------------------------------


def test_second_id_goes_to_also():
    items = inserted(SUM)
    brought = dataclasses.replace(SUM, id="a3f9c1")
    items = findings.insert(items, [brought, brought])
    assert items[0].id == inserted(SUM)[0].id
    assert items[0].also == ("a3f9c1",)


def test_brought_id_stays():
    assert inserted(dataclasses.replace(SUM, id="a3f9c1"))[0].id == "a3f9c1"


def test_brought_id_of_another_finding_is_not_shared():
    """One line in the notes would otherwise settle both."""
    other = finding((LETTER, "5 €"), (PLAN, "6 €"))
    brought = dataclasses.replace(other, id="a3f9c1")
    items = inserted(dataclasses.replace(SUM, id="a3f9c1"), brought)
    assert [f.id for f in items] == ["a3f9c1", inserted(other)[0].id]
    assert findings.insert(items, [brought]) == items


def test_id_is_calculated_and_takes_the_next_six_if_assigned():
    first = inserted(SUM)[0].id
    assert re.fullmatch("[0-9a-f]{6}", first)
    turned = dataclasses.replace(SUM, places=SUM.places[::-1])
    assert inserted(turned)[0].id == first
    occupied = unclear((PLAN, "soon"), id="ffffff", also=(first,))
    second = inserted(occupied, SUM)[1].id
    assert re.fullmatch("[0-9a-f]{6}", second) and second != first


def test_an_id_has_a_letter(monkeypatch):
    """Six digits in brackets are a case number, brought along or calculated."""
    monkeypatch.setattr(findings.checksum, "from_bytes", lambda _: "240815" + "a3f9c1" * 9)
    (item,) = inserted(dataclasses.replace(SUM, id="240816", also=("240817",)))
    assert (item.id, item.also) == ("a3f9c1", ())


def test_id_stays_when_a_document_changes():
    items = inserted(SUM)
    changed = finding((CONTRACT, "18.200 €", "new sum"), (SUPPLEMENT, "18.900 €"))
    assert [f.id for f in findings.insert(items, [changed])] == [items[0].id]


def test_a_path_that_is_no_valid_text_gets_an_id():
    assert inserted(unclear(("broken \udc80.pdf", "soon", "")))[0].id


# --- Reading and writing -------------------------------------------------------------------------


def test_dump_and_load_give_the_same():
    items = inserted(
        dataclasses.replace(SUM, also=("a3f9c1",), resolved=RESOLVED, touched=TOUCHED, filter=HIDE),
        unclear((CONTRACT, "soon", "")),
    )
    data = json.loads(json.dumps(findings.dump(items)))
    assert findings.load(data) == items
    assert list(data) == ["findings"]
    assert set(data["findings"][0]) == {
        *("id", "also", "kind", "subject", "places", "what", "found_by", "found_on"),
        *("resolved", "touched", "filter"),
    }


@pytest.mark.parametrize("data", [None, {}, [], "x", {"findings": None}, {"findings": {"a": 1}}])
def test_missing_or_other_file_is_empty(data):
    assert findings.load(data) == ()


GOOD_PLACE = {"rel_path": "a.pdf", "value": "1"}


@pytest.mark.parametrize(
    "broken",
    [
        {"id": "A3F9C1"},
        {"id": "240815"},
        {"id": None},
        {"kind": "guess"},
        {"kind": ["unclear"]},
        {"kind": UNCLEAR},
        {"places": []},
        {"places": 2},
        {"places": [GOOD_PLACE, "x"]},
        {"places": [GOOD_PLACE, {"rel_path": "b.pdf", "value": " "}]},
        {"places": [GOOD_PLACE, {"rel_path": "b.pdf", "value": 2}]},
        {"places": [GOOD_PLACE, {"rel_path": "", "value": "2"}]},
    ],
)
def test_broken_entry_does_not_cost_the_list(broken):
    items = inserted(SUM, unclear((CONTRACT, "soon")))
    data = findings.dump(items)
    data["findings"][0] |= broken
    data["findings"].append("x")
    assert findings.load(data) == items[1:]


@pytest.mark.parametrize(
    "broken",
    [
        {"resolved": {"rel_path": PLAN}},
        {"resolved": "yes"},
        {"touched": {"rel_path": PLAN}},
        {"filter": {"show": "no", "reason": "", "checksum": ""}},
        {"filter": {"show": False, "reason": ""}},
        {"also": "a3f9c1"},
        {"also": [1, None, "xyz", "240815"]},
    ],
)
def test_broken_addition_leaves_the_finding_open(broken):
    items = inserted(SUM)
    data = findings.dump(items)
    data["findings"][0] |= broken
    assert findings.load(data) == items


def test_missing_words_do_not_cost_the_finding():
    data = findings.dump(inserted(SUM))
    entry = data["findings"][0]
    data["findings"] = [{field: entry[field] for field in ("id", "kind", "places")}]
    entry["places"][0]["date"] = None
    (item,) = findings.load(data)
    assert (item.subject, item.what, item.places[0].date) == ("", "", "")


def test_a_finding_without_evidence_cannot_be_made():
    with pytest.raises(ValueError):
        unclear((CONTRACT, ""))
    with pytest.raises(ValueError):
        dataclasses.replace(SUM, kind=UNCLEAR)


# --- Settling in the notes --------------------------------------------------------------------


def note(minute, text):
    """A correction of the notes, written at 10:`minute`."""
    time = None if minute is None else datetime(2026, 12, 28, 10, minute)
    return SimpleNamespace(time=time, text=text, checksum=f"{minute} {text}")


@pytest.mark.parametrize(
    ("text", "mark", "without"),
    [
        ("[a3f9c1] 18.200 € applies", ("a3f9c1", Kind.APPLIES), "18.200 € applies"),
        ("[a3f9c1-] is none", ("a3f9c1", Kind.NONE), "is none"),
        ("[a3f9c1?] open again", ("a3f9c1", Kind.REOPENED), "open again"),
        ("[a3f9c1-]", ("a3f9c1", Kind.NONE), ""),
        ("18.200 € applies [a3f9c1]", None, "18.200 € applies [a3f9c1]"),
        ("[a3f9c] five", None, "[a3f9c] five"),
        ("[a3f9c1!] other sign", None, "[a3f9c1!] other sign"),
        ("[see plan] text", None, "[see plan] text"),
        ("[240815] a case number", None, "[240815] a case number"),
        ("[240815-] a case number", None, "[240815-] a case number"),
        ("[24081a] 18.200 € applies", ("24081a", Kind.APPLIES), "18.200 € applies"),
    ],
)
def test_mark_stands_at_the_beginning(text, mark, without):
    assert findings.mark(text) == mark
    assert findings.without_mark(text) == without


PLAIN = note(0, "Delivery on Monday")
APPLIES = note(1, "[a3f9c1] 18.200 € applies")
NONE = note(2, "[a3f9c1-] is none")
REOPENED = note(3, "[a3f9c1?] not certain after all")


@pytest.mark.parametrize(
    ("notes", "line", "fact", "correction"),
    [
        ([PLAIN], PLAIN, True, True),
        ([APPLIES], APPLIES, True, True),
        ([APPLIES, NONE], APPLIES, False, False),
        ([APPLIES, REOPENED], APPLIES, False, False),
        ([NONE], NONE, False, False),
        ([REOPENED], REOPENED, False, True),
        ([REOPENED, note(4, "[a3f9c1-] is none")], REOPENED, False, False),
        # Another entry of the list settles nothing here.
        ([APPLIES, note(4, "[b00000-] is none")], APPLIES, True, True),
        # Nothing said besides the mark: nothing to read, nothing to work in.
        ([note(1, "[a3f9c1]")], note(1, "[a3f9c1]"), False, False),
        ([note(1, "[a3f9c1?]")], note(1, "[a3f9c1?]"), False, False),
        # A day note has no time and settles nothing.
        ([APPLIES, note(None, "[a3f9c1-] is none")], APPLIES, True, True),
    ],
)
def test_what_a_line_counts_as(notes, line, fact, correction):
    for order in (notes, notes[::-1]):
        marks = findings.marks(order, ())
        assert (marks.as_fact(line), marks.as_correction(line)) == (fact, correction)
        assert (line in findings.facts_of(order, ())) is fact


def test_in_the_same_minute_reopened_wins_then_the_upper_line():
    """New lines are written at the top of the block."""
    upper, lower = note(1, "[a3f9c1] 18.900 € applies"), APPLIES
    assert findings.facts_of([upper, lower], ()) == (upper,)
    again = note(1, "[a3f9c1?] open again")
    for order in ([upper, again], [again, upper]):
        assert findings.facts_of(order, ()) == ()
        assert findings.marks(order, ()).as_correction(again)


OPEN = dataclasses.replace(SUM, id="a3f9c1", also=("b00000",))


@pytest.mark.parametrize(
    ("items", "fact", "correction"),
    [
        ([OPEN], False, False),
        # Not entered yet, or the list is lost: each id for itself.
        ([], True, True),
        ([dataclasses.replace(OPEN, also=()), dataclasses.replace(OPEN, id="b00000")], True, True),
    ],
)
def test_the_ids_of_one_finding_share_their_latest_line(items, fact, correction):
    settled = note(1, "[b00000] 18.200 € applies")
    for order in ([settled, REOPENED], [REOPENED, settled]):
        marks = findings.marks(order, items)
        assert (marks.as_fact(settled), marks.as_correction(settled)) == (fact, correction)
        assert (marks.as_fact(REOPENED), marks.as_correction(REOPENED)) == (False, True)
        assert (settled in findings.facts_of(order, items)) is fact


def test_a_line_not_yet_in_the_list_is_no_fact():
    assert findings.facts_of([note(1, "[c00000-] is none, a typing error")], [OPEN]) == ()


def test_notes_with_the_same_case_number_are_all_facts():
    notes = (note(1, "[240815] Delivery on Monday"), note(2, "[240815] Pickup on Friday"))
    assert findings.facts_of(notes, [OPEN]) == notes


RESOLVED_ONE = dataclasses.replace(OPEN, resolved=RESOLVED)
HIDDEN = dataclasses.replace(OPEN, filter=HIDE)


@pytest.mark.parametrize(
    ("item", "notes", "checksum", "expected"),
    [
        (OPEN, [PLAIN], HIDE.checksum, State.OPEN),
        (dataclasses.replace(OPEN, filter=SHOW), [], HIDE.checksum, State.OPEN),
        (HIDDEN, [], HIDE.checksum, State.FILTERED),
        (HIDDEN, [], "", State.OPEN),
        (HIDDEN, [], SHOW.checksum, State.OPEN),  # hidden by another filter text
        (RESOLVED_ONE, [], HIDE.checksum, State.RESOLVED),
        (dataclasses.replace(HIDDEN, resolved=RESOLVED), [], HIDE.checksum, State.RESOLVED),
        (dataclasses.replace(OPEN, touched=TOUCHED), [], HIDE.checksum, State.OPEN),
        (RESOLVED_ONE, [APPLIES], HIDE.checksum, State.SETTLED),
        (HIDDEN, [NONE], HIDE.checksum, State.SETTLED),
        (OPEN, [note(1, "[a3f9c1-]")], HIDE.checksum, State.SETTLED),
        (OPEN, [note(1, "[c00000-] is none")], HIDE.checksum, State.OPEN),
        (RESOLVED_ONE, [APPLIES, REOPENED], HIDE.checksum, State.REOPENED),
        (HIDDEN, [REOPENED], HIDE.checksum, State.REOPENED),
        (OPEN, [REOPENED, note(4, "[a3f9c1] 18.200 € applies")], HIDE.checksum, State.SETTLED),
        # A line for the other id counts as well, the latest of all applies.
        (OPEN, [note(1, "[b00000-] is none")], HIDE.checksum, State.SETTLED),
        (OPEN, [APPLIES, note(4, "[b00000?] open again")], HIDE.checksum, State.REOPENED),
        (OPEN, [REOPENED, note(4, "[b00000] 18.200 € applies")], HIDE.checksum, State.SETTLED),
        (OPEN, [note(3, "[b00000] 18.200 € applies"), REOPENED], HIDE.checksum, State.REOPENED),
    ],
)
def test_state(item, notes, checksum, expected):
    marks = findings.marks(notes, [item])
    assert findings.state(item, marks, checksum) is expected


def test_view_shows_open_and_reopened_and_counts_the_others():
    def entry(id_, **more):
        return dataclasses.replace(SUM, id=id_, **more)

    items = [
        entry("a00000"),
        entry("b00000", filter=HIDE),
        entry("c00000", filter=HIDE),
        entry("d00000", resolved=RESOLVED),
        entry("e00000"),
    ]
    marks = findings.marks([note(1, "[c00000?] open again"), note(2, "[e00000-] is none")], items)
    view = findings.view(items, marks, HIDE.checksum)
    assert [item.id for item in view.shown] == ["a00000", "c00000"]
    assert view.further == 3
    view = findings.view(items, marks, "")
    assert [item.id for item in view.shown] == ["a00000", "b00000", "c00000"]
    assert view.further == 2


def test_checksum_of_the_filter_text_ignores_its_margin():
    total = findings.filter_checksum("Show sums from 100 € on.")
    assert re.fullmatch(r"[0-9a-f]{64}", total)
    assert findings.filter_checksum("\n Show sums from 100 € on. \n") == total
    assert findings.filter_checksum("Show sums from 200 € on.") != total


@pytest.mark.parametrize("text", ["", " \n\t"])
def test_empty_filter_text_has_no_checksum(text):
    assert findings.filter_checksum(text) == ""


FILTER = "f" * 64


@pytest.mark.parametrize(
    ("item", "notes", "due"),
    [
        (OPEN, [], True),
        (HIDDEN, [], True),  # hidden by another filter text
        (dataclasses.replace(OPEN, filter=SHOW), [], True),
        (dataclasses.replace(OPEN, filter=dataclasses.replace(SHOW, checksum=FILTER)), [], False),
        (dataclasses.replace(OPEN, filter=dataclasses.replace(HIDE, checksum=FILTER)), [], False),
        (RESOLVED_ONE, [], False),
        (OPEN, [APPLIES], False),
        (OPEN, [NONE], False),
        (OPEN, [REOPENED], False),
    ],
)
def test_to_judge_are_open_ones_without_a_judgement_on_this_text(item, notes, due):
    marks = findings.marks(notes, [item])
    assert findings.to_judge((item,), marks, FILTER) == ((item,) if due else ())
    assert findings.to_judge((item,), marks, "") == ()


def test_judge_replaces_only_the_judgement_of_the_named_ones():
    other = dataclasses.replace(HIDDEN, id="d00000", also=())
    assert findings.judge((HIDDEN, other), {"a3f9c1": SHOW, "e00000": SHOW}) == (
        dataclasses.replace(HIDDEN, filter=SHOW),
        other,
    )


# --- Answer of an AI -----------------------------------------------------------------------------

DOCUMENTS = {
    1: dataclasses.replace(place(CONTRACT, ""), date="2026-03-04"),
    3: dataclasses.replace(place(SUPPLEMENT, ""), date=""),
    4: dataclasses.replace(place(PLAN, ""), date="2026-03-10"),
    5: dataclasses.replace(place(LETTER, ""), date="2026-03-09"),
}


def said(number_1, value_1, number_2, value_2, subject="Contract sum"):
    return {
        "subject": subject,
        "number_1": number_1,
        "value_1": value_1,
        "number_2": number_2,
        "value_2": value_2,
        "what": "The sums differ.",
    }


def accepted(*contradictions, known=(), **more):
    data = {"contradiction": list(contradictions), **more}
    return findings.accept(data, DOCUMENTS, known=known, found_by="key_facts", day="2026-12-28")


def test_accept_takes_the_documents_from_the_numbers():
    result = accepted(said("1", "18.200 €", "Document 3", "18.900 €"))
    assert result == findings.Accepted(
        new=(
            Finding(
                kind=CONTRADICTION,
                subject="Contract sum",
                places=(
                    dataclasses.replace(DOCUMENTS[1], value="18.200 €"),
                    dataclasses.replace(DOCUMENTS[3], value="18.900 €"),
                ),
                what="The sums differ.",
                found_by="key_facts",
                found_on="2026-12-28",
            ),
        ),
        resolved=(),
        dropped=0,
    )


@pytest.mark.parametrize(
    ("number", "taken"),
    [
        ("5", True),
        ("Document 5", True),
        ("Dokument 5", True),
        ("documento 5", True),
        ("Nr. 5", True),
        ("Nr.5", True),
        ("n.º 5", True),
        ("N° 5", True),
        ("#5", True),
        ("Dokument 4, 5", False),
        ("Dokument 4 5", False),
        ("4-5", False),
        ("-5", False),
        ("plan5", False),
        ("plan 5.pdf", False),
        ("plan.pdf 5", False),
        ("Dokument 5 (letter)", False),
        ("Dokument", False),
    ],
)
def test_document_number_may_follow_one_word_of_any_language(number, taken):
    result = accepted(said("1", "18.200 €", number, "18.900 €"))
    assert [item.places[1].rel_path for item in result.new] == [LETTER] * taken
    assert result.dropped == (not taken)


def test_accept_takes_an_unclear_place():
    entry = {"subject": "Delivery", "number_1": "3", "value_1": "week 5", "what": "Which year?"}
    result = accepted(unclear=[entry])
    assert [(f.kind, len(f.places)) for f in result.new] == [(UNCLEAR, 1)]
    assert accepted(unclear=[{**entry, "number_1": "2"}]).dropped == 1


@pytest.mark.parametrize(
    "entry",
    [
        said("1", "18.200 €", "2", "18.900 €"),  # no document 2
        said("1", "18.200 €", "", "18.900 €"),
        said("1", "18.200 €", "supplement.pdf", "18.900 €"),
        said("1", "18.200 €", "3", " "),
        said("1", "18.200 €", "1", "18.200,00 EUR"),
        said("1", "Week 5", "Document 1", "week 5"),
    ],
)
def test_entry_without_evidence_is_dropped_alone(entry):
    result = accepted(entry, said("1", "3", "3", "4"))
    assert (len(result.new), result.dropped) == (1, 1)


def test_two_values_in_the_same_document_are_a_contradiction():
    assert len(accepted(said("1", "18.200 €", "1", "18.900 €")).new) == 1
    assert len(accepted(said("1", "Müller", "1", "Mueller")).new) == 1  # the filter text decides


def test_accept_resolves_only_what_the_job_named_and_with_evidence():
    known = findings.known([dataclasses.replace(SUM, id="a3f9c1")], findings.marks([], ()))
    entries = [
        {"id": "[a3f9c1]", "number": "4", "reason": "names the sum that applies"},
        {"id": "ffffff", "number": "4", "reason": "names the sum that applies"},
        {"id": "a3f9c1", "number": "7", "reason": "names the sum that applies"},
        {"id": "a3f9c1", "number": "4", "reason": ""},
    ]
    how = (("a3f9c1", Resolved(rel_path=PLAN, reason=entries[0]["reason"], on="2026-12-28")),)
    result = accepted(resolved=entries, known=known)
    assert (result.resolved, result.touched, result.dropped) == (how, (), 3)
    result = accepted(touched=entries, known=known)
    assert (result.resolved, result.touched, result.dropped) == ((), how, 3)


def _about(places, document, line="resolved"):
    """What `accept` makes of a line that names `document` for an entry with these places."""
    items = [dataclasses.replace(SUM, id="a3f9c1", places=places)]
    entry = {"id": "a3f9c1", "number": "9", "reason": "names the sum that applies"}
    result = findings.accept(
        {line: [entry]},
        {9: document},
        known=findings.known(items, findings.marks([], ())),
        found_by="key_facts",
        day="2026-12-28",
    )
    return len(result.resolved), len(result.touched), result.dropped


@pytest.mark.parametrize("line", ["resolved", "touched"])
def test_a_place_of_the_entry_says_nothing_new_about_it(line):
    """However young it is, also as a copy or under a new path."""
    young = dataclasses.replace(SUM.places[1], value="", date="2026-12-01")
    assert _about(SUM.places, young, line) == (0, 0, 1)
    assert _about(SUM.places, dataclasses.replace(young, rel_path="copy.pdf"), line) == (0, 0, 1)
    assert _about(SUM.places, dataclasses.replace(young, checksum="new sum"), line) == (0, 0, 1)


@pytest.mark.parametrize(
    ("dates", "day", "resolves"),
    [
        (("2026-03-09", "2026-03-04"), "2026-03-10", True),
        (("2026-03-09", "2026-03-04"), "2026-03-09", False),
        (("2026-03-09", "2026-03-04"), "2026-03-05", False),
        (("2026-03-09", "2026-03-04"), "", False),
        (("2026-03-09", ""), "2026-03-10", False),
        (("", ""), "2026-03-10", False),
    ],
)
def test_only_a_document_newer_than_every_place_resolves(dates, day, resolves):
    """In doubt the entry stays open and names the document."""
    places = tuple(
        dataclasses.replace(place, date=date) for place, date in zip(SUM.places, dates, strict=True)
    )
    document = dataclasses.replace(place(PLAN, ""), date=day)
    assert _about(places, document) == ((1, 0, 0) if resolves else (0, 1, 0))
    assert _about(places, document, "touched") == (0, 1, 0)


def test_known_names_open_ones_first_then_the_newest():
    def item(id_, day, **more):
        return dataclasses.replace(SUM, id=id_, found_on=day, **more)

    items = [
        item("a3f9c1", "2026-12-30"),  # settled in the notes
        item("a00001", "2026-12-01"),
        item("a00002", "2026-12-29", resolved=RESOLVED),
        item("a00003", "2026-12-05", filter=HIDE),  # still open for a new document
        item("a00004", "2026-12-05"),
    ]
    result = findings.known(items, findings.marks([APPLIES], items))
    assert [(k.id, k.open) for k in result] == [
        ("a00004", True),
        ("a00003", True),
        ("a00001", True),
        ("a3f9c1", False),
        ("a00002", False),
    ]
    assert (result[0].subject, result[0].places) == (SUM.subject, SUM.places)
