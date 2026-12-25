"""`storage.file_store.folders_to` and `ignored`: the folders between a volume and a file, and
whether a list of files would leave it out by its name — for the check before sending originals.
Only reads."""

import importlib
import os

import pytest

from vbkb import domain
from vbkb.storage import file_store


@pytest.fixture
def volume(tmp_path):
    root = tmp_path / "Projekte"
    (root / "1001" / "Verträge").mkdir(parents=True)
    (root / "1001" / "Verträge" / "brief.pdf").write_bytes(b"%PDF")
    (root / "liste.pdf").write_bytes(b"%PDF")
    return root


def _link(link, target):
    """A junction on Windows (needs no rights), otherwise a symlink."""
    if os.name == "nt":
        importlib.import_module("_winapi").CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def _paths(volume, path, *more):
    return {way.path for way in file_store.folders_to([volume, *more], path)}


def test_folders_with_path_from_the_volume_and_identifier(volume):
    folder = volume / "1001" / "Verträge"
    found = {way.path: way for way in file_store.folders_to([volume], folder / "brief.pdf")}
    assert set(found) == {folder, folder.parent}
    assert found[folder].volume == volume and not found[folder].denied
    assert found[folder].identifier == str(folder.stat().st_ino)


def test_file_directly_in_the_volume_or_outside_has_none(volume):
    assert _paths(volume, volume / "liste.pdf") == set()
    assert _paths(volume / "1001", volume / "liste.pdf") == set()


def test_way_as_written_and_resolved_one(volume):
    _link(volume / "Offen", volume / "1001")
    found = _paths(volume, volume / "Offen" / "Verträge" / "brief.pdf")
    assert {path.relative_to(volume).as_posix() for path in found} == {
        "Offen",
        "Offen/Verträge",
        "1001",
        "1001/Verträge",
    }


def test_volume_recognized_by_identity(volume, tmp_path, monkeypatch):
    """Two shares of one server: no path leads from one to the other, the folder is the same."""
    _link(tmp_path / "Alles", tmp_path)
    monkeypatch.setattr(os.path, "realpath", lambda path, **_: str(path))
    path = tmp_path / "Alles" / "Projekte" / "1001" / "Verträge" / "brief.pdf"
    assert _paths(volume, path) == {volume / "1001", volume / "1001" / "Verträge"}


def test_deepest_volume_counts_and_all_equally_deep_ones(volume, tmp_path):
    inner, alias = volume / "1001", tmp_path / "Alias"
    _link(alias, inner)
    path = inner / "Verträge" / "brief.pdf"
    assert _paths(volume, path, inner, alias) == {inner / "Verträge", alias / "Verträge"}


def test_missing_folders_keep_their_path_without_identifier(volume):
    [way] = file_store.folders_to([volume], volume / "missing" / "brief.pdf")
    assert (way.path, way.identifier, way.denied) == (volume / "missing", None, False)


def test_first_folders_come_without_touching_the_file(volume, monkeypatch):
    path = volume / "1001" / "Verträge" / "brief.pdf"
    touched = []
    for module, name in ((os, "stat"), (os.path, "realpath")):
        real = getattr(module, name)
        monkeypatch.setattr(
            module, name, lambda p, *a, real=real, **k: touched.append(str(p)) or real(p, *a, **k)
        )
    next(iter(file_store.folders_to([volume], path)))
    assert touched and not [entry for entry in touched if entry.endswith("brief.pdf")]


def test_volume_not_reachable_is_environment(volume, tmp_path):
    with pytest.raises(domain.Environment):
        list(file_store.folders_to([tmp_path / "missing"], volume / "liste.pdf"))


@pytest.mark.parametrize(
    ("name", "expected"), [("THUMBS.db", True), ("~$brief.docx", True), ("brief.pdf", False)]
)
def test_ignored_like_the_list_of_files(volume, name, expected):
    (volume / name).write_bytes(b"x")
    assert file_store.ignored(volume / name, ["Thumbs.db"]) is expected
    assert (name in [f.name for f in file_store.file_list(volume, ignore=["Thumbs.db"]).files]) is (
        not expected
    )
