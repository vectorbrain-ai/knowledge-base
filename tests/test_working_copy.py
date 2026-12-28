"""Tests for `storage.working_copy`: `running\\session\\<dossier ID>\\` with `core_documents.md`."""

import re
from pathlib import Path

import pytest

from vbkb.storage import working_copy

DOSSIER = "0123456789ab"
OTHER = "ba9876543210"
BEGINNING = 4000


@pytest.fixture
def work_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "tasks"
    folder.mkdir()
    return folder


def _copy(work_dir: Path, dossier_id: str = DOSSIER) -> Path:
    return work_dir / "running" / "session" / dossier_id


def _document(name: str, text: str = "Text", rel_path: str | None = None):
    return working_copy.ExtractDocument(
        name=name, rel_path=rel_path or f"Unterlagen/{name}", text=text
    )


# --- Folder of the copy ----------------------------------------------------------------------


def test_folder_is_named_after_the_dossier_id(work_dir):
    assert working_copy.folder(work_dir, DOSSIER) == _copy(work_dir)


@pytest.mark.parametrize("dossier_id", [None, "", "None", "1370", "../" + DOSSIER, DOSSIER.upper()])
def test_without_dossier_id_no_copy_and_no_file(work_dir, dossier_id):
    """A case without dossier ID never creates a file (no `None_…`)."""
    with pytest.raises(ValueError):
        working_copy.create(work_dir, dossier_id)
    with pytest.raises(ValueError):
        working_copy.extract_write(
            work_dir, dossier_id, [_document("a.pdf")], beginning_char=BEGINNING, upper_limit_kb=150
        )
    with pytest.raises(ValueError):
        working_copy.discard(work_dir, dossier_id)
    assert list(work_dir.rglob("*")) == []


def test_create_without_content_gives_an_empty_copy(work_dir):
    target = working_copy.create(work_dir, DOSSIER)
    assert target == _copy(work_dir)
    assert target.is_dir()
    assert list(target.iterdir()) == []


def test_create_with_todays_text_of_the_ai_files(work_dir):
    """The copy contains today's AI files of the dossier (also in subfolders)."""
    working_copy.create(
        work_dir,
        DOSSIER,
        {
            "header.json": '{"title": "Halle"}\n',
            "parts/key_figures.json": b'{"location": "\xc3\xa4"}',
        },
    )
    copy = _copy(work_dir)
    assert (copy / "header.json").read_text(encoding="utf-8") == '{"title": "Halle"}\n'
    assert (copy / "parts" / "key_figures.json").read_bytes() == b'{"location": "\xc3\xa4"}'


def test_old_copy_is_discarded_first(work_dir):
    """Leftovers of an aborted session do not count; the session starts empty."""
    working_copy.create(work_dir, DOSSIER, {"header.json": "old"})
    (_copy(work_dir) / "half_finished.json").write_text("{", encoding="utf-8")
    (_copy(work_dir) / "under").mkdir()
    (_copy(work_dir) / "under" / "remainder.md").write_text("remainder", encoding="utf-8")
    working_copy.create(work_dir, DOSSIER)
    assert list(_copy(work_dir).iterdir()) == []
    working_copy.create(work_dir, DOSSIER, {"new.json": "{}"})
    assert [p.name for p in _copy(work_dir).iterdir()] == ["new.json"]


def test_create_leaves_other_dossiers_alone(work_dir):
    working_copy.create(work_dir, OTHER, {"header.json": "stays"})
    working_copy.create(work_dir, DOSSIER, {"header.json": "new"})
    working_copy.discard(work_dir, DOSSIER)
    assert (_copy(work_dir, OTHER) / "header.json").read_text(encoding="utf-8") == "stays"


def test_create_all_or_nothing(work_dir):
    """A path leading out of the folder is an error; no half copy is left."""
    with pytest.raises(ValueError):
        working_copy.create(work_dir, DOSSIER, {"good.json": "{}", "../outside.json": "{}"})
    assert not _copy(work_dir).exists()
    assert list((work_dir / "running" / "session").iterdir()) == []


def test_discard_removes_everything_and_reports_whether_anything_was_there(work_dir):
    """After the abort the copy is gone, even with half-done work in it."""
    assert working_copy.discard(work_dir, DOSSIER) is False
    working_copy.create(work_dir, DOSSIER, {"a/b/c.json": "{}"})
    (_copy(work_dir) / "half.json").write_text("{", encoding="utf-8")
    assert working_copy.discard(work_dir, DOSSIER) is True
    assert not _copy(work_dir).exists()
    assert working_copy.discard(work_dir, DOSSIER) is False


# --- Core document extract -------------------------------------------------------------------


def test_extract_lies_as_file_in_the_copy_with_text_and_source(work_dir):
    """The extract is created as a file that the session reads, with text and source
    path."""
    working_copy.create(work_dir, DOSSIER)
    extract = working_copy.extract_write(
        work_dir,
        DOSSIER,
        [
            _document("Vertrag.pdf", "Der Vertrag über Äpfel.", "Vertraege/Vertrag.pdf"),
            _document("Plan.pdf", "Lageplan", "Plaene/Plan.pdf"),
        ],
        beginning_char=BEGINNING,
        upper_limit_kb=150,
    )
    assert extract.path == _copy(work_dir) / "core_documents.md"
    assert extract.include == ("Vertrag.pdf", "Plan.pdf")
    assert extract.not_include == ()
    text = extract.path.read_text(encoding="utf-8")
    assert "Der Vertrag über Äpfel." in text
    assert "Source: Vertraege/Vertrag.pdf" in text
    assert text.index("Vertrag.pdf") < text.index("Plan.pdf")
    assert "Not included" not in text


