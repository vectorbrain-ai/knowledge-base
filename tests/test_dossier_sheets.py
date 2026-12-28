"""Tests for `storage.dossier_sheets`: dossier and unit folders, sheets, head of the page."""

import os
import re
from pathlib import Path

import pytest

from tests.environment import access
from vbkb.base import files, rel_path_text
from vbkb.storage import dossier_key, dossier_parts, dossier_sheets, human_task

PLACEHOLDER = "%%Placeholder text.%%"


def _memory(tmp_path) -> Path:
    memory = tmp_path / "memory"
    memory.mkdir()
    return memory


def _content(folder: Path) -> dict[str, bytes | None]:
    return {
        p.relative_to(folder).as_posix(): (p.read_bytes() if p.is_file() else None)
        for p in sorted(folder.rglob("*"))
    }


# --- Dossier folder ----------------------------------------------------------------------------


def test_create_dossier_also_without_type_folder(tmp_path):
    memory = _memory(tmp_path)
    dossier = dossier_sheets.dossier_create(memory / "Projekte", "4711 Musterhalle")
    assert dossier == memory / "Projekte" / "4711 Musterhalle"
    assert dossier.is_dir()
    assert dossier_sheets.dossier_create(memory / "Projekte", "4711 Musterhalle") == dossier


def test_create_dossier_without_memory_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        dossier_sheets.dossier_create(tmp_path / "rel_path" / "Projekte", "4711 Musterhalle")
    assert not (tmp_path / "rel_path").exists()


def test_dossier_with_bracket_name(tmp_path):
    memory = _memory(tmp_path)
    name = "6419 Lauben - Erneuerung des Nordflügels (Teil A)"
    dossier = dossier_sheets.dossier_create(memory / "Projekte", name)
    assert dossier.name == name
    dossier_sheets.write(dossier, dossier_sheets.DOCUMENT_INDEX, "# Dokumentindex\n")
    assert dossier_sheets.page(dossier) == memory / "Projekte" / name / "_Project.md"
    assert [p.name for p in (memory / "Projekte").iterdir()] == [name]


@pytest.mark.parametrize("name", ["", ".", "..", "a\\b", "a/b", " ", "x:"])
def test_dossier_name_is_checked(tmp_path, name):
    memory = _memory(tmp_path)
    with pytest.raises(ValueError):
        dossier_sheets.dossier(memory / "Projekte", name)
    with pytest.raises(ValueError):
        dossier_sheets.dossier_create(memory / "Projekte", name)
    assert list(memory.iterdir()) == []


def test_dossier_paths_flat(tmp_path):
    dossier = dossier_sheets.dossier(tmp_path / "Archiv", "4650 Altbau")
    assert dossier_sheets.page(dossier) == tmp_path / "Archiv" / "4650 Altbau" / "_Project.md"


def test_subfolder_with_placeholder(tmp_path):
    dossier = dossier_sheets.dossier_create(_memory(tmp_path) / "Projekte", "4711 Musterhalle")
    dossier_sheets.subfolder_create(
        dossier, ["Plaene", "Plaene/Schnitte", "Vertrag/Nachträge"], PLACEHOLDER
    )
    placeholder = (dossier / "Plaene" / "_Folder.md").read_bytes()
    assert _content(dossier) == {
        "Plaene": None,
        "Plaene/Schnitte": None,
        "Plaene/Schnitte/_Folder.md": placeholder,
        "Plaene/_Folder.md": placeholder,
        "Vertrag": None,
        "Vertrag/Nachträge": None,
        "Vertrag/Nachträge/_Folder.md": placeholder,
    }
    (dossier / "Plaene" / "_Folder.md").write_text("von Hand\n", encoding="utf-8")
    dossier_sheets.subfolder_create(dossier, ["Plaene"], PLACEHOLDER)
    assert (dossier / "Plaene" / "_Folder.md").read_text(encoding="utf-8") == "von Hand\n"


@pytest.mark.parametrize("rel_path", ["", ".", "..", "a/../b", "a//b", "/a", "C:\\a", "C:/a", "C:"])
def test_subfolder_paths_are_checked(tmp_path, rel_path):
    dossier = dossier_sheets.dossier_create(_memory(tmp_path) / "Projekte", "4711 Musterhalle")
    with pytest.raises(ValueError):
        dossier_sheets.subfolder_create(dossier, [rel_path], PLACEHOLDER)
    assert list(dossier.iterdir()) == []


