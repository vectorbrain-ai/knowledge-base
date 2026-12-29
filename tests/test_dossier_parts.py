"""Tests of `storage.dossier_parts`: state, snippets and text blocks of a dossier under the lock."""

import json
import threading
import time

import pytest

from tests.environment import access, places
from tests.environment import locations as test_locations
from vbkb.base import locks
from vbkb.config import settings
from vbkb.storage import dossier_parts

CHECK_A = "a" * 64
CHECK_B = "b" * 64


def _dossier(tmp_path):
    dossier = tmp_path / "Projekte" / "4711 Musterhalle"
    dossier.mkdir(parents=True)
    return dossier


def _round(tmp_path, config=None):
    locations = test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)
    return settings.for_round(settings.start(locations.config))


def _state(**fields):
    state = {
        "remarks": [],
        "type": "Projekt",
        "num": "4711",
        "name": "Musterhalle",
        "folder_path": "P:\\Projekte\\4711 Musterhalle",
        "incorporated_until": None,
        "base": None,
        "parties_base": None,
        "still_not_incorporated": None,
        "count_documents": 0,
        "tags": ["company", "case"],
    }
    state.update(fields)
    return state


def _create(tmp_path, **fields):
    dossier = _dossier(tmp_path)
    assert dossier_parts.state_create(dossier, _state(**fields))
    return dossier


def _files(dossier):
    return {
        p.relative_to(dossier).as_posix(): p.read_bytes()
        for p in sorted(dossier.rglob("*"))
        if p.is_file() and p.name != ".lock"
    }


# --- new state and creating -------------------------------------------------------------------


def test_new_state_as_in_the_memory(tmp_path):
    round_ = _round(tmp_path, {"company": {"tag": "company"}})
    state = dossier_parts.new_state(
        round_, kind="Projekt", num="6411", name="Nordwiek", folder_path="C:\\p\\6411 Nordwiek"
    )
    assert list(state) == [
        "remarks",
        "type",
        "num",
        "name",
        "folder_path",
        "incorporated_until",
        "base",
        "parties_base",
        "still_not_incorporated",
        "count_documents",
        "tags",
    ]
    assert state == _state(num="6411", name="Nordwiek", folder_path="C:\\p\\6411 Nordwiek")
    dossier = _dossier(tmp_path)
    assert dossier_parts.state_create(dossier, state)
    text = (dossier / "_Parts" / "state.json").read_text(encoding="utf-8")
    assert text == json.dumps(state, ensure_ascii=False, indent=2) + "\n"
    assert text.startswith('{\n  "remarks": [],\n  "type": "Projekt",\n')


def test_setting_keyword_empty_and_dossier_tags(tmp_path):
    round_ = _round(tmp_path, {"company": {"tag": ""}, "dossier": {"tags": ["dossier", "bau"]}})
    state = dossier_parts.new_state(round_, kind="Projekt", num="1", name="x", folder_path="C:\\x")
    assert state["tags"] == ["dossier", "bau"]
    round_ = _round(tmp_path / "two", {"company": {"tag": "pattern"}})
    state = dossier_parts.new_state(round_, kind="Projekt", num="1", name="x", folder_path="C:\\x")
    assert state["tags"] == ["pattern", "case"]


def test_create_returns_skeleton_and_is_exclusive(tmp_path):
    dossier = _create(tmp_path)
    beforehand = _files(dossier)
    assert dossier_parts.is_skeleton(dossier_parts.state_read(dossier))
    assert dossier_parts.state_create(dossier, _state(type="Angebot", count_documents=9)) is False
    assert _files(dossier) == beforehand
    assert dossier_parts.state_read(dossier)["type"] == "Projekt"


def test_broken_state_counts_as_missing_and_is_created_anew(tmp_path):
    dossier = _dossier(tmp_path)
    folder = dossier_parts.parts_folder(dossier)
    folder.mkdir()
    (folder / "state.json").write_text("{broken", encoding="utf-8")
    assert dossier_parts.state_read(dossier) is None
    assert dossier_parts.state_create(dossier, _state())
    assert dossier_parts.state_read(dossier) == _state()


