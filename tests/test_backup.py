"""Tests of `config.backup`: which files a backup holds, where it lies, what is listed, and what of
it would be read after restoring it."""

import json
import os
from datetime import datetime

import pytest

from vbkb import domain
from vbkb.base import clock
from vbkb.config import backup, load, locations, write

NOW = datetime(2026, 12, 24, 18, 5, 9)
NAME = "2026-12-24-180509"


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(clock, "now", lambda: NOW)


@pytest.fixture
def config(tmp_path):
    """A config with its base and everything that may lie beside it."""
    folder = tmp_path / "settings"
    (folder / "sub").mkdir(parents=True)
    (folder / "sub" / "deep.json").write_text("{}", encoding="utf-8")
    file = folder / "config.json"
    file.write_text('{"base": "base.json"}', encoding="utf-8")
    (folder / "base.json").write_bytes(b'{\r\n"times": {"active_days": 5}}')
    for name in ("config.json.bak", write.CHANGE_LOG, "config.json.4711.tmp"):
        (folder / name).write_text("x", encoding="utf-8")
    return file


def _create(config, comment=""):
    return backup.create(config, backup.present(config), comment)


def _names(folder):
    return sorted(place.name for place in folder.iterdir())


def test_backup_copies_the_files_and_the_comment(config):
    before = {place: place.read_bytes() for place in config.parent.iterdir() if place.is_file()}
    made = _create(config, "Limit raised,\r\n\ttoo much was left ")
    folder = config.parent.with_name("settings_backups") / NAME
    assert made == backup.Backup(NAME, NOW, "Limit raised, too much was left")
    assert backup.backups(config) == (made,)
    assert _names(folder) == ["comment.txt", "files"]
    assert _names(folder / "files") == ["base.json", "config.json"]
    for name in ("base.json", "config.json"):
        assert (folder / "files" / name).read_bytes() == before[config.with_name(name)]
    assert (folder / "comment.txt").read_text(encoding="utf-8") == made.comment
    assert {place: place.read_bytes() for place in before} == before


def test_backup_never_holds_the_secrets_file(config):
    """Nor an old one or a copy of it, which no setting names."""
    for name in ("secrets.txt", "secrets_old.txt"):
        config.with_name(name).write_text("KEY=geheim-4711", encoding="utf-8")
    _create(config)
    held = [p for p in backup.location(config).rglob("*") if p.is_file()]
    assert held and not [p for p in held if b"4711" in p.read_bytes()]


def test_backup_holds_neither_a_foreign_file_nor_a_second_config(config):
    config.with_name("notes.json").write_text("{}", encoding="utf-8")
    second = config.with_name("second.json")
    second.write_text('{"base": "base.json"}', encoding="utf-8")
    assert set(backup.present(config)) == {"config.json", "base.json"}
    assert set(backup.present(second)) == {"second.json", "base.json"}


def test_config_without_a_base_is_backed_up_alone(config):
    """What was its base before is a foreign file then."""
    config.write_text("{}", encoding="utf-8")
    assert backup.present(config) == {"config.json": b"{}"}


def test_file_put_into_a_backup_is_not_brought_back(config):
    _create(config)
    held = backup.location(config) / NAME / "files"
    (held / "second.json").write_text("{}", encoding="utf-8")
    assert set(backup.read(config, NAME).files) == {"config.json", "base.json"}


def test_place_beside_the_config_folder(tmp_path):
    usual = tmp_path / locations.CONFIGURATION / "pipeline" / "config.json"
    assert backup.location(usual) == tmp_path / f"{locations.CONFIGURATION}_backups" / "pipeline"
    own = tmp_path / "mine" / "config.json"
    assert backup.location(own) == tmp_path / "mine_backups"


def _config(file):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("{}", encoding="utf-8")
    return file


@pytest.mark.parametrize("other", ["pipeline/second.json", "sample/config.json"])
def test_backup_of_another_config_is_unknown(tmp_path, other):
    """Neither in the list nor by its name, in the same folder as in one beside it."""
    folder = tmp_path / locations.CONFIGURATION
    config, second = _config(folder / "pipeline" / "config.json"), _config(folder / other)
    foreign = _create(second, "foreign")
    assert backup.backups(config) == () and backup.backups(second) == (foreign,)
    with pytest.raises(LookupError):
        backup.read(config, foreign.name)
    with pytest.raises(LookupError):
        backup.comment_write(config, foreign.name, "x")
    own = _create(config, "own")
    assert backup.backups(config) == (own,) and backup.backups(second) == (foreign,)
    assert backup.read(second, foreign.name).backup == foreign


def test_second_backup_in_the_same_second_overwrites_nothing(config):
    first, second = _create(config, "one"), _create(config, "two")
    assert first.name != second.name
    assert [b.comment for b in backup.backups(config)] == ["two", "one"]


