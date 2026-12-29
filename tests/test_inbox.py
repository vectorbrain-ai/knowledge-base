"""Tests for `storage.inbox`: read requests and acknowledge them by moving.

Deep scan requests lie in the inbox itself, dossier requests under `hub`; asking for
one type never yields the other. Files starting with `_` are no request. A broken request
counts for the case from the file name. Requests are written by the workstation; the
tests therefore place them by hand.
"""

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.environment import access, fake_clock
from vbkb import domain
from vbkb.base import clock
from vbkb.storage import inbox

DEEP_SCAN = domain.RequestType.DEEP_SCAN
HUB = domain.RequestType.HUB
NOW = datetime(2030, 3, 4, 10, 20, 30, 123456)


def _place(
    box: Path, case: str, *, kind: str | None = None, folder: str = "", **fields: Any
) -> Path:
    """Places a request the way the workstation does it (UTF-8 without BOM)."""
    content = {"case": case, "computer": "PC-07", "time": "2030-03-04T07:58:00"}
    if kind is not None:
        content["type"] = kind
    content.update(fields)
    target = box / folder / f"{case}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(content), encoding="utf-8")
    return target


def _names(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


# --- Read --------------------------------------------------------------------------------------


def test_placed_request_is_the_next_with_case_machine_and_time(tmp_path):
    _place(tmp_path, "28_7041", kind="deep_scan", identifier="PC-07_meier")
    first = inbox.next_request(tmp_path, DEEP_SCAN)
    assert first == domain.Request(
        file="28_7041.json",
        type=DEEP_SCAN,
        case="28_7041",
        computer="PC-07",
        time=datetime(2030, 3, 4, 7, 58, 0),
        workplace="PC-07_meier",
    )


def test_without_request_there_is_no_next(tmp_path):
    assert inbox.next_request(tmp_path, DEEP_SCAN) is None
    assert inbox.next_request(tmp_path, HUB) is None
    assert inbox.requests(tmp_path / "gives_it_not", DEEP_SCAN) == []


def test_broken_request_counts_for_the_case_from_the_file_name(tmp_path):
    (tmp_path / "28_7041.json").write_text("{broken", encoding="utf-8")
    request = inbox.next_request(tmp_path, DEEP_SCAN)
    assert request is not None
    assert request.case == "28_7041"
    assert request.computer is None
    assert request.time is None
    assert request.workplace is None


@pytest.mark.parametrize(
    "content",
    [b"", b"[]", b'"text"', b"null", b'{"computer": "PC-07"}', b'{"case": ""}', b"\xff\xfe\x00"],
)
def test_every_unusable_request_counts_for_the_file_name(tmp_path, content):
    (tmp_path / "6284.json").write_bytes(content)
    request = inbox.next_request(tmp_path, DEEP_SCAN)
    assert (request.case, request.computer, request.time) == ("6284", None, None)


def test_broken_request_does_not_block_the_inbox(tmp_path):
    (tmp_path / "28_7041.json").write_text("{broken", encoding="utf-8")
    _place(tmp_path, "6284")
    cases = [a.case for a in inbox.requests(tmp_path, DEEP_SCAN)]
    assert sorted(cases) == ["28_7041", "6284"]
    inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, DEEP_SCAN))
    inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, DEEP_SCAN))
    assert inbox.next_request(tmp_path, DEEP_SCAN) is None


def test_request_placed_by_the_workstation_is_read(tmp_path):
    _place(tmp_path, "6284", kind="deep_scan", computer="PC-12", identifier="PC-12_schulz")
    request = inbox.next_request(tmp_path, DEEP_SCAN)
    assert request.case == "6284"
    assert request.computer == "PC-12"
    assert request.workplace == "PC-12_schulz"


def test_old_format_without_type_is_a_deep_scan_request(tmp_path):
    _place(tmp_path, "6284")
    assert inbox.next_request(tmp_path, DEEP_SCAN).type == DEEP_SCAN
    assert inbox.next_request(tmp_path, HUB) is None


