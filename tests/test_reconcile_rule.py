"""Tests for `rules.reconcile_rule`: what the nightly reconcile compares and when something is a
hit.

Also: server folder gone → NL-03. The checks are pure computation, without disk or network access.
"""

import builtins
import itertools
import os
from datetime import date, datetime
from pathlib import PurePath

import pytest

from vbkb import domain
from vbkb.config import registry
from vbkb.render import wording
from vbkb.rules import reconcile_rule as rules

TODAY = date(2026, 12, 11)
TIME = datetime(2026, 12, 1, 8, 0)
PATTERN = r"^(?P<number>\d{4})\s+(?P<name>.*)$"
ROOT = {
    "Angebot": PurePath("srv", "Angebote"),
    "Projekt": PurePath("srv", "Projekte"),
    "Allgemein": PurePath("srv", "Allgemein"),
}
ARCHIVE_RULE = {
    "pattern": r"Archiv (?P<year>\d{4})",
    "depth": 1,
    "only_known": False,
    "starting_at_year": 0,
}
IMPORTANT = domain.Weight.IMPORTANT
HINT = domain.Weight.HINT
_IDS = itertools.count(1)


def source(kind, pattern=PATTERN, **fields):
    values = {name: entry.default for name, entry in registry.PARTS["source"].items()}
    values.update(type=kind, number_pattern=pattern, **fields)
    return values


def lock(kind, rel_path="", identifier=""):
    return {"type": kind, "rel_path": rel_path, "identifier": identifier}


SOURCES = (
    source("Angebot", order=0),
    source("Projekt", order=1, collection_folder=[ARCHIVE_RULE]),
    source("Allgemein", "", order=2, only_text=True),
)


def folder(rel_path, kind="Projekt", identifier=None, time=TIME):
    return rules.ServerFolder(
        type=kind,
        rel_path=rel_path,
        path=ROOT[kind] / PurePath(*rel_path.split("/")),
        identifier=identifier,
        time=time,
    )


def dossier(name, kind="Projekt", *, rel_path=None, dossier_id=None, identifier=None, **fields):
    """A dossier whose key and state match the server folder of the same name."""
    rel_path = name if rel_path is None else rel_path
    number = rel_path.split(" ")[0] if rel_path[:4].isdigit() else None
    path = str(ROOT[kind] / PurePath(*rel_path.split("/")))
    values = {
        "dossier_id": dossier_id or f"{next(_IDS):012x}",
        "number": number,
        "rel_path": rel_path,
        "path": path,
        "identifier": identifier,
        "state_number": number,
        "state_path": path,
    }
    values.update(fields)
    return rules.Dossier(type=kind, name=name, **values)


def unit(rel_path, content=True):
    return rules.FreeFolder(type="Allgemein", rel_path=rel_path, content=content)


def check(**parts):
    parts.setdefault("sources", SOURCES)
    return rules.check(rules.Stock(**parts), today=TODAY, word_according_to=wording.text)


def findings(hit, identifier=None):
    return [
        (t.finding.identifier, t.finding.type, t.finding.topic, t.finding.extra)
        for t in hit
        if identifier is None or t.finding.identifier == identifier
    ]


def identifiers(hit):
    return sorted({t.finding.identifier for t in hit})


# --- Catalog of the checks -------------------------------------------------------------------

