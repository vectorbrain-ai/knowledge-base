"""Tests for `rules.answer_lines`: the answer section of a job and the reader of the lines, both
from the same field table. Every reading rule has its own test; the round trip reads the example
of the section back with the table it came from. Also for `rules.page_lines`: the named blocks here
get their heads from fields of the page shape.
"""

import pytest

from vbkb import domain
from vbkb.config import page_shape
from vbkb.rules import answer_lines, page_lines

Field = answer_lines.Field
Part = answer_lines.Part
Shape = answer_lines.Shape

KEYWORDS = Field(name="keywords", shape=Shape.WORDS, hint="keyword", always=True)
FACTS = (
    Field(name="document_type", hint="type"),
    Field(name="document_date", hint="YYYY-MM-DD"),
    Field(
        name="appointment",
        target="appointments",
        shape=Shape.LIST,
        parts=(
            Part(key="type"),
            Part(key="from"),
            Part(key="until"),
            Part(key="change", hint="change yes/no"),
            Part(key="what"),
        ),
        free=True,
    ),
    Field(
        name="party",
        target="parties",
        shape=Shape.LIST,
        parts=(Part(key="role"), Part(key="name"), Part(key="postal_address")),
    ),
    Field(
        name="site",
        shape=Shape.OBJECT,
        parts=(Part(key="street"), Part(key="postal_code"), Part(key="location")),
    ),
    Field(
        name="number",
        target="numbers",
        shape=Shape.LIST,
        parts=(Part(key="type"), Part(key="value")),
        free=True,
    ),
    Field(name="performance", hint="text"),
)


def _read(*lines, count=3, fields=(KEYWORDS, *FACTS)):
    return answer_lines.read("\n".join(lines), fields, count=count)


# --- Reading: the data -----------------------------------------------------------------------


def test_builds_the_data_of_every_shape():
    answer = _read(
        "=== 1",
        "keywords: roof | wall",
        "document_type: Invoice",
        "document_date: 2026-03-04",
        "appointment: Delivery | 2026-03-05 | | yes | gate 2",
        "party: Customer | Miller Ltd | Main Street 1, 12345 Town",
        "party: Supplier | Smith |",
        "site: Side Street 2 | 12345 | Town",
        "number: Order | 4711",
        "performance: Deliver: two pallets",
        "=== end",
        count=1,
    )
    assert answer.entries == {
        1: {
            "keywords": ["roof", "wall"],
            "document_type": "Invoice",
            "document_date": "2026-03-04",
            "appointments": [
                {
                    "type": "Delivery",
                    "from": "2026-03-05",
                    "until": "",
                    "change": "yes",
                    "what": "gate 2",
                }
            ],
            "parties": [
                {
                    "role": "Customer",
                    "name": "Miller Ltd",
                    "postal_address": "Main Street 1, 12345 Town",
                },
                {"role": "Supplier", "name": "Smith", "postal_address": ""},
            ],
            "site": {"street": "Side Street 2", "postal_code": "12345", "location": "Town"},
            "numbers": [{"type": "Order", "value": "4711"}],
            "performance": "Deliver: two pallets",
        }
    }
    assert (answer.cut_off, answer.unreadable, answer.end) == (frozenset(), 0, True)


def test_empty_keywords_are_an_empty_list():
    assert _read("=== 1", "keywords:", "=== end").entries == {1: {"keywords": []}}


def test_text_without_parts_keeps_the_separator():
    assert _read("=== 1", "performance: a | b", "=== end").entries == {1: {"performance": "a | b"}}


# --- Reading: heads --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "head", ["=== 2", "=== Entry 2", "=== entry 2 ===", "=== 2 ===", "===2", "  === 2  "]
)
def test_head_forms(head):
    answer = _read(head, "document_type: Letter", "=== END ===")
    assert answer.entries == {2: {"document_type": "Letter"}}
    assert answer.end and answer.unreadable == 0


@pytest.mark.parametrize(
    "head", ["### Entry 2", "== 2", "**=== 2**", "- === 2", "```=== 2", "> === Entry 2:", "Entry 2"]
)
def test_head_with_markdown_never_leaves_facts_in_the_entry_before(head):
    answer = _read("=== 1", "number: a | 1", head, "number: b | 2", "=== end")
    assert answer.entries == {
        1: {"numbers": [{"type": "a", "value": "1"}]},
        2: {"numbers": [{"type": "b", "value": "2"}]},
    }
    assert answer.unreadable == 0


@pytest.mark.parametrize(
    "head", ["=== two", "===", "=== 0", "=== 4", "=== " + "9" * 5000, "### Entry 2: Letter.pdf"]
)
def test_unusable_head_closes_the_block(head):
    answer = _read(
        "=== 1", "document_type: A", head, "document_date: 2026-01-01", "=== 2", "=== end"
    )
    assert answer.entries == {1: {"document_type": "A"}, 2: {}}
    assert answer.unreadable == 2


def test_the_first_block_of_a_number_counts():
    answer = _read(
        "=== 1", "document_type: A", "=== 1", "document_type: B", "number: x | 1", "=== end"
    )
    assert answer.entries == {1: {"document_type": "A"}}
    assert answer.unreadable == 3


def test_lines_outside_a_block_are_unreadable():
    answer = _read("Here you go:", "=== 1", "=== end", "document_type: A")
    assert answer.entries == {1: {}}
    assert answer.unreadable == 2


@pytest.mark.parametrize("text", ["=== end", "=== 7\n=== end"])
def test_the_closing_line_alone_omits_every_entry(text):
    answer = answer_lines.read(text, FACTS, count=3)
    assert (answer.entries, answer.cut_off, answer.end) == ({}, frozenset(), True)


@pytest.mark.parametrize("text", ["", None, '{"abc": {"facts": {}}}', "Sorry, I cannot.", "=== 7"])
def test_answer_without_a_valid_head_is_not_usable(text):
    with pytest.raises(domain.UnitError, match=r"^no usable answer:"):
        answer_lines.read(text, FACTS, count=3)


# --- Reading: lines --------------------------------------------------------------------------


def test_blank_lines_and_code_fences_are_skipped():
    answer = _read("```text", "=== 1", "", "document_type: A", "   ", "=== end", "```")
    assert answer.entries == {1: {"document_type": "A"}}
    assert answer.unreadable == 0


def test_windows_line_ends():
    answer = answer_lines.read("=== 1\r\ndocument_type: A\r\n=== end\r\n", FACTS, count=1)
    assert answer.entries == {1: {"document_type": "A"}}
    assert answer.end


@pytest.mark.parametrize(
    "line",
    [
        "Document_Type: A",
        "- document_type: A",
        "* document_type : A",
        "DOCUMENT_TYPE:A",
        "Document type: A",
        "- **document-type:** A",
    ],
)
def test_field_name_forms(line):
    assert _read("=== 1", line, "=== end").entries == {1: {"document_type": "A"}}


@pytest.mark.parametrize(
    "value", ["Miller Trade- and Craft Ltd", "Phase 1 - Start", "2 * 3 m", "**A** and **B**", "- A"]
)
def test_value_keeps_every_character(value):
    answer = _read("=== 1", f"party: Customer | {value}", f"performance: {value}", "=== end")
    assert answer.entries[1]["parties"][0]["name"] == value
    assert answer.entries[1]["performance"] == value


@pytest.mark.parametrize("line", ["colour: red", "no colon at all", ": A"])
def test_unknown_field_loses_only_its_line(line):
    answer = _read("=== 1", line, "document_type: A", "=== end")
    assert answer.entries == {1: {"document_type": "A"}}
    assert answer.unreadable == 1


