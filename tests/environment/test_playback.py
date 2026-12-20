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
        f"### {S1}\nGewünscht: nur Angaben\nDatum im Dateinamen: [K1]05.03.2025\n"
        "Text mit [K2]2024-12-01.\n\n"
        f"### {S2}\nGewünscht: nur Angaben\nText [K1]07.07.2023\n"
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
        f"Unten stehen Einträge aus der Akte.\n\n### {S2}\nText [K1]08.08.2023\n",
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


def _document(total: str) -> ai_jobs.Document:
    return ai_jobs.Document(
        checksum=total, rel_path=f"{total[0]}.pdf", kind="pdf", date="", text="Text"
    )


def _dossier() -> ai_jobs.Dossier:
    return ai_jobs.Dossier(
        number="1",
        shape=SHAPE,
        index_file="_Document_Index.md",
        core_document_file="core_documents.md",
    )


def _answer(tmp_path, job: str, work_dir: Path | None = None) -> dict:
    recorded = _recorded(tmp_path / "recorded")
    index = playback.index_build(recorded)
    return playback.answers(job, index, recorded, work_dir or tmp_path)


def test_documents_per_checksum_with_date_instead_of_marker(tmp_path):
    job = ai_jobs.document_job(
        [_document(S1), _document(S2), _document(S3)],
        keywords=ai_jobs.KeywordValue(),
        facts=ai_jobs.FactsValue(location="site"),
    ).text
    result = _answer(tmp_path, job)
    answer = json.loads(result["text"])
    assert result["type"] == "documents"
    assert answer[S1] == {
        "facts": {
            "document_date": "2025-03-05",
            "appointments": [{"type": "Auftrag", "from": "2024-12-01", "until": None}],
            "amounts": [{"type": "Angebotssumme", "value": "1 EUR"}],
        },
        "keywords": [],
    }
    assert answer[S2]["facts"] == {"document_date": "2023-08-08"}
    assert S3 not in answer and result["missing"] == [S3]
    assert result["sources"] == ["20260101-000001", "20260101-000002"]


def test_amounts_are_looked_up_from_the_recording_follow_up(tmp_path):
    job = document_ai.look_up_job([_document(S1), _document(S2)], LOOK_UP)
    result = _answer(tmp_path, job)
    assert result["type"] == "amounts"
    assert json.loads(result["text"]) == {
        S1: {"amounts": [{"type": "Auftragssumme", "value": "2 EUR", "net": True}]}
    }
    assert result["missing"] == [S2] and result["sources"] == ["20260101-000003"]


def test_only_keywords_gives_empty_lists(tmp_path):
    job = ai_jobs.document_job([_document(S3)], keywords=ai_jobs.KeywordValue()).text
    assert json.loads(_answer(tmp_path, job)["text"]) == {S3: {"keywords": []}}


def test_basic_facts_by_folder_name_only_fields_of_the_job(tmp_path):
    job = ai_jobs.key_facts(
        folder_name="1 Beispiel", shape=SHAPE, items=types.SimpleNamespace(text="- Angabe")
    )
    result = _answer(tmp_path, job)
    assert result["key"] == "1 Beispiel"
    assert json.loads(result["text"]) == {
        "parts": {
            "key_figures": {
                "vorhaben": "Halle",
                "appointments": [
                    {"what": "", "date": None},
                    {"what": "Beginn", "date": "2025-01-02"},
                    {"what": "Bau", "period": {"from": "2025-02"}},
                    {"what": "without"},
                ],
            },
            "type": {"types": ["Rohbau"]},
        },
        "uncertain": ["Punkt eins"],
    }
    assert "key_figures.foreign" in result["dropped"]


def test_unknown_folder_gets_no_answer(tmp_path):
    job = ai_jobs.key_facts(
        folder_name="9 Anderes", shape=SHAPE, items=types.SimpleNamespace(text="")
    )
    assert _answer(tmp_path, job)["text"] is None


def test_initial_fill_writes_the_job_parts_into_the_work_dir(tmp_path):
    tasks = tmp_path / "copy"
    tasks.mkdir()
    result = _answer(tmp_path, ai_jobs.initial_fill(_dossier()), tasks)
    assert result["type"] == "initial_fill"
    assert sorted(p.name for p in tasks.iterdir()) == ["about_what.json", "header.json"]
    # the job does not name "foreign"; the empty list stays
    about_what = json.loads((tasks / "about_what.json").read_text("utf-8"))
    assert about_what == {"short_edition": "Eine Halle.", "misc": []}
    # nothing is dropped: the file as the AI wrote it
    assert (tasks / "header.json").read_text("utf-8") == '{"status": "Offen"}'


def test_participants_role_instead_of_roles_only_allowed_terms(tmp_path):
    job = ai_jobs.parties(
        number="1",
        template="Liste",
        occurrences=[],
        mail_headers=[],
        fields=(_field("role", "values", "roles"), _field("company", "text")),
        value_lists={"roles": ("Auftraggeber", "Auftraggeber")},
    )
    answer = json.loads(_answer(tmp_path, job)["text"])
    assert answer == {
        "parties": [{"role": ["Auftraggeber"], "company": "A GmbH"}],
        "contradictions": ["Zwei Namen für A."],
    }


