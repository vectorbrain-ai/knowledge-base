"""Tests for `render.web_pages`: start page, lists, activity, General, web page of the dossier.

Page "KI-Kontingent": core part here
with fixed values, the connector's display as text. Not here: part "Nachtlauf" of the
start page.
"""

import dataclasses
import json
import re
import unicodedata
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from vbkb import domain
from vbkb.render import reconcile_report, web_pages, wording
from vbkb.storage import web_folder

TYPE = domain.AttemptType
NOW = datetime(2026, 12, 9, 12, 0)
NAMES = web_pages.Names(
    start_page="index.html",
    activity="Activity.html",
    case_page="_Project.html",
    state=web_folder.STATE,
)


def _tile(kind="Projekt", page="", line="2 Vorgänge · durchsuchbar", icon="", rank=0):
    return web_pages.Tile(kind, page or f"{kind}.html", line, icon, rank)


def _start(**values):
    default = {"names": NAMES, "title": "Wissensdatenbank", "tiles": [_tile()], "days": 30}
    return web_pages.start_page(**{**default, **values})


def _list(**values):
    return web_pages.list_page(names=NAMES, **values)


def _activity(**values):
    return web_pages.activity_page(names=NAMES, **values)


# --- Start page -----------------------------------------------------------------------------


def test_heartbeat_variable_as_in_the_storage():
    assert web_pages.STATE_VARIABLE == web_folder.STATE_VARIABLE


def test_start_page_links_to_the_names_passed_in():
    names = web_pages.Names("start.html", "tun.html", "p.html", "lz.js")
    page = _start(names=names)
    assert 'src="lz.js"' in page
    assert 'href="tun.html"' in page
    assert 'class="back" href="start.html"' in web_pages.list_page(names=names, kind="P", lines=[])


def test_start_page_links_activity_and_sources_in_same_tab_without_address():
    """Activity and sources linked, no tab switch, no address on the network."""
    page = _start(tiles=[_tile("Projekt", "Projekte.html"), _tile("Angebot", rank=1)])
    assert 'href="Activity.html"' in page
    assert 'href="Projekte.html"' in page
    assert 'href="Angebot.html"' in page
    assert ' target="' not in page
    assert "http://" not in page
    assert "https://" not in page


def test_start_page_names_the_overview_period():
    """ "letzte 7 Tage" on the start page and on the activity page."""
    assert "letzte 7 Tage" in _start(days=7)
    assert "7 Tage" in _activity(events=[], days=7)
    assert "30 Tage" not in _activity(events=[], days=7)


def test_start_page_loads_state_before_the_cards_exactly_once():
    """Room under the heading, heartbeat (UTF-8), then the script, all before the cards."""
    page = _start()
    assert page.count('src="_state.js" charset="utf-8"') == 1
    assert "_reconcile.js" not in page
    h1 = page.index("<h1>")
    slot = page.index('id="state"')
    load = page.index('src="_state.js"')
    script = page.index("<script>")
    manifests = page.index('class="cards"')
    assert h1 < slot < load < script < manifests
    assert page.count("<script") == 2


def test_start_page_fixed_texts_come_from_wording():
    """The texts of the heartbeat come from `wording`, with room for the time."""
    page = _start()
    assert "Letzter Stand {time}" in page
    assert "Der Scan-Rechner meldet sich seit {time} nicht mehr." in page
    assert wording.text("state.missing") in page
    assert "Störungen" in page
    assert "Keine Vorkommnisse" in page
    assert "⚠ " in page
    assert "✓ " in page


def test_start_page_red_only_for_two_heartbeat_cases():
    """Red are "meldet sich nicht mehr" and "kein Lebenszeichen"; alarm limit from the state."""
    page = _start()
    assert page.count("'st-red'") == 2
    assert "state.alarm_min" in page
    assert "prefers-color-scheme:dark" in page  # light and dark


def test_start_page_never_sets_texts_as_html():
    """The texts of the scan computer go into the document only as text, never as HTML."""
    page = _start()
    assert "innerHTML" not in page
    assert "insertAdjacentHTML" not in page
    assert "document.write" not in page
    assert "textContent" in page


def test_start_page_stores_nothing_in_the_browser():
    page = _start()
    for word in ("localStorage", "sessionStorage", "cookie", "indexedDB"):
        assert word not in page


def test_start_page_without_initial_scan_and_circuit_breaker():
    """No progress bar, neither "Erstscan" nor "Notbremse", but the note."""
    page = _start(locked=2)
    assert "Erstscan" not in page
    assert "Notbremse" not in page
    assert "<progress" not in page
    assert "2 gesperrte Ordner" in page


def test_start_page_blocked_folders_only_as_number():
    """No note, "1 gesperrter Ordner", "2 gesperrte Ordner"."""
    assert "locked" not in _start(locked=0)
    assert "1 gesperrter Ordner" in _start(locked=1)
    assert "2 gesperrte Ordner" in _start(locked=2)


def test_start_page_tiles_by_rank_with_symbol_and_line():
    """One tile per source by rank; empty symbol = folder symbol; the link to
    the activity comes before the tiles."""
    page = _start(
        title="Mein Haus",
        tiles=[
            _tile("Vertrieb", "Anfragen.html", web_pages.case_text(3), rank=3),
            _tile("Technik", "Technik-Liste.html", web_pages.case_text(2), "🔧", rank=1),
            _tile("Service", "Service.html", web_pages.case_text(1), rank=2),
        ],
    )
    assert page.index("Technik") < page.index("Service") < page.index("Vertrieb")
    assert "🔧" in page
    assert web_pages.ICON_DEFAULT in page
    assert "2 Vorgänge · durchsuchbar" in page
    assert "1 Vorgang · durchsuchbar" in page
    assert "3 Vorgänge · durchsuchbar" in page
    assert page.index("Activity.html") < page.index("Technik-Liste.html")
    assert "<h1>Mein Haus</h1>" in page


def test_start_page_escapes_the_title():
    assert "<script>x" not in _start(title="<script>x</script>")


def test_page_name_of_the_source():
    assert web_pages.page_name("Technik", "Tech", "Eigen.html") == "Eigen.html"
    assert web_pages.page_name("Vertrieb", "Anfragen") == "Anfragen.html"
    assert web_pages.page_name("Projekt") == "Projekt.html"


def test_tile_for_folder_without_case():
    """ "0 von 5 Ordnern gelesen"."""
    assert web_pages.was_read_text(0, 5) == "0 von 5 Ordnern gelesen"
    tile = _tile("Allgemein", "Allgemein.html", web_pages.was_read_text(4, 5))
    assert "4 von 5 Ordnern gelesen" in _start(tiles=[tile])


# --- Lists ----------------------------------------------------------------------------------


def _lines(*values):
    return [
        web_pages.Line(
            num=num,
            name=name,
            ref=web_pages.dossier_ref(NAMES, "Projekte", f"{num} {name}"),
            values=dict(remainder),
            count_documents=7,
            incorporated_until="17.06.2026",
        )
        for num, name, *remainder in values
    ]


def test_list_row_links_to_the_dossier():
    """Number, name and a link relative to the web folder."""
    page = _list(kind="Projekt", lines=_lines(("6436", "Torfeldaue")))
    assert "6436" in page
    assert 'href="../Projekte/6436 Torfeldaue/_Project.html"' in page


def test_list_searchable_with_back_and_filter():
    """Search field, name as a link in a new tab, back button, filter by state."""
    columns = [web_pages.Column("condition", "Zustand", filter=True)]
    page = _list(
        kind="Projekt",
        lines=_lines(("1", "A", ("condition", "läuft")), ("2", "B", ("condition", "rests"))),
        columns=columns,
    )
    assert 'placeholder="Nr oder Name suchen …"' in page
    assert "<th>Zustand</th>" in page
    assert 'class="f-st" value="läuft"' in page
    assert 'target="_blank"' in page
    assert 'class="back" href="index.html"' in page
    assert "Angebot" not in page


def test_one_checkbox_per_filter_value():
    """Runs, runs, rests → exactly two checkboxes."""
    columns = [web_pages.Column("condition", "Zustand", filter=True)]
    lines = _lines(
        ("1", "A", ("condition", "läuft")),
        ("2", "B", ("condition", "läuft")),
        ("3", "C", ("condition", "rests")),
    )
    page = _list(kind="Projekt", lines=lines, columns=columns)
    assert page.count('type="checkbox"') == 2
    assert 'value="läuft"' in page
    assert 'value="rests"' in page


def test_columns_and_search_text_from_config():
    """Columns, values and the search text come from the config."""
    columns = [
        web_pages.Column("customer", "Auftraggeber"),
        web_pages.Column("phase", "Phase", filter=True),
    ]
    lines = _lines(("1", "A", ("customer", "Beispiel GmbH"), ("phase", "Planung")))
    page = _list(kind="Projekt", lines=lines, columns=columns)
    assert "<th>Auftraggeber</th>" in page
    assert "<th>Phase</th>" in page
    assert "Beispiel GmbH" in page
    assert "Nr, Name oder Auftraggeber suchen" in page
    assert 'data-search="1 a beispiel gmbh"' in page


