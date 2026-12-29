"""Tests of `tasks.document_ai`: keywords and facts per document.

The AI is a test connector that answers from the entries in the job or returns a given answer.
"""

import dataclasses
import logging
import re
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from tests import connector_example
from tests.environment import locations as test_locations
from tests.environment import playback
from tests.environment.fake_clock import FakeClock
from vbkb import domain
from vbkb.base import checksum, clock
from vbkb.config import registry, settings
from vbkb.render import ai_jobs
from vbkb.render.wording import de as wording_de
from vbkb.render.wording import en as wording_en
from vbkb.render.wording import en_gb as wording_en_gb
from vbkb.render.wording import es as wording_es
from vbkb.rules import change, document_rule, findings, word_places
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
from vbkb.tasks import document_ai, dossier_assignment, dossier_publish, task_list

TYPE = "Projekt"
CHANGE = datetime(2026, 11, 20, 9, 0)
WAS_READ = datetime(2026, 11, 23, 22, 0)
NIGHT = datetime(2026, 11, 23, 23, 0)
RUN = "ki_runde-20261123T230000-abcdef"
RUN_2 = "ki_runde-20261124T230000-abcdef"
LOCATION = "location"
CONFIG = {"read": {"core_documents": ["Vertrag"]}}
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
ENTRY_PATH = re.compile(r"^### Entry \d+\nPath: (.*)$", re.M)


def _total(text: str) -> str:
    return checksum.from_bytes(text.encode("utf-8"))


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(NIGHT)
    posed.insert(monkeypatch, clock)
    return posed


# --- AI -----------------------------------------------------------------------------------------

Responder = Callable[[str], domain.AiAnswer]


class Job(str):
    """The text of a job, with the checksums of its entries in their order. The job does not name
    them; the world knows them by the path."""

    checksums: tuple[str, ...]


def totals(job: str) -> list[str]:
    assert isinstance(job, Job)
    return list(job.checksums)


def in_lines(job: str, entries: dict[str, dict[str, Any]]) -> domain.AiAnswer:
    """The answer in lines to a job: per checksum the data of its entry; a document of
    the job that is not there is omitted."""
    numbers = {total: number for number, total in enumerate(totals(job), start=1)}
    return text(playback.in_lines({numbers[t]: data for t, data in entries.items()}))(job)


def regular(
    keywords: list[str] | None = None,
    facts: dict[str, Any] | None = None,
    *,
    without: set[str] = frozenset(),
) -> Responder:
    """Answers per entry of the job with what the job asks for (except `without`)."""

    def answers(job: str) -> domain.AiAnswer:
        if "# Read amounts" in job:
            return in_lines(job, {s: {"amounts": []} for s in totals(job) if s not in without})
        result = {}
        for total in totals(job):
            if total in without:
                continue
            entry: dict[str, Any] = {}
            if "## Keywords" in job:
                entry["keywords"] = list(keywords or ["Lieferung", "Montage"])
            if "## Facts" in job:
                entry.update(facts or {"document_type": "Vertrag"})
            result[total] = entry
        return in_lines(job, result)

    return answers


def error(kind: domain.AiErrorType) -> Responder:
    return lambda _job: domain.AiAnswer(error_type=kind, reason=f"preset: {kind}")


def text(raw: str) -> Responder:
    return lambda _job: domain.AiAnswer(text=raw)


class World:
    """Memory, work folder and ledger with cases, manifests, dossiers and texts."""

    def __init__(self, root: Path, fake_clock: FakeClock) -> None:
        self.fake_clock = fake_clock
        self.locations = test_locations.fresh_locations(root, example=False, config=CONFIG)
        self.round = settings.for_round(settings.start(self.locations.config))
        self.book = ledger.open_ledger(self.round.start.log_folder)
        self.files: dict[str, dict[str, dict[str, Any]]] = {}
        self.keywords_read: set[str] = set()
        self.jobs: list[Job] = []
        self.answers: list[Responder] = []
        self.standard: Responder = regular()

    @property
    def work_dir(self) -> Path:
        return self.round.start.work_dir

    def dossier_id(self, number: int) -> str:
        return f"{number:012x}"

    def folder(self, number: int = 4711) -> Path:
        return dossier_assignment.dossier_folder(self.round, TYPE, f"{number} Vorgang")

    def dossier(
        self, number: int = 4711, *, keywords_read: bool = False, state: bool = True
    ) -> None:
        """`keywords_read`: the keywords of its files are already stored, only facts are open."""
        folder = self.folder(number)
        folder.mkdir(parents=True)
        if state:
            new = dossier_parts.new_state(
                self.round, kind=TYPE, num=str(number), name="Vorgang", folder_path=folder
            )
            dossier_parts.state_create(folder, new)
        self.files.setdefault(str(number), {})
        if keywords_read:
            self.keywords_read.add(str(number))
        self.manifest_write(number)

    def file(
        self,
        rel_path: str,
        content: str | None = "Text",
        *,
        number: int = 4711,
        total: str | None = None,
        date: datetime = CHANGE,
        entry: dict[str, Any] | None = None,
        **line: Any,
    ) -> str:
        """A file of the case; `content` its text (`None` = no entry)."""
        total = total or _total(f"{rel_path}/{content}")
        if content is not None:
            text_cache.store(
                self.work_dir,
                total,
                text_cache.Entry(
                    kind="txt",
                    text_source="plain_text",
                    text=content,
                    truncated=False,
                    **(entry or {}),
                ),
            )
        self.files[str(number)][rel_path] = {
            "total": total,
            "date": date,
            "text_source": None if content is None else "plain_text",
            "with_text": document_rule.has_text(content),
            **line,
        }
        self.manifest_write(number)
        if str(number) in self.keywords_read:
            ai_cache.keywords_save(self.book, checksum=total, keywords=["stored"], model="m")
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

    def job(self, raw: str) -> Job:
        to_path = {
            rel_path: line["total"]
            for files in self.files.values()
            for rel_path, line in files.items()
        }
        built = Job(raw)
        # A note is no file of the case: it stays with its path
        built.checksums = tuple(to_path.get(p, p) for p in ENTRY_PATH.findall(raw))
        return built

    def connector(self) -> domain.AiConnector:
        def launch(_settings, job: domain.AiJob) -> domain.AiAnswer:
            asked = self.job(job.text)
            self.jobs.append(asked)
            responder = self.answers.pop(0) if self.answers else self.standard
            return responder(asked)

        return dataclasses.replace(connector_example.connector(), launch=launch)

    def run(
        self,
        *answers: Responder,
        number: int = 4711,
        run: str = RUN,
        values: document_ai.Values = VALUES,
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
            facts=facts,
            **more,
        )

    def open(self, **more: Any) -> int:
        """How many entries are still open: what a run would ask now."""
        return self.run(dry=True, **more).documents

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
        core_room=word_places.Room(before=10, after=20, at_most=80),
        passages_char=60,
        end_char=20,
    )
    short = "kurz " * 20
    whole = document_ai.Excerpt(text=short, edition="")
    assert document_ai.extract(short, values, core=True) == whole
    long = "A" * 50 + "x" * 200 + "Frist" + "y" * 300 + "Summe" + "z" * 300 + "E" * 20
    excerpt = document_ai.extract(long, values, core=True)
    extract = excerpt.text
    assert excerpt.edition == values.core_edition
    assert extract.startswith("A" * 50) and extract.endswith("E" * 20)
    assert f" … {'x' * 10}Frist{'y' * 20} … " in extract
    assert f" … {'y' * 10}Summe{'z' * 20} … " in extract
    assert len(extract) <= values.extract_at_most
    very_long = "Frist " * 5000
    for core in (True, False):
        assert len(document_ai.extract(very_long, values, core=core).text) <= values.extract_at_most


