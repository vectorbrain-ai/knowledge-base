"""Tests of `shape_change`: what a change of the page shape means for finished dossiers."""

import copy

import pytest

from vbkb.config import dossier_templates, page_shape
from vbkb.config import settings as settings_
from vbkb.rules import shape_change
from vbkb.rules.shape_change import Reason, Verdict

MISC = "misc"
FIELD = {
    "name": "",
    "type": "text",
    "value_list": "",
    "instruction": "",
    "caption": "",
    "header": False,
    "subfields": [],
}
SECTION = {
    "title": "",
    "source": "ai",
    "script": "",
    "text": "",
    "links": False,
    "snippet": [],
}
TERMS = [{"name": "size", "values": ["small", "large"]}, {"name": "color", "values": ["red"]}]


def _f(name, kind="text", **further):
    return {**FIELD, "name": name, "type": kind, **further}


def _s(part, *fields, instruction="Write it down."):
    return {"part": part, "instruction": instruction, "update": True, "fields": list(fields)}


def _a(title, *snippet, **further):
    return {**SECTION, "title": title, "snippet": list(snippet), **further}


def _page():
    return [
        _a("Edit", source="script", script="edit"),
        _a("Short", _s("short", _f("text"), _f("size", "value", value_list="size")), links=True),
        _a(
            "People",
            _s(
                "people",
                _f("lead"),
                _f("list", "entries", subfields=[_f("who"), _f("since", "date")]),
            ),
        ),
        _a("Numbers", _s("numbers", _f("sum")), source="facts"),
        _a("Dates", _s("dates", _f("start", "date")), source="facts"),
        _a("Legal", source="fixed", text="Internal."),
    ]


def _shape(page, header=(), terms=TERMS, misc=MISC):
    values = {
        "dossier.page": page,
        "dossier.header_fields": list(header),
        "dossier.value_lists": terms,
        "dossier.misc": misc,
        "dossier.misc_caption": "Misc",
    }
    return page_shape.shape(settings_.Settings(start=None, _values=values))


def _judge(old, new, misc=MISC):
    assert old.error == () and new.error == ()
    return shape_change.judge(old, new, misc=misc)


def _changed(change, **further):
    """The judgment after `change` has worked on a copy of the page."""
    page = _page()
    change(page)
    return _judge(_shape(_page()), _shape(page, **further))


def _short(entries):
    return {entry.part: (entry.verdict, entry.reasons) for entry in entries}


def _snippet(page, index):
    return page[index]["snippet"][0]


# --- Only display -----------------------------------------------------------------------------


def test_no_difference_no_entry():
    assert _changed(lambda page: None) == ()


@pytest.mark.parametrize(
    ("change", "part", "reason"),
    [
        (lambda p: p.insert(1, p.pop(2)), "", Reason.ORDER),
        (lambda p: p[5].update(text="Secret."), "", Reason.ORDER),
        (lambda p: p.pop(0), "", Reason.ORDER),
        (lambda p: (p[1].update(links=False), p[2].update(links=True)), "", Reason.ORDER),
        (lambda p: _snippet(p, 1)["fields"].reverse(), "short", Reason.ORDER),
        (lambda p: p[1].update(title="Brief"), "short", Reason.TITLE),
        (lambda p: _snippet(p, 1)["fields"][0].update(caption="Text"), "short", Reason.CAPTION),
        (lambda p: _snippet(p, 1)["fields"][0].update(header=True), "short", Reason.IN_HEADER),
        (lambda p: _snippet(p, 1)["fields"].pop(), "short", Reason.FIELD_REMOVED),
        (
            lambda p: _snippet(p, 2)["fields"][1]["subfields"].pop(),
            "people",
            Reason.FIELD_REMOVED,
        ),
        (lambda p: p.pop(2), "people", Reason.PART_REMOVED),
        (lambda p: p.pop(3), "numbers", Reason.PART_REMOVED),
    ],
)
def test_only_display(change, part, reason):
    (entry,) = _changed(change)
    assert (entry.part, entry.verdict, entry.reasons) == (part, Verdict.DISPLAY, (reason,))
    assert not entry.all_facts and shape_change.orders([entry]) == ()


