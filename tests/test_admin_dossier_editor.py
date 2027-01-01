"""Tests of the editor of the dossier: what it gets from the server (`cli.admin.dossier_editor`),
its templates (`config.dossier_templates`), and that `Admin.save` lets no dossier through that the
next round could not build.

What the editor itself does is checked in a browser, like the rest of the page.
"""

import json
import re

import pytest

from tests.environment import locations as test_locations
from vbkb.base import catalog
from vbkb.cli.admin import dossier_editor, logic
from vbkb.config import dossier_templates, load, page_shape, registry, self_check
from vbkb.render import wording
from vbkb.rules import date_rule
from vbkb.tasks import parties_occurrences

FILES = sorted(dossier_templates.FOLDER.glob("*/*.json"))
PAGE, HEADER, LISTS = page_shape.PAGE, page_shape.HEADER, page_shape.VALUE_LISTS
PARTIES = "features.parties.enabled"
PARTY_FIELDS = "features.parties.fields"
KEYWORDS = "features.facts.keywords"
FILTER = "dossier.findings_filter"


class World:
    def __init__(self, root, language="en"):
        places = test_locations.fresh_locations(
            root, config={"language": language, "dossier": {}}, example=False
        )
        self.config = places.config
        self.admin = logic.Admin(places.config)

    def write(self, settings):
        """The config as somebody could have written it by hand."""
        raw = json.loads(self.config.read_text(encoding="utf-8"))
        self.config.write_text(json.dumps({**raw, **settings}), encoding="utf-8")

    def values(self):
        return self.admin.state()["values"]

    def save(self, changes, remove=()):
        answer = self.admin.save(self.admin.stamp(), changes, remove, "Test")
        json.dumps(answer)
        return answer


@pytest.fixture
def world(tmp_path):
    before = catalog.language()
    yield World(tmp_path / "world")
    catalog.use(before)


def _field(name, kind="text", **more):
    return {"name": name, "type": kind, **more}


def _page(*fields, part="topic", **more):
    snippet = {"part": part, "instruction": "What it is about.", "fields": list(fields)}
    return [{"title": "A", "source": "ai", "links": True, "snippet": [snippet], **more}]


# --- Templates --------------------------------------------------------------------------------


def test_every_template_belongs_to_a_language():
    assert FILES
    assert {file.parent.name for file in FILES} <= set(catalog.languages())
    assert {path.suffix for path in dossier_templates.FOLDER.glob("*/*")} == {".json"}


@pytest.mark.parametrize("file", FILES, ids=lambda file: f"{file.parent.name}-{file.stem}")
def test_template_is_a_valid_dossier(file, tmp_path):
    before = catalog.language()
    try:
        world = World(tmp_path / "world", file.parent.name)
        settings = dossier_templates.read(file)["settings"]
        assert self_check.page({**world.values(), **settings}) == ()
        assert world.save(settings)["ok"]
        values = world.values()
        assert {key: values[key] for key in settings} == settings
    finally:
        catalog.use(before)


@pytest.mark.parametrize("file", FILES, ids=lambda file: f"{file.parent.name}-{file.stem}")
def test_template_uses_each_of_its_lists_and_every_block(file):
    settings = dossier_templates.read(file)["settings"]
    lists = {entry["name"] for entry in settings[LISTS]}
    assert lists == set(re.findall(r'"value_list": "([^"]+)"', json.dumps(settings)))
    assert all(entry["values"] for entry in settings[LISTS])
    blocks = {section["script"] for section in settings[PAGE] if section["source"] == "script"}
    assert blocks == set(page_shape.BLOCKS)


def test_templates_leave_deviating_documents_to_the_findings():
    """The old block `uncertain` is gone, and no caption or title promises what the box of the
    contradictions shows."""
    for file in FILES:
        text = file.read_text(encoding="utf-8")
        assert "uncertain" not in text, file
        shown = re.findall(r'"(?:caption|title)": "([^"]+)"', text)
        assert not re.findall("discrepan|contradic|widerspr", " ".join(shown), re.I), file


