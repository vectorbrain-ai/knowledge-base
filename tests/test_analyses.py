"""Tests for `storage.analyses`: write full-text sheets into the dossier, read the head,
delete them.

Location (`<dossier>\\<subfolder>\\Analysis_<file>.md`), head and full text, placeholder for
unreadable files, atomic writing, and that only analyses with `type: deep_scan` are ever
deleted.
"""

import re
from datetime import datetime
from pathlib import Path

import pytest

from tests.environment import access, places
from vbkb.base import rel_path_text
from vbkb.storage import analyses

TIME = datetime(2026, 12, 7, 2, 14, 9)
HASH = "51a" + "0" * 58 + "0f"
DOSSIER = "4711 Musterhalle"


@pytest.fixture
def dossier(tmp_path: Path) -> Path:
    folder = tmp_path / DOSSIER
    (folder / "Vertrag").mkdir(parents=True)
    (folder / "8. Vertrag" / "Teil 2").mkdir(parents=True)
    return folder


def _labels(rel_path: str) -> dict[str, str]:
    """Title and source line, as `case_read` builds them from the catalog (German here)."""
    name = rel_path.replace("\\", "/").rpartition("/")[2]
    return {"title": f"Dokument – {name} ({DOSSIER})", "source_label": f"Quelle: `{rel_path}`"}


def _write(dossier: Path, rel_path: str = "Vertrag/Bauvertrag.pdf", **over_write) -> bool:
    facts = {
        **_labels(rel_path),
        "full_text_heading": "Volltext",
        "rel_path": rel_path,
        "kind": "text-pdf",
        "text_source": "pdftotext",
        "truncated": False,
        "scanned_at": TIME,
        "source_hash": HASH,
        "full_text": "Erste Zeile\nZweite Zeile",
    }
    facts.update(over_write)
    return analyses.write(dossier, **facts)


def _placeholder(dossier: Path, rel_path: str = "Vertrag/Bauvertrag.pdf", **over_write) -> bool:
    facts = {
        **_labels(rel_path),
        "rel_path": rel_path,
        "kind": "text-pdf",
        "scanned_at": TIME,
        "source_hash": HASH,
        "reason": "crashed",
        "sentence": "Diese Datei konnte nicht gelesen werden, deshalb gibt es von ihr keinen Text.",
    }
    facts.update(over_write)
    return analyses.placeholder_write(dossier, **facts)


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _without_tmp(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.rglob("*") if p.name.endswith(".tmp"))


# --- Location -------------------------------------------------------------------------------


def test_analysis_mirrors_the_subfolder(dossier):
    assert (
        analyses.path(dossier, "8. Vertrag/LV.pdf") == dossier / "8. Vertrag" / "Analysis_LV.pdf.md"
    )
    assert (
        analyses.path(dossier, "8. Vertrag/Teil 2/a.pdf")
        == dossier / "8. Vertrag" / "Teil 2" / "Analysis_a.pdf.md"
    )


def test_file_without_subfolder_lies_in_the_dossier_folder(dossier):
    assert analyses.path(dossier, "Brief.docx") == dossier / "Analysis_Brief.docx.md"


def test_same_name_two_extensions_two_analyses(dossier):
    _write(dossier, "8. Vertrag/LV.pdf", full_text="aus pdf")
    _write(dossier, "8. Vertrag/LV.docx", full_text="aus docx")
    folder = dossier / "8. Vertrag"
    assert sorted(p.name for p in folder.glob("Analysis_*")) == [
        "Analysis_LV.docx.md",
        "Analysis_LV.pdf.md",
    ]
    assert 'source: "8. Vertrag/LV.pdf"' in _text(folder / "Analysis_LV.pdf.md")
    assert 'source: "8. Vertrag/LV.docx"' in _text(folder / "Analysis_LV.docx.md")
    assert "aus pdf" in _text(folder / "Analysis_LV.pdf.md")


@pytest.mark.parametrize(
    "rel_path", ["", "..", "/x.pdf", "../x.pdf", "a/../x.pdf", "C:/x.pdf", "a//x.pdf", "a/"]
)
def test_path_outside_the_dossier_is_value_error(dossier, rel_path):
    with pytest.raises(ValueError):
        analyses.path(dossier, rel_path)


