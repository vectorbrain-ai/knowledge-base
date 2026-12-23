"""Tests of `tasks.document_ai`: keywords and facts per document.

The AI is a test connector that answers from the checksums in the job or returns a given answer.
"""

import dataclasses
import json
import logging
import re
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import checksum, clock
from vbkb.config import settings
from vbkb.render import ai_jobs
from vbkb.render.wording import de as wording_de
from vbkb.render.wording import en as wording_en
from vbkb.render.wording import en_gb as wording_en_gb
from vbkb.render.wording import es as wording_es
from vbkb.rules import change
from vbkb.storage import (
    ai_cache,
    ai_ledger,
    dossier_parts,
    dossier_sheets,
    human_task,
    ledger,
    manifest,
    text_cache,
)
from vbkb.tasks import document_ai, dossier_assignment, task_list

TYPE = "Projekt"
CHANGE = datetime(2026, 11, 20, 9, 0)
WAS_READ = datetime(2026, 11, 23, 22, 0)
NIGHT = datetime(2026, 11, 23, 23, 0)
RUN = "ki_runde-20261123T230000-abcdef"
RUN_2 = "ki_runde-20261124T230000-abcdef"
LOCATION = "location"
# German values as in the config of a German company, set explicitly (the defaults in the
# register are English).
GERMAN_MONTHS = (
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
)
GERMAN_KEYWORDS = ("Frist", "Termin", "Summe", "Betrag", "Datum")
GERMAN_DATES = tuple(wording_de.DEFAULTS["features.facts.date_patterns"])
ENGLISH_DATES = tuple(wording_en.DEFAULTS["features.facts.date_patterns"])
ENGLISH_MONTHS = tuple(wording_en.DEFAULTS["features.facts.months"])
BRITISH_DATES = tuple(wording_en_gb.DEFAULTS["features.facts.date_patterns"])
BRITISH_MONTHS = tuple(wording_en_gb.DEFAULTS["features.facts.months"])
SPANISH_DATES = tuple(wording_es.DEFAULTS["features.facts.date_patterns"])
SPANISH_MONTHS = tuple(wording_es.DEFAULTS["features.facts.months"])
VALUES = document_ai.Values(
    location=LOCATION, date_patterns=GERMAN_DATES, months=GERMAN_MONTHS, keywords=GERMAN_KEYWORDS
)
CATEGORY = domain.AiCategory.MAINTENANCE
ERROR_TYPE = domain.AiErrorType
TOTAL = re.compile(r"Checksum: ([0-9a-f]{64})")
DEEP_SCAN = "2026-11-22T02:00:00"


def _total(text: str) -> str:
    return checksum.from_bytes(text.encode("utf-8"))


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(NIGHT)
    posed.insert(monkeypatch, clock)
    return posed


# --- AI -----------------------------------------------------------------------------------------

Responder = Callable[[str], domain.AiAnswer]


def totals(job: str) -> list[str]:
    return TOTAL.findall(job)


def answer(value: Any) -> domain.AiAnswer:
    return domain.AiAnswer(text=json.dumps(value, ensure_ascii=False))


def regular(
    keywords: list[str] | None = None,
    facts: dict[str, Any] | None = None,
    *,
    without: set[str] = frozenset(),
) -> Responder:
    """Answers per checksum of the job with what the job asks for (except `without`)."""

    def answers(job: str) -> domain.AiAnswer:
        if "# Read amounts" in job:
            return answer({s: {"amounts": []} for s in totals(job) if s not in without})
        result = {}
        for total in totals(job):
            if total in without:
                continue
            entry: dict[str, Any] = {}
            if "## Keywords" in job:
                entry["keywords"] = list(keywords or ["Lieferung", "Montage"])
            if "## Facts" in job:
                entry["facts"] = dict(facts or {"document_type": "Vertrag"})
            result[total] = entry
        return answer(result)

    return answers


def error(kind: domain.AiErrorType) -> Responder:
    return lambda _job: domain.AiAnswer(error_type=kind, reason=f"preset: {kind}")


def text(raw: str) -> Responder:
    return lambda _job: domain.AiAnswer(text=raw)


class World:
    """Memory, work folder and ledger with cases, manifests, dossiers and texts."""

    def __init__(self, root: Path, fake_clock: FakeClock) -> None:
        self.fake_clock = fake_clock
        self.locations = test_locations.fresh_locations(root, example=False, config={})
        self.round = settings.for_round(settings.start(self.locations.config))
        self.book = ledger.open_ledger(self.round.start.log_folder)
        self.files: dict[str, dict[str, dict[str, Any]]] = {}
        self.jobs: list[str] = []
        self.answers: list[Responder] = []
        self.standard: Responder = regular()

    @property
    def work_dir(self) -> Path:
        return self.round.start.work_dir

    def dossier_id(self, number: int) -> str:
        return f"{number:012x}"

    def folder(self, number: int = 4711) -> Path:
        return dossier_assignment.dossier_folder(self.round, TYPE, f"{number} Vorgang")

    def dossier(self, number: int = 4711, *, deep_scan: bool = True, state: bool = True) -> None:
        folder = self.folder(number)
        folder.mkdir(parents=True)
        if state:
            new = dossier_parts.new_state(
                self.round, kind=TYPE, num=str(number), name="Vorgang", folder_path=folder
            )
            if deep_scan:
                new["deep_scan_state"] = DEEP_SCAN
            dossier_parts.state_create(folder, new)
        self.files.setdefault(str(number), {})
        self.manifest_write(number)

    def file(
        self,
        rel_path: str,
        content: str | None = "Text",
        *,
        number: int = 4711,
        full: str | None = None,
        total: str | None = None,
        date: datetime = CHANGE,
        entry: dict[str, Any] | None = None,
        **line: Any,
    ) -> str:
        """A file of the case; `inhalt` the beginning (`None` = no entry), `voll` the full text of
        the deep scan."""
        total = total or _total(f"{rel_path}/{content}/{full}")
        for depth, value in ((text_cache.BEGINNING, content), (text_cache.FULL, full)):
            if value is not None:
                text_cache.store(
                    self.work_dir,
                    depth,
                    total,
                    text_cache.Entry(
                        kind="txt",
                        text_source="plain_text",
                        text=value,
                        truncated=False,
                        **(entry or {}),
                    ),
                )
        self.files[str(number)][rel_path] = {"total": total, "date": date, **line}
        self.manifest_write(number)
        return total

    def manifest_write(self, number: int = 4711) -> None:
        files = tuple(
            domain.ManifestEntry(
                rel_path=rel_path,
                name=rel_path.rsplit("/", 1)[-1],
                extension=rel_path.rsplit(".", 1)[-1],
                date=values["date"],
                size=10,
                checksum=values["total"],
                kind="txt",
                **{k: v for k, v in values.items() if k not in ("total", "date")},
            )
            for rel_path, values in self.files[str(number)].items()
        )
        header = manifest.Header(
            dossier_id=self.dossier_id(number),
            dossier=f"{number} Vorgang",
            type=TYPE,
            number=str(number),
            folder_name=f"{number}_Vorgang",
            folder_path=Path("P:/Vorgaenge") / f"{number}_Vorgang",
            folder_time=CHANGE,
            was_read=WAS_READ,
            rating=change.rating(self.round.value),
        )
        manifest.write(self.work_dir, manifest.Manifest(header=header, files=files))

    def notes(self, text_: str, number: int = 4711) -> None:
        (self.folder(number) / human_task.NOTES).write_text(text_, encoding="utf-8")

    def connector(self) -> domain.AiConnector:
        def launch(_settings, job: domain.AiJob) -> domain.AiAnswer:
            self.jobs.append(job.text)
            responder = self.answers.pop(0) if self.answers else self.standard
            return responder(job.text)

        return dataclasses.replace(connector_example.connector(), launch=launch)

    def run(
        self,
        *answers: Responder,
        number: int = 4711,
        run: str = RUN,
        values: document_ai.Values = VALUES,
        keywords: bool = True,
        facts: bool = True,
        **more: Any,
    ) -> document_ai.Result:
        self.answers = list(answers)
        return document_ai.edit(
            self.round,
            self.book,
            self.connector(),
            dossier_id=self.dossier_id(number),
            category=CATEGORY,
            run=run,
            names=lambda _: f"{number} Vorgang",
            values=values,
            keywords=keywords,
            facts=facts,
            **more,
        )

    def keywords(self) -> dict[str, ai_cache.Keywords]:
        return ai_cache.keywords_load(self.book)

    def facts(self) -> dict[str, ai_cache.Facts]:
        return ai_cache.facts_load(self.book)

    def attempts(self) -> list[domain.Attempt]:
        return ledger.attempts(self.book, types=[domain.AttemptType.AI])

    def index(self, number: int = 4711) -> Path:
        return self.folder(number) / dossier_sheets.DOCUMENT_INDEX

    def web_page(self, number: int = 4711) -> Path:
        return self.folder(number) / dossier_sheets.WEB_PAGE