def test_list_shows_only_given_cases_titled_by_type():
    page = _list(kind="Service", lines=_lines(("9", "X")))
    assert "<title>Service</title>" in page
    assert "<h1>Service</h1>" in page
    assert "#Dok" in page
    assert "Eingearbeitet bis" in page


def test_filed_under_only_when_a_case_has_a_folder_above():
    first, second = _lines(("1", "Scheidung"), ("2", "Halle"))
    nfd = unicodedata.normalize("NFD", "2024 › Müller, Anna")
    columns = [web_pages.Column("customer", "Auftraggeber")]
    lines = [dataclasses.replace(first, filed_under=nfd), second]
    page = _list(kind="Projekt", lines=lines, columns=columns)
    assert "<th>Name</th><th>Abgelegt unter</th><th>Auftraggeber</th>" in page
    assert f"<td>{nfd}</td>" in page
    assert 'data-search="1 scheidung 2024 › müller, anna "' in page
    assert "Nr, Name, Abgelegt unter oder Auftraggeber suchen" in page
    assert [z.count("<td") for z in page.split("<tr")[2:]] == [6, 6]
    assert "Abgelegt unter" not in _list(kind="Projekt", lines=[first, second], columns=columns)


def test_filed_under_is_shown_literally_in_the_list():
    (line,) = _lines(("1", "A"))
    line = dataclasses.replace(line, filed_under="<b>*x*</b> [[y]]")
    page = _list(kind="Projekt", lines=[line])
    assert "<td>&lt;b&gt;*x*&lt;/b&gt; [[y]]</td>" in page


def test_list_escapes_names():
    lines = [web_pages.Line("1", "<b>&\"x'", "../P/1/_Project.html")]
    page = _list(kind="P", lines=lines)
    assert "<b>&" not in page
    assert "&lt;b&gt;&amp;" in page


# --- Activity -------------------------------------------------------------------------------


def _attempt(number, kind, dossier, end, result=domain.Result.OK, name="Ordner"):
    return domain.Attempt(
        id=number,
        type=kind,
        dossier_id=dossier,
        run="l",
        beginning=end,
        unit=domain.AttemptCase(folder_name=f"{dossier} {name}", state="s"),
        end=end,
        result=result,
    )


def _ledger():
    day = NOW.replace(hour=8, minute=0)
    return [
        _attempt(1, TYPE.CASE, "a1", day - timedelta(days=2)),
        _attempt(2, TYPE.CASE, "a1", day),  # supplemented
        _attempt(3, TYPE.CASE, "a2", day + timedelta(hours=1)),  # new
        _attempt(4, TYPE.DEPTH_CASE, "a1", day + timedelta(hours=2)),
        _attempt(5, TYPE.CASE, "a3", day, result=domain.Result.ERROR),
        _attempt(6, TYPE.CASE, "a4", day - timedelta(days=40)),  # too old
        _attempt(7, TYPE.READ, "a1", day),  # no case
    ]


def test_figures_count_types_from_the_events():
    """b: new and supplemented cases and deep scans, from the ledger."""
    events = web_pages.activity(_ledger(), now=NOW, days=30)
    types = [e.type for e in events]
    assert types.count(web_pages.ActivityType.NEW) == 2
    assert types.count(web_pages.ActivityType.SUPPLEMENT) == 1
    assert types.count(web_pages.ActivityType.DEEP_SCAN) == 1
    page = _activity(events=events, days=30)
    assert '<div class="z">2</div><div class="l">neue Vorgänge</div>' in page
    assert '<div class="z">1</div><div class="l">ergänzte Vorgänge</div>' in page
    assert '<div class="z">1</div><div class="l">Tiefenscans</div>' in page


def test_only_the_last_days():
    """b: only events of the last `times.overview_days` days."""
    assert len(web_pages.activity(_ledger(), now=NOW, days=1)) == 3
    assert len(web_pages.activity(_ledger(), now=NOW, days=3)) == 4
    assert len(web_pages.activity(_ledger(), now=NOW, days=60)) == 5


def test_grouped_by_day_newest_day_and_newest_event_first():
    """b: days descending, within them newest first."""
    events = web_pages.activity(_ledger(), now=NOW, days=30)
    page = _activity(events=events, days=30)
    assert page.index("09.12.2026") < page.index("07.12.2026")
    depth = page.index('10:00</span><span class="badge b-deep_scan_executed">')
    new = page.index('09:00</span><span class="badge b-case_new">')
    assert depth < new < page.index('08:00</span><span class="badge b-case_supplement">')


def test_activity_without_work_and_with_link():
    assert "keine Arbeit" in _activity(events=[], days=5)
    events = web_pages.activity(_ledger()[:1], now=NOW, days=30)
    page = _activity(events=events, days=30, refs={"a1": "../P/a1/_Project.html"})
    assert 'href="../P/a1/_Project.html"' in page


# --- General --------------------------------------------------------------------------------


def test_general_lists_failed_reads_with_reason_and_note():
    """Block "Nicht lesbar (n)" only for the first free folder, apostrophe escaped."""
    units = [
        web_pages.FreeFolder(
            "Vorlagen",
            3,
            "enabled",
            "ausstehend (1)",
            not_readable=[("a/b.pdf", "ließ sich nicht lesen")],
        ),
        web_pages.FreeFolder("Muster", 2, "enabled", "finished"),
    ]
    page = web_pages.general_page(names=NAMES, units=units)
    assert page.count("Nicht lesbar (1)") == 1
    assert "a/b.pdf — ließ sich nicht lesen" in page
    assert "Sagen Sie Ihrer KI ‚versuch&#x27;s nochmal bei Projekt Vorlagen‘" in page
    assert page.count("nochmal") == 1
    for header in ("Name", "Dokumente", "Volltext", "Stand"):
        assert f"<th>{header}</th>" in page
    assert "ausstehend (1)" in page


# --- Web page of the dossier ----------------------------------------------------------------


def _file(rel_path, checksum="s", extension=None):
    name = rel_path.rpartition("/")[2]
    return domain.ManifestEntry(
        rel_path=rel_path,
        name=name,
        extension=extension if extension is not None else name.rpartition(".")[2],
        date=datetime(2026, 6, 1),
        size=1,
        checksum=checksum,
        kind="x",
    )


def _dossier(**values):
    default = {
        "names": NAMES,
        "kind": "Projekt",
        "num": "4711",
        "name": "Musterprojekt",
        "folder_path": "C:/p",
        "files": [],
        "case_page": "# Titel\n\nText\n",
    }
    return web_pages.dossier_page(**{**default, **values})


def test_file_list_deduplicated_without_attachments_sorted():
    """Duplicate once with the shorter path, attachment not its own row, alphabetical."""
    files = [
        _file("zz/Bericht.pdf", "p1"),
        _file("Bericht.pdf", "p1"),
        _file("Mail.msg › Anhang.pdf", "p2"),
        _file("Anlage.xlsx", "p3"),
    ]
    page = _dossier(files=files)
    assert page.count(">Bericht.pdf</a>") == 1
    assert "zz/Bericht.pdf" not in page
    assert "Anhang.pdf" not in page
    assert page.index("Anlage.xlsx") < page.index("Bericht.pdf")


def test_file_without_checksum_stays_in_the_list():
    page = _dossier(files=[_file("a.txt", ""), _file("b.txt", "")])
    assert ">a.txt</a>" in page
    assert ">b.txt</a>" in page


def test_office_files_open_with_the_program_protocol():
    page = _dossier(files=[_file("a.xlsx", "1"), _file("b.docx", "2"), _file("c.pptx", "3")])
    assert "ms-excel:ofe|u|file:///C:/p/a.xlsx" in page
    assert "ms-word:ofe|u|file:///C:/p/b.docx" in page
    assert "ms-powerpoint:ofe|u|file:///C:/p/c.pptx" in page


def test_pdf_via_encoded_file_address():
    page = _dossier(files=[_file("a b/Plan Ü.pdf")])
    assert "file:///C:/p/a%20b/Plan%20%C3%9C.pdf" in page


def test_file_address_for_network_path_and_linux():
    assert web_pages.file_address("\\\\server\\frei\\a b") == "file://server/frei/a%20b"
    assert web_pages.file_address("/srv/x") == "file:///srv/x"


def test_case_page_without_header_block_wikilink_as_text_boxes_and_table():
    markdown = (
        '---\ntype: Projekt\nnum: "4711"\n---\n\n# 4711 — Muster\n\n'
        "[[INDEX|Projektübersicht (INDEX)]]\n\n> [!info] Status: **neu**\n\n"
        "Siehe [[Andere Akte|die andere]] und [[Dritte]].\n\n"
        "| Name | Wert |\n|---|---|\n| a | 1 |\n"
    )
    page = _dossier(case_page=markdown)
    assert "type: Projekt" not in page
    assert "[[" not in page
    assert "die andere" in page
    assert "Dritte" in page
    assert "Projektübersicht (INDEX)" not in page
    assert "<blockquote>\n<p><strong>info:</strong> Status: <strong>neu</strong></p>" in page
    assert "Status: <strong>neu</strong>" in page
    assert "<table><thead><tr><th>Name</th><th>Wert</th></tr></thead>" in page
    assert "<td>a</td><td>1</td>" in page


