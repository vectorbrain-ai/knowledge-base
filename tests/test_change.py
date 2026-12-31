"""Tests for `rules.change`: when a case is due (manifest missing, folder changed, imprint of the
rating differs), the imprint itself, the comparison of old and new state and the duplicates.

The rule reads nothing; manifest and file list come as values. One test goes through the real
manifest and the real file store.
"""

import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.config import registry
from vbkb.rules import change, series_rule
from vbkb.storage import file_store, manifest

TIME = datetime(2026, 3, 1, 9, 0, 0)
REASON = change.Reason


def defaults() -> dict:
    language = registry.ENTRIES["language"].default
    return {
        key: registry.default_value(key, entry, language) for key, entry in registry.ENTRIES.items()
    }


def rating(**different) -> dict:
    values = defaults()
    values.update(different)
    return change.rating(values.__getitem__)


def entry(
    rel_path: str, *, date: datetime = TIME, size: int = 10, checksum: str = "a" * 64, **further
) -> domain.ManifestEntry:
    name = rel_path.rpartition("/")[2]
    return domain.ManifestEntry(
        rel_path=rel_path,
        name=name,
        extension=name.rpartition(".")[2],
        date=date,
        size=size,
        checksum=checksum,
        kind="text-pdf",
        **further,
    )


def file(rel_path: str, *, date: datetime = TIME, size: int = 10) -> file_store.File:
    return file_store.File(
        rel_path=rel_path, name=rel_path.rpartition("/")[2], date=date, size=size
    )


def state(
    *entries, folder_name="1370_Halle_Nord", folder_time=TIME, without_result=(), imprint=None
) -> change.ManifestState:
    return change.ManifestState(
        folder_name=folder_name,
        folder_time=folder_time,
        files=tuple(entries),
        without_result=tuple(without_result),
        rating=imprint if imprint is not None else rating(),
    )


def due(manifest_state, *files, folder_name="1370_Halle_Nord", folder_time=TIME, imprint=None):
    return change.due(
        folder_name=folder_name,
        folder_time=folder_time,
        files=files,
        manifest=manifest_state,
        rating=imprint if imprint is not None else rating(),
    )


# --- Due ------------------------------------------------------------------------------------


def test_unchanged_is_not_due():
    old = state(entry("Brief.pdf"), entry("Plaene/Plan.pdf"))
    assert due(old, file("Plaene/Plan.pdf"), file("Brief.pdf")) is None


def test_manifest_missing():
    assert due(None, file("Brief.pdf")) is REASON.MANIFEST_MISSING


@pytest.mark.parametrize(
    ("new", "different"),
    [
        ([file("Brief.pdf"), file("Neu.pdf")], {}),  # added
        ([], {}),  # dropped
        ([file("Brief.pdf", date=TIME + timedelta(seconds=1))], {}),  # other date
        ([file("Brief.pdf", size=11)], {}),  # other size
        ([file("Brief.pdf")], {"folder_time": TIME + timedelta(minutes=1)}),
        ([file("Brief.pdf")], {"folder_name": "1370_Halle_Sued"}),  # other path
        ([file("brief.pdf")], {}),  # upper/lower case in the path
    ],
)
def test_folder_changed(new, different):
    old = state(entry("Brief.pdf"))
    assert due(old, *new, **different) is REASON.FOLDER_CHANGE


def test_other_unicode_form_counts_as_changed():
    decomposed = unicodedata.normalize("NFD", "Kündigung.pdf")
    assert due(state(entry(decomposed)), file("Kündigung.pdf")) is REASON.FOLDER_CHANGE
    assert due(state(entry(decomposed)), file(decomposed)) is None


def test_only_saved_counts_as_changed():
    # Same content, new date: changed; the checksum then comes from reading.
    old = state(entry("Brief.pdf"))
    new = file("Brief.pdf", date=TIME + timedelta(days=1))
    assert due(old, new) is REASON.FOLDER_CHANGE


def test_archive_content_and_series_members():
    # Archive contents are not on the file store, series members are.
    old = state(
        entry("Plaene.zip"),
        entry("Plaene.zip › Plan.pdf", archive="Plaene.zip"),
        entry("B/BTB_01.pdf", series="B"),
    )
    assert due(old, file("Plaene.zip"), file("B/BTB_01.pdf")) is None
    assert due(old, file("Plaene.zip")) is REASON.FOLDER_CHANGE


def test_imprint_differs():
    old = state(entry("Brief.pdf"))
    new = rating(**{"read.core_documents": ["vertrag"]})
    assert due(old, file("Brief.pdf"), imprint=new) is REASON.RATING_DEVIATES


def test_changed_folder_takes_precedence_over_the_imprint():
    old = state(entry("Brief.pdf"))
    new = rating(**{"features.archives.enabled": True})
    assert due(old, imprint=new) is REASON.FOLDER_CHANGE


