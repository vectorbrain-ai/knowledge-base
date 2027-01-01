"""Tests of `page_shape`: check rules of the project page (`dossier.page`, header fields, value
lists), the field „Sonstiges“ and the check of snippet and header values against their fields."""

import copy
import dataclasses
import json

import pytest

from tests.environment import locations as test_locations
from vbkb.config import load, page_shape, registry, settings

INSTRUCTION = "Schreib auf, was dazu bekannt ist."
TEXT_FIELD = {"name": "text", "type": "text"}


def _s(part, fields=None, **further):
    """A snippet with an instruction and one text field, unless something else is required."""
    fields = [TEXT_FIELD] if fields is None else fields
    return {"part": part, "instruction": INSTRUCTION, "fields": fields, **further}


def _ai(title, *snippet, source="ai", **further):
    return {"title": title, "source": source, "snippet": list(snippet), **further}


def _round(tmp_path, dossier=None, more=None):
    config = {"dossier": dossier or {}, **(more or {})}
    locations = test_locations.fresh_locations(tmp_path, config=config, example=False)
    return locations, settings.for_round(settings.start(locations.config))


def _shape(tmp_path, **dossier):
    return page_shape.shape(_round(tmp_path, dossier)[1])


def _error(tmp_path, page, **dossier):
    return _shape(tmp_path, page=page, **dossier).error


def _valid(*sections):
    """An otherwise valid page: an AI section with the references at the front."""
    return [_ai("Kurz", _s("short"), links=True), *sections]


def _fields(tmp_path, fields, value_lists=None):
    """Fields of a snippet (without „Sonstiges“) and the value lists, via the config."""
    dossier = {"page": _valid(_ai("Felder", _s("test", fields))), "misc": ""}
    if value_lists is not None:
        dossier["value_lists"] = [{"name": n, "values": w} for n, w in value_lists.items()]
    shape = _shape(tmp_path, **dossier)
    assert shape.error == ()
    (test,) = [s for s in shape.snippet("ai") if s.part == "test"]
    return test.fields, shape.value_lists


def _a(error, *parts):
    """Exactly one message contains all parts."""
    hit = [m for m in error if all(t in m for t in parts)]
    assert len(hit) == 1, (parts, error)
    return hit[0]


# --- Default and valid pages ------------------------------------------------------------------


def test_default_list_of_the_project_page_is_read_and_valid(tmp_path):
    """The default passes the check: edit at the front, inventory in between, further at the back,
    at least three AI sections, exactly one with references."""
    shape = _shape(tmp_path)
    assert shape.error == () and shape.valid
    scripts = [a.script for a in shape.sections if a.source == "script"]
    assert scripts == ["edit", "inventory", "further"]
    assert shape.sections[0].script == "edit" and shape.sections[-1].script == "further"
    assert sum(a.source == "ai" for a in shape.sections) >= 3
    assert sum(a.links for a in shape.sections) == 1


def test_default_without_message_even_without_dossier_config(tmp_path):
    """The default of the header fields and value lists reports nothing either (value lists
    from the language file; the test environment runs in `de`)."""
    shape = _shape(tmp_path)
    assert shape.header_fields == ()
    assert shape.value_lists == {"roles": ("Auftraggeber", "Eigene Firma")}


def test_valid_page_without_message(tmp_path):
    page = _valid(
        {"title": "Bearbeitung", "source": "script", "script": "edit"},
        {"title": "Hinweis", "source": "fixed", "text": "Immer gleich."},
        _ai(
            "Angaben",
            _s("appointments", [{"name": "appointments", "type": "texts"}]),
            source="facts",
        ),
    )
    shape = _shape(tmp_path, page=page)
    assert shape.error == () and shape.valid
    assert [a.title for a in shape.sections] == ["Kurz", "Bearbeitung", "Hinweis", "Angaben"]
    assert shape.sections[2].text == "Immer gleich."


def test_shape_is_immutable(tmp_path):
    shape = _shape(tmp_path)
    with pytest.raises(dataclasses.FrozenInstanceError):
        shape.error = ("x",)
    with pytest.raises(TypeError):
        shape.value_lists["new"] = ("a",)
    assert isinstance(shape.sections, tuple)
    assert all(isinstance(s.fields, tuple) for s in shape.snippet("ai"))