def test_other_documents_keep_their_own_room_and_surroundings():
    long = "a" * 5000 + "Frist" + "b" * 20_000
    values = dataclasses.replace(VALUES, keywords=("Frist",))
    other = document_ai.extract(long, values, core=False)
    core = document_ai.extract(long, values, core=True)
    assert f" … {'a' * 200}Frist{'b' * 200} … " in other.text
    assert f" … {'a' * 200}Frist{'b' * 600} … " in core.text
    assert "" != other.edition != core.edition == values.core_edition
    # Between the two limits only the core document goes whole.
    middle = long[:10_000]
    assert document_ai.extract(middle, values, core=False).edition == other.edition
    assert document_ai.extract(middle, values, core=True) == document_ai.Excerpt(
        text=middle, edition=""
    )


def test_room_zero_gives_beginning_and_end_only():
    values = dataclasses.replace(
        VALUES,
        keywords=("Frist",),
        core_room=dataclasses.replace(VALUES.core_room, at_most=0),
        passages_char=0,
    )
    long = "a" * 2000 + "Frist " * 100 + "e" * 600
    for core in (True, False):
        found = document_ai.extract(long, values, core=core).text
        assert found == "a" * 2000 + document_ai.SEPARATOR + "e" * 600


@pytest.mark.parametrize("room", ["core_room", "passages_char"])
def test_largest_excerpt_is_neither_cut_nor_over_the_bundle(room):
    """The larger of the two rooms counts for the length in the job."""
    largest = registry.ENTRIES["features.facts.core_passages_char"].largest
    assert largest == registry.ENTRIES["features.facts.passages_char"].largest
    small = dataclasses.replace(VALUES.core_room, at_most=0)
    values = dataclasses.replace(VALUES, keywords=("Frist",), core_room=small, passages_char=0)
    value = largest if room == "passages_char" else dataclasses.replace(small, at_most=largest)
    values = dataclasses.replace(values, **{room: value})
    found = document_ai.extract("Frist " * 50_000, values, core=room == "core_room").text
    assert largest < len(found) <= values.extract_at_most
    assert values.extract_at_most + document_ai.HEADER_CHAR <= values.bundle_max_char


def test_short_text_goes_whole_and_not_by_words():
    at_most = VALUES.beginning_char + VALUES.core_room.at_most + VALUES.end_char
    whole = document_ai.extract("Frist ".ljust(at_most, "x"), VALUES, core=True)
    assert len(whole.text) == at_most and not whole.edition
    # One character more is too long, also without a single hit.
    long = document_ai.extract("x" * (at_most + 1), VALUES, core=True)
    assert long.edition == VALUES.core_edition
    assert long.text == "x" * 2000 + document_ai.SEPARATOR + "x" * 600


NUMBERS = ["1.250.000,00", "1 250 000", "1\u00a0250\u00a0000", "12.03.2024"]


@pytest.mark.parametrize("core", [True, False])
@pytest.mark.parametrize("number", NUMBERS)
def test_excerpt_has_a_number_whole_or_not_at_all(number, core):
    """At the end of the beginning, at the start of the end and around the keyword."""
    values = dataclasses.replace(
        VALUES,
        keywords=("Frist",),
        beginning_char=50,
        core_room=word_places.Room(before=20, after=20, at_most=60),
        passages_char=500,
        end_char=30,
    )
    for shift in range(len(number) + 1):
        at_beginning = "a" * (49 - shift) + f" {number} " + "b" * 900
        at_end = "c" * 900 + f" {number} " + "d" * (29 - shift)
        for text_, found in (
            (at_beginning + "e" * 100, False),
            ("a" * 100 + at_end, False),
            # With a keyword nearby the number is in the place instead.
            (at_beginning.replace(" b", " Frist b") + "e" * 100, True),
            ("a" * 100 + at_end.replace("c ", "c Frist "), True),
        ):
            excerpt = document_ai.extract(text_, values, core=core)
            assert excerpt.edition and len(excerpt.text) <= values.extract_at_most
            rest = excerpt.text.replace(number, "")
            assert not re.search(r"\d", rest), (shift, excerpt.text)
            assert number in excerpt.text or not found, (shift, excerpt.text)


def test_excerpt_of_digits_only_stays_within_the_limit():
    for text_ in ("7" * 20_000, "7 " * 10_000, "Frist 77.77" * 2000):
        for core in (True, False):
            found = document_ai.extract(text_, VALUES, core=core)
            assert found.edition and len(found.text) <= VALUES.extract_at_most


def test_rare_keyword_far_behind_reaches_the_facts_job(world):
    world.dossier(keywords_read=True)
    world.file("D/a.txt", "x" * 3000 + "Datum 1. " * 2000 + "y" * 5000 + "Summe 4711" + "z" * 5000)
    world.run()
    assert "Summe 4711" in world.jobs[0]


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


def test_core_document_with_many_dates_keeps_all():
    text_ = " ".join(f"{day:02d}.03.2025" for day in range(1, 21))
    marks = document_ai.marks(text_, values=VALUES, read_day=None, change=None, core=True)
    assert marks.timeline is None
    assert marks.allowed == {date(2025, 3, day) for day in range(1, 21)}
    # A date field of a template stays none.
    marks = document_ai.marks(
        text_, values=VALUES, read_day=date(2025, 3, 20), change=date(2025, 3, 18), core=True
    )
    assert marks.date_fields == (date(2025, 3, 19), date(2025, 3, 20))
    assert marks.allowed == {date(2025, 3, day) for day in range(1, 19)}


@pytest.mark.parametrize("again", [False, True])
def test_middle_deadline_of_many_dates_stays_in_a_core_document_only(world, again):
    """Also if the document is only answered in the follow-up question."""
    world.dossier(keywords_read=True)
    text_ = "Termine: " + ", ".join(f"{day:02d}.03.2025" for day in range(1, 21))
    core = world.file("Vertrag/v.txt", text_)
    other = world.file("D/plan.txt", text_)
    days = ["2025-03-01", "2025-03-10", "2025-03-20", "2025-04-01"]
    facts = {
        "document_date": "2025-03-05",
        "appointments": [{"type": "Lieferung", "from": day} for day in days],
    }
    first = [regular(facts=facts, without={core, other})] if again else []
    world.run(*first, regular(facts=facts))
    found = {t: world.facts()[t].facts for t in (core, other)}
    # The last day is not in the text.
    assert [a["from"] for a in found[core]["appointments"]] == days[:3]
    assert [a["from"] for a in found[other]["appointments"]] == [days[0], days[2]]
    assert found[core]["document_date"] == "2025-03-05"
    assert not found[other].get("document_date")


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


def test_text_of_the_cache_goes_into_the_job(world):
    world.dossier()
    total = world.file("Vertrag/v.txt", "Der ganze Text am 01.12.2026")
    was_read = document_ai.text_read(world.work_dir, total)
    assert was_read.text == "Der ganze Text am 01.12.2026"
    world.run(regular(facts={"appointments": [{"type": "Lieferung", "from": "2026-12-01"}]}))
    [job] = world.jobs
    assert "Der ganze Text" in job
    assert "Date: 2026-11-20" in job  # file date goes along
    line = world.facts()[total]
    assert line.facts["appointments"][0]["from"] == "2026-12-01"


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


def test_only_an_entry_with_text_counts(world):
    world.dossier()
    total = world.file("Mails/m.msg", "Rumpf der Mail")
    assert document_ai.text_read(world.work_dir, total).text == "Rumpf der Mail"
    empty = world.file("Mails/leer.msg", "  ")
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
    world.dossier(keywords_read=True)
    world.file("D/a.txt", "Text")
    result = world.run(dry=True)
    assert result.documents == 1 and world.facts() == {}


