"""Tests for `storage.ai_cache`: keywords and key facts per checksum in the ledger."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.environment.fake_clock import FakeClock
from vbkb.base import clock
from vbkb.storage import ai_cache, ledger

START = datetime(2026, 12, 10, 22, 30, 0)
TOTAL_A = "a" * 64
TOTAL_B = "b" * 64


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    posed = FakeClock(START)
    posed.insert(monkeypatch, clock)
    return posed


@pytest.fixture
def book(tmp_path: Path, fake_clock: FakeClock):
    folder = tmp_path / "log"
    folder.mkdir()
    open_ = ledger.open_ledger(folder)
    yield open_
    ledger.close(open_)


def _facts(book, total=TOTAL_A, **values):
    default = {
        "checksum": total,
        "facts": {"amount": 100},
        "job": "v1",
        "full": False,
        "total_look_up": False,
        "model": "m1",
    }
    return ai_cache.facts_save(book, **{**default, **values})


# --- Keywords --------------------------------------------------------------------------------


def test_missing_cache_is_empty(book):
    """A cache that was never written to is empty."""
    assert ai_cache.keywords_load(book) == {}
    assert ai_cache.facts_load(book) == {}


def test_keywords_per_checksum_last_row_wins(book, fake_clock):
    """Per checksum the most recently appended row counts, model and date are included."""
    ai_cache.keywords_save(book, checksum=TOTAL_A, keywords=["Lageplan"], model="m1")
    fake_clock.before_places(timedelta(minutes=5))
    ai_cache.keywords_save(book, checksum=TOTAL_B, keywords=["Vertrag", "Nachtrag"], model="m1")
    fake_clock.before_places(timedelta(minutes=5))
    new = ai_cache.keywords_save(book, checksum=TOTAL_A, keywords=["Grundriss"], model="m2")
    loaded = ai_cache.keywords_load(book)
    assert list(loaded) == [TOTAL_B, TOTAL_A]
    assert loaded[TOTAL_A] == new
    assert new.keywords == ("Grundriss",)
    assert new.model == "m2"
    assert new.date == datetime(2026, 12, 10, 22, 40, 0)
    assert loaded[TOTAL_B].keywords == ("Vertrag", "Nachtrag")


def test_empty_list_means_none_and_stays_an_answer(book):
    """A checksum without keywords is stored (the question is not asked again)."""
    result = ai_cache.keywords_save(book, checksum=TOTAL_A, keywords=[], model="m1")
    assert result.without is True
    assert ai_cache.keywords_load(book)[TOTAL_A].without is True
    with_ = ai_cache.keywords_save(book, checksum=TOTAL_B, keywords=["x"], model="m1")
    assert with_.without is False


def test_none_marker_together_with_list_is_an_error(book):
    with pytest.raises(ValueError):
        ai_cache.keywords_save(book, checksum=TOTAL_A, keywords=["x"], model="m1", without=True)
    assert ai_cache.keywords_load(book) == {}


@pytest.mark.parametrize(
    "wrong",
    [
        {"checksum": "abc"},
        {"checksum": "A" * 64},
        {"keywords": "Lageplan"},
        {"keywords": ["ok", ""]},
        {"keywords": [1]},
        {"model": ""},
    ],
)
def test_invalid_keywords_write_nothing(book, wrong):
    values = {"checksum": TOTAL_A, "keywords": ["x"], "model": "m1"}
    with pytest.raises(ValueError):
        ai_cache.keywords_save(book, **{**values, **wrong})
    assert ai_cache.keywords_load(book) == {}


def test_umlauts_and_special_characters_come_back_unchanged(book):
    word = 'Gründung "Süd" \\ Ä/ß'
    ai_cache.keywords_save(book, checksum=TOTAL_A, keywords=[word], model="m")
    assert ai_cache.keywords_load(book)[TOTAL_A].keywords == (word,)


def test_cache_survives_closing(tmp_path, fake_clock):
    """The cache lives in the ledger: a new process reads what an earlier one wrote."""
    folder = tmp_path / "log"
    folder.mkdir()
    first_one = ledger.open_ledger(folder)
    ai_cache.keywords_save(first_one, checksum=TOTAL_A, keywords=["x"], model="m")
    _facts(first_one)
    ledger.close(first_one)
    second = ledger.open_ledger(folder)
    try:
        assert ai_cache.keywords_load(second)[TOTAL_A].keywords == ("x",)
        assert ai_cache.facts_load(second)[TOTAL_A].facts == {"amount": 100}
    finally:
        ledger.close(second)


def test_keywords_and_facts_are_separate_caches(book):
    """Keywords alone leave the facts open and vice versa."""
    ai_cache.keywords_save(book, checksum=TOTAL_A, keywords=["x"], model="m")
    _facts(book, TOTAL_B)
    assert list(ai_cache.keywords_load(book)) == [TOTAL_A]
    assert list(ai_cache.facts_load(book)) == [TOTAL_B]


# --- Facts -----------------------------------------------------------------------------------


def test_facts_last_row_wins_with_job_and_remarks(book):
    """The job version, full text and "sum read again" belong to the row."""
    _facts(book)
    _facts(book, TOTAL_B)
    new = _facts(
        book,
        facts={"amount": 250, "appointments": ["2026-12-24"]},
        job="v2",
        full=True,
        total_look_up=True,
        model="m2",
    )
    loaded = ai_cache.facts_load(book)
    assert list(loaded) == [TOTAL_B, TOTAL_A]
    assert loaded[TOTAL_A] == new
    assert new.job == "v2"
    assert new.full is True and new.total_look_up is True
    assert loaded[TOTAL_A].facts == {"amount": 250, "appointments": ["2026-12-24"]}
    assert loaded[TOTAL_B].job == "v1"
    assert loaded[TOTAL_B].full is False


def test_empty_facts_are_an_answer(book):
    """Empty facts (for mails, say) are stored, not "missing"."""
    _facts(book, facts={})
    assert ai_cache.facts_load(book)[TOTAL_A].facts == {}


@pytest.mark.parametrize(
    "wrong",
    [
        {"checksum": "xyz"},
        {"facts": ["list"]},
        {"facts": {"figure": float("nan")}},
        {"facts": {"quantity": {1, 2}}},
        {"job": ""},
    ],
)
def test_invalid_facts_write_nothing(book, wrong):
    with pytest.raises(ValueError):
        _facts(book, **wrong)
    assert ai_cache.facts_load(book) == {}


def test_load_only_the_named_checksums(book):
    """Named checksums: only these, each with its last row; any number of them is fine."""
    other = "c" * 64
    for word in ("old", "new"):
        for total in (TOTAL_A, TOTAL_B, other):
            ai_cache.keywords_save(book, checksum=total, keywords=[word], model="m")
            _facts(book, total, facts={"word": word})
    for load in (ai_cache.keywords_load, ai_cache.facts_load):
        everything = load(book)
        assert list(everything) == [TOTAL_A, TOTAL_B, other]
        assert load(book, None) == everything
        named = load(book, iter([other, TOTAL_A, TOTAL_A, "d" * 64]))
        assert list(named) == [TOTAL_A, other]
        assert named == {total: everything[total] for total in (TOTAL_A, other)}
        many = [f"{number:064x}" for number in range(40_000)]
        assert load(book, [*many, TOTAL_B]) == {TOTAL_B: everything[TOTAL_B]}
        assert load(book, []) == {}
    assert ai_cache.keywords_load(book, [TOTAL_A])[TOTAL_A].keywords == ("new",)
    assert ai_cache.facts_load(book, [TOTAL_A])[TOTAL_A].facts == {"word": "new"}


def test_damaged_row_is_not_skipped(book):
    """No silent repair: a row destroyed by hand is an error that names the checksum."""
    ledger.keyword_enter(book, checksum=TOTAL_A, keywords="kein json", without=False, model="m")
    with pytest.raises(ValueError, match=TOTAL_A):
        ai_cache.keywords_load(book)
    ledger.fact_enter(
        book,
        checksum=TOTAL_B,
        facts="[1]",
        job="v1",
        full=False,
        total_look_up=False,
        model="m",
    )
    with pytest.raises(ValueError, match=TOTAL_B):
        ai_cache.facts_load(book)
