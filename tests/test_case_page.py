"""Tests of `case_page`: `_Project.md` from state, header, snippets and text blocks, according to
the page shape of the config."""

import dataclasses
import html
import re

import pytest

from tests.environment import locations as test_locations
from vbkb.config import page_shape, settings
from vbkb.render import case_page, web_pages, wording
from vbkb.rules import findings

INSTRUCTION = "Schreib auf, was dazu bekannt ist."
REFS = ("_Notes", "_Document_Index", "_Parties")
MARK = "%% Noch nicht aufbereitet — die KI hat diese Akte noch nicht gefüllt. %%"
GERMAN_PAGE = test_locations.GERMAN_PAGE
NOTHING = findings.View(shown=(), further=0)


def _s(part, fields, **further):
    return {"part": part, "instruction": INSTRUCTION, "fields": fields, **further}


def _ai(title, *snippet, source="ai", **further):
    return {"title": title, "source": source, "snippet": list(snippet), **further}


def _script(title, block, **further):
    return {"title": title, "source": "script", "script": block, **further}


def _shape(tmp_path, page=None, header=None, value_lists=None, **dossier):
    dossier["page"] = GERMAN_PAGE if page is None else page
    dossier.setdefault("misc_caption", "Sonstiges")
    if header is not None:
        dossier["header_fields"] = header
    if value_lists is not None:
        value_lists = {"roles": ["Auftraggeber"], **value_lists}  # the default page needs it
        dossier["value_lists"] = [{"name": n, "values": w} for n, w in value_lists.items()]
    locations = test_locations.fresh_locations(tmp_path, config={"dossier": dossier}, example=False)
    shape = page_shape.shape(settings.for_round(settings.start(locations.config)))
    assert shape.error == ()
    return shape


def _state(**fields):
    state = {
        "remarks": [],
        "type": "Projekt",
        "num": "4711",
        "name": "Musterhalle",
        "folder_path": "P:\\Projekte\\4711 Musterhalle",
        "incorporated_until": None,
        "base": None,
        "parties_base": None,
        "still_not_incorporated": None,
        "count_documents": 12,
        "tags": ["company", "case"],
    }
    state.update(fields)
    return state


def _page(
    shape,
    state=None,
    header=None,
    parts=None,
    texts=None,
    refs=REFS,
    field_type="type",
    findings=NOTHING,
    **further,
):
    return case_page.page(
        shape=shape,
        state=_state() if state is None else state,
        header=header,
        parts=parts or {},
        texts=texts or {},
        refs=refs,
        field_type=field_type,
        findings=findings,
        **further,
    )


def _header_lines(text):
    header = text.split("---\n")[1]
    return header.splitlines()


def _section(text, title):
    """The text under `## title` up to the next heading of level 2."""
    parts = text.split(f"\n## {title}\n", 1)
    assert len(parts) == 2, title
    return parts[1].split("\n## ", 1)[0].strip("\n")


def _title(text):
    return [line[3:] for line in text.splitlines() if line.startswith("## ")]


# A small page shape with all kinds of sections.
TEXT = {"name": "text", "type": "text"}


def _small(tmp_path, **dossier):
    page = [
        _script("Bearbeitung", "edit"),
        _ai("Kurzbild", _s("short_image", [TEXT])),
        _script("Ablage", "inventory"),
        _ai("Verweise", _s("refs", [TEXT]), links=True),
        _script("Weiteres", "further"),
    ]
    dossier.setdefault("misc", "")
    return _shape(tmp_path, page=page, **dossier)


# --- Skeleton and header ----------------------------------------------------------------------


def test_skeleton_as_in_the_recording(tmp_path):
    shape = _shape(
        tmp_path,
        header=[
            {"name": "teilnehmer", "type": "text", "caption": "Teilnehmer"},
            {"name": "project_status", "type": "value", "value_list": "status"},
            {"name": "status_date", "type": "date"},
        ],
        value_lists={"status": ["Offen", "Aktuell"]},
    )
    state = _state(
        num="6440",
        name="Torfeldaue - Umbau Gartenhaus",
        folder_path="C:\\daten\\projekte\\6440 Torfeldaue - Umbau Gartenhaus",
        count_documents=379,
        tags=["company", "case"],
    )
    text = _page(
        shape,
        state=state,
        texts={"inventory": "Gesamt: 379 Dateien einzeln\n"},
        field_type="Projekt_oder_Angebot",
    )
    assert text == (
        "---\n"
        "Projekt_oder_Angebot: Projekt\n"
        'num: "6440"\n'
        'name: "Torfeldaue - Umbau Gartenhaus"\n'
        'teilnehmer: ""\n'
        'project_status: ""\n'
        'status_date: ""\n'
        "folder_path: 'C:\\daten\\projekte\\6440 Torfeldaue - Umbau Gartenhaus'\n"
        "incorporated_until: null\n"
        "count_documents: 379\n"
        "tags: [company, case]\n"
        "---\n"
        "\n"
        "# 6440 — Torfeldaue - Umbau Gartenhaus\n"
        "\n"
        "[[INDEX|Projektübersicht (INDEX)]]\n"
        "\n"
        "> [!info] Status: **Projekt**\n"
        "\n"
        f"{MARK}\n"
    )