# --- Run: acceptance cases -----------------------------------------------------------------------


def test_process_writes_index_and_html(world):
    """Keywords in the index, page new, no queue, lock or process."""
    world.dossier()
    world.file("Vertrag/v.txt", "Vertrag über eine Lieferung")
    result = world.run(regular(keywords=["Lieferung", "Vertrag"]))
    assert result.error is None and not result.halt
    assert world.index().is_file()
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
    assert not result.halt and not result.page
    assert not world.index().exists()


def test_process_broken_bundle_stays_open(world):
    world.dossier()
    total = world.file("D/a.txt", "A")
    result = world.run(text("das ist keine Antwort"))
    assert not result.halt and total not in world.keywords()
    assert world.open() == 1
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
    a, b, c = (world.file(f"D/{name}.txt", name) for name in "abc")
    world.run(regular(without={b, c}), regular(without={b}))
    assert [totals(j) for j in world.jobs] == [[a, b, c], [b, c]]
    assert world.keywords()[b].without and world.facts()[b].facts == {}
    assert world.facts()[c].facts["document_type"] == "Vertrag"
    world.run(run=RUN_2)
    assert len(world.jobs) == 2


def test_index_counts_documents_without_facts(world):
    """Left out twice and answered without a find both count; what has facts does not."""
    world.dossier()
    a, b, c = (world.file(f"D/{name}.txt", name) for name in "abc")

    def answer(job: str) -> domain.AiAnswer:
        return in_lines(
            job, {a: {"keywords": ["x"]}, c: {"keywords": ["x"], "document_type": "Vertrag"}}
        )

    world.run(answer, regular(without={b}))
    assert world.facts()[a].facts["parties"] == [] and world.facts()[b].facts == {}
    index = world.index().read_text(encoding="utf-8")
    assert "von der KI ohne Angaben (z. B. Art, Datum, Beteiligte, Beträge): 2 ·" in index


def test_index_without_the_number_if_facts_are_switched_off(world):
    world.dossier()
    total = world.file("D/a.txt", "a")
    ai_cache.facts_save(
        world.book,
        checksum=total,
        facts={},
        job="earlier",
        total_look_up=False,
        model="example",
    )
    world.run(facts=False)
    assert "ohne Angaben" not in world.index().read_text(encoding="utf-8")


def test_answer_in_a_code_block_and_with_an_unknown_number(world, caplog):
    world.dossier()
    a = world.file("D/a.txt", "A")
    raw = "```\n=== 1\nkeywords: Eins | | eins |  Zwei \n=== 2\nkeywords: Geheim\n=== end\n```"
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        world.run(text(raw), facts=False)
    save = world.keywords()
    assert set(save) == {a} and save[a].keywords == ("Eins", "Zwei")
    # Only the number goes into the log: the lines contain content of the documents
    assert "[AI] Documents: 2 unreadable line(s) in the answer discarded." in caplog.text
    assert "Geheim" not in caplog.text and len(world.jobs) == 1


def test_broken_line_loses_only_itself(world):
    world.dossier()
    a = world.file("D/a.txt", "Lieferung am 01.12.2026")
    b = world.file("D/b.txt", "B")
    raw = (
        "=== 1\nkeywords: Eins\nparty: Kunde | A GmbH | Weg 1 | zu viel\nUnsinn\n"
        "document_type: Vertrag\nappointment: Lieferung | 2026-12-01\n"
        "=== 2\nkeywords: Zwei\nnumber: Nr. | N-7\n=== end"
    )
    world.run(text(raw))
    assert len(world.jobs) == 1
    facts = world.facts()
    assert facts[a].facts["document_type"] == "Vertrag" and facts[a].facts["parties"] == []
    assert [t["from"] for t in facts[a].facts["appointments"]] == ["2026-12-01"]
    assert facts[b].facts["numbers"] == [{"type": "Nr.", "value": "N-7"}]
    assert {t: k.keywords for t, k in world.keywords().items()} == {a: ("Eins",), b: ("Zwei",)}


def test_cut_off_answer_asks_once_more_with_the_last_document(world):
    world.dossier(keywords_read=True)
    a, b, c = (world.file(f"D/{name}.txt", name) for name in "abc")
    raw = "=== 1\ndocument_type: Vertrag\n=== 2\ndocument_type: Rechnung\nnumber: Nr. | N-"
    world.run(text(raw), regular(facts={"document_type": "Angebot"}))
    assert [totals(j) for j in world.jobs] == [[a, b, c], [b, c]]
    types = {t: line.facts["document_type"] for t, line in world.facts().items()}
    assert types == {a: "Vertrag", b: "Angebot", c: "Angebot"}


def test_cut_off_follow_up_keeps_what_is_readable_and_leaves_the_rest_open(world, caplog):
    """What the AI did not get to is not "without facts": the follow-up is a failed attempt."""
    world.dossier(keywords_read=True)
    a, b, c = (world.file(f"D/{name}.txt", name) for name in "abc")
    again = "=== 1\ndocument_type: Rechnung\nnumber: Nr. | N-7\namount: Summe | 1.2"
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        world.run(text("=== 1\ndocument_type: Ver"), text(again))
    assert [totals(j) for j in world.jobs] == [[a, b, c], [a, b, c]]
    facts = world.facts()
    assert set(facts) == {a} and world.open() == 2
    assert facts[a].facts["document_type"] == "Rechnung"
    assert facts[a].facts["numbers"] == [{"type": "Nr.", "value": "N-7"}]
    assert facts[a].facts["amounts"] == []  # the last line is half an amount
    assert [v.result for v in world.attempts()] == [domain.Result.OK, domain.Result.ERROR]
    assert "[AI] Documents: batch stays open (error)." in caplog.text


def test_follow_up_cut_off_right_after_a_head_leaves_that_document_open(world):
    world.dossier(keywords_read=True)
    a, b, c = (world.file(f"D/{name}.txt", name) for name in "abc")
    again = "=== 1\ndocument_type: Rechnung\n=== 2"
    world.run(text("=== end"), text(again))
    assert set(world.facts()) == {a} and world.open() == 2


@pytest.mark.parametrize("again", ["=== 1", "=== 1\ndocument_type: Ver"])
def test_follow_up_about_one_document_that_leaves_nothing_readable_keeps_it_open(world, again):
    """The usual case after a break-off: only the last document is asked again."""
    world.dossier(keywords_read=True)
    a, b = (world.file(f"D/{name}.txt", name) for name in "ab")
    first = "=== 1\ndocument_type: Rechnung\n=== 2\ndocument_type: Ver"
    world.run(text(first), text(again))
    assert [totals(j) for j in world.jobs] == [[a, b], [b]]
    assert set(world.facts()) == {a} and world.open() == 1
    assert [v.result for v in world.attempts()] == [domain.Result.OK, domain.Result.ERROR]


def test_follow_up_cut_off_in_the_last_document_counts(world):
    """The AI got to every document: what is readable counts, what is missing is "without"."""
    world.dossier(keywords_read=True)
    a, b, c = (world.file(f"D/{name}.txt", name) for name in "abc")
    again = "=== 1\ndocument_type: Rechnung\n=== 3\ndocument_type: Vertrag\nnumber: Nr. | N-"
    world.run(text("=== end"), text(again))
    facts = world.facts()
    assert [facts[t].facts.get("document_type") for t in (a, b, c)] == ["Rechnung", None, "Vertrag"]
    assert facts[b].facts == {} and facts[c].facts["numbers"] == [] and world.open() == 0
    assert [v.result for v in world.attempts()] == [domain.Result.OK] * 2