def test_the_folder_determines_the_type_not_the_field(tmp_path):
    _place(tmp_path, "4711", kind="deep_scan", folder="hub")
    assert inbox.next_request(tmp_path, HUB).type == HUB
    assert inbox.next_request(tmp_path, DEEP_SCAN) is None


def test_request_with_bom_is_read(tmp_path):
    content = {"case": "4711", "computer": "PC-07", "identifier": "PC-07_meier"}
    (tmp_path / "4711.json").write_bytes(b"\xef\xbb\xbf" + json.dumps(content).encode("utf-8"))
    request = inbox.next_request(tmp_path, DEEP_SCAN)
    assert request.computer == "PC-07"
    assert request.workplace == "PC-07_meier"
    assert request.case == "4711"


def test_time_with_zone_is_converted_to_local_time(tmp_path):
    _place(tmp_path, "4711", time="2030-03-04T07:58:00+00:00")
    expected = datetime(2030, 3, 4, 7, 58, tzinfo=UTC).astimezone().replace(tzinfo=None)
    assert inbox.next_request(tmp_path, DEEP_SCAN).time == expected


def test_unreadable_time_is_no_time_the_rest_stays(tmp_path):
    _place(tmp_path, "4711", time="yesterday")
    request = inbox.next_request(tmp_path, DEEP_SCAN)
    assert request.time is None
    assert request.computer == "PC-07"


def test_case_of_the_file_may_be_a_folder_name(tmp_path):
    target = tmp_path / "Datei.json"
    target.write_text(json.dumps({"case": "28-7041 Abschnitt"}), encoding="utf-8")
    assert inbox.next_request(tmp_path, DEEP_SCAN).case == "28-7041 Abschnitt"


def test_oldest_first_broken_before_all(tmp_path):
    _place(tmp_path, "b", time="2030-03-04T09:00:00")
    _place(tmp_path, "a", time="2030-03-04T08:00:00")
    _place(tmp_path, "c", time="2030-03-04T08:00:00")
    (tmp_path / "z.json").write_text("broken", encoding="utf-8")
    assert [a.case for a in inbox.requests(tmp_path, DEEP_SCAN)] == [
        "z",
        "a",
        "c",
        "b",
    ]


# --- Traces ------------------------------------------------------------------------------------


def test_dossier_request_lies_in_the_subfolder_hub(tmp_path):
    _place(tmp_path, "4711", kind="hub", folder="hub")
    assert (tmp_path / "hub" / "4711.json").is_file()
    assert not (tmp_path / "4711.json").exists()
    assert inbox.next_request(tmp_path, HUB).case == "4711"


def test_deep_scan_requests_contain_no_dossier_request(tmp_path):
    _place(tmp_path, "4711", kind="hub", folder="hub")
    assert inbox.next_request(tmp_path, DEEP_SCAN) is None


def test_dossier_requests_contain_no_deep_scan_request(tmp_path):
    _place(tmp_path, "4711", kind="deep_scan")
    assert inbox.next_request(tmp_path, HUB) is None


def test_folders_in_the_inbox_are_no_request(tmp_path):
    for folder in ("hub", "_done", "_notices", "schein.json"):
        (tmp_path / folder).mkdir()
    assert inbox.requests(tmp_path, DEEP_SCAN) == []


def test_only_files_with_json_ending_are_requests(tmp_path):
    (tmp_path / "4711.txt").write_text("{}", encoding="utf-8")
    (tmp_path / "4711.json.tmp").write_text("{}", encoding="utf-8")
    (tmp_path / "4711.JSON").write_text("{}", encoding="utf-8")
    assert inbox.requests(tmp_path, DEEP_SCAN) == []


def test_file_with_underscore_at_the_start_is_no_request(tmp_path):
    (tmp_path / "_pulse.json").write_text(json.dumps({"alarm_min": 30}), encoding="utf-8")
    (tmp_path / "hub").mkdir()
    (tmp_path / "hub" / "_pulse.json").write_text("{}", encoding="utf-8")
    assert inbox.requests(tmp_path, DEEP_SCAN) == []
    assert inbox.requests(tmp_path, HUB) == []
    assert inbox.next_request(tmp_path, DEEP_SCAN) is None