def test_field_not_in_the_table_is_unknown():
    answer = _read("=== 1", "keywords: a", "document_type: A", "=== end", fields=FACTS)
    assert answer.entries == {1: {"document_type": "A"}}
    assert answer.unreadable == 1


def test_missing_parts_at_the_end_are_empty():
    answer = _read("=== 1", "party: Customer | Miller", "=== end")
    assert answer.entries[1]["parties"] == [
        {"role": "Customer", "name": "Miller", "postal_address": ""}
    ]
    assert answer.unreadable == 0


def test_free_last_part_takes_the_rest():
    answer = _read("=== 1", "number: Order | 47 | 11", "=== end")
    assert answer.entries[1]["numbers"] == [{"type": "Order", "value": "47 | 11"}]
    assert answer.unreadable == 0


def test_too_many_parts_without_a_free_one_are_unreadable():
    answer = _read(
        "=== 1", "party: A | B | C | D", "site: a | b | c | d", "party: A | B | C", "=== end"
    )
    assert answer.entries == {1: {"parties": [{"role": "A", "name": "B", "postal_address": "C"}]}}
    assert answer.unreadable == 2


def test_the_first_of_a_single_field_counts():
    answer = _read(
        "=== 1",
        "document_type: A",
        "document_type: B",
        "site: a | b | c",
        "site: d | e | f",
        "keywords: x",
        "keywords: y",
        "=== end",
    )
    assert answer.entries == {
        1: {
            "document_type": "A",
            "site": {"street": "a", "postal_code": "b", "location": "c"},
            "keywords": ["x"],
        }
    }
    assert answer.unreadable == 3


# --- Reading: omitted and cut off ------------------------------------------------------------


def test_block_with_only_unreadable_lines_is_omitted():
    answer = _read("=== 1", "nothing found", "=== 2", "=== end")
    assert answer.entries == {2: {}}
    assert answer.unreadable == 1


def test_only_an_omitted_block_is_still_an_answer():
    answer = _read("=== 1", "nothing found", "=== end")
    assert answer.entries == {}
    assert answer.unreadable == 1


def test_without_the_end_the_last_block_is_cut_off():
    answer = _read("=== 1", "document_type: A", "=== 2", "document_type: B", "number: x | 1.2")
    assert answer.entries == {1: {"document_type": "A"}, 2: {"document_type": "B"}}
    assert answer.cut_off == {2}
    assert answer.unreadable == 1
    assert not answer.end


def test_cut_off_in_the_only_line_of_a_block_omits_it():
    answer = _read("=== 1", "document_type: A", "=== 2", "number: x | 1.2")
    assert answer.entries == {1: {"document_type": "A"}}
    assert answer.cut_off == {2}


def test_cut_off_in_the_middle_of_a_head():
    answer = _read("=== 1", "=== 2", "document_type: B", "==")
    assert answer.cut_off == {2}
    assert answer.entries[2] == {"document_type": "B"}


def test_block_after_the_end_needs_its_own_end():
    answer = _read("=== 1", "=== end", "=== 2", "document_type: B")
    assert answer.cut_off == {2}
    assert not answer.end


# --- The answer section ----------------------------------------------------------------------


def _example(section):
    """The lines of the example, from the first head up to the second."""
    from_ = section.index("=== 1")
    return section[from_ : section.index("=== 2", from_)]


def test_round_trip_from_table_to_section_and_back():
    fields = (KEYWORDS, *FACTS)
    example = _example(answer_lines.section(fields, count=2))
    answer = answer_lines.read("\n".join([*example, "=== end"]), fields, count=2)
    assert answer.unreadable == 0
    assert answer.entries == {
        1: {
            "keywords": ["<keyword>", "<keyword>"],
            "document_type": "<type>",
            "document_date": "<YYYY-MM-DD>",
            "appointments": [
                {
                    "type": "<type>",
                    "from": "<from>",
                    "until": "<until>",
                    "change": "<change yes/no>",
                    "what": "<what>",
                }
            ],
            "parties": [{"role": "<role>", "name": "<name>", "postal_address": "<postal address>"}],
            "site": {
                "street": "<street>",
                "postal_code": "<postal code>",
                "location": "<location>",
            },
            "numbers": [{"type": "<type>", "value": "<value>"}],
            "performance": "<text>",
        }
    }


def test_section_names_only_the_fields_of_the_table():
    text = "\n".join(answer_lines.section(FACTS, count=12))
    assert "keywords" not in text
    assert "then one line per fact" in text
    assert "Repeat `appointment`, `party` and `number` for every further one." in text
    assert "Answer all 12 entries, 1 to 12, in order" in text
    assert "After entry 12 write the line `=== end`." in text


def test_section_asks_for_the_keywords_line_always():
    text = "\n".join(answer_lines.section((KEYWORDS,), count=2))
    assert "Always write the line `keywords:`, even if it stays empty." in text
    assert "Repeat" not in text


def test_section_for_one_entry_has_no_second_head():
    lines = answer_lines.section(FACTS, count=1)
    assert "=== 2" not in lines
    assert "=== end" in lines


# --- Named blocks: reading -------------------------------------------------------------------

PAGE_LISTS = {
    "roles": ("Client", "Planner", "Site; Office"),
    "commas": ("Client", "Planner", "Site, Office"),
    "states": ("Open", "Done"),
}


def _page(name, kind="text", value_list="", subfields=()):
    return page_shape.Field(
        name=name,
        type=kind,
        value_list=value_list,
        instruction="",
        caption="",
        header=False,
        subfields=tuple(subfields),
    )


def _head(name, *fields, **options):
    return page_lines.page_head(name, fields, PAGE_LISTS, **options)


PLACE = _head("place", _page("street"), _page("town"))
UNCERTAIN = _head("uncertain", _page("point", "texts"))
PARTY = _head("party", _page("role", "values", "roles"), _page("company"), repeat=True)
CONTRADICTIONS = _head("contradictions", _page("point", "texts"), optional=True)


def _blocks(*lines, heads=(PLACE, UNCERTAIN)):
    return answer_lines.read_blocks("\n".join(lines), heads)


def _pairs(answer):
    return [(block.name, block.data) for block in answer.blocks]


def test_named_blocks_come_back_in_order_and_repeated_ones_individually():
    answer = _blocks(
        "=== party",
        "role: Client; Planner",
        "company: Miller Ltd",
        "=== party",
        "company: Smith",
        "=== contradictions",
        "point: two clients",
        "=== end",
        heads=(PARTY, CONTRADICTIONS),
    )
    assert _pairs(answer) == [
        ("party", {"role": ["Client", "Planner"], "company": "Miller Ltd"}),
        ("party", {"company": "Smith"}),
        ("contradictions", {"point": ["two clients"]}),
    ]
    assert answer.of("party") == (
        {"role": ["Client", "Planner"], "company": "Miller Ltd"},
        {"company": "Smith"},
    )
    assert (answer.missing, answer.lost, answer.cut_off) == ((), (), "")
    assert (answer.dropped, answer.unreadable, answer.end) == ((), 0, True)


def test_empty_missing_lost_and_cut_off_parts_are_distinguishable():
    empty = _blocks("=== place", "=== uncertain", "=== end")
    assert _pairs(empty) == [("place", {}), ("uncertain", {})]
    assert (empty.missing, empty.lost, empty.cut_off) == ((), (), "")

    missing = _blocks("=== uncertain", "=== end")
    assert (missing.missing, missing.lost, missing.cut_off) == (("place",), (), "")

    lost = _blocks("=== place", "nothing found", "=== uncertain", "=== end")
    assert _pairs(lost) == [("uncertain", {})]
    assert (lost.missing, lost.lost, lost.cut_off) == (("place",), ("place",), "")

    cut_off = _blocks("=== uncertain", "=== place", "street: Main Street", "town: Ne")
    assert cut_off.of("place") == ({"street": "Main Street"},)
    assert (cut_off.missing, cut_off.cut_off, cut_off.end) == ((), "place", False)
    assert cut_off.dropped == ("town: Ne",)


