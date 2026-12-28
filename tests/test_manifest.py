"""Tests for `storage.manifest`: read and write the case manifest, the stock of all manifests.

A manifest is valid or not there; writing is atomic, nobody ever sees half a manifest.
The manifest carries no folder identifier and no text of the files.
"""

import dataclasses
import json
import os
import shutil
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from tests.environment import access, places
from vbkb import domain
from vbkb.base import checksum
from vbkb.storage import manifest

DOSSIER_ID = "3fa9c01b77d2"
OTHER_ID = "0b1c2d3e4f5a"
TIME = datetime(2030, 3, 4, 10, 20, 30)
WAS_READ = datetime(2030, 3, 5, 8, 0, 0)

Lines = list[Any]


def _total(text: str) -> str:
    return checksum.from_bytes(text.encode("utf-8", "backslashreplace"))


def _id(number: int) -> str:
    return f"{number:012x}"


def _rating() -> dict[str, Any]:
    return {
        "core_document_terms": ["Vertrag", "Auftrag"],
        "archives": True,
        "read": {"ignore_file_names": ["thumbs.db"], "series_folder": []},
        "page_shape": _total("page"),
        "checksum": _total("everything"),
    }


def _header(**fields: Any) -> manifest.Header:
    values: dict[str, Any] = {
        "dossier_id": DOSSIER_ID,
        "dossier": "1370 Halle Nord",
        "type": "Projekt",
        "number": "1370",
        "folder_name": "1370_Halle_Nord",
        "folder_path": Path("P:/Projekte/1370_Halle_Nord"),
        "folder_time": TIME,
        "was_read": WAS_READ,
        "rating": _rating(),
    }
    values.update(fields)
    return manifest.Header(**values)


def _file(rel_path: str, **fields: Any) -> domain.ManifestEntry:
    name = rel_path.rsplit("/", 1)[-1]
    values: dict[str, Any] = {
        "rel_path": rel_path,
        "name": name,
        "extension": name.rpartition(".")[2].lower() if "." in name else "",
        "date": TIME,
        "size": len(rel_path),
        "checksum": _total(rel_path),
        "kind": "txt",
    }
    values.update(fields)
    return domain.ManifestEntry(**values)


def _members(count: int = 9) -> tuple[domain.ManifestEntry, ...]:
    return tuple(
        _file(f"Protokolle/Messung {i}.pdf", kind="text-pdf", series="Protokolle")
        for i in range(1, count + 1)
    )


def _simple_manifest(**header: Any) -> manifest.Manifest:
    return manifest.Manifest(
        header=_header(**header),
        files=(_file("Angebot.txt"), _file("Plaene/Grundriss EG.txt")),
    )


def _full_manifest() -> manifest.Manifest:
    return manifest.Manifest(
        header=_header(),
        folder=(
            manifest.Folder(rel_path="Plaene", phase_hint="AU", bulk_data_candidate=False),
            manifest.Folder(rel_path="Protokolle", phase_hint=None, bulk_data_candidate=True),
            manifest.Folder(rel_path="Schriftverkehr", phase_hint=None, bulk_data_candidate=False),
        ),
        files=(
            _file(
                "Angebot.txt",
                phase_hint="AN",
                text_source="text",
                with_text=True,
                truncated=True,
                warning="nur 3 von 9 Seiten gelesen",
            ),
            _file(
                "Plaene/Grundriss.pdf",
                kind="scan-plan",
                text_source="ocr",
                remark="liegt vermutlich falsch",
            ),
            _file(
                "Schriftverkehr/Anfrage Prüfbericht.eml",
                kind="eml",
                text_source="mail",
                subject="Anfrage Brückenlager",
                sender="Müller <mueller@example.org>",
                date_mail=datetime(2030, 2, 1, 9, 15, 0),
                attachments=(domain.Attachment(name="Plan.pdf", checksum=_total("plan")),),
            ),
            _file("Unterlagen.zip", kind="archive"),
            _file(
                "Unterlagen.zip › Bericht.txt",
                archive="Unterlagen.zip",
                date=datetime(2029, 1, 2, 3, 4, 5),
            ),
            _file("LIESMICH", extension=""),
            *_members(),
        ),
        without_result=(
            manifest.WithoutResult(rel_path="Offen.docx", reason="environment: Datei ist gesperrt"),
            manifest.WithoutResult(
                rel_path="Lang.pdf", reason="sheet locked", checksum=_total("lang"), was_read=True
            ),
        ),
        series_list=(
            manifest.Series(
                rel_path="Protokolle",
                count=9,
                period=manifest.Period(from_=date(2030, 1, 1), until=date(2030, 3, 4)),
                pattern="Messung #.pdf",
                extension="pdf",
                example=("Messung 1.pdf", "Messung 9.pdf"),
                sample=(
                    "Protokolle/Messung 1.pdf",
                    "Protokolle/Messung 5.pdf",
                    "Protokolle/Messung 9.pdf",
                ),
                similar=0.82,
                without_text=False,
                remark=None,
                via_term=False,
            ),
        ),
        series_reject=(
            manifest.SeriesReject(rel_path="Plaene", pattern="Grundriss #.pdf", similar=0.41),
        ),
        duplicates=(
            manifest.Duplicate(
                checksum=_total("plan"),
                rel_paths=("Plaene/Plan.pdf", "Schriftverkehr/Anfrage Prüfbericht.eml › Plan.pdf"),
            ),
        ),
        occurrences=manifest.Occurrences(
            occurrences=(
                manifest.Occurrence(
                    rel_path="Schriftverkehr/Anfrage Prüfbericht.eml",
                    name="Anfrage Prüfbericht.eml",
                    date=date(2030, 2, 1),
                    anchor=("mail", "postal_code"),
                    text="… 12345 Neustadt …",
                    count=2,
                    further_occurrence_locations=("Angebot.txt",),
                ),
            ),
            mail_header_data=(
                manifest.MailHeader(
                    rel_path="Schriftverkehr/Anfrage Prüfbericht.eml",
                    sender="Müller <mueller@example.org>",
                    subject="Anfrage Brückenlager",
                    date=datetime(2030, 2, 1, 9, 15, 0),
                ),
            ),
        ),
    )


