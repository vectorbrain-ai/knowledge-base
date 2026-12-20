"""Tests of `tasks.dossier_assignment`: which folder belongs to which dossier, and the marker.

A run is re-created here: assign, then for each assigned dossier write the scaffold (only
what is missing), the key and the manifest, as `case_read` does.
"""

import dataclasses
import logging
import os
import shutil
from datetime import datetime

import pytest

from tests.environment import access
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.config import locations, settings
from vbkb.storage import (
    dossier_key,
    dossier_parts,
    dossier_sheets,
    file_store,
    human_task,
    ledger,
    manifest,
)
from vbkb.tasks import dossier_assignment

only_windows_lock = pytest.mark.skipif(
    not access.WINDOWS, reason="unter Linux sperrt ein geöffnetes Programm keine Datei"
)

TIME = datetime(2030, 3, 4, 10, 20, 30)
RATING = {
    "core_document_terms": [],
    "archives": False,
    "read": {},
    "page_shape": "0" * 64,
    "checksum": "0" * 64,
}
MARKER = dossier_assignment.Marker


@dataclasses.dataclass
class World:
    test_locations: test_locations.Locations
    round: settings.Settings
    book: ledger.Ledger

    def dossiers(self, kind: str) -> list[str]:
        folder = locations.compose(self.round).dossier_folder(kind)
        if not folder.exists():
            return []
        return sorted(p.name for p in folder.iterdir() if p.is_dir())

    def dossier(self, kind: str, name: str):
        return locations.compose(self.round).dossier_folder(kind) / name


@pytest.fixture
def world(tmp_path):
    config = {
        "storage": {
            "sources": [
                {
                    "type": kind,
                    "number_pattern": test_locations.NUMBER_PATTERN,
                    "name_underscores": False,
                    "collection_folder": [{"pattern": r"^Archiv (?P<year>\d{4})$"}],
                }
                for kind in ("Projekt", "Angebot")
            ]
            + [{"type": "Allgemein", "only_text": True}],
        }
    }
    location = test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)
    round_ = settings.for_round(settings.start(location.config))
    book = ledger.open_ledger(location.log_folder)
    yield World(test_locations=location, round=round_, book=book)
    ledger.close(book)


def _folder(world: World, kind: str, rel_path: str) -> dossier_assignment.Folder:
    """A folder of the run, with the identifier that the file store supplies."""
    root = (
        world.test_locations.volume(kind)
        if kind != "Allgemein"
        else world.test_locations.file_store
    )
    path = root.joinpath(*rel_path.split("/"))
    listed = {o.name: o for o in file_store.subfolder(path.parent)}
    return dossier_assignment.Folder(
        type=kind, folder_name=rel_path, path=path, identifier=listed[path.name].identifier
    )


def _case(world: World, kind: str, rel_path: str) -> dossier_assignment.Folder:
    world.test_locations.case_create(kind, rel_path, {"Brief.txt": "Hallo"})
    return _folder(world, kind, rel_path)


def _run(
    world: World, *folder: dossier_assignment.Folder
) -> tuple[dossier_assignment.Assignment, ...]:
    """Assign, then as ingest does: scaffold, key and manifest for each assigned folder."""
    result = dossier_assignment.assign(folder, round_=world.round, book=world.book)
    for assignment in result:
        if assignment.dossier_id is None or assignment.dossier_name is None:
            continue
        dossier = assignment.dossier
        if not dossier.exists():
            dossier_sheets.dossier_create(dossier.parent, dossier.name)
        name = assignment.folder.path.name
        state = dossier_parts.new_state(
            world.round,
            kind=assignment.folder.type,
            num=None,
            name=name,
            folder_path=assignment.folder.path,
        )
        dossier_parts.state_create(dossier, state)
        human_task.template_create(dossier, None, name, "Notizen")
        present = dossier_key.read(dossier)
        if present is None or present.dossier_id == assignment.dossier_id:
            dossier_key.write(dossier, dossier_assignment.key(assignment, round_=world.round))
        _manifest(world, assignment)
    return result


def _manifest(world: World, assignment: dossier_assignment.Assignment) -> None:
    header = manifest.Header(
        dossier_id=assignment.dossier_id,
        dossier=assignment.dossier_name,
        type=assignment.folder.type,
        number=None,
        folder_name=assignment.folder.folder_name,
        folder_path=assignment.folder.path,
        folder_time=TIME,
        was_read=TIME,
        rating=dict(RATING),
    )
    manifest.write(world.test_locations.work_dir, manifest.Manifest(header=header))


