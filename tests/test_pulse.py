"""Tests for `storage.pulse`: always write `_puls.json` whole and atomically, without lock,
without blocks.

Another module computes what is in the file; here it is only about writing: location in the
inbox, the whole file replaces even a broken one, if writing fails, everything stays as it was.
"""

import json
from pathlib import Path

import pytest

from tests.environment import places
from vbkb.storage import pulse

STATE = {
    "base_scan": {"time": "2030-03-04T08:15:03", "process": 0},
    "alarm_min": 30,
    "faults": {},
}


def _content(box: Path) -> object:
    return json.loads((box / "_pulse.json").read_text(encoding="utf-8"))


def _files(box: Path) -> list[str]:
    return sorted(p.name for p in box.iterdir())


def test_heartbeat_lies_in_the_inbox_as_pulse_json(tmp_path):
    pulse.write(tmp_path, STATE)
    assert _files(tmp_path) == ["_pulse.json"]
    assert pulse.path(tmp_path) == tmp_path / "_pulse.json"
    assert _content(tmp_path) == STATE


def test_nothing_is_created_besides_the_file(tmp_path):
    pulse.write(tmp_path, STATE)
    pulse.write(tmp_path, STATE)
    assert _files(tmp_path) == ["_pulse.json"]


def test_zeros_are_a_heartbeat_idle_is_written(tmp_path):
    pulse.write(tmp_path, {"base_scan": {"time": "2030-03-04T08:15:03", "process": 0}})
    assert _content(tmp_path)["base_scan"]["process"] == 0


def test_format_is_indented_utf8_with_line_ending(tmp_path):
    pulse.write(tmp_path, {"notices": {"enabled": True, "sender": "Scanner Halle Süd"}})
    text = (tmp_path / "_pulse.json").read_bytes().decode("utf-8")
    assert "Süd" in text
    assert text.startswith('{\n  "notices"')
    assert text.endswith("}\n")


def test_whole_file_is_replaced_no_blocks_remain(tmp_path):
    pulse.write(tmp_path, {"base_scan": {"time": "x"}, "deep_scan": {"time": "y"}})
    pulse.write(tmp_path, {"base_scan": {"time": "z"}})
    assert _content(tmp_path) == {"base_scan": {"time": "z"}}


def test_broken_file_is_replaced(tmp_path):
    (tmp_path / "_pulse.json").write_text("{kein json", encoding="utf-8")
    pulse.write(tmp_path, STATE)
    assert _content(tmp_path) == STATE


def test_writing_takes_no_lock(tmp_path, monkeypatch):
    short = places.with_write(monkeypatch, "vbkb.base.locks.short")
    long = places.with_write(monkeypatch, "vbkb.base.locks.take")
    pulse.write(tmp_path, STATE)
    assert short.calls == []
    assert long.calls == []
    assert _files(tmp_path) == ["_pulse.json"]


def test_failed_write_keeps_the_old_file(tmp_path, monkeypatch):
    pulse.write(tmp_path, {"old": True})
    beforehand = (tmp_path / "_pulse.json").read_bytes()
    places.feed(monkeypatch, "os.replace", error=places.disk_full(), permanent=True)
    with pytest.raises(OSError):
        pulse.write(tmp_path, STATE)
    assert (tmp_path / "_pulse.json").read_bytes() == beforehand
    assert _files(tmp_path) == ["_pulse.json"]


def test_failed_write_without_file_creates_none(tmp_path, monkeypatch):
    places.feed(monkeypatch, "os.replace", error=places.disk_full(), permanent=True)
    with pytest.raises(OSError):
        pulse.write(tmp_path, STATE)
    assert _files(tmp_path) == []


def test_missing_inbox_is_not_created(tmp_path):
    box = tmp_path / "Gedaechtnis" / "_Requests"
    with pytest.raises(FileNotFoundError):
        pulse.write(box, STATE)
    assert not (tmp_path / "Gedaechtnis").exists()