def test_cut_off_in_the_only_line_loses_the_part():
    answer = _blocks("=== uncertain", "=== place", "town: Ne")
    assert (answer.missing, answer.lost, answer.cut_off) == (("place",), ("place",), "place")


def test_part_whose_values_all_drop_out_is_lost_not_empty():
    head = _head("dates", _page("day", "date"), _page("note"))
    answer = _blocks("=== dates", "note:", "day: soon", "=== end", heads=(head,))
    assert answer.blocks == ()
    assert (answer.missing, answer.lost, answer.unreadable) == (("dates",), ("dates",), 1)


def test_part_with_only_empty_lines_is_empty():
    answer = _blocks("=== place", "street:", "=== uncertain", "=== end")
    assert _pairs(answer) == [("place", {}), ("uncertain", {})]
    assert answer.missing == ()


def test_only_the_closing_line_is_an_answer_without_blocks():
    answer = _blocks("=== end", heads=(PARTY, CONTRADICTIONS))
    assert (answer.blocks, answer.missing, answer.lost, answer.end) == ((), (), (), True)


def test_lost_repeatable_block_is_visible():
    answer = _blocks("=== party", "Miller Ltd", "=== end", heads=(PARTY, CONTRADICTIONS))
    assert (answer.blocks, answer.missing, answer.lost) == ((), (), ("party",))


@pytest.mark.parametrize("text", ["", None, "Sorry.", '{"parts": {}}', "=== other\nstreet: A"])
def test_answer_without_a_known_head_is_not_usable(text):
    with pytest.raises(domain.UnitError, match=r"^no usable answer:"):
        answer_lines.read_blocks(text, (PLACE, UNCERTAIN))


@pytest.mark.parametrize(
    "head",
    [
        "=== uncertain ===",
        "===Uncertain",
        "== uncertain",
        "**=== uncertain**",
        "=== `uncertain`:",
        "### uncertain",
        "#uncertain",
        "=== uncertain.json",
        "### `uncertain.json`",
    ],
)
def test_named_head_forms(head):
    answer = _blocks("=== place", "town: A", head, "point: b", "=== END ===")
    assert _pairs(answer) == [("place", {"town": "A"}), ("uncertain", {"point": ["b"]})]
    assert answer.unreadable == 0


@pytest.mark.parametrize("head", ["=== other", "===", "### Other part", "=== place 2"])
def test_unknown_head_closes_the_named_block(head):
    answer = _blocks(
        "=== place", "town: A", head, "street: B", "=== uncertain", "point: b", "=== end"
    )
    assert _pairs(answer) == [("place", {"town": "A"}), ("uncertain", {"point": ["b"]})]
    assert answer.dropped == (head, "street: B")


@pytest.mark.parametrize(
    "head",
    [
        "uncertain:",
        "**uncertain**",
        "- uncertain",
        "1. Uncertain",
        "uncertain.json",
        "Uncertain 2:",
    ],
)
def test_bare_name_closes_the_block_but_opens_none(head):
    answer = _blocks("=== place", "town: A", head, "street: B", "=== end")
    assert _pairs(answer) == [("place", {"town": "A"})]
    assert (answer.missing, answer.dropped) == (("uncertain",), (head, "street: B"))


def test_names_listed_in_advance_do_not_replace_the_blocks():
    answer = _blocks("- place", "- uncertain", "=== place", "town: A", "=== uncertain", "=== end")
    assert _pairs(answer) == [("place", {"town": "A"}), ("uncertain", {})]
    assert (answer.missing, answer.lost) == ((), ())


@pytest.mark.parametrize("head", ["# Place", "### Address", "=== place", "=== place 2", "Place"])
def test_part_whose_lines_follow_an_unusable_head_is_lost_not_empty(head):
    answer = _blocks("=== place", head, "street: A", "=== uncertain", "point: b", "=== end")
    assert _pairs(answer) == [("uncertain", {"point": ["b"]})]
    assert (answer.missing, answer.lost) == (("place",), ("place",))
    assert answer.dropped == (head, "street: A")


def test_lines_after_a_repeated_head_count_for_the_block_of_its_name():
    answer = _blocks("=== place", "=== uncertain", "=== place", "street: A", "=== end")
    assert _pairs(answer) == [("uncertain", {})]
    assert (answer.missing, answer.lost) == (("place",), ("place",))


@pytest.mark.parametrize("head", ["**Place**", "=== place (address)", "# Plce"])
def test_lines_after_an_unclear_head_count_for_the_name_it_mentions(head):
    answer = _blocks("=== uncertain", "point: b", head, "street: A", "=== place", "=== end")
    assert _pairs(answer) == [("uncertain", {"point": ["b"]})]
    assert (answer.missing, answer.lost) == (("place",), ("place",))


FOREIGN_HEADS = ["**Note**", "# Key facts", "=== other"]


@pytest.mark.parametrize("head", FOREIGN_HEADS)
@pytest.mark.parametrize("before", [True, False])
def test_sentence_under_a_foreign_head_leaves_an_empty_part_empty(head, before):
    foreign = (head, "I left out the rest.", "Remark: none")
    answer = _blocks(
        *(foreign if before else ()),
        *("=== place", "town: A", "=== uncertain", "=== end"),
        *(() if before else foreign),
    )
    assert _pairs(answer) == [("place", {"town": "A"}), ("uncertain", {})]
    assert (answer.missing, answer.lost, answer.dropped) == ((), (), foreign)


@pytest.mark.parametrize("head", [*FOREIGN_HEADS, None])
@pytest.mark.parametrize("before", [True, False])
def test_fact_outside_the_blocks_loses_only_the_empty_part_with_its_field(head, before):
    foreign = (*([head] if head else []), "- **Point:** b")
    answer = _blocks(
        *(foreign if before else ()),
        *("=== place", "=== uncertain", "=== end"),
        *(() if before else foreign),
    )
    assert _pairs(answer) == [("place", {})]
    assert (answer.missing, answer.lost) == (("uncertain",), ("uncertain",))


@pytest.mark.parametrize("head", FOREIGN_HEADS)
def test_any_line_under_a_foreign_head_counts_for_the_part_before(head):
    answer = _blocks("=== place", "=== uncertain", head, "whether A", "=== end")
    assert _pairs(answer) == [("place", {})]
    assert answer.lost == ("uncertain",)


@pytest.mark.parametrize("line", ["= 500 EUR", "1. == x"])
def test_line_with_an_equals_sign_does_not_close_the_block(line):
    answer = _blocks("=== place", "town: A", line, "street: B", "=== uncertain", "=== end")
    assert answer.of("place") == ({"town": "A", "street": "B"},)
    assert answer.dropped == (line,)


@pytest.mark.parametrize("line", ["", "---", "* * *", "```", "```text"])
def test_separating_lines_leave_a_part_empty(line):
    answer = _blocks("=== place", line, "=== uncertain", "=== end")
    assert _pairs(answer) == [("place", {}), ("uncertain", {})]
    assert (answer.lost, answer.unreadable) == ((), 0)


def test_fact_next_to_a_code_fence_is_read():
    answer = _blocks("=== place", "```street: A", "```", "=== uncertain", "=== end")
    assert answer.of("place") == ({"street": "A"},)


