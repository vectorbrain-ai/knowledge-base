"""Playback of the AI recording: mapping per job (type and dossier), mapping onto the fields
of the new job, output like `claude`, mode "limit". The new jobs come from
`render.ai_jobs`, so that the playback understands their shape."""

import dataclasses
import json
import shutil
import subprocess
import types
from pathlib import Path

from tests.environment import playback
from vbkb.addons.ai_claude import output
from vbkb.config import page_shape
from vbkb.render import ai_jobs
from vbkb.rules import answer_lines
from vbkb.tasks import document_ai

S1 = "a" * 64
S2 = "b" * 64
S3 = "c" * 64
WINDOW = (
    '{"type":"rate_limit_event","rate_limit_info":{"status":"allowed","resetsAt":1797534000,'
    '"rateLimitType":"seven_day","unifiedWindows":{"seven_day":{"utilization":0.02,'
    '"resetsAt":1797534000,"status":"allowed"}}}}'
)
LOOK_UP = document_ai.Values(location="site")


def _field(name, kind, value_list="", under=()):
    return page_shape.Field(
        name=name,
        type=kind,
        value_list=value_list,
        instruction="",
        caption=name,
        header=False,
        subfields=tuple(under),
    )


def _snippet(part, *fields):
    return page_shape.Snippet(
        part=part,
        instruction=f"Anweisung {part}.",
        update=False,
        fields=fields,
        section=f"Abschnitt {part}",
    )


SHAPE = page_shape.PageShape(
    sections=(
        page_shape.Section(
            title="A",
            source="facts",
            script="",
            text="",
            links=False,
            snippet=(
                _snippet(
                    "key_figures",
                    _field("vorhaben", "text"),
                    _field(
                        "appointments",
                        "entries",
                        under=[
                            _field("what", "text"),
                            _field("date", "date"),
                            _field("period", "period"),
                        ],
                    ),
                ),
                _snippet("type", _field("types", "values", "types")),
            ),
        ),
        page_shape.Section(
            title="B",
            source="ai",
            script="",
            text="",
            links=False,
            snippet=(
                _snippet("about_what", _field("short_edition", "text"), _field("misc", "texts")),
            ),
        ),
    ),
    header_fields=(_field("status", "value", "status"),),
    value_lists={"types": ("Rohbau", "Ausbau"), "status": ("Offen", "Aktuell")},
    error=(),
)


def _call(root: Path, name: str, job: str, answer, files=None) -> None:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "auftrag.txt").write_text(job, "utf-8")
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    result = json.dumps(
        {"type": "result", "is_error": False, "result": text, "total_cost_usd": 0.01},
        ensure_ascii=False,
    )
    (folder / "stdout.txt").write_text(f"{WINDOW}\n{result}\n", "utf-8")
    (folder / "aufruf.json").write_text(
        json.dumps({"argumente": ["-p"], "rueckgabe": 0, "stderr": "", "geloescht": []}), "utf-8"
    )
    for rel_path, content in (files or {}).items():
        file = folder / "dateien" / rel_path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(content, ensure_ascii=False), "utf-8")