@pytest.fixture
def world(tmp_path: Path, fake_clock: FakeClock):
    built = World(tmp_path, fake_clock)
    yield built
    ledger.close(built.book)


# --- Dates in the text ---------------------------------------------------------------------------


def test_find_date_forms():
    text = "am 27.06.2025, sonst 2025-06-28 oder 3. Juli 2025 und 1.7.25; Norm 1045-2."
    assert document_ai.find_data(text, GERMAN_MONTHS, GERMAN_DATES) == (
        date(2025, 6, 27),
        date(2025, 6, 28),
        date(2025, 7, 3),
        date(2025, 7, 1),
    )
    assert document_ai.find_data("Teil 1045-2 nach Blatt 3", GERMAN_MONTHS, GERMAN_DATES) == ()


def test_find_date_years_and_overlap():
    assert document_ai.find_data("01.02.1985 und 01.02.2050", GERMAN_MONTHS, GERMAN_DATES) == ()
    assert document_ai.find_data(
        "27.06.2025 und nochmal 27.06.2025, 2025-06-27", GERMAN_MONTHS, GERMAN_DATES
    ) == (date(2025, 6, 27),)
    assert document_ai.find_data("31.02.2025", GERMAN_MONTHS, GERMAN_DATES) == ()


def test_two_digit_years_in_the_century_of_the_range():
    """A two-digit year lies in the century that falls into the range;
    what lies in none is dropped."""
    assert document_ai.find_data("1.2.98", GERMAN_MONTHS, GERMAN_DATES) == (date(1998, 2, 1),)
    assert document_ai.find_data("1.2.25", GERMAN_MONTHS, GERMAN_DATES) == (date(2025, 2, 1),)
    assert document_ai.find_data("1.2.60", GERMAN_MONTHS, GERMAN_DATES) == ()
    assert document_ai.find_data("1.2.85", GERMAN_MONTHS, GERMAN_DATES) == ()


def test_year_range_configurable_in_the_values():
    values = document_ai.Values(
        location=LOCATION, date_patterns=GERMAN_DATES, year_from=1980, year_until=2030
    )
    assert document_ai.find_data(
        "1.2.85", GERMAN_MONTHS, GERMAN_DATES, year_from=1980, year_until=2030
    ) == (date(1985, 2, 1),)
    assert (
        document_ai.find_data(
            "1.2.35 und 01.02.2035", GERMAN_MONTHS, GERMAN_DATES, year_from=1980, year_until=2030
        )
        == ()
    )
    text = "1.2.85, 1.2.25 und 1.2.35"
    find = document_ai.marks(text, values=values, read_day=None, change=None)
    assert find.allowed == {date(1985, 2, 1), date(2025, 2, 1)}
    default = document_ai.Values(location=LOCATION, date_patterns=GERMAN_DATES)
    assert (default.year_from, default.year_until) == (1990, 2049)


def test_months_from_the_config():
    english = (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    )
    assert document_ai.find_data("3. Juli 2025 und 4. Jul. 2025", GERMAN_MONTHS, GERMAN_DATES) == (
        date(2025, 7, 3),
        date(2025, 7, 4),
    )
    assert document_ai.find_data("3 July 2025", english, ENGLISH_DATES) == (date(2025, 7, 3),)
    assert document_ai.find_data("3 July 2025", GERMAN_MONTHS, GERMAN_DATES) == ()
    assert document_ai.find_data("3. Juli 2025", english, ENGLISH_DATES) == ()


def test_find_month_forms():
    text = "ab Mai 2025, bis 12/2025, Stand 03.2026 und Jan. 2027"
    assert document_ai.find_months(text, GERMAN_MONTHS, GERMAN_DATES) == (
        (2025, 5),
        (2025, 12),
        (2026, 3),
        (2027, 1),
    )
    assert (
        document_ai.find_months(
            "13/2025, 00.2025, Mai 1985 und 05/2050", GERMAN_MONTHS, GERMAN_DATES
        )
        == ()
    )
    assert document_ai.find_months(
        "Mai 1985", GERMAN_MONTHS, GERMAN_DATES, year_from=1980, year_until=2030
    ) == ((1985, 5),)


def test_whole_day_is_not_a_month_statement_of_its_own():
    text = "am 15.03.2026, am 1.4.2026, am 3. Juli 2025, 2025-08-01"
    assert document_ai.find_months(text, GERMAN_MONTHS, GERMAN_DATES) == ()


def test_marks_prove_months_also_from_whole_days():
    marks = document_ai.marks(
        "ab Mai 2025, Termin 15.03.2026", values=VALUES, read_day=None, change=None
    )
    assert marks.months == {(2025, 5), (2026, 3)}
    assert marks.allowed == {date(2026, 3, 15)}
    # A date field does not prove its month either.
    field = document_ai.marks(
        "Stand 23.11.2026", values=VALUES, read_day=date(2026, 11, 23), change=date(2025, 1, 1)
    )
    assert not field.allowed and not field.months


def test_excerpt_beginning_snippets_end():
    values = document_ai.Values(
        location=LOCATION,
        date_patterns=GERMAN_DATES,
        keywords=GERMAN_KEYWORDS,
        beginning_char=50,
        window_char=10,
        excerpt_max_char=60,
        end_char=20,
    )
    short = "kurz " * 20
    assert document_ai.extract(short, values) == short
    long = "A" * 50 + "x" * 200 + "Frist bis morgen" + "y" * 300 + "Summe 100" + "z" * 300
    long += "E" * 20
    extract = document_ai.extract(long, values)
    assert extract.startswith("A" * 50) and extract.endswith("E" * 20)
    assert "xFrist bis" in extract and "Summe 100" in extract
    assert "x" * 11 not in extract  # only the window around the keyword
    assert len(extract) <= values.extract_at_most
    very_long = "Frist " * 5000
    assert len(document_ai.extract(very_long, values)) <= values.extract_at_most


