"""Tests of `rules.date_rule`: which dates a text names and which of them a document supports."""

from datetime import date
from typing import Any

import pytest

from vbkb.render.wording import de as wording_de
from vbkb.render.wording import en as wording_en
from vbkb.render.wording import en_gb as wording_en_gb
from vbkb.render.wording import es as wording_es
from vbkb.rules import date_rule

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
GERMAN_DATES = tuple(wording_de.DEFAULTS["features.facts.date_patterns"])
GERMAN_RANGE_WORDS = tuple(wording_de.DEFAULTS["features.facts.range_words"])
ENGLISH_DATES = tuple(wording_en.DEFAULTS["features.facts.date_patterns"])
ENGLISH_MONTHS = tuple(wording_en.DEFAULTS["features.facts.months"])
BRITISH_DATES = tuple(wording_en_gb.DEFAULTS["features.facts.date_patterns"])
BRITISH_MONTHS = tuple(wording_en_gb.DEFAULTS["features.facts.months"])
SPANISH_DATES = tuple(wording_es.DEFAULTS["features.facts.date_patterns"])
SPANISH_MONTHS = tuple(wording_es.DEFAULTS["features.facts.months"])


def _marks(text: str, **values: Any) -> date_rule.Marks:
    """`date_rule.marks` with the German forms and the values of a normal run, unless given."""
    default = {
        "months": GERMAN_MONTHS,
        "date_patterns": GERMAN_DATES,
        "range_words": GERMAN_RANGE_WORDS,
        "year_from": date_rule.YEAR_FROM,
        "year_until": date_rule.YEAR_UNTIL,
        "timeline_starting_at": 15,
        "date_field_days": 5,
    }
    return date_rule.marks(text, **{**default, **values})


def test_find_date_forms():
    text = "am 27.06.2025, sonst 2025-06-28 oder 3. Juli 2025 und 1.7.25; Norm 1045-2."
    assert date_rule.find_data(text, GERMAN_MONTHS, GERMAN_DATES) == (
        date(2025, 6, 27),
        date(2025, 6, 28),
        date(2025, 7, 3),
        date(2025, 7, 1),
    )
    assert date_rule.find_data("Teil 1045-2 nach Blatt 3", GERMAN_MONTHS, GERMAN_DATES) == ()


def test_find_date_years_and_overlap():
    assert date_rule.find_data("01.02.1985 und 01.02.2050", GERMAN_MONTHS, GERMAN_DATES) == ()
    assert date_rule.find_data(
        "27.06.2025 und nochmal 27.06.2025, 2025-06-27", GERMAN_MONTHS, GERMAN_DATES
    ) == (date(2025, 6, 27),)
    assert date_rule.find_data("31.02.2025", GERMAN_MONTHS, GERMAN_DATES) == ()


def test_two_digit_years_in_the_century_of_the_range():
    """A two-digit year lies in the century that falls into the range;
    what lies in none is dropped."""
    assert date_rule.find_data("1.2.98", GERMAN_MONTHS, GERMAN_DATES) == (date(1998, 2, 1),)
    assert date_rule.find_data("1.2.25", GERMAN_MONTHS, GERMAN_DATES) == (date(2025, 2, 1),)
    assert date_rule.find_data("1.2.60", GERMAN_MONTHS, GERMAN_DATES) == ()
    assert date_rule.find_data("1.2.85", GERMAN_MONTHS, GERMAN_DATES) == ()


def test_year_range_configurable_in_the_values():
    assert date_rule.find_data(
        "1.2.85", GERMAN_MONTHS, GERMAN_DATES, year_from=1980, year_until=2030
    ) == (date(1985, 2, 1),)
    assert (
        date_rule.find_data(
            "1.2.35 und 01.02.2035", GERMAN_MONTHS, GERMAN_DATES, year_from=1980, year_until=2030
        )
        == ()
    )
    text = "1.2.85, 1.2.25 und 1.2.35"
    find = _marks(text, year_from=1980, year_until=2030, read_day=None, change=None)
    assert find.allowed == {date(1985, 2, 1), date(2025, 2, 1)}
    assert (date_rule.YEAR_FROM, date_rule.YEAR_UNTIL) == (1990, 2049)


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
    assert date_rule.find_data("3. Juli 2025 und 4. Jul. 2025", GERMAN_MONTHS, GERMAN_DATES) == (
        date(2025, 7, 3),
        date(2025, 7, 4),
    )
    assert date_rule.find_data("3 July 2025", english, ENGLISH_DATES) == (date(2025, 7, 3),)
    assert date_rule.find_data("3 July 2025", GERMAN_MONTHS, GERMAN_DATES) == ()
    assert date_rule.find_data("3. Juli 2025", english, ENGLISH_DATES) == ()


