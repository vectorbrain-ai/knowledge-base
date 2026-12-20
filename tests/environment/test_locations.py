"""Fresh locations per test and the customization as an argument."""

import json
import os
from datetime import datetime

from tests.environment import locations as location_tool


def _under(path: str, root) -> bool:
    return os.path.commonpath([os.path.abspath(path), str(root)]) == str(root)


def test_fresh_locations_are_empty_and_separate(tmp_path):
    locations = location_tool.fresh_locations(tmp_path / "one")
    for location in (locations.memory, locations.work_dir, locations.log_folder):
        assert location.is_dir()
        assert list(location.iterdir()) == []
    other = location_tool.fresh_locations(tmp_path / "two")
    all_ = {locations.memory, locations.work_dir, locations.log_folder, locations.file_store}
    all_ |= {other.memory, other.work_dir, other.log_folder, other.file_store}
    assert len(all_) == 8


def test_file_store_has_the_sample_cases(tmp_path):
    locations = location_tool.fresh_locations(tmp_path)
    for kind, folder_name, files in location_tool.EXAMPLE_CASES:
        case = locations.volume(kind) / folder_name
        assert case.is_dir(), case
        for rel_path, content in files.items():
            file = case / rel_path
            assert file.read_bytes() == location_tool.as_bytes(content)
            assert file.stat().st_mtime == location_tool.EXAMPLE_TIME.timestamp()
    types = {kind for kind, _, _ in location_tool.EXAMPLE_CASES}
    assert sorted(p.name for p in locations.file_store.iterdir()) == sorted(
        locations.volume(kind).name for kind in types
    )


def test_customization_is_a_file_in_the_test_folder_with_the_test_locations(tmp_path, monkeypatch):
    foreign = tmp_path / "foreign.json"
    foreign.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("VBKB_ANPASSUNG", str(foreign))
    locations = location_tool.fresh_locations(tmp_path / "test")

    assert _under(str(locations.config), tmp_path / "test")
    values = json.loads(locations.config.read_text(encoding="utf-8"))
    machine = values["machine"]
    assert machine["memory"] == str(locations.memory)
    assert machine["work_dir"] == str(locations.work_dir)
    assert machine["log_folder"] == str(locations.log_folder)
    for entry in machine["volumes"]:
        assert entry["path"] == str(locations.volume(entry["type"]))
    assert {q["type"] for q in values["storage"]["sources"]} == {
        e["type"] for e in machine["volumes"]
    }
    for path in (machine["memory"], machine["work_dir"], machine["log_folder"]):
        assert _under(path, tmp_path / "test")
    assert foreign.read_text(encoding="utf-8") == "{}"


def test_changing_customization_merges_field_by_field(tmp_path):
    locations = location_tool.fresh_locations(tmp_path, config={"company": {"name": "Probe GmbH"}})
    values = locations.config_read()
    assert values["company"] == {"name": "Probe GmbH"}

    locations.config_change({"machine": {"worker": 2}, "storage": {"blocklist": []}})
    values = locations.config_read()
    assert values["machine"]["worker"] == 2
    assert values["machine"]["memory"] == str(locations.memory)
    assert values["storage"]["blocklist"] == []
    assert values["storage"]["sources"]

    locations.config_change({"storage": {"sources": []}})
    assert locations.config_read()["storage"]["sources"] == []


def test_customization_can_be_written_raw_and_removed(tmp_path):
    locations = location_tool.fresh_locations(tmp_path)
    locations.config_raw("{ kaputt")
    assert locations.config.read_text(encoding="utf-8") == "{ kaputt"
    locations.config_raw(None)
    assert not locations.config.exists()


def test_create_case_with_own_files_and_time(tmp_path):
    locations = location_tool.fresh_locations(tmp_path, example=False)
    assert all(
        [e.name for e in locations.volume(kind).iterdir()] == ["_volume_marker"]
        for kind in locations.types
    )
    time = datetime(2031, 5, 6, 7, 8, 9)
    case = locations.case_create(
        "Projekt",
        "4711_Probe",
        {"a.txt": "Text", "Unter/b.bin": b"\x00\x01"},
        time=time,
    )
    assert case == locations.volume("Projekt") / "4711_Probe"
    assert (case / "a.txt").read_text(encoding="utf-8") == "Text"
    assert (case / "Unter" / "b.bin").read_bytes() == b"\x00\x01"
    for path in (case, case / "Unter", case / "a.txt"):
        assert path.stat().st_mtime == time.timestamp()