def test_date_of_the_inquiry_is_never_that_of_another_document():
    template = dossier_templates.read(dossier_templates.FOLDER / "de" / "construction_company.json")
    (field,) = (f for f in template["settings"][HEADER] if f["name"] == "anfrage_vom")
    assert "sonst des ersten Dokuments" not in field["instruction"]
    assert "sonst leer" in field["instruction"]


def _kinds(fields):
    """Name of each field with its type and the same of its subfields."""
    return {field["name"]: (field["type"], _kinds(field.get("subfields", ()))) for field in fields}


@pytest.mark.parametrize("language", catalog.languages())
def test_snippets_of_the_same_file_have_the_same_fields(language):
    """Otherwise the content of finished dossiers counts as valid under another structure: nothing
    is filled in again, and what the new structure does not know is lost."""
    pages = {"default": registry.default_value(PAGE, registry.ENTRIES[PAGE], language)}
    for template in dossier_templates.of_language(language):
        pages[template["name"]] = template["settings"][PAGE]
    found = {}
    for name, page in pages.items():
        for section in page:
            for snippet in section.get("snippet", ()):
                kinds = _kinds(snippet["fields"])
                first, wanted = found.setdefault(snippet["part"], (name, kinds))
                assert kinds == wanted, f"{snippet['part']}: {name} differs from {first}"


@pytest.mark.parametrize("language", catalog.languages())
def test_only_templates_of_the_language_are_offered(language):
    own = [file.stem for file in FILES if file.parent.name == language]
    assert [entry["name"] for entry in dossier_templates.of_language(language)] == own


def test_new_file_is_a_new_template_and_a_broken_one_is_left_out(tmp_path, monkeypatch):
    monkeypatch.setattr(dossier_templates, "FOLDER", tmp_path)
    good = {
        "title": "T",
        "text": "x",
        "settings": {PAGE: _page(_field("a")), HEADER: [], LISTS: []},
    }
    broken = {
        "b_no_json": "{",
        "c_no_object": "[]",
        "d_without_title": json.dumps({**good, "title": ""}),
        "e_foreign_setting": json.dumps(
            {**good, "settings": {**good["settings"], "language": "de"}}
        ),
        "f_wrong_type": json.dumps({**good, "settings": {**good["settings"], HEADER: "no"}}),
        "g_unknown_field": json.dumps({**good, "settings": {**good["settings"], PAGE: [{"x": 1}]}}),
        "h_setting_missing": json.dumps({**good, "settings": {PAGE: [], KEYWORDS: ["One"]}}),
        "i_no_words": json.dumps({**good, "settings": {**good["settings"], KEYWORDS: "One"}}),
        "j_no_text": json.dumps({**good, "settings": {**good["settings"], FILTER: ["One."]}}),
    }
    (tmp_path / "en").mkdir()
    for name, text in {"a_good": json.dumps(good), **broken}.items():
        (tmp_path / "en" / f"{name}.json").write_text(text, encoding="utf-8")
    (found,) = dossier_templates.of_language("en")
    assert (found["name"], found["notes"]) == ("a_good", [])
    assert found["settings"][PAGE][0]["snippet"][0]["update"] is True  # the default is filled in
    assert dossier_templates.of_language("es") == []


@pytest.mark.parametrize("more", [{}, {KEYWORDS: ["One", "Two"]}, {FILTER: "Only sums."}])
def test_template_may_bring_keywords_and_a_filter_text(more, tmp_path):
    settings = {PAGE: [], HEADER: [], LISTS: [], **more}
    file = tmp_path / "own.json"
    file.write_text(json.dumps({"title": "T", "text": "x", "settings": settings}), encoding="utf-8")
    assert dossier_templates.read(file)["settings"] == settings


@pytest.mark.parametrize("file", FILES, ids=lambda file: f"{file.parent.name}-{file.stem}")
def test_supplied_template_brings_words_the_default_does_not_have(file):
    words = dossier_templates.read(file)["settings"][KEYWORDS]
    default = registry.default_value(KEYWORDS, registry.ENTRIES[KEYWORDS], file.parent.name)
    assert len({word.casefold() for word in (*words, *default)}) == len(words) + len(default) == 10