def test_find_month_forms():
    text = "ab Mai 2025, bis 12/2025, Stand 03.2026 und Jan. 2027"
    assert date_rule.find_months(text, GERMAN_MONTHS, GERMAN_DATES) == (
        (2025, 5),
        (2025, 12),
        (2026, 3),
        (2027, 1),
    )
    assert (
        date_rule.find_months("13/2025, 00.2025, Mai 1985 und 05/2050", GERMAN_MONTHS, GERMAN_DATES)
        == ()
    )
    assert date_rule.find_months(
        "Mai 1985", GERMAN_MONTHS, GERMAN_DATES, year_from=1980, year_until=2030
    ) == ((1985, 5),)


def test_whole_day_is_not_a_month_statement_of_its_own():
    text = "am 15.03.2026, am 1.4.2026, am 3. Juli 2025, 2025-08-01"
    assert date_rule.find_months(text, GERMAN_MONTHS, GERMAN_DATES) == ()


def test_marks_prove_months_also_from_whole_days():
    marks = _marks("ab Mai 2025, Termin 15.03.2026", read_day=None, change=None)
    assert marks.months == {(2025, 5), (2026, 3)}
    assert marks.allowed == {date(2026, 3, 15)}
    # A date field does not prove its month either.
    field = _marks("Stand 23.11.2026", read_day=date(2026, 11, 23), change=date(2025, 1, 1))
    assert not field.allowed and not field.months


def test_date_field_only_near_the_reading_day():
    marks = _marks(
        "Stand 23.11.2026, Termin 01.12.2025",
        read_day=date(2026, 11, 23),
        change=date(2025, 11, 1),
    )
    assert marks.allowed == {date(2025, 12, 1)}
    assert marks.date_fields == (date(2026, 11, 23),)
    # If the file is as young as the date, it is a real date.
    young = _marks("Stand 23.11.2026", read_day=date(2026, 11, 23), change=date(2026, 11, 23))
    assert young.allowed == {date(2026, 11, 23)} and not young.date_fields


def test_date_field_without_reading_day_is_not_checked():
    marks = _marks("Stand 23.11.2026", read_day=None, change=date(2025, 1, 1))
    assert marks.allowed == {date(2026, 11, 23)} and not marks.date_fields


def test_time_series_only_first_and_last():
    text_ = " ".join(f"{day:02d}.03.2025" for day in range(1, 21))
    marks = _marks(text_, read_day=None, change=None)
    assert marks.timeline == (date(2025, 3, 1), date(2025, 3, 20))
    assert marks.allowed == {date(2025, 3, 1), date(2025, 3, 20)}
    few = _marks("01.03.2025 02.03.2025", read_day=None, change=None)
    assert few.timeline is None and len(few.allowed) == 2


def test_core_document_with_many_dates_keeps_all():
    text_ = " ".join(f"{day:02d}.03.2025" for day in range(1, 21))
    marks = _marks(text_, read_day=None, change=None, core=True)
    assert marks.timeline is None
    assert marks.allowed == {date(2025, 3, day) for day in range(1, 21)}
    # A date field of a template stays none.
    marks = _marks(text_, read_day=date(2025, 3, 20), change=date(2025, 3, 18), core=True)
    assert marks.date_fields == (date(2025, 3, 19), date(2025, 3, 20))
    assert marks.allowed == {date(2025, 3, day) for day in range(1, 19)}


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
    assert date_rule.find_data(text, ENGLISH_MONTHS, ENGLISH_DATES) == (day,)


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
    assert date_rule.find_data(text, BRITISH_MONTHS, BRITISH_DATES) == (day,)


def test_day_first_date_is_no_date_under_en():
    """A day-first date with a day above 12 has no valid month under `en`: not read, never wrong."""
    assert date_rule.find_data("25/12/2026", ENGLISH_MONTHS, ENGLISH_DATES) == ()


def test_english_forms_keep_order_years_and_months():
    text = "On March 3, 2026 and 1st April 2026; quote of 03/03/2026, version 12/2026, 31/02/2026"
    assert date_rule.find_data(text, ENGLISH_MONTHS, ENGLISH_DATES) == (
        date(2026, 3, 3),
        date(2026, 4, 1),
    )
    assert date_rule.find_data("3 March 1985", ENGLISH_MONTHS, ENGLISH_DATES) == ()
    assert date_rule.find_months(text, ENGLISH_MONTHS, ENGLISH_DATES) == ((2026, 12),)


