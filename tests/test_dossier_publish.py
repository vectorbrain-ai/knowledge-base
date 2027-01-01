"""Tests of `tasks.dossier_publish`: the page always built whole from the parts, under the
dossier lock and together with the change of the parts."""

import dataclasses
import logging
import threading
from datetime import datetime
from pathlib import Path

import pytest

from tests.environment import access
from tests.environment import locations as test_locations
from vbkb import domain
from vbkb.config import settings
from vbkb.rules import findings
from vbkb.storage import ai_cache, dossier_key, dossier_parts, dossier_sheets, ledger, manifest
from vbkb.tasks import dossier_publish as dp

DOSSIER_ID = "0123456789ab"
TIME = datetime(2030, 3, 4, 10, 20, 30)
CHECK_A = "a" * 64
CHECK_B = "b" * 64


def _round(tmp_path, config=None):
    location = test_locations.fresh_locations(tmp_path / "locations", config=config, example=False)
    return settings.for_round(settings.start(location.config))


# Parts of a filled dossier: one AI part of the default page; the German page has its own.
PARTS = {"about_what": {"summary": "Halle Nord"}}
GERMAN_PARTS = {"key_figures": {"label": "Halle Nord"}}


def _dossier(round_, *, filled=True, parts=PARTS) -> Path:
    dossier = dossier_sheets.dossier_create(round_.start.memory / "Projekt", "4711_Halle")
    state = dossier_parts.new_state(
        round_, kind="Projekt", num="4711", name="Halle", folder_path=Path("P:/Projekte/4711_Halle")
    )
    dossier_parts.state_create(dossier, state)
    dossier_key.write(
        dossier,
        dossier_key.Key(
            dossier_id=DOSSIER_ID,
            number="4711",
            type="Projekt",
            path=Path("P:/Projekte/4711_Halle"),
            folder_name="4711_Halle",
            folder_identifier=None,
        ),
    )
    if filled:
        dossier_parts.change(
            dossier,
            lambda _: dossier_parts.Change(state={"base": []}, parts=parts),
        )
    return dossier


def _page(dossier: Path) -> str:
    return (dossier / dossier_sheets.PAGE).read_text(encoding="utf-8")


def _refs(dossier: Path) -> list[str]:
    return [z[4:-2] for z in _page(dossier).splitlines() if z.startswith("- [[")]


def _files(dossier: Path) -> dict[str, bytes]:
    return {
        p.relative_to(dossier).as_posix(): p.read_bytes()
        for p in sorted(dossier.rglob("*"))
        if p.is_file() and p.name != ".lock"
    }


def _maintain(dossier, round_, **values) -> None:
    dp.maintain(dossier, dossier_id=DOSSIER_ID, values=dp.values(round_, **values))


# --- Page from the parts ---------------------------------------------------------------------


def test_page_arises_from_the_parts(tmp_path):
    round_ = _round(tmp_path, {"dossier": {"page": test_locations.GERMAN_PAGE}})
    dossier = _dossier(round_, parts=GERMAN_PARTS)
    _maintain(dossier, round_)
    page = _page(dossier)
    assert page.startswith('---\ntype: Projekt\nnum: "4711"\nname: "Halle"\n')
    assert "## A. Eckdaten\n\n- **Bezeichnung:** Halle Nord" in page


def test_skeleton_shows_only_the_marker(tmp_path):
    round_ = _round(tmp_path)
    dossier = _dossier(round_, filled=False)
    _maintain(dossier, round_)
    assert (
        _page(dossier)
        .rstrip("\n")
        .endswith("%% Noch nicht aufbereitet — die KI hat diese Akte noch nicht gefüllt. %%")
    )