@pytest.mark.parametrize("file", FILES, ids=lambda file: f"{file.parent.name}-{file.stem}")
def test_supplied_template_brings_a_filter_text_of_a_few_sentences(file):
    text = dossier_templates.read(file)["settings"][FILTER]
    assert 3 <= len(re.findall(r"\.(?: |$)", text)) <= 6
    assert text == text.strip()


@pytest.mark.parametrize("file", FILES, ids=lambda file: f"{file.parent.name}-{file.stem}")
def test_supplied_filter_text_shows_another_house_number(file):
    """Otherwise the AI takes 14 and 41 in the same street for two spellings of one address."""
    sentence = {
        "de": "Eine andere Hausnummer oder Postleitzahl ist eine andere Adresse und wird",
        "en": "A different house number or ZIP code is a different address and is shown.",
        "en_gb": "A different house number or postcode is a different address and is shown.",
        "es": "Otro número de calle u otro código postal es otra dirección y se muestra.",
    }[file.parent.name]
    assert sentence in dossier_templates.read(file)["settings"][FILTER]


# --- Rules and patterns -----------------------------------------------------------------------


def test_state_brings_what_the_editor_needs(world):
    found = world.admin.state()["dossier_editor"]
    json.dumps(found)
    assert found["rules"]["reserved"] == list(page_shape.RESERVED)
    assert set(found["rules"]) == {
        "types",
        "header_types",
        "sources",
        "with_snippets",
        "blocks",
        "reserved",
        "program_fields",
    }
    assert found["rules"]["program_fields"] == list(page_shape.PROGRAM_FIELDS)


def test_patterns_are_those_the_program_searches_with():
    patterns = dossier_editor.data("en")["patterns"]
    assert patterns["address"] == parties_occurrences.MAIL_EXPRESSION
    whole = patterns["postal_code"].replace(patterns["postal_code_mark"], r"\d{5}")
    assert whole == parties_occurrences.postal_code_expression(r"\d{5}")
    assert re.search(whole, "12345 Example")[0] == "12345 Example"
    assert patterns["month_mark"] == registry.MONTH_NAME


def _hit(day, month, year, month_name=""):
    return {"day": day, "month": month, "month_name": month_name, "year": year}


def test_read_dates_says_what_the_program_reads():
    """The same as `date_rule.find_data`: what it drops is no date here either."""
    months = ["January", "February", "March", "April", "May"]
    hits = {
        "05/13/2025": _hit("13", "05", "2025"),
        "25/12/2025": _hit("12", "25", "2025"),
        "02/31/2025": _hit("31", "02", "2025"),
        "05/03/1985": _hit("03", "05", "1985"),
        "05/03/98": _hit("03", "05", "98"),
        "3 Feb 2025": _hit("3", "", "2025", "Feb"),
        "3 Foo 2025": _hit("3", "", "2025", "Foo"),
    }
    answer = dossier_editor.read_dates(list(hits.values()), months)
    assert answer["ok"]
    assert dict(zip(hits, answer["dates"], strict=True)) == {
        "05/13/2025": "2025-05-13",
        "25/12/2025": None,
        "02/31/2025": None,
        "05/03/1985": None,
        "05/03/98": "1998-05-03",
        "3 Feb 2025": "2025-02-03",
        "3 Foo 2025": None,
    }
    assert answer["years"] == [date_rule.YEAR_FROM, date_rule.YEAR_UNTIL]
    forms = [
        r"(?P<month>\d\d)/(?P<day>\d\d)/(?P<year>\d{4}|\d\d)",
        r"(?P<day>\d) (?P<month_name>\w+) (?P<year>\d{4})",
    ]
    for text, day in zip(hits, answer["dates"], strict=True):
        found = [one.isoformat() for one in date_rule.find_data(text, months, forms)]
        assert found == ([day] if day else []), text