def test_numbered_repeatable_heads_are_this_head():
    answer = _blocks(
        "=== party 1",
        "role: Client",
        "=== Party 2",
        "company: S",
        "=== end",
        heads=(PARTY, CONTRADICTIONS),
    )
    assert _pairs(answer) == [("party", {"role": ["Client"]}), ("party", {"company": "S"})]
    assert answer.unreadable == 0


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        ([], (0, 0)),
        (["```", "---"], (0, 0)),
        (["=== party"], (1, 0)),
        (["=== company 1", "company: S"], (0, 2)),
        (["=== company 1"], (0, 1)),
        (["company: S"], (0, 1)),
        (["=== party", "Miller Ltd"], (0, 1)),
        (["=== party", "role: Baker"], (0, 1)),
    ],
)
def test_nothing_readable_differs_from_nothing_new(lines, expected):
    answer = _blocks(*lines, "=== end", heads=(PARTY, CONTRADICTIONS))
    assert (len(answer.blocks), answer.unreadable) == expected


@pytest.mark.parametrize(
    "head",
    [
        "**Party 2**",
        "Party 2:",
        "Party 2: Smith",
        "Party: Smith",
        "party (new)",
        "*Party* 2",
        "2. Party",
        "= party",
        "**Next one**",
    ],
)
def test_repeated_blocks_do_not_merge_at_an_unclear_head(head):
    answer = _blocks(
        "=== party", "company: M", head, "company: S", "=== end", heads=(PARTY, CONTRADICTIONS)
    )
    assert _pairs(answer) == [("party", {"company": "M"})]
    assert answer.dropped == (head, "company: S")


FILE = _head(
    "file",
    _page("role", "values", "roles"),
    _page("company"),
    _page("day", "date"),
    _page("time", "period"),
    _page("state", "value", "states"),
    _page("ref", "case"),
    _page("notes", "texts"),
    _page("items", "entries", subfields=(_page("what"),)),
    repeat=True,
)


@pytest.mark.parametrize("between", ["", "---", "2.", "goes on"])
def test_blocks_without_a_head_between_them_are_mixed(between):
    lines = ("role: Client", "company: M", between, "role: Planner", "company: S")
    answer = _blocks("=== file", "company: A", "=== file", *lines, "=== end", heads=(FILE,))
    assert _pairs(answer) == [("file", {"company": "A"})]
    assert (answer.mixed, answer.lost) == (("file",), ("file",))
    alone = _blocks("=== file", *lines, "=== end", heads=(FILE,))
    assert (alone.blocks, alone.mixed) == ((), ("file",))


@pytest.mark.parametrize(
    "line",
    ["role: Client", "company: M", "day: 2026", "time: 2026 | 2027", "state: Open", "ref: 1370"],
)
def test_single_field_that_returns_after_another_one_mixes_the_block(line):
    answer = _blocks("=== file", line, "notes: a", line, "=== end", heads=(FILE,))
    assert (answer.blocks, answer.mixed) == ((), ("file",))
    assert _blocks("=== file", line, line, "notes: a", "=== end", heads=(FILE,)).mixed == ()


def test_lines_of_a_text_in_a_row_and_scattered_list_lines_do_not_mix_the_block():
    answer = _blocks(
        *("=== file", "notes: a", "items: x", "company: M", "goes on", "company: Street 1"),
        *("notes: b", "items: y", "role: Client", "role: Planner", "notes: c", "=== end"),
        heads=(FILE,),
    )
    assert answer.mixed == ()
    assert _pairs(answer) == [
        (
            "file",
            {
                "role": ["Client", "Planner"],
                "company": "M\nStreet 1",
                "notes": ["a", "b", "c"],
                "items": [{"what": "x"}, {"what": "y"}],
            },
        )
    ]


def test_named_part_may_repeat_a_text_field_anywhere():
    """Two places in one part, say; a missing head shows in `missing`."""
    lines = ("street: A", "town: B", "street: C")
    answer = _blocks("=== place", *lines, "=== uncertain", "=== end")
    assert answer.of("place") == ({"street": "A\nC", "town": "B"},)
    assert (answer.missing, answer.lost, answer.mixed) == ((), (), ())


@pytest.mark.parametrize("line", ["uncertain: whether A", "Uncertain is the town", "goes on"])
def test_unreadable_line_that_is_no_head_costs_only_itself(line):
    answer = _blocks("=== place", "town: A", line, "street: B", "=== uncertain", "=== end")
    assert answer.of("place") == ({"town": "A", "street": "B"},)
    assert answer.dropped == (line,)


def test_the_first_block_of_a_name_counts_unless_it_repeats():
    answer = _blocks("=== place", "town: A", "=== place", "town: B", "=== uncertain", "=== end")
    assert answer.of("place") == ({"town": "A"},)
    assert answer.unreadable == 2


def test_field_named_like_a_head_stays_a_field():
    head = _head("place", _page("uncertain"), _page("# items"))
    answer = _blocks(
        "=== place", "uncertain:", "# items: 3", "=== uncertain", "=== end", heads=(head, UNCERTAIN)
    )
    assert _pairs(answer) == [("place", {"# items": "3"}), ("uncertain", {})]


def test_byte_order_mark_and_code_fence_do_not_disturb():
    answer = _blocks("\ufeff```", "=== place", "town: A", "=== uncertain", "=== end", "```")
    assert answer.of("place") == ({"town": "A"},)
    assert answer.unreadable == 0
    assert _blocks("\ufeff=== place", "=== uncertain", "=== end").missing == ()


def test_unknown_lines_come_back_as_text():
    terms = answer_lines.Head(
        name="terms", fields=(Field(name="series_folder", shape=Shape.LINES, hint="term"),)
    )
    answer = _blocks(
        "=== terms",
        "series_folder: Raw data",
        "other_list: Foo",
        "series_folder: Readings",
        "=== end",
        heads=(terms,),
    )
    assert _pairs(answer) == [("terms", {"series_folder": ["Raw data", "Readings"]})]
    assert answer.dropped == ("other_list: Foo",)


# --- Named blocks: names of the fields -------------------------------------------------------


def test_field_names_with_spaces_umlauts_and_colons():
    fields = (_page("Übergabe am"), _page("Order"), _page("Order: number"), _page("- **note**"))
    answer = _blocks(
        "=== place",
        "übergabe  am: Monday",
        "Order: number: 4711",
        "Order: colour: red",
        "- note: x",
        "=== end",
        heads=(_head("place", *fields),),
    )
    assert _pairs(answer) == [
        (
            "place",
            {
                "Übergabe am": "Monday",
                "Order": "colour: red",
                "Order: number": "4711",
                "- **note**": "x",
            },
        )
    ]
    assert answer.unreadable == 0


def test_names_that_differ_only_in_case_need_the_exact_form():
    heads = (_head("a-b", _page("Name"), _page("name")), _head("a_b", _page("x")))
    answer = _blocks(
        "=== a-b", "Name: 1", "name: 2", "NAME: 3", "=== a_b", "x: 4", "=== end", heads=heads
    )
    assert _pairs(answer) == [("a-b", {"Name": "1", "name": "2"}), ("a_b", {"x": "4"})]
    assert answer.dropped == ("NAME: 3",)


def test_field_name_with_a_colon_at_the_end():
    head = _head("place", _page("Notes:"), _page("Town"), _page("Town:"))
    lines = ("Notes: a", "Notes:: b", "Town: c", "Town:: d")
    answer = _blocks("=== place", *lines, "=== end", heads=(head,))
    assert answer.of("place") == ({"Notes:": "a\nb", "Town": "c", "Town:": "d"},)
    assert answer.unreadable == 0


# --- Fields of the page shape: every type ----------------------------------------------------