def test_sheet_of_a_member_lies_next_to_its_container(tmp_path):
    assert analyses.path(tmp_path, "x/a.zip › sub/b.pdf") == (
        tmp_path / "x" / "Analysis_a.zip › sub › b.pdf.md"
    )


@pytest.mark.parametrize("front", ["m.msg › ", ""])
def test_long_names_are_cut_and_stay_different(tmp_path, front):
    one = analyses.path(tmp_path, front + "ä" * 200 + "1.pdf")
    two = analyses.path(tmp_path, front + "ä" * 200 + "2.pdf")
    assert one != two
    assert len(one.name.encode()) <= rel_path_text.NAME_MAX_BYTES
    assert re.fullmatch(r"Analysis_.*ä ~[0-9a-f]{8}\.md", one.name)


def test_name_at_the_limit_stays_whole(tmp_path):
    name = "a" * (rel_path_text.NAME_MAX_BYTES - len("Analysis_.md"))
    assert analyses.path(tmp_path, name).name == f"Analysis_{name}.md"
    assert " ~" in analyses.path(tmp_path, name + "a").name


def test_cleaned_names_stay_different(tmp_path):
    names = {analyses.path(tmp_path, f"a.zip › b{sign}.pdf").name for sign in ":?_"}
    assert len(names) == 3
    assert "Analysis_a.zip › b_.pdf.md" in names
    assert not any(sign in name for name in names for sign in ":?")


@pytest.mark.parametrize("name", ["Plan: Halle?.pdf", 'a"b.pdf', "a\\b.pdf", "C:x.pdf"])
def test_name_forbidden_on_windows_gets_a_valid_sheet(dossier, name):
    """Linux allows such names on the file store."""
    rel_path = f"Vertrag/{name}"
    location = analyses.path(dossier, rel_path)
    assert location.parent == dossier / "Vertrag"
    assert re.fullmatch(r"Analysis_[^:?\"\\]+ ~[0-9a-f]{8}\.md", location.name)
    assert _write(dossier, rel_path) is True
    assert analyses.existing_one(dossier) == [analyses.Analysis(rel_path, location)]


@pytest.mark.parametrize("name", [" Brief.pdf", "Brief .pdf", "Brief. .pdf", "LIESMICH", ".env"])
def test_ordinary_names_stay_as_promised(dossier, name):
    assert analyses.path(dossier, name) == dossier / f"Analysis_{name}.md"


def test_member_path_stays_in_the_folder_of_its_container(tmp_path):
    assert analyses.path(tmp_path, "x/a.zip › ../../b.pdf").parent == tmp_path / "x"


@pytest.mark.parametrize("member", ["sub/b.pdf", "b.msg › c?.pdf", "ä" * 200 + ".pdf"])
def test_sheet_of_a_member_is_found_again_and_deleted(dossier, member):
    rel_path = f"Vertrag/a.zip › {member}"
    _write(dossier, rel_path)
    (found,) = analyses.existing_one(dossier)
    assert found == analyses.Analysis(rel_path, analyses.path(dossier, rel_path))
    assert analyses.header_read(dossier, rel_path)["source"] == rel_path
    assert analyses.delete(dossier, rel_path) is True
    assert analyses.existing_one(dossier) == []


def test_missing_subfolder_is_not_created(dossier):
    with pytest.raises(FileNotFoundError):
        _write(dossier, "Neu/x.pdf")
    assert not (dossier / "Neu").exists()


# --- Content --------------------------------------------------------------------------------


def test_format_as_in_the_data_formats(dossier):
    _write(dossier)
    expected = (
        "---\n"
        "type: deep_scan\n"
        'source: "Vertrag/Bauvertrag.pdf"\n'
        "kind: text-pdf\n"
        "text_source: pdftotext\n"
        "truncated: false\n"
        "scanned_at: 2026-12-07T02:14:09\n"
        f"source_hash: {HASH}\n"
        "tags: [company, deep_scan]\n"
        "---\n"
        "\n"
        "# Dokument – Bauvertrag.pdf (4711 Musterhalle)\n"
        "\n"
        "Quelle: `Vertrag/Bauvertrag.pdf` · [[_Project]]\n"
        "\n"
        "## Volltext\n"
        "\n"
        "```\n"
        "Erste Zeile\n"
        "Zweite Zeile\n"
        "```\n"
    )
    assert _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md") == expected