def test_cut_off_follow_up_ends_after_two_attempts(world):
    """If the follow-up gets nowhere twice at the same state, the documents are given up."""
    world.dossier()
    for name in "ab":
        world.file(f"D/{name}.txt", name)
    switch = task_list.Switch(facts=True, facts_value=VALUES.facts_value())

    def items(run: str) -> list[task_list.Item]:
        built = task_list.build(world.round, world.book, now=NIGHT, switch=switch, run=run)
        return [p for p in built.item if p.step is domain.AiStep.DOCUMENTS and p.end is None]

    for run in (RUN, RUN_2):
        [item] = items(run)
        world.run(text("=== end"), text("=== 1\nnumber: N"), run=run, inputs=item.inputs)
    results = [v.result for v in world.attempts()]
    assert results == [domain.Result.OK, domain.Result.ERROR] * 2
    assert world.facts() == {} and items("ki_runde-20261125T230000-abcdef") == []


def test_entry_without_facts_is_answered_but_its_keywords_are_missing(world):
    world.dossier()
    a = world.file("D/a.txt", "A")
    world.run(text("=== 1\n=== end"), text("=== 1\nkeywords: Eins\n=== end"))
    assert world.keywords()[a].keywords == ("Eins",)
    assert world.facts()[a].facts["document_type"] == ""
    assert "## Keywords" in world.jobs[1] and "## Facts" not in world.jobs[1]


def test_empty_keywords_line_is_an_answer(world):
    world.dossier()
    a = world.file("D/a.txt", "A")
    world.run(text("=== 1\nkeywords:\n=== end"), facts=False)
    assert world.keywords()[a].without and len(world.jobs) == 1


def test_reference_and_renamed_location_field(world):
    world.dossier(keywords_read=True)
    a = world.file("D/a.txt", "A")
    values = document_ai.Values(location="place_of_work", reference="Gehört zu?")
    raw = "=== 1\nreference: Angebot 7\nplace_of_work: Weg 1 | 12345 | Musterstadt\n=== end"
    world.run(text(raw), values=values)
    assert "\nplace_of_work: <street> | <postal code> | <location>\n" in world.jobs[0]
    facts = world.facts()[a].facts
    assert facts["reference"] == "Angebot 7"
    assert facts["place_of_work"] == {
        "street": "Weg 1",
        "postal_code": "12345",
        "location": "Musterstadt",
    }


def test_only_the_closing_line_asks_once_more_then_without(world):
    world.dossier()
    a = world.file("D/a.txt", "A")
    world.run(text("=== end"), text("=== end"))
    assert len(world.jobs) == 2 and world.open() == 0
    assert world.facts()[a].facts == {} and world.keywords()[a].without


@pytest.mark.parametrize(
    "raw", ['{"1": {"facts": {"document_type": "Vertrag"}}}', "Sorry, I cannot do that.", ""]
)
def test_answer_without_a_head_is_a_failed_attempt(world, raw):
    world.dossier()
    world.file("D/a.txt", "A")
    world.run(text(raw))
    assert world.facts() == {} and world.keywords() == {} and world.open() == 1
    assert [v.result for v in world.attempts()] == [domain.Result.ERROR]


def test_unusable_answer_leaves_bundle_open_next_one_runs(world):
    world.dossier()
    only_then = [world.file(f"D/{num}.txt", f"T{num}") for num in range(2)]
    second = world.file("D/9.txt", "T9")
    values = document_ai.Values(
        location=LOCATION, date_patterns=GERMAN_DATES, bundle_max_documents=2
    )
    result = world.run(text("{broken"), facts=False, values=values)
    save = world.keywords()
    assert second in save and not set(only_then) & set(save)
    assert not result.halt and world.open(facts=False) == 2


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


def test_stop_error_in_the_follow_up_of_the_keywords_keeps_the_first_answer(world):
    world.dossier()
    a = world.file("D/a.txt", "A")
    b = world.file("D/b.txt", "B")

    def only_facts_for_b(job: str) -> domain.AiAnswer:
        result = {
            a: {"keywords": ["A"], "document_type": "Vertrag"},
            b: {"document_type": "Vertrag"},
        }
        return in_lines(job, result)

    result = world.run(only_facts_for_b, error(ERROR_TYPE.QUOTA))
    assert result.halt
    assert set(world.keywords()) == {a} and set(world.facts()) == {a, b}


def test_max_bundles_limits_the_run(world):
    world.dossier()
    for num in range(5):
        world.file(f"D/{num}.txt", f"T{num}")
    values = document_ai.Values(
        location=LOCATION, date_patterns=GERMAN_DATES, bundle_max_documents=1
    )
    result = world.run(facts=False, values=values, max_bundle=2)
    assert len(world.jobs) == 2 and result.bundle == 2 and world.open(facts=False) == 3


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


