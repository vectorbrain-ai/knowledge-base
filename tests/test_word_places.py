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
