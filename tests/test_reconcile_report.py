"""Tests for `render.reconcile_report`: report `Reconcile_<date>.md` and home page file
`_reconcile.js` of the nightly reconcile, "seit" and "neu" from the file of the previous night.

What the home page shows from it is checked by
`test_web_pages`; which hits arise, by `test_reconcile_rule`.
"""

import importlib
import json
import re
from datetime import date, datetime

import pytest

from vbkb import domain
from vbkb.render import reconcile_report as report
from vbkb.render import wording
from vbkb.rules import account_rule
from vbkb.rules import reconcile_rule as rules

TODAY = date(2026, 12, 11)
YESTERDAY = date(2026, 12, 10)
REPORT = "Reconcile/Reconcile_2026-12-11.md"
IMPORTANT = domain.Weight.IMPORTANT
HINT = domain.Weight.HINT


def header(**values):
    default = {
        "begin": datetime(2026, 12, 11, 4, 30, 1),
        "end": datetime(2026, 12, 11, 4, 30, 9),
        "duration_server": 1.23,
        "duration_dossiers": 6.8,
        "folder": 412,
        "dossiers": 410,
        "dossier_all": 410,
    }
    return report.Header(**{**default, **values})


def hit(identifier, topic="4713 Lagerhalle", kind="Projekt", extra="", sentence=None, since=TODAY):
    finding = domain.Finding(
        identifier=identifier,
        weight=rules.CATALOG[identifier].weight,
        type=kind,
        topic=topic,
        extra=extra,
        since=since,
    )
    return rules.Hit(finding=finding, sentence=sentence or f"Satz zu {topic}.")


def data(text):
    """The JSON of the home page file."""
    prefix = f"window.{report.VARIABLE} = "
    assert text.startswith(prefix)
    assert text.endswith("};\n")
    return json.loads(text[len(prefix) : -2])


def night(hit_list, previous=None, **header_values):
    """One night: entries, report, home page file."""
    entries = report.carry_forward(hit_list, previous)
    k = header(**header_values)
    return (
        entries,
        report.report(k, entries),
        report.start_page_file(k, entries, REPORT),
    )


# --- Catalog with weight, sentence and "Beheben" -------------------------------------------------


@pytest.mark.parametrize("identifier", sorted(rules.CATALOG))
def test_every_identifier_has_weight_sentence_and_hint(identifier):
    """Per identifier weight, the sentence character by character and "Beheben: …"."""
    sentence = f"Satz der Prüfung {identifier}."
    _, text, js = night([hit(identifier, sentence=sentence)])
    weight = rules.CATALOG[identifier].weight
    heading = "## Wichtig" if weight is IMPORTANT else "## Hinweise"
    assert heading in text
    assert f"### {identifier} · 1\n" in text
    assert f"\n{identifier} {sentence}\n" in text
    hint = report.fix(identifier)
    assert f"\nBeheben: {hint}\n" in text
    (entry,) = data(js)["findings"]
    assert entry["weight"] == weight.value
    assert entry["sentence"] == sentence


@pytest.mark.parametrize("identifier", sorted(rules.CATALOG))
def test_hint_without_internal_names(identifier):
    """No field name, no file extension, no backticks, no provider or maintainer. NL-03 names the
    one file that staff write in themselves."""
    hint = report.fix(identifier)
    assert hint
    if identifier == "NL-03":
        assert "_Notes.md" in hint
        hint = hint.replace("_Notes.md", "")
    assert "`" not in hint
    assert "_" not in hint
    assert not re.search(r"\.(md|json|js|jsonl|sqlite|html|txt)\b", hint)
    for word in ("Claude", "claude", "VectorBrain", "Betreuer", "Betreiber"):
        assert word not in hint


# Who fixes it: the AI at the scan machine, an employee, the administrator.
WHO = {
    "NL-01": "KI",
    "NL-02": "KI",
    "NL-03": "Mitarbeiter",
    "NL-04": "KI",
    "NL-05": "KI",
    "NL-06": "KI",
    "NL-07": "Mitarbeiter",
    "NL-08": "Mitarbeiter",
    "NL-09": "Administrator",
    "NL-11": "KI",
    "NL-12": "Mitarbeiter",
    "NL-13": "Mitarbeiter",
    "NL-17": "Mitarbeiter",
    "NL-18": "Administrator",
    "NL-19": "Mitarbeiter",
    "NL-20": "KI",
    "NL-21": "Mitarbeiter",
}