def test_locked_request_is_unreadable_not_empty(tmp_path):
    target = _place(tmp_path, "4711")
    with access.locked(target), pytest.raises(OSError):
        inbox.requests(tmp_path, DEEP_SCAN)


# --- Pending -----------------------------------------------------------------------------------


def test_pending_names_both_kinds_with_their_time_and_opens_nothing(tmp_path):
    scan = _place(tmp_path, "4711")
    hub = _place(tmp_path, "4711", folder="hub")
    (tmp_path / "_pulse.json").write_text("{}", encoding="utf-8")
    (tmp_path / "4712.json.tmp").write_text("{}", encoding="utf-8")
    with access.locked(scan):
        assert inbox.pending(tmp_path) == {
            (DEEP_SCAN, "4711.json", scan.stat().st_mtime_ns),
            (HUB, "4711.json", hub.stat().st_mtime_ns),
        }


def test_pending_sees_the_same_request_asked_again(tmp_path):
    file = _place(tmp_path, "4711")
    before = inbox.pending(tmp_path)
    assert inbox.pending(tmp_path) == before
    os.utime(file, ns=(0, file.stat().st_mtime_ns + 1_000_000_000))
    assert len(inbox.pending(tmp_path) - before) == 1


def test_nothing_pending_without_inbox_or_after_the_receipt(tmp_path):
    assert inbox.pending(tmp_path / "missing") == frozenset()
    _place(tmp_path, "4711")
    inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, DEEP_SCAN))
    assert inbox.pending(tmp_path) == frozenset()


# --- Acknowledge -------------------------------------------------------------------------------


def test_acknowledging_moves_to_done_with_case_and_timestamp(tmp_path, monkeypatch):
    fake_clock.FakeClock(NOW).insert(monkeypatch, clock)
    _place(tmp_path, "28_7041")
    inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, DEEP_SCAN))
    assert not (tmp_path / "28_7041.json").exists()
    assert _names(tmp_path / "_done") == ["28_7041_20300304_102030_123456.json"]
    assert inbox.next_request(tmp_path, DEEP_SCAN) is None


def test_acknowledged_request_keeps_its_content(tmp_path):
    source = _place(tmp_path, "28_7041", identifier="PC-07_meier")
    content = source.read_bytes()
    inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, DEEP_SCAN))
    (done,) = (tmp_path / "_done").iterdir()
    assert done.read_bytes() == content


def test_dossier_request_is_acknowledged_into_hub_done(tmp_path):
    _place(tmp_path, "4711", folder="hub")
    inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, HUB))
    assert not (tmp_path / "hub" / "4711.json").exists()
    assert len(_names(tmp_path / "hub" / "_done")) == 1
    assert not (tmp_path / "_done").exists()


def test_dossier_acknowledgement_leaves_the_deep_scan_request(tmp_path):
    _place(tmp_path, "28_7041")
    _place(tmp_path, "28_7041", folder="hub")
    inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, HUB))
    assert (tmp_path / "28_7041.json").is_file()
    assert inbox.next_request(tmp_path, DEEP_SCAN).case == "28_7041"
    assert inbox.next_request(tmp_path, HUB) is None


def test_deep_scan_acknowledgement_leaves_the_dossier_request(tmp_path):
    _place(tmp_path, "28_7041")
    _place(tmp_path, "28_7041", folder="hub")
    inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, DEEP_SCAN))
    assert (tmp_path / "hub" / "28_7041.json").is_file()


def test_acknowledging_an_unknown_or_withdrawn_request_is_no_fault(tmp_path):
    _place(tmp_path, "4711")
    request = inbox.next_request(tmp_path, DEEP_SCAN)
    (tmp_path / "4711.json").unlink()
    inbox.acknowledge(tmp_path, request)
    inbox.acknowledge(tmp_path, request)
    assert inbox.requests(tmp_path, DEEP_SCAN) == []


