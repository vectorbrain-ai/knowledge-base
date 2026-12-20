"""Tests of `storage.dossier_key`: the key of a dossier and the directory of all keys."""

import json
import logging
import re
from pathlib import Path

import pytest

from tests.environment import access
from tests.environment import locations as test_locations
from vbkb.base import files
from vbkb.config import locations, settings
from vbkb.storage import dossier_key


def _key(dossier_id="3fa9c01b77d2", **fields):
    values = {
        "dossier_id": dossier_id,
        "number": "4711",
        "type": "Projekt",
        "path": Path("P:\\Projekte\\4711 Musterhalle"),
        "folder_name": "4711 Musterhalle",
        "folder_identifier": "844424930131968",
    }
    values.update(fields)
    return dossier_key.Key(**values)


def _dossier(folder: Path, name="4711 Musterhalle") -> Path:
    dossier = folder / name
    dossier.mkdir(parents=True)
    return dossier


def _file(dossier: Path) -> Path:
    return dossier / "_Parts" / "key.json"


def _raw(dossier: Path, content: str | bytes) -> None:
    _file(dossier).parent.mkdir(parents=True, exist_ok=True)
    data = content.encode("utf-8") if isinstance(content, str) else content
    _file(dossier).write_bytes(data)


# --- new dossier ID ---------------------------------------------------------------------------


def test_new_id_twelve_hex_characters_and_distinct():
    ids = {dossier_key.new_dossier_id() for _ in range(200)}
    assert len(ids) == 200
    assert all(re.fullmatch(r"[0-9a-f]{12}", i) for i in ids)


# --- write and read ---------------------------------------------------------------------------


def test_write_read_only_fields(tmp_path):
    dossier = _dossier(tmp_path)
    assert dossier_key.write(dossier, _key()) is True
    raw = json.loads(_file(dossier).read_text(encoding="utf-8"))
    assert list(raw) == ["dossier_id", "number", "type", "path", "folder_name", "folder_identifier"]
    assert raw == {
        "dossier_id": "3fa9c01b77d2",
        "number": "4711",
        "type": "Projekt",
        "path": "P:\\Projekte\\4711 Musterhalle",
        "folder_name": "4711 Musterhalle",
        "folder_identifier": "844424930131968",
    }
    assert dossier_key.read(dossier) == _key()
    assert sorted(p.name for p in (dossier / "_Parts").iterdir()) == [".lock", "key.json"]


def test_empty_fields_are_null(tmp_path):
    dossier = _dossier(tmp_path)
    key = _key(number=None, folder_identifier=None)
    dossier_key.write(dossier, key)
    raw = json.loads(_file(dossier).read_text(encoding="utf-8"))
    assert (raw["number"], raw["folder_identifier"]) == (None, None)
    assert dossier_key.read(dossier) == key


def test_writes_only_on_change(tmp_path):
    dossier = _dossier(tmp_path)
    dossier_key.write(dossier, _key())
    time = _file(dossier).stat().st_mtime_ns
    content = _file(dossier).read_bytes()
    assert dossier_key.write(dossier, _key()) is False
    assert (_file(dossier).stat().st_mtime_ns, _file(dossier).read_bytes()) == (time, content)

    new = _key(path=Path("Q:\\Archiv\\4711 Musterhalle"))
    assert dossier_key.write(dossier, new) is True
    assert dossier_key.read(dossier) == new


def test_foreign_form_with_the_same_values_stays_untouched(tmp_path):
    dossier = _dossier(tmp_path)
    raw = (
        '{\r\n  "dossier_id": "3fa9c01b77d2",\r\n  "number": "4711",\r\n  "type": "Projekt",\r\n'
        '  "path": "P:\\\\Projekte\\\\4711 Musterhalle",\r\n  "folder_name": "4711 Musterhalle",'
        '\r\n  "folder_identifier": "844424930131968"\r\n}'
    )
    _raw(dossier, raw)
    assert dossier_key.read(dossier) == _key()
    assert dossier_key.write(dossier, _key()) is False
    assert _file(dossier).read_bytes() == raw.encode("utf-8")