def _work_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "work_dir"
    folder.mkdir()
    return folder


def _file_of_manifest(work_dir: Path, dossier_id: str = DOSSIER_ID) -> Path:
    return work_dir / "manifests" / f"{dossier_id}.jsonl"


def _raw_lines(path: Path) -> Lines:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _rewrite(path: Path, change: Callable[[Lines], object], *, tally: bool = True) -> None:
    """Changes the lines of a written manifest; with `count` the number of lines is right
    afterwards."""
    lines = _raw_lines(path)
    change(lines)
    last = lines[-1] if lines else None
    if tally and isinstance(last, dict) and last.get("line") == "end":
        last["lines"] = len(lines) - 1
    text = "".join(json.dumps(z, ensure_ascii=False) + "\n" for z in lines)
    path.write_text(text, encoding="utf-8")


def _first(lines: Lines, kind: str) -> dict[str, Any]:
    return next(z for z in lines if isinstance(z, dict) and z.get("line") == kind)


def _file_in_manifest_folder(work_dir: Path) -> list[str]:
    return sorted(p.name for p in (work_dir / "manifests").iterdir())


# --- Writing and reading ---------------------------------------------------------------------


def test_write_and_read_return_everything_unchanged(tmp_path):
    work_dir = _work_dir(tmp_path)
    written = _full_manifest()

    manifest.write(work_dir, written)

    assert manifest.read(work_dir, DOSSIER_ID) == written


def test_manifest_is_named_after_the_dossier_id(tmp_path):
    """Two folders with the same number each have their own manifest under their dossier id."""
    work_dir = _work_dir(tmp_path)
    first = _simple_manifest()
    secondary = _simple_manifest(dossier_id=OTHER_ID, folder_name="1370_Halle_Nord_alt")

    manifest.write(work_dir, first)
    manifest.write(work_dir, secondary)

    assert _file_in_manifest_folder(work_dir) == [f"{OTHER_ID}.jsonl", f"{DOSSIER_ID}.jsonl"]
    assert manifest.read(work_dir, DOSSIER_ID) == first
    assert manifest.read(work_dir, OTHER_ID) == secondary


def test_file_is_jsonl_header_first_end_last(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())
    raw = _file_of_manifest(work_dir).read_bytes()

    assert raw.endswith(b"\n") and b"\r\n" not in raw
    lines = _raw_lines(_file_of_manifest(work_dir))
    types = [z["line"] for z in lines]
    assert types == [
        "header",
        *["folder"] * 3,
        *["file"] * 15,
        *["without_result"] * 2,
        "series",
        "series_reject",
        "duplicate",
        "occurrences",
        "end",
    ]
    assert lines[-1] == {"line": "end", "lines": len(lines) - 1}


def test_header_carries_folder_time_in_the_text_format_of_file_times(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())

    header = _raw_lines(_file_of_manifest(work_dir))[0]

    assert header == {
        "line": "header",
        "dossier_id": DOSSIER_ID,
        "dossier": "1370 Halle Nord",
        "type": "Projekt",
        "number": "1370",
        "folder_name": "1370_Halle_Nord",
        "folder_path": str(Path("P:/Projekte/1370_Halle_Nord")),
        "folder_time": "2030-03-04T10:20:30",
        "was_read": "2030-03-05T08:00:00",
        "rating": _rating(),
    }