def test_page_only_on_change_and_references_only_to_existing_ones(tmp_path):
    """References only existing sheets; the second call writes nothing."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    (dossier / "_Notes.md").write_text("# Notizen\n", encoding="utf-8")
    dossier_sheets.write(dossier, dossier_sheets.DOCUMENT_INDEX, "# Dokumentindex\n")

    _maintain(dossier, round_)
    assert _refs(dossier) == ["_Notes", "_Document_Index"]
    page = dossier / dossier_sheets.PAGE
    beforehand = (page.read_bytes(), page.stat().st_mtime_ns)

    _maintain(dossier, round_)
    assert (page.read_bytes(), page.stat().st_mtime_ns) == beforehand
    assert not [p for p in dossier.rglob("*.tmp")]


def test_references_document_index_sidecar_and_predecessor_in_this_order(tmp_path):
    """Document index, list of logs and images, then `references` from the state."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    dossier_sheets.write(dossier, dossier_sheets.DOCUMENT_INDEX, "# Dokumentindex\n")
    dossier_sheets.write(dossier, "_Logs_and_Images.md", "# Liste\n")
    dp.change(
        dossier,
        lambda _: dossier_parts.Change(state={"refs": ["[[29_7190 Musterdorf]]"]}),
        dossier_id=DOSSIER_ID,
        values=dp.values(round_, lists=("_Logs_and_Images.md",)),
    )
    assert _refs(dossier) == ["_Document_Index", "_Logs_and_Images", "29_7190 Musterdorf"]


def test_parties_page_gets_its_reference_only_once_it_exists(tmp_path):
    """Without `_Parties.md` no reference, with it one; if unchanged, the
    page stays as it is."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _maintain(dossier, round_)
    assert "_Parties" not in _refs(dossier)

    dossier_sheets.write(dossier, dossier_sheets.PARTIES, "# Beteiligte — 4711 Halle\n")
    _maintain(dossier, round_)
    assert _refs(dossier) == ["_Parties"]
    beforehand = _files(dossier)
    _maintain(dossier, round_)
    assert _files(dossier) == beforehand


def test_page_changed_by_hand_is_rebuilt_whole(tmp_path):
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _maintain(dossier, round_)
    correct = _page(dossier)
    (dossier / dossier_sheets.PAGE).write_text(correct + "\nvon Hand dazu\n", encoding="utf-8")
    _maintain(dossier, round_)
    assert _page(dossier) == correct


def test_further_content_of_the_people_is_on_the_page(tmp_path):
    round_ = _round(tmp_path, {"dossier": {"page": test_locations.GERMAN_PAGE}})
    dossier = _dossier(round_, parts=GERMAN_PARTS)
    (dossier / "_Parts" / "further.md").write_text("Schlüssel beim Hausmeister.\n", "utf-8")
    _maintain(dossier, round_)
    assert "## Weiteres\n\nSchlüssel beim Hausmeister." in _page(dossier)


def test_excluded_exactly_once_incorporated_until_stays(tmp_path):
    """The day is in the state and exactly once in the header of the page."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    dossier_parts.change(
        dossier, lambda _: dossier_parts.Change(state={"incorporated_until": "2030-03-01"})
    )

    parts = dp.change(
        dossier,
        lambda _: dossier_parts.Change(state={"excluded": "2030-03-04"}),
        dossier_id=DOSSIER_ID,
        values=dp.values(round_),
    )

    assert parts.state["excluded"] == "2030-03-04"
    assert parts.state["incorporated_until"] == "2030-03-01"
    assert _page(dossier).count("excluded: 2030-03-04\n") == 1
    assert "incorporated_until: 2030-03-01\n" in _page(dossier)


# --- Contradictions ---------------------------------------------------------------------------


def _finding(id_, first, second, **more) -> findings.Finding:
    def place(rel_path, value):
        return findings.Place(checksum="", rel_path=rel_path, date="2030-03-01", value=value)

    return findings.Finding(
        id=id_,
        kind=findings.CONTRADICTION,
        subject="Summe",
        places=(place("Auftrag.pdf", first), place("Bestätigung.pdf", second)),
        what="Die Summen weichen ab.",
        found_by="key_facts",
        found_on="2030-03-02",
        **more,
    )


