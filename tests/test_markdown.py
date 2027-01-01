"""Tests of `render.markdown`: the page of a dossier as HTML."""

from vbkb.render import markdown


def test_markdown_escapes_everything():
    result = markdown.markdown_html("<script>alert(1)</script> & `<i>`\n\n- <u>x</u>")
    assert "<script>" not in result
    assert "<u>" not in result
    assert "&lt;script&gt;" in result
    assert "<code>&lt;i&gt;</code>" in result


def test_markdown_shows_a_numeric_character_reference_as_its_character():
    assert markdown.markdown_html("&#42;x&#42; `&#42;`") == (
        "<p>&#42;x&#42; <code>&amp;#42;</code></p>"
    )


def test_markdown_nested_list_and_headings():
    """Two spaces of indent stay flat as in the recording;
    before, a nested list was expected."""
    result = markdown.markdown_html("## Titel\n\n- a\n  - b\n- c\n")
    assert "<h2>Titel</h2>" in result
    assert result.count("<ul>") == 1
    assert result.count("</ul>") == 1
    assert "<li>a</li>\n<li>b</li>\n<li>c</li>" in result


# --- Shape of the recording ------------------------------------------------------------------
#
# Model is the golden master output (lines 44–200 of the page
# from lines 19–167 of `_Project.md`); the examples here are neutral, the shape is the same.

BOX_MD = (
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
BOX_HTML = (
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

LIST_MD = (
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
LIST_HTML = (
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
    assert markdown.markdown_html(BOX_MD) == BOX_HTML


def test_indented_items_flat_and_number_as_own_list():
    """Items with two spaces of indent in the same flat list; "- 1. …" becomes
    `<li><ol>…</ol></li>`, from 2 on with `start` — like golden master 159–191."""
    assert markdown.markdown_html(LIST_MD) == LIST_HTML


def test_quote_without_box_stays_its_own_block():
    result = markdown.markdown_html("> erst\n\n> zweit\n")
    assert result.count("<blockquote>") == 2
    assert "<blockquote>\n<p>erst</p>\n</blockquote>" in result


def test_four_spaces_of_indent_stay_nested():
    """Only two spaces of indent stay flat; from four a sublist appears (like the implementation
    of the recording)."""
    result = markdown.markdown_html("- a\n    - b\n- c\n")
    assert result == "<ul>\n<li>a\n<ul>\n<li>b</li>\n</ul>\n</li>\n<li>c</li>\n</ul>"


# --- Lists across blank lines ---------------------------------------------------------------
#
# Model is golden master lines 210–228 of the page from `_Project.md` 168–179:
# a blank line between two items does not end the list; the item right before it and the one
# right after it appear as `<li>\n<p>…</p>\n</li>`.

LOOSE_LIST_MD = (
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
LOOSE_LIST_HTML = (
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
    assert markdown.markdown_html(LOOSE_LIST_MD) == LOOSE_LIST_HTML


def test_blank_line_before_paragraph_ends_list_without_paragraph_in_item():
    result = markdown.markdown_html("- a\n- b\n\nText.\n\n- c\n")
    assert result == "<ul>\n<li>a</li>\n<li>b</li>\n</ul>\n<p>Text.</p>\n<ul>\n<li>c</li>\n</ul>"


def test_several_blank_lines_between_items_and_item_between_two_blank_lines():
    result = markdown.markdown_html("- a\n\n\n- b\n\n- c\n- d\n\n")
    assert result == (
        "<ul>\n"
        "<li>\n<p>a</p>\n</li>\n"
        "<li>\n<p>b</p>\n</li>\n"
        "<li>\n<p>c</p>\n</li>\n"
        "<li>d</li>\n"
        "</ul>"
    )