def _value(*lines, field):
    """The value of the field `f` and the number of dropped lines and terms. A second field keeps
    the block readable; the object always passes the check of the page shape."""
    fields = (field, _page("keep"))
    answer = _blocks("=== p", "keep: k", *lines, "=== end", heads=(_head("p", *fields),))
    data = dict(answer.of("p")[0])
    assert page_shape.value_check(data, fields, PAGE_LISTS) == ()
    assert data.pop("keep") == "k"
    return data.get("f"), answer.unreadable


@pytest.mark.parametrize(
    ("kind", "value_list", "lines", "expected"),
    [
        ("text", "", ["f: a | b: c"], ("a | b: c", 0)),
        ("text", "", ["f: a", "f:", "f: b"], ("a\nb", 0)),
        ("text", "", ["f: a", "goes on"], ("a", 1)),
        ("case", "", ["f: 1370"], ("1370", 0)),
        ("case", "", ["f: 1370", "f: 1371"], ("1370", 1)),
        ("texts", "", ["f: a; b", "f: c | d"], (["a; b", "c | d"], 0)),
        ("texts", "", ["f:"], (None, 0)),
        ("date", "", ["f: 2026-03-01"], ("2026-03-01", 0)),
        ("date", "", ["f: 2026-02-30", "f: 2026-03"], ("2026-03", 1)),
        ("date", "", ["f: soon"], (None, 1)),
        ("period", "", ["f: 2026-01 | 2026-02"], ({"from": "2026-01", "until": "2026-02"}, 0)),
        ("period", "", ["f: | 2026"], ({"until": "2026"}, 0)),
        ("period", "", ["f: 2026-01"], ({"from": "2026-01"}, 0)),
        ("period", "", ["f: 2026-01 | later"], (None, 1)),
        ("period", "", ["f: 2026 | 2027 | 2028"], (None, 1)),
        ("value", "states", ["f: open"], ("Open", 0)),
        ("value", "states", ["f: lost", "f: Done"], ("Done", 1)),
        ("value", "unknown", ["f: Open"], (None, 1)),
        ("values", "roles", ["f: planner; Client"], (["Planner", "Client"], 0)),
        ("values", "roles", ["f: Site; Office"], (["Site; Office"], 0)),
        ("values", "roles", ["f: Client; Baker"], (["Client"], 1)),
        ("values", "roles", ["f: Client", "f: Planner; client"], (["Client", "Planner"], 0)),
        ("values", "roles", ["f: !"], (None, 1)),
        ("values", "roles", ["f: planner, Client"], (["Planner", "Client"], 0)),
        ("values", "roles", ["f: Client, Baker"], (["Client"], 1)),
        ("values", "commas", ["f: Site, Office"], (["Site, Office"], 0)),
        ("values", "commas", ["f: Client; site, office"], (["Client", "Site, Office"], 0)),
        ("values", "commas", ["f: Site, Office; Client, X"], (["Site, Office", "Client"], 1)),
        ("value", "roles", ["f: Client, Planner"], (None, 1)),
        ("text", "", ["f: a, b"], ("a, b", 0)),
        ("texts", "", ["f: a, b"], (["a, b"], 0)),
    ],
)
def test_every_field_type(kind, value_list, lines, expected):
    assert _value(*lines, field=_page("f", kind, value_list)) == expected


def test_term_that_fits_several_of_the_list_is_none():
    head = page_lines.page_head("p", (_page("f", "values", "l"),), {"l": ("C", "C++", "Go")})
    answer = _blocks("=== p", "f: c++; go; C++", "=== end", heads=(head,))
    assert answer.of("p") == ({"f": ["Go", "C++"]},)
    assert answer.unreadable == 1


@pytest.mark.parametrize(
    ("allowed", "text", "expected"),
    [
        # Several terms never become a third one
        (("Client", "Planner", "Client/Planner"), "Client; Planner", (["Client", "Planner"], 0)),
        (("Client", "Planner", "Client/Planner"), "client, planner", (["Client", "Planner"], 0)),
        (("Client", "Planner", "Client/Planner"), "client / planner", (["Client/Planner"], 0)),
        (("15", "1", "5"), "1; 5", (["1", "5"], 0)),
        (("15", "1"), "1; 5", (["1"], 1)),
        (("15", "20"), "1; 5", (None, 2)),
        # Exact terms before similar ones, the whole before its pieces
        (("A; B", "a", "b"), "a; b", (["a", "b"], 0)),
        (("A; B", "A", "B"), "A; B", (["A; B"], 0)),
        (("A, B", "A", "B", "C"), "A, B; C", (["A, B", "C"], 0)),
        (("Site; Office", "Client"), "site;office", (["Site; Office"], 0)),
        (("Site, inside",), "site - inside", (["Site, inside"], 0)),
        (("Client", "Planner"), "Client;", (["Client"], 0)),
    ],
)
def test_several_terms_never_become_another_one(allowed, text, expected):
    head = page_lines.page_head(
        "p", (_page("f", "values", "l"), _page("keep")), {"l": tuple(allowed)}
    )
    answer = _blocks("=== p", "keep: k", f"f: {text}", "=== end", heads=(head,))
    assert (answer.of("p")[0].get("f"), answer.unreadable) == expected


@pytest.mark.parametrize(
    ("allowed", "text", "expected"),
    [
        (("15", "20"), "1,5", None),
        (("12", "20"), "1-2", None),
        (("Phase 1", "Phase 2"), "phase-1", "Phase 1"),
        (("Open", "Done"), "open,", "Open"),
    ],
)
def test_single_term_is_not_put_together_from_pieces(allowed, text, expected):
    head = page_lines.page_head("p", (_page("f", "value", "l"), _page("keep")), {"l": allowed})
    answer = _blocks("=== p", "keep: k", f"f: {text}", "=== end", heads=(head,))
    assert answer.of("p")[0].get("f") == expected
    assert answer.unreadable == (expected is None)


ENTRIES = _page(
    "f",
    "entries",
    subfields=(
        _page("what"),
        _page("day", "date"),
        _page("time", "period"),
        _page("role", "values", "roles"),
        _page("state", "value", "states"),
        _page("ref", "case"),
        _page("notes", "texts"),
    ),
)


def test_entries_with_every_type_of_subfield():
    line = "f: Handover | 2026-03-01 | 2026-01 | 2026-02 | client; Planner | done | 1370 | a; b"
    entry = {
        "what": "Handover",
        "day": "2026-03-01",
        "time": {"from": "2026-01", "until": "2026-02"},
        "role": ["Client", "Planner"],
        "state": "Done",
        "ref": "1370",
        "notes": ["a", "b"],
    }
    assert _value(line, "f: Delivery", field=ENTRIES) == ([entry, {"what": "Delivery"}], 0)


def test_unknown_term_drops_out_and_its_entry_stays():
    line = "f: Handover | | | | Baker; Client | nowhere"
    assert _value(line, field=ENTRIES) == ([{"what": "Handover", "role": ["Client"]}], 2)


@pytest.mark.parametrize("line", ["f: A | soon", "f: A | | 2026-13"])
def test_invalid_date_takes_its_line_along(line):
    assert _value(line, "f: B", field=ENTRIES) == ([{"what": "B"}], 1)


def test_entry_without_content_is_none():
    assert _value("f:", "f: | |", field=ENTRIES) == (None, 0)


def test_surplus_places_only_fit_into_a_text_at_the_end():
    free = _page("f", "entries", subfields=(_page("day", "date"), _page("what")))
    fixed = _page("f", "entries", subfields=(_page("what"), _page("day", "date")))
    assert _value("f: 2026 | a | b", field=free) == ([{"day": "2026", "what": "a | b"}], 0)
    assert _value("f: a | b | 2026", field=fixed) == (None, 1)