def test_the_same_request_twice_is_acknowledged_separately(tmp_path, monkeypatch):
    state = fake_clock.FakeClock(NOW)
    state.insert(monkeypatch, clock)
    for _ in range(2):
        _place(tmp_path, "4711")
        inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, DEEP_SCAN))
        state.before_places(timedelta(microseconds=1))
    assert len(_names(tmp_path / "_done")) == 2


# --- Previous receipt --------------------------------------------------------------------------


def test_without_done_no_previous_receipt(tmp_path):
    _place(tmp_path, "4711", folder="hub")
    assert inbox.next_request(tmp_path, HUB).previous_receipt is None


def test_second_request_carries_the_youngest_receipt_of_the_same_file(tmp_path, monkeypatch):
    state = fake_clock.FakeClock(NOW)
    state.insert(monkeypatch, clock)
    for _ in range(2):
        _place(tmp_path, "4711", folder="hub")
        inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, HUB))
        state.before_places(timedelta(hours=1))
    _place(tmp_path, "4711", folder="hub")
    _place(tmp_path, "4712", folder="hub")
    first, secondary = inbox.requests(tmp_path, HUB)
    assert (first.file, first.previous_receipt) == ("4711.json", NOW + timedelta(hours=1))
    assert (secondary.file, secondary.previous_receipt) == ("4712.json", None)


def test_case_with_underscore_in_the_name_hits_only_its_receipt(tmp_path, monkeypatch):
    """The timestamp is read from the end of the name: `28_7041` is not `28` and not
    `28_7041_1`."""
    fake_clock.FakeClock(NOW).insert(monkeypatch, clock)
    done = tmp_path / "hub" / "_done"
    done.mkdir(parents=True)
    for name in (
        "28_20300305_080000_000000.json",
        "28_7041_1_20300306_080000_000000.json",
        "28_7041_kaputt.json",
        "28_7041_20300304_102030_123456.txt",
    ):
        (done / name).write_text("{}", encoding="utf-8")
    _place(tmp_path, "28_7041", folder="hub")
    assert inbox.next_request(tmp_path, HUB).previous_receipt is None
    (done / "28_7041_20300304_102030_123456.json").write_text("{}", encoding="utf-8")
    assert inbox.next_request(tmp_path, HUB).previous_receipt == NOW


def test_receipt_of_the_other_type_does_not_count(tmp_path):
    _place(tmp_path, "4711")
    inbox.acknowledge(tmp_path, inbox.next_request(tmp_path, DEEP_SCAN))
    _place(tmp_path, "4711", folder="hub")
    assert inbox.next_request(tmp_path, HUB).previous_receipt is None


def test_request_lies_without_expiry_date_until_the_receipt(tmp_path):
    _place(tmp_path, "4711", time="2001-01-01T00:00:00")
    assert inbox.next_request(tmp_path, DEEP_SCAN).case == "4711"
    assert (tmp_path / "4711.json").is_file()


def test_reading_changes_nothing(tmp_path):
    _place(tmp_path, "4711")
    _place(tmp_path, "4712", folder="hub")
    beforehand = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))
    inbox.requests(tmp_path, DEEP_SCAN)
    inbox.requests(tmp_path, HUB)
    afterwards = sorted(str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*"))
    assert beforehand == afterwards
    assert os.path.isfile(tmp_path / "4711.json")


# --- Contradictions of the workstations -------------------------------------------------------

DOSSIER_ID = "0123456789ab"
OTHER_ID = "ba9876543210"


def _place_findings(box: Path, name: str = "aaaaaa", *, id_: str = DOSSIER_ID) -> Path:
    content = {"dossier_id": id_, "computer": "PC-07", "time": "2030-03-04T07:58:00"}
    target = box / "findings" / f"{id_}_{name}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({**content, "findings": [{"id": "a3f9c1"}]}), encoding="utf-8")
    return target


def test_findings_with_dossier_machine_and_time(tmp_path):
    _place_findings(tmp_path)
    assert inbox.findings(tmp_path) == [
        inbox.FindingFile(
            file=f"{DOSSIER_ID}_aaaaaa.json",
            dossier_id=DOSSIER_ID,
            computer="PC-07",
            time=datetime(2030, 3, 4, 7, 58),
            findings=({"id": "a3f9c1"},),
        )
    ]
    assert inbox.findings(tmp_path / "missing") == []


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"[]",
        b"\xff\xfe\x00",
        b"[" * 100_000,
        b'{"findings": []}',
        json.dumps({"dossier_id": DOSSIER_ID, "findings": {}}).encode(),
        json.dumps({"dossier_id": OTHER_ID, "findings": []}).encode(),
        json.dumps({"dossier_id": "", "findings": []}).encode(),
    ],
)
def test_unusable_findings_carry_no_dossier(tmp_path, content):
    """Also a file whose name belongs to another dossier: the name decides what goes with a
    dossier."""
    _place_findings(tmp_path).write_bytes(content)
    (file,) = inbox.findings(tmp_path)
    assert file.dossier_id is None and file.findings == ()


