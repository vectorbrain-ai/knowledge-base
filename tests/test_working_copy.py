"""Tests for `storage.working_copy`: `running\\session\\<dossier ID>\\` with `core_texts\\`."""

from pathlib import Path

import pytest

from vbkb.storage import working_copy

DOSSIER = "0123456789ab"
OTHER = "ba9876543210"


@pytest.fixture
def work_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "tasks"
    folder.mkdir()
    return folder


def _copy(work_dir: Path, dossier_id: str = DOSSIER) -> Path:
    return work_dir / "running" / "session" / dossier_id


# --- Folder of the copy ----------------------------------------------------------------------


def test_folder_is_named_after_the_dossier_id(work_dir):
    assert working_copy.folder(work_dir, DOSSIER) == _copy(work_dir)


@pytest.mark.parametrize("dossier_id", [None, "", "None", "1370", "../" + DOSSIER, DOSSIER.upper()])
def test_without_dossier_id_no_copy_and_no_file(work_dir, dossier_id):
    """A case without dossier ID never creates a file (no `None_…`)."""
    with pytest.raises(ValueError):
        working_copy.create(work_dir, dossier_id)
    with pytest.raises(ValueError):
        working_copy.texts_write(work_dir, dossier_id, {1: "Text"})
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


# --- Whole texts -----------------------------------------------------------------------------


def _texts(work_dir: Path) -> dict[str, str]:
    folder = _copy(work_dir) / "core_texts"
    return {p.name: p.read_text(encoding="utf-8") for p in folder.iterdir()}


def test_whole_texts_lie_under_their_number(work_dir):
    """The number stands in the job; from 100 on it has three digits."""
    working_copy.create(work_dir, DOSSIER, {"parts/status.json": "{}"})
    working_copy.texts_write(work_dir, DOSSIER, {3: "Zahlung\nnach", 100: "ä"})
    assert _texts(work_dir) == {"03.txt": "Zahlung\nnach", "100.txt": "ä"}
    assert (_copy(work_dir) / "parts/status.json").is_file()


def test_no_whole_texts_give_no_folder(work_dir):
    working_copy.texts_write(work_dir, DOSSIER, {})
    assert not (_copy(work_dir) / "core_texts").exists()


def test_whole_texts_without_dossier_id_write_nothing(work_dir):
    with pytest.raises(ValueError):
        working_copy.texts_write(work_dir, None, {1: "Text"})
    assert list(work_dir.rglob("*")) == []