def test_kinds():
    """The sets of field kinds, header kinds, sources, blocks and reserved parts are fixed."""
    assert page_shape.FIELD_TYPE == (
        "text", "texts", "date", "period", "value", "values", "case", "entries",
    )  # fmt: skip
    assert page_shape.HEADER_TYPE == ("text", "value", "date")
    assert page_shape.SOURCES == ("ai", "facts", "script", "fixed")
    assert page_shape.BLOCKS == ("inventory", "further", "edit")
    assert page_shape.RESERVED == (
        "state", "header", "inventory", "further", "edit", "key", "parties_list", "end",
        "findings",
    )  # fmt: skip


# --- Check rules of the page ------------------------------------------------------------------


def test_page_empty(tmp_path):
    """Exactly the one message."""
    assert _error(tmp_path, []) == (
        "dossier.page: the list is empty — the project page would have no section",
    )


def test_page_ai_without_part_or_instruction(tmp_path):
    """Messages with position and title."""
    without_part = {"instruction": INSTRUCTION, "fields": [TEXT_FIELD]}
    without_instruction = {"part": "two", "fields": [TEXT_FIELD]}
    error = _error(tmp_path, _valid(_ai("Eins", without_part), _ai("Zwei", without_instruction)))
    _a(error, "entry 1", "„Eins“", "without part")
    _a(error, "entry 2", "„Zwei“", "without instruction")
    assert len(error) == 2


def test_page_part_duplicate_path_characters_reserved(tmp_path):
    """Characters, reserved, duplicate ignoring case."""
    page = [
        _ai("A", _s("short"), links=True),
        _ai("B", _s("..\\aussen")),
        _ai("C", _s("situation.md")),
        _ai("D", _s("SHORT")),
        _ai("E", _s("State")),
    ]
    error = _error(tmp_path, page)
    char = "only letters, digits, _ and - (the part is a file name)"
    _a(error, "entry 1", "„..\\aussen“", char)
    _a(error, "entry 2", "„situation.md“", char)
    _a(error, "entry 4", "„State“ is reserved", ", ".join(page_shape.RESERVED))
    _a(error, "part „short“ duplicated (entries 0 and 3)")
    assert len(error) == 4


def test_part_duplicate_across_sections(tmp_path):
    """Snippets in sections with several snippets carry „<entry>.<snippet>“."""
    page = [
        _ai("A", _s("short"), links=True),
        _ai("B", _s("b")),
        _ai("C", _s("c")),
        _ai("D", _s("d"), _s("short")),
    ]
    assert _error(tmp_path, page) == ("dossier.page: part „short“ duplicated (entries 0 and 3.1)",)


def test_part_parties_list_reserved(tmp_path):
    error = _error(tmp_path, _valid(_ai("B", _s("Parties_List"))))
    _a(error, "part „Parties_List“ is reserved", "(state, header, inventory, further, "
         "edit, key, parties_list, end, findings)")  # fmt: skip
    assert len(error) == 1


@pytest.mark.parametrize("part", ["end", "Findings"])
def test_part_named_like_a_head_of_the_answer_reserved(tmp_path, part):
    error = _error(tmp_path, _valid(_ai("B", _s(part))))
    _a(error, f"part „{part}“ is reserved")
    assert len(error) == 1


def test_edit_is_block_and_reserved(tmp_path):
    allowed = _valid({"title": "B", "source": "script", "script": "edit"})
    assert _error(tmp_path / "block", allowed) == ()
    error = _error(tmp_path / "part", _valid(_ai("B", _s("edit"))))
    _a(error, "part „edit“ is reserved")


def test_ai_section_without_snippet(tmp_path):
    error = _error(tmp_path, _valid(_ai("Leer")))
    assert error == ("dossier.page entry 1 („Leer“): source ai without snippet",)


def test_snippet_without_fields(tmp_path):
    error = _error(tmp_path, _valid(_ai("B", _s("b", []))))
    assert error == ("dossier.page entry 1 („B“): without fields",)