def test_a1_header_in_fixed_order_type_first(tmp_path):
    shape = _shape(
        tmp_path,
        header=[
            {"name": "auftraggeber", "type": "text"},
            {"name": "condition", "type": "value", "value_list": "condition"},
        ],
        value_lists={"condition": ["läuft", "rests"]},
    )
    state = _state(
        incorporated_until="2026-12-01",
        deep_scan_state="2026-12-07T02:14:09",
        base=["a" * 64],
    )
    text = _page(
        shape,
        state=state,
        header={"auftraggeber": "Muster GmbH", "condition": "läuft"},
        parts={"key_figures": {"label": "Halle"}},
    )
    assert _header_lines(text) == [
        "type: Projekt",
        'num: "4711"',
        'name: "Musterhalle"',
        'auftraggeber: "Muster GmbH"',
        'condition: "läuft"',
        "folder_path: 'P:\\Projekte\\4711 Musterhalle'",
        "incorporated_until: 2026-12-01",
        "count_documents: 12",
        "tags: [company, case]",
    ]


def test_a2_company_header_fields_even_without_value(tmp_path):
    shape = _shape(
        tmp_path,
        header=[{"name": "auftraggeber", "type": "text"}, {"name": "condition", "type": "text"}],
    )
    lines = _header_lines(_page(shape, header={"condition": "läuft"}))
    assert 'auftraggeber: ""' in lines
    assert 'condition: "läuft"' in lines
    assert "incorporated_until: null" in lines


def test_header_missing_or_broken_company_fields_empty(tmp_path):
    shape = _shape(tmp_path, header=[{"name": "auftraggeber", "type": "text"}])
    for header in (None, ["kein Objekt"], {"auftraggeber": 5}):
        assert 'auftraggeber: ""' in _header_lines(_page(shape, header=header))


def test_a18_worked_in_until_and_open_cannot_be_overwritten(tmp_path):
    shape = _shape(
        tmp_path,
        header=[
            {"name": "incorporated_until", "type": "text"},
            {"name": "auftraggeber", "type": "text"},
        ],
    )
    state = _state(
        incorporated_until="2026-11-20",
        still_not_incorporated="2026-12-02",
        base=["b" * 64],
    )
    header = {"incorporated_until": "von der Firma", "auftraggeber": "X"}
    lines = _header_lines(_page(shape, state=state, header=header))
    assert [z for z in lines if z.startswith("incorporated_until")] == [
        "incorporated_until: 2026-11-20"
    ]
    assert "still_not_incorporated: 2026-12-02" in lines
    assert lines.index("still_not_incorporated: 2026-12-02") < lines.index("count_documents: 12")
    assert not [z for z in lines if "base" in z or "von der Firma" in z]
    without = _header_lines(_page(shape, state=_state(incorporated_until="2026-11-20")))
    assert not [z for z in without if z.startswith("still_not_incorporated")]


def test_a27_changes_worked_in_until_in_the_header(tmp_path):
    shape = _shape(tmp_path)
    state = _state(incorporated_until="2026-12-01", change_until="2026-12-05T14:30")
    lines = _header_lines(_page(shape, state=state))
    assert lines.index("incorporated_until: 2026-12-01") + 1 == lines.index(
        "change_incorporated_until: 2026-12-05 14:30"
    )
    assert lines.index("change_incorporated_until: 2026-12-05 14:30") + 1 == lines.index(
        "count_documents: 12"
    )
    assert not [z for z in _header_lines(_page(shape)) if z.startswith("changes")]


def test_excluded_in_the_header_and_as_a_box(tmp_path):
    shape = _shape(tmp_path)
    state = _state(excluded="2026-12-07")
    text = _page(shape, state=state, parts={"about_what": {"description": "Halle"}})
    lines = _header_lines(text)
    assert lines.index("count_documents: 12") + 1 == lines.index("excluded: 2026-12-07")
    trunk = text.split("> [!info] Status: **Projekt**\n\n", 1)[1]
    assert trunk.startswith("> [!warning] Vorgang ausgeschlossen (07.12.2026)\n> ")
    assert "Seite, die Teile und die Notizen bleiben" in trunk.split("\n\n")[0]


def test_a21_header_field_date_as_day_month_year(tmp_path):
    shape = _shape(tmp_path, header=[{"name": "as_of", "type": "date"}])
    assert 'as_of: "27.06.2025"' in _header_lines(_page(shape, header={"as_of": "2025-06-27"}))
    assert 'as_of: "06.2025"' in _header_lines(_page(shape, header={"as_of": "2025-06"}))


@pytest.mark.parametrize(
    ("language", "day", "month"),
    [
        ("de", "27.06.2025", "06.2025"),
        ("en", "2025-06-27", "2025-06"),
        ("es", "27/06/2025", "06/2025"),
    ],
)
def test_date_in_the_date_form_of_the_set_language(language, day, month):
    """Day and month in the form of the language file; a year stays, nonsense unchanged."""
    wording.use(language)
    assert case_page.date("2025-06-27") == day
    assert case_page.date("2025-06") == month
    assert case_page.date("2027") == "2027"
    assert case_page.date(" 2025-13-45 ") == "2025-13-45"