def test_without_converter_the_text_is_escaped_in_preformat():
    """If the converter is missing, the page is shown as text in a preformatted block."""
    page = _dossier(case_page="<b>fett</b>\n", converter=None)
    assert '<pre class="raw">' in page
    assert "&lt;b&gt;fett&lt;/b&gt;" in page


def test_markdown_escapes_everything():
    result = web_pages.markdown_html("<script>alert(1)</script> & `<i>`\n\n- <u>x</u>")
    assert "<script>" not in result
    assert "<u>" not in result
    assert "&lt;script&gt;" in result
    assert "<code>&lt;i&gt;</code>" in result


def test_markdown_shows_a_numeric_character_reference_as_its_character():
    assert web_pages.markdown_html("&#42;x&#42; `&#42;`") == (
        "<p>&#42;x&#42; <code>&amp;#42;</code></p>"
    )


def test_markdown_nested_list_and_headings():
    """Two spaces of indent stay flat as in the recording;
    before, a nested list was expected."""
    result = web_pages.markdown_html("## Titel\n\n- a\n  - b\n- c\n")
    assert "<h2>Titel</h2>" in result
    assert result.count("<ul>") == 1
    assert result.count("</ul>") == 1
    assert "<li>a</li>\n<li>b</li>\n<li>c</li>" in result


# --- Shape of the recording ------------------------------------------------------------------
#
# Model is the golden master output (lines 44–200 of the page
# from lines 19–167 of `_Project.md`); the examples here are neutral, the shape is the same.

_BOX_MD = (
    "> [!info] Status: **Projekt**\n"
    "\n"
    "> [!question] Unsicher\n"
    "> - Auftraggeber nicht eindeutig: viele Firmen & Personen.\n"
    "> - Auftragsdatum: [[Schreiben|ein Schreiben]] nennt ein anderes.\n"
    "\n"
    "> [!note]- Nicht übernommen (2)\n"
    "> - Muster GmbH (Lieferant)\n"
    "> - Auftrag 01.12.2017\n"
    "\n"
    "## A. Eckdaten\n"
)
_BOX_HTML = (
    "<blockquote>\n"
    "<p><strong>info:</strong> Status: <strong>Projekt</strong></p>\n"
    "<p><strong>question:</strong> Unsicher\n"
    "- Auftraggeber nicht eindeutig: viele Firmen &amp; Personen.\n"
    "- Auftragsdatum: ein Schreiben nennt ein anderes.</p>\n"
    "<p><strong>note:</strong>- Nicht übernommen (2)\n"
    "- Muster GmbH (Lieferant)\n"
    "- Auftrag 01.12.2017</p>\n"
    "</blockquote>\n"
    "<h2>A. Eckdaten</h2>"
)

_LIST_MD = (
    "- **Bezeichnung:** 4711 Musterprojekt\n"
    "- **Nummern:**\n"
    "  - Firma (Nr.) · 4711\n"
    "  - Firma (Schlussrechnung) · S 100\n"
    "- **Termine:**\n"
    "  - Auftrag · 05.09.2025\n"
    "  - 1. Abschlagsrechnung A 1 · 23.09.2025\n"
    "  - 2. Abschlagsrechnung A 2 · 22.12.2025\n"
    "  - Schlussrechnung S 100 · 21.01.2026\n"
)
_LIST_HTML = (
    "<ul>\n"
    "<li><strong>Bezeichnung:</strong> 4711 Musterprojekt</li>\n"
    "<li><strong>Nummern:</strong></li>\n"
    "<li>Firma (Nr.) · 4711</li>\n"
    "<li>Firma (Schlussrechnung) · S 100</li>\n"
    "<li><strong>Termine:</strong></li>\n"
    "<li>Auftrag · 05.09.2025</li>\n"
    "<li>\n<ol>\n<li>Abschlagsrechnung A 1 · 23.09.2025</li>\n</ol>\n</li>\n"
    '<li>\n<ol start="2">\n<li>Abschlagsrechnung A 2 · 22.12.2025</li>\n</ol>\n</li>\n'
    "<li>Schlussrechnung S 100 · 21.01.2026</li>\n"
    "</ul>"
)


def test_consecutive_boxes_in_a_quote_with_raw_lines():
    """Boxes directly after each other in one `<blockquote>`, one `<p>` per box with
    "<strong>type:</strong>" and the rest of the line as written, the lines below raw
    (dashes as text) and escaped — like golden master 46–157."""
    assert web_pages.markdown_html(_BOX_MD) == _BOX_HTML


def test_indented_items_flat_and_number_as_own_list():
    """Items with two spaces of indent in the same flat list; "- 1. …" becomes
    `<li><ol>…</ol></li>`, from 2 on with `start` — like golden master 159–191."""
    assert web_pages.markdown_html(_LIST_MD) == _LIST_HTML


def test_case_overview_in_the_shape_of_the_recording():
    """Boxes and lists appear like this in the case overview of the dossier web page too."""
    page = _dossier(case_page=_BOX_MD + "\n" + _LIST_MD)
    assert _BOX_HTML + "\n" + _LIST_HTML in page


def test_quote_without_box_stays_its_own_block():
    result = web_pages.markdown_html("> erst\n\n> zweit\n")
    assert result.count("<blockquote>") == 2
    assert "<blockquote>\n<p>erst</p>\n</blockquote>" in result


def test_four_spaces_of_indent_stay_nested():
    """Only two spaces of indent stay flat; from four a sublist appears (like the implementation
    of the recording)."""
    result = web_pages.markdown_html("- a\n    - b\n- c\n")
    assert result == "<ul>\n<li>a\n<ul>\n<li>b</li>\n</ul>\n</li>\n<li>c</li>\n</ul>"


# --- Lists across blank lines ---------------------------------------------------------------
#
# Model is golden master lines 210–228 of the page from `_Project.md` 168–179:
# a blank line between two items does not end the list; the item right before it and the one
# right after it appear as `<li>\n<p>…</p>\n</li>`.

_LOOSE_LIST_MD = (
    "- **Sonstiges:**\n"
    "  - Punkt eins.\n"
    "  - Punkt zwei.\n"
    "\n"
    "- **Art:** Beispiel\n"
    "- **Sonstiges:**\n"
    "  - Punkt drei.\n"
    "\n"
    "- **Ort:** Musterstadt\n"
    "- **PLZ:** 12345\n"
    "\n"
    "## B. Worum es geht\n"
    "\n"
    "Text.\n"
)
_LOOSE_LIST_HTML = (
    "<ul>\n"
    "<li><strong>Sonstiges:</strong></li>\n"
    "<li>Punkt eins.</li>\n"
    "<li>\n<p>Punkt zwei.</p>\n</li>\n"
    "<li>\n<p><strong>Art:</strong> Beispiel</p>\n</li>\n"
    "<li><strong>Sonstiges:</strong></li>\n"
    "<li>\n<p>Punkt drei.</p>\n</li>\n"
    "<li>\n<p><strong>Ort:</strong> Musterstadt</p>\n</li>\n"
    "<li><strong>PLZ:</strong> 12345</li>\n"
    "</ul>\n"
    "<h2>B. Worum es geht</h2>\n"
    "<p>Text.</p>"
)


def test_list_across_blank_lines_stays_one_with_paragraph_at_the_blank_line():
    """One `<ul>` across the blank lines; `<p>` only on the item right before and
    right after a blank line; the blank line before the heading ends the list."""
    assert web_pages.markdown_html(_LOOSE_LIST_MD) == _LOOSE_LIST_HTML


def test_blank_line_before_paragraph_ends_list_without_paragraph_in_item():
    result = web_pages.markdown_html("- a\n- b\n\nText.\n\n- c\n")
    assert result == "<ul>\n<li>a</li>\n<li>b</li>\n</ul>\n<p>Text.</p>\n<ul>\n<li>c</li>\n</ul>"


def test_several_blank_lines_between_items_and_item_between_two_blank_lines():
    result = web_pages.markdown_html("- a\n\n\n- b\n\n- c\n- d\n\n")
    assert result == (
        "<ul>\n"
        "<li>\n<p>a</p>\n</li>\n"
        "<li>\n<p>b</p>\n</li>\n"
        "<li>\n<p>c</p>\n</li>\n"
        "<li>d</li>\n"
        "</ul>"
    )


# --- Header line with status and place -------------------------------------------------------

_HEADER = (
    "---\n"
    "Projekt_oder_Angebot: Projekt\n"
    'num: "4711"\n'
    'project_status: "Abgeschlossen"\n'
    'status_date: "04.2026"\n'
    'location: "Musterstadt"\n'
    'empty: ""\n'
    "incorporated_until: 2026-12-08\n"
    "---\n\n# Titel\n"
)


def test_header_line_with_list_columns_in_the_order_of_the_header():
    """Golden master 44: "Projekt · Abgeschlossen · Torfeldaue · eingearbeitet bis …" — the
    fields of the list columns (place before status) in the order of the header (status
    before place)."""
    page = _dossier(
        case_page=_HEADER, header_fields=("location", "project_status", "empty", "missing")
    )
    assert (
        '<p class="meta">Projekt · Abgeschlossen · Musterstadt · eingearbeitet bis 08.12.2026 · '
        '<a href="../../Web/index.html">'
    ) in page