def test_old_section_with_part_reports_unknown(tmp_path):
    """Part and instruction on the section are not interpreted: `load` warns, the page
    reports the section without snippet; the file stays as it is."""
    old = {"title": "Alt", "source": "ai", "part": "short", "instruction": INSTRUCTION}
    locations, round_ = _round(tmp_path, {"page": _valid(old)})
    warnings = load.load(locations.config).warnings
    assert "unknown key: dossier.page[1].part (has no effect)" in warnings
    assert "unknown key: dossier.page[1].instruction (has no effect)" in warnings
    assert page_shape.shape(round_).error == (
        "dossier.page entry 1 („Alt“): source ai without snippet",
    )
    assert locations.config_read()["dossier"]["page"][1]["part"] == "short"


def test_unknown_field_kind(tmp_path):
    """Exactly one message with snippet position, field name and kind."""
    page = _valid(_ai("B", _s("b"), _s("c", [{"name": "count", "type": "figure"}])))
    error = _error(tmp_path, page)
    assert len(error) == 1
    _a(error, "entry 1.1 („B“)", "field „count“", "unknown type „figure“")


def test_value_list_missing(tmp_path):
    """Unknown value list reported by name; created, no message."""
    field = {"name": "role", "type": "value", "value_list": "gives_not"}
    page = _valid(_ai("B", _s("b", [field])))
    error = _error(tmp_path / "without", page)
    assert len(error) == 1
    _a(error, "entry 1 („B“)", "field „role“", "without a known value list", "„gives_not“")
    lists = [{"name": "gives_not", "values": ["a"]}]
    assert _error(tmp_path / "with", page, value_lists=lists) == ()


def test_header_name_duplicate(tmp_path):
    """Between `dossier.header_fields` and a snippet, or between two snippets."""
    location = {"name": "location", "type": "text", "header": True}
    page = _valid(_ai("Lage", _s("situation", [location])))
    error = _error(tmp_path / "header", page, header_fields=[{"name": "location", "type": "text"}])
    assert error == (
        "the header field „location“ occurs more than once (dossier.header_fields and "
        "dossier.page entry "
        "1 („Lage“))",
    )
    page = _valid(_ai("Lage", _s("situation", [location])), _ai("Bau", _s("bau", [location])))
    error = _error(tmp_path / "two", page)
    assert error == (
        "the header field „location“ occurs more than once "
        "(dossier.page entry 1 („Lage“) and dossier.page entry 2 („Bau“))",
    )


def test_header_fields_are_checked_like_fields_header_without_meaning(tmp_path):
    """`header: true` in the header without message; only text, value, date; value list
    with hint."""
    header = [
        {"name": "location", "type": "text", "header": True},
        {"name": "locations", "type": "texts"},
        {"name": "condition", "type": "value"},
    ]
    error = _error(tmp_path, _valid(), header_fields=header)
    assert len(error) == 2
    _a(
        error,
        "dossier.header_fields",
        "field „locations“",
        "the header only allows text, value, date",
    )
    _a(error, "dossier.header_fields", "field „condition“", "without a known value list")


def test_value_list_duplicate(tmp_path):
    lists = [{"name": "r", "values": ["a"]}, {"name": "r", "values": ["b"]}]
    error = _error(tmp_path, _valid(), value_lists=lists)
    assert error == ("dossier.value_lists: the list „r“ occurs more than once",)


def test_page_script_without_block_or_block_duplicate(tmp_path):
    """Without block, unknown block, block duplicate."""
    page = [
        _ai("Kurz", _s("short"), links=True),
        {"title": "Inventar", "source": "script", "script": "inventory"},
        {"title": "Ohne", "source": "script"},
        {"title": "Index", "source": "script", "script": "index"},
        {"title": "Fest", "source": "fixed", "text": "Text."},
        {"title": "Nochmal", "source": "script", "script": "inventory"},
    ]
    error = _error(tmp_path, page)
    valid = "script without a valid block (inventory, further, edit)"
    _a(error, "entry 2 („Ohne“)", valid)
    _a(error, "entry 3 („Index“)", valid, "„index“")
    _a(error, "dossier.page: block „inventory“ duplicated (entries 1 and 5)")
    assert len(error) == 3


def test_page_not_exactly_one_entry_with_links(tmp_path):
    none = [_ai("A", _s("a")), _ai("B", _s("b"))]
    assert _error(tmp_path / "none", none) == (
        "dossier.page: no entry with links: true — the dossier links would have no place",
    )
    two = [_ai("A", _s("a"), links=True), _ai("B", _s("b")), _ai("C", _s("c"), links=True)]
    assert _error(tmp_path / "two", two) == (
        "dossier.page: links: true more than once (entries 0 and 2) — the links go under "
        "exactly one section",
    )