def test_hint_names_who_fixes_it():
    """If the AI or the maintainer fixes it, the hint names them (neutral: "KI",
    "Administrator")."""
    assert set(WHO) == set(rules.CATALOG)
    for identifier, who in WHO.items():
        assert who in report.fix(identifier), identifier


@pytest.mark.parametrize("language", ["de", "en", "en_gb", "es"])
def test_nl07_names_page_and_fields_as_in_the_administration(language):
    texts = importlib.import_module(f"vbkb.render.wording.{language}").TEXTS
    for label in (
        "admin.page.sources.title",
        "admin.label.storage.sources.collection_folder",
        "admin.label.storage.sources.exclude",
    ):
        assert texts[label] in texts["reconcile.fix.without_number"]


def test_nl08_does_not_advise_to_merge():
    assert report.fix("NL-08") == (
        "Ein Mitarbeiter sieht nach, ob ein Ordner eine Kopie ist oder die Nummer versehentlich "
        "zweimal vergeben wurde. Gehören die Ordner zu verschiedenen Mandanten oder Jahren, ist "
        "nichts zu tun."
    )


def test_hint_as_in_the_fault_sheet_without_provider():
    """Wording as for faults, "Claude" as "die KI", "VectorBrain" as administrator."""
    assert report.fix("NL-13") == (
        "Bei Plänen und Bildern ist nichts zu tun. Fehlen Briefe in der Suche, sagt ein "
        "Mitarbeiter der KI Bescheid; die KI lässt die Reihe nach Rückfrage ganz lesen."
    )
    assert report.fix("NL-09") == (
        "Das geht an den Administrator: der Schlüssel der Akte muss von Hand wiederhergestellt "
        "werden, bevor beim Einlesen eine zweite Akte entsteht."
    )
    assert report.fix("NL-17") == (
        "Ein Mitarbeiter prüft, in welchen Bereich der Ordner gehört, und benennt den anderen um "
        "oder räumt ihn weg."
    )


# --- Order ----------------------------------------------------------------------------------


def test_important_before_hints_then_identifier_then_newest_since():
    """Important before hint, within that by identifier, newest "seit"
    first; every line a sentence with the name filled in."""
    previous = (
        hit("NL-03", "3001 Alt", since=date(2026, 11, 1)).finding,
        hit("NL-03", "3002 Mittel", since=date(2026, 12, 1)).finding,
    )
    items = [
        hit("NL-13", "3001 Alt", extra="Bilder › img_#.jpg", sentence="In der Akte 3001 Alt …"),
        hit("NL-03", "3001 Alt", sentence="Die Akte 3001 Alt hat keinen Ordner mehr."),
        hit("NL-01", "4713 Lagerhalle", sentence="Zum Ordner 4713 Lagerhalle gibt es keine Akte."),
        hit("NL-03", "3002 Mittel", sentence="Die Akte 3002 Mittel hat keinen Ordner mehr."),
        hit("NL-03", "3003 Neu", sentence="Die Akte 3003 Neu hat keinen Ordner mehr."),
    ]
    entries, text, _ = night(items, previous)
    assert [(e.finding.identifier, e.finding.topic) for e in entries] == [
        ("NL-01", "4713 Lagerhalle"),
        ("NL-03", "3003 Neu"),
        ("NL-03", "3002 Mittel"),
        ("NL-03", "3001 Alt"),
        ("NL-13", "3001 Alt"),
    ]
    places = [
        text.index("## Wichtig"),
        text.index("### NL-01 · 1"),
        text.index("NL-01 Zum Ordner 4713 Lagerhalle gibt es keine Akte."),
        text.index("### NL-03 · 3"),
        text.index("NL-03 Die Akte 3003 Neu"),
        text.index("NL-03 Die Akte 3002 Mittel"),
        text.index("NL-03 Die Akte 3001 Alt"),
        text.index("## Hinweise"),
        text.index("### NL-13 · 1"),
        text.index("## Zusammenfassung"),
    ]
    assert places == sorted(places)