def test_header_line_without_fields_as_before():
    page = _dossier(case_page=_HEADER)
    assert '<p class="meta">Projekt · eingearbeitet bis 08.12.2026 · <a' in page


def test_dossier_has_tabs_real_links_series_without_network():
    """Tabs Projekt and Dokumente, file links, project name, series folder, no address."""
    series = SimpleNamespace(rel_path="10. Protokolle", count=9, pattern="protokoll_#.pdf")
    page = _dossier(
        files=[_file("Plan.xlsx", "1"), _file("Bericht.pdf", "2")],
        series_list=[series],
        case_page="# 4711 — Musterprojekt\n",
    )
    assert ">📄 Projektübersicht</button>" in page
    assert ">🗂 Dateien (2)</button>" in page
    assert "ms-excel:" in page
    assert 'href="file:///C:/p/Bericht.pdf"' in page
    assert "4711 — Musterprojekt" in page
    assert '📁 10. Protokolle</a><span class="app">9 × protokoll_#.pdf (Serie)</span>' in page
    assert "http://" not in page
    assert "https://" not in page


def test_badges_are_colored_and_override_the_neutral_rule():
    page = _dossier(files=[_file("a.xlsx", "1"), _file("b.pdf", "2")])
    assert 'class="app b-excel"' in page
    assert 'class="app b-pdf"' in page
    assert page.index(".doc .app{") < page.index(".doc .app.b-excel{")
    assert page.index(".doc .app{") < page.index(".doc .app.b-pdf{")


PARTIES = "# Beteiligte\n\n- Beispiel GmbH\n"
CONTRADICTIONS = (
    PARTIES + "\n> [!warning] Widersprüche in den Unterlagen (2)\n> - PLZ uneinheitlich\n"
)
PROJECT_WITH_SECTION = "## C. Beteiligte\n\nText\n\n## D. Inventar\n\nx\n"


def test_parties_tab_only_with_file():
    with_ = _dossier(parties=PARTIES)
    assert ">Beteiligte</button>" in with_
    assert "Beispiel GmbH" in with_
    assert ">Beteiligte</button>" not in _dossier()


def test_link_comes_after_the_parties_heading():
    """After "Beteiligte", before "Inventar"; the box text only in the tab."""
    page = _dossier(
        case_page=PROJECT_WITH_SECTION, parties=CONTRADICTIONS, parties_title="C. Beteiligte"
    )
    project = page.split('id="view-hub"')[1].split('id="view-docs"')[0]
    ref = "Widersprüche in den Unterlagen (2)"
    assert project.index("C. Beteiligte") < project.index(ref) < project.index("D. Inventar")
    assert "PLZ uneinheitlich" not in project
    assert "PLZ uneinheitlich" in page


def test_parties_ref_by_part():
    """The link follows the heading of the part `parties`, whatever its title."""
    english = "## C. Who is involved\n\nText\n\n## D. Inventory\n\nx\n"
    for case_page, title in (
        (english, "C. Who is involved"),
        (PROJECT_WITH_SECTION, "C. Beteiligte"),
    ):
        page = _dossier(case_page=case_page, parties=CONTRADICTIONS, parties_title=title)
        project = page.split('id="view-hub"')[1].split('id="view-docs"')[0]
        ref = "Widersprüche in den Unterlagen (2)"
        assert f'<h2 data-part="parties">{title}</h2>' in project
        assert project.index(title) < project.index(ref) < project.index("D. ")


def test_link_moves_to_the_top_without_section():
    page = _dossier(case_page="## D. Inventar\n\nx\n", parties=CONTRADICTIONS)
    project = page.split('id="view-hub"')[1].split('id="view-docs"')[0]
    assert project.index("Widersprüche in den Unterlagen (2)") < project.index("D. Inventar")


def test_link_title_from_the_box_and_none_without_box():
    box = PARTIES + "\n> [!warning] Widersprüche\n> - eins\n> - zwei\n"
    page = _dossier(case_page=PROJECT_WITH_SECTION, parties=box)
    assert 'data-goto="parties">Widersprüche</button>' in page
    assert '<button class="tab" data-view="parties">' in page  # the target the button goes to
    without = _dossier(case_page=PROJECT_WITH_SECTION, parties=PARTIES)
    assert 'class="warn-link"' not in without


def _keyword_dossier(files, keywords, with_text):
    return _dossier(files=files, keywords=keywords, with_text=with_text, case_page="# x\n")


def test_keywords_sit_under_the_file_and_search_finds_them():
    """Keywords under the document, findable in the search, no row without text."""
    page = _keyword_dossier(
        [_file("Bericht.pdf", "1"), _file("Notiz.pdf", "2"), _file("Plan.dwg", "3")],
        {"1": ["Dichtung", "Tiefe"], "2": ["Termin"]},
        {"1", "2"},
    )
    assert '<div class="kw">Dichtung · Tiefe</div>' in page
    assert 'data-search="bericht.pdf dichtung tiefe"' in page
    assert page.count('class="kw"') == 2


def test_all_in_directory_no_note_empty_list_counts_as_done():
    page = _keyword_dossier(
        [_file("a.pdf", "1"), _file("b.pdf", "2")], {"1": ["x"], "2": []}, {"1", "2"}
    )
    assert "noch ohne Stichwörter" not in page
    assert "Stichwortverzeichnis" not in page


def test_without_directory_note_twice_on_top_and_above_the_file_list():
    page = _keyword_dossier([_file("a.pdf", "1")], {}, {"1"})
    hint = (
        "Für diesen Vorgang gibt es noch kein Stichwortverzeichnis. Es entsteht mit dem "
        "Tiefenscan — beim Öffnen des Vorgangs in Ihrer KI anfordern."
    )
    assert page.count(hint) == 2
    assert "noch ohne Stichwörter" not in page


def test_partial_note_counts_and_marks_the_latecomers():
    """Singular and plural, each affected document marked, the others not."""
    files = [_file(f"{n}.pdf", n) for n in "1234"]
    page = _keyword_dossier(files, {"1": ["x"], "2": ["y"]}, set("1234"))
    more = (
        '<p class="hint">2 Dokumente sind noch nicht im Stichwortverzeichnis. Neuen Tiefenscan '
        "beim Öffnen des Vorgangs in Ihrer KI anfordern.</p>"
    )
    assert page.count(more) == 2
    assert page.count("noch ohne Stichwörter") == 2
    page = _keyword_dossier(files, {"1": ["x"], "2": ["y"], "3": ["z"]}, set("1234"))
    one = (
        '<p class="hint">1 Dokument ist noch nicht im Stichwortverzeichnis. Neuen Tiefenscan '
        "beim Öffnen des Vorgangs in Ihrer KI anfordern.</p>"
    )
    assert page.count(one) == 2
    assert page.count("noch ohne Stichwörter") == 1
    assert "dazugekommen" not in page


@pytest.mark.parametrize("keywords", [{}, {"1": ["x"]}])
def test_given_up_documents_replace_the_keyword_note(keywords):
    """Given up is not "not yet": the line of `errors.md` stands above the files instead of the
    note, and not a second time above the case page, whose section has it."""
    line = "Nicht ausgewertet: 1 <Dokument> gescheitert."
    page = _dossier(
        files=[_file("a.pdf", "1"), _file("b.pdf", "2")],
        keywords=keywords,
        with_text={"1", "2"},
        case_page="# x\n",
        errors=line + "\n",
    )
    assert "Stichwortverzeichnis" not in page
    assert page.count('<p class="hint">') == 1
    hint = '<p class="hint">Nicht ausgewertet: 1 &lt;Dokument&gt; gescheitert.</p>'
    assert page.index('id="view-docs"') < page.index(hint)


def test_free_folder_promises_no_keyword_index():
    """No AI runs on a free folder (no case page), so there will never be keywords."""
    page = _dossier(files=[_file("a.pdf", "1")], keywords={}, with_text={"1"}, case_page=None)
    assert "a.pdf" in page
    assert "Stichwortverzeichnis" not in page


def test_no_documents_with_text_means_no_note():
    page = _keyword_dossier([_file("plan.dwg", "1")], {}, set())
    assert "Stichwortverzeichnis" not in page
    assert "Tiefenscan" not in page


def test_header_line_worked_in_until_and_open_documents():
    """Data from the header of the case page; empty = nothing; never "letzter Ingest"."""
    header = "---\nincorporated_until: 2026-06-17\nstill_not_incorporated: 2026-06-20\n---\n# x\n"
    page = _dossier(case_page=header)
    assert "eingearbeitet bis 17.06.2026" in page
    assert "Unterlagen vom 20.06.2026 noch nicht eingearbeitet" in page
    empty = _dossier(case_page="---\nincorporated_until: null\n---\n# x\n")
    assert "eingearbeitet bis" not in empty
    assert "noch nicht eingearbeitet" not in empty
    assert "letzter Ingest" not in page


@pytest.mark.parametrize(
    ("language", "worked_in", "open_from"),
    [("en", "2026-06-17", "2026-06-20"), ("es", "17/06/2026", "20/06/2026")],
)
def test_header_line_dates_in_the_set_language(language, worked_in, open_from):
    """The dates of the header line in the date form of the set language."""
    wording.use(language)
    header = "---\nincorporated_until: 2026-06-17\nstill_not_incorporated: 2026-06-20\n---\n# x\n"
    page = _dossier(case_page=header)
    assert wording.text("web.dossier.incorporated_until", date=worked_in) in page
    assert wording.text("web.dossier.still_not", date=open_from) in page
    assert "17.06.2026" not in page