FILTER = "Schreibweisen zählen nicht."
HIDE = findings.Judgement(
    show=False, reason="Schreibweise", checksum=findings.filter_checksum(FILTER)
)
FOUND = (_finding("a00000", "100 €", "200 €"), _finding("b00000", "300 €", "400 €", filter=HIDE))


def _found(round_) -> Path:
    dossier = _dossier(round_)
    part = {dossier_parts.FINDINGS: findings.dump(FOUND)}
    dp.change(
        dossier,
        lambda _: dossier_parts.Change(parts=part),
        dossier_id=DOSSIER_ID,
        values=dp.values(round_),
    )
    return dossier


def _notes(dossier: Path, *lines: str) -> None:
    text = "\n".join(f"- 2030-03-0{day} 10:00 Anna: {line}" for day, line in enumerate(lines, 1))
    head = dp.notes_blocks().open
    (dossier / "_Notes.md").write_text(f"# Notizen\n\n## {head}\n{text}\n", encoding="utf-8")


def test_settled_in_the_notes_disappears_and_reopened_comes_back(tmp_path):
    """Notes and list are read when the page is built; no caller has to ask for them."""
    round_ = _round(tmp_path, {"dossier": {"findings_filter": FILTER}})
    dossier = _found(round_)
    page = _page(dossier)
    assert "Offene Widersprüche (1)" in page and "100 € (Auftrag.pdf, 01.03.2030)" in page
    assert "300 €" not in page and "1 weiterer Befund" in page

    _notes(dossier, "[a00000] 200 € gilt")
    _maintain(dossier, round_)
    assert "Offene Widersprüche" not in _page(dossier) and "2 weitere Befunde" in _page(dossier)

    _notes(dossier, "[a00000] 200 € gilt", "[b00000?] doch wichtig")
    _maintain(dossier, round_)
    page = _page(dossier)
    assert "Offene Widersprüche (1)" in page and "300 €" in page and "100 €" not in page


@pytest.mark.parametrize("text", [" \n", "Nur Termine zählen."])
def test_without_a_judgement_by_the_text_of_today_all_are_shown(tmp_path, text):
    page = _page(_found(_round(tmp_path, {"dossier": {"findings_filter": text}})))
    assert "Offene Widersprüche (2)" in page and "300 €" in page and "weiter" not in page


def test_page_without_the_list_has_no_box(tmp_path):
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _maintain(dossier, round_)
    assert "Widerspr" not in _page(dossier) and "Befund" not in _page(dossier)
    assert not (dossier / "_Parts" / "findings.json").exists()


# --- all or nothing --------------------------------------------------------------------------