def test_extra_field_is_removed_on_the_next_write(tmp_path):
    dossier = _dossier(tmp_path)
    values = {
        "dossier_id": "3fa9c01b77d2",
        "number": "4711",
        "type": "Projekt",
        "path": "P:\\Projekte\\4711 Musterhalle",
        "folder_name": "4711 Musterhalle",
        "folder_identifier": "844424930131968",
        "old": 1,
    }
    _raw(dossier, json.dumps(values))
    assert dossier_key.read(dossier) == _key()
    assert dossier_key.write(dossier, _key()) is True
    assert "old" not in json.loads(_file(dossier).read_text(encoding="utf-8"))


def test_missing_is_none(tmp_path):
    dossier = _dossier(tmp_path)
    assert dossier_key.read(dossier) is None
    assert dossier_key.read(tmp_path / "gibt es nicht") is None


@pytest.mark.parametrize(
    "content",
    [
        "",
        "{",
        "[]",
        "null",
        b"\xff\xfe\x00",
        "{}",
        '{"dossier_id": ""}',
        '{"dossier_id": null, "number": "4711"}',
        '{"dossier_id": "4711"}',
        '{"dossier_id": "3FA9C01B77D2"}',
        '{"dossier_id": 123456789012}',
        '{"dossier_id": "3fa9c01b77d2", "number": 4711}',
        '{"dossier_id": "3fa9c01b77d2", "path": ["P:"]}',
    ],
)
def test_unreadable_is_not_empty(tmp_path, content):
    dossier = _dossier(tmp_path)
    _raw(dossier, content)
    with pytest.raises(dossier_key.Unreadable) as error:
        dossier_key.read(dossier)
    assert isinstance(error.value, files.Unreadable)
    assert isinstance(error.value, OSError)


def test_without_dossier_id_is_unreadable(tmp_path):
    dossier = _dossier(tmp_path)
    _raw(dossier, '{"number": "4711", "type": "Projekt", "folder_name": "4711 Musterhalle"}')
    with pytest.raises(dossier_key.Unreadable, match="dossier ID"):
        dossier_key.read(dossier)


def test_dossier_id_alone_is_enough(tmp_path):
    dossier = _dossier(tmp_path)
    _raw(dossier, '\ufeff{"dossier_id": "3fa9c01b77d2", "number": ""}')
    assert dossier_key.read(dossier) == dossier_key.Key(
        dossier_id="3fa9c01b77d2",
        number=None,
        type=None,
        path=None,
        folder_name=None,
        folder_identifier=None,
    )


def test_locked_key_raises_oserror(tmp_path):
    dossier = _dossier(tmp_path)
    dossier_key.write(dossier, _key())
    with access.locked(_file(dossier)):
        with pytest.raises(OSError) as error:
            dossier_key.read(dossier)
        assert not isinstance(error.value, dossier_key.Unreadable)
        with pytest.raises(OSError):
            dossier_key.write(dossier, _key(number="4712"))
    assert dossier_key.read(dossier) == _key()


def test_write_overwrites_unreadable_snippet_with_log_line(tmp_path, caplog):
    dossier = _dossier(tmp_path)
    _raw(dossier, '{"number": "4711"')
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        assert dossier_key.write(dossier, _key()) is True
    assert dossier_key.read(dossier).dossier_id == "3fa9c01b77d2"
    lines = [r for r in caplog.records if r.name == "vbkb.storage.dossier_key"]
    assert len(lines) == 1
    assert lines[0].levelno == logging.WARNING
    assert str(_file(dossier)) in lines[0].getMessage()