def test_date_field_only_near_the_reading_day():
    marks = document_ai.marks(
        "Stand 23.11.2026, Termin 01.12.2025",
        values=VALUES,
        read_day=date(2026, 11, 23),
        change=date(2025, 11, 1),
    )
    assert marks.allowed == {date(2025, 12, 1)}
    assert marks.date_fields == (date(2026, 11, 23),)
    # If the file is as young as the date, it is a real date.
    young = document_ai.marks(
        "Stand 23.11.2026", values=VALUES, read_day=date(2026, 11, 23), change=date(2026, 11, 23)
    )
    assert young.allowed == {date(2026, 11, 23)} and not young.date_fields


def test_date_field_without_reading_day_is_not_checked():
    marks = document_ai.marks(
        "Stand 23.11.2026", values=VALUES, read_day=None, change=date(2025, 1, 1)
    )
    assert marks.allowed == {date(2026, 11, 23)} and not marks.date_fields


def test_time_series_only_first_and_last():
    text_ = " ".join(f"{day:02d}.03.2025" for day in range(1, 21))
    marks = document_ai.marks(text_, values=VALUES, read_day=None, change=None)
    assert marks.timeline == (date(2025, 3, 1), date(2025, 3, 20))
    assert marks.allowed == {date(2025, 3, 1), date(2025, 3, 20)}
    few = document_ai.marks("01.03.2025 02.03.2025", values=VALUES, read_day=None, change=None)
    assert few.timeline is None and len(few.allowed) == 2


# --- Check the answer ----------------------------------------------------------------------------

LISTS = ai_jobs.Lists(
    appointment_types=("Lieferung", "Abnahme"),
    roles=("Auftraggeber",),
    document_type=("Vertrag", "eigenes Angebot"),
    amount_type=("Angebotssumme",),
)
WITH_LISTS = document_ai.Values(location=LOCATION, date_patterns=GERMAN_DATES, lists=LISTS)


def _check(
    value: Any,
    allowed: set[date],
    note: bool = False,
    months: set[tuple[int, int]] = frozenset(),
) -> tuple[dict, int]:
    counter = document_ai._Counter()
    result = document_ai.facts_check(
        value,
        values=WITH_LISTS,
        allowed=frozenset(allowed),
        months=frozenset(months),
        note=note,
        counter=counter,
    )
    return result, counter.discard


def test_month_date_only_with_a_proven_month():
    value = {"appointments": [{"type": "Lieferung", "from": "2025-05", "until": "2025-06"}]}
    facts, discard = _check(value, set(), months={(2025, 5), (2025, 6)})
    assert [(t["from"], t["until"]) for t in facts["appointments"]] == [("2025-05", "2025-06")]
    assert discard == 0
    facts, discard = _check(value, set(), months={(2025, 5)})
    assert facts["appointments"] == [] and discard == 1
    facts, discard = _check(
        {"appointments": [{"type": "Lieferung", "from": "2025-13"}]}, set(), months={(2025, 5)}
    )
    assert facts["appointments"] == [] and discard == 1


def test_document_date_stays_a_whole_day():
    facts, discard = _check({"document_date": "2025-05"}, set(), months={(2025, 5)})
    assert facts["document_date"] == "" and discard == 1


def test_revocation_appointment_with_month_date():
    facts, discard = _check(
        {
            "revokes": [
                {"group": "appointment", "type": "Lieferung", "value": "2025-05"},
                {"group": "appointment", "type": "Lieferung", "value": "2025-07"},
            ]
        },
        set(),
        note=True,
        months={(2025, 5)},
    )
    assert facts["revokes"] == [{"group": "appointment", "type": "Lieferung", "value": "2025-05"}]
    assert discard == 1


def test_foreign_and_unknown_mark_discarded():
    own = {date(2026, 12, 1)}
    facts, discard = _check(
        {
            "appointments": [
                {"type": "Lieferung", "from": "2026-12-01"},
                {"type": "Abnahme", "from": "2026-12-24"},  # from another document
                {"type": "Abnahme", "from": "2027-01-15"},  # nowhere
            ]
        },
        own,
    )
    assert [t["from"] for t in facts["appointments"]] == ["2026-12-01"]
    assert discard == 2


def test_valid_mark_and_self_written_date():
    facts, discard = _check(
        {
            "document_date": "01.12.2026",
            "appointments": [{"type": "Lieferung", "from": "2026-12-01", "change": "yes"}],
        },
        {date(2026, 12, 1)},
    )
    assert facts["document_date"] == "" and discard == 1
    [appointment] = facts["appointments"]
    assert appointment["from"] == "2026-12-01" and appointment["change"] == "yes"


def test_term_outside_the_list_is_dropped():
    facts, discard = _check(
        {
            "document_type": "Erfundenes",
            "appointments": [{"type": "Erfunden", "from": "2026-12-01"}],
            "parties": [
                {"role": "Erfundene Rolle", "name": "X GmbH"},
                {"role": "auftraggeber", "name": "Y AG"},
            ],
            "amounts": [{"type": "Phantasie", "value": "5 €"}],
            "numbers": [{"type": "frei erfunden", "value": "N-7"}],
        },
        {date(2026, 12, 1)},
    )
    assert facts["document_type"] == "" and facts["appointments"] == []
    assert facts["parties"] == [{"role": "Auftraggeber", "name": "Y AG", "postal_address": ""}]
    assert facts["amounts"] == []
    assert facts["numbers"] == [{"type": "frei erfunden", "value": "N-7"}]
    assert discard == 4


def test_conditions_like_numbers_empty_ones_drop():
    facts, discard = _check(
        {
            "criteria": [
                {"type": "Gesamtdauer", "value": "12 Wochen"},
                {"type": "Zugang", "value": " "},
                {"value": "nach Freigabe"},
                "kein Eintrag",
            ]
        },
        set(),
    )
    assert facts["criteria"] == [
        {"type": "Gesamtdauer", "value": "12 Wochen"},
        {"type": "", "value": "nach Freigabe"},
    ]
    assert discard == 0


def test_revocation_condition_with_note():
    facts, discard = _check(
        {"revokes": [{"group": "criterion", "type": "Zugang", "value": "nach Freigabe"}]},
        set(),
        note=True,
    )
    assert facts["revokes"] == [{"group": "criterion", "type": "Zugang", "value": "nach Freigabe"}]
    assert discard == 0


def test_revocation_appointment_via_mark():
    facts, discard = _check(
        {
            "revokes": [
                {"group": "appointment", "type": "Lieferung", "value": "2026-12-10"},
                {"group": "appointment", "type": "Lieferung", "value": "2026-12-11"},
            ]
        },
        {date(2026, 12, 10)},
        note=True,
    )
    assert facts["revokes"] == [
        {"group": "appointment", "type": "Lieferung", "value": "2026-12-10"}
    ]
    assert discard == 1
    # A document never revokes.
    facts, _ = _check({"revokes": [{"group": "appointment", "value": ""}]}, set())
    assert "revokes" not in facts


# --- Text of the document ------------------------------------------------------------------------


