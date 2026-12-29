"""Tests for `storage.web_folder`: pages, `_state.js`, `_Dossier_Structure.json`,
`_Folder_Directory.txt`.

Everything lives in the memory; the folder of the memory is never created here (otherwise the
next start check would take it for reachable). Writing is atomic; other modules compute the
contents, here it is about place, form and behavior when writing.
"""

import json
import re
from datetime import date
from pathlib import Path

import pytest

from tests.environment import places
from vbkb.storage import web_folder

STATE = {
    "time": "2026-07-03T07:45:00",
    "time_text": "Freitag, 3.7., 07:45 Uhr",
    "alarm_min": 30,
    "incident": [],
}
HEADER_LINE = (
    "# Folder directory: type<TAB>path relative to the drive of the type "
    "(folders only, down to the recognized case)"
)


@pytest.fixture
def memory(tmp_path: Path) -> Path:
    folder = tmp_path / "Gedaechtnis"
    folder.mkdir()
    return folder


@pytest.fixture
def web(memory: Path) -> Path:
    folder = memory / "Web"
    folder.mkdir()
    return folder


def _names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir())


def _state_read(web: Path) -> dict:
    """Reads `_state.js` like the start page: evaluate the line `window.<NAME> = {…};`."""
    text = (web / "_state.js").read_bytes().decode("utf-8")
    hit = re.fullmatch(r"window\.VBKB_STATE = (.*);\n", text)
    assert hit, text
    return json.loads(hit[1])


# --- Create the web folder ------------------------------------------------------------------


def test_web_folder_is_created_in_existing_memory(memory):
    web = memory / "Web"
    web_folder.web_create(web)
    assert web.is_dir()
    web_folder.web_create(web)
    assert web.is_dir()


def test_nothing_is_created_without_memory(tmp_path):
    web = tmp_path / "Gedaechtnis" / "Web"
    with pytest.raises(FileNotFoundError):
        web_folder.web_create(web)
    assert not (tmp_path / "Gedaechtnis").exists()


@pytest.mark.parametrize(
    "write",
    [
        lambda web, memory: web_folder.state_write(web, STATE),
        lambda web, memory: web_folder.page_write(web, "index.html", "<html></html>"),
        lambda web, memory: web_folder.dossier_structure_write(memory, {"header": {}}),
        lambda web, memory: web_folder.folder_directory_write(memory, [], []),
        lambda web, memory: web_folder.customization_write(memory, "# Anpassung\n"),
    ],
)
def test_writing_without_memory_creates_no_folder(tmp_path, write):
    memory = tmp_path / "Gedaechtnis"
    with pytest.raises(FileNotFoundError):
        write(memory / "Web", memory)
    assert not memory.exists()


# --- Pages ----------------------------------------------------------------------------------


def test_page_lies_under_its_name_in_web_folder(web):
    assert web_folder.page_write(web, "index.html", "<p>Start</p>\n") is True
    assert (web / "index.html").read_bytes() == b"<p>Start</p>\n"
    assert _names(web) == ["index.html"]


def test_page_written_only_when_text_changes(web):
    web_folder.page_write(web, "Projekte.html", "<p>eins</p>")
    stamp = (web / "Projekte.html").stat().st_mtime_ns
    assert web_folder.page_write(web, "Projekte.html", "<p>eins</p>") is False
    assert (web / "Projekte.html").stat().st_mtime_ns == stamp
    assert web_folder.page_write(web, "Projekte.html", "<p>zwei</p>") is True
    assert (web / "Projekte.html").read_bytes() == b"<p>zwei</p>"


def test_page_with_umlauts_and_replacement_chars_is_utf8(web):
    web_folder.page_write(web, "index.html", "Größe a\udc80b")
    assert (web / "index.html").read_bytes().decode("utf-8") == "Größe a\\udc80b"


@pytest.mark.parametrize(
    "name",
    ["", "index", "index.htm", "../index.html", "a/b.html", "a\\b.html", ".html", "_state.js"],
)
def test_invalid_page_name_is_value_error(web, name):
    with pytest.raises(ValueError):
        web_folder.page_write(web, name, "x")
    assert _names(web) == []