def test_page_fixed_without_text(tmp_path):
    error = _error(tmp_path, _valid({"title": "Fest", "source": "fixed"}))
    assert error == ("dossier.page entry 1 („Fest“): source fixed without text",)


def test_page_title_and_source_are_required(tmp_path):
    """The required-value message comes from the self-check, not from here."""
    page = _valid({"source": "fixed", "text": "Text."}, {"title": "Ohne Quelle", "text": "T"})
    error = _error(tmp_path, page)
    assert error == (
        "dossier.page entry 1: title missing",
        "dossier.page entry 2 („Ohne Quelle“): source missing or invalid (ai, facts, script, "
        "fixed)",
    )


def test_page_error_also_reports_title_and_source_itself(tmp_path):
    """A typo `source: KI` does not silently drop out of the page: the page check reports it
    itself, and the shape counts as faulty."""
    shape = _shape(tmp_path, page=_valid(_ai("Groß", _s("large"), source="KI")))
    assert shape.error == (
        "dossier.page entry 1 („Groß“): source missing or invalid (ai, facts, script, fixed): „KI“",
    )
    assert not shape.valid


def test_page_unknown_field_is_reported_and_kept(tmp_path):
    """`load` warns, the page is valid, the file keeps the key."""
    page = _valid()
    page[0]["farbe"] = "rot"
    locations, round_ = _round(tmp_path, {"page": page})
    warnings = load.load(locations.config).warnings
    assert "unknown key: dossier.page[0].farbe (has no effect)" in warnings
    assert page_shape.shape(round_).error == ()
    assert locations.config_read()["dossier"]["page"][0]["farbe"] == "rot"


def test_page_error_facts_without_snippet(tmp_path):
    """Snippets of the facts are checked like those of the AI."""
    without = _valid(_ai("Angaben", source="facts"))
    assert _error(tmp_path / "without", without) == (
        "dossier.page entry 1 („Angaben“): source facts without snippet",
    )
    with_ = _valid(_ai("Angaben", _s("appointments"), source="facts"))
    assert _error(tmp_path / "with", with_) == ()
    duplicate = _valid(_ai("Angaben", _s("short"), source="facts"))
    assert _error(tmp_path / "duplicate", duplicate) == (
        "dossier.page: part „short“ duplicated (entries 0 and 1)",
    )
    empty = _valid(_ai("Angaben", _s("appointments", []), source="facts"))
    assert _error(tmp_path / "empty", empty) == (
        "dossier.page entry 1 („Angaben“): without fields",
    )


# --- Field definitions ------------------------------------------------------------------------


ERROR_OF_FIELDS = {
    "unbekannte Art": (
        [{"name": "x", "type": "figure"}],
        "field „x“: unknown type „figure“ (allowed: text, texts, date, period, value, values, "
        "case, entries)",
    ),
    "Werteliste fehlt": (
        [{"name": "x", "type": "value"}],
        "field „x“: without a known value list (none given)",
    ),
    "Werteliste unbekannt": (
        [{"name": "x", "type": "values", "value_list": "none"}],
        "field „x“: without a known value list („none“)",
    ),
    "Name duplicated": ([TEXT_FIELD, TEXT_FIELD], "field „text“ duplicated"),
    "Name fehlt": ([{"type": "text"}], "field 0 without a name"),
    "Unterfelder bei Text": (
        [{"name": "x", "type": "text", "subfields": [TEXT_FIELD]}],
        "field „x“: subfields only with entries",
    ),
    "Unterfelder fehlen": (
        [{"name": "x", "type": "entries"}],
        "field „x“: entries without subfields",
    ),
    "Kopf bei Texte": (
        [{"name": "x", "type": "texts", "header": True}],
        "field „x“: header only with text, value, date",
    ),
    "Kopf im Unterfeld": (
        [{"name": "x", "type": "entries", "subfields": [{**TEXT_FIELD, "header": True}]}],
        "field „x.text“: header only at the top level",
    ),
    "Unterfeldname duplicated": (
        [{"name": "x", "type": "entries", "subfields": [TEXT_FIELD, TEXT_FIELD]}],
        "field „x.text“ duplicated",
    ),
    "Einträge im Unterfeld": (
        [{"name": "x", "type": "entries",
          "subfields": [{"name": "y", "type": "entries", "subfields": [TEXT_FIELD]}]}],
        "field „x.y“: entries only at the top level (one level)",
    ),
}  # fmt: skip