def _recorded(root: Path) -> Path:
    old_documents = (
        "Unten stehen Einträge aus der Akte.\n\nDOKUMENTE\n\n"
        f"### {S1}\nGewünscht: nur Angaben\nPfad: a.pdf\nDatum im Dateinamen: [K1]05.03.2025\n"
        "Text mit [K2]2024-12-01.\n\n"
        f"### {S2}\nGewünscht: nur Angaben\nPfad: b.pdf\nText [K1]07.07.2023\n"
    )
    _call(
        root,
        "20260101-000001",
        old_documents,
        {
            S1: {
                "angaben": {
                    "dokumentdatum": "K1",
                    "termine": [{"art": "Auftrag", "von": "K2", "bis": None}],
                    "betraege": [{"art": "Angebotssumme", "wert": "1 EUR"}],
                }
            },
            S2: {"angaben": {"dokumentdatum": "K1", "leistung": "alt"}},
        },
    )
    # later wins over earlier
    _call(
        root,
        "20260101-000002",
        f"Unten stehen Einträge aus der Akte.\n\n### {S2}\nPfad: b.pdf\nText [K1]08.08.2023\n",
        {S2: {"angaben": {"dokumentdatum": "K1"}}},
    )
    _call(
        root,
        "20260101-000003",
        "Du liest Beträge nach. Unten stehen Dokumente.",
        {S1: [{"art": "Auftragssumme", "wert": "2 EUR", "netto": True}]},
    )
    _call(
        root,
        "20260101-000004",
        "Du schreibst die Grundangaben der Akte (Nummer 1, Ordner „1 Beispiel“). …",
        {
            "key_figures": {
                "vorhaben": "Halle",
                "foreign": "x",
                "appointments": [
                    {"what": "", "date": None},
                    {"what": "Beginn", "date": "2025-01-02"},
                    {"what": "Bau", "period": {"from": "2025-02", "until": "?"}},
                    {"what": "without", "date": "soon"},
                ],
            },
            "type": {"types": ["Rohbau", "Abbruch"]},
            "unsicher": ["Punkt eins", 3],
        },
    )
    _call(
        root,
        "20260101-000005",
        "Wende Stufe 2 des Skills auf den Vorgang mit Nummernkern 1 an.",
        "finished",
        files={
            "sitzung/0123456789ab/_Teile/about_what.json": {
                "short_edition": "Eine Halle.",
                "misc": [],
                "foreign": 1,
            },
            "sitzung/0123456789ab/_Teile/kopf.json": {"status": "Offen"},
            "sitzung/0123456789ab/_Teile/status.json": {"state": ["x"]},
        },
    )
    _call(
        root,
        "20260101-000006",
        "Du stellst die Beteiligten des Vorgangs mit Nummernkern 1 zusammen.",
        {
            "neu": [
                {"rollen": ["Auftraggeber", "Bäcker"], "company": "A GmbH", "tel": "1"},
                {"rollen": ["Bäcker"], "tel": "2"},
            ],
            "widersprueche": ["Zwei Namen für A."],
        },
    )
    return root


def _document(total: str, rel_path: str = "", text: str = "Text") -> ai_jobs.Document:
    return ai_jobs.Document(
        checksum=total, rel_path=rel_path or f"{total[0]}.pdf", kind="pdf", date="", text=text
    )


def _key_facts_read(text: str, shape: page_shape.PageShape) -> dict[str, dict]:
    """The key facts per block, as the program reads them; every line must be readable."""
    answer = answer_lines.read_blocks(text, ai_jobs.key_facts_heads(shape))
    assert answer.end and not answer.missing and not answer.unreadable
    return {block.name: block.data for block in answer.blocks}


def _parts_read(text: str, shape: page_shape.PageShape, *parts: str, header: bool = True) -> dict:
    """The parts of a dossier session as the program reads them: all there, every line readable."""
    answer = answer_lines.read_blocks(text, ai_jobs.dossier_heads(shape, parts, header=header))
    assert answer.end and not answer.missing and not answer.unreadable
    return {block.name: block.data for block in answer.blocks}


def _parties_read(text: str, fields, value_lists) -> tuple[list[dict], list[str]]:
    """Parties and contradictions, as the program reads them; every line must be readable."""
    answer = answer_lines.read_blocks(text, ai_jobs.parties_heads(fields, value_lists))
    assert answer.end and not answer.unreadable
    points = [p for data in answer.of(ai_jobs.CONTRADICTIONS) for p in data["point"]]
    return list(answer.of(ai_jobs.PARTY)), points


def _was_read(text: str, job: ai_jobs.BundleJob) -> dict[int, dict]:
    """The answer to a documents job as the program reads it; every line must be readable."""
    answer = answer_lines.read(text, job.fields, count=len(job.checksums))
    assert answer.end and not answer.unreadable
    return dict(answer.entries)


def _dossier() -> ai_jobs.Dossier:
    return ai_jobs.Dossier(
        number="1",
        shape=SHAPE,
        index_file="_Document_Index.md",
        core_document_file="core_documents.md",
        core_text_folder="core_texts",
    )