def test_without_result_only_in_the_sweep():
    old = state(entry("Brief.pdf"), without_result=["Gesperrt.docx"])
    reason = due(old, file("Brief.pdf"), file("Gesperrt.docx"))
    assert reason is REASON.WITHOUT_RESULT and reason.only_in_sweep
    assert not REASON.FOLDER_CHANGE.only_in_sweep
    # If the file is gone meanwhile, the folder is changed.
    assert due(old, file("Brief.pdf")) is REASON.FOLDER_CHANGE


def test_change_flags_only_the_affected_case():
    hall = state(entry("Brief.pdf"))
    daycare = state(entry("Plan.pdf"), folder_name="1371_Kita_Sonnenweg")
    new_hall = [file("Brief.pdf", size=99)]
    new_daycare = [file("Plan.pdf")]
    assert due(hall, *new_hall) is REASON.FOLDER_CHANGE
    assert due(daycare, *new_daycare, folder_name="1371_Kita_Sonnenweg") is None


def test_with_real_manifest_and_real_file_store(tmp_path: Path):
    o = test_locations.fresh_locations(tmp_path)
    case = o.volume("Projekt") / "1371_Kita_Sonnenweg"
    items = file_store.file_list(case)
    imprint = rating()
    entries = tuple(
        entry(d.rel_path, date=d.date, size=d.size, checksum="b" * 64) for d in items.files
    )
    dossier_id = "0123456789ab"
    k = manifest.Manifest(
        header=manifest.Header(
            dossier_id=dossier_id,
            dossier="1371_Kita_Sonnenweg",
            type="Projekt",
            number="1371",
            folder_name=case.name,
            folder_path=case,
            folder_time=items.folder_time,
            was_read=TIME,
            rating=imprint,
        ),
        files=entries,
    )
    manifest.write(o.work_dir, k)
    was_read = manifest.read(o.work_dir, dossier_id)

    def verdict():
        now = file_store.file_list(case)
        return change.due(
            folder_name=case.name,
            folder_time=now.folder_time,
            files=now.files,
            manifest=change.ManifestState(
                folder_name=was_read.header.folder_name,
                folder_time=was_read.header.folder_time,
                files=was_read.files,
                without_result=tuple(o.rel_path for o in was_read.without_result),
                rating=was_read.header.rating,
            ),
            rating=change.rating(defaults().__getitem__),
        )

    assert verdict() is None
    first = case / items.files[0].rel_path
    first.write_bytes(first.read_bytes() + b"more")
    assert verdict() is REASON.FOLDER_CHANGE


# --- Imprint of the rating ------------------------------------------------------------------


def test_imprint_has_the_fields_of_the_manifest_and_is_formed_the_same():
    imprint = rating()
    assert tuple(imprint) == manifest.RATING_FIELDS
    assert imprint["core_document_terms"] == []
    assert imprint["archives"] is True
    assert imprint["read"]["ignore_file_names"] == ["thumbs.db"]
    assert imprint["read"]["mail_extensions"] == ["msg", "eml"]
    assert len(imprint["page_shape"]) == 64 and len(imprint["checksum"]) == 64
    assert rating() == imprint


def test_imprint_names_all_lists_under_read():
    lists = {
        key.removeprefix("read.")
        for key, entry in registry.ENTRIES.items()
        if key.startswith("read.") and entry.type is registry.Type.ITEMS
    }
    assert set(rating()["read"]) == lists
    assert "phases" not in lists and "core_documents" in lists


@pytest.mark.parametrize(
    "key",
    ["read.core_documents", "read.series_folder", "read.ignore_file_names"],
)
def test_every_list_changes_the_imprint(key):
    old = rating()
    new = rating(**{key: ["new"]})
    assert new != old and new["checksum"] != old["checksum"]


def test_words_of_the_structure_check_do_not_change_the_imprint():
    """They only serve the structure check; a change must not read any case again."""
    keys = [
        key for key in registry.ENTRIES if key.startswith("structure.") and key.endswith("_words")
    ]
    assert len(keys) == 2
    assert rating(**{key: ["new"] for key in keys}) == rating()


def test_archives_and_page_shape_change_the_imprint():
    old = rating()
    archives = rating(**{"features.archives.enabled": False})
    assert archives["archives"] is False and archives["checksum"] != old["checksum"]
    page = list(defaults()["dossier.page"])
    page = [dict(page[0], title="Anders")] + page[1:]
    other_page = rating(**{"dossier.page": page})
    assert other_page["page_shape"] != old["page_shape"]
    assert other_page["checksum"] != old["checksum"]


