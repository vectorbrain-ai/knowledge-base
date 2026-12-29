"""Tests for `storage.human_task`: read notes and extra text, create templates exclusively."""

from datetime import date, datetime

import pytest

from tests.environment import access
from vbkb.storage import dossier_parts, human_task
from vbkb.tasks import dossier_publish

GERMAN = human_task.Blocks(
    open="Änderungen an der Akte",
    adopt="Änderungen an der Akte — übernommen",
    end="<!-- Ende der Änderungen -->",
)
ENGLISH = human_task.Blocks(
    open="Changes to the dossier",
    adopt="Changes to the dossier — taken over",
    end="<!-- End of changes -->",
)

NOTES = """# Notizen – 4711 Musterhalle
[[_Project]]

## Änderungen an der Akte
- 2026-12-05 14:30 Meier: Baubeginn verschoben auf 12.01.
- 2026-12-06 08:05 Dr. Schulz: Hinweis: Zufahrt nur über Nordtor.
<!-- Ende der Änderungen -->

## Änderungen an der Akte — übernommen
- 2026-11-20 09:05 Schulz: Auftraggeber ist die Stadt.

## 2026-12-01
Freitext der Tagesnotiz
zweite Zeile

## 2026-11-25
Telefonat mit dem Planer.
"""


def _dossier(tmp_path, text: str | bytes | None = None):
    dossier = tmp_path / "Projekte" / "4711 Musterhalle"
    dossier.mkdir(parents=True)
    if text is not None:
        data = text.encode("utf-8") if isinstance(text, str) else text
        (dossier / human_task.NOTES).write_bytes(data)
    return dossier


# --- Read notes --------------------------------------------------------------------------------


def test_block_and_taken_over_are_read(tmp_path):
    entries = human_task.note_read(_dossier(tmp_path, NOTES), GERMAN)
    changes = [e for e in entries if e.type == human_task.CHANGE]
    assert [(e.time, e.author, e.text, e.adopt) for e in changes] == [
        (datetime(2026, 12, 5, 14, 30), "Meier", "Baubeginn verschoben auf 12.01.", False),
        (datetime(2026, 12, 6, 8, 5), "Dr. Schulz", "Hinweis: Zufahrt nur über Nordtor.", False),
        (datetime(2026, 11, 20, 9, 5), "Schulz", "Auftraggeber ist die Stadt.", True),
    ]
    assert [e.date for e in changes] == [
        date(2026, 12, 5),
        date(2026, 12, 6),
        date(2026, 11, 20),
    ]
    check_totals = [e.checksum for e in entries]
    assert all(len(p) == 64 and int(p, 16) >= 0 for p in check_totals)
    assert len(set(check_totals)) == len(check_totals)


def test_moved_entry_keeps_checksum(tmp_path):
    open_ = """## Änderungen an der Akte
- 2026-12-05 14:30 Meier: Baubeginn verschoben auf 12.01.
<!-- Ende der Änderungen -->

## Änderungen an der Akte — übernommen
"""
    move = """## Änderungen an der Akte
<!-- Ende der Änderungen -->

## Änderungen an der Akte — übernommen
- 2026-12-05 14:30 Meier: Baubeginn verschoben auf 12.01.
"""
    (beforehand,) = human_task.note_read(_dossier(tmp_path / "a", open_), GERMAN)
    (afterwards,) = human_task.note_read(_dossier(tmp_path / "b", move), GERMAN)
    assert (beforehand.adopt, afterwards.adopt) == (False, True)
    assert beforehand.checksum == afterwards.checksum


def test_checksum_depends_on_the_content(tmp_path):
    def total(line: str) -> str:
        text = f"## Änderungen an der Akte\n{line}\n"
        folder = tmp_path / str(len(list(tmp_path.iterdir())))
        (entry,) = human_task.note_read(_dossier(folder, text), GERMAN)
        return entry.checksum

    reason = total("- 2026-12-05 14:30 Meier: Text")
    assert total("- 2026-12-05 14:30 Meier: Text") == reason
    assert total("- 2026-12-05 14:31 Meier: Text") != reason
    assert total("- 2026-12-05 14:30 Schulz: Text") != reason
    assert total("- 2026-12-05 14:30 Meier: Text!") != reason


def test_time_with_a_dot_counts_like_a_colon(tmp_path):
    # Finnish Windows writes the time as 14.05; the change counts all the same.
    text = """## Änderungen an der Akte
- 2026-12-05 14.30 Meier: Baubeginn verschoben.
<!-- Ende der Änderungen -->
"""
    (entry,) = human_task.note_read(_dossier(tmp_path, text), GERMAN)
    assert (entry.type, entry.time, entry.author) == (
        human_task.CHANGE,
        datetime(2026, 12, 5, 14, 30),
        "Meier",
    )