@pytest.mark.parametrize(
    "name",
    ["index.html", "Allgemein.html", "Activity.html", "AI-Quota.html", "Ü Seite.html"],
)
def test_fixed_and_free_page_names_are_accepted(web, name):
    assert web_folder.page_write(web, name, "x") is True


def test_page_remove(web):
    web_folder.page_write(web, "Alt.html", "x")
    assert web_folder.page_remove(web, "Alt.html") is True
    assert web_folder.page_remove(web, "Alt.html") is False
    assert _names(web) == []


# --- `_state.js` ----------------------------------------------------------------------------


def test_state_is_one_line_of_javascript_with_fixed_name(web):
    web_folder.state_write(web, STATE)
    text = (web / "_state.js").read_bytes().decode("utf-8")
    assert text.startswith("window.VBKB_STATE = {")
    assert text.endswith("};\n")
    assert text.count("\n") == 1
    assert _state_read(web) == STATE


def test_state_is_compact_as_in_the_data_formats(web):
    web_folder.state_write(web, {"time": "2026-12-07T08:15:09", "alarm_min": 30})
    text = (web / "_state.js").read_bytes().decode("utf-8")
    assert text == 'window.VBKB_STATE = {"time":"2026-12-07T08:15:09","alarm_min":30};\n'


def test_state_with_special_chars_stays_valid_and_arrives_unchanged(web):
    name = 'Ordner </script><script>alert(1)</script> "zitiert" & Größe\nzweite Zeile'
    content = dict(STATE, incident=[{"text": name, "fix": False}])
    web_folder.state_write(web, content)
    raw = (web / "_state.js").read_bytes().decode("utf-8")
    assert raw.count("\n") == 1
    assert "</script>" not in raw
    assert "<" not in raw and ">" not in raw
    assert "Größe" in raw
    assert "\\u00" not in raw.replace("\\u003c", "").replace("\\u003e", "").replace("\\u0026", "")
    assert _state_read(web) == content


def test_state_with_unicode_line_separators_stays_one_line(web):
    content = {"incident": [{"text": "a\u2028b\u2029c", "fix": True}]}
    web_folder.state_write(web, content)
    raw = (web / "_state.js").read_bytes().decode("utf-8")
    assert "\u2028" not in raw and "\u2029" not in raw
    assert _state_read(web) == content


def test_state_with_lone_surrogate_does_not_fail(web):
    content = {"incident": [{"text": "C:\\Ablage\\a\udc80b", "fix": False}]}
    web_folder.state_write(web, content)
    data = (web / "_state.js").read_bytes()
    data.decode("utf-8")  # valid UTF-8
    assert _state_read(web) == content
    assert _names(web) == ["_state.js"]


def test_state_reads_back_what_was_written(web):
    assert web_folder.state_read(web) is None
    content = {"time": "2026-12-07T08:15:09", "incident": [{"text": "</script>\u2028\udc80;"}]}
    web_folder.state_write(web, content)
    assert web_folder.state_read(web) == content


@pytest.mark.parametrize(
    "text", ["", "window.VBKB_STATE = {broken;\n", "window.VBKB_STATE = [];\n", "null"]
)
def test_state_that_is_not_as_written_is_value_error(web, text):
    (web / "_state.js").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        web_folder.state_read(web)


def test_state_is_always_replaced_whole(web):
    web_folder.state_write(web, {"time": "old", "incident": [{"text": "x"}]})
    web_folder.state_write(web, {"time": "new"})
    assert _state_read(web) == {"time": "new"}


def test_held_file_reports_error_and_leaves_no_temp_file(web, monkeypatch):
    web_folder.state_write(web, {"time": "old"})
    beforehand = (web / "_state.js").read_bytes()
    places.feed(monkeypatch, "os.replace", error=PermissionError("in Benutzung"), permanent=True)
    monkeypatch.setattr("vbkb.base.clock.sleep", lambda s: None)
    with pytest.raises(PermissionError):
        web_folder.state_write(web, {"time": "new"})
    assert (web / "_state.js").read_bytes() == beforehand
    assert _names(web) == ["_state.js"]


# --- `_Dossier_Structure.json` --------------------------------------------------------------------