def _answer(tmp_path, job: str) -> dict:
    recorded = _recorded(tmp_path / "recorded")
    index = playback.index_build(recorded)
    return playback.answers(job, index, recorded)


def test_documents_per_entry_with_date_instead_of_marker(tmp_path):
    job = ai_jobs.document_job(
        [_document(S1), _document(S2), _document(S3)],
        keywords=ai_jobs.KeywordValue(),
        facts=ai_jobs.FactsValue(location="site"),
    )
    result = _answer(tmp_path, job.text)
    answer = _was_read(result["text"], job)
    assert result["type"] == "documents"
    assert answer[1] == {
        "keywords": [],
        "document_date": "2025-03-05",
        "appointments": [
            {"type": "Auftrag", "from": "2024-12-01", "until": "", "change": "", "what": ""}
        ],
        "amounts": [{"type": "Angebotssumme", "value": "1 EUR", "net": ""}],
    }
    assert answer[2] == {"keywords": [], "document_date": "2023-08-08"}
    assert 3 not in answer and result["missing"] == ["c.pdf"]
    assert result["sources"] == ["20260101-000001", "20260101-000002"]


def test_same_path_in_two_cases_is_told_apart_by_the_text(tmp_path):
    for number, (total, word) in enumerate(((S1, "Halle"), (S2, "Brunnen")), start=1):
        _call(
            tmp_path / "recorded",
            f"20260101-00000{number}",
            f"Unten stehen Einträge aus der Akte.\n\n### {total}\nPfad: x.pdf\n\n{word} alt\n",
            {total: {"angaben": {"leistung": word}}},
        )
    index = playback.index_build(tmp_path / "recorded")
    facts = ai_jobs.FactsValue(location="site")
    for total, word in ((S1, "Halle"), (S2, "Brunnen")):
        job = ai_jobs.document_job([_document(total, "x.pdf", f"{word} alt")], facts=facts)
        result = playback.answers(job.text, index, tmp_path / "recorded")
        assert _was_read(result["text"], job) == {1: {"performance": word}}


def test_amounts_are_looked_up_from_the_recording_follow_up(tmp_path):
    job = document_ai.look_up_job([_document(S1), _document(S2)], LOOK_UP)
    result = _answer(tmp_path, job.text)
    assert result["type"] == "amounts"
    assert _was_read(result["text"], job) == {
        1: {"amounts": [{"type": "Auftragssumme", "value": "2 EUR", "net": "yes"}]}
    }
    assert result["missing"] == ["b.pdf"] and result["sources"] == ["20260101-000003"]


def test_only_keywords_gives_empty_lists(tmp_path):
    job = ai_jobs.document_job([_document(S3)], keywords=ai_jobs.KeywordValue())
    assert _was_read(_answer(tmp_path, job.text)["text"], job) == {1: {"keywords": []}}


def test_basic_facts_by_folder_name_only_fields_of_the_job(tmp_path):
    job = ai_jobs.key_facts(
        folder_name="1 Beispiel", shape=SHAPE, items=types.SimpleNamespace(text="- Angabe")
    )
    result = _answer(tmp_path, job)
    assert result["key"] == "1 Beispiel"
    assert _key_facts_read(result["text"], SHAPE) == {
        "key_figures": {
            "vorhaben": "Halle",
            "appointments": [
                {"what": "Beginn", "date": "2025-01-02"},
                {"what": "Bau", "period": {"from": "2025-02"}},
                {"what": "without"},
            ],
        },
        "type": {"types": ["Rohbau"]},
        "uncertain": {"point": ["Punkt eins"]},
    }
    assert "key_figures.foreign" in result["dropped"]