def test_a20_header_from_header_facts_and_marked_fields(tmp_path):
    page = [
        _ai(
            "Lage",
            _s(
                "situation",
                [
                    {"name": "location", "type": "text", "header": True},
                    {"name": "kreis", "type": "text", "header": True},
                    {"name": "text", "type": "text"},
                ],
            ),
            links=True,
        )
    ]
    shape = _shape(tmp_path, page=page, header=[{"name": "auftraggeber", "type": "text"}])
    text = _page(
        shape,
        header={"auftraggeber": "Muster GmbH", "foreign": "never"},
        parts={"situation": {"location": "Torfeld", "kreis": "", "text": "Am Hafen"}},
    )
    lines = _header_lines(text)
    assert lines.index('auftraggeber: "Muster GmbH"') + 1 == lines.index('location: "Torfeld"')
    assert lines.index('location: "Torfeld"') + 1 == lines.index(
        "folder_path: 'P:\\Projekte\\4711 Musterhalle'"
    )
    assert "never" not in text and "foreign" not in text
    assert not [z for z in lines if z.startswith("kreis")]


def test_fields_a4_header_only_marked_fields(tmp_path):
    page = [
        _ai(
            "Eckdaten",
            _s(
                "key_figures",
                [
                    {"name": "location", "type": "text", "header": True},
                    {"name": "as_of", "type": "date", "header": True},
                    {"name": "vorhaben", "type": "text"},
                ],
            ),
            links=True,
        )
    ]
    shape = _shape(tmp_path, page=page)
    parts = {"key_figures": {"location": "Torfeld", "as_of": "2025-06-27", "vorhaben": "Halle"}}
    lines = _header_lines(_page(shape, parts=parts))
    assert 'location: "Torfeld"' in lines
    assert 'as_of: "27.06.2025"' in lines
    assert not [z for z in lines if z.startswith("vorhaben")]
    without = _header_lines(_page(shape, parts={"key_figures": {"location": "Torfeld"}}))
    assert not [z for z in without if z.startswith("as_of")]


def test_a25_facts_snippet_with_header_field(tmp_path):
    page = [
        _ai("Kurzbild", _s("short_image", [TEXT]), links=True),
        _ai(
            "Termine",
            _s("appointments", [{"name": "baubeginn", "type": "date", "header": True}]),
            source="facts",
        ),
    ]
    shape = _shape(tmp_path, page=page)
    text = _page(shape, parts={"appointments": {"baubeginn": "2026-03-02"}})
    assert 'baubeginn: "02.03.2026"' in _header_lines(text)
    assert "02.03.2026" in _section(text, "Termine")


def test_new_company_a9_field_of_the_type(tmp_path):
    shape = _shape(tmp_path)
    text = _page(shape, state=_state(type="Technik"), field_type="case_type")
    assert _header_lines(text)[0] == "case_type: Technik"
    assert "Vorgangstyp" not in text
    assert "> [!info] Status: **Technik**" in text


def test_config_tags_from_the_state(tmp_path):
    shape = _shape(tmp_path)
    assert "tags: [case, extra]" in _header_lines(
        _page(shape, state=_state(tags=["case", "extra"]))
    )
    assert "tags: []" in _header_lines(_page(shape, state=_state(tags=[])))


def test_folder_path_with_apostrophe_and_without_number(tmp_path):
    shape = _shape(tmp_path)
    text = _page(shape, state=_state(num=None, folder_path="P:\\Bob's Ordner"))
    lines = _header_lines(text)
    assert "num: null" in lines
    assert "folder_path: 'P:\\Bob''s Ordner'" in lines
    assert "\n# Musterhalle\n" in text


# --- Body ---------------------------------------------------------------------------------------


def test_a6_without_ai_parts_skeleton(tmp_path):
    shape = _shape(tmp_path)
    text = _page(shape, texts={"inventory": "Gesamt: 3", "further": "von Hand"})
    assert text.endswith("> [!info] Status: **Projekt**\n\n" + MARK + "\n")
    assert "\n## " not in text
    assert "Gesamt" not in text and "von Hand" not in text


def test_skeleton_also_with_broken_or_empty_snippet(tmp_path):
    shape = _shape(tmp_path)
    parts = {
        "key_figures": None,
        "about_what": {},
        "status": {"status": ""},
        "links": "broken",
    }
    assert MARK in _page(shape, parts=parts)


def test_a3_sections_in_list_order_with_body(tmp_path):
    shape = _shape(tmp_path)
    parts = {
        "key_figures": {"label": "Halle Nord", "appointments": ["Abnahme"]},
        "about_what": {"description": "Neubau einer Halle."},
        "parties": {"parties": [{"role": "Auftraggeber", "company": "Muster GmbH"}]},
        "status": {"status": "läuft"},
        "links": {"links": [{"case": "4700", "reason": "Angebot"}]},
    }
    texts = {"inventory": "Gesamt: 3 Dateien einzeln", "further": "Notiz der Menschen.\n"}
    text = _page(shape, parts=parts, texts=texts)
    trunk = text.split("---\n\n", 1)[1]
    assert trunk.startswith(
        "# 4711 — Musterhalle\n\n[[INDEX|Projektübersicht (INDEX)]]\n\n"
        "> [!info] Status: **Projekt**\n\n## A. Eckdaten\n"
    )
    assert _title(text) == [
        "A. Eckdaten",
        "B. Worum es geht",
        "C. Beteiligte",
        "D. Datei- & Ordner-Inventar",
        "E. Status / Offene Punkte",
        "F. Verknüpfungen",
        "Weiteres",
    ]
    assert _section(text, "Weiteres") == "Notiz der Menschen."
    assert text.endswith("## Weiteres\n\nNotiz der Menschen.\n")
    assert MARK not in text