def test_date_forms_only_iso_without_config():
    assert date_rule.find_data("27.06.2025 und 2025-06-28", GERMAN_MONTHS, ()) == (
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
    assert date_rule.find_data(text, SPANISH_MONTHS, SPANISH_DATES) == (day,)


def test_spanish_forms_keep_order_and_reject_impossible_days():
    text = "El 3 de marzo de 2026 y el 1/4/2026; versión 12/2026, 31/02/2026"
    assert date_rule.find_data(text, SPANISH_MONTHS, SPANISH_DATES) == (
        date(2026, 3, 3),
        date(2026, 4, 1),
    )
    assert date_rule.find_data("3 March 2026", SPANISH_MONTHS, SPANISH_DATES) == ()


# --- Periods: the start without a year ---------------------------------------------------------

LANGUAGES = {"de": wording_de, "en": wording_en, "en_gb": wording_en_gb, "es": wording_es}
ITALIAN_MONTHS = (
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
)


def _starts(language: str, text: str, **values: Any) -> tuple[date, ...]:
    """`date_rule.range_starts` with the defaults of a language, unless given."""
    defaults = LANGUAGES[language].DEFAULTS
    names = ("months", "date_patterns", "range_words")
    default = {name: defaults[f"features.facts.{name}"] for name in names}
    return date_rule.range_starts(text, **{**default, **values})


@pytest.mark.parametrize(
    "language, text, start",
    [
        ("de", "15.03.-17.03.2026", date(2026, 3, 15)),
        ("de", "15.03. - 17.03.2026", date(2026, 3, 15)),
        ("de", "15.03.–17.03.2026", date(2026, 3, 15)),
        ("de", "15.03. — 17.03.2026", date(2026, 3, 15)),
        ("de", "15.03. bis 17.03.2026", date(2026, 3, 15)),
        ("de", "vom 15.03. BIS  zum\n17.03.2026", date(2026, 3, 15)),
        ("de", "15.3.-17.3.26", date(2026, 3, 15)),
        ("de", "(15.-17.03.2026)", date(2026, 3, 15)),
        ("de", "15. bis 17. März 2026", date(2026, 3, 15)),
        ("de", "28.12.-03.01.2027", date(2026, 12, 28)),
        ("de", "29.02.-03.01.2029", date(2028, 2, 29)),
        ("de", "28. Dezember bis 3. Januar 2027", date(2026, 12, 28)),
        ("de", "28. Dez. bis 3. Jan. 2027", date(2026, 12, 28)),
        ("en", "03/15-03/17/2026", date(2026, 3, 15)),
        ("en", "12/28 to 01/03/2027", date(2026, 12, 28)),
        ("en", "15 to 17 March 2026", date(2026, 3, 15)),
        ("en", "1st until 3rd March 2026", date(2026, 3, 1)),
        ("en", "15th day of March through 2nd day of April 2026", date(2026, 3, 15)),
        ("en", "March 30 - April 2, 2026", date(2026, 3, 30)),
        ("en", "Dec. 30 to Jan. 2, 2027", date(2026, 12, 30)),
        ("en", "March 15-17, 2026", date(2026, 3, 15)),
        ("en", "March 15th – 17th, 2026", date(2026, 3, 15)),
        ("en_gb", "15/03-17/03/2026", date(2026, 3, 15)),
        ("en_gb", "15-17/03/2026", date(2026, 3, 15)),
        ("en_gb", "15 to 17 March 2026", date(2026, 3, 15)),
        ("en_gb", "March 15-17, 2026", date(2026, 3, 15)),
        ("es", "15 al 17 de marzo de 2026", date(2026, 3, 15)),
        ("es", "15 de marzo al 2 de abril de 2026", date(2026, 3, 15)),
        ("es", "15/3 a 17/3/2026", date(2026, 3, 15)),
        ("es", "15-3 hasta 17-3-2026", date(2026, 3, 15)),
        ("es", "15 hasta el 17 de marzo de 2026", date(2026, 3, 15)),
    ],
)
def test_start_of_a_period_takes_the_year_of_its_end(language, text, start):
    assert _starts(language, text) == (start,)


@pytest.mark.parametrize(
    "language, text",
    [
        ("en", "Invoice 3 of 17 March 2026"),
        ("en", "3 and 17 March 2026"),
        ("en", "15 al 17 March 2026"),  # a word of another language
        ("en", "17:15 - 17 March 2026"),
        ("en", "No. 4-15-17 March 2026"),
        ("en", "A15 - 17 March 2026"),
        ("en", "3 March 2025 - 17 March 2026"),
        ("en", "03/15/2025 - 03/17/2026"),
        ("en", "Total 15\n- 17 March 2026"),  # a list
        ("de", "28.-03.01.2027"),  # the month is missing: no guess
        ("de", "31.02.-17.03.2026"),
        ("de", "29.02.-17.03.2029"),
        ("de", "08:15 bis 17.03.2026"),
        ("de", "10.30 - 17.03.2026"),
        ("de", "Kapitel 2.3 - 17.03.2026"),
        ("de", "Position 3 bis 17. März 2026"),
        ("de", "4.2.3. - 17.03.2026"),
        ("de", "20.-17.03.2026"),
        ("de", "15.03.2025 - 17.03.2026"),
        ("de", "15.03.25 - 17.03.2026"),
        ("de", "15.03. und 17.03.2026"),
        ("de", "15.03. bisher 17.03.2026"),
        ("de", "Mo. 15.03. - Mi. 17.03.2026"),
        ("de", "15.03.-17.03.1985"),
        ("de", "1. - 2026-03-17"),
        ("es", "15/3/2025 a 17/3/2026"),
    ],
)
def test_what_is_no_start_of_a_period(language, text):
    assert _starts(language, text) == ()


def test_start_before_the_range_of_years_does_not_count():
    assert _starts("de", "28.12.-03.01.1990") == ()


@pytest.mark.parametrize("language", ["en", "en_gb"])
def test_short_american_period_supports_its_end_too(language):
    defaults = LANGUAGES[language].DEFAULTS
    found = date_rule.find_data(
        "March 15-17, 2026",
        defaults["features.facts.months"],
        defaults["features.facts.date_patterns"],
    )
    assert found == (date(2026, 3, 17),)


def test_range_words_of_the_company():
    values = {"months": ITALIAN_MONTHS, "range_words": ["al", "fino al", " "]}
    for text in (
        "dal 15 al 17 marzo 2026",
        "15 marzo fino  al 17 marzo 2026",
        "15-17 marzo 2026",
    ):
        assert _starts("en", text, **values) == (date(2026, 3, 15),), text
    assert _starts("en", "15 to 17 marzo 2026", **values) == ()


def test_range_word_is_no_regular_expression():
    assert _starts("de", "15.03. bis 17.03.2026", range_words=["b.s", "("]) == ()
    assert _starts("de", "15.03. b.s 17.03.2026", range_words=["b.s"]) == (date(2026, 3, 15),)


@pytest.mark.parametrize("words", [[], ["", " "]])
def test_without_range_words_only_dashes_count(words):
    assert _starts("de", "15.03. bis 17.03.2026", range_words=words) == ()
    assert _starts("de", "15.03.  17.03.2026", range_words=words) == ()
    assert _starts("de", "15.03.-17.03.2026", range_words=words) == (date(2026, 3, 15),)


def test_marks_support_the_start_of_a_period():
    marks = _marks("Montage 28.12.-03.01.2027", read_day=None, change=None)
    assert marks.allowed == {date(2026, 12, 28), date(2027, 1, 3)}
    assert marks.months == {(2026, 12), (2027, 1)}


def test_spanish_period_with_hasta_el_supports_both_days():
    defaults = LANGUAGES["es"].DEFAULTS
    names = ("months", "date_patterns", "range_words")
    values = {name: defaults[f"features.facts.{name}"] for name in names}
    marks = _marks("15 de marzo hasta el 17 de marzo de 2026", read_day=None, change=None, **values)
    assert marks.allowed == {date(2026, 3, 15), date(2026, 3, 17)}


def test_starts_of_periods_make_no_timeline():
    """Eight periods name 16 dates, but only eight of them whole: all stay."""
    text = ", ".join(f"{day:02d}.-{day + 1:02d}.03.2026" for day in range(1, 17, 2))
    marks = _marks(text, read_day=None, change=None)
    assert marks.timeline is None
    assert marks.allowed == {date(2026, 3, day) for day in range(1, 17)}


def test_timeline_supports_no_starts_of_periods():
    text = "28.02.-01.03.2026 " + " ".join(f"{day:02d}.03.2026" for day in range(2, 21))
    marks = _marks(text, read_day=None, change=None)
    assert marks.allowed == {date(2026, 3, 1), date(2026, 3, 20)}
    core = _marks(text, read_day=None, change=None, core=True)
    assert date(2026, 2, 28) in core.allowed


def test_start_of_a_period_can_be_a_date_field():
    marks = _marks("20.11.-10.12.2026", read_day=date(2026, 11, 23), change=date(2025, 1, 1))
    assert marks.allowed == {date(2026, 12, 10)}
    assert marks.date_fields == (date(2026, 11, 20),)