def test_subfolder_names_forbidden_on_windows_are_cleaned_and_stay_different(tmp_path):
    """Linux allows them on the server. Each segment by itself, so that a folder keeps its name
    whatever lies in it."""
    dossier = dossier_sheets.dossier_create(_memory(tmp_path) / "Projekte", "4711 Musterhalle")
    names = ["A: 1", "A? 1", "A_ 1", "A\\ 1", "a:1", "...", " ", "Alt.", "ä" * 300]
    dossier_sheets.subfolder_create(dossier, [f"{name}/Plan" for name in names], PLACEHOLDER)

    created = {p.name for p in dossier.iterdir()}
    assert len(created) == len(names)
    assert "A_ 1" in created
    for name in created - {"A_ 1"}:
        assert re.fullmatch(r"[^<>:\"/\\|?*]* ~[0-9a-f]{8}", name)
        assert len(name.encode()) <= rel_path_text.NAME_MAX_BYTES
    assert all((folder / "Plan" / "_Folder.md").is_file() for folder in dossier.iterdir())
    assert dossier_sheets.unit(dossier, "A: 1/Plan").parent == dossier_sheets.unit(dossier, "A: 1")


@pytest.mark.parametrize("name", ["1. Plan (alt) [2]", " Alt", "Größe & Co~1", ".git", "a › b"])
def test_ordinary_folder_names_stay_as_they_are(tmp_path, name):
    assert dossier_sheets.unit(tmp_path, f"{name}/{name}") == tmp_path / name / name


def test_subfolder_without_dossier_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        dossier_sheets.subfolder_create(tmp_path / "missing", ["Plaene"], PLACEHOLDER)
    assert not (tmp_path / "missing").exists()


# --- Renaming and type change ------------------------------------------------------------------


def test_type_change_same_number_same_id(tmp_path):
    memory = _memory(tmp_path)
    dossier = dossier_sheets.dossier_create(memory / "Projekte", "4711 Halle")
    human_task.template_create(dossier, "4711", "Halle", "Notizen")
    (dossier / "_Notes.md").write_text("Meine Notiz\n", encoding="utf-8")
    dossier_key.write(
        dossier,
        dossier_key.Key(
            dossier_id="000000000001",
            number="4711",
            type="Projekt",
            path=Path("P:\\Projekte\\4711 Halle"),
            folder_name="4711 Halle",
            folder_identifier=None,
        ),
    )
    dossier_parts.change(
        dossier, lambda _: dossier_parts.Change(parts={"key_figures": {"location": "Halle"}})
    )
    beforehand = _content(dossier)

    new = dossier_sheets.dossier(memory / "Archiv", "4711 Halle")
    dossier_sheets.rename(dossier, new)

    assert not dossier.exists()
    assert _content(new) == beforehand
    assert dossier_key.read(new).dossier_id == "000000000001"
    assert list((memory / "Projekte").iterdir()) == []


def test_rename_never_overwrites(tmp_path):
    memory = _memory(tmp_path)
    old = dossier_sheets.dossier_create(memory / "Projekte", "4711 Halle")
    target = dossier_sheets.dossier_create(memory / "Projekte", "4711 Halle Nord")
    (target / "x.txt").write_text("stays", encoding="utf-8")
    with pytest.raises(FileExistsError):
        dossier_sheets.rename(old, target)
    empty = dossier_sheets.dossier_create(memory / "Projekte", "empty")
    with pytest.raises(FileExistsError):
        dossier_sheets.rename(old, empty)
    assert old.is_dir() and (target / "x.txt").read_text(encoding="utf-8") == "stays"


# --- Units -------------------------------------------------------------------------------------


def test_folder_name_unit_without_dossier(tmp_path):
    root = _memory(tmp_path) / "Allgemein"
    first = dossier_sheets.free_folder_create(root, "Technik – Maschinen")
    secondary = dossier_sheets.free_folder_create(root, "Archiv 2022/Vorlagen")
    third = dossier_sheets.free_folder_create(root, "Archiv 2023/Vorlagen")
    assert first == root / "Technik – Maschinen"
    assert secondary == root / "Archiv 2022" / "Vorlagen"
    assert third == root / "Archiv 2023" / "Vorlagen"
    assert not (root / "Vorlagen").exists()
    assert all(p.is_dir() for p in (first, secondary, third))