def test_if_the_page_fails_old_parts_and_old_state_remain(tmp_path):
    """If composing the page fails, all files are byte-identical to before."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    dossier_parts.change(
        dossier, lambda _: dossier_parts.Change(state={"facts_fingerprint": CHECK_A})
    )
    _maintain(dossier, round_)
    beforehand = _files(dossier)

    with access.locked(dossier / dossier_sheets.PAGE), pytest.raises(OSError):
        dp.change(
            dossier,
            lambda _: dossier_parts.Change(
                state={"facts_fingerprint": CHECK_B},
                parts={"about_what": {"summary": "Halle Süd"}},
            ),
            dossier_id=DOSSIER_ID,
            values=dp.values(round_),
        )

    assert _files(dossier) == beforehand
    assert dossier_parts.state_read(dossier)["facts_fingerprint"] == CHECK_A


def test_if_a_part_fails_old_parts_and_old_page_remain(tmp_path):
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _maintain(dossier, round_)
    beforehand = _files(dossier)

    with access.locked(dossier / "_Parts" / "about_what.json"), pytest.raises(OSError):
        dp.change(
            dossier,
            lambda _: dossier_parts.Change(
                state={"facts_fingerprint": CHECK_B},
                parts={"about_what": {"summary": "Halle Süd"}},
            ),
            dossier_id=DOSSIER_ID,
            values=dp.values(round_),
        )

    assert _files(dossier) == beforehand


def test_ingest_and_publish_at_the_same_time_lose_nothing(tmp_path):
    """The session computes under the lock against the state that the ingest has just
    written; both changes are in, the inventory is the new one."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    values = dp.values(round_)
    in_lock = threading.Event()
    further = threading.Event()
    error: list[BaseException] = []

    def session_calculates(parts):
        in_lock.set()
        further.wait(10)
        return dossier_parts.Change(state={"base": [CHECK_A], "incorporated_until": "2030-03-04"})

    def ingest_calculates(parts):
        return dossier_parts.Change(
            state={"count_documents": 7, "still_not_incorporated": "2030-03-05"},
            texts={dossier_parts.INVENTORY: "- Nachträge — 2 Dateien\n"},
        )

    def running(calculate):
        try:
            dp.change(dossier, calculate, dossier_id=DOSSIER_ID, values=values)
        except BaseException as e:  # carry the thread's error into the test
            error.append(e)

    first = threading.Thread(target=running, args=(session_calculates,))
    first.start()
    assert in_lock.wait(10)
    second = threading.Thread(target=running, args=(ingest_calculates,))
    second.start()
    further.set()
    first.join(20)
    second.join(20)

    assert not error
    state = dossier_parts.state_read(dossier)
    assert state["base"] == [CHECK_A] and state["incorporated_until"] == "2030-03-04"
    assert state["count_documents"] == 7 and state["still_not_incorporated"] == "2030-03-05"
    page = _page(dossier)
    assert "- Nachträge — 2 Dateien" in page
    assert "count_documents: 7\n" in page and "incorporated_until: 2030-03-04\n" in page


# --- Page form and key -----------------------------------------------------------------------


def test_faulty_page_form_builds_no_page(tmp_path, caplog):
    """The old page stays; the parts are written anyway."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _maintain(dossier, round_)
    old_ones_page = (dossier / dossier_sheets.PAGE).read_bytes()
    broken = _round(
        tmp_path / "broken",
        {"dossier": {"page": [{"title": "Nur Text", "source": "fixed", "text": "Hallo"}]}},
    )
    assert not dp.values(broken).shape.valid

    with caplog.at_level(logging.WARNING, logger="vbkb"):
        parts = dp.change(
            dossier,
            lambda _: dossier_parts.Change(state={"count_documents": 3}),
            dossier_id=DOSSIER_ID,
            values=dp.values(broken),
        )

    assert parts.state["count_documents"] == 3
    assert (dossier / dossier_sheets.PAGE).read_bytes() == old_ones_page
    (line,) = [r.getMessage() for r in caplog.records if r.name == "vbkb.tasks.dossier_publish"]
    assert line.startswith("Page shape invalid — page of 4711_Halle not rebuilt: ")


def test_dossier_of_another_dossier_id_is_not_written(tmp_path):
    """Before every write: if the dossier carries another dossier ID, it belongs to another
    folder."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    beforehand = _files(dossier)
    with pytest.raises(domain.UnitError, match="belongs to another folder"):
        dp.change(
            dossier,
            lambda _: dossier_parts.Change(state={"count_documents": 3}),
            dossier_id="ba9876543210",
            values=dp.values(round_),
        )
    assert _files(dossier) == beforehand