# --- Structure, "seit", "neu", summary, home page file ---------------------------------------


def test_report_structure_as_in_the_format():
    """Head with start, end, duration, number of folders and dossiers, "nicht geprüft"; only
    sections with hits; hit as a sentence and data line in the text block; summary."""
    nl08 = hit(
        "NL-08",
        "4713",
        extra="4713 Lagerhalle, 4713 Lagerhalle alt",
        sentence="Zur Nummer 4713 gibt es 2 Ordner — eine Anforderung dieser Nummer ist nicht "
        "eindeutig.",
    )
    _, text, _ = night([nl08], not_check={"Angebot": "Laufwerk fehlt"})
    assert text == (
        "# Abgleich 2026-12-11\n"
        "\n"
        "- Beginn: 2026-12-11T04:30:01\n"
        "- Ende: 2026-12-11T04:30:09\n"
        "- Dauer Server-Ordner: 1,2 s\n"
        "- Dauer Akten: 6,8 s\n"
        "- Ordner: 412\n"
        "- Akten: 410\n"
        "- nicht geprüft: Angebot (Laufwerk fehlt)\n"
        "\n"
        "## Wichtig\n"
        "\n"
        "### NL-08 · 1\n"
        "\n"
        f"Beheben: {report.fix('NL-08')}\n"
        "\n"
        "```text\n"
        "NL-08 Zur Nummer 4713 gibt es 2 Ordner — eine Anforderung dieser Nummer ist nicht "
        "eindeutig.\n"
        "NL-08 | Projekt | 4713 | 4713 Lagerhalle, 4713 Lagerhalle alt | seit 2026-12-11\n"
        "```\n"
        "\n"
        "## Zusammenfassung\n"
        "\n"
        "- NL-08: 1 (neu 1)\n"
    )


def test_report_with_selection_unreadable_collection_folder_and_error_lines():
    """ "Akten: n von m (Auswahl)", "Sammelordner unlesbar", error lines; without
    hits the sentence for that; without failure "nicht geprüft: —"."""
    _, text, _ = night(
        [],
        dossiers=37,
        everything=False,
        unreadable=[("Projekt", "Archiv 2019")],
        error=["Prüfung NL-05 an 3001 Alt fehlgeschlagen"],
    )
    assert "- Akten: 37 von 410 (Auswahl)\n" in text
    assert "- nicht geprüft: —\n" in text
    assert "- Sammelordner unlesbar: Projekt Archiv 2019\n" in text
    assert "- Prüfung NL-05 an 3001 Alt fehlgeschlagen\n" in text
    assert "## Wichtig" not in text
    assert "## Hinweise" not in text
    assert text.endswith("## Zusammenfassung\n\n- keine Befunde\n")


def test_without_failure_there_is_no_collection_folder_line():
    _, text, _ = night([])
    assert "Sammelordner unlesbar" not in text
    assert text.count("\n- ") == 8  # seven head lines and the summary


ACCOUNT = account_rule.Account(
    case_files=8123,
    cases=410,
    free_files=77,
    free_folders=6,
    outside_folders=5,
    loose_files=4,
    unknown_folders=3,
    not_read_yet=2,
)


def test_account_is_one_line_after_the_dossiers_and_only_in_the_report():
    _, text, js = night([], account=ACCOUNT)
    assert (
        "- Akten: 410\n"
        "- Bestand: 8123 Dateien in 410 Vorgängen, 77 in 6 freien Ordnern; absichtlich draußen "
        "5 Ordner; übrig 4 lose Dateien und 3 unbekannte Ordner; noch nicht eingelesen 2 Ordner\n"
        "- nicht geprüft: —\n"
    ) in text
    assert js == night([])[2]


def test_account_limit_stands_below_the_account():
    limit = "- Ohne Nummern gilt jeder Ordner als Vorgang; übrig bleiben dort nur lose Dateien.\n"
    _, text, _ = night([], account=ACCOUNT, account_limit=True)
    assert f"noch nicht eingelesen 2 Ordner\n{limit}- nicht geprüft" in text
    _, text, _ = night([], account=None, account_limit=True)
    assert "Bestand" not in text and limit not in text