def test_text_deep_before_manifest(world):
    world.dossier()
    total = world.file("Vertrag/v.txt", "Anfang gekappt", full="Der ganze Text am 01.12.2026")
    was_read = document_ai.text_read(world.work_dir, total)
    assert was_read.full and was_read.text == "Der ganze Text am 01.12.2026"
    world.run(regular(facts={"appointments": [{"type": "Lieferung", "from": "2026-12-01"}]}))
    [job] = world.jobs
    assert "Der ganze Text" in job and "Anfang gekappt" not in job
    assert "Date: 2026-11-20" in job  # file date goes along
    line = world.facts()[total]
    assert line.full and line.facts["appointments"][0]["from"] == "2026-12-01"


def test_run_month_appointment_proven_in_the_text_stays(world):
    # The proven months must go to the check in the real run, not only in the single test.
    world.dossier()
    total = world.file("Vertrag/v.txt", "Beginn ab Mai 2025, Ende offen")
    world.run(
        regular(
            facts={
                "appointments": [
                    {"type": "Beginn", "from": "2025-05"},
                    {"type": "Ende", "from": "2025-06"},
                ]
            }
        )
    )
    appointments = world.facts()[total].facts["appointments"]
    assert [t["from"] for t in appointments] == ["2025-05"]


def test_text_empty_deep_entry_does_not_count_and_mail_body(world):
    world.dossier()
    total = world.file("Mails/m.msg", "Rumpf der Mail", full="   ")
    was_read = document_ai.text_read(world.work_dir, total)
    assert not was_read.full and was_read.text == "Rumpf der Mail"
    empty = world.file("Mails/leer.msg", "", full="")
    assert document_ai.text_read(world.work_dir, empty) is None
    assert document_ai.text_read(world.work_dir, _total("nothing")) is None


# --- Selection -----------------------------------------------------------------------------------


def test_only_documents_with_text_get_keywords(world):
    world.dossier()
    with_ = world.file("Vertrag/v.txt", "Vertrag")
    wrong = world.file("Vertrag/f.txt", "Text", remark="liegt vermutlich falsch")
    mail = world.file("Mails/m.msg", "Mailtext", subject="Hallo", sender="a@b.de")
    world.file("Leer/l.txt", "")
    world.file("Fotos/bild.jpg", None)
    world.file("Serie/s1.txt", "Serienglied", series="Serie")
    result = world.run(facts=False)
    assert set(world.keywords()) == {with_, wrong, mail}
    assert result.keywords == 3


def test_mail_without_text_does_not_count(world):
    world.dossier()
    world.file("Mails/m.msg", "", subject="Nur Betreff", sender="a@b.de")
    result = world.run(facts=False)
    assert world.keywords() == {} and world.jobs == [] and result.documents == 0


def test_duplicate_checksum_in_a_case_only_once(world):
    world.dossier()
    total = world.file("A/erst.txt", "equal", total=_total("equal"))
    world.file("B/zweit.txt", "equal", total=total)
    world.run(facts=False)
    [job] = world.jobs
    assert totals(job) == [total] and "A/erst.txt" in job


def test_bundle_at_most_30_documents(world):
    world.dossier()
    for num in range(70):
        world.file(f"D/{num:02d}.txt", f"Dokument {num}")
    result = world.run(facts=False)
    assert [len(totals(a)) for a in world.jobs] == [30, 30, 10]
    assert result.bundle == 3 and len(world.keywords()) == 70


def test_bundle_character_limit(world):
    world.dossier()
    for num in range(5):
        world.file(f"D/{num}.txt", f"{num}" * 400)
    values = document_ai.Values(location=LOCATION, date_patterns=GERMAN_DATES, bundle_max_char=1000)
    world.run(facts=False, values=values)
    assert [len(totals(a)) for a in world.jobs] == [2, 2, 1]
    assert len(world.keywords()) == 5


def test_a_document_over_the_limit_gets_a_bundle_of_its_own(world):
    world.dossier()
    large = world.file("D/gross.txt", "g" * 3000)
    small = [world.file(f"D/k{num}.txt", f"klein {num}") for num in range(2)]
    values = document_ai.Values(location=LOCATION, date_patterns=GERMAN_DATES, bundle_max_char=1000)
    world.run(facts=False, values=values)
    assert [totals(a) for a in world.jobs] == [[large], small]


def test_open_documents_only_without_store(world):
    world.dossier()
    only_then = world.file("D/a.txt", "A")
    world.file("D/b.txt", "B")
    ai_cache.keywords_save(world.book, checksum=only_then, keywords=["x"], model="m")
    beforehand = world.keywords()
    result = world.run(facts=False, dry=True)
    assert (result.documents, result.already) == (1, 1)
    assert world.keywords() == beforehand and world.jobs == []


def test_dry_builds_bundles_without_ai_and_without_store(world):
    world.dossier()
    world.file("D/a.txt", "A" * 10)
    world.file("D/b.txt", "B" * 20)
    result = world.run(dry=True)
    assert (result.documents, result.bundle, result.char) == (2, 1, 30)
    assert world.jobs == [] and world.keywords() == {} and world.facts() == {}
    assert not world.index().exists() and world.attempts() == []


def test_dry_counts_facts_too(world):
    world.dossier(deep_scan=False)
    world.file("D/a.txt", None, full="nur im Tiefenspeicher")
    result = world.run(dry=True)
    assert result.documents == 1 and world.facts() == {}


# --- Run: acceptance cases -----------------------------------------------------------------------


def test_process_writes_index_and_html(world):
    """Keywords in the index, page new, no queue, lock or process."""
    world.dossier()
    world.file("Vertrag/v.txt", "Vertrag über eine Lieferung")
    result = world.run(regular(keywords=["Lieferung", "Vertrag"]))
    assert result.error is None and not result.halt
    assert result.index and world.index().is_file()
    assert "Lieferung, Vertrag" in world.index().read_text(encoding="utf-8")
    assert result.page and world.web_page().is_file()
    assert ai_ledger.run_end(world.work_dir) == []


def test_process_twice_costs_nothing(world):
    """A second run asks nothing; the documents count as already stored."""
    world.dossier()
    world.file("D/a.txt", "A")
    world.file("D/b.txt", "B")
    world.run()
    beforehand = len(world.jobs)
    second = world.run(run=RUN_2)
    assert len(world.jobs) == beforehand
    assert (second.documents, second.already, second.bundle) == (0, 2, 0)


def test_process_stop_error_still_writes_and_reports_halt(world):
    """Limit at the keywords: halt, index and page anyway."""
    world.dossier()
    world.file("D/a.txt", "A")
    result = world.run(error(ERROR_TYPE.QUOTA))
    assert result.halt and result.keywords == 0
    assert world.index().is_file() and world.web_page().is_file()
    assert "noch ohne Stichwörter: 1" in world.index().read_text(encoding="utf-8")


def test_process_without_manifest_returns_the_error_and_writes_nothing(world):
    """Without a manifest: error, neither index nor page."""
    world.dossier()
    world.file("D/a.txt", "A")
    manifest.delete(world.work_dir, world.dossier_id(4711))
    result = world.run()
    assert result.error == document_ai.WITHOUT_MANIFEST == "case manifest missing"
    assert not world.index().exists() and not world.web_page().exists()
    assert world.jobs == []


def test_error_path_returns_a_complete_result(world):
    world.dossier(state=False)
    world.file("D/a.txt", "A")
    result = world.run()
    assert result == document_ai.Result(error=document_ai.WITHOUT_STATE)
    assert not result.halt and not result.index and not result.page
    assert not world.index().exists()