def test_dossier_without_key_is_written(tmp_path):
    """A dossier without a key belongs to the folder that claims it."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    dossier_key.file(dossier).unlink()
    _maintain(dossier, round_)
    assert (dossier / dossier_sheets.PAGE).exists()
    assert "Abgelegt unter" not in _page(dossier)


def _filed(dossier: Path) -> None:
    key = dossier_key.read(dossier)
    dossier_key.write(dossier, dataclasses.replace(key, folder_name="2024/Meyer, Anna/4711_Halle"))


def test_page_names_the_folder_above_from_the_key(tmp_path):
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _maintain(dossier, round_)
    assert "Abgelegt unter" not in _page(dossier)
    _filed(dossier)
    _maintain(dossier, round_)
    assert "> Abgelegt unter: 2024 › Meyer, Anna\n" in _page(dossier)


def test_page_without_the_folder_above_if_the_key_breaks(tmp_path):
    """A key already broken beforehand stops the change; here it breaks in between."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _filed(dossier)
    _maintain(dossier, round_)

    def breaks(_):
        dossier_key.file(dossier).write_bytes(b"{")
        return dossier_parts.Change(state={"count_documents": 3})

    dp.change(dossier, breaks, dossier_id=DOSSIER_ID, values=dp.values(round_))
    assert "count_documents: 3" in _page(dossier)
    assert "Abgelegt unter" not in _page(dossier)


def test_without_state_no_page(tmp_path):
    """A dossier exists only with a state; without it nothing is built."""
    round_ = _round(tmp_path)
    dossier = dossier_sheets.dossier_create(round_.start.memory / "Projekt", "4711_Halle")
    _maintain(dossier, round_)
    assert not (dossier / dossier_sheets.PAGE).exists()


# --- Web page `_Project.html` ----------------------------------------------------------------


def _manifest_write(round_, *names: str) -> None:
    header = manifest.Header(
        dossier_id=DOSSIER_ID,
        dossier="4711_Halle",
        type="Projekt",
        number="4711",
        folder_name="4711_Halle",
        folder_path=Path("P:/Projekte/4711_Halle"),
        folder_time=TIME,
        was_read=TIME,
        rating={
            "core_document_terms": [],
            "archives": False,
            "read": {},
            "page_shape": "a" * 64,
            "checksum": "b" * 64,
        },
    )
    files_ = tuple(
        domain.ManifestEntry(
            rel_path=name,
            name=name.rsplit("/", 1)[-1],
            extension=name.rpartition(".")[2],
            date=TIME,
            size=10,
            checksum=f"{i:064x}",
            kind="txt",
        )
        for i, name in enumerate(names, 1)
    )
    manifest.write(round_.start.work_dir, manifest.Manifest(header=header, files=files_))


def _web_page(dossier: Path) -> str:
    return (dossier / dossier_sheets.WEB_PAGE).read_text(encoding="utf-8")


def _html(dossier: Path, round_) -> bool:
    return dp.web_page(dossier, dossier_id=DOSSIER_ID, values=dp.values(round_))


def test_next_to_the_page_the_web_page_arises_and_the_page_stays(tmp_path):
    """`_Project.html` next to `_Project.md`; name, file links, back reference to the start
    page."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _manifest_write(round_, "Angebot.txt", "Plaene/Grundriss EG.txt")
    _maintain(dossier, round_)
    _html(dossier, round_)

    page = (dossier / dossier_sheets.PAGE).read_bytes()
    html = _web_page(dossier)
    assert "4711 — Halle" in html
    assert "Angebot.txt" in html
    assert "Plaene/Grundriss EG.txt" in html
    assert "file:///" in html
    assert "Halle Nord" in html  # the project overview is the page as HTML
    assert 'href="../../Web/index.html"' in html
    assert (dossier / dossier_sheets.PAGE).read_bytes() == page


def test_web_page_only_on_change(tmp_path):
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _manifest_write(round_, "Angebot.txt")
    _html(dossier, round_)
    html = dossier / dossier_sheets.WEB_PAGE
    beforehand = (html.read_bytes(), html.stat().st_mtime_ns)
    _html(dossier, round_)
    assert (html.read_bytes(), html.stat().st_mtime_ns) == beforehand
    assert dp.web_page(dossier, dossier_id=DOSSIER_ID, values=dp.values(round_)) is False


def test_without_manifest_no_web_page(tmp_path):
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _html(dossier, round_)
    assert not (dossier / dossier_sheets.WEB_PAGE).exists()
    assert dp.web_page(dossier, dossier_id=DOSSIER_ID, values=dp.values(round_)) is False


def test_web_page_reads_the_parties_next_to_the_page_as_a_tab(tmp_path):
    """`_Parties.md` next to the page is read on writing and becomes a tab."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _manifest_write(round_, "Angebot.txt")
    _html(dossier, round_)
    assert 'id="view-parties"' not in _web_page(dossier)

    dossier_sheets.write(dossier, dossier_sheets.PARTIES, "# Beteiligte\n\n- Frau Muster\n")
    assert dp.web_page(dossier, dossier_id=DOSSIER_ID, values=dp.values(round_)) is True
    html = _web_page(dossier)
    assert 'id="view-parties"' in html
    assert "Frau Muster" in html