def _note(dossier, text: str) -> None:
    (dossier / "_Notes.md").write_text(f"# Notizen\n\n## 2030-03-01\n{text}\n", encoding="utf-8")


def _rename(world: World, kind: str, old: str, new: str, *, new_type: str | None = None):
    target_type = new_type or kind
    source = world.test_locations.volume(kind).joinpath(*old.split("/"))
    target = world.test_locations.volume(target_type).joinpath(*new.split("/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    os.rename(source, target)
    return _folder(world, target_type, new)


def _lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "vbkb.tasks.dossier_assignment"]


# --- Assignment in everyday use -----------------------------------------------------------


def test_new_folder_gets_a_new_dossier_under_its_name(world):
    (z,) = _run(world, _case(world, "Projekt", "6405_Musterdorf"))
    assert z.marker is MARKER.NEW and z.new
    assert dossier_key.DOSSIER_ID.fullmatch(z.dossier_id)
    assert z.dossier_name == "6405_Musterdorf"
    assert z.dossier == world.dossier("Projekt", "6405_Musterdorf")
    assert world.dossiers("Projekt") == ["6405_Musterdorf"]


def test_renamed_folder_is_the_same_dossier_under_a_new_name(world):
    """Identifier and same number, marker updated, note goes along."""
    (only_then,) = _run(world, _case(world, "Projekt", "6405_Musterdorf"))
    _note(only_then.dossier, "Bitte Zufahrt klären")
    parts_beforehand = (only_then.dossier / "_Parts" / "state.json").read_bytes()
    new = _rename(world, "Projekt", "6405_Musterdorf", "6405_Musterdorf_Nord")

    (z,) = _run(world, new)

    assert z.marker is MARKER.CATCH_UP and not z.new
    assert z.dossier_id == only_then.dossier_id
    assert world.dossiers("Projekt") == ["6405_Musterdorf_Nord"]
    dossier = world.dossier("Projekt", "6405_Musterdorf_Nord")
    assert z.dossier == dossier and z.dossier_name == "6405_Musterdorf_Nord"
    assert "Bitte Zufahrt klären" in (dossier / "_Notes.md").read_text(encoding="utf-8")
    assert (dossier / "_Parts" / "state.json").read_bytes() == parts_beforehand
    key = dossier_key.read(dossier)
    assert key.dossier_id == only_then.dossier_id
    assert key.folder_name == "6405_Musterdorf_Nord"
    assert key.path == new.path

    (afterwards,) = _run(world, new)
    assert afterwards.marker is MARKER.FITS and afterwards.dossier_id == only_then.dossier_id
    assert world.dossiers("Projekt") == ["6405_Musterdorf_Nord"]


def test_same_name_in_two_collection_folders_gives_two_dossiers_with_parenthesis(world):
    """The second gets the parent folder in parentheses; a second run changes nothing."""
    a = _case(world, "Projekt", "Archiv 2021/4711_Garantiearbeiten")
    b = _case(world, "Projekt", "Archiv 2022/4711_Garantiearbeiten")

    only_then = _run(world, a, b)

    assert [z.dossier_name for z in only_then] == [
        "4711_Garantiearbeiten",
        "4711_Garantiearbeiten (Archiv 2022)",
    ]
    assert only_then[0].dossier_id != only_then[1].dossier_id
    for z in only_then:
        assert dossier_key.read(z.dossier).path == z.folder.path

    afterwards = _run(world, a, b)
    assert [(z.dossier_id, z.dossier_name, z.marker) for z in afterwards] == [
        (z.dossier_id, z.dossier_name, MARKER.FITS) for z in only_then
    ]
    assert world.dossiers("Projekt") == [
        "4711_Garantiearbeiten",
        "4711_Garantiearbeiten (Archiv 2022)",
    ]


def test_without_work_folder_all_dossiers_keep_their_id(world):
    """All folders unknown, each finds its dossier via the path in the key."""
    folder = [
        _case(world, "Projekt", "3301_Halle"),
        _case(world, "Projekt", "3301_Halle_Anbau"),
        _case(world, "Projekt", "3302_Lager"),
        _case(world, "Angebot", "3301_Halle"),
    ]
    only_then = _run(world, *folder)
    shutil.rmtree(world.test_locations.work_dir / manifest.MANIFEST_FOLDER)

    afterwards = _run(world, *folder)

    assert [z.dossier_id for z in afterwards] == [z.dossier_id for z in only_then]
    assert len({z.dossier_id for z in afterwards}) == 4
    assert all(z.marker is MARKER.FITS and not z.new for z in afterwards)
    assert world.dossiers("Projekt") == ["3301_Halle", "3301_Halle_Anbau", "3302_Lager"]
    assert world.dossiers("Angebot") == ["3301_Halle"]


def test_work_folder_gone_and_renamed_finds_the_dossier_via_the_identifier(world):
    """Note and dossier ID move along into the dossier folder with the new name."""
    (only_then,) = _run(world, _case(world, "Projekt", "3918_Halmdtedt"))
    _note(only_then.dossier, "Tagesnotiz")
    shutil.rmtree(world.test_locations.work_dir / manifest.MANIFEST_FOLDER)
    new = _rename(world, "Projekt", "3918_Halmdtedt", "3918_Halmstedt")

    (z,) = _run(world, new)

    assert z.dossier_id == only_then.dossier_id and z.marker is MARKER.CATCH_UP
    assert world.dossiers("Projekt") == ["3918_Halmstedt"]
    assert "Tagesnotiz" in (z.dossier / "_Notes.md").read_text(encoding="utf-8")
    assert _run(world, new)[0].marker is MARKER.FITS


def test_type_change_with_same_number_moves_the_dossier_to_the_new_type(world):
    """Same ID, dossier under the new type, nothing under the old one any more."""
    (only_then,) = _run(world, _case(world, "Projekt", "3918_Halmstedt"))
    _note(only_then.dossier, "Notiz zur Akte")
    new = _rename(world, "Projekt", "3918_Halmstedt", "3918_Halmstedt", new_type="Angebot")

    (z,) = _run(world, new)

    assert z.dossier_id == only_then.dossier_id and z.marker is MARKER.CATCH_UP
    assert world.dossiers("Projekt") == []
    assert world.dossiers("Angebot") == ["3918_Halmstedt"]
    assert z.dossier == world.dossier("Angebot", "3918_Halmstedt")
    assert "Notiz zur Akte" in (z.dossier / "_Notes.md").read_text(encoding="utf-8")
    assert dossier_key.read(z.dossier).type == "Angebot"
    assert _run(world, new)[0].marker is MARKER.FITS


@only_windows_lock
def test_type_change_fails_no_second_dossier_and_read_anyway(world, caplog):
    """Moving fails (file open): one dossier under the old type, none
    under the new one, and the case is read anyway."""
    (only_then,) = _run(world, _case(world, "Projekt", "3918_Halmstedt"))
    new = _rename(world, "Projekt", "3918_Halmstedt", "3918_Halmstedt", new_type="Angebot")

    with (
        caplog.at_level(logging.WARNING, logger="vbkb"),
        access.locked(only_then.dossier / "_Notes.md"),
    ):
        (z,) = dossier_assignment.assign([new], round_=world.round, book=world.book)

    assert z.marker is MARKER.FAILED
    assert z.dossier_id == only_then.dossier_id
    assert z.dossier == only_then.dossier and z.dossier_name == "3918_Halmstedt"
    assert world.dossiers("Projekt") == ["3918_Halmstedt"]
    assert world.dossiers("Angebot") == []
    assert dossier_key.read(only_then.dossier).dossier_id == only_then.dossier_id
    (line,) = _lines(caplog)
    assert line.startswith("[Dossier] 3918_Halmstedt → 3918_Halmstedt not renamed (")
    assert line.endswith(") — next run.")


@only_windows_lock
def test_marker_fails_is_read_and_caught_up_in_the_next_run(world):
    """First the dossier is still named as before (case read anyway), then like the folder."""
    (only_then,) = _run(world, _case(world, "Projekt", "3918_Halmdtedt"))
    new = _rename(world, "Projekt", "3918_Halmdtedt", "3918_Halmstedt")

    with access.locked(only_then.dossier / "_Notes.md"):
        (failed,) = _run(world, new)
    assert failed.marker is MARKER.FAILED
    assert failed.dossier_id == only_then.dossier_id
    assert world.dossiers("Projekt") == ["3918_Halmdtedt"]

    (to_fetched,) = _run(world, new)
    assert to_fetched.marker is MARKER.CATCH_UP
    assert to_fetched.dossier_id == only_then.dossier_id
    assert world.dossiers("Projekt") == ["3918_Halmstedt"]


def test_new_folder_under_an_old_name_does_not_take_over_the_dossier(world, caplog):
    """The renamed folder keeps dossier, note and ID; the new one gets a new one."""
    (only_then,) = _run(world, _case(world, "Projekt", "3918_Halmdtedt"))
    _note(only_then.dossier, "Notiz des alten Ordners")
    rename = _rename(world, "Projekt", "3918_Halmdtedt", "3918_Halmstedt")
    new = _case(world, "Projekt", "3918_Halmdtedt")
    assert new.identifier != rename.identifier

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        old_rel_path, new_rel_path = _run(world, new, rename)

    assert (
        new_rel_path.dossier_id == only_then.dossier_id and new_rel_path.marker is MARKER.CATCH_UP
    )
    assert old_rel_path.new and old_rel_path.dossier_id != only_then.dossier_id
    assert world.dossiers("Projekt") == ["3918_Halmdtedt", "3918_Halmstedt"]
    note_rename = (new_rel_path.dossier / "_Notes.md").read_text(encoding="utf-8")
    assert "Notiz des alten Ordners" in note_rename
    note_new = (old_rel_path.dossier / "_Notes.md").read_text(encoding="utf-8")
    assert "Notiz des alten Ordners" not in note_new
    assert dossier_key.read(old_rel_path.dossier).dossier_id == old_rel_path.dossier_id
    assert (
        "[Dossier] Projekt 3918_Halmdtedt: different folder than remembered, the dossier "
        "belongs to 3918_Halmstedt — new dossier." in _lines(caplog)
    )


def test_target_name_taken_gives_parenthesis_and_leaves_the_other_dossier_untouched(world):
    """The target name belongs to another dossier."""
    (foreign,) = _run(world, _case(world, "Projekt", "Archiv 2021/3918_Halmstedt"))
    (only_then,) = _run(world, _case(world, "Projekt", "3918_Halmdtedt"))
    foreign_beforehand = dossier_key.file(foreign.dossier).read_bytes()
    new = _rename(world, "Projekt", "3918_Halmdtedt", "3918_Halmstedt")

    (z,) = _run(world, new)

    assert z.dossier_id == only_then.dossier_id
    assert z.dossier_name == "3918_Halmstedt (Projekte)"
    assert world.dossiers("Projekt") == ["3918_Halmstedt", "3918_Halmstedt (Projekte)"]
    assert dossier_key.file(foreign.dossier).read_bytes() == foreign_beforehand


def test_marker_fits_no_access_to_the_memory(world, monkeypatch):
    """If the dossier name is already right, no key is read and nothing is renamed."""
    folder = _case(world, "Projekt", "4711_Halle")
    _run(world, folder)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("kein Zugriff erwartet")

    monkeypatch.setattr(dossier_sheets, "rename", forbidden)
    monkeypatch.setattr(dossier_key, "read", forbidden)
    monkeypatch.setattr(dossier_key, "read_all", forbidden)
    (z,) = dossier_assignment.assign([folder], round_=world.round, book=world.book)
    assert z.marker is MARKER.FITS


def test_parenthesis_name_stays_even_when_the_name_becomes_free(world):
    a = _case(world, "Projekt", "Archiv 2021/4711_Halle")
    b = _case(world, "Projekt", "Archiv 2022/4711_Halle")
    only_then = _run(world, a, b)
    shutil.rmtree(only_then[0].dossier)

    (z,) = _run(world, b)
    assert z.marker is MARKER.FITS and z.dossier_name == "4711_Halle (Archiv 2022)"


def test_foreign_key_is_never_renamed(world):
    """The dossier under the remembered name carries the key of another dossier ID."""
    (only_then,) = _run(world, _case(world, "Projekt", "3918_Halmdtedt"))
    foreign = dataclasses.replace(
        dossier_key.read(only_then.dossier), dossier_id=dossier_key.new_dossier_id()
    )
    dossier_key.file(only_then.dossier).unlink()
    dossier_key.write(only_then.dossier, foreign)
    new = _rename(world, "Projekt", "3918_Halmdtedt", "3918_Halmstedt")
    _manifest(
        world,
        dossier_assignment.Assignment(
            folder=new,
            marker=MARKER.FITS,
            dossier_id=only_then.dossier_id,
            dossier=only_then.dossier,
            dossier_name=only_then.dossier_name,
            new=False,
            reason=None,
        ),
    )

    (z,) = dossier_assignment.assign([new], round_=world.round, book=world.book)

    assert z.marker is MARKER.FAILED
    assert "belongs to another folder" in z.reason
    assert world.dossiers("Projekt") == ["3918_Halmdtedt"]
    assert dossier_key.read(only_then.dossier).dossier_id == foreign.dossier_id


def test_dossier_renamed_by_hand_is_renamed_back_via_the_key(world, caplog):
    """Not under the remembered name: assignment via the keys, marker back."""
    folder = _case(world, "Projekt", "4711_Halle")
    (only_then,) = _run(world, folder)
    os.rename(only_then.dossier, only_then.dossier.with_name("Halle von Hand"))

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        (z,) = _run(world, folder)

    assert z.dossier_id == only_then.dossier_id and z.marker is MARKER.CATCH_UP
    assert world.dossiers("Projekt") == ["4711_Halle"]
    assert (
        '[Dossier] Projekt 4711_Halle: no dossier under the remembered name "4711_Halle" — '
        "assigning via the keys." in _lines(caplog)
    )


def test_same_number_one_dossier_per_folder(world):
    """Same number under two types: three folders, three dossiers."""
    result = _run(
        world,
        _case(world, "Angebot", "1000_Muster-Anfrage"),
        _case(world, "Angebot", "2000_Nur_Anfrage"),
        _case(world, "Projekt", "1000_Muster"),
    )
    assert len({z.dossier_id for z in result}) == 3
    assert all(z.new for z in result)


def test_dossier_belongs_to_exactly_one_folder(world, caplog):
    """Two folders claim the same dossier (same identifier): the known one keeps it, the
    other is skipped."""
    folder = _case(world, "Projekt", "4711_Halle")
    (only_then,) = _run(world, folder)
    copy = dataclasses.replace(
        folder, folder_name="4711_Halle_Kopie", path=folder.path.with_name("4711_Halle_Kopie")
    )

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        known, overlooked = dossier_assignment.assign(
            [folder, copy], round_=world.round, book=world.book
        )

    assert known.dossier_id == only_then.dossier_id
    assert overlooked.marker is MARKER.OVERLOOKED
    assert overlooked.dossier_id is None and overlooked.dossier is None
    assert (
        "[Dossier] Projekt 4711_Halle_Kopie: key already taken by 4711_Halle — next run."
        in _lines(caplog)
    )


def test_key_not_readable_unknown_ones_wait_known_ones_run(world, caplog):
    """If a dossier folder cannot be listed, no unknown folder is assigned."""
    known = _case(world, "Projekt", "4711_Halle")
    (only_then,) = _run(world, known)
    unknown = _case(world, "Projekt", "4712_Lager")

    with (
        caplog.at_level(logging.WARNING, logger="vbkb"),
        access.not_listable(locations.compose(world.round).dossier_folder("Projekt")),
    ):
        z_known, z_unknown = dossier_assignment.assign(
            [known, unknown], round_=world.round, book=world.book
        )

    assert z_known.dossier_id == only_then.dossier_id and z_known.marker is MARKER.FITS
    assert z_unknown.marker is MARKER.OVERLOOKED and z_unknown.dossier_id is None
    (line,) = [z for z in _lines(caplog) if "Dossier keys not readable" in z]
    assert line.startswith("[Dossier] Dossier keys not readable (")
    assert line.endswith(") — 1 unknown folder remains for the next run.")


def test_copied_dossier_in_the_memory_the_first_one_counts(world, caplog):
    """The copy carries the same ID; the first by name counts, log line."""
    folder = _case(world, "Projekt", "4711_Halle")
    (only_then,) = _run(world, folder)
    shutil.copytree(only_then.dossier, only_then.dossier.with_name("4711_Halle - Kopie"))
    shutil.rmtree(world.test_locations.work_dir / manifest.MANIFEST_FOLDER)

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        (z,) = dossier_assignment.assign([folder], round_=world.round, book=world.book)

    assert z.dossier_id == only_then.dossier_id and z.dossier == only_then.dossier
    assert (
        "[Key] Projekt 4711_Halle and Projekt 4711_Halle - Kopie carry the same key "
        "(copied dossier?) — Projekt 4711_Halle applies; please check the other folder."
        in _lines(caplog)
    )


def test_dossier_without_key_belongs_to_the_folder_that_claims_it(world):
    """A dossier without a key does not occupy its name; the folder takes it."""
    dossier = dossier_sheets.dossier_create(
        locations.compose(world.round).dossier_folder("Projekt"), "4711_Halle"
    )
    _note(dossier, "aus der Zeit vor dem Schlüssel")

    (z,) = _run(world, _case(world, "Projekt", "4711_Halle"))

    assert z.new and z.dossier == dossier
    assert dossier_key.read(dossier).dossier_id == z.dossier_id
    assert "aus der Zeit vor dem Schlüssel" in (dossier / "_Notes.md").read_text(encoding="utf-8")


# --- Key and dossier folder ------------------------------------------------------------------


def test_key_carries_path_identifier_and_number(world):
    (z,) = _run(world, _case(world, "Projekt", "Archiv 2022/4711_Halle"))
    key = dossier_assignment.key(z, round_=world.round)
    assert key == dossier_key.Key(
        dossier_id=z.dossier_id,
        number="4711",
        type="Projekt",
        path=z.folder.path,
        folder_name="Archiv 2022/4711_Halle",
        folder_identifier=z.folder.identifier,
    )
    assert z.folder.identifier


def test_dossier_folder_is_the_stored_name_under_the_folder_of_the_type(world):
    location = locations.compose(world.round)
    assert dossier_assignment.dossier_folder(world.round, "Projekt", "4711 X (Archiv 2022)") == (
        location.dossier_folder("Projekt") / "4711 X (Archiv 2022)"
    )
    assert dossier_assignment.dossier_folder(world.round, "Projekt", None) is None
    assert dossier_assignment.dossier_folder(world.round, "Allgemein", "Vorlagen") is None
    assert dossier_assignment.dossier_folder(world.round, "Gibt es nicht", "Vorlagen") is None


# --- Units ----------------------------------------------------------------------------------


def test_units_lie_mirrored_under_their_full_path(world):
    """Units with the same name under two collection folders: two folders."""
    for rel_path in ("Technik – Maschinen", "Archiv 2022/Vorlagen", "Archiv 2023/Vorlagen"):
        (world.test_locations.file_store / rel_path).mkdir(parents=True)
    folder = [
        _folder(world, "Allgemein", rel_path)
        for rel_path in ("Technik – Maschinen", "Archiv 2022/Vorlagen", "Archiv 2023/Vorlagen")
    ]

    result = dossier_assignment.assign(folder, round_=world.round, book=world.book)

    root = world.test_locations.memory / "Allgemein"
    assert [z.dossier for z in result] == [
        root / "Technik – Maschinen",
        root / "Archiv 2022" / "Vorlagen",
        root / "Archiv 2023" / "Vorlagen",
    ]
    assert all(z.marker is MARKER.FREE_FOLDER and z.dossier_name is None and z.new for z in result)
    assert len({z.dossier_id for z in result}) == 3


def test_unit_keeps_its_id_from_the_manifest(world):
    (world.test_locations.file_store / "Vorlagen").mkdir()
    folder = _folder(world, "Allgemein", "Vorlagen")
    (only_then,) = dossier_assignment.assign([folder], round_=world.round, book=world.book)
    _manifest(world, only_then)

    (z,) = dossier_assignment.assign([folder], round_=world.round, book=world.book)
    assert z.dossier_id == only_then.dossier_id and not z.new


def test_failed_unit_without_manifest_keeps_its_id_from_the_ledger(world):
    """If a new unit fails before its first manifest, it keeps the ID of its attempt, so that the
    limit of two attempts applies."""
    (world.test_locations.file_store / "Vorlagen").mkdir()
    folder = _folder(world, "Allgemein", "Vorlagen")
    (only_then,) = dossier_assignment.assign([folder], round_=world.round, book=world.book)
    attempt = ledger.attempt_begin(
        world.book,
        kind=domain.AttemptType.CASE,
        dossier_id=only_then.dossier_id,
        run="vorgang-20300304T102030-abcdef",
        unit=domain.AttemptCase(folder_name="Vorlagen", state="0" * 64),
    )
    ledger.attempt_finish(world.book, attempt.id, domain.Result.ERROR, "broken")

    (z,) = dossier_assignment.assign([folder], round_=world.round, book=world.book)
    assert z.dossier_id == only_then.dossier_id and not z.new

    (other,) = dossier_assignment.assign(
        [dataclasses.replace(folder, folder_name="Andere")], round_=world.round, book=world.book
    )
    assert other.new and other.dossier_id != only_then.dossier_id
