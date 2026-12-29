"""Places of keywords in a text: which are found, which are chosen, and where they are cut."""

import itertools
import re

import pytest

from vbkb.rules import word_places
from vbkb.rules.word_places import Place, Room


def find(text, words, *, from_=0, until=None, window=200, after=None, at_most=3000, separator=3):
    """`window`: characters before a hit, and after it if `after` does not say otherwise."""
    return word_places.find(
        text,
        words,
        Room(before=window, after=window if after is None else after, at_most=at_most),
        from_=from_,
        until=len(text) if until is None else until,
        separator=separator,
    )


def cut(text, places):
    return [text[p.from_ : p.until] for p in places]


# --- What is a hit ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "written",
    [
        "Kündi-\ngung",
        "Kündi- \n   gung",
        "Kündi-\n\fgung",
        "Kündi\u00adgung",
        "Kündi\u00ad\ngung",
        "Ku\u0308ndigung",
        "KÜNDIGUNGSFRIST",
        "Vertragskündigung",
    ],
)
def test_word_is_found_as_documents_write_it(written):
    text = "x" * 50 + written + "y" * 50
    for word in ("Kündigung", "Ku\u0308ndigung"):
        (place,) = find(text, [word], window=0)
        assert place.word == word
        assert re.sub(r"[-\s\u00ad]", "", text[place.from_ : place.until]).casefold() in (
            "kündigung",
            "ku\u0308ndigung",
        )


@pytest.mark.parametrize("written", ["Kündi gung", "Kündi-gung", "Kündi\ngung", "Kundigung"])
def test_other_writings_are_no_hit(written):
    assert find(written, ["Kündigung"]) == ()


def test_several_words_match_across_a_line_break():
    text = "die Zahlung\n  nach Abnahme"
    assert cut(text, find(text, [" Zahlung nach "], window=0)) == ["Zahlung\n  nach"]
    assert find("Zahlungnach", ["Zahlung nach"]) == ()


def test_word_with_a_hyphen_may_break_there():
    text = "per E-\nMail"
    assert cut(text, find(text, ["E-Mail"], window=0)) == ["E-\nMail"]


def test_word_is_text_and_no_pattern():
    assert find("abc", ["a.c", "(", "[b]"]) == ()
    assert len(find("Summe (netto)", ["(netto)"])) == 1


def test_blank_words_are_ignored():
    assert find("some text", ["", "  ", "\n"]) == ()
    assert find("some text", []) == ()


# --- The range -------------------------------------------------------------------------------


def test_hit_across_the_beginning_counts():
    text = "a" * 95 + "Deadline" + "b" * 100
    (place,) = find(text, ["Deadline"], from_=100, window=10)
    # The word stays whole, the surroundings begin with the range.
    assert (place.from_, place.until) == (95, 113)
    assert find(text, ["Deadline"], from_=103) == ()


def test_hit_across_the_end_counts():
    text = "a" * 95 + "Deadline" + "b" * 100
    (place,) = find(text, ["Deadline"], until=100, window=10)
    assert (place.from_, place.until) == (85, 103)
    assert find(text, ["Deadline"], until=95) == ()


def test_surroundings_before_and_after_have_their_own_length():
    text = "a" * 100 + "Deadline" + "b" * 100
    assert cut(text, find(text, ["Deadline"], window=5, after=30)) == [
        "a" * 5 + "Deadline" + "b" * 30
    ]
    assert cut(text, find(text, ["Deadline"], window=30, after=0)) == ["a" * 30 + "Deadline"]


def test_without_room_there_are_no_places():
    assert find("Deadline " * 50, ["Deadline"], at_most=0) == ()


# --- The choice ------------------------------------------------------------------------------


def test_a_rare_word_is_not_pushed_out_by_a_frequent_one():
    text = "Datum 1. " * 500 + "x" * 5000 + " Kündigung: drei Monate"
    places = find(text, ["Datum", "Kündigung"], at_most=1000, separator=5)
    assert "Kündigung" in {p.word for p in places}