def test_header_without_identifier_and_unit_without_dossier(tmp_path):
    """G15: the header has no folder identifier; `dossier` and `number` may be empty."""
    work_dir = _work_dir(tmp_path)
    unit = _simple_manifest(dossier=None, number=None, folder_name="Vorlagen")

    manifest.write(work_dir, unit)

    assert "identifier" not in {field.name for field in dataclasses.fields(manifest.Header)}
    assert "identifier" not in _raw_lines(_file_of_manifest(work_dir))[0]
    assert manifest.read(work_dir, DOSSIER_ID) == unit


def test_file_line_without_text_and_without_derived_values(tmp_path):
    """Per file exactly the fields of the entry; the text stands in the text cache."""
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())

    line = _first(_raw_lines(_file_of_manifest(work_dir)), "file")

    fields = {field.name for field in dataclasses.fields(domain.ManifestEntry)}
    assert set(line) == fields | {"line"}
    assert "text" not in line
    assert line["date"] == "2030-03-04T10:20:30"
    assert line["size"] == len("Angebot.txt")


@pytest.mark.parametrize(
    ("kind", "field"),
    [("file", "with_text"), ("without_result", "checksum"), ("without_result", "was_read")],
)
def test_manifest_of_the_old_format_counts_as_missing(tmp_path, kind, field):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())

    _rewrite(_file_of_manifest(work_dir), lambda lines: _first(lines, kind).pop(field))

    assert manifest.read(work_dir, DOSSIER_ID) is None


def test_umlauts_survive_writing_and_reading(tmp_path):
    work_dir = _work_dir(tmp_path)
    written = _full_manifest()

    manifest.write(work_dir, written)

    raw = _file_of_manifest(work_dir).read_bytes()
    assert "Anfrage Prüfbericht.eml".encode() in raw
    assert "Brückenlager".encode() in raw
    was_read = manifest.read(work_dir, DOSSIER_ID)
    assert was_read is not None
    assert was_read.files[2].name == "Anfrage Prüfbericht.eml"


def test_single_surrogate_in_the_path_comes_back(tmp_path):
    """A surrogate character from a Windows path goes out as a JSON escape and comes back."""
    work_dir = _work_dir(tmp_path)
    written = manifest.Manifest(header=_header(), files=(_file("Brief\udc80.txt"),))

    manifest.write(work_dir, written)

    assert b"\\udc80" in _file_of_manifest(work_dir).read_bytes()
    assert manifest.read(work_dir, DOSSIER_ID) == written


def test_new_manifest_replaces_the_old_one_completely(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())
    new = _simple_manifest()

    manifest.write(work_dir, new)

    assert manifest.read(work_dir, DOSSIER_ID) == new
    assert _file_in_manifest_folder(work_dir) == [f"{DOSSIER_ID}.jsonl"]


def test_creates_the_manifest_folder_but_not_the_work_dir(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())
    assert (work_dir / "manifests").is_dir()

    missing = tmp_path / "other_work_dir"
    with pytest.raises(FileNotFoundError):
        manifest.write(missing, _simple_manifest())
    assert not missing.exists()


# --- Without dossier id and what would not come back unchanged ------------------------------


@pytest.mark.parametrize(
    "dossier_id", [None, "", "None", "3FA9C01B77D2", "../3fa9c01b77", "3fa9c01b"]
)
def test_without_a_valid_dossier_id_no_file_is_created(tmp_path, dossier_id):
    work_dir = _work_dir(tmp_path)

    with pytest.raises(ValueError):
        manifest.write(work_dir, _simple_manifest(dossier_id=dossier_id))

    assert not (work_dir / "manifests").exists() or _file_in_manifest_folder(work_dir) == []
    assert [p.name for p in tmp_path.rglob("*") if p.is_file()] == []


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            lambda k: dataclasses.replace(k, header=dataclasses.replace(k.header, type="")),
            id="empty_type",
        ),
        pytest.param(
            lambda k: dataclasses.replace(k, files=(_file("a.txt", name=""),)),
            id="leerer_name",
        ),
        pytest.param(
            lambda k: dataclasses.replace(
                k, files=(_file("a.txt", date=datetime(2030, 1, 1, 0, 0, 0, 500)),)
            ),
            id="date_with_fraction",
        ),
        pytest.param(
            lambda k: dataclasses.replace(k, files=[_file("a.txt")]),
            id="list_instead_tuple",
        ),
        pytest.param(
            lambda k: dataclasses.replace(k, files=(_file("a.txt", warning=""),)),
            id="leerer_text_instead_empty",
        ),
        pytest.param(
            lambda k: dataclasses.replace(k, files=(_file("a.txt", checksum="abc"),)),
            id="none_checksum",
        ),
        pytest.param(
            lambda k: dataclasses.replace(
                k, header=dataclasses.replace(k.header, rating={"checksum": _total("x")})
            ),
            id="rating_incomplete",
        ),
    ],
)
def test_write_rejects_what_would_not_come_back_valid(tmp_path, change):
    """A manifest that would count as "not there" when reading would be re-read every run:
    reject."""
    work_dir = _work_dir(tmp_path)
    old = _simple_manifest()
    manifest.write(work_dir, old)

    with pytest.raises(ValueError):
        manifest.write(work_dir, change(old))

    assert manifest.read(work_dir, DOSSIER_ID) == old
    assert _file_in_manifest_folder(work_dir) == [f"{DOSSIER_ID}.jsonl"]