def test_day_notes_as_own_entries(tmp_path):
    entries = human_task.note_read(_dossier(tmp_path, NOTES), GERMAN)
    days = [e for e in entries if e.type == human_task.DAY_NOTE]
    assert [(e.date, e.text, e.time, e.author) for e in days] == [
        (date(2026, 12, 1), "Freitext der Tagesnotiz\nzweite Zeile", None, None),
        (date(2026, 11, 25), "Telefonat mit dem Planer.", None, None),
    ]
    assert days[0].checksum != days[1].checksum


def test_free_form_line_in_the_block_is_a_note(tmp_path):
    text = """## Änderungen an der Akte
- 2026-12-05 14:30 Meier: Baubeginn verschoben.
- Zufahrt über Hof B
Schlüssel beim Hausmeister
- 2026-13-05 14:30 Meier: kein Kalendertag
<!-- Ende der Änderungen -->
"""
    entries = human_task.note_read(_dossier(tmp_path, text), GERMAN)
    assert [e.type for e in entries] == [human_task.CHANGE, human_task.NOTE]
    note = entries[1]
    assert note.text == (
        "Zufahrt über Hof B\nSchlüssel beim Hausmeister\n2026-13-05 14:30 Meier: kein Kalendertag"
    )
    assert (note.time, note.date, note.author, note.adopt) == (
        None,
        None,
        None,
        False,
    )


def test_what_stands_outside_the_blocks_is_no_entry(tmp_path):
    text = """# Notizen – 4711 Musterhalle
[[_Project]]
Lose Zeile oben

## Allgemeines
- 2026-12-05 14:30 Meier: steht nicht im Block

## Änderungen an der Akte
<!-- Ende der Änderungen -->
- 2026-12-05 14:30 Meier: nach der Endmarke

### 2026-12-01
"""
    assert human_task.note_read(_dossier(tmp_path, text), GERMAN) == ()


def test_subheading_belongs_to_the_day_note(tmp_path):
    text = "## 2026-12-01\nOben\n### Einzelheiten\nUnten\n\n## 2026-12-02\n\n# Ende\n"
    (entry,) = human_task.note_read(_dossier(tmp_path, text), GERMAN)
    assert entry.text == "Oben\n### Einzelheiten\nUnten"


def test_empty_day_note_and_no_calendar_day(tmp_path):
    text = "## 2026-12-02\n\n## 2026-02-30\nkein Tag\n"
    assert human_task.note_read(_dossier(tmp_path, text), GERMAN) == ()


@pytest.mark.parametrize(
    "data",
    [
        NOTES.encode("utf-8-sig"),
        NOTES.replace("\n", "\r\n").encode("utf-8"),
        NOTES.encode("utf-16"),
        NOTES.encode("cp1252"),
    ],
    ids=["bom", "crlf", "utf16", "ansi"],
)
def test_human_text_in_every_form(tmp_path, data):
    entries = human_task.note_read(_dossier(tmp_path, data), GERMAN)
    assert entries == human_task.note_read(_dossier(tmp_path / "utf8", NOTES), GERMAN)
    assert len(entries) == 5


def test_without_file_empty(tmp_path):
    dossier = _dossier(tmp_path)
    assert human_task.note_read(dossier, GERMAN) == ()
    assert human_task.as_documents(human_task.note_read(dossier, GERMAN)) == ()


def test_unreadable_file_raises_oserror(tmp_path):
    dossier = _dossier(tmp_path, NOTES)
    with access.locked(dossier / human_task.NOTES), pytest.raises(OSError):
        human_task.note_read(dossier, GERMAN)


def test_as_documents_form(tmp_path):
    text = NOTES + "\n## Änderungen an der Akte — übernommen\nformlos\n"
    entries = human_task.note_read(_dossier(tmp_path, text), GERMAN)
    documents = human_task.as_documents(entries)
    assert [d.rel_path for d in documents] == [
        "_Notes.md (change 2026-12-05 14:30, Meier)",
        "_Notes.md (change 2026-12-06 08:05, Dr. Schulz)",
        "_Notes.md (change 2026-11-20 09:05, Schulz)",
        "_Notes.md (day note 2026-12-01)",
        "_Notes.md (day note 2026-11-25)",
        "_Notes.md (note without date)",
    ]
    assert [d.checksum for d in documents] == [e.checksum for e in entries]
    assert documents[0].text == "Baubeginn verschoben auf 12.01."
    assert not hasattr(documents[0], "date")


def test_as_documents_same_content_once(tmp_path):
    text = """## Änderungen an der Akte
- 2026-12-05 14:30 Meier: doppelt
<!-- Ende der Änderungen -->

## Änderungen an der Akte — übernommen
- 2026-12-05 14:30 Meier: doppelt
"""
    entries = human_task.note_read(_dossier(tmp_path, text), GERMAN)
    assert len(entries) == 2
    assert len(human_task.as_documents(entries)) == 1


# --- Extra text of the people ------------------------------------------------------------------