def test_other_dossier_id_is_never_overwritten(tmp_path):
    dossier = _dossier(tmp_path)
    dossier_key.write(dossier, _key())
    with pytest.raises(ValueError, match="3fa9c01b77d2"):
        dossier_key.write(dossier, _key(dossier_id="000000000001"))
    assert dossier_key.read(dossier) == _key()


@pytest.mark.parametrize(
    "fields",
    [
        {"dossier_id": "4711"},
        {"dossier_id": None},
        {"number": ""},
        {"number": 4711},
        {"type": ""},
        {"path": "P:\\x"},
        {"folder_identifier": 5},
    ],
)
def test_write_checks_the_fields(tmp_path, fields):
    dossier = _dossier(tmp_path)
    with pytest.raises(ValueError):
        dossier_key.write(dossier, _key(**fields))
    assert not (dossier / "_Parts").exists()


def test_write_without_dossier_raises_and_creates_nothing(tmp_path):
    with pytest.raises(FileNotFoundError):
        dossier_key.write(tmp_path / "missing", _key())
    assert not (tmp_path / "missing").exists()


# --- Directory of all keys --------------------------------------------------------------------


def _locations(tmp_path, sources=None):
    config = None
    if sources is not None:
        config = {"storage": {"sources": sources}}
    test = test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)
    return locations.compose(settings.for_round(settings.start(test.config)))


def _with_key(folder: Path, name: str, dossier_id: str, **fields) -> Path:
    dossier = _dossier(folder, name)
    dossier_key.write(dossier, _key(dossier_id=dossier_id, folder_name=name, **fields))
    return dossier


def test_all_across_types_with_dossier_name(tmp_path, caplog):
    round_ = _locations(tmp_path)
    projects = round_.dossier_folder("Projekt")
    quotes = round_.dossier_folder("Angebot")
    _with_key(projects, "4711 Halle", "000000000001")
    _with_key(projects, "4712 Kita", "000000000002", number="4712")
    _dossier(projects, "ohne Schlüssel")
    broken_a = _dossier(projects, "kaputt A")
    _raw(broken_a, "{")
    broken_b = _dossier(quotes, "kaputt B")
    _raw(broken_b, '{"number": "1"}')
    (projects / "lose Datei.txt").write_text("x", encoding="utf-8")
    _with_key(quotes, "25001 Anfrage", "000000000003", type="Angebot", number="25001")

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        directory = dossier_key.read_all(round_)

    assert {i: (f.dossier_name, f.type, f.dossier) for i, f in directory.dossiers.items()} == {
        "000000000001": ("4711 Halle", "Projekt", projects / "4711 Halle"),
        "000000000002": ("4712 Kita", "Projekt", projects / "4712 Kita"),
        "000000000003": ("25001 Anfrage", "Angebot", quotes / "25001 Anfrage"),
    }
    assert directory.dossiers["000000000002"].key.number == "4712"
    assert list(directory.dossiers) == ["000000000001", "000000000002", "000000000003"]
    assert directory.unreadable == (broken_a, broken_b)
    assert directory.duplicate == ()
    lines = [r for r in caplog.records if r.name == "vbkb.storage.dossier_key"]
    assert len(lines) == 1
    assert "kaputt A" in lines[0].getMessage() and "kaputt B" in lines[0].getMessage()


def test_all_duplicate_id_the_first_find_counts(tmp_path):
    round_ = _locations(tmp_path)
    projects = round_.dossier_folder("Projekt")
    quotes = round_.dossier_folder("Angebot")
    copy = _with_key(projects, "4711 Halle - Kopie", "000000000001")
    real = _with_key(projects, "4711 Halle", "000000000001")
    in_quote = _with_key(quotes, "4711 Halle", "000000000001")
    beforehand = {p: p.read_bytes() for p in (_file(copy), _file(in_quote))}

    directory = dossier_key.read_all(round_)

    assert directory.dossiers["000000000001"].dossier == real
    assert [f.dossier for f in directory.duplicate] == [copy, in_quote]
    assert {p: p.read_bytes() for p in beforehand} == beforehand