SENTENCES = {
    "NL-01": (
        IMPORTANT,
        {"folder": "X"},
        "Zum Ordner X gibt es keine Akte — die Suche findet diesen Vorgang nicht.",
    ),
    "NL-02": (
        IMPORTANT,
        {"folder": "X", "dossiers": "A, B"},
        "Zum Ordner X gibt es zwei Akten (A, B) — Notizen können in der falschen stehen, die "
        "Übersicht zeigt nur eine.",
    ),
    "NL-03": (
        IMPORTANT,
        {"dossier": "A"},
        "Die Akte A hat keinen Ordner mehr auf dem Server — sie zeigt den zuletzt eingelesenen "
        "Stand.",
    ),
    "NL-04": (
        IMPORTANT,
        {"dossier": "A"},
        "Die Akte A steht als ausgeschlossen, der Ordner ist aber da und nicht gesperrt — ihr "
        "Inhalt fehlt im Gedächtnis.",
    ),
    "NL-05": (
        IMPORTANT,
        {"dossier": "A"},
        "Die Akte A nennt eine andere Nummer oder einen anderen Ordner als den auf dem Server — "
        "die Suche nach der richtigen Nummer kann sie verfehlen.",
    ),
    "NL-06": (
        IMPORTANT,
        {"folder": "X"},
        "Aus dem gesperrten Ordner X stehen Inhalte im Gedächtnis und sind durchsuchbar.",
    ),
    "NL-07": (
        IMPORTANT,
        {"folder": "X"},
        "Der Ordner X passt nicht zur Namensregel — er wird nicht eingelesen.",
    ),
    "NL-08": (
        IMPORTANT,
        {"num": "4711", "count": 2},
        "Zur Nummer 4711 gibt es 2 Ordner — eine Anforderung dieser Nummer ist nicht eindeutig.",
    ),
    "NL-09": (
        IMPORTANT,
        {"dossier": "A"},
        "Die Akte A hat keinen lesbaren Schlüssel — sie kann keinem Ordner zugeordnet werden, es "
        "droht eine zweite Akte.",
    ),
    "NL-11": (
        HINT,
        {"folder": "X"},
        "Die Fehlermeldung zu X steht noch, den Ordner gibt es nicht mehr — sie kann weg.",
    ),
    "NL-12": (
        IMPORTANT,
        {"folder": "X"},
        "Der Ordner X trägt ein unmögliches Datum — das Einlesen kann daran ganz scheitern.",
    ),
    "NL-13": (
        HINT,
        {"dossier": "A", "row": "R"},
        "In der Akte A ist die Dokumentreihe R nur gezählt, nicht gelesen — bei Plänen und Bildern "
        "gewollt, bei Briefen fehlt ihr Text in der Suche.",
    ),
    "NL-17": (
        HINT,
        {"folder": "X", "types": "Angebot, Projekt"},
        "Den Ordner X gibt es in zwei Bereichen (Angebot, Projekt) — er wird bei jeder Runde "
        "unnötig gelesen.",
    ),
    "NL-18": (
        IMPORTANT,
        {"dossier": "A", "archive": "Z"},
        "In der Akte A kann ein Dokument aus Z den Text eines anderen zeigen.",
    ),
    "NL-19": (
        IMPORTANT,
        {"dossier": "A", "archive": "Z"},
        "Der Inhalt von Z fehlt in der Akte A — die gepackte Datei war beim Einlesen nicht lesbar.",
    ),
    "NL-20": (
        IMPORTANT,
        {"dossier": "A"},
        "Zu den Inhalten von A im Gedächtnis gibt es auf dem Server keinen freigegebenen Ordner "
        "mehr — sie sind weiter durchsuchbar.",
    ),
}


def test_catalog_has_sixteen_checks_without_10_14_15_16():
    assert set(rules.CATALOG) == set(SENTENCES)
    for free in ("NL-10", "NL-14", "NL-15", "NL-16"):
        assert free not in rules.CATALOG


@pytest.mark.parametrize("identifier", sorted(SENTENCES))
def test_weight_and_sentence_character_by_character(identifier):
    weight, values, sentence = SENTENCES[identifier]
    entry = rules.CATALOG[identifier]
    assert entry.weight is weight
    assert wording.text(f"reconcile.sentence.{entry.name}", **values) == sentence


def test_sentences_and_extras_without_internal_names():
    for key, template in wording.de.TEXTS.items():
        if key.startswith("reconcile."):
            assert "`" not in template, key
            assert not any(
                e in template.replace("{rel_path}", "") for e in (".json", ".md", ".jsonl", "_")
            ), key


def test_every_hit_carries_weight_sentence_and_today():
    hit = check(folder=[folder("Allerlei")])
    (one,) = hit
    assert one.finding.weight is IMPORTANT
    assert one.finding.since == TODAY
    assert one.sentence == (
        "Der Ordner Allerlei passt nicht zur Namensregel — er wird nicht eingelesen."
    )