def test_cut_off_is_written_as_truncated_true(dossier):
    _write(dossier, truncated=True)
    assert "truncated: true\n" in _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")


def test_warning_stands_as_callout_before_the_full_text(dossier):
    _write(dossier, warning="Großes Format, Text nicht lesbar")
    text = _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")
    assert "> [!warning] Großes Format, Text nicht lesbar\n" in text
    assert text.index("> [!warning]") < text.index("## Volltext")


def test_without_warning_no_callout(dossier):
    _write(dossier)
    assert "[!warning]" not in _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")


def test_text_with_three_backticks_does_not_break_the_block(dossier):
    full_text = "vorher\n```python\nx = 1\n```\nnachher"
    _write(dossier, full_text=full_text)
    text = _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")
    assert "````\n" + full_text + "\n````\n" in text


def test_umlauts_and_a_lone_surrogate_do_not_fail(dossier):
    _write(dossier, full_text="Größe a\udc80b")
    text = _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")
    assert "Größe a\\udc80b" in text


def test_read_head_returns_the_fields(dossier):
    _write(dossier)
    header = analyses.header_read(dossier, "Vertrag/Bauvertrag.pdf")
    assert header == {
        "type": "deep_scan",
        "source": "Vertrag/Bauvertrag.pdf",
        "kind": "text-pdf",
        "text_source": "pdftotext",
        "truncated": False,
        "scanned_at": "2026-12-07T02:14:09",
        "source_hash": HASH,
        "tags": ["company", "deep_scan"],
    }