def test_unit_in_run_only_text_without_dossier(tmp_path):
    root = _memory(tmp_path) / "Allgemein"
    unit = dossier_sheets.free_folder_create(root, "Geräte")
    dossier_sheets.write(unit, dossier_sheets.DOCUMENT_INDEX, "# Dokumentindex — Geräte\n")
    dossier_sheets.free_folder_create(root, "Geräte")
    assert _content(unit) == {"_Document_Index.md": "# Dokumentindex — Geräte\n".encode()}


@pytest.mark.parametrize("rel_path", ["", "..", "a/../b", "/a", "C:\\a", "a//b"])
def test_unit_paths_are_checked(tmp_path, rel_path):
    root = _memory(tmp_path) / "Allgemein"
    with pytest.raises(ValueError):
        dossier_sheets.unit(root, rel_path)
    assert not root.exists()


@pytest.mark.parametrize("name", ["Alt.", "Alt "])
@pytest.mark.parametrize("both", [False, True], ids=["other", "both"])
def test_free_folder_lies_in_a_dossier_only_if_its_path_leads_there(tmp_path, name, both):
    """Windows drops the end of the name when it opens the folder, even with both there."""
    root = tmp_path / "Projekt"
    (root / "Alt").mkdir(parents=True)
    if both:
        os.mkdir(f"{files.long(root)}{os.sep}{name}")
    reachable = both and not files.WINDOWS
    expected = root / name if reachable else dossier_sheets.unit(root, name)
    assert dossier_sheets.free_folder(root, name) == expected
    assert dossier_sheets.free_folder_remove(root, name) is reachable
    assert (root / "Alt").is_dir()


def test_empty_subfolder_goes_only_under_its_own_name(tmp_path):
    """A subfolder `Alt.` from a Linux computer is not `Alt` for Windows."""
    (tmp_path / "Alt").mkdir()
    os.mkdir(f"{files.long(tmp_path)}{os.sep}Alt.")
    dossier_sheets.empty_subfolder_remove(tmp_path, lambda name: name == "Alt.", [])
    assert "Alt" in os.listdir(tmp_path)


def test_unit_without_memory_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        dossier_sheets.free_folder_create(tmp_path / "rel_path" / "Allgemein", "Geräte")
    assert not (tmp_path / "rel_path").exists()


# --- Writing and deleting sheets ---------------------------------------------------------------


def _dossier(tmp_path) -> Path:
    return dossier_sheets.dossier_create(_memory(tmp_path) / "Projekte", "4711 Musterhalle")


def test_create_page_is_exclusive(tmp_path):
    dossier = _dossier(tmp_path)
    skeleton = (
        "---\ntype: X\n---\n\n"
        "%% Noch nicht aufbereitet — die KI hat diese Akte noch nicht gefüllt. %%\n"
    )
    assert dossier_sheets.page_create(dossier, skeleton) is True
    assert dossier_sheets.page_create(dossier, "anders\n") is False
    assert dossier_sheets.page(dossier).read_text(encoding="utf-8") == skeleton


def test_writes_and_overwrites_sidecar(tmp_path):
    dossier = _dossier(tmp_path)
    name = "_Logs_and_Images.md"
    first = "# Liste\n\n## Ortsfotos\n- Bild 1.jpg\n"
    secondary = "# Liste\n\n## Ortsfotos\n- Bild 1.jpg\n- Bild 2.jpg\n"
    assert dossier_sheets.write(dossier, name, first) is True
    assert dossier_sheets.write(dossier, name, secondary) is True
    text = (dossier / name).read_text(encoding="utf-8")
    assert text == secondary
    assert text.count("## Ortsfotos") == 1


def test_empties_stale_sidecar_when_nothing_is_left(tmp_path):
    dossier = _dossier(tmp_path)
    name = "_Logs_and_Images.md"
    dossier_sheets.write(dossier, name, "# Liste\n- Bild 1.jpg\n")
    empty = "# Liste\n\nKeine Prüfberichte oder Ortsfotos in diesem Vorgang.\n"
    dossier_sheets.write(dossier, name, empty)
    assert (dossier / name).read_text(encoding="utf-8") == empty


def test_same_text_is_not_rewritten(tmp_path):
    dossier = _dossier(tmp_path)
    dossier_sheets.write(dossier, dossier_sheets.WEB_PAGE, "<html></html>\n")
    time = (dossier / "_Project.html").stat().st_mtime_ns
    assert dossier_sheets.write(dossier, dossier_sheets.WEB_PAGE, "<html></html>\n") is False
    assert (dossier / "_Project.html").stat().st_mtime_ns == time