@pytest.mark.parametrize("hit", [{}, _hit("", "05", "2025"), _hit("3", "May", "2025")])
def test_read_dates_without_a_number_is_no_date(hit):
    """A form may leave a part out or catch a word there; that is no reason for an error."""
    assert dossier_editor.read_dates([hit], ["January"])["dates"] == [None]


@pytest.mark.parametrize("part", ["day", "month", "year"])
def test_read_dates_with_a_huge_number_is_no_date(part):
    """A form of the company may catch any number of digits."""
    hit = {**_hit("3", "05", "2025"), part: "9" * 30}
    assert dossier_editor.read_dates([hit], ["January"])["dates"] == [None]


@pytest.mark.parametrize("language", ["de", "en", "en_gb", "es"])
def test_hint_at_the_file_name_allows_capital_letters_too(language):
    """As `partProblem` in `editor.js` does."""
    hint = wording.CORE.per_language[language]["admin.ui.editor.snippet.part.hint"]
    both = {"de": "große und kleine", "es": "mayúsculas y minúsculas"}
    assert both.get(language, "capital and small") in hint


@pytest.mark.parametrize("language", catalog.languages())
def test_every_default_date_form_has_an_example_of_its_own(language):
    """The tree names a date form by the first example it finds that no earlier form has taken."""
    left = wording.CORE.per_language[language]["admin.ui.editor.pattern.date.examples"].split("\n")

    def default(key):
        return registry.default_value(key, registry.ENTRIES[key], language)

    months = "|".join(default("features.facts.months"))
    for form in default("features.facts.date_patterns"):
        expression = re.compile(form.replace(registry.MONTH_NAME, f"(?:{months})"), re.IGNORECASE)
        hits = {text: expression.fullmatch(text) for text in left}
        fitting = [
            text
            for text, hit in hits.items()
            if hit and int(hit.groupdict().get("month") or 1) <= 12
        ]
        assert fitting, form
        left.remove(fitting[0])


@pytest.mark.parametrize("language", catalog.languages())
def test_notes_say_for_which_source_they_hold(language):
    """Each note names the sources and places by the words the page itself shows for them."""
    texts = wording.CORE.per_language[language]
    ai, facts = (texts[f"admin.ui.editor.source.{source}"] for source in ("ai", "facts"))
    reading = texts["admin.ui.editor.reading.note"]
    assert ai in reading and facts in reading
    assert texts["admin.label.features.facts.hint_dossier"] in reading
    assert texts["admin.label.features.facts.keywords"] in reading
    assert ai in texts["admin.ui.editor.pattern.dates.note"]
    for key in (
        "admin.page.reading.title",
        "admin.section.reading.word_lists.title",
        "admin.row.reading.word_lists.core_documents",
    ):
        assert texts[key] in texts["admin.ui.editor.source.ai.note"], key


SUBJECT = {"de": "Betreff", "en": "subject", "en_gb": "subject", "es": "asunto"}


@pytest.mark.parametrize("language", catalog.languages())
def test_search_for_parties_names_the_mail_headers_that_go_to_the_ai(language):
    texts = wording.CORE.per_language[language]
    for key in ("admin.ui.editor.parties.search.note", "config.features.parties.enabled"):
        assert SUBJECT[language] in texts[key], key


@pytest.mark.parametrize("language", catalog.languages())
def test_links_of_a_section_are_named_after_the_sheets_they_lead_to(language):
    texts = wording.CORE.per_language[language]
    index = texts["document_index.title"].split(" — ")[0].casefold()
    for name in ("section.links", "flaw.no_links", "flaw.many_links"):
        assert index in texts[f"admin.ui.editor.{name}"].casefold(), name


# --- Saving -----------------------------------------------------------------------------------


def test_rebuilt_page_with_a_new_list_is_saved(world):
    lists = [*world.values()[LISTS], {"name": "colours", "values": ["red", "blue"]}]
    page = _page(_field("colour", "values", value_list="colours"))
    assert world.save({PAGE: page, LISTS: lists})["ok"]
    values = load.load(world.config).values
    assert values[PAGE][0]["snippet"][0]["fields"][0]["value_list"] == "colours"
    assert self_check.page(values) == ()