def test_create_without_dossier_raises_and_creates_nothing(tmp_path):
    dossier = tmp_path / "Projekte" / "missing"
    with pytest.raises(FileNotFoundError):
        dossier_parts.state_create(dossier, _state())
    assert not dossier.exists()


def test_create_checks_the_state(tmp_path):
    dossier = _dossier(tmp_path)
    with pytest.raises(ValueError):
        dossier_parts.state_create(dossier, {"type": "Projekt"})
    assert not (dossier / "_Parts" / "state.json").exists()


# --- Read state: valid or missing -------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"{",
        b"[]",
        b"null",
        b"\xff\xfe{}",
        b"{}",
        json.dumps({"num": "1", "name": "x", "folder_path": "x"}).encode(),
        json.dumps(_state(type="")).encode(),
        json.dumps(_state(type=None)).encode(),
        json.dumps(_state(num=4711)).encode(),
        json.dumps(_state(count_documents=-1)).encode(),
        json.dumps(_state(count_documents=True)).encode(),
        json.dumps(_state(count_documents="3")).encode(),
        json.dumps(_state(base=["short"])).encode(),
        json.dumps(_state(base="a" * 64)).encode(),
        json.dumps(_state(incorporated_until="01.12.2026")).encode(),
        json.dumps(_state(incorporated_until="2026-02-30")).encode(),
        json.dumps(_state(change_until="2026-12-05T14:30:00")).encode(),
        json.dumps(_state(tags="company")).encode(),
        json.dumps(_state(remarks=[1])).encode(),
        json.dumps(_state(parties_base="ABC")).encode(),
    ],
)
def test_invalid_state_is_missing(tmp_path, content):
    dossier = _dossier(tmp_path)
    dossier_parts.parts_folder(dossier).mkdir()
    (dossier_parts.parts_folder(dossier) / "state.json").write_bytes(content)
    assert dossier_parts.state_read(dossier) is None
    assert dossier_parts.is_filled(dossier_parts.state_read(dossier)) is False


def test_full_state_with_all_fields_is_valid(tmp_path):
    state = _state(
        incorporated_until="2026-12-01",
        base=[CHECK_A, CHECK_B],
        parties_base=CHECK_A,
        still_not_incorporated="2026-12-06",
        change_until="2026-12-05T14:30",
        facts_fingerprint=CHECK_B,
        facts_missing=["missing: Auftraggeber"],
        facts_from_notes=None,
        facts_not_adopt=["x"],
        rewrite=["header"],
        remarks=["> [!info] hervorgegangen aus Angebot **29_7190**"],
        refs=["Plan"],
        excluded="2026-12-07",
        from_hand="stays",
    )
    dossier = _dossier(tmp_path)
    dossier_parts.parts_folder(dossier).mkdir()
    (dossier_parts.parts_folder(dossier) / "state.json").write_text(
        "\ufeff" + json.dumps(state), encoding="utf-8"
    )
    assert dossier_parts.state_read(dossier) == state


def test_state_missing(tmp_path):
    assert dossier_parts.state_read(_dossier(tmp_path)) is None
    assert dossier_parts.state_read(tmp_path / "gibt es nicht") is None


def test_locked_state_raises(tmp_path):
    dossier = _create(tmp_path)
    with access.locked(dossier / "_Parts" / "state.json"), pytest.raises(OSError):
        dossier_parts.state_read(dossier)


# --- filled and skeleton ----------------------------------------------------------------------


def test_dossier_is_filled_false_for_skeleton(tmp_path):
    state = dossier_parts.state_read(_create(tmp_path))
    assert dossier_parts.is_filled(state) is False
    assert dossier_parts.is_skeleton(state) is True