def test_process_broken_bundle_stays_open(world):
    world.dossier()
    total = world.file("D/a.txt", "A")
    result = world.run(text("das ist kein JSON"))
    assert not result.halt and total not in world.keywords()
    assert result.open == 1
    [attempt] = world.attempts()
    assert attempt.result is domain.Result.ERROR


def test_process_index_and_page_are_written_after_the_bundles(world, monkeypatch):
    world.dossier()
    total = world.file("D/a.txt", "A")
    seen: list[tuple[str, bool]] = []
    write = dossier_sheets.write

    def observe(folder, sheet, content):
        seen.append((sheet, total in ai_cache.keywords_load(world.book)))
        return write(folder, sheet, content)

    monkeypatch.setattr(dossier_sheets, "write", observe)
    world.run()
    assert seen == [(dossier_sheets.DOCUMENT_INDEX, True), (dossier_sheets.WEB_PAGE, True)]


# --- Run: store ----------------------------------------------------------------------------------


def test_run_stores_keywords_per_checksum(world):
    world.dossier()
    a = world.file("D/a.txt", "A")
    b = world.file("D/b.txt", "B")
    result = world.run(regular(keywords=["Eins", "Zwei"]), facts=False)
    save = world.keywords()
    assert set(save) == {a, b}
    assert save[a].keywords == ("Eins", "Zwei")
    assert save[a].model == connector_example.NAME and save[a].date == NIGHT
    assert (result.documents, result.keywords, result.facts) == (2, 2, 0)


def test_stored_checksums_are_skipped_also_across_cases(world):
    world.dossier(4711)
    world.dossier(4712)
    equal = world.file("D/gleich.txt", "equal", total=_total("equal"), number=4711)
    world.file("X/gleich.txt", "equal", total=equal, number=4712)
    own = world.file("X/eigen.txt", "own", number=4712)
    world.run(number=4711, facts=False)
    world.run(number=4712, facts=False)
    assert totals(world.jobs[1]) == [own]
    world.run(number=4712, facts=False, run=RUN_2)
    assert len(world.jobs) == 2


def test_follow_up_that_answers_replaces_without_keywords(world):
    world.dossier()
    a = world.file("D/a.txt", "A")
    b = world.file("D/b.txt", "B")
    world.run(regular(keywords=["Erst"], without={b}), regular(keywords=["Spaet"]), facts=False)
    assert totals(world.jobs[1]) == [b]
    save = world.keywords()
    assert save[a].keywords == ("Erst",) and save[b].keywords == ("Spaet",)


def test_missing_checksum_twice_counts_as_without(world):
    world.dossier()
    b = world.file("D/b.txt", "B")
    world.run(regular(without={b}), regular(without={b}))
    assert world.keywords()[b].without and world.facts()[b].facts == {}
    world.run(run=RUN_2)
    assert len(world.jobs) == 2


def test_answer_in_a_code_block_and_with_an_unknown_checksum(world):
    world.dossier()
    a = world.file("D/a.txt", "A")
    foreign = _total("foreign")
    content = {a: {"keywords": ["Eins", "", "eins", " Zwei "]}, foreign: {"keywords": ["X"]}}
    raw = "```json\n" + json.dumps(content) + "\n```"
    world.run(text(raw), facts=False)
    save = world.keywords()
    assert save[a].keywords == ("Eins", "Zwei") and foreign not in save


def test_broken_json_leaves_bundle_open_next_one_runs(world):
    world.dossier()
    only_then = [world.file(f"D/{num}.txt", f"T{num}") for num in range(2)]
    second = world.file("D/9.txt", "T9")
    values = document_ai.Values(
        location=LOCATION, date_patterns=GERMAN_DATES, bundle_max_documents=2
    )
    result = world.run(text("{broken"), facts=False, values=values)
    save = world.keywords()
    assert second in save and not set(only_then) & set(save)
    assert not result.halt and result.open == 2


def test_error_result_without_stop_reason_leaves_bundle_open(world):
    world.dossier()
    total = world.file("D/a.txt", "A")
    result = world.run(error(ERROR_TYPE.JOB))
    assert not result.halt and total not in world.keywords()
    assert world.attempts()[0].result is domain.Result.ERROR


def test_stop_error_in_the_follow_up_keeps_the_first_answer(world):
    world.dossier()
    a = world.file("D/a.txt", "A")
    b = world.file("D/b.txt", "B")
    result = world.run(regular(without={b}), error(ERROR_TYPE.QUOTA), facts=False)
    assert result.halt
    assert a in world.keywords() and b not in world.keywords()


def test_stop_error_in_the_follow_up_of_the_facts_keeps_the_first_answer(world):
    world.dossier()
    a = world.file("D/a.txt", "A")
    b = world.file("D/b.txt", "B")

    def only_keywords_for_b(job: str) -> domain.AiAnswer:
        result = {
            a: {"keywords": ["A"], "facts": {"document_type": "Vertrag"}},
            b: {"keywords": ["B"]},
        }
        return answer(result)

    result = world.run(only_keywords_for_b, error(ERROR_TYPE.QUOTA))
    assert result.halt
    assert set(world.keywords()) == {a, b} and set(world.facts()) == {a}


def test_max_bundles_limits_the_run(world):
    world.dossier()
    for num in range(5):
        world.file(f"D/{num}.txt", f"T{num}")
    values = document_ai.Values(
        location=LOCATION, date_patterns=GERMAN_DATES, bundle_max_documents=1
    )
    result = world.run(facts=False, values=values, max_bundle=2)
    assert len(world.jobs) == 2 and result.bundle == 2 and result.open == 3


def test_stop_error_nothing_lost(world):
    world.dossier()
    only_then = world.file("D/0.txt", "T0")
    second = world.file("D/1.txt", "T1")
    world.file("A/angebot.txt", "Angebot")
    values = document_ai.Values(
        location=LOCATION,
        date_patterns=GERMAN_DATES,
        bundle_max_documents=1,
        total_from=("Vertrag",),
    )
    result = world.run(regular(), error(ERROR_TYPE.QUOTA), values=values)
    assert result.halt and only_then in world.keywords() and second not in world.keywords()
    assert not any("# Read amounts" in a for a in world.jobs)
    world.run(run=RUN_2, values=values)
    assert totals(world.jobs[2]) == [second]
    assert set(world.keywords()) == set(world.facts())


# --- Keywords and facts in one call --------------------------------------------------------------


def test_one_call_returns_keywords_and_facts(world):
    world.dossier()
    total = world.file("D/a.txt", "Stand 23.11.2026, Lieferung am 01.12.2026")
    mail = world.file("M/m.msg", "Mailtext", subject="Hallo", date_mail=datetime(2026, 11, 2, 8))
    facts = {
        "document_type": "Vertrag",
        "appointments": [
            {"type": "Lieferung", "from": "2026-12-01"},
            {"type": "Stand", "from": "2026-11-23"},
            {"type": "Erfunden", "from": "2026-05-05"},
        ],
    }
    result = world.run(regular(keywords=["Lieferung"], facts=facts))
    [job] = world.jobs
    assert "## Keywords" in job and "## Facts" in job
    assert "[K1: not a real date]" in job
    assert world.keywords()[total].keywords == ("Lieferung",)
    save = world.facts()[total]
    assert [t["from"] for t in save.facts["appointments"]] == ["2026-12-01"]
    assert save.job == ai_jobs.version(VALUES.facts_value())
    assert world.facts()[mail].facts["appointments"] == []
    assert result.discard >= 4 and result.date_fields == 1
    assert "Date: 2026-11-02" in job  # mail date: language-free ISO, no time