def test_participants_roles_stays_when_the_job_names_it(tmp_path):
    """If the job itself names the old field `rollen` (fields from the customization of the
    recording), it is not renamed."""
    job = ai_jobs.parties(
        number="1",
        template="Liste",
        occurrences=[],
        mail_headers=[],
        fields=(_field("rollen", "values", "roles"), _field("company", "text")),
        value_lists={"roles": ("Auftraggeber", "Auftraggeber")},
    )
    result = _answer(tmp_path, job)
    assert json.loads(result["text"]) == {
        "parties": [{"rollen": ["Auftraggeber"], "company": "A GmbH"}],
        "contradictions": ["Zwei Namen für A."],
    }
    assert not [w for w in result["dropped"] if w.endswith((".rollen", ".role"))]


def test_as_process_like_claude_and_in_limit_mode(tmp_path):
    recorded = _recorded(tmp_path / "recorded")
    folder = tmp_path / "playback"
    program = shutil.which("claude", path=str(playback.setup(folder, recorded)))
    assert program is not None
    job = ai_jobs.document_job([_document(S2)], facts=ai_jobs.FactsValue(location="site")).text

    def launch() -> tuple[output.Output, int]:
        run = subprocess.run(
            [str(program), "-p", "--model", "m"],
            input=job.encode(),
            capture_output=True,
            cwd=tmp_path,
        )
        return output.read(run.stdout.decode("utf-8")), run.returncode

    was_read, return_value = launch()
    assert return_value == 0 and not was_read.result.error
    assert json.loads(was_read.result.text) == {S2: {"facts": {"document_date": "2023-08-08"}}}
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
        "amounts": document_ai.look_up_job([_document(S1)], LOOK_UP),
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
        work = tmp_path / name
        work.mkdir()
        assert playback.answers(job, index, recorded, work)["type"] == name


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
        "`### <Prüfsumme>`, dem Pfad und dem vollständigen Text.",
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
    )

    def answer(job: str, name: str) -> dict:
        work = tmp_path / name
        work.mkdir()
        result = playback.answers(job, index, recorded, work)
        assert result["type"] == name and result["sources"] and not result["missing"], result
        return {**result, "work": sorted(work.iterdir())}

    documents = answer(
        ai_jobs.document_job([_document(R1)], facts=ai_jobs.FactsValue(location="einsatzort")).text,
        "documents",
    )
    assert json.loads(documents["text"])[R1]["facts"] == {
        "document_type": "Rechnung",
        "document_date": "2026-01-29",
        "reference": "Hauptangebot",
        "appointments": [
            {
                "type": "Abschlagsrechnung",
                "from": None,
                "until": None,
                "change": False,
                "what": "1. Abschlagsrechnung",
            }
        ],
        "parties": [{"role": "Auftraggeber", "name": "Muster AG", "postal_address": "Weg 1"}],
        "einsatzort": {"street": None, "postal_code": "27568", "location": "Musterstadt"},
        "numbers": [{"type": "Rechnungs-Nr.", "value": "A 26004"}],
        "amounts": [{"type": "Abschlagsrechnung", "value": "140,05 EUR", "net": True}],
        "performance": "Lieferung und Montage",
    }

    amounts = answer(document_ai.look_up_job([_document(R2)], LOOK_UP), "amounts")
    assert json.loads(amounts["text"]) == {
        R2: {"amounts": [{"type": "Angebotssumme", "value": "61.448,00 EUR", "net": True}]}
    }

    key_facts = answer(
        ai_jobs.key_facts(
            folder_name="6436 Musterstadt - Halle",
            shape=REAL_SHAPE,
            items=types.SimpleNamespace(text="- Angabe"),
        ),
        "key_facts",
    )
    content = json.loads(key_facts["text"])
    assert content["parts"]["eckdaten"]["nummern"] == [
        {"wer": "Auftraggeber (Projekt-Nr.)", "nr": "2500012685"}
    ]
    assert content["parts"]["ort"] == {"ort": "Musterstadt", "plz": "27568"}
    assert content["uncertain"] == ["Auftragssumme: zwei Fassungen; welche gilt, ist offen."]

    header = {"teilnehmer": "AG: Muster AG", "projekt_status": "Offen"}
    for name, job, files in (
        ("initial_fill", ai_jobs.initial_fill(dossier), ["header.json", "worum.json"]),
        (
            "update",
            ai_jobs.update(dossier, parts={"worum": {"kurzfassung": "alt"}}, header=header),
            ["header.json", "worum.json"],
        ),
        ("refill", ai_jobs.refill(dossier, missing=["worum"]), ["worum.json"]),
    ):
        written = {p.name: json.loads(p.read_text("utf-8")) for p in answer(job, name)["work"]}
        assert sorted(written) == files
        assert written["worum.json"]["kurzfassung"] == "Musterstadt, eine Halle."
        if "header.json" in written:
            assert written["header.json"]["projekt_status"] == "Aktuell"

    parties = answer(
        ai_jobs.parties(
            number="6436",
            template="Liste",
            occurrences=[],
            mail_headers=[],
            fields=(_field("role", "values", "roles"), _field("firma", "text")),
            value_lists={"roles": ("Auftraggeber", "Auftraggeber")},
        ),
        "parties",
    )
    assert json.loads(parties["text"]) == {
        "parties": [{"role": ["Auftraggeber"], "firma": "Muster AG"}],
        "contradictions": ["Auftraggeber: zwei Firmen genannt."],
    }