def _full(*_):
    raise OSError(28, "No space left on device")


def test_unfinished_backup_is_not_listed(config, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(backup.files.os, "rename", _full)
        with pytest.raises(OSError):
            _create(config)
    place = backup.location(config)
    # What a power cut leaves, and what others put there
    (place / f"{NAME}.4711.tmp" / "files").mkdir(parents=True)
    (place / "2026-13-45-000000").mkdir()
    (place / "old").mkdir()
    (place / NAME).write_text("a file", encoding="utf-8")
    assert backup.backups(config) == ()


def test_without_a_backup_the_list_is_empty(config):
    assert backup.backups(config) == ()
    assert not backup.location(config).exists()


@pytest.mark.parametrize(
    "name",
    ["..", "", ".", f"../{NAME}", f"{NAME}/files", f"{NAME}\\files", f"{NAME}/../{NAME}"]
    + [f"{NAME}\n", f"{NAME}.", "2026-12-24-180510", "\uff12026-12-24-180509", "C:\\x"],
)
def test_name_from_outside_reaches_no_other_folder(config, name):
    _create(config, "stays")
    before = {p: p.read_bytes() for p in config.parent.parent.rglob("*") if p.is_file()}
    with pytest.raises(LookupError):
        backup.read(config, name)
    with pytest.raises(LookupError):
        backup.comment_write(config, name, "x")
    assert {p: p.read_bytes() for p in config.parent.parent.rglob("*") if p.is_file()} == before


def test_comment_can_be_written_later(config):
    _create(config, "one")
    assert backup.comment_write(config, NAME, "a\nb" + "x" * 600) == "a b" + "x" * 497
    (found,) = backup.backups(config)
    assert found.comment == "a b" + "x" * 497
    assert backup.comment_write(config, NAME, " ") == ""


@pytest.mark.parametrize("data", [None, b"\xfcber\r\nNacht", "über Nacht".encode("utf-16")])
def test_comment_file_of_a_human(config, data):
    _create(config, "x")
    file = backup.location(config) / NAME / "comment.txt"
    if data is None:
        file.rename(file.with_name("elsewhere.txt"))
    else:
        file.write_bytes(data)
    (found,) = backup.backups(config)
    assert found.comment == ("" if data is None else "über Nacht")


def _value(content):
    return load.evaluate(content.config, content.raw).values["times.active_days"]


@pytest.mark.parametrize("way", ["name", "absolute"])
def test_base_in_the_folder_is_that_of_the_backup(config, way):
    base = config.with_name("base.json")
    if way == "absolute":
        config.write_text(json.dumps({"base": str(base)}), encoding="utf-8")
    _create(config)
    base.write_text('{"times": {"active_days": 9}}', encoding="utf-8")
    assert backup.outside_base(config) is None
    assert _value(backup.read(config, NAME)) == 5


@pytest.mark.parametrize("way", ["relative", "absolute"])
def test_base_elsewhere_stays_and_is_the_one_of_today(config, tmp_path, way):
    shared = tmp_path / "shared.json"
    shared.write_text('{"times": {"active_days": 7}}', encoding="utf-8")
    name = os.path.join("..", "shared.json") if way == "relative" else str(shared)
    config.write_text(json.dumps({"base": name}), encoding="utf-8")
    _create(config)
    shared.write_text('{"times": {"active_days": 8}}', encoding="utf-8")
    assert os.path.samefile(backup.outside_base(config), shared)
    assert set(backup.present(config)) == {"config.json"}
    content = backup.read(config, NAME)
    assert "shared.json" not in content.files and _value(content) == 8


@pytest.mark.parametrize("damage", ["config broken", "config locked", "base missing"])
def test_damaged_backup_is_an_error(config, damage, monkeypatch):
    _create(config)
    folder = backup.location(config) / NAME / "files"
    if damage == "base missing":  # that of today is another one
        (folder / "base.json").rename(folder / "elsewhere.json")
    elif damage == "config broken":
        (folder / "config.json").write_text("{", encoding="utf-8")
    else:

        def locked(*_):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(backup.files, "read_bytes", locked)
    assert len(backup.backups(config)) == 1
    with pytest.raises((domain.RunImpossible, OSError)):
        backup.read(config, NAME)


@pytest.mark.parametrize("gone", ["files", "files/config.json"])
def test_backup_without_the_config_is_unknown(config, gone):
    """Whose it is cannot be told."""
    _create(config)
    place = backup.location(config) / NAME / gone
    place.rename(place.with_name("elsewhere"))
    assert backup.backups(config) == ()
    with pytest.raises(LookupError):
        backup.read(config, NAME)