def test_a_whole_snippet_in_another_section_of_the_same_source_is_display():
    def move(page):
        page[1]["snippet"].append(page.pop(2)["snippet"][0])

    entries = _changed(move)
    assert {e.verdict for e in entries} == {Verdict.DISPLAY}
    assert _short(entries)["people"] == (Verdict.DISPLAY, (Reason.TITLE,))


def test_a_section_that_turns_into_fixed_text_loses_its_snippet():
    entries = _changed(lambda p: p[2].update(source="fixed", text="Nobody."))
    assert _short(entries)["people"] == (Verdict.DISPLAY, (Reason.PART_REMOVED,))
    assert shape_change.orders(entries) == ()


# --- Filled without an order ------------------------------------------------------------------


def test_a_new_snippet_fills_itself():
    (entry,) = _changed(lambda p: p.append(_a("Extra", _s("extra", _f("text")))))
    assert entry == shape_change.Entry(
        part="extra",
        title="Extra",
        verdict=Verdict.FILLS_ITSELF,
        reasons=(Reason.NEW_PART,),
        all_facts=False,
    )


def test_a_new_file_name_is_a_new_snippet_and_a_removed_one():
    entries = _changed(lambda p: _snippet(p, 1).update(part="brief"))
    assert _short(entries) == {
        "brief": (Verdict.FILLS_ITSELF, (Reason.NEW_PART,)),
        "short": (Verdict.DISPLAY, (Reason.PART_REMOVED,)),
    }


def test_a_new_facts_snippet_rewrites_all_facts():
    (entry,) = _changed(lambda p: p.append(_a("More", _s("more", _f("x")), source="facts")))
    assert (entry.part, entry.verdict, entry.all_facts) == ("more", Verdict.FILLS_ITSELF, True)


# --- Refill with an order ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda p: _snippet(p, 2)["fields"].append(_f("deputy")), Reason.FIELD_NEW),
        (
            lambda p: _snippet(p, 2)["fields"][1]["subfields"].append(_f("role")),
            Reason.FIELD_NEW,
        ),
    ],
)
def test_a_new_field_needs_an_order(change, reason):
    entries = _changed(change)
    assert _short(entries) == {"people": (Verdict.REFILL, (reason,))}
    assert shape_change.orders(entries) == ("people",)


@pytest.mark.parametrize("subfield", [False, True])
def test_another_technical_name_needs_an_order(subfield):
    def rename(page):
        field = _snippet(page, 2)["fields"][1 if subfield else 0]
        (field["subfields"][0] if subfield else field)["name"] = "boss"

    (entry,) = _changed(rename)
    assert entry.verdict is Verdict.REFILL
    assert entry.reasons == (Reason.FIELD_NEW, Reason.FIELD_REMOVED)


def test_a_field_from_another_snippet_orders_only_the_target():
    def move(page):
        _snippet(page, 2)["fields"].append(_snippet(page, 1)["fields"].pop(0))

    entries = _changed(move)
    assert _short(entries) == {
        "short": (Verdict.DISPLAY, (Reason.FIELD_REMOVED,)),
        "people": (Verdict.REFILL, (Reason.FIELD_MOVED,)),
    }


def test_a_field_moved_into_the_subfields_needs_an_order():
    def move(page):
        fields = _snippet(page, 2)["fields"]
        fields[1]["subfields"].append(_snippet(page, 1)["fields"].pop(0))

    entries = _changed(move)
    assert _short(entries)["people"] == (Verdict.REFILL, (Reason.FIELD_MOVED,))


def test_an_order_for_a_facts_snippet_names_all_facts():
    (entry,) = _changed(lambda p: _snippet(p, 3)["fields"].append(_f("tax")))
    assert (entry.part, entry.verdict, entry.all_facts) == ("numbers", Verdict.REFILL, True)


def test_header_fields():
    old = _shape(_page(), [_f("place"), _f("phase", "value", value_list="size")])
    new = _shape(_page(), [_f("place"), _f("phase", "value", value_list="size"), _f("chief")])
    (entry,) = _judge(old, new)
    assert (entry.part, entry.title) == ("header", "")
    assert (entry.verdict, entry.reasons) == (Verdict.REFILL, (Reason.FIELD_NEW,))
    assert shape_change.orders([entry]) == ("header",)
    (entry,) = _judge(new, old)
    assert (entry.verdict, entry.reasons) == (Verdict.DISPLAY, (Reason.FIELD_REMOVED,))