def test_free_folder_has_only_documents_tab_and_back_links_follow_depth():
    """`../../` or `../../../` to `Web/index.html` and the overview pages."""
    flat = _dossier(
        num=None,
        name="Vorlagen",
        case_page=None,
        depth=2,
        back_refs=[("Allgemein", "Allgemein.html")],
    )
    depth = _dossier(num=None, name="Vorlagen", case_page=None, depth=3)
    assert 'href="../../Web/index.html"' in flat
    assert 'href="../../Web/Allgemein.html"' in flat
    assert 'href="../../../Web/index.html"' in depth
    assert 'data-view="hub"' not in flat
    assert ">🗂 Dateien (0)</button>" in flat
    assert "<h1>Vorlagen</h1>" in flat
    assert "Projektübersicht" not in flat


def test_dossier_tab_is_named_like_the_case_type():
    """The case type comes from the config, not from the code (shape of the recording: it is in
    the header line before the back link, the tabs have fixed names)."""
    page = _dossier(kind="Auftrag")
    assert '<p class="meta">Auftrag · ' in page
    assert ">🗂 Dateien (0)</button>" in page


def test_file_name_escaped():
    page = _dossier(files=[_file('x"><img src=a>.txt')])
    assert "<img" not in page


# --- Shape of the recording ------------------------------------------------------------------

HEADER = (
    '<!doctype html>\n<html lang="de"><head><meta charset="utf-8"><meta name="viewport" '
    'content="width=device-width, initial-scale=1"><title>'
)


def test_pages_begin_and_end_like_the_recording():
    """Head in one line, style embedded, content in `<div class="wrap">`, without line ending."""
    for page in (_start(), _list(kind="P", lines=[]), _activity(events=[], days=30)):
        assert page.startswith(HEADER)
        assert '</style></head><body><div class="wrap">' in page
        assert page.endswith("</div></body></html>")
    dossier = _dossier()
    assert dossier.startswith(HEADER + "4711 — Musterprojekt</title><style>\n:root{")
    assert dossier.endswith("})();\n</script></body></html>")


def test_start_page_in_the_shape_of_the_recording():
    """Title "Wissensdatenbank — Start", heading from the config, heartbeat in `#state` with
    part "Betrieb", subline with time, cards: activity log before the sources."""
    page = _start(
        title="Mein Haus",
        tiles=[_tile("Projekte", "Projekte.html", web_pages.case_text(9), "📁")],
        create=datetime(2026, 12, 8, 8, 55),
    )
    assert "<title>Wissensdatenbank — Start</title>" in page
    assert (
        '<body><div class="wrap"><h1>Mein Haus</h1><div id="state"></div>'
        '<script src="_state.js" charset="utf-8"></script><script>\n'
    ) in page
    assert "Betrieb" in page
    assert (
        '</script><p class="sub">Übersicht des Scan-Rechners · erzeugt 08.12.2026 08:55</p>'
        '<div class="cards"><a class="card" href="Activity.html"><div class="ic">📈</div>'
        '<div class="t">Aktivitätslog</div><div class="d">Was der Scan-Rechner zuletzt getan '
        'hat (letzte 30 Tage)</div></a><a class="card" href="Projekte.html"><div class="ic">📁'
        '</div><div class="t">Projekte</div><div class="d">9 Vorgänge · durchsuchbar</div></a>'
        "</div></div></body></html>"
    ) in page
    assert "erzeugt" not in _start()


def test_list_in_the_shape_of_the_recording():
    """Back button, title, subline with number and time, search in the filter block, header line
    with right-aligned document count, row with status and search text, order as given."""
    lines = [
        web_pages.Line("6440", "Gartenhaus", "../Projekte/6440 Gartenhaus/_Project.html", {}, 379),
        web_pages.Line("6378", "Neubau", "../Projekte/6378 Neubau/_Project.html", {}, 12),
    ]
    columns = [web_pages.Column("location", "Ort"), web_pages.Column("status", "Status", True)]
    page = _list(kind="Projekte", lines=lines, columns=columns, create=datetime(2026, 12, 8, 8, 55))
    assert (
        '<div class="wrap"><a class="back" href="index.html">← Zurück zur Übersicht</a>'
        '<h1>Projekte</h1><p class="sub">2 Vorgänge · durchsuchbar · erzeugt 08.12.2026 08:55'
        '</p><div class="filter"><input type="search" id="search" placeholder="Nr, Name oder Ort '
        'suchen …"></div><table><thead><tr><th>Nr</th><th>Name</th><th>Ort</th><th>Status</th>'
        '<th class="num">#Dok</th><th>Eingearbeitet bis</th></tr></thead><tbody><tr '
        'data-status="" data-search="6440 gartenhaus "><td>6440</td><td><a href="../Projekte/6440 '
        'Gartenhaus/_Project.html" target="_blank" rel="noopener">Gartenhaus</a></td><td></td>'
        "<td></td>"
        '<td class="num">379</td><td></td></tr>'
    ) in page
    assert page.index(">6440<") < page.index(">6378<")
    assert "th._asc" in page  # columns sortable as in the recording


def test_search_ignores_the_unicode_form():
    """Search text and what is typed are compared in normal form; ß stays, as in the browser."""
    name = unicodedata.normalize("NFD", "Maß Vergütung")
    event = web_pages.activity(_ledger(), now=NOW, days=30)[0]
    series = SimpleNamespace(
        rel_path=name,
        count=3,
        pattern="a_#.pdf",
        period=SimpleNamespace(from_=NOW.date(), until=NOW.date()),
    )
    typed = ".value.toLowerCase().normalize('NFC')"
    events = [dataclasses.replace(event, folder_name=name)]
    for page, wanted, times in (
        (_list(kind="Projekt", lines=_lines(("1", name))), "1 maß vergütung", 1),
        (_activity(events=events, days=30), "maß vergütung", 1),
        (_dossier(files=[_file(f"{name}/a.pdf")], series_list=[series]), "maß vergütung", 2),
    ):
        assert page.count(f'data-search="{wanted}') == times
        assert typed in page
    assert name in page  # shown and linked as on the server


def test_activity_with_timeline_and_filter_by_type():
    events = web_pages.activity(_ledger(), now=NOW, days=30)
    page = _activity(events=events, days=30, create=datetime(2026, 12, 9, 12, 0))
    assert "<h1>Aktivitätslog</h1>" in page
    assert (
        '<p class="sub">Was der Scan-Rechner getan hat · letzte 30 Tage · erzeugt 09.12.2026 '
        "12:00</p>"
    ) in page
    assert '<h2 class="sec">Zeitleiste</h2>' in page
    for value, title in (
        ("case_new", "Neu angelegt"),
        ("case_supplement", "Ergänzt"),
        ("deep_scan_requested", "Tiefenscan angefordert"),
        ("deep_scan_executed", "Tiefenscan ausgeführt"),
    ):
        assert f'class="f-type" value="{value}" checked> {title}</label>' in page
    assert '<div class="day"><h3>09.12.2026</h3><div class="ev" data-type="deep_scan_exec' in page
    assert 'data-search="a1 ordner"' in page


def test_activity_without_events_has_no_timeline_and_no_tiles():
    """Without events neither tiles nor timeline."""
    page = _activity(events=[], days=30)
    assert "Zeitleiste" not in page
    assert 'class="tiles"' not in page
    assert 'class="f-type"' not in page


def _structured():
    files = [
        _file("Brief.pdf", "1"),
        _file("8. Vertrag/b/Vertrag.docx", "2"),
        _file("8. Vertrag/Anlage.xlsx", "3"),
        _file("10. Protokolle/P.xlsm", "4"),
        _file("Bilder/Foto.jpg", "5"),
        _file("current/Neu.pdf", "6"),
    ]
    series_list = [
        SimpleNamespace(rel_path="10. Protokolle/b", count=3, pattern="z_#.pdf"),
        SimpleNamespace(rel_path="10. Protokolle/b", count=5, pattern="a_#.pdf"),
        SimpleNamespace(rel_path="10. Protokolle/a", count=4, pattern="q_#.pdf"),
        SimpleNamespace(rel_path="10. Protokolle/B", count=2, pattern="k_#.pdf"),
    ]
    return _dossier(files=files, series_list=series_list, case_page="# x\n")


def test_files_by_first_level_folders_root_folder_last():
    """Grouping by folders: one expanded group with count per first-level folder, by name
    (uppercase before lowercase, as in the recording); the files directly in the case last;
    link with the file name, search over the whole path."""
    page = _structured()
    groups = re.findall(r'<summary>([^<]*)<span class="n">(\d+)</span></summary>', page)
    assert groups == [
        ("10. Protokolle ", "1"),
        ("8. Vertrag ", "2"),
        ("Bilder ", "1"),
        ("current ", "1"),
        ("· Stammordner · ", "1"),
    ]
    assert page.count('<details class="grp" open>') == 5
    assert (
        '<div class="doc" data-search="8. vertrag/anlage.xlsx"><a href="ms-excel:ofe|u|'
        'file:///C:/p/8.%20Vertrag/Anlage.xlsx">Anlage.xlsx</a><span class="app b-excel">'
        "Excel</span>"
    ) in page
    assert page.index(">Anlage.xlsx<") < page.index(">Vertrag.docx<")
    assert '>Foto.jpg</a><button type="button" class="copy"' in page  # without badge
    assert ">🗂 Dateien (6)</button>" in page
    assert '<h2 class="sec">Dokumente — Direktzugriff (6 Dateien, dedupliziert)</h2>' in page
    assert 'placeholder="Datei oder Stichwort suchen …"' in page