def test_the_order_of_the_list_does_not_matter():
    text = "Frist Kündigungsfrist " + "x" * 900 + " Datum Summe " + "y" * 900 + "Datum" + "z" * 900
    text += "Summe FRIST"
    words = ["Datum", "Frist", "frist", "Summe", "Kündigung", "Kündigungsfrist"]
    results = {
        find(text, order, window=100, at_most=700) for order in itertools.permutations(words)
    }
    assert len(results) == 1


def test_every_word_comes_once_before_one_comes_twice():
    gap = "-" * 100
    text = gap.join(["Total", "Total", "Total", "Date", "Date", "Date", "Date"])
    # Room for three places.
    places = find(text, ["Date", "Total"], window=5, at_most=54, separator=3)
    assert [p.word for p in places] == ["Total", "Total", "Date"]


def test_touching_places_become_one_with_the_word_chosen_first():
    text = "x" * 100 + "Date" + "x" * 15 + "Total" + "x" * 100 + "Date"
    places = find(text, ["Date", "Total"], window=10, separator=3)
    assert places == (
        Place(word="Total", from_=90, until=134),
        Place(word="Date", from_=214, until=228),
    )


def test_gap_between_two_places_is_closed():
    text = "x" * 100 + "Total" + "x" * 30 + "Date" + "x" * 30 + "Amount" + "x" * 100 + "Date"
    places = find(text, ["Date", "Total", "Amount"], window=20)
    assert places[0] == Place(word="Total", from_=80, until=195)


def test_last_place_is_shortened_as_long_as_the_word_stays():
    text = "x" * 100 + "Total" + "x" * 100
    (place,) = find(text, ["Total"], window=20, at_most=30, separator=3)
    assert (place.from_, place.until) == (80, 107)
    assert find(text, ["Total"], window=20, at_most=27, separator=3) == ()


def test_shorter_word_still_gets_the_room_a_longer_one_does_not_fit_into():
    text = "x" * 50 + "Appointment" + "x" * 50 + "Date"
    assert [p.word for p in find(text, ["Appointment", "Date"], window=0, at_most=8)] == ["Date"]


def test_places_never_exceed_the_limit_and_never_overlap():
    text = "".join(
        ("Date", "Total", "Deadline", "Amount due")[n * n % 4 if n % 3 else 3] + "x" * (n * 37 % 90)
        for n in range(300)
    )
    words = ["Date", "Total", "Deadline", "Amount due", "due"]
    for at_most, window, separator in itertools.product(
        (0, 5, 60, 333, 1000), (0, 7, 40), (0, 3, 25)
    ):
        places = find(
            text, words, from_=101, until=9000, window=window, at_most=at_most, separator=separator
        )
        assert sum(p.until - p.from_ + separator for p in places) <= at_most
        for before, after in itertools.pairwise(places):
            assert before.until < after.from_
        for place in places:
            assert place.word in text[place.from_ : place.until]


# --- Never within a number -------------------------------------------------------------------

NUMBERS = ["1.250.000,00", "1 250 000", "1\u00a0250\u00a0000", "12.03.2024", "12. 03. 2024"]
# A minus belongs to its amount: before or after it, with or without a blank.
NUMBERS += ["-1.500,00", "\u22121.500,00", "\u20131.500,00", "- 1.500,00", "\u2013\u00a01.500,00"]
NUMBERS += ["1.500,00-", "1.500,00\u2212", "1.500,00\u2013", "1.500,00 -", "-1 500"]


@pytest.mark.parametrize("number", NUMBERS)
def test_surroundings_end_at_no_place_within_a_number(number):
    for window in range(1, len(number) + 4):
        text = f"{'x' * 50} {number} Deadline {number} {'y' * 50}"
        (found,) = cut(text, find(text, ["Deadline"], window=window))
        before, after = found.split("Deadline")
        # The edge lies in the number from the second character on: then the number comes whole.
        whole = number if window > 1 else ""
        assert (before.strip(" x"), after.strip(" y")) == (whole, whole)


@pytest.mark.parametrize("number", NUMBERS)
def test_end_of_the_room_leaves_a_number_out(number):
    text = f"Deadline {number} {'y' * 50}"
    for at_most in range(8, 30):
        (found,) = cut(text, find(text, ["Deadline"], at_most=at_most, separator=0))
        assert len(found) <= at_most
        fits = at_most >= len(f"Deadline {number}")
        assert found.removeprefix("Deadline").strip(" y") == (number if fits else "")