def test_every_field_type_of_the_key_facts_in_lines():
    """What the playback writes as lines, the reader of the program reads back unchanged."""
    under = [_field("num", "case"), _field("role", "values", "types"), _field("notes", "texts")]
    fields = (
        _field("free", "text"),
        _field("items", "texts"),
        _field("time", "period"),
        _field("level", "value", "status"),
        _field("kinds", "values", "types"),
        _field("lines", "entries", under=under),
    )
    section = dataclasses.replace(SHAPE.sections[0], snippet=(_snippet("p", *fields),))
    shape = dataclasses.replace(SHAPE, sections=(section,))
    job = ai_jobs.key_facts(folder_name="1", shape=shape, items=types.SimpleNamespace(text=""))
    content = {
        "free": "a\nb | c",
        "items": ["a; b", "c"],
        "time": {"until": "2026"},
        "level": "Offen",
        "kinds": ["Rohbau", "Ausbau"],
        "lines": [{"num": "7", "role": ["Ausbau", "Rohbau"], "notes": ["x", "y"]}, {"num": "8"}],
    }
    text = playback.in_blocks({"p": content}, playback.sections(job), [])
    assert _key_facts_read(text, shape) == {"p": content, "uncertain": {}}


def test_unknown_folder_gets_no_answer(tmp_path):
    job = ai_jobs.key_facts(
        folder_name="9 Anderes", shape=SHAPE, items=types.SimpleNamespace(text="")
    )
    assert _answer(tmp_path, job)["text"] is None


def test_initial_fill_answers_with_the_parts_of_the_job(tmp_path):
    result = _answer(tmp_path, ai_jobs.initial_fill(_dossier()))
    assert result["type"] == "initial_fill"
    # the job does not name "foreign"; the empty list has no line
    assert result["dropped"] == ["about_what.foreign"]
    assert _parts_read(result["text"], SHAPE, "about_what") == {
        "about_what": {"short_edition": "Eine Halle."},
        "header": {"status": "Offen"},
    }


def test_part_without_a_recording_is_missing_in_the_answer(tmp_path):
    [section] = [s for s in SHAPE.sections if s.source == "ai"]
    other = dataclasses.replace(section, snippet=(_snippet("other", _field("free", "text")),))
    dossier = dataclasses.replace(
        _dossier(), shape=dataclasses.replace(SHAPE, sections=(section, other))
    )
    result = _answer(tmp_path, ai_jobs.initial_fill(dossier))
    assert result["missing"] == ["other"]
    assert "=== other" not in result["text"] and result["text"].endswith("\n=== end")


def test_participants_role_instead_of_roles_only_allowed_terms(tmp_path):
    fields = (_field("role", "values", "roles"), _field("company", "text"))
    value_lists = {"roles": ("Auftraggeber", "Auftraggeber")}
    job = ai_jobs.parties(
        number="1",
        template="Liste",
        occurrences=[],
        mail_headers=[],
        fields=fields,
        value_lists=value_lists,
    )
    assert _parties_read(_answer(tmp_path, job)["text"], fields, value_lists) == (
        [{"role": ["Auftraggeber"], "company": "A GmbH"}],
        ["Zwei Namen für A."],
    )


def test_parties_with_contact_persons_and_without_anything_new():
    """Entries with subfields as lines; without party and contradiction only the closing line."""
    persons = _field("persons", "entries", under=[_field("name", "text"), _field("mail", "text")])
    fields = (_field("company", "text"), persons)
    job = ai_jobs.parties(
        number="1",
        template="Liste",
        occurrences=[],
        mail_headers=[],
        fields=fields,
        value_lists={},
    )
    was_read = playback.field_read(playback.party_field_lines(job))
    party = {"company": "A GmbH", "persons": [{"name": "B"}, {"name": "C", "mail": "c@d.de"}]}
    text = playback.in_party_blocks([party, {"company": "E"}], was_read, [])
    assert _parties_read(text, fields, {}) == ([party, {"company": "E"}], [])
    assert playback.in_party_blocks([], was_read, []) == "=== end"


def test_participants_roles_stays_when_the_job_names_it(tmp_path):
    """If the job itself names the old field `rollen` (fields from the customization of the
    recording), it is not renamed."""
    fields = (_field("rollen", "values", "roles"), _field("company", "text"))
    value_lists = {"roles": ("Auftraggeber", "Auftraggeber")}
    job = ai_jobs.parties(
        number="1",
        template="Liste",
        occurrences=[],
        mail_headers=[],
        fields=fields,
        value_lists=value_lists,
    )
    result = _answer(tmp_path, job)
    assert _parties_read(result["text"], fields, value_lists) == (
        [{"rollen": ["Auftraggeber"], "company": "A GmbH"}],
        ["Zwei Namen für A."],
    )
    assert not [w for w in result["dropped"] if w.endswith((".rollen", ".role"))]