def test_series_by_groups_per_folder_and_pattern():
    page = _structured()
    series_list = re.findall(r'📁 ([^<]*)</a><span class="app">(\d+) × ([^ ]*) \(Serie\)', page)
    assert series_list == [  # by character as in the recording: "B" before "a"
        ("10. Protokolle/B", "2", "k_#.pdf"),
        ("10. Protokolle/a", "4", "q_#.pdf"),
        ("10. Protokolle/b", "5", "a_#.pdf"),
        ("10. Protokolle/b", "3", "z_#.pdf"),
    ]
    assert page.rindex("</details>") < page.index("📁 10. Protokolle/B")
    assert (
        '<div class="doc" data-search="10. protokolle/a"><a href="file:///C:/p/10.%20Protokolle/a">'
    ) in page


def test_badge_per_office_file_and_pdf():
    page = _dossier(
        files=[_file(n, str(i)) for i, n in enumerate(["a.xls", "b.doc", "c.pptx", "d.pdf"])]
    )
    for kind, title in (("excel", "Excel"), ("word", "Word"), ("ppt", "PPT"), ("pdf", "PDF")):
        assert f'<span class="app b-{kind}">{title}</span>' in page


def test_csv_with_excel_and_rtf_with_word_as_in_the_recording():
    page = _dossier(files=[_file("a.csv", "1"), _file("b.rtf", "2")])
    assert 'href="ms-excel:ofe|u|file:///C:/p/a.csv">a.csv</a><span class="app b-excel">' in page
    assert 'href="ms-word:ofe|u|file:///C:/p/b.rtf">b.rtf</a><span class="app b-word">' in page


def _in_archive(rel_path, checksum, archive):
    name = rel_path.rpartition(" › ")[2].rpartition("/")[2]
    return dataclasses.replace(_file(rel_path, checksum), name=name, archive=archive)


def test_archive_content_own_row_linking_to_the_archive():
    """As in the recording: content that exists only in the archive appears under the archive's
    folder as "Name (in Archiv)", the link opens the archive; a copy of a loose file is not
    listed again; mail attachments stay without their own row."""
    files = [
        _file("Plaene/Pakete.zip", "z"),
        _in_archive("Plaene/Pakete.zip › inside/Plan.pdf", "p", "Plaene/Pakete.zip"),
        _in_archive("Plaene/Pakete.zip › inside/Lose.xlsx", "l", "Plaene/Pakete.zip"),
        _file("Lose.xlsx", "l"),
        _in_archive("Wurzel.zip › a.docx", "w", "Wurzel.zip"),
        _file("Wurzel.zip", "y"),
        _file("Mail.msg › Anhang.pdf", "m"),
    ]
    page = _dossier(files=files)
    assert (
        '<div class="doc" data-search="plaene/pakete.zip › inside/plan.pdf"><a href="'
        'file:///C:/p/Plaene/Pakete.zip">Plan.pdf (in Pakete.zip)</a><span class="app b-pdf">'
        'PDF</span><button type="button" class="copy" data-path="C:/p/Plaene/Pakete.zip">'
    ) in page
    assert "Lose.xlsx (in" not in page
    assert "Anhang.pdf" not in page
    assert ">a.docx (in Wurzel.zip)</a>" in page
    groups = re.findall(r'<summary>([^<]*)<span class="n">(\d+)</span></summary>', page)
    assert groups == [("Plaene ", "2"), ("· Stammordner · ", "3")]
    assert ">🗂 Dateien (5)</button>" in page


def test_dossier_head_with_type_back_link_and_tabs():
    page = _dossier(kind="Angebot", num="29_7315", name="Torfeld – Breitenweg")
    assert (
        '<div class="wrap"><h1>29_7315 — Torfeld – Breitenweg</h1><p class="meta">Angebot · '
        '<a href="../../Web/index.html">← Start</a></p><div class="tabs"><button class="tab '
        'active" data-view="hub">📄 Projektübersicht</button><button class="tab" '
        'data-view="docs">🗂 Dateien (0)</button></div><div id="view-hub" class="view active">'
        '<div class="hub"><h1>Titel</h1>'
    ) in page
    assert (
        "<footer>Dateilinks zeigen auf die Quellordner · PDF/Bilder inline, Office direkt in der "
        'App, „⧉ Pfad" kopiert den Windows-Pfad</footer></div><script>\n'
    ) in page


def test_copy_path_via_the_button():
    """Button "Pfad kopieren" per file."""
    page = _dossier(files=[_file("a/b.pdf", "1")])
    assert '<button type="button" class="copy" data-path="C:/p/a/b.pdf">⧉ Pfad</button>' in page
    assert "execCommand('copy')" in page


def test_free_folder_shows_only_the_files_tab_active():
    page = _dossier(num=None, name="Vorlagen", case_page=None, kind="Allgemein")
    assert (
        '<div class="tabs"><button class="tab active" data-view="docs">🗂 Dateien (0)</button>'
        '</div><div id="view-docs" class="view active">'
    ) in page


def test_note_above_the_case_view_and_below_the_files_heading():
    page = _keyword_dossier([_file("a.pdf", "1")], {}, {"1"})
    hint = '<p class="hint">Für diesen Vorgang gibt es noch kein Stichwortverzeichnis.'
    assert f'<div id="view-hub" class="view active">{hint}' in page
    assert f"dedupliziert)</h2>{hint}" in page


def test_page_texts_come_from_wording():
    for key in (
        "web.back",
        "web.start_page.title",
        "web.dossier.reiter_project",
        "web.dossier.reiter_files",
        "web.activity.title",
    ):
        assert wording.CORE.has(key)
    assert not wording.CORE.has("web.list.back")
    assert not hasattr(web_pages, "TEXTS")


# --- Page "KI-Kontingent" --------------------------------------------------------------------

AI = web_pages
DISPLAY = (
    "KI-Anschluss Beispiel\n"
    "Fenster:\n"
    "- 5-Stunden-Fenster: 40 % belegt · Reset 14:00\n"
    "- Woche: 70 % belegt · Reset Do 10.12. 10:00\n"
    "Freigehalten für Anforderungen: 30 % im 5-Stunden-Fenster <b>"
)


def _ai_page(**values) -> str:
    default = {"condition": AI.AiCondition.OK, "connector": "example", "display": DISPLAY}
    return web_pages.ai_page(names=NAMES, page=AI.AiPage(**{**default, **values}), now=NOW)


def _visible(page: str) -> str:
    """The text of the page without style and markup."""
    without_style = re.sub(r"<style>.*?</style>", "", page, flags=re.DOTALL)
    return re.sub(r"<[^>]+>", " ", without_style)


def test_ai_page_core_part_and_display_below():
    """No session is running, the request with size, "2 Beteiligte nachzuholen", "Archive
    ruhen"; below it the display of the connector with its name, escaped; no
    section "Akten befüllt"."""
    page = _ai_page(
        requests=[AI.AiRequest(dossier="6223 Ostau", size_kb=100)],
        parties=2,
    )
    text = _visible(page)
    for expected in (
        "Gerade läuft keine KI-Sitzung.",
        "1 offen",
        "6223 Ostau · 100 KB",
        "2 Beteiligte nachzuholen",
        "Archive ruhen",
        "KI-Anschluss: example",
        "5-Stunden-Fenster: 40 % belegt · Reset 14:00",
        "Woche: 70 % belegt · Reset Do 10.12. 10:00",
        "Freigehalten für Anforderungen: 30 % im 5-Stunden-Fenster",
    ):
        assert expected in text, expected
    assert "Akten befüllt" not in text
    assert "Phase" not in text
    assert "&lt;b&gt;" in page and "<b>\n" not in page  # the display is never read as HTML
    assert page.index("Als Nächstes") < page.index("KI-Anschluss: example")
    assert "<li>5-Stunden-Fenster: 40 % belegt · Reset 14:00</li>" in page
    assert 'class="back" href="index.html"' in page
    assert "<title>KI-Kontingent</title>" in page


def test_ai_page_waiting_request_with_until_and_reason():
    """ "wartet bis 12:00: Anbieter lehnt ab" on the request; on another day with weekday;
    maintenance waits without a time of day."""
    today = NOW.replace(hour=14)
    page = _visible(
        _ai_page(
            requests=[
                AI.AiRequest(
                    dossier="6223 Ostau",
                    size_kb=100,
                    wait=AI.AiWait(
                        category=domain.AiCategory.REQUEST, until=today, reason="Anbieter lehnt ab"
                    ),
                ),
                AI.AiRequest(
                    dossier="6224",
                    wait=AI.AiWait(
                        category=domain.AiCategory.REQUEST,
                        until=datetime(2026, 12, 10, 10, 0),
                        reason="full",
                    ),
                ),
            ],
            maintenance=AI.AiWait(
                category=domain.AiCategory.MAINTENANCE, reason="eine Anforderung wartet"
            ),
        )
    )
    assert "6223 Ostau · 100 KB · wartet bis 14:00: Anbieter lehnt ab" in page
    assert "6224 · wartet bis Do 10:00: full" in page
    assert "wartet: eine Anforderung wartet" in page