def test_a_field_between_header_and_snippet_orders_the_target():
    page = _page()
    _snippet(page, 1)["fields"].append(_f("place", header=True))
    in_header, in_snippet = _shape(_page(), [_f("place")]), _shape(page)
    assert _short(_judge(in_header, in_snippet)) == {
        "short": (Verdict.REFILL, (Reason.FIELD_MOVED,)),
        "header": (Verdict.DISPLAY, (Reason.FIELD_REMOVED,)),
    }
    assert shape_change.orders(_judge(in_snippet, in_header)) == ("header",)


# --- Stays until somebody orders it -----------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        lambda p: _snippet(p, 2).update(instruction="Write more."),
        lambda p: _snippet(p, 2)["fields"][0].update(instruction="Only one."),
        lambda p: _snippet(p, 2)["fields"][1]["subfields"][0].update(instruction="Name."),
    ],
)
def test_a_changed_instruction_stays(change):
    assert _short(_changed(change)) == {"people": (Verdict.KEEP, (Reason.INSTRUCTION,))}


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        (["small", "large", "huge"], {"short": (Verdict.KEEP, (Reason.VALUE_LIST,))}),
        (["small"], {"short": (Verdict.KEEP, (Reason.TERMS_REMOVED,))}),
        (["large", "small"], {}),
    ],
)
def test_a_changed_value_list_stays(values, expected):
    entries = _changed(lambda p: None, terms=[{"name": "size", "values": values}, TERMS[1]])
    assert _short(entries) == expected


def test_a_removed_term_makes_only_its_dossiers_missing():
    """Why `TERMS_REMOVED` is a reason of its own."""
    new = _shape(_page(), terms=[{"name": "size", "values": ["small"]}])
    assert "short" in new.missing("ai", {"short": {"size": "large"}, "people": {}})
    assert new.missing("ai", {"short": {"size": "small"}, "people": {}}) == ()


def test_another_value_list_at_the_field():
    entries = _changed(lambda p: _snippet(p, 1)["fields"][1].update(value_list="color"))
    assert _short(entries) == {"short": (Verdict.KEEP, (Reason.TERMS_REMOVED,))}


# --- Type and source --------------------------------------------------------------------------

VALUES = {
    "text": "2025",
    "case": "2025",
    "date": "2025",
    "value": "2025",
    "texts": ["2025"],
    "values": ["2025"],
    "period": {"from": "2025"},
    "entries": [{"who": "2025"}],
}


def _typed(kind):
    further = {"value_list": "year"} if kind in ("value", "values") else {}
    if kind == "entries":
        further["subfields"] = [_f("who")]
    page = [_a("Short", _s("short", _f("x", kind, **further)), links=True)]
    return _shape(page, terms=[{"name": "year", "values": ["2025"]}])


@pytest.mark.parametrize("before", page_shape.FIELD_TYPE)
@pytest.mark.parametrize("now", page_shape.FIELD_TYPE)
def test_a_changed_type_follows_what_counts_as_missing(before, now):
    """Fills itself exactly if the old value no longer fits, otherwise an order."""
    old, new = _typed(before), _typed(now)
    entries = _judge(old, new)
    parts = {"short": {"x": VALUES[before]}}
    assert old.missing("ai", parts) == ()
    if before == now:
        assert entries == ()
    elif new.missing("ai", parts):
        assert _short(entries) == {"short": (Verdict.FILLS_ITSELF, (Reason.TYPE_UNFIT,))}
    else:
        assert _short(entries) == {"short": (Verdict.REFILL, (Reason.TYPE,))}


def test_a_changed_source_stays_because_the_content_still_fits():
    entries = _changed(lambda p: p[2].update(source="facts"))
    assert _short(entries) == {"people": (Verdict.KEEP, (Reason.SOURCE,))}
    assert entries[0].all_facts
    entries = _changed(lambda p: p[3].update(source="ai"))
    assert _short(entries) == {"numbers": (Verdict.KEEP, (Reason.SOURCE,))}
    assert not entries[0].all_facts


def test_the_first_facts_snippet_of_all_fills_itself():
    page = [_a("Short", _s("short", _f("text")), links=True)]
    facts = [{**copy.deepcopy(page[0]), "source": "facts"}]
    (entry,) = _judge(_shape(page), _shape(facts))
    assert (entry.verdict, entry.reasons) == (Verdict.FILLS_ITSELF, (Reason.FIRST_FACTS,))
    assert entry.all_facts