def test_as_process_like_claude_and_in_limit_mode(tmp_path):
    recorded = _recorded(tmp_path / "recorded")
    folder = tmp_path / "playback"
    program = shutil.which("claude", path=str(playback.setup(folder, recorded)))
    assert program is not None
    job = ai_jobs.document_job([_document(S2)], facts=ai_jobs.FactsValue(location="site"))

    def launch() -> tuple[output.Output, int]:
        run = subprocess.run(
            [str(program), "-p", "--model", "m"],
            input=job.text.encode(),
            capture_output=True,
            cwd=tmp_path,
        )
        return output.read(run.stdout.decode("utf-8")), run.returncode

    was_read, return_value = launch()
    assert return_value == 0 and not was_read.result.error
    assert _was_read(was_read.result.text, job) == {1: {"document_date": "2023-08-08"}}
    assert was_read.window[output.WEEK].state == 2.0

    playback.control_write(folder, {"mode": playback.LIMIT, "reset": 1797534000})
    was_read, return_value = launch()
    assert return_value == 1 and was_read.result.error
    assert playback.LIMIT_TEXT in was_read.result.text
    window = was_read.window[output.FIVE_HOURS]
    assert window.reject and window.state == 100.0 and window.reset is not None

    fonts = playback.transcripts(folder)
    assert [s["mode"] for s in fonts] == ["normal", "limit"]
    assert fonts[0]["arguments"] == ["-p", "--model", "m"]
    assert fonts[0]["sources"] == ["20260101-000002"]


def test_playback_finds_every_job_type(tmp_path):
    recorded = _recorded(tmp_path / "recorded")
    index = playback.index_build(recorded)
    dossier = _dossier()
    jobs = {
        "documents": ai_jobs.document_job([_document(S1)], keywords=ai_jobs.KeywordValue()).text,
        "amounts": document_ai.look_up_job([_document(S1)], LOOK_UP).text,
        "key_facts": ai_jobs.key_facts(
            folder_name="1 Beispiel", shape=SHAPE, items=types.SimpleNamespace(text="")
        ),
        "initial_fill": ai_jobs.initial_fill(dossier),
        "update": ai_jobs.update(dossier, parts={}, header=None),
        "refill": ai_jobs.refill(dossier, missing=["about_what"]),
        "parties": ai_jobs.parties(
            number="1",
            template="Liste",
            occurrences=[],
            mail_headers=[],
            fields=(_field("role", "values", "roles"),),
            value_lists={"roles": ("Auftraggeber",)},
        ),
    }
    for name, job in jobs.items():
        assert playback.answers(job, index, recorded)["type"] == name


# --- Probe in the shape of the real recording (`_logs\golden_master\aufzeichnung\ki`) ---------
# One answer per job type, shortened and with neutral values; keys, part names and folders
# as in the recording. Names from the customization of the recording (parts `eckdaten`, `ort`,
# `worum`, fields `firma`, location field `einsatzort` ...) stay as they are.

R1 = "e" * 64
R2 = "0" * 64