def test_header_row_shows_the_list_columns_in_the_order_of_the_head(tmp_path):
    """The fields from `dossier.list_columns` appear with their value in the web
    page's header row between type and "eingearbeitet bis", in the order of the page's head."""
    columns = [
        {"field": "location", "title": "Ort", "filter": False},
        {"field": "project_status", "title": "Status", "filter": True},
    ]
    round_ = _round(tmp_path, {"dossier": {"list_columns": columns}})
    assert dp.values(round_).header_fields == ("location", "project_status")
    dossier = _dossier(round_)
    _manifest_write(round_, "Angebot.txt")
    dossier_sheets.write(
        dossier,
        dossier_sheets.PAGE,
        '---\ntype: Projekt\nproject_status: "Offen"\nlocation: "Musterstadt"\n'
        "incorporated_until: 2030-03-04\n---\n\n# 4711 — Halle\n",
    )
    _html(dossier, round_)
    assert (
        '<p class="meta">Projekt · Offen · Musterstadt · eingearbeitet bis 04.03.2030 · <a'
        in _web_page(dossier)
    )


def _line_change(round_, *, without_result=(), **line) -> None:
    case = manifest.read(round_.start.work_dir, DOSSIER_ID)
    files_ = tuple(dataclasses.replace(file, **line) for file in case.files)
    case = dataclasses.replace(case, files=files_, without_result=without_result)
    manifest.write(round_.start.work_dir, case)


def test_photo_is_not_missing_in_the_keyword_index(tmp_path):
    """A photo was read but has no text, so it never gets keywords."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _maintain(dossier, round_)
    _manifest_write(round_, "Foto.jpg")
    _line_change(round_, text_source="ocr", with_text=False)
    _html(dossier, round_)
    html = _web_page(dossier)
    assert "Foto.jpg" in html
    assert "Stichwortverzeichnis" not in html


def test_file_with_a_locked_sheet_has_text_all_the_same(tmp_path):
    """Only `with_text` of the line decides, not whether its full-text sheet is pending."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _maintain(dossier, round_)
    _manifest_write(round_, "Angebot.txt")
    pending = manifest.WithoutResult(rel_path="Angebot.txt", reason="sheet", was_read=True)
    _line_change(round_, without_result=(pending,), text_source="plain_text", with_text=True)
    _html(dossier, round_)
    assert "Stichwortverzeichnis" in _web_page(dossier)