def test_ai_page_running_session_in_plain_german():
    """The running session with case, class and type — "Grundangaben", not
    "angaben"."""
    page = _visible(
        _ai_page(
            run_end=[
                AI.AiSession(
                    dossier="6223 Ostau",
                    category=domain.AiCategory.MAINTENANCE,
                    step=domain.AiStep.KEY_FACTS,
                    since=NOW - timedelta(minutes=3),
                )
            ]
        )
    )
    assert "6223 Ostau · Pflege · Grundangaben · seit 11:57" in page
    assert "Gerade läuft keine KI-Sitzung" not in page
    assert " angaben" not in page


def test_ai_page_old_stock_only_when_it_is_being_processed():
    """The section with forecast only with `ai.legacy_prepare`, otherwise
    "Archive ruhen"."""
    rests = _visible(_ai_page())
    assert "Archive ruhen" in rests and "befüllt" not in rests
    running = _visible(
        _ai_page(legacy=AI.AiLegacy(filled=1, open=2, forecast="fertig in etwa 14 Tagen"))
    )
    assert "1 befüllt, 2 offen; fertig in etwa 14 Tagen" in running
    assert "rests" not in running


def test_ai_page_condition_of_the_ai():
    """Core part: AI switched off without connector (without connector part), fault with "seit",
    process not running."""
    without = _visible(_ai_page(condition=AI.AiCondition.DISABLED, connector=None, display=""))
    assert "KI abgeschaltet: kein KI-Anschluss eingestellt" in without
    assert "KI-Anschluss:" not in without
    halted = _visible(
        _ai_page(condition=AI.AiCondition.HALTED, since=NOW, reason="4711 Halle: keine Antwort")
    )
    assert "KI angehalten (4711 Halle: keine Antwort) · seit Mittwoch, 9.12., 12:00 Uhr" in (halted)
    assert "Der KI-Prozess läuft nicht" in _visible(_ai_page(condition=AI.AiCondition.RUNNING_NOT))


def test_ai_page_has_no_page_time():
    """It is written only when its content changed — without "erzeugt …"."""
    assert _ai_page() == web_pages.ai_page(
        names=NAMES,
        page=AI.AiPage(condition=AI.AiCondition.OK, connector="example", display=DISPLAY),
        now=NOW + timedelta(minutes=5),
    )
    assert "erzeugt" not in _ai_page()


def test_ai_card_after_the_activity_before_the_sources():
    """Place from the recording: "🤖 KI-Kontingent" after the activity log; without a page none."""
    page = _start(ai_page="AI-Quota.html")
    manifest = (
        '<a class="card" href="AI-Quota.html"><div class="ic">🤖</div>'
        '<div class="t">KI-Kontingent</div><div class="d">Füllstand, laufende Arbeit, was wartet, '
        "Archive</div></a>"
    )
    assert manifest in page
    assert page.index("Activity.html") < page.index(manifest) < page.index("Projekt.html")
    assert "KI-Kontingent" not in _start()


# --- Start page: part "Nachtlauf" ----------------------------------------------------------

RECONCILE_FILE = "_reconcile.js"


def _night(old_starting_at_days=30, **values):
    night_run = web_pages.NightRun(file=RECONCILE_FILE, old_starting_at_days=old_starting_at_days)
    return _start(night_run=night_run, **values)


def _texts_of_night(page):
    """The object of the Nachtlauf texts in the script of the start page."""
    beginning = page.index("var N=") + len("var N=")
    end = page.index(", a=window.", beginning)
    return json.loads(page[beginning:end])


def test_without_night_run_the_start_page_stays_as_it_is():
    """Without night run neither reconcile file nor filter buttons nor
    `data-old-starting-at-days`."""
    page = _start()
    assert "data-old-starting-at-days" not in page
    assert "VBKB_RECONCILE" not in page
    assert "data-area" not in page


def test_start_page_loads_state_and_reconcile_before_the_cards_exactly_once():
    """Room under the heading, then heartbeat and reconcile file (UTF-8), then the
    script, all before the cards, each exactly once."""
    page = _night()
    assert (
        '<h1>Wissensdatenbank</h1><div id="state" data-old-starting-at-days="30"></div>'
        '<script src="_state.js" charset="utf-8"></script>'
        '<script src="_reconcile.js" charset="utf-8"></script><script>\n'
    ) in page
    assert page.count('src="_state.js"') == 1
    assert page.count('src="_reconcile.js"') == 1
    assert page.count("<script") == 3
    assert page.index('src="_reconcile.js"') < page.index("<script>") < page.index('"cards"')


def test_start_page_reads_the_reconcile_file_under_its_variable():
    page = _night()
    assert f"a=window.{reconcile_report.VARIABLE};" in page


def test_night_run_red_only_when_it_failed():
    """Red are the two heartbeat cases and "Nachtlauf seit … nicht mehr gelaufen" — the latter
    only if the report is older than yesterday."""
    page = _night()
    assert page.count("'st-red'") == 3
    assert "if(days(day(k.begin))>1)night.appendChild(new_('p','st-red'," in page
    assert _texts_of_night(page)["outage"] == (
        "Nachtlauf seit {date} nicht mehr gelaufen — die Befunde sind von diesem Tag"
    )


def test_filter_all_operation_night_run():
    """Buttons "Alle · Betrieb · Nachtlauf"; "Nachtlauf" hides the operation part,
    "Betrieb" the night run, "Alle" shows both — default "Alle"."""
    page = _night()
    texts = _texts_of_night(page)
    assert (texts["all"], texts["title"]) == ("Alle", "Nachtlauf")
    assert "[[N.all,'all'],[T.operation,'operation'],[N.title,'night']]" in page
    assert "operation.hidden=w==='night'; night.hidden=w==='operation';" in page
    assert "area('all');" in page
    assert page.index("target.insertBefore(bar,operation)") < page.index("area('all')")


def test_night_run_per_id_expandable_with_count_and_new():
    """One expandable row per ID "NL-03 · 2 · 1 neu"; "Wichtig" before "Hinweisen";
    unchecked types, the ledger as "Liste der gescheiterten Vorgänge"."""
    page = _night()
    texts = _texts_of_night(page)
    assert texts["group_new"].format(identifier="NL-03", count=2, new=1) == "NL-03 · 2 · 1 neu"
    assert texts["group"].format(identifier="NL-01", count=1) == "NL-01 · 1"
    assert "new_('details','nr-group')" in page
    assert "[[true,N.important],[false,N.hints]]" in page
    assert texts["not_check"].format(what="Angebot", reason="…") == "nicht geprüft: Angebot (…)"
    assert texts["ledger"] == "Liste der gescheiterten Vorgänge"
    assert texts["ledger_key"] == reconcile_report.LEDGER
    assert "type===N.ledger_key?N.ledger:type" in page


def test_night_run_filter_by_impact_and_new_since():
    """Default only "wichtig", choice "Hinweis" and "alle", "neu seit <Datum>",
    reset brings the default; newest "seit" first; "seit TT.MM.JJJJ (seit N Tagen)";
    nothing stored in the browser."""
    page = _night()
    texts = _texts_of_night(page)
    assert "[['important',N.only_important],['hint',N.only_hint],['all',N.all_findings]]" in page
    assert (texts["only_important"], texts["only_hint"], texts["all_findings"]) == (
        "wichtig",
        "Hinweis",
        "alle",
    )
    assert page.count("choice.value='important';") == 2  # default and reset
    assert "starting_at.type='date'" in page
    assert texts["new_since"] == "neu seit"
    assert texts["back_set"] == "Zurücksetzen"
    assert (
        "back.addEventListener('click',function(){choice.value='important';starting_at.value='';"
        in page
    )
    assert "(y.important-x.important)||(y.since-x.since)" in page
    assert texts["since"].format(date="05.12.2026", duration=texts["since_today"]) == (
        "seit 05.12.2026 (seit heute)"
    )
    assert texts["since"].format(
        date="20.11.2026", duration=texts["since_days"].format(count=15)
    ) == ("seit 20.11.2026 (seit 15 Tagen)")
    assert texts["since_a_day"] == "seit 1 Tag"
    for word in ("localStorage", "sessionStorage", "cookie", "indexedDB"):
        assert word not in page


def test_night_run_old_hits_collapsed_from_setting():
    """Older than `reconcile.old_starting_at_days` is collapsed in one row with
    count and limit; exactly 30 days does not yet count as old; with 75 it shows "75"."""
    assert 'data-old-starting-at-days="75"' in _night(old_starting_at_days=75)
    page = _night()
    texts = _texts_of_night(page)
    assert "parseInt(target.getAttribute('data-old-starting-at-days'),10)" in page
    assert "days(b.since)<=old" in page
    assert "days(b.since)>old" in page
    assert texts["older_more"].format(count=3, days=30) == "3 ältere Befunde (seit über 30 Tagen)"
    assert texts["older_a"].format(days=75) == "1 älterer Befund (seit über 75 Tagen)"
    assert "new_('details','nr-old')" in page
    assert "d.open=true" not in page[page.index("nr-old") :]