def test_important_before_hints_within_that_by_identifier():
    hit = check(
        folder=[folder("4711 Halle", "Angebot"), folder("4711 Halle"), folder("Allerlei")],
        dossiers=[dossier("4711 Halle", "Angebot"), dossier("4711 Halle")],
        failures=[rules.Failed(folder_name="4790 Weg", type="Projekt")],
    )
    assert [t.finding.identifier for t in hit] == ["NL-07", "NL-11", "NL-17"]


# --- Server folders ------------------------------------------------------------------------------


def test_a3_folder_without_number_only_nl07():
    hit = check(folder=[folder("Allerlei")])
    assert findings(hit) == [("NL-07", "Projekt", "Allerlei", "")]


def test_a3_without_number_as_general_is_no_hit():
    sources = (source("Projekt", without_number="general"),)
    assert check(sources=sources, folder=[folder("Allerlei")]) == ()


def test_a4_number_twice_names_both_folders_and_the_count():
    hit = check(
        folder=[folder("4711 Halle"), folder("4711 Halle Kopie")],
        dossiers=[dossier("4711 Halle"), dossier("4711 Halle Kopie")],
    )
    assert findings(hit) == [("NL-08", "Projekt", "4711", "4711 Halle, 4711 Halle Kopie")]
    assert hit[0].sentence.startswith("Zur Nummer 4711 gibt es 2 Ordner — ")


def test_a5_impossible_folder_date_only_this_folder():
    hit = check(
        folder=[folder("4711 Halle", time=datetime(1969, 12, 31, 23, 0)), folder("4712 Lager")],
        dossiers=[dossier("4711 Halle"), dossier("4712 Lager")],
    )
    assert findings(hit) == [("NL-12", "Projekt", "4711 Halle", "")]


def test_a6_folder_in_two_areas():
    hit = check(
        folder=[folder("4711 Halle", "Angebot"), folder("4711 Halle")],
        dossiers=[dossier("4711 Halle", "Angebot"), dossier("4711 Halle")],
    )
    assert findings(hit) == [("NL-17", "Angebot", "4711 Halle", "Angebot, Projekt")]
    assert hit[0].finding.weight is HINT


def test_a10_server_folder_gone_the_dossier_reports_nl03():
    hit = check(
        folder=[folder("4712 Lager")], dossiers=[dossier("4711 Halle"), dossier("4712 Lager")]
    )
    assert findings(hit) == [("NL-03", "Projekt", "4711 Halle", "")]


def test_unchecked_type_gets_no_hit_at_all():
    """At the rule: never hits from a failure."""
    hit = check(
        folder=[folder("Allerlei", "Angebot")],
        dossiers=[dossier("4711 Halle", "Angebot")],
        units=[unit("Fehlt")],
        not_check=frozenset({"Angebot", "Allgemein"}),
    )
    assert hit == ()


# --- Pure computation ---------------------------------------------------------------------------