@pytest.mark.parametrize("number", NUMBERS)
def test_number_between_two_places_stays(number):
    text = f"{'x' * 50} Deadline {number} Total {'y' * 50}"
    for before in range(len(number) + 3):
        room = Room(before=before, after=len(number) + 2 - before, at_most=3000)
        places = word_places.find(
            text, ["Deadline", "Total"], room, from_=0, until=len(text), separator=3
        )
        assert f"Deadline {number} Total" in "|".join(cut(text, places))


def test_range_limits_also_the_whole_number():
    text = "11.222.333 Deadline 44.555.666"
    (place,) = find(text, ["Deadline"], from_=3, until=len(text) - 4, window=12)
    assert (place.from_, place.until) == (3, len(text) - 4)


def test_number_ends_at_the_line_and_at_other_text():
    text = "12.03.2024\n5 Stück"
    assert word_places.number_at(text, 4) == (0, 10)
    assert word_places.number_at(text, 10) == (10, 10)
    assert word_places.number_at(text, 11) == (11, 11)
    assert word_places.number_at("1'250/7-8:30 Uhr", 6) == (0, 12)
    assert word_places.number_at("ab 12", 1) == (1, 1)
    assert word_places.number_at("12", 0) == (0, 0)
    assert word_places.number_at("12", 9) == (9, 9)


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("E-12", "12"),
        ("x.-12", "12"),
        ("x,-12", "12"),
        ("x/-12", "12"),
        ("A44-Blatt", "44"),
        ("-\n12", "12"),
        ("12\n-", "12"),
        ("Summe:-12", "-12"),
        ("(12-)", "12-"),
    ],
)
def test_what_is_a_sign_of_a_number(text, number):
    start = text.index(number)
    inside = text.index(number.strip("-")) + 1
    assert word_places.number_at(text, inside) == (start, start + len(number))


@pytest.mark.parametrize("minus", ["\u2212", "\u2013"])
def test_minus_between_two_numbers_belongs_to_the_second(minus):
    text = f"500,00 {minus} 1.500,00"
    assert word_places.number_at(text, 3) == (0, 6)
    for inside in range(10, len(text)):
        assert word_places.number_at(text, inside) == (7, len(text))


@pytest.mark.parametrize("row", ["7" * 500, "77 " * 200, "7. " * 200, "a" * 500])
def test_row_without_an_end_nearby_is_cut_at_the_edge(row):
    assert word_places.number_at(row, 250) == (250, 250)
    text = f"Deadline {row} Deadline {row}"
    for at_most in range(0, 700, 7):
        places = find(text, ["Deadline"], window=100, at_most=at_most, separator=3)
        assert sum(p.until - p.from_ + 3 for p in places) <= at_most


def test_number_is_looked_for_in_40_characters_on_each_side():
    assert word_places.number_at("7" * 80, 40) == (0, 80)
    # On one side the end is too far away, on the other it is found.
    assert word_places.number_at("7" * 81, 41) == (41, 81)
    assert word_places.number_at("7" * 81, 40) == (0, 40)


ROOM = Room(before=200, after=600, at_most=10_000)


def test_edition_ignores_what_the_search_does_not_tell_apart():
    edition = word_places.edition(["Amount  due", "Caf\u00e9"], ROOM)
    assert re.fullmatch(r"[0-9a-f]{12}", edition)
    alike = ["cafe\u0301", " ", "AMOUNT DUE", "", "amount due"]
    assert edition == word_places.edition(alike, ROOM)


def test_edition_changes_with_the_words():
    lists = [], ["Date"], ["Date", "Total"], ["Date Total"]
    assert len({word_places.edition(words, ROOM) for words in lists}) == len(lists)


def test_edition_changes_with_each_value():
    rooms = [
        ROOM,
        Room(before=201, after=600, at_most=10_000),
        Room(before=200, after=601, at_most=10_000),
        Room(before=200, after=600, at_most=10_001),
        Room(before=600, after=200, at_most=10_000),
    ]
    assert len({word_places.edition(["Date"], room) for room in rooms}) == len(rooms)