def test_mail_and_file_name_get_marks(world):
    world.dossier()
    mail = world.file(
        "M/2026-10-05 Antwort.msg",
        "Rumpf ohne Datum",
        subject="Termin Lieferung",
        sender="a@b.de",
        date_mail=datetime(2026, 10, 7, 8),
    )
    facts = {
        "appointments": [
            {"type": "Lieferung", "from": "2026-10-05"},
            {"type": "Abnahme", "from": "2026-10-07"},
        ]
    }
    world.run(regular(facts=facts))
    [job] = world.jobs
    assert "Subject: Termin Lieferung" in job
    assert [t["from"] for t in world.facts()[mail].facts["appointments"]] == [
        "2026-10-05",
        "2026-10-07",
    ]


def test_keywords_present_facts_open(world):
    world.dossier()
    total = world.file("D/a.txt", "A")
    world.run(regular(keywords=["Erst"]), facts=False)
    world.run(regular(keywords=["Anders"]), run=RUN_2)
    second = world.jobs[1]
    assert "## Keywords" not in second and "## Facts" in second
    assert world.keywords()[total].keywords == ("Erst",)
    assert total in world.facts()


def test_with_keywords_false_reads_only_facts(world):
    world.dossier()
    total = world.file("D/a.txt", "A")
    world.run(with_keyword=False)
    [job] = world.jobs
    assert "## Keywords" not in job and total not in world.keywords()
    assert total in world.facts()


def test_without_deep_scan_no_keywords(world):
    world.dossier(deep_scan=False)
    total = world.file("D/a.txt", "A")
    world.run()
    assert total not in world.keywords() and total in world.facts()


def test_beginning_read_then_full_text_read_again(world):
    world.dossier()
    total = world.file("D/a.txt", "Anfang", total=_total("a"))
    world.run()
    assert not world.facts()[total].full
    world.run(run=RUN_2)
    assert len(world.jobs) == 1  # without full text not every night
    text_cache.store(
        world.work_dir,
        text_cache.FULL,
        total,
        text_cache.Entry(kind="txt", text_source="plain_text", text="Ganzer Text", truncated=False),
    )
    world.run(run=RUN_2)
    assert len(world.jobs) == 2 and "Ganzer Text" in world.jobs[1]
    assert "## Keywords" not in world.jobs[1]
    assert world.facts()[total].full
    world.run(run=RUN_2)
    assert len(world.jobs) == 2


def test_other_version_is_read_again_in_the_normal_run(world):
    world.dossier(deep_scan=False)
    total = world.file("D/a.txt", "A")
    world.run()
    old = world.facts()[total]
    assert world.run(dry=True).documents == 0
    different = document_ai.Values(
        location=LOCATION, date_patterns=GERMAN_DATES, hints=("Summen netto.",)
    )
    # Until it is read again, the old facts stay.
    assert world.run(values=different, run=RUN_2, dry=True).documents == 1
    assert world.facts()[total] == old
    result = world.run(values=different, run=RUN_2)
    assert len(world.jobs) == 2 and result.facts == 1 and result.open == 0
    assert "- Summen netto." in world.jobs[1]
    assert world.facts()[total].job == ai_jobs.version(different.facts_value())


def test_other_version_reads_the_full_text(world):
    world.dossier(deep_scan=False)
    total = world.file("D/a.txt", "Anfang", full="Ganzer Text")
    world.run()
    assert world.facts()[total].full
    world.run(
        values=document_ai.Values(
            location=LOCATION, date_patterns=GERMAN_DATES, case="Vorgangs einer Anfrage"
        ),
        run=RUN_2,
    )
    assert len(world.jobs) == 2 and "Ganzer Text" in world.jobs[1]
    assert world.facts()[total].full


def test_broken_answer_leaves_facts_open(world):
    world.dossier()
    world.file("D/a.txt", "A")
    world.run(text("[]"))
    assert world.facts() == {} and world.keywords() == {}
    assert world.run(run=RUN_2, dry=True).documents == 1


# --- Notes ---------------------------------------------------------------------------------------

NOTES = (
    "# Notizen\n\n## Änderungen an der Akte\n\n"
    "- 2026-12-01 14:30 Müller: Der Termin am 10.12.2026 fällt aus\n"
)


def test_documents_read_the_notes_of_the_dossier(world):
    world.dossier()
    world.file("D/a.txt", "Lieferung am 10.12.2026")
    world.notes(NOTES)
    [note] = human_task.note_read(world.folder(), task_list.notes_blocks())
    revoke = {"revokes": [{"group": "appointment", "type": "Lieferung", "value": "2026-12-10"}]}
    world.run(regular(), regular(facts=revoke))
    note_job = world.jobs[1]
    assert "Der Termin am 10.12.2026 fällt aus" in note_job
    assert "## Keywords" not in note_job and "revokes" in note_job
    assert world.facts()[note.checksum].facts["revokes"] == revoke["revokes"]
    assert note.checksum not in world.keywords()
    world.run(run=RUN_2)
    assert len(world.jobs) == 2


def test_note_of_another_version_is_read_again(world):
    world.dossier(deep_scan=False)
    world.notes(NOTES)
    [note] = human_task.note_read(world.folder(), task_list.notes_blocks())
    world.run()
    assert len(world.jobs) == 1
    different = document_ai.Values(
        location=LOCATION, date_patterns=GERMAN_DATES, reference="Gehört zu einem Nachtrag?"
    )
    result = world.run(values=different, run=RUN_2)
    assert len(world.jobs) == 2 and result.facts == 1
    assert world.facts()[note.checksum].job == ai_jobs.version(different.facts_value())


def test_unreadable_notes_file_aborts_the_run(world, monkeypatch):
    world.dossier()
    world.file("D/a.txt", "A")

    def locked(_dossier, _blocks):
        raise PermissionError("locked")

    monkeypatch.setattr(human_task, "note_read", locked)
    with pytest.raises(PermissionError):
        world.run()
    assert world.facts() == {} and world.keywords() == {} and world.jobs == []


# --- Text cache: only where needed ---------------------------------------------------------------


def test_deep_cache_only_for_documents_without_a_full_row(world, monkeypatch):
    world.dossier(deep_scan=False)
    full = world.file("D/voll.txt", "Anfang", full="Volltext")
    world.run()
    assert world.facts()[full].full
    was_read: list[tuple[str, str]] = []
    read = text_cache.read

    def observe(folder, depth, total):
        was_read.append((depth, total))
        return read(folder, depth, total)

    monkeypatch.setattr(text_cache, "read", observe)
    world.run(run=RUN_2)
    assert (text_cache.FULL, full) not in was_read


def test_deep_entry_without_text_does_not_open_every_night(world):
    world.dossier()
    total = world.file("D/a.txt", "Anfang", full="")
    world.run()
    assert not world.facts()[total].full
    world.run(run=RUN_2)
    assert len(world.jobs) == 1


def test_cache_entry_without_text_does_not_open_every_night(world):
    world.dossier()
    total = world.file("D/leer.txt", "  ")
    assert world.run(dry=True).documents == 0
    result = world.run()
    assert result.without_text == 1 and world.jobs == []
    assert world.facts()[total].facts == {}
    world.run(run=RUN_2)
    assert world.run(run=RUN_2).without_text == 0 and world.jobs == []