def test_file_from_before_the_account_keeps_since():
    """A file as written before the account and NL-21 existed: nothing is suddenly new."""
    old = (
        'window.VBKB_RECONCILE = {"header": {"begin": "2026-12-10T04:30:01", "end": '
        '"2026-12-10T04:30:09", "duration": {"server": 1.2, "dossiers": 6.8}, "folder": 412, '
        '"dossiers": 410, "dossier_all": 410, "not_check": {}, "unreadable": [], "error": [], '
        '"everything": true}, "report": "Reconcile/Reconcile_2026-12-10.md", "findings": '
        '[{"identifier": "NL-07", "weight": "important", "sentence": "S.", "type": "Projekt", '
        '"topic": "Ablage", "extra": "", "since": "2026-12-01", "new": false}]};\n'
    )
    entries, _, _ = night(
        [hit("NL-07", "Ablage"), hit("NL-21", "Projekt", extra="ganz oben")],
        report.previous(old.encode("utf-8")),
        account=ACCOUNT,
    )
    assert [(e.finding.identifier, e.finding.since, e.new) for e in entries] == [
        ("NL-07", date(2026, 12, 1), False),
        ("NL-21", TODAY, True),
    ]


def test_home_page_file_carries_head_report_and_hits():
    """One line `window.<NAME> = {JSON};` with head, link to the report
    and per hit weight, sentence, type, topic, extra, "seit", "neu"."""
    _, _, js = night(
        [hit("NL-08", "4713", extra="a, b", sentence="Satz.")],
        not_check={"Angebot": "Laufwerk fehlt", "Logbuch": "locked"},
        unreadable=[("Projekt", "Archiv 2019")],
        error=["broken"],
    )
    assert js.count("\n") == 1
    assert data(js) == {
        "header": {
            "begin": "2026-12-11T04:30:01",
            "end": "2026-12-11T04:30:09",
            "duration": {"server": 1.23, "dossiers": 6.8},
            "folder": 412,
            "dossiers": 410,
            "dossier_all": 410,
            "not_check": {"Angebot": "Laufwerk fehlt", "Logbuch": "locked"},
            "unreadable": [["Projekt", "Archiv 2019"]],
            "error": ["broken"],
            "everything": True,
        },
        "report": REPORT,
        "findings": [
            {
                "identifier": "NL-08",
                "weight": "important",
                "sentence": "Satz.",
                "type": "Projekt",
                "topic": "4713",
                "extra": "a, b",
                "since": "2026-12-11",
                "new": True,
            }
        ],
    }


def test_home_page_file_in_the_form_of_the_recording():
    """Spelling like the recording: fields in fixed order, space after `,` and `:`, umlauts as
    characters."""
    _, _, js = night([hit("NL-13", "6378 Ü", extra="13. Bilder › img_#.jpg", sentence="S.")])
    assert js.startswith(
        'window.VBKB_RECONCILE = {"header": {"begin": "2026-12-11T04:30:01", "end": '
        '"2026-12-11T04:30:09", "duration": {"server": 1.23, "dossiers": 6.8}, "folder": 412, '
        '"dossiers": 410, "dossier_all": 410, "not_check": {}, "unreadable": [], "error": [], '
        '"everything": true}, "report": "Reconcile/Reconcile_2026-12-11.md", "findings": '
        '[{"identifier": '
        '"NL-13", "weight": "hint", "sentence": "S.", "type": "Projekt", "topic": "6378 Ü", '
        '"extra": "13. Bilder › img_#.jpg", "since": "2026-12-11", "new": true}]};\n'
    )


def test_next_day_since_yesterday_and_new_zero():
    """The next day the same hit stands with "seit" yesterday and "neu 0"."""
    first = hit("NL-08", "4713", extra="a, b", since=YESTERDAY)
    _, _, js_yesterday = night([first], begin=datetime(2026, 12, 10, 4, 30))
    previous = report.previous(js_yesterday.encode("utf-8"))
    entries, text, js = night([hit("NL-08", "4713", extra="a, b")], previous)
    assert entries[0].finding.since == YESTERDAY
    assert entries[0].new is False
    assert "NL-08 | Projekt | 4713 | a, b | seit 2026-12-10\n" in text
    assert "- NL-08: 1 (neu 0)\n" in text
    (entry,) = data(js)["findings"]
    assert (entry["since"], entry["new"]) == ("2026-12-10", False)