def test_keywords_only_job_is_bundled_by_its_excerpts(world):
    """Whole texts of 1 MB each go into one bundle, and the job is the one of the whole texts."""
    world.dossier()
    documents = []
    for num in range(30):
        # Whitespace to fold; the shift puts a blank, a word or its end at the cut
        whole = "x" * (num // 2) + " " + "Lieferung \n\t Montage  " * 45_000
        mail = {"subject": "Hallo", "sender": "a@b.de"} if num % 2 else {}
        total = world.file(f"D/{num:02d}.txt", whole, **mail)
        documents.append(
            ai_jobs.Document(
                checksum=total,
                rel_path=f"D/{num:02d}.txt",
                kind="txt",
                date="2026-11-20",
                text=whole,
                mail=ai_jobs.MailField(from_="a@b.de", subject="Hallo", date="") if mail else None,
                change=CHANGE.date(),
            )
        )
    result = world.run(facts=False)
    assert result.bundle == 1 and len(world.keywords()) == 30
    expected = ai_jobs.document_job(
        documents,
        keywords=VALUES.keyword,
        company=ai_jobs.Company(
            name=world.round.value("company.name"), tag=world.round.value("company.tag")
        ),
        extract_char=VALUES.extract_char,
        read_day=WAS_READ.date(),
        date_field_days=VALUES.date_field_days,
    )
    assert world.jobs == [expected.text]


def test_facts_of_another_version_are_open_once_and_stay_in_the_index_until_then(world):
    world.dossier(keywords_read=True)
    total = world.file("D/a.txt", "A")
    old = {"numbers": [{"type": "Nr.", "value": "N-7"}]}
    world.run(regular(facts=old))
    index = world.index().read_text(encoding="utf-8")
    assert "ohne Angaben" not in index
    different = dataclasses.replace(VALUES, hints=("Summen netto.",))
    world.run(error(ERROR_TYPE.QUOTA), values=different, run=RUN_2)
    assert world.facts()[total].facts["numbers"] == old["numbers"]
    assert world.index().read_text(encoding="utf-8") == index
    world.run(regular(facts=old), values=different, run=RUN_2)
    asked = len(world.jobs)
    assert world.run(values=different, run=RUN_2).already == 1 and len(world.jobs) == asked == 3


def test_other_version_is_read_again_in_the_normal_run(world):
    world.dossier(keywords_read=True)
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
    assert len(world.jobs) == 2 and result.facts == 1 and world.open(values=different) == 0
    assert "- Summen netto." in world.jobs[1]
    assert world.facts()[total].job == ai_jobs.version(different.facts_value())


def _switch(values: document_ai.Values) -> task_list.Switch:
    return task_list.Switch(
        facts=True,
        facts_value=values.facts_value(),
        words=values.core_edition,
        total_from=values.total_from,
    )


@pytest.mark.parametrize(
    "change",
    [
        {"keywords": ("Abnahme",)},
        {"core_room": dataclasses.replace(VALUES.core_room, before=300)},
        {"core_room": dataclasses.replace(VALUES.core_room, after=300)},
        {"core_room": dataclasses.replace(VALUES.core_room, at_most=5000)},
        # Now the core document goes whole.
        {"core_room": dataclasses.replace(VALUES.core_room, at_most=20_000)},
    ],
)
def test_task_list_and_documents_step_agree(world, change):
    """A changed list or value makes the long core document due; after the reading nothing is."""
    world.dossier(keywords_read=True)
    long = "x" * (VALUES.extract_at_most + 1)
    core = world.file("D/Vertrag lang.txt", long)
    others = [
        world.file("D/Vertrag kurz.txt", "kurz"),
        world.file("D/Brief lang.txt", long + "x"),
        world.file("D/Brief kurz.txt", "Brief"),
    ]
    world.notes(f"# Notizen\n\n## Änderungen an der Akte\n- 2026-11-20 10:00 Anna: {long}\n")
    world.run()
    version = ai_jobs.version(VALUES.facts_value())
    before = world.facts()
    by_core = f"{version}:{VALUES.core_edition}"
    by_other = f"{version}:{word_places.edition(VALUES.keywords, VALUES.other_room)}"
    (note,) = before.keys() - {core, *others}
    assert [before[t].job for t in (core, *others)] == [by_core, version, by_other, version]
    assert before[note].job == by_other

    changed = dataclasses.replace(VALUES, passages_char=2000, **change)

    def due(run: str) -> list[tuple[str, ...]]:
        items = task_list.build(
            world.round, world.book, now=NIGHT, switch=_switch(changed), run=run
        )
        return [p.documents for p in items.item if p.step is domain.AiStep.DOCUMENTS]

    assert due(RUN_2) == [(core,)]
    asked = len(world.jobs)
    world.run(values=changed, run=RUN_2)
    assert [totals(job) for job in world.jobs[asked:]] == [[core]]
    after = world.facts()
    whole = len(long) <= 2000 + changed.core_room.at_most + 600
    assert after[core].job == (version if whole else f"{version}:{changed.core_edition}")
    assert {t: after[t] for t in (*others, note)} == {t: before[t] for t in (*others, note)}
    assert due("ki_runde-20261125T230000-abcdef") == [] and world.open(values=changed) == 0


def test_document_read_as_another_one_is_read_again_as_core_document(world):
    """The edition of the smaller room does not fit, whether the text now goes whole or not."""
    world.dossier(keywords_read=True)
    long = [world.file(f"D/Brief {n}.txt", "x" * n) for n in (6000, 20_000)]
    short = world.file("D/Brief.txt", "x" * 5000)
    world.run()
    cache = world.facts()
    version = ai_jobs.version(VALUES.facts_value())

    def is_open(total: str, *, core: bool) -> bool:
        return task_list.open_questions(
            total,
            keywords={},
            facts=cache,
            with_facts=True,
            edition=version,
            words=VALUES.core_edition,
            core=core,
        )[1]

    assert [is_open(total, core=True) for total in (*long, short)] == [True, True, False]
    assert not any(is_open(total, core=False) for total in (*long, short))


def test_long_text_without_an_answer_keeps_the_list(world):
    """Stored as "without" it still opens when the list changes."""
    world.dossier(keywords_read=True)
    core = world.file("D/Vertrag.txt", "x" * (VALUES.extract_at_most + 1))
    world.run(text("=== end"), text("=== end"))
    assert world.facts()[core].facts == {}
    assert world.open() == 0
    assert world.open(values=dataclasses.replace(VALUES, keywords=())) == 1


@pytest.mark.parametrize("looked_up", [True, False])
@pytest.mark.parametrize("change", [{"keywords": ("Abnahme",)}, {"hints": ("Summen netto.",)}])
def test_read_again_and_left_out_twice_keeps_the_earlier_facts(world, caplog, change, looked_up):
    world.dossier(keywords_read=True)
    core = world.file("D/Vertrag.txt", "x" * (VALUES.extract_at_most + 1))
    ai_cache.facts_save(
        world.book,
        checksum=core,
        facts=QUOTE,
        job=f"{ai_jobs.version(VALUES.facts_value())}:{VALUES.core_edition}",
        total_look_up=looked_up,
        model="earlier",
    )
    changed = dataclasses.replace(VALUES, **change)
    assert world.open(values=changed) == 1
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        world.run(regular(without={core}), regular(without={core}), values=changed)
    line = world.facts()[core]
    assert (line.facts, line.total_look_up, line.model) == (QUOTE, looked_up, "earlier")
    assert line.job == f"{ai_jobs.version(changed.facts_value())}:{changed.core_edition}"
    assert "[AI] Documents: 1 left out twice, earlier facts kept." in caplog.text
    world.run(values=changed, run=RUN_2)
    assert len(world.jobs) == 2
    items = task_list.build(world.round, world.book, now=NIGHT, switch=_switch(changed), run=RUN_2)
    assert domain.AiStep.DOCUMENTS not in [p.step for p in items.item]


def test_note_read_again_and_left_out_twice_keeps_the_earlier_facts(world):
    world.dossier(keywords_read=True)
    world.notes(NOTES)
    world.run()
    [before] = world.facts().values()
    changed = dataclasses.replace(VALUES, hints=("Summen netto.",))
    world.run(text("=== end"), text("=== end"), values=changed, run=RUN_2)
    [after] = world.facts().values()
    assert before.facts and after.facts == before.facts
    assert after.job == ai_jobs.version(changed.facts_value()) and world.open(values=changed) == 0


def test_look_up_of_the_total_keeps_the_edition(world):
    world.dossier(keywords_read=True)
    quote = world.file("D/Vertrag.txt", "x" * (LOOK_UP.extract_at_most + 1))
    world.run(regular(facts=QUOTE), look_up([]), values=LOOK_UP)
    line = world.facts()[quote]
    version = ai_jobs.version(LOOK_UP.facts_value())
    assert line.total_look_up and line.job == f"{version}:{LOOK_UP.core_edition}"
    assert world.open(values=LOOK_UP) == 0


def test_broken_answer_leaves_facts_open(world):
    world.dossier()
    world.file("D/a.txt", "A")
    world.run(text("[]"))
    assert world.facts() == {} and world.keywords() == {}
    assert world.run(run=RUN_2, dry=True).documents == 1


# --- Many dates: read as another document, later a core document ----------------------------------

DAYS = [f"2025-03-{day:02d}" for day in range(1, 21)]
PLAN = "Termine: " + ", ".join(f"{day:02d}.03.2025" for day in range(1, 21))
PLAN_FACTS = {"appointments": [{"type": "Lieferung", "from": day} for day in DAYS]}
CUT = [DAYS[0], DAYS[-1]]


def _days(world: World, total: str) -> list[str]:
    return [a["from"] for a in world.facts()[total].facts.get("appointments", [])]


def _asks(world: World, *answers: Responder, **more: Any) -> int:
    """Runs the documents step; how many sessions it took."""
    before = len(world.jobs)
    world.run(*answers, **more)
    return len(world.jobs) - before


def _documents_due(world: World, values: document_ai.Values = VALUES) -> list[tuple[str, ...]]:
    items = task_list.build(world.round, world.book, now=NIGHT, switch=_switch(values), run=RUN_2)
    return [p.documents for p in items.item if p.step is domain.AiStep.DOCUMENTS]


def _move(world: World, from_: str, to: str) -> None:
    files = world.files["4711"]
    files[to] = files.pop(from_)
    world.manifest_write()


SAME_ROOM = dataclasses.replace(
    VALUES,
    core_room=dataclasses.replace(VALUES.other_room, at_most=3000),
    passages_char=3000,
)


@pytest.mark.parametrize("to", ["D/Vertrag plan.txt", "Vertrag/plan.txt"])
@pytest.mark.parametrize(
    ("content", "values"),
    [
        (PLAN, VALUES),
        # A long text whose excerpt is the same for a core document.
        (PLAN + " " + "x" * 9000, SAME_ROOM),
    ],
    ids=["short", "long"],
)
def test_many_dates_are_read_again_once_as_core_document(world, content, values, to):
    world.standard = regular(facts=PLAN_FACTS)
    world.dossier(keywords_read=True)
    total = world.file("D/plan.txt", content)
    assert _asks(world, values=values) == 1 and _days(world, total) == CUT
    # As it is, it is not asked again.
    assert _documents_due(world, values) == [] and _asks(world, values=values) == 0
    _move(world, "D/plan.txt", to)
    assert _documents_due(world, values) == [(total,)]
    assert _asks(world, values=values, run=RUN_2) == 1 and _days(world, total) == DAYS
    assert _documents_due(world, values) == [] and _asks(world, values=values) == 0


def test_same_content_in_two_cases_keeps_all_dates(world):
    """Another document in one case, a core document in the other; also after a new version of
    the job, whichever comes first."""
    world.standard = regular(facts=PLAN_FACTS)
    for number, rel_path in ((1, "Vertrag/plan.txt"), (2, "Anlagen/plan.txt")):
        world.dossier(number, keywords_read=True)
        total = world.file(rel_path, PLAN, number=number, total=_total(PLAN))
    changed = dataclasses.replace(VALUES, hints=("Summen netto.",))
    for values in (VALUES, changed):
        assert _asks(world, number=2, values=values) == 1 and _days(world, total) == CUT
        assert _asks(world, number=1, values=values) == 1 and _days(world, total) == DAYS
        assert _asks(world, number=2, values=values) == 0
        assert _asks(world, number=1, values=values) == 0
        assert _days(world, total) == DAYS and _documents_due(world, values) == []


@pytest.mark.parametrize("read_before", [False, True])
def test_core_document_with_many_dates_left_out_twice_is_not_due(world, read_before):
    world.dossier(keywords_read=True)
    total = world.file("D/plan.txt", PLAN)
    if read_before:
        world.run(regular(facts=PLAN_FACTS))
    _move(world, "D/plan.txt", "Vertrag/plan.txt")
    omitted = regular(without={total})
    assert _asks(world, omitted, omitted) == 2
    assert _days(world, total) == (CUT if read_before else [])
    assert _documents_due(world) == [] and _asks(world, run=RUN_2) == 0


def test_other_document_with_many_dates_left_out_twice_is_open_as_core_document(world):
    """A new version of the job leaves the two dates of the earlier reading: they stay marked."""
    world.dossier(keywords_read=True)
    total = world.file("D/plan.txt", PLAN)
    world.run(regular(facts=PLAN_FACTS))
    changed = dataclasses.replace(VALUES, hints=("Summen netto.",))
    omitted = regular(without={total})
    assert _asks(world, omitted, omitted, values=changed) == 2 and _days(world, total) == CUT
    assert _documents_due(world, changed) == []
    _move(world, "D/plan.txt", "Vertrag/plan.txt")
    assert _asks(world, regular(facts=PLAN_FACTS), values=changed, run=RUN_2) == 1
    assert _days(world, total) == DAYS and _documents_due(world, changed) == []


# --- Notes ---------------------------------------------------------------------------------------

NOTES = (
    "# Notizen\n\n## Änderungen an der Akte\n\n"
    "- 2026-12-01 14:30 Müller: Der Termin am 10.12.2026 fällt aus\n"
)


def test_documents_read_the_notes_of_the_dossier(world):
    world.dossier()
    world.file("D/a.txt", "Lieferung am 10.12.2026")
    world.notes(NOTES)
    [note] = human_task.note_read(world.folder(), dossier_publish.notes_blocks())
    revoke = {"revokes": [{"group": "appointment", "type": "Lieferung", "value": "2026-12-10"}]}
    world.run(regular(), regular(facts=revoke))
    note_job = world.jobs[1]
    assert "Der Termin am 10.12.2026 fällt aus" in note_job
    assert "## Keywords" not in note_job and "revokes" in note_job
    assert world.facts()[note.checksum].facts["revokes"] == revoke["revokes"]
    assert note.checksum not in world.keywords()
    world.run(run=RUN_2)
    assert len(world.jobs) == 2


def test_only_lines_that_are_facts_are_read_and_without_their_mark(world):
    world.dossier(keywords_read=True)
    lines = (
        "- 2026-12-03 10:00 Müller: [b00000?] wieder offen",
        "- 2026-12-02 10:00 Müller: [c00000-] ist egal",
        "- 2026-12-01 11:00 Müller: [a3f9c1] Lieferung am 10.12.2026",
        "- 2026-12-01 10:00 Müller: [b00000] Abnahme am 11.12.2026",
        "- 2026-12-01 09:00 Müller: [d00000]",
    )
    world.notes("# Notizen\n\n## Änderungen an der Akte\n\n" + "\n".join(lines) + "\n")
    notes = human_task.note_read(world.folder(), dossier_publish.notes_blocks())
    world.run()
    [job] = world.jobs
    assert "Lieferung am 10.12.2026" in job and "[a3f9c1" not in job
    assert not any(text in job for text in ("wieder offen", "ist egal", "Abnahme am"))
    assert set(world.facts()) == {notes[2].checksum}
    items = task_list.build(world.round, world.book, now=NIGHT, switch=_switch(VALUES))
    assert domain.AiStep.DOCUMENTS not in [p.step for p in items.item]


def test_a_line_superseded_under_another_id_of_the_finding_is_not_read(world):
    world.dossier(keywords_read=True)
    found = findings.Finding(
        id="a3f9c1",
        also=("b00000",),
        kind=findings.UNCLEAR,
        subject="Delivery",
        places=(findings.Place(checksum="", rel_path="a.txt", date="", value="soon"),),
        what="",
        found_by="workplace",
        found_on="2026-11-23",
    )
    parts = {dossier_parts.FINDINGS: findings.dump([found])}
    dossier_parts.change(world.folder(), lambda _: dossier_parts.Change(parts=parts))
    world.notes(
        "# Notizen\n\n## Änderungen an der Akte\n\n"
        "- 2026-12-03 10:00 Müller: [a3f9c1?] wieder offen\n"
        "- 2026-12-01 10:00 Müller: [b00000] Abnahme am 11.12.2026\n"
    )
    world.run()
    assert world.jobs == []


def test_a_step_does_not_load_the_facts_of_other_cases(world, monkeypatch):
    """Only the documents and notes of the own case are loaded: before the bundles, for the
    look-up (documents only) and after the bundles; the stored ones are still found."""
    world.dossier(4711)
    world.dossier(4712)
    foreign = world.file("X/b.txt", "foreign", number=4712)
    world.run(number=4712)
    own = world.file("D/a.txt", "own")
    world.notes(NOTES)
    [note] = human_task.note_read(world.folder(), dossier_publish.notes_blocks())
    assert foreign in world.facts() and foreign in world.keywords()

    loaded: dict[str, list[set[str]]] = {"facts_load": [], "keywords_load": []}

    def record(name: str) -> None:
        load = getattr(ai_cache, name)

        def recorded(*args, **more):
            result = load(*args, **more)
            loaded[name].append(set(result))
            return result

        monkeypatch.setattr(document_ai.ai_cache, name, recorded)

    # The page is not part of the step's own loading
    monkeypatch.setattr(document_ai.dossier_publish, "web_page", lambda *_args, **_more: True)
    for name in loaded:
        record(name)
    world.run()
    assert loaded["facts_load"] == [set(), {own}, {own, note.checksum}]
    assert loaded["keywords_load"] == [set(), {own}]
    asked = len(world.jobs)
    result = world.run(run=RUN_2)
    assert len(world.jobs) == asked and result.already == 2 and world.open() == 0


def test_note_of_another_version_is_read_again(world):
    world.dossier(keywords_read=True)
    world.notes(NOTES)
    [note] = human_task.note_read(world.folder(), dossier_publish.notes_blocks())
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


# --- Documents without text ----------------------------------------------------------------------


def test_document_without_text_is_not_open(world):
    """As in the task list: nothing is asked and nothing is stored for it."""
    world.dossier()
    world.file("D/leer.txt", "  ")
    result = world.run()
    assert (result.documents, world.open()) == (0, 0) and world.jobs == []
    assert world.facts() == {} and world.keywords() == {}
    switch = task_list.Switch(facts=True, facts_value=VALUES.facts_value())
    items = task_list.build(world.round, world.book, now=NIGHT, switch=switch, run=RUN)
    assert domain.AiStep.DOCUMENTS not in [p.step for p in items.item]


# --- Follow-up reading of the offer total ---------------------------------------------------------

LOOK_UP = document_ai.Values(
    location=LOCATION, date_patterns=GERMAN_DATES, lists=LISTS, total_from=("eigenes Angebot",)
)
QUOTE = {"document_type": "eigenes Angebot"}


def look_up(amounts: list[dict[str, Any]], *, without: set[str] = frozenset()) -> Responder:
    def answers(job: str) -> domain.AiAnswer:
        assert "# Read amounts" in job
        return in_lines(job, {s: {"amounts": amounts} for s in totals(job) if s not in without})

    return answers


def test_look_up_job_english():
    document = ai_jobs.Document(
        checksum="a" * 64,
        rel_path="A/offer.txt",
        kind="offer",
        date="2026-01-01",
        text="Offer 12,000 EUR",
    )
    job = document_ai.look_up_job([document], LOOK_UP).text
    assert job.startswith("# Read amounts\n")
    assert ai_jobs.language_line() in job
    assert job.index("## Answer") < job.index(ai_jobs.language_line()) < job.index("## Entries")
    assert not re.search("[äöüÄÖÜß]", job)


def test_look_up_job_asks_for_the_amount_line_of_the_documents_job():
    documents = [
        ai_jobs.Document(checksum=c * 64, rel_path=f"A/{c}.txt", kind="", date="", text="Offer")
        for c in "ba"
    ]
    job = document_ai.look_up_job(documents, LOOK_UP)
    full = ai_jobs.document_job(documents, facts=LOOK_UP.facts_value())
    assert [f for f in full.fields if f.name == "amount"] == list(job.fields)
    assert job.checksums == ("b" * 64, "a" * 64)
    lines = job.text.splitlines()
    assert [z for z in lines if re.match(r"\w+: <", z)] == [
        "amount: <type> | <value with currency> | <net yes/no>"
    ]
    assert "=== 1" in lines and "Checksum" not in job.text and "{" not in job.text
    assert "### Entry 1\nPath: A/b.txt\n\nOffer\n" in job.text


def _quote_was_read(
    world: World,
    rel_path: str = "A/angebot.txt",
    content: str = "Angebot über 12.000 €",
    **more: Any,
) -> str:
    total = world.file(rel_path, content, **more)
    ai_cache.facts_save(
        world.book,
        checksum=total,
        facts=QUOTE,
        job=ai_jobs.version(LOOK_UP.facts_value()),
        total_look_up=False,
        model="m",
    )
    return total


def test_follow_up_due_after_store(world):
    world.dossier(keywords_read=True)
    quote = _quote_was_read(world)
    contract = world.file("V/v.txt", "Vertrag")
    cache = dict(world.facts())
    cache[_total("foreign")] = cache[quote]
    cache[contract] = dataclasses.replace(cache[quote], facts={"document_type": "Vertrag"})
    case = manifest.read(world.work_dir, world.dossier_id(4711))

    def due(facts, types=LOOK_UP.total_from) -> list[str]:
        lines = task_list.look_up_due(case, facts, types)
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
    world.dossier(keywords_read=True)
    quote = _quote_was_read(world)
    empty = world.file("A/leer.txt", "  ")
    ai_cache.facts_save(
        world.book,
        checksum=empty,
        facts=QUOTE,
        job=ai_jobs.version(LOOK_UP.facts_value()),
        total_look_up=False,
        model="m",
    )
    world.run(look_up([]), values=LOOK_UP)
    [attempt] = world.attempts()
    assert attempt.unit.inputs == task_list.look_up_inputs([quote])
    world.run(run=RUN_2, values=LOOK_UP)
    assert len(world.jobs) == 1


def test_item_of_the_look_up_alone(world):
    """The item without documents asks the look-up and nothing else: an unread
    document gets no bundle and no attempt."""
    world.dossier(keywords_read=True)
    _quote_was_read(world)
    other = world.file("V/v.txt", "Vertrag")
    ai_cache.facts_save(
        world.book,
        checksum=other,
        facts={"document_type": "Vertrag"},
        job=ai_jobs.version(LOOK_UP.facts_value()),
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
    assert (result.look_up, result.bundle, result.documents) == (1, 1, 0)
    assert world.open(values=LOOK_UP) == 1
    [asked] = world.attempts()
    assert (asked.result, asked.unit.inputs) == (domain.Result.OK, item.inputs)


def test_total_read_afterwards_only_for_total_off(world):
    world.dossier(keywords_read=True)
    quote = world.file("A/angebot.txt", "Angebot über 12.000 €")
    contract = world.file("V/vertrag.txt", "Vertrag")

    def read(job: str) -> domain.AiAnswer:
        return in_lines(job, {quote: QUOTE, contract: {"document_type": "Vertrag"}})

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
    world.dossier(keywords_read=True)
    quote = _quote_was_read(world)
    world.run(look_up([]), values=LOOK_UP)
    assert world.facts()[quote].total_look_up
    assert world.facts()[quote].facts["amounts"] == []
    world.run(run=RUN_2, values=LOOK_UP)
    assert len(world.jobs) == 1


def test_old_row_without_amount_without_new_documents_is_followed_up(world):
    world.dossier(keywords_read=True)
    quote = _quote_was_read(world)
    result = world.run(look_up([{"type": "Angebotssumme", "value": "12.000 €"}]), values=LOOK_UP)
    [job] = world.jobs
    assert "# Read amounts" in job and totals(job) == [quote]
    assert result.documents == 0 and world.facts()[quote].total_look_up


def test_halt_in_the_follow_up_next_run_follows_up(world, caplog):
    world.dossier(keywords_read=True)
    quote = _quote_was_read(world)
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        result = world.run(error(ERROR_TYPE.QUOTA), values=LOOK_UP)
    assert "[AI] Look-up stays open (environment)." in caplog.text
    assert result.halt and not world.facts()[quote].total_look_up
    world.run(look_up([]), run=RUN_2, values=LOOK_UP)
    assert world.facts()[quote].total_look_up


def test_broken_follow_up_answer_next_run_follows_up(world):
    world.dossier(keywords_read=True)
    quote = _quote_was_read(world)
    world.run(text("broken"), values=LOOK_UP)
    assert not world.facts()[quote].total_look_up
    world.run(look_up([]), run=RUN_2, values=LOOK_UP)
    assert world.facts()[quote].total_look_up


def test_broken_follow_up_is_an_error_and_has_an_attempt_limit(world):
    world.dossier(keywords_read=True)
    _quote_was_read(world)
    world.run(text("broken"), values=LOOK_UP)
    world.run(text("broken"), run=RUN_2, values=LOOK_UP)
    assert [v.result for v in world.attempts()] == [domain.Result.ERROR] * 2
    world.run(run="ki_runde-20261125T230000-abcdef", values=LOOK_UP)
    assert len(world.jobs) == 2


AMOUNT = {"type": "Angebotssumme", "value": "12.000 €", "net": "yes"}
AMOUNT_LINE = "amount: Angebotssumme | 12.000 € | yes"


def _three_quotes(world: World) -> list[str]:
    world.dossier(keywords_read=True)
    return [_quote_was_read(world, f"A/{name}.txt") for name in "abc"]


def test_look_up_without_the_document_asks_once_more_then_counts_as_looked_up(world):
    """If a document is missing in the answer, it is asked about once more; missing again, it
    counts as looked up without an amount, and the next run does not ask again."""
    a, b, c = _three_quotes(world)
    result = world.run(
        look_up([AMOUNT], without={b, c}), look_up([AMOUNT], without={c}), values=LOOK_UP
    )
    assert [totals(j) for j in world.jobs] == [[a, b, c], [b, c]]
    facts = world.facts()
    assert all(facts[t].total_look_up for t in (a, b, c))
    assert [facts[t].facts["amounts"] for t in (a, b, c)] == [[AMOUNT], [AMOUNT], []]
    assert (result.look_up, result.bundle) == (3, 2)
    world.run(run=RUN_2, values=LOOK_UP)
    assert len(world.jobs) == 2


def test_look_up_with_only_the_head_is_answered(world):
    world.dossier(keywords_read=True)
    quote = _quote_was_read(world)
    world.run(text("=== 1\n=== end"), values=LOOK_UP)
    assert len(world.jobs) == 1 and world.facts()[quote].total_look_up


def test_look_up_cut_off_asks_again_and_stores_no_amount_twice(world):
    """The document in which the answer broke off is asked about again as a whole; nothing of it
    is stored before. What it already had stays."""
    world.dossier(keywords_read=True)
    a, b = (_quote_was_read(world, f"A/{name}.txt") for name in "ab")
    before = {"type": "Angebotssumme", "value": "", "net": "no"}
    ai_cache.facts_save(
        world.book,
        checksum=b,
        facts={**QUOTE, "amounts": [before]},
        job=ai_jobs.version(LOOK_UP.facts_value()),
        total_look_up=False,
        model="m",
    )
    cut_off = f"=== 1\n{AMOUNT_LINE}\n=== 2\n{AMOUNT_LINE}\namount: Angebotssumme | 1.2"
    world.run(text(cut_off), look_up([AMOUNT]), values=LOOK_UP)
    assert [totals(j) for j in world.jobs] == [[a, b], [b]]
    facts = world.facts()
    assert facts[a].facts["amounts"] == [AMOUNT]
    assert facts[b].facts == {**QUOTE, "amounts": [before, AMOUNT]}


def test_look_up_cut_off_twice_leaves_open_what_was_not_reached(world):
    """The readable amount is stored, once; the documents the AI did not get to stay due."""
    a, b, c = _three_quotes(world)
    cut_off = text(f"=== 1\n{AMOUNT_LINE}\namount: Angebotssumme | 1.2")
    result = world.run(cut_off, cut_off, values=LOOK_UP)
    assert [totals(j) for j in world.jobs] == [[a, b, c], [a, b, c]]
    facts = world.facts()
    assert [facts[t].total_look_up for t in (a, b, c)] == [True, False, False]
    assert facts[a].facts["amounts"] == [AMOUNT] and result.look_up == 1
    assert [v.result for v in world.attempts()] == [domain.Result.OK, domain.Result.ERROR]
    world.run(look_up([AMOUNT]), run=RUN_2, values=LOOK_UP)
    assert totals(world.jobs[-1]) == [b, c]
    assert [world.facts()[t].facts["amounts"] for t in (a, b, c)] == [[AMOUNT]] * 3


def test_look_up_cut_off_in_the_last_document_of_the_second_question_counts(world):
    a, b, c = _three_quotes(world)
    again = f"=== 1\n=== 3\n{AMOUNT_LINE}\namount: Angebotssumme | 1.2"
    result = world.run(text("=== end"), text(again), values=LOOK_UP)
    facts = world.facts()
    assert [facts[t].facts["amounts"] for t in (a, b, c)] == [[], [], [AMOUNT]]
    assert all(facts[t].total_look_up for t in (a, b, c)) and result.look_up == 3


def test_look_up_cut_off_ends_after_two_attempts(world):
    _three_quotes(world)
    for run in (RUN, RUN_2):
        world.run(text("=== end"), text("=== 1\namount: Ange"), run=run, values=LOOK_UP)
    results = [v.result for v in world.attempts()]
    assert results == [domain.Result.OK, domain.Result.ERROR] * 2
    world.run(run="ki_runde-20261125T230000-abcdef", values=LOOK_UP)
    assert len(world.jobs) == 4
    assert not any(line.total_look_up for line in world.facts().values())


@pytest.mark.parametrize("second", [text("broken"), error(ERROR_TYPE.QUOTA)])
def test_look_up_whose_second_question_fails_stays_open(world, second):
    """Without an answer to the second question nobody knows whether there is an amount: only the
    missing document stays due."""
    a, b, c = _three_quotes(world)
    result = world.run(look_up([AMOUNT], without={b}), second, values=LOOK_UP)
    facts = world.facts()
    assert [facts[t].total_look_up for t in (a, b, c)] == [True, False, True]
    assert "amounts" not in facts[b].facts and result.look_up == 2
    world.run(look_up([AMOUNT]), run=RUN_2, values=LOOK_UP)
    assert totals(world.jobs[-1]) == [b] and world.facts()[b].total_look_up


def test_look_up_logs_only_the_number_of_unreadable_lines(world, caplog):
    world.dossier(keywords_read=True)
    quote = _quote_was_read(world)
    raw = f"=== 1\n{AMOUNT_LINE}\nGeheim\nnumber: Geheim | 1\n=== end"
    with caplog.at_level(logging.WARNING, logger="vbkb"):
        world.run(text(raw), values=LOOK_UP)
    assert world.facts()[quote].facts["amounts"] == [AMOUNT]
    assert "[AI] Look-up: 2 unreadable line(s) in the answer discarded." in caplog.text
    assert "Geheim" not in caplog.text


def test_follow_up_only_for_documents_of_the_manifest(world):
    world.dossier(keywords_read=True)
    world.dossier(4712, keywords_read=True)
    _quote_was_read(world, "A/fremd.txt", number=4712)
    world.run(values=LOOK_UP)
    assert world.jobs == []


def test_follow_up_splits_at_the_bundle_limit(world):
    world.dossier(keywords_read=True)
    for num in range(3):
        _quote_was_read(world, f"A/quote{num}.txt")
    values = dataclasses.replace(LOOK_UP, bundle_max_documents=2)
    world.run(look_up([]), look_up([]), values=values)
    assert [len(totals(a)) for a in world.jobs] == [2, 1]


@pytest.mark.parametrize("number", NUMBERS)
def test_look_up_ends_before_a_number(world, number):
    world.dossier(keywords_read=True)
    for shift in range(len(number) + 1):
        content = "x" * (29 - shift) + f" {number} EUR"
        _quote_was_read(world, f"A/{shift:02d}.txt", content)
    world.run(look_up([]), values=dataclasses.replace(LOOK_UP, look_up_max_char=30))
    [job] = world.jobs
    for shift in range(len(number) + 1):
        entry = job.split(f"Path: A/{shift:02d}.txt\n\n")[1].split("\n")[0]
        whole = number if shift == len(number) else ""
        assert entry == "x" * (29 - shift) + f" {whole}"


# --- Items of the task list ----------------------------------------------------------------------


def test_execute_takes_the_item_of_the_task_list(world):
    world.dossier(keywords_read=True)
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