@pytest.mark.parametrize(
    ("change", "key", "place", "reason"),
    [
        ({PAGE: _page(_field("a"), part="header")}, PAGE, 1, "is reserved"),
        ({PAGE: _page(_field("a"), _field("a"))}, PAGE, 1, "duplicated"),
        ({PAGE: _page(_field("a", "value", value_list="none"))}, PAGE, 1, "known value list"),
        ({PAGE: _page(_field("a"), links=False)}, PAGE, None, "links: true"),
        ({LISTS: [{"name": "x"}, {"name": "x"}]}, LISTS, None, "more than once"),
    ],
)
def test_unusable_dossier_is_refused(world, change, key, place, reason):
    before = world.config.read_bytes()
    answer = world.save(change)
    assert (answer["ok"], answer["reason"]) == (False, "invalid")
    messages = [m for m in answer["messages"] if reason in m["detail"]]
    label = world.admin.state()["settings"][key]["label"]
    wanted = label if place is None else f"{label}{logic.PART}{place}"
    assert messages and {(m["code"], m["key"], m["label"]) for m in messages} == {
        ("shape_invalid", key, wanted)
    }
    assert not any(key in message["detail"] for message in messages)
    assert world.config.read_bytes() == before


def test_parties_need_their_list_only_while_they_are_on(world):
    lists = {LISTS: [], PAGE: _page(_field("a"))}
    assert world.save(lists)["ok"]
    answer = world.save({PARTIES: True})
    assert {(m["code"], m["key"]) for m in answer["messages"]} == {
        ("parties_invalid", PARTY_FIELDS)
    }


def _links(count):
    """`count` sections with the links (only one may have them) and one without."""
    sections = [_page(_field("a"), part=f"part_{n}")[0] for n in range(count)]
    return [{"title": "T", "source": "fixed", "text": "x"}, *sections]


def _without_links(page, n):
    return [
        {**section, "links": section.get("links", False) and i != n}
        for i, section in enumerate(page)
    ]


TWICE = [
    *_page(_field("a", header=True)),
    {"title": "T", "source": "fixed", "text": "x"},
]
UNKNOWN = _page(_field("a", "nonsense"))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ({"page": _links(3)}, _links(3)[1:]),
        ({"page": _links(3)}, _without_links(_links(3), 1)),
        ({"page": TWICE, "header_fields": [_field("a")]}, TWICE[::-1]),
        ({"page": UNKNOWN}, _page(_field("b", "nonsense"))),
        ({"page": UNKNOWN}, _page(_field("a", "nonsense"), _field("b", "nonsense"))),
    ],
    ids=["other section out", "one link less", "other order", "other name", "one more"],
)
def test_what_was_wrong_before_does_not_stop_saving(world, before, after):
    """Otherwise nobody could correct one mistake after the other."""
    world.write({"dossier": before})
    assert self_check.page(world.values())
    assert world.save({PAGE: after})["ok"]
    assert self_check.page(world.values())  # still wrong, and saved all the same


def test_page_and_parties_are_judged_apart(world):
    """An old mistake in one of them does not hide a new one in the other."""
    unusable = [_field("x", "value", value_list="none")]
    good = world.values()[PARTY_FIELDS]
    world.write({"dossier": {"page": UNKNOWN}, "features": {"parties": {"enabled": True}}})
    answer = world.save({PARTY_FIELDS: unusable})
    assert {(m["code"], m["key"]) for m in answer["messages"]} == {
        ("parties_invalid", PARTY_FIELDS)
    }
    world.write(
        {
            "dossier": {"page": _page(_field("a"))},
            "features": {"parties": {"enabled": True, "fields": unusable}},
        }
    )
    answer = world.save({PAGE: UNKNOWN})
    assert {(m["code"], m["key"]) for m in answer["messages"]} == {("shape_invalid", PAGE)}
    assert world.save({PARTY_FIELDS: good})["ok"]