@pytest.mark.parametrize("scenario", list(ERROR_OF_FIELDS))
def test_fields_errors(tmp_path, scenario):
    """Exactly one message per error, naming the wrong thing and the section."""
    fields, expected = ERROR_OF_FIELDS[scenario]
    error = _error(tmp_path, _valid(_ai("Termine", _s("appointments", fields))))
    assert error == (f"dossier.page entry 1 („Termine“): {expected}",)


def test_fields_without_errors_report_nothing(tmp_path):
    fields = [
        {"name": n, "type": a} for n, a in
        [("t", "text"), ("ts", "texts"), ("d", "date"), ("z", "period"), ("v", "case")]
    ] + [
        {"name": "w", "type": "value", "value_list": "roles", "header": True},
        {"name": "ws", "type": "values", "value_list": "roles"},
        {"name": "e", "type": "entries", "subfields": [TEXT_FIELD, {"name": "d", "type": "date"}]},
    ]  # fmt: skip
    assert _error(tmp_path, _valid(_ai("Alle", _s("all", fields)))) == ()


def test_parties_fields_are_checked_like_fields(tmp_path):
    """Valid no message; unknown value list, unknown kind; empty list."""
    entry = registry.Entry(type=registry.Type.OBJECT, default=(), part="field")

    def check(fields):
        check = load.value_check("features.parties.fields", entry, fields)
        assert check.error == ()
        return page_shape.party_field_check(check.value, {"roles": ("Eigner",)})

    role = {"name": "role", "type": "value", "value_list": "roles"}
    company = {"name": "company", "type": "text"}
    assert check([role, company]) == ()
    assert check([{**role, "value_list": "r"}, company]) == (
        "features.parties.fields: field „role“: without a known value list („r“)",
    )
    (notice,) = check([role, {"name": "company", "type": "figure"}])
    assert notice.startswith("features.parties.fields: field „company“: unknown type „figure“")
    assert check([]) == (
        "features.parties.fields: the list is empty — the parties would have no fields",
    )


# --- Field „Sonstiges“ ------------------------------------------------------------------------


def test_with_miscellaneous(tmp_path):
    """Every snippet ends with „Sonstiges“ (texts); empty = off; name and label
    configurable; a field of its own with the same name stays as it is. The name is a stored
    field name and stays `misc`; the label comes from the language file (the test environment
    runs in `de`)."""
    shape = _shape(tmp_path / "default")
    for snippet in shape.snippet("ai"):
        last = snippet.fields[-1]
        assert (last.name, last.type, last.caption) == (
            "misc", "texts", "Sonstiges",
        ), snippet.part  # fmt: skip
        assert sum(f.name == "misc" for f in snippet.fields) == 1
    assert all(f.name != "misc" for f in shape.header_fields)

    disabled = _shape(tmp_path / "disabled", misc="")
    assert all(f.name != "misc" for s in disabled.snippet("ai") for f in s.fields)

    different = _shape(tmp_path / "different", misc="note", misc_caption="Notiz")
    last = different.snippet("ai")[0].fields[-1]
    assert (last.name, last.caption) == ("note", "Notiz")

    own = {"name": "misc", "type": "text", "caption": "Eigen"}
    page = _valid(_ai("B", _s("b", [own, TEXT_FIELD]), source="facts"))
    (b,) = _shape(tmp_path / "own", page=page).snippet("facts")
    assert [(f.name, f.type, f.caption) for f in b.fields] == [
        ("misc", "text", "Eigen"), ("text", "text", ""),
    ]  # fmt: skip


# --- Snippets of the page ---------------------------------------------------------------------


def _pattern_page():
    """A page with AI and facts sections (like that of the test company)."""
    return [
        _ai("Kurzbild", _s("short_image", update=False), links=True),
        _ai("Lage", _s("situation"), _s("site"), source="facts"),
        _ai("Stand", _s("status")),
        _ai(
            "Termine",
            _s("appointments", [{"name": "appointments", "type": "texts"}]),
            source="facts",
        ),
        _ai("Meilensteine", _s("meilensteine"), source="facts"),
    ]