def test_dossier_is_filled_true_for_filled_dossier(tmp_path):
    dossier = _create(tmp_path)
    dossier_parts.change(
        dossier,
        lambda _: dossier_parts.Change(
            state={"base": [CHECK_A], "incorporated_until": "2026-12-01"},
            parts={"header": {"auftraggeber": "Muster"}, "key_figures": {"location": "Halle"}},
            texts={dossier_parts.INVENTORY: "Gesamt: 1 Datei\n"},
        ),
    )
    state = dossier_parts.state_read(dossier)
    assert dossier_parts.is_filled(state) is True
    assert dossier_parts.is_skeleton(state) is False


def test_dossier_is_filled_false_when_file_is_missing(tmp_path):
    state = dossier_parts.state_read(tmp_path / "Projekte" / "gibt es nicht")
    assert dossier_parts.is_filled(state) is False
    assert dossier_parts.is_skeleton(state) is False


def test_dossier_is_skeleton_recognizes_skeleton_and_filled(tmp_path):
    assert dossier_parts.is_skeleton(_state()) is True
    assert dossier_parts.is_skeleton(_state(base=[CHECK_A])) is False


def test_filled_only_with_basis(tmp_path):
    assert dossier_parts.is_filled(_state(base=[])) is True
    assert dossier_parts.is_filled(_state(incorporated_until="2026-12-01")) is False
    assert dossier_parts.is_filled(None) is False


# --- Read parts -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [b"", b"{", b"[1, 2]", b'"text"', b"null", b'```json\n{"a": 1}\n```\n', b"\xff\xfe"],
    ids=["empty", "broken", "list", "text", "null", "code_fence", "none_utf8"],
)
def test_broken_and_non_object_snippets_are_missing(tmp_path, content):
    dossier = _create(tmp_path)
    (dossier / "_Parts" / "key_figures.json").write_bytes(content)
    (dossier / "_Parts" / "header.json").write_bytes(content)
    parts = dossier_parts.read(dossier, ["key_figures", "header", "status"])
    assert parts.parts == {"key_figures": None, "header": None, "status": None}


def test_rightfully_empty_snippet_is_there(tmp_path):
    dossier = _create(tmp_path)
    (dossier / "_Parts" / "key_figures.json").write_text("{}", encoding="utf-8")
    parts = dossier_parts.read(dossier, ["key_figures", "about_what"])
    assert parts.parts == {"key_figures": {}, "about_what": None}


def test_old_md_part_does_not_count(tmp_path):
    dossier = _create(tmp_path)
    (dossier / "_Parts" / "key_figures.md").write_text("Auftraggeber: Muster", encoding="utf-8")
    assert dossier_parts.read(dossier, ["key_figures"]).parts == {"key_figures": None}


@pytest.mark.parametrize(
    "name", ["state", "State", "key", "further", "inventory", "edit", "a.b", "", "ä"]
)
def test_part_names_are_checked(tmp_path, name):
    dossier = _create(tmp_path)
    with pytest.raises(ValueError):
        dossier_parts.read(dossier, [name])
    with pytest.raises(ValueError):
        dossier_parts.change(dossier, lambda _: dossier_parts.Change(parts={name: {}}))
    with pytest.raises(ValueError):
        dossier_parts.change(dossier, lambda _: None, names=[name])


def test_findings_are_a_reserved_json_part(tmp_path):
    dossier = _create(tmp_path)
    name = dossier_parts.FINDINGS
    assert name == "findings" and name in dossier_parts.RESERVED
    content = {"findings": [{"id": "a3f9c1"}]}
    dossier_parts.change(dossier, lambda _: dossier_parts.Change(parts={name: content}))
    assert (dossier / "_Parts" / "findings.json").is_file()
    assert dossier_parts.read(dossier, [name]).parts == {name: content}


def test_locked_snippet_raises(tmp_path):
    dossier = _create(tmp_path)
    (dossier / "_Parts" / "key_figures.json").write_text("{}", encoding="utf-8")
    with access.locked(dossier / "_Parts" / "key_figures.json"), pytest.raises(OSError):
        dossier_parts.read(dossier, ["key_figures"])