@pytest.mark.parametrize(
    "sheet",
    ["_Notes.md", "further.md", "_Folder.md", "x.md", "_x.txt", "_Parts/state.json", "_a\\b.md"],
)
def test_writes_only_machine_sheets(tmp_path, sheet):
    dossier = _dossier(tmp_path)
    with pytest.raises(ValueError):
        dossier_sheets.write(dossier, sheet, "x")
    with pytest.raises(ValueError):
        dossier_sheets.delete(dossier, sheet)
    assert list(dossier.iterdir()) == []


def test_writing_without_dossier_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        dossier_sheets.write(tmp_path / "missing", dossier_sheets.DOCUMENT_INDEX, "x")
    assert not (tmp_path / "missing").exists()


def test_whole_case_excluded_afterwards(tmp_path):
    dossier = _dossier(tmp_path)
    for sheet in dossier_sheets.SHEETS:
        dossier_sheets.write(dossier, sheet, f"{sheet}\n")
    dossier_sheets.write(dossier, "_Logs_and_Images.md", "Liste\n")
    human_task.template_create(dossier, "4711", "Musterhalle", "Notizen")
    dossier_parts.state_create(
        dossier,
        {"type": "Projekt", "num": "4711", "name": "Musterhalle", "folder_path": "P:\\4711"},
    )

    for sheet in (
        dossier_sheets.DOCUMENT_INDEX,
        dossier_sheets.WEB_PAGE,
        "_Logs_and_Images.md",
    ):
        assert dossier_sheets.delete(dossier, sheet) is True
    assert dossier_sheets.delete(dossier, dossier_sheets.DOCUMENT_INDEX) is False

    assert sorted(_content(dossier)) == [
        "_Notes.md",
        "_Parties.md",
        "_Parts",
        "_Parts/.lock",
        "_Parts/state.json",
        "_Project.md",
    ]


@pytest.mark.skipif(
    os.name != "nt", reason="unter Linux sperrt ein geöffnetes Programm keine Datei"
)
def test_locked_sheet_raises(tmp_path):
    dossier = _dossier(tmp_path)
    dossier_sheets.write(dossier, dossier_sheets.DOCUMENT_INDEX, "alt\n")
    with access.locked(dossier / "_Document_Index.md"):
        with pytest.raises(OSError):
            dossier_sheets.write(dossier, dossier_sheets.DOCUMENT_INDEX, "neu\n")
        with pytest.raises(OSError):
            dossier_sheets.delete(dossier, dossier_sheets.DOCUMENT_INDEX)
    assert (dossier / "_Document_Index.md").read_text(encoding="utf-8") == "alt\n"


# --- Reading the head of the page --------------------------------------------------------------


PAGE = """---
case_type: Technik
num: "6411"
name: "Nordwiek - \\"Hofweg\\""
teilnehmer: ""
folder_path: 'C:\\Users\\x\\6411 Nordwiek''s Hof'
incorporated_until: null
empty:
count_documents: 547
tags: [company, case]
  eingerueckt: nein
ohne Doppelpunkt
---

# 6411 — Nordwiek
to: dem Kopf
"""


def test_field_type_is_written_on_create_and_read_in_the_overview(tmp_path):
    dossier = _dossier(tmp_path)
    dossier_sheets.page_create(dossier, PAGE)
    assert dossier_sheets.header_read(dossier) == {
        "case_type": "Technik",
        "num": "6411",
        "name": 'Nordwiek - "Hofweg"',
        "teilnehmer": "",
        "folder_path": "C:\\Users\\x\\6411 Nordwiek's Hof",
        "incorporated_until": None,
        "empty": None,
        "count_documents": "547",
        "tags": ["company", "case"],
    }


@pytest.mark.parametrize(
    "text",
    ["# ohne Kopf\n", "---\ntype: X\n", "", "\n---\ntype: X\n---\n"],
    ids=["without", "not_closed", "empty", "not_top"],
)
def test_without_head_empty(tmp_path, text):
    dossier = _dossier(tmp_path)
    dossier_sheets.page_create(dossier, text)
    assert dossier_sheets.header_read(dossier) == {}


def test_head_without_page_is_none(tmp_path):
    assert dossier_sheets.header_read(_dossier(tmp_path)) is None