def test_dossier_structure_names_facts_snippets(tmp_path):
    """Parts of the facts sections in fixed order with section and
    fields."""
    shape = _shape(tmp_path, page=_pattern_page())
    facts = shape.snippet("facts")
    assert [s.part for s in facts] == ["situation", "site", "appointments", "meilensteine"]
    assert [s.section for s in facts] == ["Lage", "Lage", "Termine", "Meilensteine"]
    assert [f.name for f in facts[2].fields] == ["appointments", "misc"]


def test_dossier_session_does_not_see_facts_snippets(tmp_path):
    """AI parts and facts parts are separate, also when missing."""
    shape = _shape(tmp_path, page=_pattern_page())
    assert [s.part for s in shape.snippet("ai")] == ["short_image", "status"]
    assert shape.missing("ai", {}) == ("short_image", "status")
    assert shape.missing("facts", {}) == ("situation", "site", "appointments", "meilensteine")


def test_default_has_facts_sections(tmp_path):
    """The default page shape has sections with source „facts“ (key data and
    parties), so that a company on defaults gets the documents read and the key facts."""
    shape = _shape(tmp_path)
    assert shape.error == ()
    facts = [s for a in shape.sections if a.source == "facts" for s in a.snippet]
    assert facts
    assert [s.part for s in shape.snippet("facts")] == ["key_data", "place", "parties"]
    (parties,) = [s for s in shape.snippet("facts") if s.part == "parties"]
    assert parties.update is False
    roles = [f for f in parties.fields[0].subfields if f.name == "roles"]
    assert roles and roles[0].value_list in shape.value_lists


def test_not_due_without_facts_section(tmp_path):
    """Without a facts section there is no facts part."""
    shape = _shape(tmp_path, page=_valid(_ai("Stand", _s("status"))))
    assert shape.snippet("facts") == ()
    assert shape.missing("facts", {}) == ()


def test_missing_ai_parts_and_updatable_ones(tmp_path):
    """`{}` is not missing; a part with `update: false` is only filled initially."""
    shape = _shape(tmp_path, page=_pattern_page())
    assert shape.missing("ai", {"short_image": {}, "status": None}) == ("status",)
    assert shape.missing("ai", {"short_image": {"text": "x"}, "status": {}}) == ()
    assert shape.updatable() == ("status",)


def test_broken_and_non_object_snippets_are_missing(tmp_path):
    """Broken (passed as `None` by the reader), list, text, number: missing, never a crash."""
    shape = _shape(tmp_path, page=_pattern_page())
    for value in (None, [], ["x"], "```json {}```", 3):
        assert shape.missing("ai", {"short_image": value, "status": {}}) == ("short_image",), value


def test_snippet_with_invalid_date_is_missing(tmp_path):
    """Invalid date: the facts part is missing; the AI parts stay untouched."""
    page = _pattern_page()
    page[3] = _ai(
        "Termine", _s("appointments", [{"name": "starting_at", "type": "date"}]), source="facts"
    )
    shape = _shape(tmp_path, page=page)
    parts = {"short_image": {}, "status": {}, "situation": {}, "site": {}, "meilensteine": {},
             "appointments": {"starting_at": "tomorrow"}}  # fmt: skip
    assert shape.missing("facts", parts) == ("appointments",)
    assert shape.missing("ai", parts) == ()
    parts["appointments"] = {"starting_at": "2026-03"}
    assert shape.missing("facts", parts) == ()


def _header_shape(tmp_path):
    header = [
        {"name": "auftraggeber", "type": "text"},
        {"name": "condition", "type": "value", "value_list": "condition"},
    ]
    lists = [{"name": "condition", "values": ["läuft", "rests", "finished"]}]
    return _shape(tmp_path, page=_valid(), header_fields=header, value_lists=lists)


def test_header_missing_without_file_and_valid_header_not(tmp_path):
    shape = _header_shape(tmp_path)
    assert shape.header_missing(None)
    assert not shape.header_missing({"auftraggeber": "Muster AG", "condition": "läuft"})
    assert not shape.header_missing({})