# --- Facts snippets are written together ------------------------------------------------------


@pytest.mark.parametrize(
    "trigger",
    [
        lambda p: _snippet(p, 3)["fields"].append(_f("tax")),
        lambda p: p.append(_a("More", _s("more", _f("x")), source="facts")),
    ],
)
@pytest.mark.parametrize(
    ("change", "part", "reason"),
    [
        (lambda p: _snippet(p, 4).update(instruction="Exactly."), "dates", Reason.INSTRUCTION),
        (lambda p: p[2].update(source="facts"), "people", Reason.SOURCE),
    ],
)
def test_facts_snippets_are_written_along_with_another_one(trigger, change, part, reason):
    entries = _changed(lambda p: (trigger(p), change(p)))
    assert _short(entries)[part] == (Verdict.FILLS_ITSELF, (Reason.WITH_FACTS, reason))
    assert part not in shape_change.orders(entries)
    assert all(entry.all_facts for entry in entries)


def test_a_type_that_no_longer_fits_is_written_along_in_every_dossier():
    def change(page):
        _snippet(page, 3)["fields"].append(_f("tax"))
        _snippet(page, 4)["fields"][0]["type"] = "period"

    assert _short(_changed(change))["dates"] == (
        Verdict.FILLS_ITSELF,
        (Reason.WITH_FACTS, Reason.TYPE_UNFIT),
    )


def test_the_first_facts_snippet_next_to_a_new_one_keeps_its_own_reason():
    old = [_a("Short", _s("short", _f("text")), links=True)]
    new = [{**copy.deepcopy(old[0]), "source": "facts"}, *_page()[3:4]]
    assert _short(_judge(_shape(old), _shape(new)))["short"] == (
        Verdict.FILLS_ITSELF,
        (Reason.FIRST_FACTS,),
    )


@pytest.mark.parametrize(
    "other",
    [
        lambda p: _snippet(p, 2)["fields"].append(_f("deputy")),  # An AI snippet.
        lambda p: _snippet(p, 3)["fields"][0].update(type="texts"),  # Only some dossiers.
        lambda p: _snippet(p, 3)["fields"][0].update(caption="Sum"),
    ],
)
def test_facts_snippets_stay_if_no_other_one_is_written_everywhere(other):
    entries = _changed(lambda p: (other(p), _snippet(p, 4).update(instruction="Exactly.")))
    assert _short(entries)["dates"] == (Verdict.KEEP, (Reason.INSTRUCTION,))


def test_an_ai_snippet_is_not_written_along_with_the_facts():
    def change(page):
        _snippet(page, 3)["fields"].append(_f("tax"))
        _snippet(page, 2)["instruction"] = "Write more."

    assert _short(_changed(change))["people"] == (Verdict.KEEP, (Reason.INSTRUCTION,))


# --- Name that differs only in case -----------------------------------------------------------


def test_a_name_that_differs_only_in_case_is_no_new_snippet():
    assert _changed(lambda p: _snippet(p, 1).update(part="Short")) == ()


def test_a_new_field_under_a_name_that_differs_only_in_case_needs_an_order():
    def change(page):
        _snippet(page, 1)["part"] = "Short"
        _snippet(page, 1)["fields"].append(_f("extra"))
        _snippet(page, 2)["fields"].append(_f("text"))

    entries = _changed(change)
    assert _short(entries) == {
        "Short": (Verdict.REFILL, (Reason.FIELD_NEW,)),
        "people": (Verdict.REFILL, (Reason.FIELD_NEW,)),
    }
    assert shape_change.orders(entries) == ("Short", "people")


# --- What does not count ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "change",
    [
        lambda p: _snippet(p, 1).update(instruction="  Write it down.\n"),
        lambda p: _snippet(p, 1)["fields"][0].update(instruction=" \n"),
        lambda p: _snippet(p, 1).update(update=False),
    ],
)
def test_space_around_an_instruction_and_the_update_switch_do_not_count(change):
    assert _changed(change) == ()