# --- "seit" stays across the nights; what vanishes and comes back is new ---------------------


def test_since_stays_across_the_nights():
    """An unchanged hit keeps its "seit", "neu" is false."""
    previous = (hit("NL-01", since=date(2026, 11, 2)).finding,)
    (entry,) = report.carry_forward([hit("NL-01")], previous)
    assert entry.finding.since == date(2026, 11, 2)
    assert entry.new is False


def test_same_means_same_identifier_type_and_topic():
    """Same message = same identifier, type, topic; a changed extra keeps the old
    "seit", a different type or identifier does not."""
    previous = (hit("NL-05", "3001 Alt", extra="Nummer 1", since=YESTERDAY).finding,)
    entries = report.carry_forward(
        [
            hit("NL-05", "3001 Alt", extra="Nummer 2"),
            hit("NL-05", "3001 Alt", kind="Angebot"),
            hit("NL-03", "3001 Alt"),
        ],
        previous,
    )
    per = {(e.finding.identifier, e.finding.type): (e.finding.since, e.new) for e in entries}
    assert per == {
        ("NL-05", "Projekt"): (YESTERDAY, False),
        ("NL-05", "Angebot"): (TODAY, True),
        ("NL-03", "Projekt"): (TODAY, True),
    }


def test_several_hits_on_the_same_topic_are_told_apart_by_the_extra():
    """Several NL-13 of a dossier (one per series): a new series is new, the old ones keep their
    "seit"."""
    previous = (
        hit("NL-13", "3001 Alt", extra="Bilder › a.jpg", since=YESTERDAY).finding,
        hit("NL-13", "3001 Alt", extra="Bilder › b.jpg", since=date(2026, 12, 1)).finding,
    )
    entries = report.carry_forward(
        [
            hit("NL-13", "3001 Alt", extra="Bilder › a.jpg"),
            hit("NL-13", "3001 Alt", extra="Bilder › b.jpg"),
            hit("NL-13", "3001 Alt", extra="Bilder › c.jpg"),
        ],
        previous,
    )
    per_extra = {e.finding.extra: (e.finding.since, e.new) for e in entries}
    assert per_extra == {
        "Bilder › a.jpg": (YESTERDAY, False),
        "Bilder › b.jpg": (date(2026, 12, 1), False),
        "Bilder › c.jpg": (TODAY, True),
    }


def test_vanishing_and_coming_back_is_new():
    """What was missing the previous night is new with "seit" today."""
    day_before_yesterday = (hit("NL-01", since=date(2026, 12, 9)).finding,)
    _, _, js = night([], day_before_yesterday)
    (entry,) = report.carry_forward([hit("NL-01")], report.previous(js.encode("utf-8")))
    assert (entry.finding.since, entry.new) == (TODAY, True)


# --- Last file missing or unusable -------------------------------------------------------------


def _good_file():
    _, _, js = night([hit("NL-01", since=YESTERDAY)])
    return js


def _change(change):
    values = data(_good_file())
    change(values)
    return f"window.{report.VARIABLE} = {json.dumps(values, ensure_ascii=False)};\n".encode()


def _without_begin(values):
    del values["header"]["begin"]


def _with_zone(values):
    values["header"]["begin"] = "2026-12-10T04:30:01+01:00"


def _identifier_as_list(values):
    values["findings"][0]["identifier"] = ["NL-01"]


def _without_findings(values):
    del values["findings"]


def _since_broken(values):
    values["findings"][0]["since"] = "yesterday"


def _weight_foreign(values):
    values["findings"][0]["weight"] = "mean"


UNUSABLE = {
    "missing": None,
    "utf-16": _good_file().encode("utf-16"),
    "kein json": f"window.{report.VARIABLE} = {{kaputt;\n".encode(),
    "truncate": _good_file().encode("utf-8")[:80],
    "fremde variable": _good_file().replace(report.VARIABLE, "ANDERS").encode("utf-8"),
    "ohne beginn": _change(_without_begin),
    "mit zeitzone": _change(_with_zone),
    "kennung als liste": _change(_identifier_as_list),
    "ohne befunde": _change(_without_findings),
    "seit kaputt": _change(_since_broken),
    "fremdes gewicht": _change(_weight_foreign),
    "kein objekt": f"window.{report.VARIABLE} = [];\n".encode(),
}