# --- Follow-up reading of the offer total ---------------------------------------------------------

LOOK_UP = document_ai.Values(
    location=LOCATION, date_patterns=GERMAN_DATES, lists=LISTS, total_from=("eigenes Angebot",)
)
QUOTE = {"document_type": "eigenes Angebot"}


def look_up(amounts: list[dict[str, Any]], *, without: set[str] = frozenset()) -> Responder:
    def answers(job: str) -> domain.AiAnswer:
        assert "# Read amounts" in job
        return answer({s: {"amounts": amounts} for s in totals(job) if s not in without})

    return answers


def test_look_up_job_english():
    document = ai_jobs.Document(
        checksum="a" * 64,
        rel_path="A/offer.txt",
        kind="offer",
        date="2026-01-01",
        text="Offer 12,000 EUR",
    )
    job = document_ai.look_up_job([document], LOOK_UP)
    assert job.startswith("# Read amounts\n")
    assert ai_jobs.language_line() in job
    assert job.index("## Answer") < job.index(ai_jobs.language_line()) < job.index("## Entries")
    assert not re.search("[äöüÄÖÜß]", job)


def _quote_was_read(world: World, rel_path: str = "A/angebot.txt", **more: Any) -> str:
    total = world.file(rel_path, "Angebot über 12.000 €", **more)
    ai_cache.facts_save(
        world.book,
        checksum=total,
        facts=QUOTE,
        job=ai_jobs.version(LOOK_UP.facts_value()),
        full=False,
        total_look_up=False,
        model="m",
    )
    return total


def test_follow_up_due_after_store(world):
    world.dossier(deep_scan=False)
    quote = _quote_was_read(world)
    contract = world.file("V/v.txt", "Vertrag")
    cache = dict(world.facts())
    cache[_total("foreign")] = cache[quote]
    cache[contract] = dataclasses.replace(cache[quote], facts={"document_type": "Vertrag"})
    case = manifest.read(world.work_dir, world.dossier_id(4711))

    def due(facts, types=LOOK_UP.total_from) -> list[str]:
        lines = task_list.look_up_due(world.work_dir, case, facts, types)
        return [line.checksum for line in lines]

    assert due(cache) == [quote]
    assert due(cache, ()) == [] and due({}) == []
    with_amount = {**QUOTE, "amounts": [{"type": "x", "value": "1 €"}]}
    assert due({quote: dataclasses.replace(cache[quote], facts=with_amount)}) == []
    without_value = {**QUOTE, "amounts": [{"type": "x", "value": ""}]}
    assert due({quote: dataclasses.replace(cache[quote], facts=without_value)}) == [quote]
    assert due({quote: dataclasses.replace(cache[quote], total_look_up=True)}) == []


def test_follow_up_skips_what_has_no_text(world):
    """A quote without readable text is not part of the state: the attempts of the other one
    count for the same state as on the task list."""
    world.dossier(deep_scan=False)
    quote = _quote_was_read(world)
    empty = world.file("A/leer.txt", "  ")
    ai_cache.facts_save(
        world.book,
        checksum=empty,
        facts=QUOTE,
        job=ai_jobs.version(LOOK_UP.facts_value()),
        full=False,
        total_look_up=False,
        model="m",
    )
    world.run(look_up([]), values=LOOK_UP)
    [attempt] = world.attempts()
    assert attempt.unit.inputs == task_list.look_up_inputs([quote])
    world.run(run=RUN_2, values=LOOK_UP)
    assert len(world.jobs) == 1


def test_item_of_the_look_up_alone(world):
    """The item without documents asks the look-up and nothing else: a document that is open, be
    it unread or because its full text is new, gets no bundle and no attempt."""
    world.dossier(deep_scan=False)
    _quote_was_read(world)
    other = world.file("V/v.txt", "Vertrag", full="Vertrag, ganz")
    ai_cache.facts_save(
        world.book,
        checksum=other,
        facts={"document_type": "Vertrag"},
        job=ai_jobs.version(LOOK_UP.facts_value()),
        full=False,
        total_look_up=False,
        model="m",
    )
    switch = task_list.Switch(
        facts=True, facts_value=LOOK_UP.facts_value(), total_from=LOOK_UP.total_from
    )
    items = task_list.build(world.round, world.book, now=NIGHT, switch=switch, run=RUN)
    [item] = [p for p in items.item if p.step is domain.AiStep.DOCUMENTS]
    assert item.documents == ()
    world.file("V/neu.txt", "Vertrag, neu")
    world.answers = [look_up([])]
    result = document_ai.execute(
        world.round,
        world.book,
        world.connector(),
        item,
        run=RUN,
        names=lambda _: "4711 Vorgang",
        values=LOOK_UP,
        switch=switch,
    )
    assert (result.look_up, result.bundle, result.documents, result.open) == (1, 1, 0, 2)
    [asked] = world.attempts()
    assert (asked.result, asked.unit.inputs) == (domain.Result.OK, item.inputs)


def test_total_read_afterwards_only_for_total_off(world):
    world.dossier(deep_scan=False)
    quote = world.file("A/angebot.txt", "Angebot über 12.000 €")
    contract = world.file("V/vertrag.txt", "Vertrag")

    def read(job: str) -> domain.AiAnswer:
        contract_type = {"document_type": "Vertrag"}
        return answer({quote: {"facts": QUOTE}, contract: {"facts": contract_type}})

    amounts = [
        {"type": "Angebotssumme", "value": "12.000 €", "net": "yes"},
        {"type": "Erfunden", "value": "1 €"},
    ]
    result = world.run(read, look_up(amounts), values=LOOK_UP)
    assert totals(world.jobs[1]) == [quote]
    line = world.facts()[quote]
    assert line.total_look_up
    assert line.facts["amounts"] == [amounts[0]]
    assert not world.facts()[contract].total_look_up
    assert result.look_up == 1


def test_total_without_amount_stays_as_it_is_even_after_the_follow_up(world):
    world.dossier(deep_scan=False)
    quote = _quote_was_read(world)
    world.run(look_up([]), values=LOOK_UP)
    assert world.facts()[quote].total_look_up
    assert world.facts()[quote].facts["amounts"] == []
    world.run(run=RUN_2, values=LOOK_UP)
    assert len(world.jobs) == 1


def test_old_row_without_amount_without_new_documents_is_followed_up(world):
    world.dossier(deep_scan=False)
    quote = _quote_was_read(world)
    result = world.run(look_up([{"type": "Angebotssumme", "value": "12.000 €"}]), values=LOOK_UP)
    [job] = world.jobs
    assert "# Read amounts" in job and totals(job) == [quote]
    assert result.documents == 0 and world.facts()[quote].total_look_up


def test_halt_in_the_follow_up_next_run_follows_up(world, caplog):
    world.dossier(deep_scan=False)
    quote = _quote_was_read(world)
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        result = world.run(error(ERROR_TYPE.QUOTA), values=LOOK_UP)
    assert "[AI] Look-up stays open (environment)." in caplog.text
    assert result.halt and not world.facts()[quote].total_look_up
    world.run(look_up([]), run=RUN_2, values=LOOK_UP)
    assert world.facts()[quote].total_look_up