def test_a4_ai_section_shows_the_rendering_of_the_fields(tmp_path):
    page = [
        _ai(
            "Lage",
            _s(
                "situation",
                [
                    {"name": "description", "type": "text"},
                    {"name": "points", "type": "texts", "caption": "Offene Punkte"},
                    {
                        "name": "company",
                        "type": "entries",
                        "subfields": [
                            {"name": "company", "type": "text", "caption": "Firma"},
                            {"name": "tel", "type": "text", "caption": "Tel"},
                        ],
                    },
                ],
            ),
            links=True,
        )
    ]
    shape = _shape(tmp_path, page=page, misc="")
    parts = {
        "situation": {
            "description": "Eine Halle am Hafen.",
            "points": ["Zufahrt", "Strom"],
            "company": [{"company": "Bau AG", "tel": "123"}],
        }
    }
    content = _section(_page(shape, parts=parts, refs=()), "Lage")
    assert content == (
        "Eine Halle am Hafen.\n\n"
        "- **Offene Punkte:**\n"
        "  - Zufahrt\n"
        "  - Strom\n"
        "- Firma: Bau AG · Tel: 123"
    )


def test_fields_a1_key_data(tmp_path):
    page = [
        _ai(
            "Eckdaten",
            _s(
                "key_figures",
                [
                    {"name": "vorhaben", "type": "text", "caption": "Vorhaben"},
                    {
                        "name": "appointments",
                        "type": "entries",
                        "caption": "Termine",
                        "subfields": [
                            {"name": "trigger", "type": "text"},
                            {"name": "date", "type": "date"},
                            {"name": "period", "type": "period"},
                        ],
                    },
                ],
            ),
            links=True,
        )
    ]
    shape = _shape(tmp_path, page=page, misc="")
    parts = {
        "key_figures": {
            "vorhaben": "Halle Nord",
            "appointments": [
                {"trigger": "Anfrage", "date": "2025-06-27"},
                {"trigger": "Ausführung", "period": {"from": "2025-09-30", "until": "2027-07-20"}},
            ],
        }
    }
    content = _section(_page(shape, parts=parts, refs=()), "Eckdaten")
    assert content == (
        "- **Vorhaben:** Halle Nord\n"
        "- **Termine:**\n"
        "  - Anfrage · 27.06.2025\n"
        "  - Ausführung · 30.09.2025 – 20.07.2027"
    )


def test_fields_a3_rendering_forms(tmp_path):
    fields = [
        {"name": "paragraph", "type": "text"},
        {"name": "list", "type": "texts"},
        {"name": "list_b", "type": "texts", "caption": "Liste"},
        {"name": "values", "type": "values", "value_list": "farben", "caption": "Farben"},
        {"name": "value", "type": "value", "value_list": "farben", "caption": "Farbe"},
        {"name": "month", "type": "date", "caption": "Monat"},
        {"name": "year", "type": "date", "caption": "Jahr"},
        {"name": "starting_at", "type": "period", "caption": "Ab"},
        {"name": "until", "type": "period", "caption": "Bis"},
        {"name": "case", "type": "case", "caption": "Vorgang"},
        {
            "name": "company",
            "type": "entries",
            "subfields": [
                {"name": "company", "type": "text"},
                {"name": "tel", "type": "text", "caption": "Tel"},
            ],
        },
    ]
    page = [_ai("Formen", _s("forms", fields), links=True)]
    shape = _shape(tmp_path, page=page, misc="", value_lists={"farben": ["rot", "blau"]})
    parts = {
        "forms": {
            "paragraph": "Ein Absatz.",
            "list": ["eins", "zwei"],
            "list_b": ["drei"],
            "values": ["rot", "blau"],
            "value": "rot",
            "month": "2025-07",
            "year": "2025",
            "starting_at": {"from": "2025-01-02", "until": None},
            "until": {"from": "", "until": "2027"},
            "case": "4700",
            "company": [{"company": "Firma", "tel": "123"}],
        }
    }
    content = _section(_page(shape, parts=parts, refs=()), "Formen")
    assert content == (
        "Ein Absatz.\n\n"
        "- eins\n"
        "- zwei\n"
        "- **Liste:**\n"
        "  - drei\n"
        "- **Farben:** rot, blau\n"
        "- **Farbe:** rot\n"
        "- **Monat:** 07.2025\n"
        "- **Jahr:** 2025\n"
        "- **Ab:** ab 02.01.2025\n"
        "- **Bis:** bis 2027\n"
        "- **Vorgang:** 4700\n"
        "- Firma · Tel: 123"
    )


def test_fields_a2_empty_fields_do_not_appear(tmp_path):
    fields = [
        {"name": "a", "type": "text", "caption": "A"},
        {"name": "b", "type": "texts", "caption": "B"},
        {"name": "c", "type": "period", "caption": "C"},
        {
            "name": "d",
            "type": "entries",
            "caption": "D",
            "subfields": [{"name": "x", "type": "text"}, {"name": "y", "type": "text"}],
        },
        {"name": "e", "type": "text", "caption": "E"},
    ]
    page = [_ai("Leer", _s("empty", fields), links=True)]
    shape = _shape(tmp_path, page=page, misc="")
    parts = {
        "empty": {
            "a": "",
            "b": ["", " "],
            "c": {"from": None, "until": ""},
            "d": [{}, {"x": "", "y": None}, {"x": "eins"}],
            "e": "da",
        }
    }
    content = _section(_page(shape, parts=parts, refs=()), "Leer")
    assert content == "- **D:**\n  - eins\n- **E:** da"