def test_old_starting_at_days_not_negative():
    with pytest.raises(ValueError):
        web_pages.NightRun(file=RECONCILE_FILE, old_starting_at_days=-1)


def test_night_run_never_sets_texts_as_html():
    """Name, sentence and addendum from the reconcile file only as text,
    nothing executable in the page text."""
    page = _night()
    for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert forbidden not in page
    assert "new_('span','nr-sentence',' '+b.sentence)" in page
    assert "[b.type,b.extra,since(b.since)]" in page


def test_night_run_links_only_the_report_in_the_fixed_pattern():
    """ "Bericht vom <Datum>, <Uhrzeit>" as a link, only to exactly
    `Reconcile/Reconcile_<JJJJ-MM-TT>.md`; otherwise without a link."""
    page = _night()
    texts = _texts_of_night(page)
    assert texts["report_date"].format(time="05.12.2026, 04:30") == "Bericht vom 05.12.2026, 04:30"
    assert r"/^Reconcile\/Reconcile_\d{4}-\d\d-\d\d\.md$/.test(a.report)" in page
    assert "ref.setAttribute('href',a.report)" in page
    assert "else header_line.appendChild(new_('span','',title));" in page


def test_night_run_without_report_never_says_nothing_found():
    """If the file is missing, broken or without a start: "Nachtlauf: noch kein
    Bericht"; "Nachtlauf: keine …" only for a clean, empty report; the night run also
    appears without a heartbeat."""
    page = _night()
    texts = _texts_of_night(page)
    assert texts["none_report"] == "Nachtlauf: noch kein Bericht"
    assert texts["none_findings"] == "Nachtlauf: keine Befunde"
    check = "if(!(k&&typeof k==='object'&&day(k.begin)&&Array.isArray(a.findings))){"
    assert check in page
    assert page.index(check) < page.index("N.none_findings")
    assert "if(!all.length){content.appendChild(new_('p','st-empty',N.none_findings));" in page
    # The night run does not hang on the heartbeat: no abort before it is built.
    assert "return;" not in page[page.index("(function(){") : page.index("var N=")]


def test_night_run_texts_come_from_wording():
    texts = _texts_of_night(_night())
    assert texts.pop("ledger") == wording.text("reconcile.report.ledger")
    assert texts.pop("ledger_key") == reconcile_report.LEDGER
    for name, value in texts.items():
        assert wording.de.TEXTS[f"web.night_run.{name}"] == value


# --- Links to originals: company network or web server --------------------------------------

# From the recording: folder and two links.
RECORDED_FOLDER = "C:/Daten/Muster/projekte/6424 Talmühle - Umbau Ostflügel Großweg"
RECORDED_DOC = "0. MUSTER bitte ausfüllen/Muster AB + Liste XY/Muster AB-CD.doc"
RECORDED_PDF = (
    "11. Unterlagen - Maße/c. ÜA-II-Ordner/Alte Listen/Anschreiben und Liste neu ab 03.02.2020.pdf"
)
_RECORDED_BASE = (
    "C:/Daten/Muster/projekte/6424%20Talm%C3%BChle%20-%20Umbau%20Ostfl%C3%BCgel%20Gro%C3%9Fweg/"
)
RECORDED_HREF_DOC = (
    "ms-word:ofe|u|file:///"
    + _RECORDED_BASE
    + "0.%20MUSTER%20bitte%20ausf%C3%BCllen/Muster%20AB%20%2B%20Liste%20XY/"
    "Muster%20AB-CD.doc"
)
RECORDED_HREF_PDF = (
    "file:///"
    + _RECORDED_BASE
    + "11.%20Unterlagen%20-%20Ma%C3%9Fe/c.%20%C3%9CA-II-Ordner/Alte%20Listen/"
    "Anschreiben%20und%20Liste%20neu%20ab%2003.02.2020.pdf"
)


def _recorded():
    return _dossier(
        folder_path=RECORDED_FOLDER,
        files=[_file(RECORDED_DOC, "d"), _file(RECORDED_PDF, "p")],
    )


def _data_of_page(page):
    """The paths below the root that the dossier web page carries in the script."""
    hit = re.search(r"\n var D=(\{.*?\});\n", page)
    assert hit, "Skript ohne Pfade unterhalb der Wurzel"
    return json.loads(hit[1])


def test_link_under_file_is_unchanged_against_the_recording():
    """Under `file:` the link in the HTML applies as in the recording, Office with protocol."""
    page = _recorded()
    assert f'<a href="{RECORDED_HREF_DOC}">Muster AB-CD.doc</a>' in page
    assert (
        f'<a href="{RECORDED_HREF_PDF}">Anschreiben und Liste neu ab 03.02.2020.pdf</a>'
    ) in page
    # The script changes something only under http(s):.
    assert "if(/^https?:$/.test(location.protocol))" in page


def test_link_under_http_points_to_data_of_the_same_web_server():
    """Under `http(s):` every link points to `/daten/<path below the root>`; also Office files
    without a program protocol. No setting: the place is fixed."""
    page = _recorded()
    data = _data_of_page(page)
    bottom = _RECORDED_BASE.removeprefix("C:/")
    assert web_pages.DATA_LOCATION == "/daten/"
    assert data == {
        RECORDED_HREF_DOC: bottom + RECORDED_HREF_DOC.split(_RECORDED_BASE)[1],
        RECORDED_HREF_PDF: bottom + RECORDED_HREF_PDF.split(_RECORDED_BASE)[1],
    }
    assert '"/daten/"' in page
    assert "a.setAttribute('href',O+w)" in page
    assert page.endswith("})();\n</script></body></html>")


def test_path_below_root_encoded_with_umlauts_and_spaces():
    assert (
        web_pages.data_rel_path("C:\\p\\a b\\Plan Ü #1.pdf") == "p/a%20b/Plan%20%C3%9C%20%231.pdf"
    )
    assert web_pages.data_rel_path("P:/Vorgänge/x?y%.pdf") == "Vorg%C3%A4nge/x%3Fy%25.pdf"
    # Network path: server and share are the root; under Linux the slash.
    assert web_pages.data_rel_path("\\\\server\\frei\\a b\\c.pdf") == "a%20b/c.pdf"
    assert web_pages.data_rel_path("/srv/x y") == "srv/x%20y"
    assert web_pages.web_address("C:\\p\\Ä.pdf") == "/daten/p/%C3%84.pdf"


def test_archive_and_series_carry_the_path_below_the_root():
    files = [
        _file("Plaene/Pakete.zip", "z"),
        _in_archive("Plaene/Pakete.zip › inside/Plan.pdf", "p", "Plaene/Pakete.zip"),
    ]
    series_list = [SimpleNamespace(rel_path="Fotos Ä", count=3, pattern="b_#.jpg")]
    data = _data_of_page(_dossier(folder_path="C:\\p", files=files, series_list=series_list))
    assert data == {
        "file:///C:/p/Plaene/Pakete.zip": "p/Plaene/Pakete.zip",
        "file:///C:/p/Fotos%20%C3%84": "p/Fotos%20%C3%84",
    }


def test_page_without_files_carries_empty_paths_and_no_script_text_breaks_out():
    assert _data_of_page(_dossier()) == {}
    page = _dossier(folder_path="C:/</script>", files=[_file("a.pdf", "1")])
    assert page.count("</script>") == 1


# --- Language ---------------------------------------------------------------------------------


def test_web_pages_en():
    wording.use("en")
    page = _start(tiles=[_tile(line=web_pages.case_text(2))])
    for word in ("Störungen", "Vorgänge", "Zurück", "Allgemein"):
        assert word not in page
    assert wording.text("web.start_page.faults") in page
    assert '<html lang="en">' in page
    general = web_pages.general_page(names=NAMES, units=[])
    for word in ("Zurück", "Allgemein", "Volltext"):
        assert word not in general


def test_web_page_lang_of_a_country_variant_has_a_hyphen():
    """The language code `en_gb` is `en-GB` in HTML, the form a browser understands."""
    wording.use("en_gb")
    page = _start(tiles=[_tile(line=web_pages.case_text(2))])
    assert '<html lang="en-GB">' in page


def test_general_page_name_independent_of_title():
    """The file name of the page "Allgemein" comes from the source, not from the page title."""
    wording.use("en")
    page = web_pages.general_page(names=NAMES, units=[])
    assert f"<title>{wording.text('web.general.title')}</title>" in page
    assert wording.text("web.general.title") != "Allgemein"
    assert web_pages.page_name("Allgemein") == "Allgemein.html"


def test_contradictions_found_in_both_languages():
    """Box "Widersprüche": writer (`parties_ai`) and finder take the same key."""
    for language in ("de", "en"):
        wording.use(language)
        title = wording.text("parties.contradictions")
        parties = f"# x\n\n> [!warning] {title}\n> - a\n"
        assert web_pages._contradiction_title(parties) == title