def test_broken_follow_up_answer_next_run_follows_up(world):
    world.dossier(deep_scan=False)
    quote = _quote_was_read(world)
    world.run(text("broken"), values=LOOK_UP)
    assert not world.facts()[quote].total_look_up
    world.run(look_up([]), run=RUN_2, values=LOOK_UP)
    assert world.facts()[quote].total_look_up


def test_broken_follow_up_is_an_error_and_has_an_attempt_limit(world):
    world.dossier(deep_scan=False)
    _quote_was_read(world)
    world.run(text("broken"), values=LOOK_UP)
    world.run(text("broken"), run=RUN_2, values=LOOK_UP)
    assert [v.result for v in world.attempts()] == [domain.Result.ERROR] * 2
    world.run(run="ki_runde-20261125T230000-abcdef", values=LOOK_UP)
    assert len(world.jobs) == 2


def test_follow_up_answer_without_the_document_counts_as_followed_up(world):
    """If a document that was asked about is missing in the answer, it
    counts as followed up without an amount; the next run does not ask again (before: anew
    daily)."""
    world.dossier(deep_scan=False)
    quote = _quote_was_read(world)
    world.run(look_up([], without={quote}), values=LOOK_UP)
    assert world.facts()[quote].total_look_up
    beforehand = len(world.jobs)
    world.run(values=LOOK_UP)
    assert len(world.jobs) == beforehand


def test_follow_up_only_for_documents_of_the_manifest(world):
    world.dossier(deep_scan=False)
    world.dossier(4712, deep_scan=False)
    _quote_was_read(world, "A/fremd.txt", number=4712)
    world.run(values=LOOK_UP)
    assert world.jobs == []


def test_follow_up_splits_at_the_bundle_limit(world):
    world.dossier(deep_scan=False)
    for num in range(3):
        _quote_was_read(world, f"A/quote{num}.txt")
    values = dataclasses.replace(LOOK_UP, bundle_max_documents=2)
    world.run(look_up([]), look_up([]), values=values)
    assert [len(totals(a)) for a in world.jobs] == [2, 1]


# --- Items of the task list ----------------------------------------------------------------------


def test_execute_takes_the_item_of_the_task_list(world):
    world.dossier(deep_scan=False)
    total = world.file("Vertrag/v.txt", "Vertrag")
    switch = task_list.Switch(facts=True)
    items = task_list.build(world.round, world.book, now=NIGHT, switch=switch, run=RUN)
    [item] = [p for p in items.item if p.step is domain.AiStep.DOCUMENTS]
    world.answers = []
    result = document_ai.execute(
        world.round,
        world.book,
        world.connector(),
        item,
        run=RUN,
        names=lambda _: "4711 Vorgang",
        values=VALUES,
        switch=switch,
    )
    assert result.facts == 1 and total in world.facts()
    [attempt] = world.attempts()
    assert attempt.unit == domain.AttemptAi(step=domain.AiStep.DOCUMENTS, inputs=item.inputs)
    afterwards = task_list.build(world.round, world.book, now=NIGHT, switch=switch, run=RUN)
    assert domain.AiStep.DOCUMENTS not in [p.step for p in afterwards.item]
    with pytest.raises(ValueError):
        document_ai.execute(
            world.round,
            world.book,
            world.connector(),
            dataclasses.replace(item, step=domain.AiStep.KEY_FACTS),
            run=RUN,
            names=lambda _: "x",
            values=VALUES,
            switch=switch,
        )


@pytest.mark.parametrize(
    "text, day",
    [
        ("March 3, 2026", date(2026, 3, 3)),
        ("April 22, 2026", date(2026, 4, 22)),
        ("19th February 2026", date(2026, 2, 19)),
        ("3rd day of March 2026", date(2026, 3, 3)),
        ("03/03/2026", date(2026, 3, 3)),
        ("12/25/2026", date(2026, 12, 25)),
        ("04/05/2026", date(2026, 4, 5)),
        ("6 February 2026", date(2026, 2, 6)),
        ("10 Mar 2026", date(2026, 3, 10)),
        ("Sent: Mar. 10, 2026", date(2026, 3, 10)),
        ("2026-03-05", date(2026, 3, 5)),
    ],
)
def test_english_date_forms_from_the_language_file(text, day):
    """Under `en` every English form of a document counts, a numeric date American (month
    first); ISO stays fixed in the code."""
    assert document_ai.find_data(text, ENGLISH_MONTHS, ENGLISH_DATES) == (day,)


@pytest.mark.parametrize(
    "text, day",
    [
        ("March 3, 2026", date(2026, 3, 3)),
        ("19th February 2026", date(2026, 2, 19)),
        ("03/03/2026", date(2026, 3, 3)),
        ("25/12/2026", date(2026, 12, 25)),
        ("04/05/2026", date(2026, 5, 4)),
        ("10 Mar 2026", date(2026, 3, 10)),
        ("2026-03-05", date(2026, 3, 5)),
    ],
)
def test_british_date_forms_from_the_language_file(text, day):
    """Under `en_gb` a numeric date is British (day first); the other forms as under `en`."""
    assert document_ai.find_data(text, BRITISH_MONTHS, BRITISH_DATES) == (day,)


def test_day_first_date_is_no_date_under_en():
    """A day-first date with a day above 12 has no valid month under `en`: not read, never wrong."""
    assert document_ai.find_data("25/12/2026", ENGLISH_MONTHS, ENGLISH_DATES) == ()


def test_english_forms_keep_order_years_and_months():
    text = "On March 3, 2026 and 1st April 2026; quote of 03/03/2026, version 12/2026, 31/02/2026"
    assert document_ai.find_data(text, ENGLISH_MONTHS, ENGLISH_DATES) == (
        date(2026, 3, 3),
        date(2026, 4, 1),
    )
    assert document_ai.find_data("3 March 1985", ENGLISH_MONTHS, ENGLISH_DATES) == ()
    assert document_ai.find_months(text, ENGLISH_MONTHS, ENGLISH_DATES) == ((2026, 12),)


def test_date_forms_only_iso_without_config():
    assert document_ai.find_data("27.06.2025 und 2025-06-28", GERMAN_MONTHS, ()) == (
        date(2025, 6, 28),
    )


@pytest.mark.parametrize(
    "text, day",
    [
        ("3 de marzo de 2026", date(2026, 3, 3)),
        ("3/3/2026", date(2026, 3, 3)),
        ("03/03/2026", date(2026, 3, 3)),
        ("25/12/2026", date(2026, 12, 25)),
        ("3-3-2026", date(2026, 3, 3)),
        ("3 mar 2026", date(2026, 3, 3)),
        ("15 de septiembre de 2025", date(2025, 9, 15)),
        ("Fecha: 1 sep. 2026", date(2026, 9, 1)),
        ("2026-03-05", date(2026, 3, 5)),
    ],
)
def test_spanish_date_forms_from_the_language_file(text, day):
    """Under `es` every Spanish form of a document counts (day first); ISO stays in the code."""
    assert document_ai.find_data(text, SPANISH_MONTHS, SPANISH_DATES) == (day,)


def test_spanish_forms_keep_order_and_reject_impossible_days():
    text = "El 3 de marzo de 2026 y el 1/4/2026; versión 12/2026, 31/02/2026"
    assert document_ai.find_data(text, SPANISH_MONTHS, SPANISH_DATES) == (
        date(2026, 3, 3),
        date(2026, 4, 1),
    )
    assert document_ai.find_data("3 March 2026", SPANISH_MONTHS, SPANISH_DATES) == ()