HEADER_FIELD = {"name": "location", "type": "text"}


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ([], [HEADER_FIELD]),
        ([HEADER_FIELD], []),
        ([HEADER_FIELD], [{**HEADER_FIELD, "name": "place"}]),
    ],
    ids=["new", "removed", "changed"],
)
def test_header_fields_make_an_unchanged_case_due(before, after):
    old = rating(**{"dossier.header_fields": before})
    new = rating(**{"dossier.header_fields": after})
    known = state(entry("a.pdf"), imprint=old)
    assert due(known, file("a.pdf"), imprint=old) is None
    assert due(known, file("a.pdf"), imprint=new) is REASON.RATING_DEVIATES
    assert tuple(new) == manifest.RATING_FIELDS


def test_without_header_fields_the_page_shape_is_the_one_from_before_they_counted():
    """Otherwise an update would make every case due, also where nobody has header fields."""
    page = [{"title": "Overview", "source": "fixed", "script": "further"}]
    imprint = rating(**{"dossier.page": page, "dossier.header_fields": ()})
    assert (
        imprint["page_shape"] == "f1d5efeb6886a7dfc50b7959b9ef131a0756c6a7e1ce585fea09065da1d0fe2f"
    )


def test_switch_and_series_version_change_only_the_checksum(monkeypatch):
    old = rating()
    switched = rating(**{"read.series_enabled": False})
    monkeypatch.setattr(series_rule, "VERSION", series_rule.VERSION + 1)
    for new in (switched, rating()):
        assert tuple(new) == manifest.RATING_FIELDS
        assert new["checksum"] != old["checksum"]
        assert {**new, "checksum": ""} == {**old, "checksum": ""}


def test_page_limit_makes_every_case_due():
    old, new = rating(**{"read.ocr_pages": 30}), rating(**{"read.ocr_pages": 300})
    assert tuple(new) == manifest.RATING_FIELDS
    assert new["checksum"] != old["checksum"]
    assert {**new, "checksum": ""} == {**old, "checksum": ""}
    known = state(entry("a.pdf"), imprint=old)
    assert due(known, file("a.pdf"), imprint=new) is REASON.RATING_DEVIATES


def test_other_settings_do_not_change_the_imprint():
    old = rating()
    assert rating(**{"read.text_max_char": 10}) == old
    assert rating(**{"read.phases": [{"abbreviation": "A", "words": ["x"]}]}) == old


def test_imprint_passes_the_manifest_check(tmp_path: Path):
    o = test_locations.fresh_locations(tmp_path)
    imprint = rating(**{"read.core_documents": ["Vertrag", "Protokoll"]})
    k = manifest.Manifest(
        header=manifest.Header(
            dossier_id="ba9876543210",
            dossier=None,
            type="Projekt",
            number=None,
            folder_name="x",
            folder_path=tmp_path,
            folder_time=TIME,
            was_read=TIME,
            rating=imprint,
        )
    )
    manifest.write(o.work_dir, k)
    assert manifest.read(o.work_dir, "ba9876543210").header.rating == imprint


# --- Comparison of old and new state --------------------------------------------------------


def test_delta_artifact_lists_new_file():
    old = [entry("Brief.pdf"), entry("Plan.pdf", checksum="c" * 64)]
    new = old + [entry("Neu.pdf", checksum="d" * 64)]
    compare = change.compare(old, new)
    assert compare == change.Compare(new=("Neu.pdf",), rel_path=(), replace=())


def test_comparison_gone_and_replaced():
    old = [entry("Brief.pdf"), entry("Plan.pdf", checksum="c" * 64)]
    new = [entry("Plan.pdf", checksum="e" * 64, date=TIME + timedelta(days=1))]
    compare = change.compare(old, new)
    assert compare == change.Compare(new=(), rel_path=("Brief.pdf",), replace=("Plan.pdf",))
    # Only saved (same content) is not replaced.
    save = [entry("Brief.pdf", date=TIME + timedelta(days=1))]
    assert change.compare(old[:1], save) == change.Compare(new=(), rel_path=(), replace=())


# --- Duplicates -----------------------------------------------------------------------------


def test_dedup_groups():
    lv = "1" * 64
    entries = [
        entry("LV.pdf", checksum=lv),
        entry("Einzel.pdf", checksum="2" * 64),
        entry("Alt.zip › Unterlagen/LV.pdf", checksum=lv, archive="Alt.zip"),
        entry(
            "Post/Mail.msg",
            checksum="3" * 64,
            attachments=(
                domain.Attachment(name="LV.pdf", checksum=lv),
                domain.Attachment(name="Bild.jpg", checksum="4" * 64),
            ),
        ),
    ]
    (group,) = change.duplicates(entries)
    assert group == change.Duplicate(
        checksum=lv, rel_paths=("LV.pdf", "Alt.zip › Unterlagen/LV.pdf", "Post/Mail.msg › LV.pdf")
    )
    assert change.duplicates([entry("Allein.pdf")]) == ()