def test_without_keywords_only_the_note_no_error(tmp_path):
    """If it is missing, the page stands anyway."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _manifest_write(round_, "Angebot.txt")
    _html(dossier, round_)
    assert "Angebot.txt" in _web_page(dossier)


def test_web_page_shows_the_keywords_from_the_ai_store(tmp_path):
    """The keywords from the AI store are under their file and in the search; a content
    without keywords counts as done; keywords of other contents are not there."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _manifest_write(round_, "Angebot.txt", "Plan.txt")
    book = ledger.open_ledger(round_.start.log_folder)
    try:
        ai_cache.keywords_save(
            book, checksum=f"{1:064x}", keywords=["Dichtung", "Termin"], model="test"
        )
        ai_cache.keywords_save(book, checksum=f"{2:064x}", keywords=[], model="test")
        ai_cache.keywords_save(book, checksum="c" * 64, keywords=["Fremdwort"], model="test")
    finally:
        ledger.close(book)

    assert _html(dossier, round_) is True

    html = _web_page(dossier)
    assert '<div class="kw">Dichtung · Termin</div>' in html
    assert 'data-search="angebot.txt dichtung termin"' in html
    assert html.count('class="kw"') == 1
    assert "Fremdwort" not in html


def test_web_page_fetches_only_its_own_keywords(tmp_path, monkeypatch):
    """The store of the whole company is large; the page is written after every case read."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _manifest_write(round_, "Angebot.txt")
    book = ledger.open_ledger(round_.start.log_folder)
    try:
        for total in (f"{1:064x}", "c" * 64, "d" * 64):
            ai_cache.keywords_save(book, checksum=total, keywords=["Termin"], model="test")
    finally:
        ledger.close(book)
    fetched = []
    original = ledger.keyword_lines

    def keyword_lines(*arguments):
        lines = original(*arguments)
        fetched.extend(line.checksum for line in lines)
        return lines

    monkeypatch.setattr(ledger, "keyword_lines", keyword_lines)
    assert _html(dossier, round_) is True
    assert fetched == [f"{1:064x}"]


def test_new_keywords_rewrite_the_web_page(tmp_path):
    """If keywords are added, the web page changes at the next write."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _manifest_write(round_, "Angebot.txt")
    _html(dossier, round_)
    assert 'class="kw"' not in _web_page(dossier)

    book = ledger.open_ledger(round_.start.log_folder)
    try:
        ai_cache.keywords_save(book, checksum=f"{1:064x}", keywords=["Abnahme"], model="test")
    finally:
        ledger.close(book)

    assert _html(dossier, round_) is True
    assert '<div class="kw">Abnahme</div>' in _web_page(dossier)


def test_change_does_not_write_a_web_page_from_an_old_manifest(tmp_path):
    """The manifest comes last in the run: a web page in the course of the change would be at the
    old state."""
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    _manifest_write(round_, "Angebot.txt")
    dp.change(
        dossier,
        lambda _: dossier_parts.Change(state={"count_documents": 5}),
        dossier_id=DOSSIER_ID,
        values=dp.values(round_),
    )
    assert "count_documents: 5" in _page(dossier)
    assert not (dossier / dossier_sheets.WEB_PAGE).exists()


def test_excluded_dossier_has_no_web_page(tmp_path):
    round_ = _round(tmp_path)
    dossier = _dossier(round_)
    dossier_parts.change(dossier, lambda _: dossier_parts.Change(state={"excluded": "2030-03-01"}))
    _manifest_write(round_, "Angebot.txt")
    assert _html(dossier, round_) is False
    assert not (dossier / dossier_sheets.WEB_PAGE).exists()


def test_web_page_of_the_unit_has_only_the_documents_tab(tmp_path):
    round_ = _round(tmp_path)
    unit = dossier_sheets.free_folder_create(round_.start.memory / "Allgemein", "Kunde/Geräte")
    _manifest_write(round_, "Anleitung.txt")
    assert dp.web_page(
        unit,
        dossier_id=DOSSIER_ID,
        values=dp.values(round_),
        back_refs=[("Allgemein", "Allgemein.html")],
    )
    html = _web_page(unit)
    assert 'id="view-docs"' in html
    assert 'id="view-hub"' not in html
    assert 'href="../../../Web/Allgemein.html"' in html
    assert 'href="../../../Web/index.html"' in html