def test_processing_is_read_along(tmp_path):
    dossier = _create(tmp_path)
    sentence = (
        "Nicht möglich: Akte am 05.12. zweimal nicht aufbereitet — die KI-Sitzung ist mit "
        "einem Fehler abgebrochen.\n"
    )
    parts = dossier_parts.change(
        dossier, lambda _: dossier_parts.Change(texts={dossier_parts.EDIT: sentence})
    )
    assert parts.edit == sentence
    assert dossier_parts.read(dossier).edit == sentence
    assert (dossier / "_Parts" / "edit.md").read_text(encoding="utf-8") == sentence
    assert dossier_parts.read(dossier).inventory is None


# --- change in one step -----------------------------------------------------------------------


def test_change_state_field_note_and_part_in_one_step(tmp_path):
    dossier = _create(tmp_path)
    remark = "> [!info] hervorgegangen aus Angebot **29_7190**"

    def calculate(_):
        return dossier_parts.Change(
            state={"count_documents": 12},
            remarks=(remark, remark),
            parts={"key_figures": {"location": "Halle"}},
        )

    parts = dossier_parts.change(dossier, calculate, names=["key_figures"])
    parts = dossier_parts.change(dossier, calculate, names=["key_figures"])
    assert parts.state["count_documents"] == 12
    assert parts.state["remarks"] == [remark]
    assert parts.parts == {"key_figures": {"location": "Halle"}}
    assert list(parts.state) == list(_state())
    was_read = json.loads((dossier / "_Parts" / "key_figures.json").read_text(encoding="utf-8"))
    assert was_read == {"location": "Halle"}


def test_new_fields_at_the_end_old_ones_keep_their_place(tmp_path):
    dossier = _create(tmp_path)
    parts = dossier_parts.change(
        dossier,
        lambda _: dossier_parts.Change(state={"count_documents": 3, "excluded": "2026-12-07"}),
    )
    assert list(parts.state) == [*_state(), "excluded"]
    assert parts.state["count_documents"] == 3


@pytest.mark.parametrize("value", [None, "2026-12-07T02:14:09", "2026-12-07"])
def test_state_with_the_former_deep_scan_field_stays_valid(tmp_path, value):
    dossier = _create(tmp_path, incorporated_until="2026-12-01", base=[], deep_scan_state=value)
    dossier_parts.change(dossier, lambda _: dossier_parts.Change(state={"count_documents": 3}))
    state = dossier_parts.state_read(dossier)
    assert dossier_parts.is_filled(state)
    assert (state["incorporated_until"], state["count_documents"]) == ("2026-12-01", 3)


def test_change_state_with_function_computes_against_the_current_state(tmp_path):
    dossier = _create(tmp_path)
    dossier_parts.change(dossier, lambda _: dossier_parts.Change(state={"count_documents": 5}))
    seen = []

    def calculate(parts):
        seen.append(parts.state["count_documents"])
        return dossier_parts.Change(state={"count_documents": parts.state["count_documents"] + 1})

    dossier_parts.change(dossier, calculate)
    assert seen == [5]
    assert dossier_parts.state_read(dossier)["count_documents"] == 6


def test_without_change_nothing_is_written(tmp_path):
    dossier = _create(tmp_path)
    dossier_parts.change(
        dossier,
        lambda _: dossier_parts.Change(parts={"key_figures": {"a": 1}}),
        names=["key_figures"],
    )
    times = {p: p.stat().st_mtime_ns for p in (dossier / "_Parts").iterdir() if p.suffix}
    for calculate in (
        lambda _: None,
        lambda _: dossier_parts.Change(),
        lambda _: dossier_parts.Change(
            state={"count_documents": 0}, parts={"key_figures": {"a": 1}}
        ),
    ):
        dossier_parts.change(dossier, calculate)
    assert {p: p.stat().st_mtime_ns for p in times} == times