# --- Atomic ----------------------------------------------------------------------------------


def test_abort_while_replacing_leaves_the_old_manifest_whole(tmp_path, monkeypatch):
    work_dir = _work_dir(tmp_path)
    old = _full_manifest()
    manifest.write(work_dir, old)
    place = places.feed(monkeypatch, "vbkb.base.files._replace")

    with pytest.raises(places.ProcessDies):
        manifest.write(work_dir, _simple_manifest())

    assert place.triggered == 1
    assert manifest.read(work_dir, DOSSIER_ID) == old
    assert _file_in_manifest_folder(work_dir) == [f"{DOSSIER_ID}.jsonl"]


def test_disk_full_leaves_the_old_manifest_whole(tmp_path, monkeypatch):
    work_dir = _work_dir(tmp_path)
    old = _full_manifest()
    manifest.write(work_dir, old)
    places.feed(monkeypatch, "vbkb.base.files._file_write", error=places.disk_full())

    with pytest.raises(OSError):
        manifest.write(work_dir, _simple_manifest())

    assert manifest.read(work_dir, DOSSIER_ID) == old
    assert _file_in_manifest_folder(work_dir) == [f"{DOSSIER_ID}.jsonl"]


# --- Valid or not there ----------------------------------------------------------------------


def test_missing_manifest_is_not_there(tmp_path):
    work_dir = _work_dir(tmp_path)
    assert manifest.read(work_dir, DOSSIER_ID) is None

    manifest.write(work_dir, _simple_manifest(dossier_id=OTHER_ID))
    assert manifest.read(work_dir, DOSSIER_ID) is None


def _file_line(lines: Lines) -> dict[str, Any]:
    return _first(lines, "file")


def _header_line(lines: Lines) -> dict[str, Any]:
    return lines[0]


CORRUPT: dict[str, tuple[Callable[[Lines], object], bool]] = {
    "truncate_without_end": (lambda z: z.pop(), True),
    "without_header": (lambda z: z.pop(0), True),
    "header_not_initially": (lambda z: z.insert(1, z.pop(0)), True),
    "two_headers": (lambda z: z.insert(1, dict(z[0])), True),
    "end_not_last": (lambda z: z.insert(len(z) - 2, z.pop()), False),
    "two_ends": (lambda z: z.insert(len(z) - 1, dict(z[-1])), True),
    "wrong_line_figure": (lambda z: z[-1].update(lines=z[-1]["lines"] + 1), False),
    "line_figure_as_text": (lambda z: z[-1].update(lines=str(z[-1]["lines"])), False),
    "entry_as_text": (lambda z: z.__setitem__(1, "Angebot.txt"), True),
    "line_as_list": (lambda z: z.__setitem__(1, ["file", "Angebot.txt"]), True),
    "time_as_figure": (lambda z: _file_line(z).update(date=1900000000), True),
    "time_with_zone": (lambda z: _file_line(z).update(date="2030-03-04T10:20:30+01:00"), True),
    "time_with_fraction": (lambda z: _file_line(z).update(date="2030-03-04T10:20:30.5"), True),
    "leerer_header": (lambda z: z.__setitem__(0, {"line": "header"}), True),
    "leerer_name": (lambda z: _file_line(z).update(name=""), True),
    "unknown_line": (lambda z: z.insert(1, {"line": "lieferschein"}), True),
    "line_without_type": (lambda z: _file_line(z).pop("line"), True),
    "identifier_in_header": (lambda z: _header_line(z).update(identifier="1407374883553285"), True),
    "missing_field": (lambda z: _file_line(z).pop("kind"), True),
    "size_as_wahrheitswert": (lambda z: _file_line(z).update(size=True), True),
    "size_negativ": (lambda z: _file_line(z).update(size=-1), True),
    "size_as_decimal": (lambda z: _file_line(z).update(size=11.0), True),
    "checksum_short": (lambda z: _file_line(z).update(checksum="abc"), True),
    "checksum_large": (
        lambda z: _file_line(z).update(checksum=_file_line(z)["checksum"].upper()),
        True,
    ),
    "leerer_text_instead_empty": (lambda z: _file_line(z).update(warning=""), True),
    "foreign_dossier_id": (lambda z: _header_line(z).update(dossier_id=OTHER_ID), True),
    "rating_as_list": (lambda z: _header_line(z).update(rating=[]), True),
    "rating_without_checksum": (lambda z: _header_line(z)["rating"].pop("checksum"), True),
    "rating_more_fields": (lambda z: _header_line(z)["rating"].update(version=2), True),
    "twice_occurrences": (lambda z: z.insert(len(z) - 1, dict(_first(z, "occurrences"))), True),
    "series_count_as_text": (lambda z: _first(z, "series").update(count="9"), True),
    "attachment_without_checksum": (
        lambda z: next(x for x in z if x.get("attachments"))["attachments"][0].pop("checksum"),
        True,
    ),
    "occurrence_as_text": (
        lambda z: _first(z, "occurrences").update(occurrences=["Anfrage.eml"]),
        True,
    ),
}