def test_subfields_with_similar_names_do_not_collide():
    subfields = (_page("t", "period"), _page("t.from"), _page("0.from"))
    field = _page("f", "entries", subfields=subfields)
    expected = [{"t": {"from": "2026", "until": "2027"}, "t.from": "a", "0.from": "b"}]
    assert _value("f: 2026 | 2027 | a | b", field=field) == (expected, 0)


def test_misc_field_of_the_page_is_a_list_of_texts():
    head = _head("place", _page("town"), _page("Sonstiges", "texts"))
    answer = _blocks("=== place", "Sonstiges: a", "sonstiges: b", "=== end", heads=(head,))
    assert answer.of("place") == ({"Sonstiges": ["a", "b"]},)


# --- Named blocks: the answer section --------------------------------------------------------


def _block_text(*heads):
    return "\n".join(answer_lines.block_section(heads))


def test_block_section_shows_every_head_with_its_lines():
    field = _page("dates", "entries", subfields=(_page("what"), _page("time", "period")))
    key_data = _head(
        "key_data", _page("project"), _page("day", "date"), _page("role", "values", "roles"), field
    )
    lines = answer_lines.block_section((key_data, UNCERTAIN))
    from_ = lines.index("=== key_data")
    assert lines[from_ : lines.index("=== end") + 1] == [
        "=== key_data",
        "project: <text>",
        "day: <YYYY-MM-DD, YYYY-MM or YYYY>",
        "role: <term; term>",
        "dates: <what> | <time from> | <time until>",
        "=== uncertain",
        "point: <text>",
        "=== end",
    ]
    text = "\n".join(lines)
    assert text.startswith("## Answer\n\nAnswer in plain text lines, no JSON")
    assert "Always write the lines `=== key_data` and `=== uncertain`, even if nothing" in text
    assert "Repeat the lines `dates` and `point` for every further one." in text
    assert "Separate several terms with `;`." in text


def test_block_section_for_repeated_and_optional_blocks():
    text = _block_text(PARTY, CONTRADICTIONS)
    assert "Always write" not in text
    assert "Write one block `=== party` for each one" in text
    assert "Leave out `=== contradictions` if there is nothing for it." in text
    assert "After the last block write the line `=== end`." in text


def test_block_section_names_only_rules_that_apply():
    text = _block_text(PLACE)
    assert "Repeat" not in text and "`;`" not in text and "`|`" not in text


def test_round_trip_of_the_block_section():
    fields = (_page("a"), _page("b", "texts"), _page("c", "entries", subfields=(_page("x"),)))
    heads = (_head("one", *fields), PARTY)
    lines = answer_lines.block_section(heads)
    example = lines[lines.index("=== one") : lines.index("=== end") + 1]
    answer = answer_lines.read_blocks("\n".join(example), heads)
    assert answer.of("one") == ({"a": "<text>", "b": ["<text>"], "c": [{"x": "<x>"}]},)
    assert answer.of("party") == ({"company": "<text>"},)


def test_block_section_with_its_own_rule_for_the_blocks():
    heads = (PLACE, UNCERTAIN, CONTRADICTIONS)
    text = "\n".join(answer_lines.block_section(heads, which="Write only what changes."))
    assert "Always write" not in text and "Leave out `===" not in text
    assert text.endswith(
        "=== end\n\nWrite only what changes. Repeat the line `point` for every further one. "
        "After the last block write the line `=== end`.\n"
    )


# --- Named blocks: what an update needs ------------------------------------------------------

DETAILS = _head(
    "details",
    _page("town"),
    _page("day", "date"),
    _page("role", "values", "roles"),
    _page("misc", "texts"),
    _page("time", "period"),
)


def test_block_names_its_fields_also_those_without_a_value():
    answer = _blocks("=== details", "town:", "misc: a", "time: |", "=== end", heads=(DETAILS,))
    (block,) = answer.blocks
    assert block.data == {"misc": ["a"]}
    assert block.named == {"town", "misc", "time"}
    assert not block.damaged


@pytest.mark.parametrize(
    ("line", "named"),
    [
        ("no field at all", {"misc"}),
        ("day: soon", {"misc", "day"}),
        ("role: Client; Baker", {"misc", "role"}),
        ("time: 2026 | 2027 | 2028", {"misc", "time"}),
    ],
)
def test_block_in_which_something_dropped_out_is_damaged(line, named):
    answer = _blocks(
        "=== details", "misc: a", line, "=== place", "town: b", "=== end", heads=(DETAILS, PLACE)
    )
    assert [(b.name, b.damaged) for b in answer.blocks] == [("details", True), ("place", False)]
    assert answer.blocks[0].named == named
    assert not answer.misplaced


@pytest.mark.parametrize("head", ["=== plase", "=== other", "## Other", "=== place"])
def test_lines_under_an_unusable_head_are_misplaced(head):
    answer = _blocks("=== place", "town: a", head, "street: b", "=== uncertain", "=== end")
    assert answer.misplaced
    assert [(b.name, b.damaged) for b in answer.blocks] == [("place", True), ("uncertain", False)]


@pytest.mark.parametrize(
    "lines",
    [
        ("I have read everything. Here it is:", "=== place", "town: a", "=== end"),
        ("=== place", "town: a", "=== end", "I changed the town."),
        ("=== plase", "=== place", "town: a", "=== end"),
        ("=== end",),
    ],
)
def test_sentence_outside_of_the_blocks_and_a_head_without_lines_are_not_misplaced(lines):
    assert not _blocks(*lines).misplaced


@pytest.mark.parametrize(
    "lines",
    [
        ("town: a", "=== uncertain", "=== end"),  # the first head was forgotten
        ("Here it is:", "- **Town**: a", "=== place", "street: b", "=== end"),
        ("=== place", "town: a", "=== end", "point: b"),
        ("town: a", "=== end"),
    ],
)
def test_known_field_outside_of_the_blocks_is_misplaced(lines):
    assert _blocks(*lines).misplaced


@pytest.mark.parametrize(
    ("line", "misplaced"),
    [
        ("**Call b**", False),
        ("- **b**", False),
        ("## b", False),
        ("Place 2026 pending", False),
        ("=== plase", False),
        ("=== place (unchanged)", False),
        ("=== place", False),
        ("**Note:**", False),
        ("# misc: b", True),
        ("## town: open", True),
        ("=== town: open", True),
        ("=== place: a | x", True),
        ("=== a | x", True),
        ("place (as of May): x", True),
    ],
)
def test_unusable_head_damages_the_block_it_closes(line, misplaced):
    """The line may have been a fact of the block; one that carries a fact itself is misplaced."""
    answer = _blocks(
        "=== place",
        "town: a",
        "=== details",
        "misc: a",
        line,
        "=== uncertain",
        "=== end",
        heads=(DETAILS, PLACE, UNCERTAIN),
    )
    assert [(b.name, b.damaged) for b in answer.blocks] == [
        ("place", False),
        ("details", True),
        ("uncertain", False),
    ]
    assert answer.blocks[1].data == {"misc": ["a"]}
    assert answer.misplaced is misplaced
    assert answer.unreadable == 1


def test_unusable_head_with_a_fact_before_the_first_block_is_misplaced():
    assert _blocks("=== plase: a", "=== place", "town: a", "=== end").misplaced


def test_field_of_another_block_is_misplaced():
    """The head between two blocks was forgotten."""
    answer = _blocks("=== place", "town: a", "point: b", "=== end")
    assert answer.misplaced and answer.blocks[0].damaged
    assert not _blocks("=== place", "town: a", "Note: b", "=== end").misplaced