def test_part_none_deletes_the_file(tmp_path):
    dossier = _create(tmp_path)
    dossier_parts.change(
        dossier,
        lambda _: dossier_parts.Change(
            parts={"key_figures": {"a": 1}}, texts={dossier_parts.EDIT: "Nicht möglich: …\n"}
        ),
    )
    parts = dossier_parts.change(
        dossier,
        lambda _: dossier_parts.Change(
            parts={"key_figures": None}, texts={dossier_parts.EDIT: None}
        ),
        names=["key_figures"],
    )
    assert parts.parts == {"key_figures": None}
    assert parts.edit is None
    assert sorted(p.name for p in (dossier / "_Parts").iterdir()) == [".lock", "state.json"]
    dossier_parts.change(
        dossier,
        lambda _: dossier_parts.Change(
            parts={"key_figures": None}, texts={dossier_parts.EDIT: None}
        ),
    )


def test_inventory_header_and_parties(tmp_path):
    dossier = _create(tmp_path)
    items = {"parties": [{"role": ["Auftraggeber"], "company": "Muster"}]}
    parts = dossier_parts.change(
        dossier,
        lambda _: dossier_parts.Change(
            parts={"header": {"auftraggeber": "Muster"}, "parties_list": items},
            texts={dossier_parts.INVENTORY: "> [!note] Vom Skript gesetzt\n\nGesamt: 1 Datei\n"},
        ),
        names=["header", "parties_list"],
    )
    assert parts.parts == {"header": {"auftraggeber": "Muster"}, "parties_list": items}
    assert parts.inventory == "> [!note] Vom Skript gesetzt\n\nGesamt: 1 Datei\n"
    assert (dossier / "_Parts" / "header.json").read_text(encoding="utf-8") == (
        '{\n  "auftraggeber": "Muster"\n}\n'
    )


@pytest.mark.parametrize(
    "change",
    [
        dossier_parts.Change(state={"type": None}),
        dossier_parts.Change(state={"count_documents": -1}),
        dossier_parts.Change(state={"base": "x"}),
        dossier_parts.Change(parts={"key_figures": [1]}),
        dossier_parts.Change(parts={"key_figures": {"a": float("nan")}}),
        dossier_parts.Change(parts={"key_figures": {"a": object()}}),
        dossier_parts.Change(texts={dossier_parts.INVENTORY: b"bytes"}),
        dossier_parts.Change(texts={"further": "von Hand"}),
        dossier_parts.Change(remarks=("ok", 3)),
    ],
)
def test_invalid_change_writes_nothing(tmp_path, change):
    dossier = _create(tmp_path)
    beforehand = _files(dossier)
    with pytest.raises(ValueError):
        dossier_parts.change(dossier, lambda _: change)
    assert _files(dossier) == beforehand


def test_change_without_state_creates_state_from_the_fields(tmp_path):
    dossier = _dossier(tmp_path)
    parts = dossier_parts.change(dossier, lambda old: dossier_parts.Change(state=_state()))
    assert parts.state == _state()
    with pytest.raises(ValueError):
        dossier_parts.change(
            _dossier(tmp_path / "b"), lambda _: dossier_parts.Change(remarks=("x",))
        )


def test_change_without_dossier_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        dossier_parts.change(tmp_path / "missing", lambda _: dossier_parts.Change(state=_state()))
    assert not (tmp_path / "missing").exists()


# --- All or nothing ---------------------------------------------------------------------------


def _filled(tmp_path):
    dossier = _create(tmp_path, base=[CHECK_A], facts_fingerprint=CHECK_A)
    dossier_parts.change(
        dossier,
        lambda _: dossier_parts.Change(
            parts={"key_figures": {"location": "old"}, "status": {"state": "old"}},
            texts={dossier_parts.INVENTORY: "alt\n"},
        ),
    )
    return dossier


