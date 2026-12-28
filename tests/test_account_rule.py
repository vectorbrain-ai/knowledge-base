"""Tests for `rules.account_rule`: every folder and every loose file above the cases lies in exactly
one pot. Pure computation, the sources are mappings with all fields of the registry."""

import pytest

from vbkb.config import registry
from vbkb.rules import account_rule
from vbkb.rules.account_rule import Pot

PATTERN = r"^(?P<number>\d{4})\s+(?P<name>.*)$"
YEARS = {"pattern": r"^Archiv (?P<year>\d{4})$", "depth": 1, "starting_at_year": 2024}
CLIENTS = {"pattern": r"^Kunden$", "depth": 2}
ON_REQUEST = {"pattern": r"^Altbestand$", "depth": 1, "only_known": True}


def source(**fields):
    values = {name: entry.default for name, entry in registry.PARTS["source"].items()}
    values.update(type="Projekt", number_pattern=PATTERN, without_number="omit", **fields)
    default = {name: e.default for name, e in registry.PARTS["collection_folder"].items()}
    values["collection_folder"] = [{**default, **rule} for rule in (YEARS, CLIENTS, ON_REQUEST)]
    return values


OMIT = source()
AS_CASE = {**OMIT, "without_number": "as_case"}
GENERAL = {**OMIT, "without_number": "general"}
OPEN = {**OMIT, "type": "Allgemein", "only_text": True, "collection_folder": []}


def folder(rel_path, rule, *, locked=False, free_folders_read=True):
    members = tuple(rel_path.split("/")) if rel_path else ()
    return account_rule.folder(members, rule, locked=locked, free_folders_read=free_folders_read)


@pytest.mark.parametrize(
    ("rel_path", "rule", "pot"),
    [
        ("4711 Halle", OMIT, Pot.CASE),
        ("Allerlei", AS_CASE, Pot.CASE),
        ("Allerlei", OPEN, Pot.FREE_FOLDER),
        ("Allerlei", GENERAL, Pot.FREE_FOLDER),
        ("Allerlei", OMIT, Pot.LEFT_OVER),
        # collection folder read by itself: it goes on below
        ("Archiv 2024", OMIT, None),
        ("Archiv 2024/4711 Halle", OMIT, Pot.CASE),
        ("Archiv 2024/Allerlei", OMIT, Pot.LEFT_OVER),
        # before the starting year or only on request, with everything below it
        ("Archiv 2023", OMIT, Pot.OUTSIDE),
        ("Archiv 2023/4711 Halle", OMIT, Pot.OUTSIDE),
        ("Archiv 2023/Allerlei", OMIT, Pot.OUTSIDE),
        ("Altbestand", OMIT, Pot.OUTSIDE),
        # depth 2
        ("Kunden", OMIT, None),
        ("Kunden/4711 Halle", OMIT, None),
        ("Kunden/Kunde A", OMIT, None),
        ("Kunden/Kunde A/4711 Halle", OMIT, Pot.CASE),
        ("Kunden/Kunde A/Allerlei", OMIT, Pot.LEFT_OVER),
        # the volume itself
        ("", OMIT, None),
    ],
)
def test_pot_of_a_folder(rel_path, rule, pot):
    assert folder(rel_path, rule) is pot


def test_free_folder_that_nobody_reads_is_left_over():
    """`general` without a source with `only_text`; on the open volume itself there is one."""
    assert folder("Allerlei", GENERAL, free_folders_read=False) is Pot.LEFT_OVER
    assert folder("4711 Halle", GENERAL, free_folders_read=False) is Pot.CASE


@pytest.mark.parametrize("rule", [OMIT, AS_CASE, GENERAL, OPEN, None])
@pytest.mark.parametrize("rel_path", ["4711 Halle", "Allerlei", "Archiv 2024", "Kunden/Kunde A"])
def test_locked_is_outside_whatever_it_is(rel_path, rule):
    assert folder(rel_path, rule, locked=True) is Pot.OUTSIDE


@pytest.mark.parametrize(
    ("rel_path", "rule", "pot"),
    [
        ("", OPEN, Pot.FREE_FOLDER),
        ("", OMIT, Pot.LEFT_OVER),
        ("", AS_CASE, Pot.LEFT_OVER),
        ("", GENERAL, Pot.LEFT_OVER),
        ("Archiv 2024", OMIT, Pot.LEFT_OVER),
        ("Archiv 2023", OMIT, Pot.OUTSIDE),
        ("Altbestand", OMIT, Pot.OUTSIDE),
        ("Kunden", OMIT, Pot.LEFT_OVER),
        ("Kunden/Kunde A", OMIT, Pot.LEFT_OVER),
    ],
)
def test_pot_of_loose_files(rel_path, rule, pot):
    members = tuple(rel_path.split("/")) if rel_path else ()
    assert account_rule.loose(members, rule) is pot


def test_unknown_source_is_left_over():
    """Nobody reads there; it must not vanish from the account."""
    assert folder("4711 Halle", None) is Pot.LEFT_OVER
    assert account_rule.loose((), None) is Pot.LEFT_OVER