def test_unknown_field_outside_of_the_blocks_is_not_misplaced():
    assert not _blocks("Note: all read.", "=== place", "town: a", "=== end").misplaced


# --- Data of the page shape as lines ---------------------------------------------------------


def _lines(field, value):
    return page_lines.page_lines((field,), PAGE_LISTS, {"f": value})


def _form(field, value):
    return page_lines.page_form((field,), PAGE_LISTS, {"f": value}).get("f")


FULL_ENTRY = {
    "what": "Handover",
    "day": "2026-03-01",
    "time": {"from": "2026-01", "until": "2026-02"},
    "role": ["Client", "Planner"],
    "state": "Done",
    "ref": "1370",
    "notes": ["a", "b | c"],
}


@pytest.mark.parametrize(
    ("field", "value", "lines"),
    [
        (_page("f"), "One: a | b; c", ["f: One: a | b; c"]),
        (_page("f"), "First.\nSecond.", ["f: First.", "f: Second."]),
        (_page("f", "case"), "1370 | 2", ["f: 1370 | 2"]),
        (_page("f", "texts"), ["a | b", "=== end", "f: c"], ["f: a | b", "f: === end", "f: f: c"]),
        (_page("f", "date"), "2026-03", ["f: 2026-03"]),
        (_page("f", "period"), {"from": "2026", "until": "2027"}, ["f: 2026 | 2027"]),
        (_page("f", "period"), {"from": "2026"}, ["f: 2026 |"]),
        (_page("f", "period"), {"until": "2027"}, ["f: | 2027"]),
        (_page("f", "value", "roles"), "Site; Office", ["f: Site; Office"]),
        (_page("f", "values", "roles"), ["Planner", "Client"], ["f: Planner; Client"]),
        (
            _page("f", "values", "roles"),
            ["Site; Office", "Client"],
            ["f: Site; Office", "f: Client"],
        ),
        (
            ENTRIES,
            [FULL_ENTRY, {"what": "A"}, {"ref": "7"}],
            [
                "f: Handover | 2026-03-01 | 2026-01 | 2026-02 | Client; Planner | Done | 1370 "
                "| a; b | c",
                "f: A | | | | | | |",
                "f: | | | | | | 7 |",
            ],
        ),
    ],
)
def test_data_become_lines_and_come_back_the_same(field, value, lines):
    assert _lines(field, value) == lines
    assert _form(field, value) == value


@pytest.mark.parametrize(
    ("field", "value", "form"),
    [
        (_page("f"), " a\r\n\r\n b \n", "a\nb"),
        (_page("f", "case"), "13\n70", "13 70"),
        (_page("f", "texts"), ["a\nb", "", " c "], ["a b", "c"]),
        (_page("f", "period"), {"from": "2026", "until": ""}, {"from": "2026"}),
        (
            ENTRIES,
            [{"what": "a | b\nc", "day": "", "time": {"from": "", "until": None}, "role": []}],
            [{"what": "a / b c"}],
        ),
        (ENTRIES, [{"what": "a", "notes": ["b; c", "d"]}], [{"what": "a", "notes": ["b, c", "d"]}]),
        (ENTRIES, [{"what": ""}, {}, {"ref": "7"}], [{"ref": "7"}]),
    ],
)
def test_what_lines_cannot_carry_takes_one_fixed_form(field, value, form):
    assert _form(field, value) == form
    assert _form(field, form) == form


@pytest.mark.parametrize("kind", page_shape.FIELD_TYPE)
@pytest.mark.parametrize("value", [None, "missing"])
def test_field_without_content_has_no_line(kind, value):
    field = _page("f", kind, "roles", (_page("a"),) if kind == "entries" else ())
    data = {} if value == "missing" else {"f": None}
    assert page_lines.page_lines((field,), PAGE_LISTS, data) == []
    assert page_lines.page_form((field,), PAGE_LISTS, data) == {}


def test_lines_follow_the_order_of_the_fields_and_leave_out_unknown_ones():
    fields = (_page("a b"), _page("Notes:"), _page("misc", "texts"))
    data = {"misc": ["m"], "Notes:": "n", "other": "x", "a b": "a"}
    assert page_lines.page_lines(fields, {}, data) == ["a b: a", "Notes:: n", "misc: m"]
    assert page_lines.page_form(fields, {}, data) == {"a b": "a", "Notes:": "n", "misc": ["m"]}


@pytest.mark.parametrize("value", ["- A", "**A** b", "# 4", "```", "---", "x\ty", "C:\\a: b"])
def test_wording_survives_the_way_through_the_lines(value):
    assert _form(_page("f"), value) == value
    assert _form(_page("f", "texts"), [value]) == [value]
    assert _form(ENTRIES, [{"what": value}]) == [{"what": value}]


# --- A block beside the others ---------------------------------------------------------------

REMARKS = answer_lines.Head(
    name="remarks",
    fields=(Field(name="remark", shape=Shape.LIST, parts=(Part(key="a"), Part(key="b"))),),
    optional=True,
)
OTHERS = [answer_lines.Head(name=n, fields=(Field(name=f"{n}_fact"),)) for n in ("one", "two")]


def _beside(*lines):
    return answer_lines.read_beside("\n".join(lines), OTHERS, REMARKS)


def test_block_beside_is_read_apart_wherever_it_stands():
    lines = ["=== one", "one_fact: a", "=== remarks", "remark: x | y", "=== two", "two_fact: b"]
    blocks, beside = _beside(*lines, "=== end")
    assert [(b.name, b.data, b.damaged) for b in blocks.blocks] == [
        ("one", {"one_fact": "a"}, False),
        ("two", {"two_fact": "b"}, False),
    ]
    assert not blocks.unreadable and not blocks.misplaced and blocks.end
    assert beside.of("remarks") == ({"remark": [{"a": "x", "b": "y"}]},) and beside.end


def test_without_the_block_beside_everything_is_as_usual():
    lines = ["=== one", "one_fact: a", "loose", "=== two", "two_fact: b"]
    blocks, beside = _beside(*lines)
    assert blocks == answer_lines.read_blocks("\n".join(lines), OTHERS)
    assert not beside.blocks and not beside.unreadable


def test_block_before_a_broken_off_one_beside_is_whole():
    blocks, beside = _beside("=== one", "one_fact: a", "=== remarks", "remark: x | y", "remark: z")
    assert blocks.of("one") == ({"one_fact": "a"},) and blocks.missing == ("two",)
    assert (blocks.cut_off, blocks.end, blocks.unreadable) == ("remarks", False, 0)
    assert beside.of("remarks") == ({"remark": [{"a": "x", "b": "y"}]},) and beside.unreadable == 1


@pytest.mark.parametrize(
    "line", ["two_fact: b", "### two_fact: b", "=== twoo", "=== two: b", "=== three"]
)
def test_block_beside_swallows_nothing_of_the_others(line):
    blocks, _ = _beside("=== one", "one_fact: a", "=== remarks", line, "two_fact: b", "=== end")
    assert blocks.misplaced and blocks.missing == ("two",)


def test_line_of_the_block_beside_opens_it_without_its_head():
    blocks, beside = _beside("=== one", "one_fact: a", "remark: x | y", "loose", "remark: z")
    [block] = blocks.blocks
    assert (block.data, block.damaged, blocks.cut_off) == ({"one_fact": "a"}, False, "remarks")
    assert beside.of("remarks") == ({"remark": [{"a": "x", "b": "y"}]},) and beside.unreadable == 2