@pytest.mark.parametrize("scenario", sorted(CORRUPT))
def test_spoiled_manifest_counts_as_not_there(tmp_path, scenario):
    """Truncated, headless, malformed: never a crash, the manifest is not there."""
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())
    change, tally = CORRUPT[scenario]
    _rewrite(_file_of_manifest(work_dir), change, tally=tally)

    assert manifest.read(work_dir, DOSSIER_ID) is None
    assert manifest.stock(work_dir) == {}


def test_manifest_rewritten_unchanged_stays_valid(tmp_path):
    """Control for the spoiled manifests: rewriting alone spoils nothing."""
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())

    _rewrite(_file_of_manifest(work_dir), lambda z: None)

    assert manifest.read(work_dir, DOSSIER_ID) == _full_manifest()


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"\n", id="only_line_end"),
        pytest.param(b"{kaputt\n", id="none_json"),
        pytest.param(b"\xff\xfe\x00\x00\n", id="none_utf8"),
        pytest.param(b"null\n", id="null"),
    ],
)
def test_broken_bytes_count_as_not_there(tmp_path, raw):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())
    _file_of_manifest(work_dir).write_bytes(raw)

    assert manifest.read(work_dir, DOSSIER_ID) is None


def test_half_written_manifest_counts_as_not_there(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())
    raw = _file_of_manifest(work_dir).read_bytes()

    for cut in (len(raw) // 3, len(raw) // 2, len(raw) - 2):
        _file_of_manifest(work_dir).write_bytes(raw[:cut])
        assert manifest.read(work_dir, DOSSIER_ID) is None


def test_no_number_as_similarity_counts_as_not_there(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())
    path = _file_of_manifest(work_dir)
    path.write_text(path.read_text(encoding="utf-8").replace("0.82", "NaN"), encoding="utf-8")

    assert manifest.read(work_dir, DOSSIER_ID) is None


@pytest.mark.parametrize(
    "field",
    ["dossier_id", "type", "folder_name", "folder_path", "folder_time", "was_read", "rating"],
)
@pytest.mark.parametrize("value", ["missing", "", None])
def test_header_without_a_required_field_is_invalid(tmp_path, field, value):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())

    def change(lines: Lines) -> None:
        if value == "missing":
            del lines[0][field]
        else:
            lines[0][field] = value

    _rewrite(_file_of_manifest(work_dir), change)

    assert manifest.read(work_dir, DOSSIER_ID) is None


def test_foreign_and_leftover_files_in_the_manifest_folder_do_not_interfere(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())
    manifest_folder = work_dir / "manifests"
    (manifest_folder / f"{OTHER_ID}.jsonl.4711.tmp").write_text("{half", encoding="utf-8")
    (manifest_folder / "notiz.txt").write_text("von Hand\n", encoding="utf-8")
    (manifest_folder / "kein-name.jsonl").write_text("{}\n", encoding="utf-8")

    assert set(manifest.stock(work_dir)) == {DOSSIER_ID}
    assert manifest.read(work_dir, DOSSIER_ID) == _simple_manifest()


def test_locked_manifest_is_not_readable_instead_of_not_there(tmp_path):
    """Not readable is not "not there": a locked manifest raises instead of silently missing."""
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())

    with access.locked(_file_of_manifest(work_dir)):
        with pytest.raises(OSError):
            manifest.read(work_dir, DOSSIER_ID)
        with pytest.raises(OSError):
            manifest.stock(work_dir)


# --- Series, duplicates, occurrences ---------------------------------------------------------