def test_read_head_without_analysis_is_none_without_head_empty(dossier):
    assert analyses.header_read(dossier, "Vertrag/Bauvertrag.pdf") is None
    (dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md").write_text("nur Text\n", encoding="utf-8")
    assert analyses.header_read(dossier, "Vertrag/Bauvertrag.pdf") == {}


def test_new_analysis_replaces_the_old_one_completely(dossier):
    _write(dossier, full_text="old", source_hash="a" * 64)
    _write(dossier, full_text="new", source_hash="b" * 64)
    text = _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")
    assert "new" in text and "old" not in text
    assert analyses.header_read(dossier, "Vertrag/Bauvertrag.pdf")["source_hash"] == "b" * 64


@pytest.mark.parametrize("full_text", ["Größe", "a\udc80b"])
def test_unchanged_analysis_is_not_rewritten(dossier, full_text):
    assert _write(dossier, full_text=full_text) is True
    location = dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md"
    beforehand = (location.read_bytes(), location.stat().st_mtime_ns)
    later = datetime(2026, 12, 8, 2, 0, 0)
    assert _write(dossier, full_text=full_text, scanned_at=later) is False
    assert (location.read_bytes(), location.stat().st_mtime_ns) == beforehand


@pytest.mark.parametrize(
    "change",
    [
        {"source_hash": "c" * 64},
        {"truncated": True},
        {"warning": "nur 3 von 9 Seiten"},
        {"full_text": "scanned_at: heute"},
    ],
)
def test_changed_analysis_is_rewritten(dossier, change):
    _write(dossier, full_text="scanned_at: gestern")
    later = datetime(2026, 12, 8, 2, 0, 0)
    assert _write(dossier, **{"full_text": "scanned_at: gestern", **change}, scanned_at=later)
    text = _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")
    assert "scanned_at: 2026-12-08T02:00:00" in text


@pytest.mark.parametrize(
    "own",
    [
        "Größe".encode("cp1252"),
        b"---\ntype: deep_scan\n---\n\nGr\xf6\xdfe\n",
        b"---\ntype: note\n---\n\nvon Hand\n",
        b"von Hand\n",
        b"",
    ],
)
def test_sheet_of_a_person_is_never_overwritten(dossier, caplog, own):
    location = dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md"
    location.write_bytes(own)
    for write in (_write, _placeholder):
        caplog.clear()
        assert write(dossier) is False
        assert location.read_bytes() == own
        assert location.name in caplog.text
    assert analyses.delete(dossier, "Vertrag/Bauvertrag.pdf") is False
    assert location.read_bytes() == own


def test_locked_sheet_is_an_error(dossier):
    _write(dossier)
    with access.locked(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md"):
        for call in (_write, _placeholder):
            with pytest.raises(OSError):
                call(dossier)
        with pytest.raises(OSError):
            analyses.delete(dossier, "Vertrag/Bauvertrag.pdf")


# --- Atomic ---------------------------------------------------------------------------------


def test_abort_while_replacing_leaves_the_old_analysis_and_no_remnant(dossier, monkeypatch):
    _write(dossier, full_text="old")
    location = dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md"
    beforehand = location.read_bytes()
    places.feed(monkeypatch, "os.replace", error=places.disk_full(), permanent=True)
    with pytest.raises(OSError):
        _write(dossier, full_text="new")
    assert location.read_bytes() == beforehand
    assert _without_tmp(dossier) == []
    assert sorted(p.name for p in (dossier / "Vertrag").iterdir()) == ["Analysis_Bauvertrag.pdf.md"]


# --- Placeholder ----------------------------------------------------------------------------


def test_placeholder_has_reason_in_the_head_and_no_full_text(dossier):
    assert _placeholder(dossier) is True
    text = _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")
    header = analyses.header_read(dossier, "Vertrag/Bauvertrag.pdf")
    assert header["type"] == "deep_scan"
    assert header["reason"] == "crashed"
    assert header["source_hash"] == HASH
    assert "text_source" not in header and "truncated" not in header
    assert "## Volltext" not in text
    assert "Diese Datei konnte nicht gelesen werden" in text
    assert text.startswith("---\ntype: deep_scan\n")


def test_placeholder_without_kind_omits_the_field(dossier):
    _placeholder(dossier, kind=None)
    assert "kind" not in analyses.header_read(dossier, "Vertrag/Bauvertrag.pdf")


@pytest.mark.parametrize("reason", ["environment", "crashed", "timeout", "error"])
def test_reason_from_the_four_values(dossier, reason):
    assert _placeholder(dossier, reason=reason) is True
    assert analyses.header_read(dossier, "Vertrag/Bauvertrag.pdf")["reason"] == reason


def test_other_reason_is_value_error(dossier):
    with pytest.raises(ValueError):
        _placeholder(dossier, reason="broken")
    assert list((dossier / "Vertrag").iterdir()) == []


def test_placeholder_replaces_old_analysis_with_full_text(dossier):
    _write(dossier, full_text="alter Volltext", source_hash="a" * 64)
    assert _placeholder(dossier, source_hash="b" * 64) is True
    text = _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")
    assert "alter Volltext" not in text
    assert analyses.header_read(dossier, "Vertrag/Bauvertrag.pdf")["source_hash"] == "b" * 64


def test_placeholder_does_not_replace_a_good_analysis_of_the_same_content(dossier):
    _write(dossier, full_text="guter Volltext")
    location = dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md"
    beforehand = location.read_bytes()
    assert _placeholder(dossier) is False
    assert location.read_bytes() == beforehand


def test_real_reading_overwrites_the_placeholder(dossier):
    _placeholder(dossier)
    _write(dossier, full_text="jetzt lesbar")
    header = analyses.header_read(dossier, "Vertrag/Bauvertrag.pdf")
    assert "reason" not in header
    assert "jetzt lesbar" in _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")


def test_unchanged_placeholder_is_not_rewritten(dossier):
    _placeholder(dossier)
    location = dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md"
    beforehand_bytes = location.read_bytes()
    beforehand_time = location.stat().st_mtime_ns
    assert _placeholder(dossier, scanned_at=datetime(2026, 12, 8, 2, 0, 0)) is False
    assert location.read_bytes() == beforehand_bytes
    assert location.stat().st_mtime_ns == beforehand_time


@pytest.mark.parametrize(
    "change",
    [{"reason": "error"}, {"source_hash": "c" * 64}, {"sentence": "anderer Satz"}],
)
def test_changed_placeholder_is_rewritten(dossier, change):
    _placeholder(dossier)
    assert _placeholder(dossier, scanned_at=datetime(2026, 12, 8, 2, 0, 0), **change) is True
    text = _text(dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md")
    assert "scanned_at: 2026-12-08T02:00:00" in text


# --- Clean-up: only type deep_scan ----------------------------------------------------------


def test_existing_names_only_deep_scan_analyses_with_their_source(dossier):
    _write(dossier, "Vertrag/Bauvertrag.pdf")
    _write(dossier, "8. Vertrag/Teil 2/LV.pdf")
    _placeholder(dossier, "Brief.docx")
    find = analyses.existing_one(dossier)
    assert sorted(a.rel_path for a in find) == [
        "8. Vertrag/Teil 2/LV.pdf",
        "Brief.docx",
        "Vertrag/Bauvertrag.pdf",
    ]
    assert all(analyses.path(dossier, a.rel_path) == a.path for a in find)


def _foreign(dossier: Path) -> dict[Path, bytes]:
    files = {
        dossier / "Vertrag" / "Analysis_Notiz.txt.md": (
            b'---\ntype: handnotiz\nsource: "Vertrag/Notiz.txt"\n---\n\nMein Text\n'
        ),
        dossier / "Vertrag" / "Analysis_Ohne.txt.md": b"Nur Text ohne Kopf\n",
        dossier / "_Project.md": b"---\ntype: project\n---\n\n# 4711\n",
        dossier / "Vertrag" / "Analysis_Kaputt.txt.md": b"---\ntype: deep_scan\n",
    }
    for location, content in files.items():
        location.write_bytes(content)
    return files


def test_foreign_analyses_are_never_named_and_never_deleted(dossier):
    foreign = _foreign(dossier)
    _write(dossier)
    assert [a.rel_path for a in analyses.existing_one(dossier)] == ["Vertrag/Bauvertrag.pdf"]
    assert analyses.delete(dossier, "Vertrag/Notiz.txt") is False
    assert analyses.delete(dossier, "Vertrag/Ohne.txt") is False
    assert analyses.delete(dossier, "Vertrag/Kaputt.txt") is False
    for location, content in foreign.items():
        assert location.read_bytes() == content


def test_delete_removes_a_deep_scan_analysis(dossier):
    _write(dossier)
    assert analyses.delete(dossier, "Vertrag/Bauvertrag.pdf") is True
    assert not (dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md").exists()
    assert analyses.delete(dossier, "Vertrag/Bauvertrag.pdf") is False


def test_delete_also_removes_a_placeholder(dossier):
    _placeholder(dossier)
    assert analyses.delete(dossier, "Vertrag/Bauvertrag.pdf") is True


def test_delete_leaves_a_handwritten_note_under_the_name_of_an_analysis(dossier):
    location = dossier / "Vertrag" / "Analysis_Bauvertrag.pdf.md"
    location.write_bytes(b"---\ntype: handnotiz\n---\n\nvon Hand\n")
    assert analyses.delete(dossier, "Vertrag/Bauvertrag.pdf") is False
    assert location.read_bytes() == b"---\ntype: handnotiz\n---\n\nvon Hand\n"


def test_existing_in_a_missing_dossier_folder_is_empty(tmp_path):
    assert analyses.existing_one(tmp_path / "gibt es nicht") == []


def test_existing_does_not_go_into_the_parts(dossier):
    (dossier / "_Parts").mkdir()
    (dossier / "_Parts" / "Analysis_x.md").write_bytes(b'---\ntype: deep_scan\nsource: "x"\n---\n')
    assert analyses.existing_one(dossier) == []


def test_existing_skips_an_unreadable_file_only_on_request(dossier):
    """In an old character set: who does not ask for the skipped ones gets the error."""
    _write(dossier)
    by_hand = dossier / "Analysis_Gesehen.md"
    by_hand.write_bytes("Prüfung\n".encode("cp1252"))
    with pytest.raises(OSError, match="not utf-8"):
        analyses.existing_one(dossier)

    skipped: list[Path] = []
    find = analyses.existing_one(dossier, skipped=skipped)

    assert [a.rel_path for a in find] == ["Vertrag/Bauvertrag.pdf"]
    assert skipped == [by_hand]