def test_open_block_goes_on_behind_a_line_of_the_block_beside():
    lines = ["remark: x | y", "remark: v | w", "one_fact: a", "=== two", "two_fact: b", "=== end"]
    blocks, beside = _beside("=== one", *lines)
    assert [(b.data, b.damaged) for b in blocks.blocks] == [
        ({"one_fact": "a"}, False),
        ({"two_fact": "b"}, False),
    ]
    assert not blocks.misplaced and blocks.end
    assert beside.of("remarks") == ({"remark": [{"a": "x", "b": "y"}, {"a": "v", "b": "w"}]},)


def test_loose_line_behind_a_line_of_the_block_beside_may_belong_to_the_open_block():
    blocks, _ = _beside("=== one", "remark: x | y", "loose", "one_fact: a", "=== end")
    assert blocks.misplaced


def test_line_of_the_block_beside_behind_the_closing_line_opens_nothing():
    blocks, beside = _beside("=== end", "remark: x | y")
    assert blocks.end and not beside.blocks


def test_unusable_head_with_a_fact_of_the_others_does_not_open_the_block_beside():
    blocks, beside = _beside("=== one", "=== two_fact: b", "remark: x | y", "=== end")
    assert blocks.misplaced
    assert beside.of("remarks") == ({"remark": [{"a": "x", "b": "y"}]},)


def test_paragraph_with_the_name_of_the_block_beside_still_damages_a_block():
    blocks, _ = _beside("=== one", "one_fact: a", "Remarks: a second paragraph", "=== end")
    [block] = blocks.blocks
    assert block.damaged


# --- A block of free text --------------------------------------------------------------------

FILES = answer_lines.Head(
    name="files", fields=(Field(name="file", shape=Shape.LINES, hint="path", once=True),)
)


def _free(*lines):
    return answer_lines.read_text("\n".join(lines), "answer", (FILES,))


def test_text_section_shows_the_text_as_the_last_block():
    lines = answer_lines.text_section("answer", (FILES,), hint="your answer", rules="Be polite.")
    assert lines[lines.index("=== files") : lines.index("=== end") + 1] == [
        "=== files",
        "file: <path>",
        "=== answer",
        "<your answer>",
        "=== end",
    ]
    text = "\n".join(lines)
    assert text.startswith("## Answer\n\n") and "no JSON" in text and "Be polite." in text


def test_round_trip_of_the_text_section():
    lines = answer_lines.text_section("answer", (FILES,), hint="your answer")
    answer = _free(*lines[lines.index("=== files") : lines.index("=== end") + 1])
    assert answer.text == "<your answer>" and answer.formatted
    assert answer.rest.split("\n") == ["=== files", "file: <path>", "=== answer", "=== end"]


def test_free_text_keeps_blank_lines_and_indentation():
    body = ["First.", "", "", "- a", "  - b: c | d", "", "Last."]
    assert _free("=== answer", "", *body, "", "=== end").text == "\n".join(body)


def test_free_text_without_closing_line_is_there_and_its_head_stays_in_the_rest():
    answer = _free("=== files", "file: a.pdf", "=== answer", "Text.")
    assert answer.text == "Text."
    assert answer.rest == "=== files\nfile: a.pdf\n=== answer"
    assert answer_lines.read_blocks(
        answer.rest, (FILES, answer_lines.Head(name="answer", fields=()))
    )


@pytest.mark.parametrize(
    ("line", "kept"),
    [
        ("=== Status", "Status"),
        ("=== Status ===", "Status"),
        ("**=== Status**", "**Status**"),
        ("=====", ""),
        ("=== end of the year", "end of the year"),
        ("## Files", "## Files"),
        ("**answer**", "**answer**"),
        ("file: b.pdf", "file: b.pdf"),
        ("==marked== word", "==marked== word"),
        ("a == b", "a == b"),
    ],
)
def test_other_lines_in_free_text_stay_text(line, kept):
    answer = _free("=== answer", "Before.", line, "After.", "=== end")
    assert answer.text == f"Before.\n{kept}\nAfter."
    assert answer.rest == "=== answer\n=== end"


@pytest.mark.parametrize("head", ["=== end", "**=== End**", "=== files", "=== Files:"])
def test_known_head_ends_the_free_text(head):
    answer = _free("=== answer", "Text.", head, "file: a.pdf")
    assert answer.text == "Text."
    assert answer.rest.split("\n") == ["=== answer", head, "file: a.pdf"]


def test_without_any_head_everything_is_text():
    answer = _free("  Just so.", "", "=== Status", "file: a.pdf ")
    assert (answer.text, answer.rest) == ("Just so.\n\nStatus\nfile: a.pdf", "")
    assert not answer.formatted


def test_heading_before_the_text_opens_no_block():
    answer = _free("## Files", "file: a.pdf", "=== answer", "Text.", "=== end")
    blocks = answer_lines.read_blocks(
        answer.rest, (FILES, answer_lines.Head(name="answer", fields=()))
    )
    assert answer.text == "Text." and blocks.of("files") == ()


@pytest.mark.parametrize("text", [None, "", " \n "])
def test_no_answer_is_no_free_text(text):
    answer = answer_lines.read_text(text, "answer", (FILES,))
    assert (answer.text, answer.rest, answer.formatted) == ("", "", False)


# --- Wording: what the AI writes comes back character by character ----------------------------

WORDINGS = (
    "Trade- and Craft Ltd - Phase 1",
    "- A",
    "* 2 * 3 m",
    "**A** and **B** ***",
    "=== end",
    "== 2",
    "# 4 (part 2)",
    "> 5 kg",
    "town: 10:30-16:00",
    ": A:: B:",
    "a = b; c, d;",
    "`code` ```",
    '"Old" „Neu“ \'s',
    "Größe 1.250,50 € -5 °C",
    "C:\\Data\\a-b_c.pdf",
    "https://a.b/c?d=e#f",
    "12\u00a0m  x\ty",
    "---",
)


@pytest.mark.parametrize("name", ["{}:", "- {}:", "**{}**:", "- **{}:**"])
@pytest.mark.parametrize("value", WORDINGS)
def test_wording_of_numbered_entries(name, value):
    texts = {"keywords": f"{value} | k", "performance": f"{value} | {value}"}
    texts |= {"party": f"{value} | {value} | {value}", "site": f"{value} | | {value}"}
    texts |= {"number": f"{value} | {value} | {value}"}
    answer = _read("=== 1", *(f"{name.format(n)} {t}" for n, t in texts.items()), "=== end")
    assert answer.entries[1] == {
        "keywords": [value, "k"],
        "performance": f"{value} | {value}",
        "parties": [{"role": value, "name": value, "postal_address": value}],
        "site": {"street": value, "postal_code": "", "location": value},
        "numbers": [{"type": value, "value": f"{value} | {value}"}],
    }
    assert answer.unreadable == 0


@pytest.mark.parametrize("name", ["{}:", "- {}:", "**{}**:", "- **{}:**"])
@pytest.mark.parametrize("value", WORDINGS)
def test_wording_of_named_blocks(name, value):
    entries = _page("dates", "entries", subfields=(_page("what"), _page("ref", "case"), _page("n")))
    fields = (_page("town"), _page("Notes:"), _page("ref", "case"), _page("misc", "texts"), entries)
    texts = [("town", value), ("Notes:", value), ("ref", value), ("misc", value), ("misc", value)]
    texts += [("dates", f"{value} | {value} | {value} | {value}")]
    lines = [f"{name.format(n)} {t}" for n, t in texts]
    answer = _blocks("=== place", *lines, "=== end", heads=(_head("place", *fields),))
    assert answer.of("place") == (
        {
            "town": value,
            "Notes:": value,
            "ref": value,
            "misc": [value, value],
            "dates": [{"what": value, "ref": value, "n": f"{value} | {value}"}],
        },
    )
    assert answer.unreadable == 0