def _new_answer(_):
    return dossier_parts.Change(
        state={"facts_fingerprint": CHECK_B, "count_documents": 3},
        parts={"key_figures": {"location": "new"}, "status": None, "about_what": {"text": "new"}},
        texts={dossier_parts.INVENTORY: "neu\n", dossier_parts.EDIT: "Nicht möglich: x\n"},
    )


@pytest.mark.parametrize("on", [1, 2, 3])
def test_if_writing_fails_old_parts_and_old_state_remain(tmp_path, monkeypatch, on):
    dossier = _filled(tmp_path)
    beforehand = _files(dossier)
    places.feed(monkeypatch, "vbkb.base.files.write_bytes", error=places.disk_full(), on=on)
    with pytest.raises(OSError):
        dossier_parts.change(dossier, _new_answer)
    assert _files(dossier) == beforehand
    assert dossier_parts.state_read(dossier)["facts_fingerprint"] == CHECK_A


def test_if_deleting_fails_everything_remains(tmp_path, monkeypatch):
    dossier = _filled(tmp_path)
    beforehand = _files(dossier)
    places.feed(monkeypatch, "os.remove", error=PermissionError(13, "locked"))
    with pytest.raises(PermissionError):
        dossier_parts.change(dossier, _new_answer)
    assert _files(dossier) == beforehand


def test_if_the_page_fails_the_dossier_stays_as_before(tmp_path):
    dossier = _filled(tmp_path)
    beforehand = _files(dossier)
    seen = []

    def page_build(parts):
        seen.append(parts.state["facts_fingerprint"])
        raise OSError("Seite nicht geschrieben")

    with pytest.raises(OSError, match="Seite"):
        dossier_parts.change(dossier, _new_answer, afterwards=page_build)
    assert seen == [CHECK_B]
    assert _files(dossier) == beforehand


def test_afterwards_sees_the_new_parts_under_the_lock(tmp_path):
    dossier = _filled(tmp_path)
    seen = []

    def page_build(parts):
        assert locks.occupied(dossier / "_Parts" / ".lock")
        seen.append((parts.parts, parts.inventory))

    dossier_parts.change(dossier, _new_answer, names=["key_figures"], afterwards=page_build)
    assert seen == [
        (
            {"key_figures": {"location": "new"}, "status": None, "about_what": {"text": "new"}},
            "neu\n",
        )
    ]


# --- Lock -------------------------------------------------------------------------------------


def test_lock_of_the_dossier_can_be_reentered_in_the_same_flow(tmp_path):
    dossier = _create(tmp_path)
    foreign_finished = threading.Event()

    def foreign():
        dossier_parts.change(dossier, lambda _: dossier_parts.Change(state={"count_documents": 2}))
        foreign_finished.set()

    with dossier_parts.lock(dossier):
        begin = time.monotonic()
        dossier_parts.change(dossier, lambda _: dossier_parts.Change(state={"count_documents": 1}))
        assert time.monotonic() - begin < 1
        thread = threading.Thread(target=foreign)
        thread.start()
        assert not foreign_finished.wait(0.5)
        assert dossier_parts.state_read(dossier)["count_documents"] == 1
    thread.join(5)
    assert foreign_finished.is_set()
    assert dossier_parts.state_read(dossier)["count_documents"] == 2


def test_ingest_and_publish_lose_nothing(tmp_path):
    dossier = _create(tmp_path)
    error = []

    def tally(field, times):
        try:
            for _ in range(times):
                dossier_parts.change(
                    dossier,
                    lambda t: dossier_parts.Change(
                        state={field: (t.state.get(field) or 0) + 1},
                        remarks=(f"{field}-vermerk",),
                    ),
                )
        except BaseException as f:  # the test collects every error of the threads
            error.append(f)

    threads = [
        threading.Thread(target=tally, args=("count_documents", 15)),
        threading.Thread(target=tally, args=("counter_session", 15)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert error == []
    state = dossier_parts.state_read(dossier)
    assert (state["count_documents"], state["counter_session"]) == (15, 15)
    assert sorted(state["remarks"]) == ["count_documents-vermerk", "counter_session-vermerk"]
