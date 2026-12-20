"""Locked file, folder not writable, memory or drive gone."""

import os
import sys

import pytest

from tests.environment import access, places
from tests.environment import locations as location_tool

only_windows_lock = pytest.mark.skipif(
    sys.platform != "win32", reason="unter Linux sperrt ein geöffnetes Programm keine Datei"
)


def test_locked_file_exists_but_cannot_be_read(tmp_path):
    file = tmp_path / "Teil.md"
    file.write_text("Inhalt", encoding="utf-8")
    with access.locked(file):
        assert file.exists()
        assert file.stat().st_size == 6
        assert file.name in os.listdir(tmp_path)
        with pytest.raises(PermissionError):
            file.read_bytes()
        with pytest.raises(PermissionError):
            file.write_text("new", encoding="utf-8")
    assert file.read_text(encoding="utf-8") == "Inhalt"


@only_windows_lock
def test_locked_file_cannot_be_replaced_or_deleted(tmp_path):
    file = tmp_path / "Teil.md"
    file.write_text("Inhalt", encoding="utf-8")
    with access.locked(file):
        replace = tmp_path / "Teil.md.tmp"
        replace.write_text("new", encoding="utf-8")
        with pytest.raises(PermissionError):
            os.replace(replace, file)
        with pytest.raises(PermissionError):
            file.unlink()
    assert file.read_text(encoding="utf-8") == "Inhalt"


def test_lock_is_given_back_even_when_the_test_fails(tmp_path):
    file = tmp_path / "Teil.md"
    file.write_text("Inhalt", encoding="utf-8")
    beforehand = file.stat().st_mode
    with pytest.raises(ValueError), access.locked(file):
        raise ValueError("Test scheitert")
    assert file.stat().st_mode == beforehand
    assert file.read_text(encoding="utf-8") == "Inhalt"


def test_locked_folder_cannot_be_listed(tmp_path):
    folder = tmp_path / "Unterordner"
    folder.mkdir()
    (folder / "a.txt").write_text("a", encoding="utf-8")
    with access.locked(folder):
        assert folder.is_dir()
        with pytest.raises(PermissionError):
            os.listdir(folder)
    assert os.listdir(folder) == ["a.txt"]


def test_lock_without_a_file_is_rejected(tmp_path):
    with pytest.raises(FileNotFoundError), access.locked(tmp_path / "fehlt.txt"):
        pass


def test_folder_not_writable(tmp_path):
    folder = tmp_path / "work_dir"
    (folder / "manifests").mkdir(parents=True)
    present = folder / "manifests" / "old.jsonl"
    present.write_text("old", encoding="utf-8")
    with access.not_writable(folder):
        with pytest.raises(PermissionError):
            (folder / "test.tmp").write_text("x", encoding="utf-8")
        with pytest.raises(PermissionError):
            (folder / "manifests" / "new.jsonl").write_text("x", encoding="utf-8")
        with pytest.raises(PermissionError):
            (folder / "running").mkdir()
        assert present.read_text(encoding="utf-8") == "old"
    (folder / "test.tmp").write_text("x", encoding="utf-8")
    (folder / "manifests" / "new.jsonl").write_text("x", encoding="utf-8")


def test_memory_gone_and_back_again(tmp_path):
    locations = location_tool.fresh_locations(tmp_path)
    dossier = locations.memory / "Projekte" / "1370_Halle_Nord" / "_Project.md"
    dossier.parent.mkdir(parents=True)
    dossier.write_text("Akte", encoding="utf-8")
    with access.rel_path(locations.memory):
        assert not locations.memory.exists()
        with pytest.raises(FileNotFoundError):
            dossier.read_text(encoding="utf-8")
        with pytest.raises(FileNotFoundError):
            os.listdir(locations.memory)
        assert locations.config_read()["machine"]["memory"] == str(locations.memory)
    assert dossier.read_text(encoding="utf-8") == "Akte"


def test_drive_vanishes_mid_run_and_comes_back(tmp_path, monkeypatch):
    locations = location_tool.fresh_locations(tmp_path)
    volume = access.rel_path(locations.volume("Projekt"), immediately=False)
    assert locations.volume("Projekt").is_dir()

    places.feed(monkeypatch, f"{__name__}._list", error=None, action=volume.leave, on=2)
    assert "1370_Halle_Nord" in _list(locations.volume("Projekt"))
    with pytest.raises(FileNotFoundError):
        _list(locations.volume("Projekt"))
    assert _list(locations.volume("Angebot")) == ["25001_Anfrage_Brueckenlager"]

    volume.return_again()
    assert "1370_Halle_Nord" in _list(locations.volume("Projekt"))
    with pytest.raises(RuntimeError):
        volume.return_again()


def test_gone_state_does_not_linger_when_the_test_fails(tmp_path):
    folder = tmp_path / "Laufwerk"
    folder.mkdir()
    with pytest.raises(ValueError), access.rel_path(folder):
        raise ValueError("Test scheitert")
    assert folder.is_dir()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Laufwerk"]


def _list(folder) -> list[str]:
    return sorted(os.listdir(folder))
