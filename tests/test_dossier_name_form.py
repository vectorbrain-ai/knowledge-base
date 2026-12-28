"""The Unicode form of dossier names, end to end: a folder a Mac stored in decomposed form gets a
dossier in composed form, and a dossier from an older version moves there with everything in it.
"""

import dataclasses
import logging
import shutil
import types
import unicodedata
from datetime import datetime
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb.base import rel_path_text
from vbkb.config import locations, settings
from vbkb.flows import run
from vbkb.rules import key_rule, series_rule
from vbkb.storage import analyses, dossier_key, dossier_sheets, file_store, ledger, manifest
from vbkb.tasks import dossier_assignment, task_list

COMPOSED = "4412 Müller Núñez"
DECOMPOSED = unicodedata.normalize("NFD", COMPOSED)
NOTES = "_Notes.md"


@pytest.fixture
def location(tmp_path):
    source = {
        "type": "Projekt",
        "number_pattern": r"^(?P<number>\d{4}) (?P<name>.+)$",
        "name_underscores": False,
    }
    config = {"storage": {"sources": [source]}, "machine": {"worker": 2}}
    fresh = test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)
    yield fresh
    if (fresh.log_folder / ledger.FILE_NAME).exists():
        ledger.close(ledger.open_ledger(fresh.log_folder))


def _case(location, name: str) -> Path:
    return location.case_create("Projekt", name, {f"Pläne/{name[:4]}.txt": f"{name}\n"})


def _sweep(location) -> run.Iteration:
    result = run.sweep(location.config)
    assert result.outcome is run.Outcome.FINISHED and not result.failed, result
    return result


def _dossiers(location) -> Path:
    round_ = settings.for_round(settings.start(location.config))
    return locations.compose(round_).dossier_folder("Projekt")


def _names(location) -> list[str]:
    return sorted(p.name for p in _dossiers(location).iterdir())


def _ids(location) -> dict[str, str]:
    """Dossier name → dossier ID; the manifest has to name each dossier as it is called."""
    ids = {p.name: dossier_key.read(p).dossier_id for p in _dossiers(location).iterdir()}
    stock = manifest.stock(location.work_dir)
    assert {e.header.dossier: id_ for id_, e in stock.items()} == ids
    return ids


def _content(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file() and p.name != ".lock"
    }


def _full_text(dossier: Path, rel_path: str) -> None:
    analyses.write(
        dossier,
        title=rel_path,
        source_label=rel_path,
        full_text_heading="Volltext",
        rel_path=rel_path,
        kind="txt",
        text_source="text",
        truncated=False,
        scanned_at=datetime(2030, 3, 4),
        source_hash="0" * 64,
        full_text="Volltext",
    )


def _sweep_before(location, monkeypatch) -> None:
    """A sweep of the version that named dossiers as on the server, before the last change of the
    series rule: the next sweep reads every case again."""
    with monkeypatch.context() as before:
        as_on_server = {**vars(rel_path_text), "normal": lambda text: text}
        before.setattr(key_rule, "rel_path_text", types.SimpleNamespace(**as_on_server))
        before.setattr(series_rule, "VERSION", series_rule.VERSION - 1)
        _sweep(location)


def test_new_case_in_decomposed_form_opens_under_the_typed_path(location):
    server = _case(location, DECOMPOSED)

    _sweep(location)

    assert _names(location) == [COMPOSED]
    dossier = _dossiers(location) / COMPOSED
    assert (dossier / "_Parts" / "inventory.md").read_text(encoding="utf-8")
    key = dossier_key.read(dossier)
    assert (key.folder_name, key.path) == (DECOMPOSED, server)
    assert [p.name for p in server.parent.iterdir() if p.name.startswith("4412")] == [DECOMPOSED]


def test_existing_dossier_moves_with_everything_in_it(location, monkeypatch):
    _case(location, DECOMPOSED)
    _sweep_before(location, monkeypatch)
    assert _names(location) == [DECOMPOSED]
    old = _dossiers(location) / DECOMPOSED
    (old / NOTES).write_bytes("# Notizen\r\nSchlüssel beim Hausmeister.\n".encode())
    (old / "_Parts" / "further.md").write_bytes(b"Von Hand.\n")
    (old / "Pläne" / "eigenes.txt").write_bytes(b"\x00own")
    _full_text(old, "Pläne/4412.txt")
    ids, content = _ids(location), _content(old)

    # The move alone changes no byte; reading again afterwards writes only machine sheets.
    moved = []
    rename = run.dossier_assignment.dossier_sheets.rename

    def renamed(now, new):
        rename(now, new)
        moved.append(_content(new))

    monkeypatch.setattr(run.dossier_assignment.dossier_sheets, "rename", renamed)
    result = _sweep(location)

    assert moved == [content]
    assert len(result.was_read) == 1
    assert _ids(location) == {COMPOSED: ids[DECOMPOSED]}
    after = _content(_dossiers(location) / COMPOSED)
    assert content.keys() <= after.keys()
    full_text = analyses.path(Path("Pläne"), "4412.txt").as_posix()
    for name in (NOTES, "_Parts/further.md", "Pläne/eigenes.txt", full_text):
        assert after[name] == content[name], name

    assert not _sweep(location).was_read
    assert _content(_dossiers(location) / COMPOSED) == after
    assert len(moved) == 1