def test_all_follows_the_order_of_the_config(tmp_path):
    sources = [
        {"type": "Angebot", "number_pattern": test_locations.NUMBER_PATTERN},
        {"type": "Projekt", "number_pattern": test_locations.NUMBER_PATTERN},
    ]
    round_ = _locations(tmp_path, sources)
    _with_key(round_.dossier_folder("Projekt"), "4711 Halle", "000000000001")
    quote = _with_key(round_.dossier_folder("Angebot"), "4711 Halle", "000000000001")
    directory = dossier_key.read_all(round_)
    assert directory.dossiers["000000000001"].dossier == quote


def test_all_missing_type_folder_is_empty(tmp_path):
    round_ = _locations(tmp_path)
    assert not round_.dossier_folder("Projekt").exists()
    directory = dossier_key.read_all(round_)
    assert (dict(directory.dossiers), directory.duplicate, directory.unreadable) == ({}, (), ())


def test_all_without_memory_raises(tmp_path):
    round_ = _locations(tmp_path)
    round_.memory.rmdir()
    with pytest.raises(OSError):
        dossier_key.read_all(round_)


def test_all_unreadable_type_folder_comes_through(tmp_path):
    round_ = _locations(tmp_path)
    projects = round_.dossier_folder("Projekt")
    _with_key(projects, "4711 Halle", "000000000001")
    with access.locked(projects), pytest.raises(OSError):
        dossier_key.read_all(round_)


def test_all_locked_key_comes_through(tmp_path):
    round_ = _locations(tmp_path)
    dossier = _with_key(round_.dossier_folder("Projekt"), "4711 Halle", "000000000001")
    with access.locked(_file(dossier)), pytest.raises(OSError):
        dossier_key.read_all(round_)


def test_all_units_have_no_dossier_folder(tmp_path):
    sources = [
        {"type": "Projekt", "number_pattern": test_locations.NUMBER_PATTERN},
        {"type": "Angebot", "number_pattern": test_locations.NUMBER_PATTERN},
        {"type": "Allgemein", "number_pattern": test_locations.NUMBER_PATTERN, "only_text": True},
    ]
    round_ = _locations(tmp_path, sources)
    unit = _dossier(round_.memory / "Allgemein", "Vorlagen")
    _raw(unit, "{")
    assert dossier_key.read_all(round_).unreadable == ()


def test_identifiers_are_in_the_directory(tmp_path):
    round_ = _locations(tmp_path)
    _with_key(round_.dossier_folder("Projekt"), "4711 Halle", "000000000001")
    _with_key(round_.dossier_folder("Projekt"), "4712 Kita", "000000000002", folder_identifier=None)
    directory = dossier_key.read_all(round_)
    identifiers = {i: f.key.folder_identifier for i, f in directory.dossiers.items()}
    assert identifiers == {"000000000001": "844424930131968", "000000000002": None}


def test_find_id_number_ambiguous(tmp_path):
    round_ = _locations(tmp_path)
    projects = round_.dossier_folder("Projekt")
    hall = _with_key(projects, "4711 Halle", "000000000001")
    north = _with_key(projects, "4711 Halle Nord", "000000000002")
    daycare = _with_key(projects, "4712 Kita", "000000000003", number="4712")
    directory = dossier_key.read_all(round_)

    def find(text):
        return [f.dossier for f in dossier_key.find(directory, text)]

    assert find("4711") == [hall, north]
    assert find(" 4712 ") == [daycare]
    assert find("000000000002") == [north]
    assert find("4711 Halle") == [hall]
    assert find("4713") == []
    assert find("") == []


# --- Dossiers of a type with the state of their key (for the nightly reconcile) ---------------

STATE = dossier_key.KeyState