def test_a5_missing_ai_part_not_yet_captured(tmp_path):
    shape = _shape(tmp_path)
    text = _page(shape, parts={"about_what": {"description": "Neubau."}})
    assert _section(text, "A. Eckdaten") == "*noch nicht erfasst*"
    assert _section(text, "B. Worum es geht") == "Neubau."


def test_invalid_snippet_counts_as_missing_foreign_fields_do_not(tmp_path):
    shape = _shape(tmp_path)
    parts = {
        "key_figures": {"label": "Halle", "appointments": "kein Text-Array"},
        "about_what": {"description": "Neubau.", "foreign": "never"},
    }
    text = _page(shape, parts=parts)
    assert _section(text, "A. Eckdaten") == "*noch nicht erfasst*"
    assert _section(text, "B. Worum es geht") == "Neubau."
    assert "never" not in text


def test_a22_empty_snippet_is_not_a_missing_one(tmp_path):
    shape = _small(tmp_path)
    text = _page(shape, parts={"short_image": {"text": "Kurz."}, "refs": {}})
    assert MARK not in text
    assert _section(text, "Kurzbild") == "Kurz."
    assert _section(text, "Verweise").startswith("*noch nicht erfasst*")


def test_a19_section_from_two_snippets(tmp_path):
    page = [
        _ai(
            "Lage",
            _s("situation", [{"name": "text", "type": "text"}]),
            _s("site", [{"name": "zufahrt", "type": "text", "caption": "Zufahrt"}]),
            links=True,
        )
    ]
    shape = _shape(tmp_path, page=page, misc="")
    parts = {"situation": {"text": "Am Hafen."}, "site": {"zufahrt": "Nordtor"}}
    text = _page(shape, parts=parts, refs=())
    assert _title(text) == ["Lage"]
    assert _section(text, "Lage") == "Am Hafen.\n\n- **Zufahrt:** Nordtor"
    only_second = _page(shape, parts={"site": {"zufahrt": "Nordtor"}}, refs=())
    assert _section(only_second, "Lage") == "- **Zufahrt:** Nordtor"


def test_a23_miscellaneous_on_the_page(tmp_path):
    shape = _small(tmp_path, misc="misc", misc_caption="Sonstiges")
    parts = {"short_image": {"text": "Kurz.", "misc": ["Zufahrt nur über Nordtor."]}}
    text = _page(shape, parts=parts)
    assert _section(text, "Kurzbild") == (
        "Kurz.\n\n- **Sonstiges:**\n  - Zufahrt nur über Nordtor."
    )


def test_a24_facts_section_is_rendered(tmp_path):
    appointments = {
        "name": "appointments",
        "type": "entries",
        "subfields": [{"name": "what", "type": "text"}, {"name": "date", "type": "date"}],
    }
    page = [
        _ai("Kurzbild", _s("short_image", [TEXT]), links=True),
        _ai("Termine", _s("appointments", [appointments]), source="facts"),
    ]
    shape = _shape(tmp_path, page=page, misc="")
    with_ = _page(
        shape, parts={"appointments": {"appointments": [{"what": "Baubeginn", "date": "2026-03"}]}}
    )
    assert MARK not in with_
    assert _section(with_, "Termine") == "- Baubeginn · 03.2026"
    assert _section(with_, "Kurzbild").startswith("*noch nicht erfasst*")
    only_ai = _page(shape, parts={"short_image": {"text": "Kurz."}})
    assert _section(only_ai, "Termine") == "*noch nicht erfasst*"
    assert MARK in _page(shape, parts={"appointments": {}, "short_image": {}})


def test_a7_script_section_without_file_is_dropped(tmp_path):
    shape = _shape(tmp_path)
    parts = {"about_what": {"description": "Neubau."}}
    without = _page(shape, parts=parts)
    assert "D. Datei- & Ordner-Inventar" not in _title(without)
    assert "Weiteres" not in _title(without)
    with_ = _page(shape, parts=parts, texts={"inventory": "Gesamt: 3\n", "further": "  \n"})
    title = _title(with_)
    assert title.index("C. Beteiligte") + 1 == title.index("D. Datei- & Ordner-Inventar")
    assert title.index("D. Datei- & Ordner-Inventar") + 1 == title.index(
        "E. Status / Offene Punkte"
    )
    assert _section(with_, "D. Datei- & Ordner-Inventar") == "Gesamt: 3"
    assert "Weiteres" not in title


def test_a17_editing_only_with_content_and_on_the_page(tmp_path):
    shape = _shape(tmp_path)
    parts = {"about_what": {"description": "Neubau."}}
    assert "Bearbeitung durch den Scan-Rechner" not in _title(
        _page(shape, parts=parts, texts={"edit": ""})
    )
    line = (
        "Nicht möglich: Akte am 05.12. zweimal nicht aufbereitet — die KI hat zu lange gebraucht."
    )
    text = _page(shape, parts=parts, texts={"edit": line + "\n"})
    assert _title(text)[0] == "Bearbeitung durch den Scan-Rechner"
    assert _section(text, "Bearbeitung durch den Scan-Rechner") == line