def test_head_from_the_record(tmp_path):
    dossier = _dossier(tmp_path)
    text = (
        '---\nProjekt_oder_Angebot: Projekt\nnum: "6411"\nname: "Nordwiek - Umgestaltung '
        "Hofweg\"\nfolder_path: 'C:\\Users\\worker\\6411 Nordwiek'\nincorporated_until: null\n"
        "count_documents: 547\ntags: [company, case]\n---\n"
    )
    dossier_sheets.page_create(dossier, text)
    header = dossier_sheets.header_read(dossier)
    assert header["Projekt_oder_Angebot"] == "Projekt"
    assert header["name"] == "Nordwiek - Umgestaltung Hofweg"
    assert header["folder_path"] == "C:\\Users\\worker\\6411 Nordwiek"


# --- Removing a unit ---------------------------------------------------------------------------


def test_remove_unit_deletes_folder_and_empty_intermediate_folders(tmp_path):
    root = _memory(tmp_path) / "Allgemein"
    first = dossier_sheets.free_folder_create(root, "Archiv 2022/Vorlagen")
    dossier_sheets.write(first, dossier_sheets.DOCUMENT_INDEX, "Index\n")
    dossier_sheets.free_folder_create(root, "Archiv 2023/Vorlagen")
    dossier_sheets.free_folder_create(root, "Archiv 2023/Muster")

    assert dossier_sheets.free_folder_remove(root, "Archiv 2022/Vorlagen") is True
    assert dossier_sheets.free_folder_remove(root, "Archiv 2023/Vorlagen") is True

    assert not (root / "Archiv 2022").exists()
    assert [p.name for p in (root / "Archiv 2023").iterdir()] == ["Muster"]


def test_remove_unit_leaves_the_root(tmp_path):
    root = _memory(tmp_path) / "Allgemein"
    dossier_sheets.free_folder_create(root, "Technik")

    assert dossier_sheets.free_folder_remove(root, "Technik") is True

    assert root.is_dir()
    assert dossier_sheets.free_folder_remove(root, "Technik") is False


@pytest.mark.parametrize("rel_path", ["", "..", "a/../b", "C:\\a"])
def test_remove_unit_checks_the_path(tmp_path, rel_path):
    root = _memory(tmp_path) / "Allgemein"
    root.mkdir()

    with pytest.raises(ValueError):
        dossier_sheets.free_folder_remove(root, rel_path)


# --- Removing empty subfolders -----------------------------------------------------------------


def _dossier_with_subfolders(tmp_path, *rel_paths: str) -> Path:
    dossier = dossier_sheets.dossier_create(_memory(tmp_path) / "Projekte", "1001 Halle")
    dossier_sheets.subfolder_create(dossier, rel_paths, PLACEHOLDER)
    return dossier


def test_empty_subfolders_go_when_given_up(tmp_path):
    dossier = _dossier_with_subfolders(tmp_path, "Privat", "Privat/Tief", "Plaene")

    remove = dossier_sheets.empty_subfolder_remove(
        dossier, lambda rel_path: rel_path.split("/")[0] == "Privat", [PLACEHOLDER]
    )

    assert remove == ("Privat/Tief", "Privat")
    assert not (dossier / "Privat").exists()
    assert (dossier / "Plaene").is_dir()


def test_subfolders_without_task_stay(tmp_path):
    dossier = _dossier_with_subfolders(tmp_path, "Plaene")

    assert dossier_sheets.empty_subfolder_remove(dossier, lambda _: False, [PLACEHOLDER]) == ()

    assert (dossier / "Plaene" / human_task.PLACEHOLDER).is_file()


def test_what_a_person_put_in_stays(tmp_path):
    dossier = _dossier_with_subfolders(tmp_path, "Privat", "Fremd", "Geaendert")
    (dossier / "Privat" / "Eigene Datei.md").write_text("Text\n", encoding="utf-8")
    (dossier / "Geaendert" / human_task.PLACEHOLDER).write_text("Mein Text\n", encoding="utf-8")

    remove = dossier_sheets.empty_subfolder_remove(dossier, lambda _: True, [PLACEHOLDER])

    assert remove == ("Fremd",)
    assert (dossier / "Privat" / "Eigene Datei.md").is_file()
    assert (dossier / "Geaendert" / human_task.PLACEHOLDER).read_text(encoding="utf-8") == (
        "Mein Text\n"
    )


def test_parts_are_never_entered(tmp_path):
    dossier = _dossier_with_subfolders(tmp_path, "Plaene")
    parts = dossier_parts.parts_folder(dossier)
    (parts / "empty").mkdir(parents=True)

    dossier_sheets.empty_subfolder_remove(dossier, lambda _: True, [PLACEHOLDER])

    assert (parts / "empty").is_dir()