STRUCTURE = {
    "header": {"file": "header.json", "fields": [{"name": "status", "type": "text"}]},
    "snippet": [{"file": "key_figures.json", "section": "Eckdaten", "fields": []}],
    "value_lists": {"roles": ["Auftraggeber", "Planer"]},
    "hint": "Die Schnipsel liegen je Akte im Ordner _Parts",
}


def test_dossier_structure_lies_at_top_of_memory_as_json(memory):
    assert web_folder.dossier_structure_write(memory, STRUCTURE) is True
    location = memory / "_Dossier_Structure.json"
    assert json.loads(location.read_bytes().decode("utf-8")) == STRUCTURE
    assert _names(memory) == ["_Dossier_Structure.json"]


def test_dossier_structure_written_only_when_content_changed(memory):
    web_folder.dossier_structure_write(memory, STRUCTURE)
    location = memory / "_Dossier_Structure.json"
    stamp = location.stat().st_mtime_ns
    assert web_folder.dossier_structure_write(memory, dict(STRUCTURE)) is False
    assert location.stat().st_mtime_ns == stamp
    new = dict(STRUCTURE, hint="anderer Hinweis")
    assert web_folder.dossier_structure_write(memory, new) is True
    assert json.loads(location.read_bytes().decode("utf-8"))["hint"] == "anderer Hinweis"


def test_broken_dossier_structure_is_replaced(memory):
    (memory / "_Dossier_Structure.json").write_text("{kein json", encoding="utf-8")
    assert web_folder.dossier_structure_write(memory, STRUCTURE) is True
    assert json.loads((memory / "_Dossier_Structure.json").read_bytes()) == STRUCTURE


def test_dossier_structure_is_read_as_written(memory):
    assert web_folder.dossier_structure_read(memory) is None
    web_folder.dossier_structure_write(memory, STRUCTURE)
    assert web_folder.dossier_structure_read(memory) == STRUCTURE


@pytest.mark.parametrize("content", [b"{kein json", b"\xff", b"[]", b"null"])
def test_unusable_dossier_structure_reads_as_none(memory, content):
    (memory / "_Dossier_Structure.json").write_bytes(content)
    assert web_folder.dossier_structure_read(memory) is None


def test_dossier_structure_keeps_umlauts_verbatim(memory):
    web_folder.dossier_structure_write(memory, {"hint": "Größe"})
    assert "Größe" in (memory / "_Dossier_Structure.json").read_bytes().decode("utf-8")


# --- `_Folder_Directory.txt` ----------------------------------------------------------------

VOLUMES = [("Projekt", "P:\\Projekte"), ("Angebot", "P:\\Angebote")]


def test_folder_directory_has_header_volumes_and_entries(memory):
    entries = [
        ("Projekt", "101 Muster"),
        ("Projekt", "Ablage"),
        ("Projekt", "Ablage/Kunde X"),
        ("Angebot", "Archiv 2019/150 Alt"),
    ]
    assert web_folder.folder_directory_write(memory, VOLUMES, entries) is True
    text = (memory / "_Folder_Directory.txt").read_bytes().decode("utf-8")
    assert text == (
        HEADER_LINE + "\n"
        "# Projekt\tP:\\Projekte\n"
        "# Angebot\tP:\\Angebote\n"
        "Projekt\t101 Muster\n"
        "Projekt\tAblage\n"
        "Projekt\tAblage/Kunde X\n"
        "Angebot\tArchiv 2019/150 Alt\n"
    )


def test_folder_directory_without_entries_has_only_header_and_volumes(memory):
    web_folder.folder_directory_write(memory, VOLUMES[:1], [])
    text = (memory / "_Folder_Directory.txt").read_bytes().decode("utf-8")
    assert text == HEADER_LINE + "\n# Projekt\tP:\\Projekte\n"


def test_folder_directory_goes_straight_to_memory_without_local_copy(tmp_path, memory):
    web_folder.folder_directory_write(memory, VOLUMES, [("Projekt", "101 Muster")])
    assert _names(memory) == ["_Folder_Directory.txt"]
    assert _names(tmp_path) == ["Gedaechtnis"]