def test_header_outside_the_value_list_is_missing(tmp_path):
    shape = _header_shape(tmp_path)
    assert shape.header_missing(
        {"auftraggeber": "Muster AG", "condition": "Abgelehnt (22.03.2024)"}
    )
    assert shape.header_missing(["läuft"])


def test_header_with_foreign_field_is_not_missing(tmp_path):
    shape = _header_shape(tmp_path)
    assert not shape.header_missing({"condition": "rests", "wetter": "sonnig"})


# --- Values of a snippet ----------------------------------------------------------------------


APPOINTMENTS = {
    "name": "appointments",
    "type": "entries",
    "subfields": [
        {"name": "trigger", "type": "text"},
        {"name": "date", "type": "date"},
        {"name": "period", "type": "period"},
    ],
}
ALL_FIELDS = [
    {"name": "vorhaben", "type": "text"},
    {"name": "performance", "type": "texts"},
    {"name": "begin", "type": "date"},
    {"name": "bauzeit", "type": "period"},
    {"name": "role", "type": "value", "value_list": "roles"},
    {"name": "roles", "type": "values", "value_list": "roles"},
    {"name": "predecessor", "type": "case"},
    APPOINTMENTS,
]
VALID = {
    "vorhaben": "Halle Nord",
    "performance": ["Abschnitt", "Aufbau"],
    "begin": "2025-06-27",
    "bauzeit": {"from": "2025-09", "until": "2027"},
    "role": "Eigner",
    "roles": ["Auftraggeber", "Eigner"],
    "predecessor": "25001",
    "appointments": [{"trigger": "Anfrage", "date": "2025-06-27"}, {"period": {"from": "2025"}}],
}
ROLES = {"roles": ["Auftraggeber", "Eigner"]}


def test_valid_example_without_message(tmp_path):
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    assert page_shape.value_check(VALID, fields, lists) == ()


@pytest.mark.parametrize("value", [[], ["a"], "text", 3, None, True])
def test_no_object_one_message(tmp_path, value):
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    (notice,) = page_shape.value_check(value, fields, lists)
    assert notice.startswith("not an object")


def test_foreign_field_also_in_the_subfield(tmp_path):
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    value = {**VALID, "wetter": "sonnig",
            "appointments": [{"trigger": "Abnahme", "time_of_day": "10:00"}]}  # fmt: skip
    error = page_shape.value_check(value, fields, lists)
    assert len(error) == 2
    _a(error, "wetter", "unknown field")
    _a(error, "appointments[0].time_of_day", "unknown field")


@pytest.mark.parametrize("date", ["2025", "2025-07", "2025-07-01", "2024-02-29"])
def test_date_forms_valid(tmp_path, date):
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    assert page_shape.value_check({"begin": date}, fields, lists) == ()


@pytest.mark.parametrize(
    "date", ["27.06.2025", "2025-13", "2025-02-30", "2023-02-29", "25", "2025-7", "tomorrow",
              "2025-07-01T10:00", "0000"]
)  # fmt: skip
def test_date_forms(tmp_path, date):
    """Only year, year-month, year-month-day with a valid calendar date; message with path and
    format."""
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    value = {"begin": date, "appointments": [{"date": date}]}
    error = page_shape.value_check(value, fields, lists)
    assert len(error) == 2
    for path in ("begin", "appointments[0].date"):
        _a(error, f"{path}: „{date}“ is not a date (YYYY, YYYY-MM or YYYY-MM-DD)")


def test_period_only_from_and_to(tmp_path):
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    check = page_shape.value_check
    assert check({"bauzeit": {"from": "2025"}}, fields, lists) == ()
    assert check({"bauzeit": {"until": "2027-01", "from": ""}}, fields, lists) == ()
    (notice,) = check({"bauzeit": {"from": "2025", "duration": "2 Jahre"}}, fields, lists)
    assert notice == "bauzeit.duration: a period only has from and until"
    (notice,) = check({"bauzeit": {"from": "Frühjahr"}}, fields, lists)
    assert notice.startswith("bauzeit.from: „Frühjahr“ is not a date")
    (notice,) = check({"bauzeit": "2025 bis 2027"}, fields, lists)
    assert notice.startswith("bauzeit: wrong type")