def test_series_with_its_fields_and_members_as_files(tmp_path):
    """The series line carries no members; the members stand each as a file with `series`."""
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())

    lines = _raw_lines(_file_of_manifest(work_dir))
    series = _first(lines, "series")
    assert set(series) == {
        "line",
        "rel_path",
        "count",
        "period",
        "pattern",
        "extension",
        "example",
        "sample",
        "similar",
        "without_text",
        "remark",
        "via_term",
    }
    assert series["period"] == {"from": "2030-01-01", "until": "2030-03-04"}
    members = [z for z in lines if z["line"] == "file" and z["series"] == "Protokolle"]
    assert len(members) == series["count"] == 9
    assert _first(lines, "series_reject") == {
        "line": "series_reject",
        "rel_path": "Plaene",
        "pattern": "Grundriss #.pdf",
        "similar": 0.41,
    }


def test_single_file_and_series_of_nine_are_ten_file_lines(tmp_path):
    """Document count with series, part of the manifest: all ten documents stand in it."""
    work_dir = _work_dir(tmp_path)
    written = manifest.Manifest(header=_header(), files=(_file("Brief.txt"), *_members(9)))

    manifest.write(work_dir, written)

    was_read = manifest.read(work_dir, DOSSIER_ID)
    assert was_read is not None
    assert len(was_read.files) == 10
    assert sum(1 for d in was_read.files if d.series is None) == 1


def test_empty_occurrences_are_a_statement(tmp_path):
    """ "Searched, found nothing" is something other than "not searched"."""
    work_dir = _work_dir(tmp_path)
    search = manifest.Manifest(
        header=_header(), occurrences=manifest.Occurrences(occurrences=(), mail_header_data=())
    )
    manifest.write(work_dir, search)
    assert _first(_raw_lines(_file_of_manifest(work_dir)), "occurrences") == {
        "line": "occurrences",
        "occurrences": [],
        "mail_header_data": [],
    }
    assert manifest.read(work_dir, DOSSIER_ID) == search

    not_search = manifest.Manifest(header=_header())
    manifest.write(work_dir, not_search)
    assert "occurrences" not in [z["line"] for z in _raw_lines(_file_of_manifest(work_dir))]
    was_read = manifest.read(work_dir, DOSSIER_ID)
    assert was_read is not None and was_read.occurrences is None


def test_manifest_carries_occurrences_mail_headers_and_number(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())

    was_read = manifest.read(work_dir, DOSSIER_ID)

    assert was_read is not None and was_read.occurrences is not None
    assert was_read.header.number == "1370"
    assert was_read.occurrences.occurrences[0].anchor == ("mail", "postal_code")
    assert was_read.occurrences.mail_header_data[0].sender == "Müller <mueller@example.org>"


def test_imprint_of_the_occurrences():
    full = _full_manifest()
    assert full.occurrences is not None
    imprint = manifest.occurrence_imprint(full)

    assert imprint is not None and len(imprint) == 64
    # Without an occurrence statement no imprint.
    assert manifest.occurrence_imprint(dataclasses.replace(full, occurrences=None)) is None
    # Only a new read time (or another file) does not change it.
    later = dataclasses.replace(
        full,
        header=dataclasses.replace(full.header, was_read=datetime(2031, 1, 1, 0, 0, 0)),
        files=full.files[:2],
    )
    assert manifest.occurrence_imprint(later) == imprint
    # A new occurrence changes it.
    new = dataclasses.replace(
        full.occurrences.occurrences[0], rel_path="Angebot.txt", name="Angebot.txt"
    )
    more = dataclasses.replace(
        full,
        occurrences=dataclasses.replace(
            full.occurrences, occurrences=(*full.occurrences.occurrences, new)
        ),
    )
    assert manifest.occurrence_imprint(more) != imprint
    # Empty occurrences have an imprint, unlike none.
    empty = dataclasses.replace(
        full, occurrences=manifest.Occurrences(occurrences=(), mail_header_data=())
    )
    assert manifest.occurrence_imprint(empty) not in (None, imprint)


def test_imprint_survives_writing_and_reading(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _full_manifest())

    was_read = manifest.read(work_dir, DOSSIER_ID)

    assert was_read is not None
    assert manifest.occurrence_imprint(was_read) == manifest.occurrence_imprint(_full_manifest())


# --- Taking over the checksum ----------------------------------------------------------------


def test_known_checksums_by_path_date_and_size():
    full = _full_manifest()

    known = manifest.known_check_totals(full)

    letter = full.files[0]
    assert known[(letter.rel_path, letter.date, letter.size)] == letter.checksum
    assert (letter.rel_path, letter.date, letter.size + 1) not in known
    assert (letter.rel_path, datetime(2030, 3, 4, 10, 20, 31), letter.size) not in known
    assert len(known) == len(full.files)