def test_folder_directory_written_only_when_content_changed(memory):
    entries = [("Projekt", "101 Muster")]
    web_folder.folder_directory_write(memory, VOLUMES, entries)
    location = memory / "_Folder_Directory.txt"
    stamp = location.stat().st_mtime_ns
    assert web_folder.folder_directory_write(memory, VOLUMES, entries) is False
    assert location.stat().st_mtime_ns == stamp
    assert (
        web_folder.folder_directory_write(memory, VOLUMES, [*entries, ("Projekt", "102 Neu")])
        is True
    )


def test_folder_directory_umlauts_as_utf8(memory):
    web_folder.folder_directory_write(memory, [], [("Projekt", "6405 Küste – Größe")])
    text = (memory / "_Folder_Directory.txt").read_bytes().decode("utf-8")
    assert "Projekt\t6405 Küste – Größe\n" in text


@pytest.mark.parametrize(
    "entry", [("Pro\tjekt", "a"), ("Projekt", "a\tb"), ("Projekt", "a\nb"), ("", "a"), ("P", "")]
)
def test_entry_with_tab_newline_or_empty_is_value_error(memory, entry):
    with pytest.raises(ValueError):
        web_folder.folder_directory_write(memory, [], [entry])
    assert _names(memory) == []


def test_volume_with_tab_is_value_error(memory):
    with pytest.raises(ValueError):
        web_folder.folder_directory_write(memory, [("Projekt", "P:\\a\tb")], [])
    assert _names(memory) == []


def test_folder_directory_remove(memory):
    web_folder.folder_directory_write(memory, VOLUMES, [])
    assert web_folder.folder_directory_remove(memory) is True
    assert web_folder.folder_directory_remove(memory) is False
    assert _names(memory) == []


def test_remove_touches_nothing_else(memory):
    web_folder.dossier_structure_write(memory, STRUCTURE)
    web_folder.folder_directory_write(memory, VOLUMES, [])
    web_folder.folder_directory_remove(memory)
    assert _names(memory) == ["_Dossier_Structure.json"]


def test_failed_replace_keeps_the_old_directory(memory, monkeypatch):
    web_folder.folder_directory_write(memory, VOLUMES, [("Projekt", "101 Muster")])
    location = memory / "_Folder_Directory.txt"
    beforehand = location.read_bytes()
    places.feed(monkeypatch, "os.replace", error=places.disk_full(), permanent=True)
    with pytest.raises(OSError):
        web_folder.folder_directory_write(memory, VOLUMES, [("Projekt", "102 Neu")])
    assert location.read_bytes() == beforehand
    assert _names(memory) == ["_Folder_Directory.txt"]


# --- Night reconcile: report and `_reconcile.js` --------------------------------------------

DAY = date(2026, 12, 11)


def test_reconcile_names_as_in_the_data_formats():
    assert web_folder.RECONCILE == "_reconcile.js"
    assert web_folder.reconcile_ref(DAY) == "Reconcile/Reconcile_2026-12-11.md"


def test_reconcile_writes_report_and_start_page_file(web):
    location = web_folder.reconcile_write(web, DAY, "# Abgleich Größe\n", "window.X = {};\n")

    assert location == web / "Reconcile" / "Reconcile_2026-12-11.md"
    assert location.read_bytes() == "# Abgleich Größe\n".encode()
    assert (web / "_reconcile.js").read_bytes() == b"window.X = {};\n"
    assert _names(web) == ["Reconcile", "_reconcile.js"]
    assert _names(web / "Reconcile") == ["Reconcile_2026-12-11.md"]


def test_second_reconcile_on_same_day_overwrites(web):
    web_folder.reconcile_write(web, DAY, "eins\n", "a\n")
    web_folder.reconcile_write(web, DAY, "zwei\n", "b\n")

    assert (web / "Reconcile" / "Reconcile_2026-12-11.md").read_bytes() == b"zwei\n"
    assert (web / "_reconcile.js").read_bytes() == b"b\n"
    assert _names(web / "Reconcile") == ["Reconcile_2026-12-11.md"]


def test_reconcile_without_web_folder_creates_nothing(memory):
    with pytest.raises(FileNotFoundError):
        web_folder.reconcile_write(memory / "Web", DAY, "x", "y")
    assert _names(memory) == []