@pytest.mark.parametrize("scenario", sorted(UNUSABLE))
def test_unusable_file_of_the_previous_night(scenario):
    """Missing, UTF-16, no JSON, without start, with time zone, identifier as a list …: no
    previous night; all hits count as new with "seit" today."""
    previous = report.previous(UNUSABLE[scenario])
    assert previous is None
    entries, text, _ = night([hit("NL-01")], previous)
    assert (entries[0].finding.since, entries[0].new) == (TODAY, True)
    assert "- NL-01: 1 (neu 1)\n" in text


def test_usable_file_gives_the_hits_of_the_previous_night():
    assert report.previous(_good_file().encode("utf-8")) == (hit("NL-01", since=YESTERDAY).finding,)
    assert report.previous(_good_file().encode("utf-8-sig")) is not None


# --- Special characters ---------------------------------------------------------------------

NAME = 'Halle | <script>alert(1)</script> & "Ölhof" \\ Süd\'s'


def test_special_characters_in_the_report_verbatim_pipe_masked():
    """Fields readable verbatim, `|` masked, line break as a space, in the text block."""
    sentence = f"Zum Ordner {NAME} gibt es keine Akte."
    _, text, _ = night([hit("NL-01", NAME, extra="Zeile 1\nZeile 2", sentence=sentence)])
    field = NAME.replace("|", "\\|")
    assert f"NL-01 | Projekt | {field} | Zeile 1 Zeile 2 | seit 2026-12-11\n" in text
    assert f"NL-01 {sentence}\n" in text
    block = text[text.index("```text\n") : text.index("```\n", text.index("```text\n") + 1)]
    assert NAME in block
    assert "&lt;" not in text
    assert "&amp;" not in text


def test_special_characters_in_the_home_page_file_unchanged():
    """The home page file carries name, sentence and extra
    unchanged."""
    sentence = f"Zum Ordner {NAME} gibt es keine Akte."
    _, _, js = night([hit("NL-01", NAME, extra=NAME, sentence=sentence)])
    (entry,) = data(js)["findings"]
    assert (entry["topic"], entry["extra"], entry["sentence"]) == (NAME, NAME, sentence)


def test_backticks_in_the_name_do_not_close_the_text_block():
    name = "Halle ``` Ende"
    _, text, _ = night([hit("NL-01", name)])
    fence = "````"
    assert f"{fence}text\n" in text
    assert f"\n{fence}\n" in text


# --- Not checked ---------------------------------------------------------------------------


def test_unchecked_types_get_one_line_each():
    """Per unchecked type one line "nicht geprüft: <Art> (<Grund>)"; the ledger is called
    "Liste der gescheiterten Vorgänge" (no internal names)."""
    _, text, _ = night(
        [],
        not_check={
            "Angebot": "Laufwerk fehlt",
            "Projekt": "Akten-Ordner nicht lesbar",
            "Logbuch": "locked",
        },
    )
    assert "- nicht geprüft: Angebot (Laufwerk fehlt)\n" in text
    assert "- nicht geprüft: Projekt (Akten-Ordner nicht lesbar)\n" in text
    assert "- nicht geprüft: Liste der gescheiterten Vorgänge (locked)\n" in text
    assert "Logbuch" not in text
    assert "nicht geprüft: —" not in text


# --- Wording -------------------------------------------------------------------------------


def test_texts_of_the_report_come_from_the_wording():
    for key in (
        "reconcile.report.title",
        "reconcile.report.important",
        "reconcile.report.hints",
        "reconcile.report.summary",
        "reconcile.report.none_findings",
        "reconcile.report.ledger",
    ):
        assert wording.CORE.has(key)
    for check in rules.CATALOG.values():
        assert wording.CORE.has(f"reconcile.fix.{check.name}")


def test_duration_in_english_with_decimal_point():
    """The decimal sign comes from the catalog: under `en` a point."""
    wording.use("en")
    _, text, _ = night([])
    assert "- Duration server folders: 1.2 s\n- Duration dossiers: 6.8 s\n" in text