def _real_recording(root: Path) -> Path:
    _call(
        root,
        "20261210-191437-469119-22212",
        "Unten stehen Einträge aus der Akte. Lies aus jedem Eintrag die Angaben.\n\n"
        f"### {R1}\nGewünscht: nur Angaben\nTyp: scan-pdf\nPfad: 4. Rechnungen/1.AR.pdf\n\n"
        "Rechnung vom [K1]29.01.2026\n",
        {
            R1: {
                "angaben": {
                    "dokumentart": "Rechnung",
                    "dokumentdatum": "K1",
                    "bezug": "Hauptangebot",
                    "termine": [
                        {
                            "art": "Abschlagsrechnung",
                            "von": None,
                            "bis": None,
                            "aenderung": False,
                            "was": "1. Abschlagsrechnung",
                        }
                    ],
                    "beteiligte": [
                        {"rolle": "Auftraggeber", "name": "Muster AG", "anschrift": "Weg 1"}
                    ],
                    "einsatzort": {"strasse": None, "plz": "27568", "ort": "Musterstadt"},
                    "nummern": [{"art": "Rechnungs-Nr.", "wert": "A 26004"}],
                    "betraege": [{"art": "Abschlagsrechnung", "wert": "140,05 EUR", "netto": True}],
                    "leistung": "Lieferung und Montage",
                }
            }
        },
    )
    _call(
        root,
        "20261210-195333-362949-21384",
        "Du liest Beträge nach. Unten stehen Dokumente, jedes mit einer Überschrift "
        "`### <Prüfsumme>`, dem Pfad und dem vollständigen Text.\n\n"
        f"### {R2}\nPfad: 2. Angebote/Angebot.pdf\n\nAngebot\n",
        {R2: [{"art": "Angebotssumme", "wert": "61.448,00 EUR", "netto": True}]},
    )
    _call(
        root,
        "20261211-003328-698357-1836",
        "Du schreibst die Grundangaben der Akte eines Vorgangs (Nummer 6436, Ordner "
        "„6436 Musterstadt - Halle“). …",
        {
            "eckdaten": {
                "vorhaben": "Musterstadt - Halle",
                "nummern": [{"wer": "Auftraggeber (Projekt-Nr.)", "nr": "2500012685"}],
            },
            "ort": {"ort": "Musterstadt", "plz": "27568", "sonstiges": []},
            "unsicher": ["Auftragssumme: zwei Fassungen; welche gilt, ist offen."],
        },
    )
    _call(
        root,
        "20261211-004548-488650-24008",
        "Wende Stufe 2 (Hub-Befüllung) des Skills auf den Vorgang mit Nummernkern 6436 an.",
        "fertig",
        files={
            "sitzung/1268dd2be8b8/_Teile/kopf.json": {
                "teilnehmer": "AG: Muster AG",
                "projekt_status": "Aktuell",
            },
            "sitzung/1268dd2be8b8/_Teile/worum.json": {
                "kurzfassung": "Musterstadt, eine Halle.",
                "sonstiges": [],
            },
        },
    )
    _call(
        root,
        "20261211-071813-274272-10656",
        "Du stellst die Beteiligten des Vorgangs mit Nummernkern 6436 zusammen.",
        {
            "neu": [
                {
                    "rollen": ["Auftraggeber"],
                    "firma": "Muster AG",
                    "anschrift": "Weg 1, 12345 Musterstadt",
                }
            ],
            "widersprueche": ["Auftraggeber: zwei Firmen genannt."],
        },
    )
    return root


REAL_SHAPE = page_shape.PageShape(
    sections=(
        page_shape.Section(
            title="A",
            source="facts",
            script="",
            text="",
            links=False,
            snippet=(
                _snippet(
                    "eckdaten",
                    _field("vorhaben", "text"),
                    _field(
                        "nummern",
                        "entries",
                        under=[_field("wer", "text"), _field("nr", "text")],
                    ),
                ),
                _snippet("ort", _field("ort", "text"), _field("plz", "text")),
            ),
        ),
        page_shape.Section(
            title="B",
            source="ai",
            script="",
            text="",
            links=False,
            snippet=(
                dataclasses.replace(
                    _snippet("worum", _field("kurzfassung", "text"), _field("sonstiges", "texts")),
                    update=True,
                ),
            ),
        ),
    ),
    header_fields=(
        _field("teilnehmer", "text"),
        _field("projekt_status", "value", "status"),
    ),
    value_lists={"status": ("Offen", "Aktuell")},
    error=(),
)