@pytest.mark.parametrize("time", ["0001-01-01T00:00:00Z", "9999-12-31T23:59:59-12:00"])
def test_a_time_without_local_time_does_not_hold_up_the_others(tmp_path, time):
    """Whether the first one can be converted depends on the system and its zone."""
    bad = _place_findings(tmp_path)
    content = json.loads(bad.read_text(encoding="utf-8"))
    bad.write_text(json.dumps({**content, "time": time}), encoding="utf-8")
    good = _place_findings(tmp_path, "bbbbbb")
    first, second = inbox.findings(tmp_path)
    assert (first.file, first.findings) == (bad.name, ({"id": "a3f9c1"},))
    assert first.time is None or first.time.year == 1
    assert (second.file, second.time) == (good.name, datetime(2030, 3, 4, 7, 58))


def test_provisional_names_are_no_findings(tmp_path):
    for name in ("_x.json", ".x.json", "x.json.tmp"):
        _place_findings(tmp_path).rename(tmp_path / "findings" / name)
    assert inbox.findings(tmp_path) == []
    assert inbox.pending(tmp_path) == frozenset()


def test_locked_findings_cost_only_themselves(tmp_path, caplog):
    first = _place_findings(tmp_path)
    second = _place_findings(tmp_path, "bbbbbb")
    with access.locked(first):
        assert [f.file for f in inbox.findings(tmp_path)] == [second.name]
    assert first.name in caplog.text


def test_pending_names_findings_too(tmp_path):
    file = _place_findings(tmp_path)
    assert inbox.pending(tmp_path) == {("findings", file.name, file.stat().st_mtime_ns)}
    assert inbox.requests(tmp_path, DEEP_SCAN) == [] and inbox.requests(tmp_path, HUB) == []


def test_findings_move_to_done_beside_them(tmp_path, monkeypatch):
    fake_clock.FakeClock(NOW).insert(monkeypatch, clock)
    _place_findings(tmp_path)
    (file,) = inbox.findings(tmp_path)
    inbox.findings_done(tmp_path, file)
    inbox.findings_done(tmp_path, file)  # already taken away: silent
    assert inbox.findings(tmp_path) == []
    assert _names(tmp_path / "findings" / "_done") == [
        f"{DOSSIER_ID}_aaaaaa_20300304_102030_123456.json"
    ]


def test_findings_of_a_dossier_go_waiting_and_done(tmp_path):
    for id_ in (DOSSIER_ID, OTHER_ID):
        _place_findings(tmp_path, id_=id_)
    for file in inbox.findings(tmp_path):
        inbox.findings_done(tmp_path, file)
    for id_ in (DOSSIER_ID, OTHER_ID):
        _place_findings(tmp_path, "bbbbbb", id_=id_)

    assert inbox.findings_remove(tmp_path, DOSSIER_ID) is True
    assert _names(tmp_path / "findings") == ["_done", f"{OTHER_ID}_bbbbbb.json"]
    assert [name[:12] for name in _names(tmp_path / "findings" / "_done")] == [OTHER_ID]
    assert inbox.findings_remove(tmp_path, DOSSIER_ID) is False
    assert inbox.findings_remove(tmp_path / "missing", DOSSIER_ID) is False