def test_dossiers_of_the_type_with_key_state(tmp_path):
    """Every dossier with what came out when its key was read; loose files do not count, a
    duplicate dossier ID is listed like any other (the reconcile rule evaluates it)."""
    round_ = _locations(tmp_path)
    projects = round_.dossier_folder("Projekt")
    hall = _with_key(projects, "4711 Halle", "000000000001")
    copy = _with_key(projects, "4711 Halle - Kopie", "000000000001")
    without = _dossier(projects, "ohne Schlüssel")
    broken = _dossier(projects, "broken")
    _raw(broken, "{")
    without_id = _dossier(projects, "ohne ID")
    _raw(without_id, '{"number": "1"}')
    (projects / "lose Datei.txt").write_text("x", encoding="utf-8")

    dossiers = dossier_key.dossiers_of_type(projects, "Projekt")

    assert [(a.dossier, a.type, a.dossier_name, a.state) for a in dossiers] == [
        (hall, "Projekt", "4711 Halle", STATE.PRESENT),
        (copy, "Projekt", "4711 Halle - Kopie", STATE.PRESENT),
        (broken, "Projekt", "broken", STATE.UNREADABLE),
        (without_id, "Projekt", "ohne ID", STATE.UNREADABLE),
        (without, "Projekt", "ohne Schlüssel", STATE.MISSING),
    ]
    assert dossiers[0].key == _key(dossier_id="000000000001", folder_name="4711 Halle")
    assert dossiers[0].reason is None
    assert dossiers[2].key is None and "not JSON" in dossiers[2].reason
    assert dossiers[3].reason == "Key without a valid dossier ID"
    assert dossiers[4].key is None and dossiers[4].reason is None


def test_dossiers_of_the_type_locked_key_hits_only_this_dossier(tmp_path):
    """A key that cannot be opened at the moment is "nicht geöffnet" with a reason, never "fehlt"
    or "unlesbar", and the other dossiers are read."""
    round_ = _locations(tmp_path)
    projects = round_.dossier_folder("Projekt")
    locked = _with_key(projects, "4711 Halle", "000000000001")
    _with_key(projects, "4712 Kita", "000000000002")

    with access.locked(_file(locked)):
        dossiers = dossier_key.dossiers_of_type(projects, "Projekt")

    assert [(a.dossier_name, a.state) for a in dossiers] == [
        ("4711 Halle", STATE.NOT_OPENED),
        ("4712 Kita", STATE.PRESENT),
    ]
    assert dossiers[0].key is None and dossiers[0].reason


def test_dossiers_of_the_type_missing_folder_is_empty(tmp_path):
    round_ = _locations(tmp_path)
    assert dossier_key.dossiers_of_type(round_.dossier_folder("Projekt"), "Projekt") == ()


def test_dossiers_of_the_type_without_memory_raises(tmp_path):
    round_ = _locations(tmp_path)
    round_.memory.rmdir()
    with pytest.raises(OSError):
        dossier_key.dossiers_of_type(round_.dossier_folder("Projekt"), "Projekt")


def test_dossiers_of_the_type_folder_is_a_file_raises(tmp_path):
    """If the dossier folder of a type is not readable, there is no list, never an empty one."""
    round_ = _locations(tmp_path)
    projects = round_.dossier_folder("Projekt")
    projects.write_text("keine Akten", encoding="utf-8")
    with pytest.raises(OSError):
        dossier_key.dossiers_of_type(projects, "Projekt")


def test_dossiers_of_the_type_changes_nothing(tmp_path):
    round_ = _locations(tmp_path)
    projects = round_.dossier_folder("Projekt")
    broken = _dossier(projects, "broken")
    _raw(broken, "{")
    _dossier(projects, "without")
    beforehand = sorted((p, p.read_bytes() if p.is_file() else None) for p in projects.rglob("*"))

    dossier_key.dossiers_of_type(projects, "Projekt")

    assert sorted((p, p.read_bytes() if p.is_file() else None) for p in projects.rglob("*")) == (
        beforehand
    )