# --- References ---------------------------------------------------------------------------------


def test_a8_references_under_the_one_section(tmp_path):
    shape = _shape(tmp_path)
    state = _state(refs=["4700 Halle Vorgänger"])
    parts = {"links": {"links": [{"case": "4700", "reason": "Vorgänger"}]}}
    text = _page(shape, state=state, parts=parts, refs=("_Notes", "_Document_Index"))
    assert _section(text, "F. Verknüpfungen") == (
        "- 4700 · Vorgänger\n\n- [[_Notes]]\n- [[_Document_Index]]\n- [[4700 Halle Vorgänger]]"
    )
    assert text.count("[[_Notes]]") == 1


def test_document_index_a13_reference_exactly_once_and_equal(tmp_path):
    shape = _shape(tmp_path)
    parts = {"about_what": {"description": "Neubau."}}
    first = _page(shape, parts=parts)
    assert first.count("[[_Document_Index]]") == 1
    assert _page(shape, parts=parts) == first
    without = _page(shape, parts=parts, refs=("_Notes",))
    assert "[[_Document_Index]]" not in without


def test_a9_references_of_the_script_in_the_ai_part_only_once(tmp_path):
    shape = _small(tmp_path)
    only_refs = {"short_image": {"text": "Kurz."}, "refs": {"text": "[[_Notes]]"}}
    text = _page(shape, parts=only_refs)
    assert text.count("[[_Notes]]") == 1
    assert _section(text, "Verweise") == (
        "*noch nicht erfasst*\n\n- [[_Notes]]\n- [[_Document_Index]]\n- [[_Parties]]"
    )
    with_text = {"refs": {"text": "Siehe auch den Vorgänger."}}
    assert _section(_page(shape, parts=with_text), "Verweise").startswith(
        "Siehe auch den Vorgänger.\n\n- [[_Notes]]"
    )


def test_a9_references_in_a_list_of_the_ai(tmp_path):
    page = [
        _ai(
            "Verweise",
            _s("refs", [{"name": "list", "type": "texts"}]),
            links=True,
        )
    ]
    shape = _shape(tmp_path, page=page, misc="")
    parts = {"refs": {"list": ["[[_Notes]]", "[[_Document_Index|Index]]", "Vorgänger 4700"]}}
    text = _page(shape, parts=parts)
    assert text.count("_Notes") == 1 and text.count("_Document_Index") == 1
    assert _section(text, "Verweise").startswith("- Vorgänger 4700\n\n- [[_Notes]]")


def test_a10_references_and_hint_without_ai_part(tmp_path):
    page = [
        _ai("Kurzbild", _s("short_image", [TEXT])),
        {"title": "Hinweis", "source": "fixed", "text": "Fragen an die Projektleitung."},
        {"title": "Verweise", "source": "fixed", "text": "Siehe auch:", "links": True},
        _ai("Status", _s("status", [TEXT])),
    ]
    shape = _shape(tmp_path, page=page, misc="")
    text = _page(shape, parts={"short_image": {"text": "Kurz."}}, refs=("_Notes",))
    assert _section(text, "Hinweis") == "Fragen an die Projektleitung."
    assert _section(text, "Verweise") == "Siehe auch:\n\n- [[_Notes]]"
    assert _section(text, "Status") == "*noch nicht erfasst*"


def test_document_index_a39_inventory_under_storage_before_references(tmp_path):
    shape = _small(tmp_path)
    texts = {"inventory": "Gesamt: 7 Dateien einzeln\n"}
    text = _page(shape, parts={"short_image": {"text": "Kurz."}}, texts=texts)
    assert _title(text) == ["Kurzbild", "Ablage", "Verweise"]
    assert text.count("## Ablage") == 1


# --- Boxes --------------------------------------------------------------------------------------


def test_a11_remarks_as_boxes_after_the_status(tmp_path):
    shape = _shape(tmp_path)
    remark = (
        "> [!info] Angebotssuche\n> hervorgegangen aus Angebot **29_7158** (Halle) — Notizen dort"
    )
    text = _page(shape, state=_state(remarks=[remark]), parts={"about_what": {"description": "N."}})
    assert ("> [!info] Status: **Projekt**\n\n" + remark + "\n\n## A. Eckdaten\n") in text


def test_filed_under_directly_below_the_status(tmp_path):
    shape = _shape(tmp_path)
    text = _page(shape, filed_under="2024 › Meyer, Anna")
    assert "> [!info] Status: **Projekt**\n>\n> Abgelegt unter: 2024 › Meyer, Anna\n\n" in text
    assert "Abgelegt unter" not in _page(shape)


@pytest.mark.parametrize(
    "folder",
    [
        "<b>*x*</b> [[y]]",
        "**x** `y` %%z%% ==a== ~~b~~ $c$ #d",
        "_x_ __y__ 10023_MEY",
        "&#42; &amp; Meyer & Co",
        "a\\*b* | [c](d)",
    ],
)
def test_filed_under_shows_the_folder_name_literally(tmp_path, folder):
    text = _page(_shape(tmp_path), filed_under=folder)
    page = web_pages.markdown_html(text.split("---\n", 2)[2])
    line = next(z for z in page.splitlines() if "Abgelegt unter" in z)
    shown = line.removeprefix("<p>").removesuffix("</p>")
    assert "<" not in shown
    assert html.unescape(shown) == f"Abgelegt unter: {folder}"
    # Obsidian reads the Markdown itself: nothing in it may start markup
    (raw,) = [z for z in text.splitlines() if "Abgelegt unter" in z]
    assert not re.search(r"[<*`$\[\]\\|]|%%|==|~~|\b__|\s_|_\s", raw)