def test_extract_without_hits_still_creates_a_file(work_dir):
    """The session always finds a file; without a core document it says so inside."""
    extract = working_copy.extract_write(
        work_dir, DOSSIER, [], beginning_char=BEGINNING, upper_limit_kb=150
    )
    text = extract.path.read_text(encoding="utf-8")
    assert working_copy.NONE_DOCUMENT in text and text.startswith("# Core documents")
    assert not re.search(r"[äöüÄÖÜß]", working_copy.NONE_DOCUMENT)
    assert extract.include == () and extract.not_include == ()


def test_upper_limit_cuts_and_lists_the_rest_by_name(work_dir):
    """The extract stops at the upper limit; a smaller document behind it can still fit
    in; the rest is listed only by name under "Not included"."""
    one = "a" * 600
    large = "g" * 600
    small = "k" * 300
    extract = working_copy.extract_write(
        work_dir,
        DOSSIER,
        [_document("one.md", one), _document("large.md", large), _document("small.md", small)],
        beginning_char=BEGINNING,
        upper_limit_kb=1,
    )
    assert extract.include == ("one.md", "small.md")
    assert extract.not_include == ("large.md",)
    text = extract.path.read_text(encoding="utf-8")
    assert one in text and small in text
    assert large not in text
    assert text.index("## Not included") < text.index("- large.md")
    assert "- large.md" in text


def test_upper_limit_applies_exactly_in_bytes_not_chars(work_dir):
    """1 KB is 1024 bytes of UTF-8: 512 umlauts (1024 bytes) fit, one character more does not."""
    fits = working_copy.extract_write(
        work_dir,
        DOSSIER,
        [_document("a.md", "ä" * 512)],
        beginning_char=BEGINNING,
        upper_limit_kb=1,
    )
    assert fits.include == ("a.md",)
    too_much = working_copy.extract_write(
        work_dir,
        DOSSIER,
        [_document("a.md", "ä" * 513)],
        beginning_char=BEGINNING,
        upper_limit_kb=1,
    )
    assert too_much.include == () and too_much.not_include == ("a.md",)
    assert "No document" not in too_much.path.read_text(encoding="utf-8")


def test_extract_in_existing_copy_leaves_its_content(work_dir):
    working_copy.create(work_dir, DOSSIER, {"header.json": "{}"})
    working_copy.extract_write(
        work_dir, DOSSIER, [_document("a.md")], beginning_char=BEGINNING, upper_limit_kb=10
    )
    assert sorted(p.name for p in _copy(work_dir).iterdir()) == [
        "core_documents.md",
        "header.json",
    ]


def test_extract_is_replaced_not_appended(work_dir):
    working_copy.extract_write(
        work_dir, DOSSIER, [_document("old.md")], beginning_char=BEGINNING, upper_limit_kb=10
    )
    extract = working_copy.extract_write(
        work_dir, DOSSIER, [_document("new.md")], beginning_char=BEGINNING, upper_limit_kb=10
    )
    text = extract.path.read_text(encoding="utf-8")
    assert "new.md" in text and "old.md" not in text


@pytest.mark.parametrize("limit", [0, -1, 1.5, True, None])
def test_wrong_upper_limit_is_an_error(work_dir, limit):
    with pytest.raises(ValueError):
        working_copy.extract_write(
            work_dir, DOSSIER, [], beginning_char=BEGINNING, upper_limit_kb=limit
        )
    assert not _copy(work_dir).exists()


# --- Whole texts -----------------------------------------------------------------------------


def _texts(work_dir: Path) -> dict[str, str]:
    folder = _copy(work_dir) / "core_texts"
    if not folder.exists():
        return {}
    return {p.name: p.read_text(encoding="utf-8") for p in folder.iterdir()}


def test_long_text_gives_its_beginning_and_lies_whole_beside_it(work_dir):
    whole = "ä" * BEGINNING + "The end"
    extract = working_copy.extract_write(
        work_dir,
        DOSSIER,
        [_document("short.md", "k" * BEGINNING), _document("../long: 1.md", whole)],
        beginning_char=BEGINNING,
        upper_limit_kb=150,
    )
    text = extract.path.read_text(encoding="utf-8")
    assert "Source: Unterlagen/short.md\nComplete below.\n\nkkk" in text
    assert (
        "Source: Unterlagen/../long: 1.md\n"
        f"Whole text: `core_texts/02.txt` ({len(whole)} characters)\n\nää" in text
    )
    assert "ä" * BEGINNING in text and "The end" not in text
    assert _texts(work_dir) == {"02.txt": whole}


def test_short_text_gives_no_file(work_dir):
    working_copy.extract_write(
        work_dir, DOSSIER, [_document("a.md")], beginning_char=BEGINNING, upper_limit_kb=150
    )
    assert not (_copy(work_dir) / "core_texts").exists()


def test_document_over_the_upper_limit_lies_whole_beside_the_extract(work_dir):
    """The upper limit counts only the beginnings, never the whole texts."""
    extract = working_copy.extract_write(
        work_dir,
        DOSSIER,
        [
            _document("one.md", "a" * 5000),
            _document("two.md", "b" * 600),
            _document("three.md", "c" * 24),
        ],
        beginning_char=1000,
        upper_limit_kb=1,
    )
    assert extract.include == ("one.md", "three.md") and extract.not_include == ("two.md",)
    text = extract.path.read_text(encoding="utf-8")
    assert "## Not included\n\n- two.md: `core_texts/02.txt` (600 characters)\n" in text
    assert _texts(work_dir) == {"01.txt": "a" * 5000, "02.txt": "b" * 600}