def test_playback_reads_real_recording(tmp_path):
    """For each new English header line, content comes from the German recording."""
    recorded = _real_recording(tmp_path / "recorded")
    index = playback.index_build(recorded)
    dossier = ai_jobs.Dossier(
        number="6436",
        shape=REAL_SHAPE,
        index_file="_Document_Index.md",
        core_document_file="core_documents.md",
        core_text_folder="core_texts",
    )

    def answer(job: str, name: str) -> dict:
        result = playback.answers(job, index, recorded)
        assert result["type"] == name and result["sources"] and not result["missing"], result
        return result

    job = ai_jobs.document_job(
        [_document(R1, "4. Rechnungen/1.AR.pdf")],
        facts=ai_jobs.FactsValue(location="einsatzort", reference="Hauptangebot oder Nachtrag"),
    )
    documents = answer(job.text, "documents")
    assert _was_read(documents["text"], job)[1] == {
        "document_type": "Rechnung",
        "document_date": "2026-01-29",
        "reference": "Hauptangebot",
        "appointments": [
            {
                "type": "Abschlagsrechnung",
                "from": "",
                "until": "",
                "change": "no",
                "what": "1. Abschlagsrechnung",
            }
        ],
        "parties": [{"role": "Auftraggeber", "name": "Muster AG", "postal_address": "Weg 1"}],
        "einsatzort": {"street": "", "postal_code": "27568", "location": "Musterstadt"},
        "numbers": [{"type": "Rechnungs-Nr.", "value": "A 26004"}],
        "amounts": [{"type": "Abschlagsrechnung", "value": "140,05 EUR", "net": "yes"}],
        "performance": "Lieferung und Montage",
    }
    # What the job does not ask for does not come back
    job = ai_jobs.document_job(
        [_document(R1, "4. Rechnungen/1.AR.pdf")], facts=ai_jobs.FactsValue(location="site")
    )
    fewer = playback.answers(job.text, index, recorded)
    assert not {"reference", "einsatzort"} & set(_was_read(fewer["text"], job)[1])
    assert fewer["dropped"] == ["reference", "einsatzort"]

    job = document_ai.look_up_job([_document(R2, "2. Angebote/Angebot.pdf")], LOOK_UP)
    amounts = answer(job.text, "amounts")
    assert _was_read(amounts["text"], job) == {
        1: {"amounts": [{"type": "Angebotssumme", "value": "61.448,00 EUR", "net": "yes"}]}
    }

    key_facts = answer(
        ai_jobs.key_facts(
            folder_name="6436 Musterstadt - Halle",
            shape=REAL_SHAPE,
            items=types.SimpleNamespace(text="- Angabe"),
        ),
        "key_facts",
    )
    content = _key_facts_read(key_facts["text"], REAL_SHAPE)
    assert content["eckdaten"]["nummern"] == [
        {"wer": "Auftraggeber (Projekt-Nr.)", "nr": "2500012685"}
    ]
    assert content["ort"] == {"ort": "Musterstadt", "plz": "27568"}
    assert content["uncertain"] == {
        "point": ["Auftragssumme: zwei Fassungen; welche gilt, ist offen."]
    }

    header = {"teilnehmer": "AG: Muster AG", "projekt_status": "Offen"}
    update = ai_jobs.update(dossier, parts={"worum": {"kurzfassung": "alt"}}, header=header)
    for name, job, with_header in (
        ("initial_fill", ai_jobs.initial_fill(dossier), True),
        ("update", update, True),
        ("refill", ai_jobs.refill(dossier, missing=["worum"]), False),
    ):
        text = answer(job, name)["text"]
        assert ("=== header" in text) is with_header
        parts = _parts_read(text, REAL_SHAPE, "worum", header=with_header)
        assert parts.pop("worum") == {"kurzfassung": "Musterstadt, eine Halle."}
        if with_header:
            assert parts.pop("header") == {**header, "projekt_status": "Aktuell"}
        assert not parts

    fields = (_field("role", "values", "roles"), _field("firma", "text"))
    value_lists = {"roles": ("Auftraggeber", "Auftraggeber")}
    parties = answer(
        ai_jobs.parties(
            number="6436",
            template="Liste",
            occurrences=[],
            mail_headers=[],
            fields=fields,
            value_lists=value_lists,
        ),
        "parties",
    )
    assert _parties_read(parties["text"], fields, value_lists) == (
        [{"role": ["Auftraggeber"], "firma": "Muster AG"}],
        ["Auftraggeber: zwei Firmen genannt."],
    )