def test_failed_reconcile_leaves_no_temp_file_and_keeps_the_old(web, monkeypatch):
    web_folder.reconcile_write(web, DAY, "alt\n", "alt\n")
    places.feed(monkeypatch, "os.replace", error=places.disk_full(), permanent=True)
    monkeypatch.setattr("vbkb.base.clock.sleep", lambda s: None)

    with pytest.raises(OSError):
        web_folder.reconcile_write(web, DAY, "neu\n", "neu\n")

    assert (web / "Reconcile" / "Reconcile_2026-12-11.md").read_bytes() == b"alt\n"
    assert (web / "_reconcile.js").read_bytes() == b"alt\n"
    assert _names(web / "Reconcile") == ["Reconcile_2026-12-11.md"]


def test_reconcile_read_returns_the_bytes_or_nothing(web):
    assert web_folder.reconcile_read(web) is None
    (web / "_reconcile.js").write_bytes(b"\xff\xfew\x00")
    assert web_folder.reconcile_read(web) == b"\xff\xfew\x00"


def test_reconcile_read_without_web_folder_returns_nothing(memory):
    assert web_folder.reconcile_read(memory / "Web") is None


def test_reports_keep_only_newest_and_only_the_pattern(web):
    """`reconcile.report_keep = 2`, three old ones and the new one: the new one and the
    youngest old one stay; foreign files and names that only resemble the pattern always stay."""
    folder = web / "Reconcile"
    folder.mkdir()
    foreign = [
        "Notiz.md",
        "reconcile_2026-01-01.md",
        "Reconcile_2026-01-01.md.bak",
        "Reconcile_2026-13-01.md",
        "Reconcile_2026-1-01.md",
        "Kopie Reconcile_2026-01-01.md",
    ]
    for name in foreign:
        (folder / name).write_text("foreign", encoding="utf-8")
    (folder / "Reconcile_2020-01-01.md").mkdir()
    for day in ("2026-12-08", "2026-12-09", "2026-12-10"):
        (folder / f"Reconcile_{day}.md").write_text(day, encoding="utf-8")
    web_folder.reconcile_write(web, DAY, "new", "new")

    remove = web_folder.reconcile_keep(web, 2)

    assert remove == ("Reconcile_2026-12-08.md", "Reconcile_2026-12-09.md")
    assert _names(folder) == sorted(
        [*foreign, "Reconcile_2020-01-01.md", "Reconcile_2026-12-10.md", "Reconcile_2026-12-11.md"]
    )


def test_reports_keep_without_folder_and_with_few(web):
    assert web_folder.reconcile_keep(web, 14) == ()
    web_folder.reconcile_write(web, DAY, "new", "new")
    assert web_folder.reconcile_keep(web, 14) == ()
    assert web_folder.reconcile_keep(web, 1) == ()
    assert _names(web / "Reconcile") == ["Reconcile_2026-12-11.md"]


@pytest.mark.parametrize("count", [0, -1])
def test_reports_keep_at_least_one(web, count):
    web_folder.reconcile_write(web, DAY, "new", "new")
    with pytest.raises(ValueError):
        web_folder.reconcile_keep(web, count)
    assert _names(web / "Reconcile") == ["Reconcile_2026-12-11.md"]


def test_customization_lies_at_top_of_memory_as_markdown(memory):
    assert web_folder.customization_write(memory, "# Anpassung\n\nGröße\n") is True
    location = memory / "_Customization.md"
    assert location.read_bytes().decode("utf-8") == "# Anpassung\n\nGröße\n"
    assert _names(memory) == ["_Customization.md"]


def test_customization_written_only_when_content_changed(memory):
    web_folder.customization_write(memory, "# Anpassung\n")
    location = memory / "_Customization.md"
    stamp = location.stat().st_mtime_ns
    assert web_folder.customization_write(memory, "# Anpassung\n") is False
    assert location.stat().st_mtime_ns == stamp
    assert web_folder.customization_write(memory, "# Anpassung\n\nneu\n") is True
    assert location.read_text(encoding="utf-8") == "# Anpassung\n\nneu\n"