def test_checks_without_disk_and_network_access(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("Zugriff auf Platte oder Netz in einer Prüfung")

    for module, name in (
        (builtins, "open"),
        (os, "scandir"),
        (os, "stat"),
        (os, "listdir"),
        (os, "lstat"),
    ):
        monkeypatch.setattr(module, name, forbidden)
    hit = check(
        folder=[folder("Allerlei"), folder("4713 Lager"), folder("Da", "Allgemein")],
        dossiers=[dossier("4711 Halle")],
        units=[unit("Fehlt")],
        blocklist=[lock("Projekt", "4799 Zu")],
    )
    assert identifiers(hit) == ["NL-01", "NL-03", "NL-07", "NL-20"]


# --- Dossiers against folders ------------------------------------------------------------------


def test_a11_folder_without_dossier_and_probably_renamed():
    hit = check(
        folder=[folder("4713 Lager"), folder("4711 Halle Ost")],
        dossiers=[dossier("4711 Halle")],
    )
    assert findings(hit) == [
        ("NL-01", "Projekt", "4713 Lager", ""),
        ("NL-01", "Projekt", "4711 Halle Ost", "wohl umbenannt aus 4711 Halle"),
        ("NL-03", "Projekt", "4711 Halle", "wohl umbenannt in 4711 Halle Ost"),
    ]


def test_a12_second_dossier_of_the_same_number_for_one_folder():
    hit = check(
        folder=[folder("4711 Halle")],
        dossiers=[dossier("4711 Halle"), dossier("4711 Halle alt")],
    )
    assert findings(hit) == [("NL-02", "Projekt", "4711 Halle", "4711 Halle, 4711 Halle alt")]


def test_a12_same_dossier_id_in_two_folders_without_server_folder():
    hit = check(
        folder=[folder("4712 Lager")],
        dossiers=[
            dossier("4712 Lager"),
            dossier("4711 Halle", dossier_id="00000000abcd"),
            dossier("4711 Halle Kopie", rel_path="4711 Halle", dossier_id="00000000abcd"),
        ],
    )
    assert findings(hit) == [("NL-02", "Projekt", "4711 Halle", "4711 Halle, 4711 Halle Kopie")]


def test_a13_dossier_without_folder_excluded_is_intended():
    hit = check(
        dossiers=[
            dossier("4711 Halle"),
            dossier("4712 Lager", excluded=date(2026, 12, 1)),
            dossier("4713 Hof", folder_delete=date(2026, 12, 2)),
        ]
    )
    assert findings(hit) == [
        ("NL-03", "Projekt", "4711 Halle", ""),
        ("NL-03", "Projekt", "4713 Hof", ""),
    ]


def test_a14_note_although_folder_exists():
    hit = check(
        folder=[folder("4711 Halle"), folder("4712 Lager"), folder("4713 Hof"), folder("4714 Zu")],
        dossiers=[
            dossier("4711 Halle", excluded=date(2026, 12, 7)),
            dossier("4712 Lager", folder_delete=date(2026, 12, 8)),
            dossier("4713 Hof"),
            dossier("4714 Zu", excluded=date(2026, 12, 9)),
        ],
        blocklist=[lock("Projekt", "4714 Zu")],
    )
    assert findings(hit) == [
        ("NL-04", "Projekt", "4711 Halle", "ausgeschlossen am 2026-12-07"),
        ("NL-04", "Projekt", "4712 Lager", "Ordner gelöscht am 2026-12-08"),
    ]


def test_a15_number_or_path_differs():
    other_path = str(PurePath("old", "Projekte", "4712 Lager"))
    hit = check(
        folder=[folder("4711 Halle"), folder("4712 Lager"), folder("4713 Hof")],
        dossiers=[
            dossier("4711 Halle", number="4710"),
            dossier("4712 Lager", state_path=other_path),
            dossier("4713 Hof"),
        ],
    )
    path = str(ROOT["Projekt"] / "4712 Lager")
    assert findings(hit) == [
        ("NL-05", "Projekt", "4711 Halle", "Nummer der Akte 4710, laut Ordner 4711"),
        ("NL-05", "Projekt", "4712 Lager", f"Ordner der Akte {other_path}, laut Server {path}"),
    ]


def test_a15_renamed_folder_found_via_the_identifier():
    hit = check(
        folder=[folder("4711 Halle Ost", identifier="77")],
        dossiers=[dossier("4711 Halle", identifier="77")],
    )
    ((identifier, _, topic, extra),) = findings(hit)
    assert (identifier, topic) == ("NL-05", "4711 Halle")
    assert "Ordner der Akte 4711 Halle, laut Server 4711 Halle Ost" in extra
    assert "Name der Akte 4711 Halle, laut Ordner 4711 Halle Ost" in extra


def test_a16_dossier_folder_copied_by_hand():
    hit = check(
        folder=[folder("4711 Halle", identifier="77")],
        dossiers=[
            dossier("4711 Halle", dossier_id="0000000000aa", identifier="77"),
            dossier(
                "4711 Halle Kopie",
                rel_path="4711 Halle",
                dossier_id="0000000000aa",
                identifier="77",
            ),
        ],
    )
    assert findings(hit) == [("NL-02", "Projekt", "4711 Halle", "4711 Halle, 4711 Halle Kopie")]


def test_a17_number_change_is_no_copy():
    hit = check(
        folder=[folder("6406 Halle", identifier="77")],
        dossiers=[dossier("6405 Halle", identifier="77"), dossier("6406 Halle", identifier="77")],
    )
    assert findings(hit) == [("NL-03", "Projekt", "6405 Halle", "")]


def test_a18_dossier_name_differs_from_the_folder_name():
    hit = check(
        folder=[folder("3918 Musterstadt")],
        dossiers=[dossier("3918 Mustrstadt", rel_path="3918 Musterstadt")],
    )
    assert findings(hit) == [
        (
            "NL-05",
            "Projekt",
            "3918 Mustrstadt",
            "Name der Akte 3918 Mustrstadt, laut Ordner 3918 Musterstadt",
        )
    ]


def test_a19_bracket_suffix_with_the_collection_folder_is_no_hit():
    hit = check(
        folder=[folder("Archiv 2022"), folder("Archiv 2022/4711 Halle")],
        dossiers=[dossier("4711 Halle (Archiv 2022)", rel_path="Archiv 2022/4711 Halle")],
    )
    assert hit == ()


def test_a20_key_missing_or_unreadable():
    state = rules.KeyState
    hit = check(
        folder=[folder("4711 Halle"), folder("4712 Lager"), folder("4713 Hof")],
        dossiers=[
            rules.Dossier(type="Projekt", name="4711 Halle", key=state.MISSING),
            rules.Dossier(
                type="Projekt", name="4712 Lager", key=state.UNREADABLE, reason="kein JSON"
            ),
            rules.Dossier(type="Projekt", name="4713 Hof", key=state.NOT_OPENED, reason="locked"),
        ],
    )
    assert findings(hit) == [
        ("NL-09", "Projekt", "4711 Halle", "Schlüssel fehlt"),
        ("NL-09", "Projekt", "4712 Lager", "unlesbar (kein JSON)"),
    ]


def test_a21_error_message_for_a_folder_that_no_longer_exists():
    failures = [
        rules.Failed(folder_name="4790 Weg", type="Projekt"),
        rules.Failed(folder_name="4711 Halle", type="Projekt"),
    ]
    hit = check(folder=[folder("4711 Halle")], dossiers=[dossier("4711 Halle")], failures=failures)
    assert findings(hit) == [("NL-11", "Projekt", "4790 Weg", "")]
    assert hit[0].finding.weight is HINT


def test_a21_without_readable_ledger_or_without_type_on_failure_no_nl11():
    assert check(failures=None) == ()
    without_type = [rules.Failed(folder_name="4790 Weg")]
    assert findings(check(failures=without_type)) == [("NL-11", "", "4790 Weg", "")]
    assert check(failures=without_type, not_check=frozenset({"Angebot"})) == ()


def test_a23_renamed_only_in_case():
    hit = check(folder=[folder("4711 Halle")], dossiers=[dossier("4711 halle")])
    assert findings(hit, "NL-03") == [
        ("NL-03", "Projekt", "4711 halle", "gleich bis auf Groß/Klein: 4711 Halle")
    ]


def test_a23_with_a_second_dossier_nl02_instead_of_nl03():
    hit = check(
        folder=[folder("4711 Halle")],
        dossiers=[dossier("4711 halle"), dossier("4711 Halle (Projekte)", rel_path="4711 Halle")],
    )
    assert findings(hit) == [
        ("NL-02", "Projekt", "4711 Halle", "4711 Halle (Projekte), 4711 halle")
    ]


# --- Locked folders and free folders -------------------------------------------------------------


def test_a25_content_despite_block():
    hit = check(
        folder=[
            folder("4720 Geheim"),
            folder("4721 Neu benannt", identifier="99"),
            folder("4722 Alt"),
            folder("Vorlagen", "Allgemein"),
            folder("Formulare", "Allgemein"),
        ],
        dossiers=[
            dossier("4720 Geheim"),
            dossier("4721 Alt benannt", identifier="99"),
            dossier("4722 Alt", excluded=date(2026, 12, 1)),
        ],
        units=[unit("Vorlagen"), unit("Formulare")],
        blocklist=[
            lock("Projekt", "4720 Geheim"),
            lock("Projekt", identifier="99"),
            lock("Projekt", "4722 Alt"),
            lock("Allgemein", "Vorlagen"),
        ],
    )
    assert findings(hit, "NL-06") == [
        ("NL-06", "Projekt", "4720 Geheim", ""),
        ("NL-06", "Projekt", "4721 Neu benannt", ""),
        ("NL-06", "Allgemein", "Vorlagen", ""),
    ]
    assert identifiers(hit) == ["NL-06", "NL-20"]


def test_a26_free_folder_without_released_folder():
    hit = check(
        folder=[
            folder("Vorlagen", "Allgemein"),
            folder("Ablage", "Allgemein"),
            folder("Da", "Allgemein"),
        ],
        units=[
            unit("Fehlt"),
            unit("Vorlagen"),
            unit("Ablage/Alt"),
            unit("Leer", content=False),
            unit("Da"),
        ],
        blocklist=[lock("Allgemein", "Vorlagen"), lock("Allgemein", "Ablage")],
    )
    assert findings(hit, "NL-20") == [
        ("NL-20", "Allgemein", "Fehlt", ""),
        ("NL-20", "Allgemein", "Vorlagen", ""),
        ("NL-20", "Allgemein", "Ablage", ""),
    ]


def test_a26_collection_folder_unreadable_no_nl20():
    hit = check(units=[unit("Fehlt")], not_check=frozenset({"Allgemein"}))
    assert hit == ()


def test_a27_full_path_and_topmost_uncovered_folder():
    hit = check(
        folder=[
            folder("Archiv 2021", "Allgemein"),
            folder("Archiv 2021/Vorlagen", "Allgemein"),
            folder("Archiv 2022", "Allgemein"),
        ],
        units=[
            unit("Archiv 2022/Vorlagen"),
            unit("Archiv 2020/Vorlagen"),
            unit("Archiv 2020/Muster"),
            unit("Archiv 2021/Vorlagen"),
        ],
    )
    assert findings(hit) == [
        ("NL-20", "Allgemein", "Archiv 2022/Vorlagen", ""),
        ("NL-20", "Allgemein", "Archiv 2020", ""),
    ]


# --- From the manifest ---------------------------------------------------------------------------


def test_a28_document_series_without_text():
    rows = (
        rules.Row(folder="Pläne", pattern="plan_#.pdf", without_text=True),
        rules.Row(folder="Briefe", pattern="brief_#.pdf", without_text=False),
    )
    hit = check(folder=[folder("4711 Halle")], dossiers=[dossier("4711 Halle", rows=rows)])
    assert findings(hit) == [("NL-13", "Projekt", "4711 Halle", "Pläne › plan_#.pdf")]
    assert hit[0].sentence.startswith(
        "In der Akte 4711 Halle ist die Dokumentreihe Pläne › plan_#.pdf nur gezählt"
    )


def test_a31_archive_with_duplicate_entry():
    archives = (
        rules.Archive(name="Unterlagen.zip", entries=("a.pdf", "b/a.pdf", "a.pdf")),
        rules.Archive(name="Sauber.zip", entries=("a.pdf", "b.pdf")),
    )
    hit = check(folder=[folder("4711 Halle")], dossiers=[dossier("4711 Halle", archives=archives)])
    assert findings(hit) == [("NL-18", "Projekt", "4711 Halle", "Unterlagen.zip")]


def test_a32_archive_unreadable():
    archives = (
        rules.Archive(name="Kaputt.zip", entries=(), readable=False),
        rules.Archive(name="Teils.zip", entries=("a.pdf", "kaputt.pdf")),
    )
    hit = check(folder=[folder("4711 Halle")], dossiers=[dossier("4711 Halle", archives=archives)])
    assert findings(hit) == [("NL-19", "Projekt", "4711 Halle", "Kaputt.zip")]
    assert hit[0].sentence.startswith("Der Inhalt von Kaputt.zip fehlt in der Akte 4711 Halle")