def test_filed_under_leaves_ordinary_names_readable(tmp_path):
    text = _page(_shape(tmp_path), filed_under="10023_MEY › Meyer & Co")
    assert "> Abgelegt unter: 10023_MEY › Meyer & Co\n" in text


def test_a26_boxes_from_the_state(tmp_path):
    shape = _shape(tmp_path)
    state = _state(
        remarks=["> [!info] Vermerk"],
        facts_missing=["Rechnung", "Termin"],
        facts_from_notes=["Auftraggeber\nlaut Notiz"],
        facts_not_adopt=["Beteiligter X", "Termin Y", "Betrag Z"],
    )
    text = _page(shape, state=state, parts={"about_what": {"description": "N."}})
    trunk = text.split("> [!info] Status: **Projekt**\n\n", 1)[1].split("\n## ", 1)[0]
    assert trunk == (
        "> [!info] Vermerk\n\n"
        "> [!warning] Fehlt\n> fehlt: Rechnung\n> fehlt: Termin\n\n"
        "> [!info] Aus den Notizen übernommen\n> - Auftraggeber laut Notiz\n\n"
        "> [!note]- Nicht übernommen (3)\n> - Beteiligter X\n> - Termin Y\n> - Betrag Z\n"
    )
    empty = _state(facts_missing=[], facts_from_notes=None, facts_not_adopt=[])
    without = _page(shape, state=empty, parts={"about_what": {"description": "N."}})
    assert "[!warning]" not in without and "[!note]" not in without


def test_key_facts_a11_a13_boxes(tmp_path):
    shape = _shape(tmp_path)
    state = _state(facts_missing=["Rechnung"], facts_not_adopt=["a", "b", "c"])
    text = _page(shape, state=state, parts={"about_what": {"description": "N."}})
    assert "> fehlt: Rechnung" in text
    assert "> [!note]- Nicht übernommen (3)" in text


def test_skeleton_without_boxes(tmp_path):
    shape = _shape(tmp_path)
    state = _state(remarks=["> [!info] Vermerk"], facts_missing=["Rechnung"])
    text = _page(shape, state=state)
    assert text.endswith("> [!info] Status: **Projekt**\n\n" + MARK + "\n")


def _place(rel_path, value, date="2026-03-04"):
    return findings.Place(checksum="c", rel_path=rel_path, date=date, value=value)


def _finding(*places, subject="Auftragssumme", what="Ein Satz."):
    kind = findings.CONTRADICTION if len(places) == 2 else findings.UNCLEAR
    return findings.Finding(
        id="a3f9c1",
        kind=kind,
        subject=subject,
        places=places,
        what=what,
        found_by="key_facts",
        found_on="2026-12-28",
    )


FILLED = {"about_what": {"description": "N."}}
SUMS = _finding(
    _place("Kaufmännisch/Auftrag.pdf", "18.200 €"),
    _place("Bestätigung.pdf", "18.900 €", "2026-03-09"),
)


def _finding_box(shape, *shown, further=0, parts=FILLED):
    """What stands between the status and the first section."""
    view = findings.View(shown=shown, further=further)
    text = _page(shape, parts=parts, findings=view)
    return text.split("> [!info] Status: **Projekt**\n\n", 1)[1].split("## ", 1)[0].rstrip("\n")


def test_open_findings_with_both_values_and_documents(tmp_path):
    unclear = _finding(
        _place("Plan.pdf", "12 Wochen", ""), subject="Lieferzeit", what="Ab wann, ist offen."
    )
    assert _finding_box(_shape(tmp_path), SUMS, unclear, further=9) == (
        "> [!warning] Offene Widersprüche (2)\n>\n"
        "> **Auftragssumme:** 18.200 € (Auftrag.pdf, 04.03.2026) – "
        "18.900 € (Bestätigung.pdf, 09.03.2026)\n>\n"
        "> **Lieferzeit:** 12 Wochen (Plan.pdf) – Ab wann, ist offen.\n>\n"
        "> 9 weitere Befunde sind festgehalten. Ihre KI zeigt sie auf Nachfrage."
    )


def test_open_finding_names_the_document_that_touches_it(tmp_path):
    touched = findings.Resolved(rel_path="Mail/a|b.msg", reason="Asks for it.", on="2026-12-28")
    unclear = _finding(_place("Plan.pdf", "12 Wochen", ""), what="Ab wann, ist offen.")
    items = [dataclasses.replace(item, touched=touched) for item in (SUMS, unclear)]
    box = _finding_box(_shape(tmp_path), *items).splitlines()
    assert box[2].endswith("18.900 € (Bestätigung.pdf, 09.03.2026) – siehe auch a&#124;b.msg")
    assert box[4].endswith("12 Wochen (Plan.pdf) – Ab wann, ist offen. – siehe auch a&#124;b.msg")