@pytest.mark.parametrize("existing", [False, True])
def test_two_folders_that_differ_only_in_form_keep_two_dossiers(location, monkeypatch, existing):
    for name in (COMPOSED, DECOMPOSED):
        _case(location, name)
    if existing:
        _sweep_before(location, monkeypatch)
        assert _names(location) == sorted((COMPOSED, DECOMPOSED))

    _sweep(location)

    ids = _ids(location)
    volume = location.volume("Projekt").name
    assert sorted(ids) == [COMPOSED, f"{COMPOSED} ({volume})"]
    servers = {dossier_key.read(_dossiers(location) / name).folder_name for name in ids}
    assert servers == {COMPOSED, DECOMPOSED}
    for _ in range(2):
        assert not _sweep(location).was_read
        assert _ids(location) == ids


def test_stray_folder_under_the_new_name_is_never_touched(location, monkeypatch, caplog):
    _case(location, DECOMPOSED)
    _sweep_before(location, monkeypatch)
    old, stray = (_dossiers(location) / name for name in (DECOMPOSED, COMPOSED))
    (old / NOTES).write_text("in the dossier\n", encoding="utf-8")
    stray.mkdir()
    (stray / NOTES).write_bytes(b"beside the dossier\n")
    dossier_id = dossier_key.read(old).dossier_id

    with caplog.at_level(logging.WARNING):
        for count in (1, 0, 0):
            caplog.clear()
            assert len(_sweep(location).was_read) == count
            assert _content(stray) == {NOTES: b"beside the dossier\n"}
            assert (old / NOTES).read_text(encoding="utf-8") == "in the dossier\n"
            assert dossier_key.read(old).dossier_id == dossier_id
            assert _names(location) == sorted((COMPOSED, DECOMPOSED))
            (line,) = [r.getMessage() for r in caplog.records if "not renamed" in r.getMessage()]
            assert "target already exists" in line


# --- The move succeeds only in a later run ------------------------------------------------------


def _locked(_now, _new):
    raise PermissionError(13, "locked")


def _late_move(location, monkeypatch, cause: str) -> tuple[str, str]:
    """A case read while its dossier could not be renamed; returns the old and the new name."""
    server = _case(location, DECOMPOSED)
    if cause == "update":
        _sweep_before(location, monkeypatch)
        old, new = DECOMPOSED, COMPOSED
    else:
        _sweep(location)
        old, new = COMPOSED, "4412 Neubau"
        server.rename(server.parent / new)
    with monkeypatch.context() as patch:
        patch.setattr(dossier_sheets, "rename", _locked)
        assert len(_sweep(location).was_read) == 1
        for _ in range(2):  # locked for good: not due in every run
            assert not _sweep(location).was_read
        assert list(_ids(location)) == [old]
    return old, new


def _in_ai_round(location) -> tuple[list[str], tuple[str, ...]]:
    """The dossiers with work in the next night, by name, and the IDs passed over."""
    built = task_list.build(
        settings.for_round(settings.start(location.config)),
        ledger.open_ledger(location.log_folder),
        now=datetime(2030, 3, 5, 1, 0),
        switch=task_list.Switch(),
    )
    return sorted({item.name for item in built.item}), built.skipped


@pytest.mark.parametrize("cause", ["update", "server"])
def test_late_move_is_read_once_and_the_ai_round_finds_the_dossier(location, monkeypatch, cause):
    old, new = _late_move(location, monkeypatch, cause)
    dossier_id = _ids(location)[old]
    (_dossiers(location) / old / NOTES).write_bytes(b"Von Hand.\n")
    assert _in_ai_round(location) == ([old], ())

    result = _sweep(location)

    assert _names(location) == [new]
    assert _in_ai_round(location) == ([new], ())
    assert len(result.was_read) == 1
    assert _ids(location) == {new: dossier_id}
    assert (_dossiers(location) / new / NOTES).read_bytes() == b"Von Hand.\n"
    for _ in range(2):
        assert not _sweep(location).was_read


def test_late_move_after_a_restored_backup_is_read_not_only_caught_up(location, monkeypatch):
    """The case is unchanged on the server, but its folder has a new identifier."""
    _late_move(location, monkeypatch, "update")
    volume = location.volume("Projekt")
    away = location.file_store / "alt"
    volume.rename(away)
    shutil.copytree(away, volume)
    (listed,) = [o for o in file_store.subfolder(volume) if o.name == DECOMPOSED]
    assert dossier_key.read(_dossiers(location) / DECOMPOSED).folder_identifier != listed.identifier
    caught_up = []
    real = dossier_assignment.identifier_catch_up

    def catch_up(assignment, **more):
        caught_up.append(assignment.dossier_name)
        real(assignment, **more)

    monkeypatch.setattr(dossier_assignment, "identifier_catch_up", catch_up)

    assert len(_sweep(location).was_read) == 1

    assert not caught_up
    assert list(_ids(location)) == [COMPOSED]
    key = dossier_key.read(_dossiers(location) / COMPOSED)
    assert key.folder_identifier == listed.identifier
    assert not _sweep(location).was_read
    assert caught_up == [COMPOSED]


def test_two_dossiers_on_one_path_are_not_due_in_every_run(location):
    _case(location, DECOMPOSED)
    _sweep(location)
    first, copy = (_dossiers(location) / name for name in (COMPOSED, "4412 Kopie"))
    shutil.copytree(first, copy)
    dossier_id, other = dossier_key.read(first).dossier_id, "abcdefabcdef"
    key = dossier_key.file(copy)
    key.write_text(key.read_text(encoding="utf-8").replace(dossier_id, other), encoding="utf-8")
    case = manifest.read(location.work_dir, dossier_id)
    header = dataclasses.replace(case.header, dossier_id=other, dossier=copy.name)
    manifest.write(location.work_dir, dataclasses.replace(case, header=header))

    was_read = [len(_sweep(location).was_read) for _ in range(4)]

    assert was_read[1:] == [0, 0, 0]
    assert len(_ids(location)) == 2