def test_read_further(tmp_path):
    dossier = _dossier(tmp_path)
    assert human_task.further_read(dossier) is None
    parts = dossier_parts.parts_folder(dossier)
    parts.mkdir()
    (parts / "further.md").write_bytes("Frei\r\nvon Hand ä".encode("cp1252"))
    assert human_task.further_read(dossier) == "Frei\nvon Hand ä"


def test_further_locked_raises(tmp_path):
    dossier = _dossier(tmp_path)
    parts = dossier_parts.parts_folder(dossier)
    parts.mkdir()
    (parts / "further.md").write_text("x", encoding="utf-8")
    with access.locked(parts / "further.md"), pytest.raises(OSError):
        human_task.further_read(dossier)


def test_blocks_under_english_names_are_read(tmp_path):
    text = """# Notes – 4711 Sample hall
[[_Project]]

## Changes to the dossier
- 2026-12-05 14:30 Miller: Start of work postponed.
free line
<!-- End of changes -->

## Changes to the dossier — taken over
- 2026-11-20 09:05 Smith: The client is the city.
"""
    entries = human_task.note_read(_dossier(tmp_path, text), ENGLISH)
    assert [(e.type, e.author, e.text, e.adopt) for e in entries] == [
        (human_task.CHANGE, "Miller", "Start of work postponed.", False),
        (human_task.NOTE, None, "free line", False),
        (human_task.CHANGE, "Smith", "The client is the city.", True),
    ]


def test_german_blocks_under_english_names_give_no_changes(tmp_path):
    dossier = _dossier(tmp_path, NOTES)
    entries = human_task.note_read(dossier, ENGLISH)
    assert [e for e in entries if e.type != human_task.DAY_NOTE] == []
    assert [e.date for e in entries] == [date(2026, 12, 1), date(2026, 11, 25)]


def test_wording_gives_the_german_blocks():
    assert dossier_publish.notes_blocks() == GERMAN


# --- Create templates exclusively --------------------------------------------------------------


def test_create_template_form_as_in_the_memory(tmp_path):
    dossier = _dossier(tmp_path)
    assert human_task.template_create(dossier, "6411", "Nordwiek - Umgestaltung Hofweg", "Notizen")
    assert (dossier / "_Notes.md").read_bytes() == (
        "# Notizen – 6411 Nordwiek - Umgestaltung Hofweg\n[[_Project]]\n".encode()
    )
    assert human_task.note_read(dossier, GERMAN) == ()


def test_template_without_number(tmp_path):
    dossier = _dossier(tmp_path)
    assert human_task.template_create(dossier, None, "Vorlagen", "Notizen")
    assert (dossier / "_Notes.md").read_text(encoding="utf-8").startswith("# Notizen – Vorlagen\n")


def test_write_if_missing_no_clobber(tmp_path):
    dossier = _dossier(tmp_path, "Meine Notiz\n")
    folder = dossier / "Plaene"
    folder.mkdir()
    (folder / "_Folder.md").write_text("von Hand ergänzt\n", encoding="utf-8")
    beforehand = {p: p.read_bytes() for p in (dossier / "_Notes.md", folder / "_Folder.md")}

    assert human_task.template_create(dossier, "4711", "Musterhalle", "Notizen") is False
    assert human_task.placeholder_create(folder, "%%Text.%%") is False

    assert {p: p.read_bytes() for p in beforehand} == beforehand
    assert sorted(p.name for p in dossier.rglob("*")) == ["Plaene", "_Folder.md", "_Notes.md"]


def test_placeholder_form_as_in_the_memory(tmp_path):
    folder = tmp_path / "13. Bilder"
    folder.mkdir()
    assert human_task.placeholder_create(folder, "%%Any text — from the caller.%%")
    assert (folder / "_Folder.md").read_text(encoding="utf-8") == (
        "%%Any text — from the caller.%%\n"
    )


def test_create_without_folder_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        human_task.template_create(tmp_path / "missing", "1", "x", "Notizen")
    with pytest.raises(FileNotFoundError):
        human_task.placeholder_create(tmp_path / "missing", "x")
    assert list(tmp_path.iterdir()) == []


def test_note_rel_path_iso():
    moment = datetime(2026, 12, 15, 7, 45)
    day_date = date(2026, 12, 15)

    def entry(kind, time, date, author):
        return human_task.Entry(
            type=kind, time=time, date=date, author=author, text="x", adopt=False, checksum="a"
        )

    change = entry(human_task.CHANGE, moment, day_date, "Meier")
    day = entry(human_task.DAY_NOTE, None, day_date, None)
    plain = entry(human_task.NOTE, None, None, None)
    assert human_task._rel_path(change) == "_Notes.md (change 2026-12-15 07:45, Meier)"
    assert human_task._rel_path(day) == "_Notes.md (day note 2026-12-15)"
    assert human_task._rel_path(plain) == "_Notes.md (note without date)"