def test_only_display_at_a_facts_snippet_rewrites_no_facts():
    (entry,) = _changed(lambda p: _snippet(p, 3)["fields"][0].update(caption="Sum"))
    assert (entry.verdict, entry.all_facts) == (Verdict.DISPLAY, False)


def test_a_new_subfield_called_like_the_misc_field_is_a_new_field():
    entries = _changed(lambda p: _snippet(p, 2)["fields"][1]["subfields"].append(_f(MISC)))
    assert _short(entries) == {"people": (Verdict.REFILL, (Reason.FIELD_NEW,))}


# --- Misc field, several changes, templates, invalid --------------------------------------------


def test_the_misc_field_is_not_a_new_field():
    assert _judge(_shape(_page(), misc=""), _shape(_page())) == ()


def test_several_changes_at_once_the_strongest_verdict_counts():
    def change(page):
        people = _snippet(page, 2)
        people["instruction"] = "Write more."
        people["fields"].append(_f("deputy"))
        _snippet(page, 1)["fields"][0]["caption"] = "Text"
        _snippet(page, 3)["instruction"] = "Exactly."
        page.append(_a("Extra", _s("extra", _f("text"))))

    entries = _changed(change, header=[_f("place")])
    assert _short(entries) == {
        "short": (Verdict.DISPLAY, (Reason.CAPTION,)),
        "people": (Verdict.REFILL, (Reason.FIELD_NEW, Reason.INSTRUCTION)),
        "numbers": (Verdict.KEEP, (Reason.INSTRUCTION,)),
        "extra": (Verdict.FILLS_ITSELF, (Reason.NEW_PART,)),
        "header": (Verdict.REFILL, (Reason.FIELD_NEW,)),
    }
    assert shape_change.orders(entries) == ("people", "header")


def _template_shapes():
    for template in dossier_templates.of_language("en"):
        values = template["settings"]
        yield _shape(*(values[key] for key in dossier_templates.SETTINGS))


def test_a_whole_template_over_an_existing_shape():
    templates = list(_template_shapes())
    assert templates
    page = _page()
    # A part of the same name with other fields, so that the template also needs an order.
    shared = templates[0].snippet("ai")[0].part
    if shared != "short":
        _snippet(page, 1)["part"] = shared
    old, new = _shape(page), templates[0]
    entries = _judge(old, new)
    by_part = _short(entries)
    for source in page_shape.WITH_SNIPPETS:
        for snippet in new.snippet(source):
            expected = Verdict.REFILL if snippet.part == shared else Verdict.FILLS_ITSELF
            assert by_part[snippet.part][0] is expected, snippet.part
    assert by_part["people"] == (Verdict.DISPLAY, (Reason.PART_REMOVED,))
    assert shared in shape_change.orders(entries)
    assert ("header" in shape_change.orders(entries)) is bool(new.header_fields)
    assert _judge(new, new) == ()


def test_an_invalid_shape_gets_no_judgment():
    good, empty = _shape(_page()), _shape([])
    twice = _shape([*_page(), _page()[2]])
    for bad in (empty, twice):
        assert bad.error
        assert shape_change.judge(good, bad, misc=MISC) is None
        assert shape_change.judge(bad, good, misc=MISC) is None


# --- Ordered in the same change ---------------------------------------------------------------


def test_ordered_parts_are_written_anew():
    """Facts parts along with it; a new part, the header without fields and unknown names not."""
    page = _page()
    new = copy.deepcopy(page)
    _snippet(new, 4)["instruction"] = "Write less."
    new.append(_a("New", _s("new", _f("x"))))
    entries = shape_change.judge(
        _shape(page), _shape(new), misc=MISC, ordered={"short", "numbers", "new", "header", "gone"}
    )
    assert _short(entries) == {
        "short": (Verdict.REFILL, (Reason.ORDERED,)),
        "numbers": (Verdict.REFILL, (Reason.ORDERED,)),
        "dates": (Verdict.FILLS_ITSELF, (Reason.WITH_FACTS, Reason.INSTRUCTION)),
        "new": (Verdict.FILLS_ITSELF, (Reason.NEW_PART,)),
    }


def test_ordered_header():
    shape = _shape(_page(), header=[_f("client")])
    entries = shape_change.judge(shape, shape, misc=MISC, ordered={"header"})
    assert _short(entries) == {"header": (Verdict.REFILL, (Reason.ORDERED,))}