# --- Stock -----------------------------------------------------------------------------------


def test_stock_without_manifest_folder_is_empty(tmp_path):
    work_dir = _work_dir(tmp_path)

    assert manifest.stock(work_dir) == {}
    assert not (work_dir / "manifests").exists()


def test_stock_without_work_dir_is_an_error(tmp_path):
    with pytest.raises(OSError):
        manifest.stock(tmp_path / "gives_it_not")


def test_stock_with_header_and_youngest_file(tmp_path):
    """Per case header and youngest date; archive contents do not count, without files no date."""
    work_dir = _work_dir(tmp_path)
    newest = datetime(2030, 5, 6, 7, 8, 9)
    with_files = manifest.Manifest(
        header=_header(),
        files=(
            _file("Alt.txt"),
            _file("Neu.txt", date=newest),
            _file("a.zip", kind="archive"),
            _file("a.zip › aus der Zukunft.txt", archive="a.zip", date=datetime(2040, 1, 1)),
        ),
    )
    without_files = manifest.Manifest(header=_header(dossier_id=OTHER_ID, folder_name="1371_Leer"))
    manifest.write(work_dir, with_files)
    manifest.write(work_dir, without_files)

    stock = manifest.stock(work_dir)

    assert list(stock) == sorted([DOSSIER_ID, OTHER_ID])
    assert stock[DOSSIER_ID] == manifest.StockEntry(header=with_files.header, newest=newest)
    assert stock[OTHER_ID] == manifest.StockEntry(header=without_files.header, newest=None)


def test_stock_does_not_reread_unchanged_manifests(tmp_path, monkeypatch):
    work_dir = _work_dir(tmp_path)
    for number in range(1, 6):
        manifest.write(
            work_dir, _simple_manifest(dossier_id=_id(number), folder_name=f"13{number}0_X")
        )
    only_then = manifest.stock(work_dir)
    read = places.with_write(monkeypatch, "vbkb.base.files.read_bytes")

    assert manifest.stock(work_dir) == only_then
    assert read.calls == []

    manifest.write(work_dir, _simple_manifest(dossier_id=_id(3), folder_name="1330_Geaendert"))
    afterwards = manifest.stock(work_dir)

    assert [Path(a.args[0]).name for a in read.calls] == [f"{_id(3)}.jsonl"]
    assert afterwards[_id(3)].header.folder_name == "1330_Geaendert"


def test_stock_notices_change_disappearance_and_return(tmp_path):
    work_dir = _work_dir(tmp_path)
    first = _simple_manifest()
    secondary = _simple_manifest(dossier_id=OTHER_ID, folder_name="1371_Kita")
    manifest.write(work_dir, first)
    manifest.write(work_dir, secondary)
    assert set(manifest.stock(work_dir)) == {DOSSIER_ID, OTHER_ID}

    _file_of_manifest(work_dir, OTHER_ID).unlink()
    assert set(manifest.stock(work_dir)) == {DOSSIER_ID}

    manifest.write(work_dir, secondary)
    assert set(manifest.stock(work_dir)) == {DOSSIER_ID, OTHER_ID}

    manifest.write(work_dir, dataclasses.replace(first, header=_header(type="Angebot")))
    assert manifest.stock(work_dir)[DOSSIER_ID].header.type == "Angebot"


def _fresh(work_dir: Path, target: Path) -> dict[str, manifest.StockEntry]:
    """Stock of the same manifests, freshly read (other location, nothing remembered)."""
    shutil.copytree(work_dir, target)
    return manifest.stock(target)


def test_stock_with_interim_memory_equals_fresh(tmp_path):
    """Also with the same size and the same time but different content; also with invalid ones."""
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())
    manifest.write(work_dir, _simple_manifest(dossier_id=OTHER_ID, folder_name="1371_Kita"))
    manifest.stock(work_dir)
    path = _file_of_manifest(work_dir)
    beforehand = path.stat()

    manifest.write(work_dir, _simple_manifest(folder_name="1370_Halle_Sued"))
    os.utime(path, ns=(beforehand.st_atime_ns, beforehand.st_mtime_ns))
    assert path.stat().st_size == beforehand.st_size
    assert path.stat().st_mtime_ns == beforehand.st_mtime_ns
    remember = manifest.stock(work_dir)
    assert remember[DOSSIER_ID].header.folder_name == "1370_Halle_Sued"
    assert remember == _fresh(work_dir, tmp_path / "fresh1")

    _rewrite(_file_of_manifest(work_dir, OTHER_ID), lambda z: z.pop(0))
    remember = manifest.stock(work_dir)
    assert set(remember) == {DOSSIER_ID}
    assert remember == _fresh(work_dir, tmp_path / "fresh2")

    manifest.write(work_dir, _simple_manifest(dossier_id=OTHER_ID, folder_name="1371_Kita"))
    remember = manifest.stock(work_dir)
    assert set(remember) == {DOSSIER_ID, OTHER_ID}
    assert remember == _fresh(work_dir, tmp_path / "fresh3")