def test_findings_that_are_not_shown_are_only_counted(tmp_path):
    shape = _shape(tmp_path)
    one = "> [!info] 1 weiterer Befund ist festgehalten. Ihre KI zeigt ihn auf Nachfrage."
    assert _finding_box(shape, further=1) == one
    assert _finding_box(shape, further=2).startswith("> [!info] 2 weitere Befunde sind ")
    assert "weiter" not in _finding_box(shape, SUMS)
    assert _finding_box(shape) == ""


def test_unfilled_dossier_shows_no_findings(tmp_path):
    assert _finding_box(_shape(tmp_path), SUMS, further=3, parts={}) == MARK


def test_findings_cannot_break_the_page(tmp_path):
    value = "18 | [[Seite]]\n# <b>*x*</b>"
    places = (_place("a|b [[c]].pdf", value, "[[2026]]"), _place("d.pdf", "`19`"))
    box = _finding_box(_shape(tmp_path), _finding(*places, subject="**Summe**\n> [!info] x"))
    lines = box.splitlines()
    assert len(lines) == 3
    assert not re.search(r"[|\[<`#]", re.sub(r"&#\d+;", "", lines[2]))
    shown = html.unescape(web_pages.markdown_html(box))
    assert "<strong>**Summe** > [!info] x:</strong> 18 | [[Seite]] # <b>*x*</b> (a|b" in shown


@pytest.mark.parametrize("language", ["en", "en_gb", "es"])
def test_finding_box_in_the_other_languages(tmp_path, language):
    shape = _shape(tmp_path)
    wording.use(language)
    for further in (1, 7):
        touched = findings.Resolved(rel_path="Mail/x.msg", reason="Asks.", on="2026-12-28")
        item = dataclasses.replace(SUMS, touched=touched)
        view = findings.View(shown=(item,), further=further)
        text = _page(shape, parts=FILLED, findings=view)
        assert wording.text("case_page.box.findings_see_also", document="x.msg") in text
        title = wording.text("case_page.box.findings", count=1)
        assert f"> [!warning] {title}\n>\n> **Auftragssumme:** 18.200 €" in text
        assert re.search(rf"^> .*\b{further}\b", text.split("**Auftragssumme:**")[1], re.M)


# --- Limits -------------------------------------------------------------------------------------


def test_faulty_page_shape_builds_no_page(tmp_path):
    shape = _shape(tmp_path)
    broken = page_shape.PageShape(
        sections=shape.sections,
        header_fields=shape.header_fields,
        value_lists=shape.value_lists,
        error=("dossier.page: kaputt",),
    )
    with pytest.raises(ValueError, match="kaputt"):
        _page(broken)


def test_inputs_stay_unchanged(tmp_path):
    shape = _shape(tmp_path)
    state = _state(remarks=["> [!info] V"], refs=["X"])
    parts = {"about_what": {"description": "N.", "foreign": 1}}
    copy_state, copy_parts = repr(state), repr(parts)
    _page(shape, state=state, parts=parts)
    assert repr(state) == copy_state and repr(parts) == copy_parts


def test_index_ref_from_wording_en(tmp_path):
    """The reference to INDEX comes from the language file; the web page looks for the same key."""
    shape = _shape(tmp_path)  # `settings.start` sets the language of the config
    wording.use("en")
    text = _page(shape)
    assert wording.text("web.index_ref") in text
    assert "Projektübersicht" not in text


# --- Display texts of the page from the catalog (remainder search R1) ------------------------


def test_skeleton_and_status_en(tmp_path):
    """Empty page under en: status and placeholder from the language file, no German."""
    shape = _shape(tmp_path)
    wording.use("en")
    text = _page(shape)
    assert text.endswith(
        "> [!info] Status: **Projekt**\n\n"
        "%% Not prepared yet — the AI has not filled this dossier. %%\n"
    )
    assert case_page.skeleton() in text


def test_boxes_and_excluded_en(tmp_path):
    shape = _shape(tmp_path)
    state = _state(
        excluded="2026-12-07",
        facts_missing=["Invoice"],
        facts_from_notes=["Client"],
        facts_not_adopt=["a", "b"],
    )
    wording.use("en")
    text = _page(shape, state=state, parts={"about_what": {"description": "N."}})
    date = case_page.date("2026-12-07")
    assert f"> [!warning] Case excluded ({date})\n> The folder is no longer read. " in text
    assert "This page, the parts and the notes are kept." in text
    assert "> [!warning] Missing\n> missing: Invoice" in text
    assert "> [!info] Taken from the notes\n> - Client" in text
    assert "> [!note]- Not taken over (2)\n> - a\n> - b" in text


def test_missing_part_and_period_en(tmp_path):
    fields = [
        {"name": "starting_at", "type": "period", "caption": "From"},
        {"name": "until", "type": "period", "caption": "Until"},
    ]
    page = [_ai("Forms", _s("forms", fields), links=True), _ai("Other", _s("other", fields))]
    shape = _shape(tmp_path, page=page, misc="")
    parts = {
        "forms": {
            "starting_at": {"from": "2025-01-02", "until": None},
            "until": {"from": "", "until": "2027"},
        }
    }
    wording.use("en")
    text = _page(shape, parts=parts, refs=())
    start, end = case_page.date("2025-01-02"), case_page.date("2027")
    assert _section(text, "Forms") == f"- **From:** from {start}\n- **Until:** until {end}"
    assert _section(text, "Other") == "*not captured yet*"
