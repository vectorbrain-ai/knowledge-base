"""Ledger, purely additive: the most recent line of an add-on table.

Own file, so that the committed ledger tests stay untouched.
"""

import pytest

from vbkb import domain
from vbkb.storage import ledger

TABLE = domain.AddonTable(name="example_pointer", addon="example", columns=("mark", "time"))
OTHER = domain.AddonTable(name="example_other", addon="example", columns=("value",))


@pytest.fixture
def book(tmp_path):
    open_ = ledger.open_ledger(tmp_path, tables=[TABLE, OTHER])
    yield open_
    ledger.close(open_)


def test_empty_table_has_no_last_line(book):
    assert ledger.last_addon_line(book, TABLE) is None


def test_the_latest_line_of_the_sequence(book):
    ledger.addon_line_enter(book, TABLE, {"mark": "4711", "time": "a"})
    ledger.addon_line_enter(book, OTHER, {"value": "x"})
    last = ledger.addon_line_enter(book, TABLE, {"mark": "4712"})
    ledger.addon_line_enter(book, OTHER, {"value": "y"})
    assert ledger.last_addon_line(book, TABLE) == last
    assert last == domain.AddonLine(id=last.id, values=(("mark", "4712"), ("time", None)))
    assert ledger.last_addon_line(book, "example_pointer") == last
    assert ledger.last_addon_line(book, TABLE) == ledger.addon_lines(book, TABLE)[-1]


def test_unregistered_table_is_an_error(book):
    with pytest.raises(ValueError):
        ledger.last_addon_line(book, "gives_it_not")
    with pytest.raises(ValueError):
        ledger.last_addon_line(
            book, domain.AddonTable(name="example_pointer", addon="example", columns=("x",))
        )