def test_value_and_values_only_from_the_list(tmp_path):
    """Also the key facts case: rejected outside, valid from the list."""
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    check = page_shape.value_check
    assert check({"role": "Architekt"}, fields, lists) == (
        "role: „Architekt“ is not in the value list „roles“",
    )
    assert check({"roles": ["Eigner", "Architekt"]}, fields, lists) == (
        "roles: „Architekt“ is not in the value list „roles“",
    )
    assert check({"role": "Eigner", "roles": ["Auftraggeber"]}, fields, lists) == ()


def test_wrong_types_one_message_each(tmp_path):
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    value = {
        "vorhaben": 5,
        "performance": {"a": 1},
        "roles": "Eigner",
        "appointments": "tomorrow",
        "predecessor": 25001,
        "begin": 2025,
        "role": ["Eigner"],
    }
    error = page_shape.value_check(value, fields, lists)
    assert len(error) == len(value)
    for name in value:
        _a(error, f"{name}: wrong type")
    (notice,) = page_shape.value_check({"performance": ["a", 3]}, fields, lists)
    assert notice == "performance: wrong type (expected list of texts, found: list)"
    (notice,) = page_shape.value_check({"appointments": ["Abnahme"]}, fields, lists)
    assert notice.startswith("appointments[0]: wrong type (expected object")


def test_empty_is_allowed(tmp_path):
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    for empty in ("", None, [], {}):
        value = {field["name"]: empty for field in ALL_FIELDS}
        assert page_shape.value_check(value, fields, lists) == (), empty
    assert page_shape.value_check({}, fields, lists) == ()
    assert page_shape.value_check({"appointments": [{}]}, fields, lists) == ()


def test_only_known_removes_and_reports(tmp_path):
    """Unknown fields drop out, also in subfields; the input stays unchanged."""
    fields, _ = _fields(tmp_path, ALL_FIELDS, ROLES)
    value = {
        "vorhaben": "Halle",
        "wetter": "sonnig",
        "appointments": [{"trigger": "Abnahme", "time_of_day": "10:00"}, "kein Objekt"],
    }
    beforehand = copy.deepcopy(value)
    cleaned, rel_path = page_shape.only_known(value, fields)
    assert cleaned == {"vorhaben": "Halle",
                         "appointments": [{"trigger": "Abnahme"}, "kein Objekt"]}  # fmt: skip
    assert rel_path == ("wetter", "appointments[0].time_of_day")
    assert value == beforehand
    cleaned["appointments"][0]["trigger"] = "geändert"
    assert value == beforehand
    assert page_shape.only_known(["none", "Objekt"], fields) == (["none", "Objekt"], ())


def test_has_content():
    has = page_shape.has_content
    assert has({"text": "x"})
    assert has({"empty": "", "list": ["a"]})
    assert has({"period": {"from": "2025"}})
    assert not has({})
    assert not has({"a": "", "b": None, "c": [], "d": {}, "e": [{}], "f": {"from": ""}})
    for none_object in (None, "text", ["a"], 3):
        assert not has(none_object)


def test_dropped_entries(tmp_path):
    """Only entries that have disappeared from list fields (texts, values, entries); other
    field kinds and new entries do not count."""
    fields, _ = _fields(tmp_path, ALL_FIELDS, ROLES)
    old = {"vorhaben": "Halle", "performance": ["Abschnitt", "Aufbau"], "roles": ["Eigner"],
           "appointments": [{"trigger": "Anfrage"}, {"trigger": "Abnahme"}]}  # fmt: skip
    new = {"vorhaben": "Halle Nord", "performance": ["Aufbau", "Wasserhaltung"],
           "appointments": [{"trigger": "Abnahme"}]}  # fmt: skip
    rel_path = page_shape.dropped_entries(old, new, fields)
    assert [(field.name, entry) for field, entry in rel_path] == [
        ("performance", "Abschnitt"), ("roles", "Eigner"), ("appointments", {"trigger": "Anfrage"}),
    ]  # fmt: skip
    assert page_shape.dropped_entries(None, new, fields) == ()
    assert page_shape.dropped_entries(old, old, fields) == ()


def test_check_does_not_change_the_input(tmp_path):
    fields, lists = _fields(tmp_path, ALL_FIELDS, ROLES)
    value = json.loads(json.dumps(VALID))
    page_shape.value_check(value, fields, lists)
    page_shape.has_content(value)
    assert value == VALID