def test_stock_hands_out_copies(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())
    only_then = manifest.stock(work_dir)

    only_then[DOSSIER_ID].header.rating["archives"] = False
    only_then[DOSSIER_ID].header.rating["read"]["series_folder"].append("Fotos")
    del only_then[DOSSIER_ID]
    only_then[OTHER_ID] = "foreign"

    again = manifest.stock(work_dir)
    assert set(again) == {DOSSIER_ID}
    assert again[DOSSIER_ID].header.rating == _rating()


def test_to_rel_path_finds_the_dossier_id_per_type_and_folder_name(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())
    manifest.write(work_dir, _simple_manifest(dossier_id=OTHER_ID, type="Angebot"))
    stock = manifest.stock(work_dir)

    assert manifest.to_rel_path(stock, "Projekt", "1370_Halle_Nord") == DOSSIER_ID
    assert manifest.to_rel_path(stock, "Angebot", "1370_Halle_Nord") == OTHER_ID
    assert manifest.to_rel_path(stock, "Projekt", "1371_Kita_Sonnenweg") is None


def test_to_rel_path_takes_the_one_read_last_with_two_manifests(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest(was_read=datetime(2030, 3, 6, 0, 0, 0)))
    manifest.write(work_dir, _simple_manifest(dossier_id=OTHER_ID, was_read=WAS_READ))

    assert (
        manifest.to_rel_path(manifest.stock(work_dir), "Projekt", "1370_Halle_Nord") == DOSSIER_ID
    )


def test_stock_names_the_checksums_of_the_loose_files(tmp_path):
    """Archive contents do not count; the checksums are not part of the equality of two entries."""
    work_dir = _work_dir(tmp_path)
    manifest.write(
        work_dir,
        manifest.Manifest(
            header=_header(),
            files=(
                _file("Alt.txt"),
                _file("a.zip", kind="archive"),
                _file("a.zip › innen.txt", archive="a.zip"),
            ),
        ),
    )

    entry = manifest.stock(work_dir)[DOSSIER_ID]

    assert entry.check_totals == {_total("Alt.txt"), _total("a.zip")}
    assert entry == manifest.StockEntry(header=entry.header, newest=entry.newest)


def test_stock_counts_the_files_on_the_server(tmp_path):
    """Without archive contents, with files without a result. A file that has a line and is without
    result, or an archive with several such members, is one file."""
    work_dir = _work_dir(tmp_path)
    without = ("Gesperrt.pdf", "Alt.txt", "a.zip", "a.zip")
    manifest.write(
        work_dir,
        manifest.Manifest(
            header=_header(),
            files=(
                _file("Alt.txt"),
                _file("a.zip", kind="archive"),
                _file("a.zip › innen.txt", archive="a.zip"),
                *_members(),
            ),
            without_result=tuple(
                manifest.WithoutResult(rel_path=rel_path, reason="gesperrt") for rel_path in without
            ),
        ),
    )
    manifest.write(work_dir, manifest.Manifest(header=_header(dossier_id=OTHER_ID)))

    stock = manifest.stock(work_dir)

    assert stock[DOSSIER_ID].file_count == 3 + 9
    assert stock[OTHER_ID].file_count == 0


# --- Delete ----------------------------------------------------------------------------------


def test_delete_removes_the_manifest_and_only_it(tmp_path):
    work_dir = _work_dir(tmp_path)
    manifest.write(work_dir, _simple_manifest())
    manifest.write(work_dir, _simple_manifest(dossier_id=OTHER_ID, folder_name="1371_Kita"))
    assert set(manifest.stock(work_dir)) == {DOSSIER_ID, OTHER_ID}

    assert manifest.delete(work_dir, DOSSIER_ID) is True

    assert not _file_of_manifest(work_dir).exists()
    assert set(manifest.stock(work_dir)) == {OTHER_ID}
    assert manifest.read(work_dir, DOSSIER_ID) is None


def test_delete_without_a_manifest_is_false(tmp_path):
    work_dir = _work_dir(tmp_path)

    assert manifest.delete(work_dir, DOSSIER_ID) is False
    assert not (work_dir / "manifests").exists()


def test_delete_checks_the_dossier_id(tmp_path):
    with pytest.raises(ValueError):
        manifest.delete(_work_dir(tmp_path), "../x")
