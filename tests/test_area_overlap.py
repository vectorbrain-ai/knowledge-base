"""Tests for `rules.area_overlap`: the pure rules of the permissions check."""

import pytest

from vbkb.base.access_rights import Reader, Rights
from vbkb.rules import area_overlap
from vbkb.rules.area_overlap import Doubt, Reach, Step

USERS = "S-1-5-32-545"
EVERYONE = "S-1-1-0"
STAFF = "S-1-5-21-1-2-3-1101"
BOOKS = "S-1-5-21-1-2-3-1102"
OWNER = "S-1-3-4"
CREATOR_GROUP = "S-1-3-1"


def rights(readers=(), denied=(), late=(), names_only=()) -> Rights:
    return Rights(
        tuple(Reader(r, r) for r in readers),
        tuple(Reader(d, d) for d in denied),
        tuple((Reader(first, first), Reader(then, then)) for first, then in late),
        tuple(Reader(n, n) for n in names_only),
        tuple(Reader(n, n) for n in names_only),
    )


def source(*exclude: str) -> list[dict]:
    return [{"type": "Allgemein", "exclude": list(exclude)}]


def lock(rel_path: str = "", identifier: str = "") -> list[dict]:
    return [{"type": "Allgemein", "rel_path": rel_path, "identifier": identifier}]


@pytest.mark.parametrize(
    ("ways", "sources", "blocklist", "expected"),
    [
        ([], source(), [], Reach.OUTSIDE),
        (None, source(), [], Reach.UNKNOWN),
        ([()], source("**"), [], Reach.READ),  # the same folder: nothing excludes the volume
        ([(Step("Books"),)], source(), [], Reach.READ),
        ([(Step("Books"),)], source("books"), [], Reach.SPARED),
        ([(Step("A/Books"),)], source("**/Books"), [], Reach.SPARED),
        ([(Step("A/Books"),)], source("Books"), [], Reach.READ),
        ([(Step("Books"),)], source(), lock(rel_path="Books"), Reach.SPARED),
        # Locked by its identifier under an old name, on the folder above
        ([(Step("New/In"), Step("New", "7"))], source(), lock("Old", "7"), Reach.SPARED),
        ([(Step("New", None, denied=True),)], source(), lock("Old", "7"), Reach.UNKNOWN),
        # One open way is enough
        ([(Step("Books"),), (Step("Link"),)], source("Books"), [], Reach.READ),
    ],
)
def test_what_reading_in_reaches(ways, sources, blocklist, expected):
    assert area_overlap.reach("Allgemein", ways, sources, blocklist) is expected


@pytest.mark.parametrize(
    ("memory", "original", "uncovered", "not_refused", "doubts"),
    [
        (rights([STAFF]), rights([STAFF, BOOKS]), [], [], []),
        (rights([STAFF]), rights([USERS]), [], [], []),
        (rights([USERS]), rights([BOOKS]), [USERS], [], []),
        (rights(), rights([BOOKS], [STAFF]), [], [], []),  # nobody else gets in
        # A member of the refused group would come in through "users"
        (rights([USERS]), rights([USERS], [BOOKS]), [], [BOOKS], []),
        (rights([USERS], [BOOKS]), rights([USERS], [BOOKS]), [], [], []),
        (rights([BOOKS]), rights([USERS], [BOOKS]), [BOOKS], [], []),  # named once
        (rights([USERS]), rights([USERS], ["S-1-5-18"]), [], [], []),
        (rights([USERS]), rights([USERS], [OWNER]), [], [], [(Doubt.OWNER, OWNER)]),
        (rights([OWNER]), rights([USERS]), [], [], [(Doubt.OWNER, OWNER)]),
        # Local accounts against those of a server
        (rights(["uid:7"]), rights([STAFF]), [], [], [(Doubt.KINDS, "uid:7")]),
        (rights(["uid:7"]), rights([EVERYONE]), [], [], []),
        (rights([STAFF]), rights(["gid:7"]), [], [], [(Doubt.KINDS, STAFF)]),
        (rights(["other"]), rights(), ["other"], [], []),
        (rights(["other"]), rights(["other"], ["gid:7"]), [], ["gid:7"], []),
        # The refusal at the memory comes too late for those who belong to both groups
        (
            rights([STAFF], [BOOKS], late=[(STAFF, BOOKS)]),
            rights([STAFF], [BOOKS]),
            [],
            [],
            [(Doubt.ORDER, BOOKS)],
        ),
        (
            rights([STAFF], [BOOKS], late=[(STAFF, BOOKS)]),
            rights([STAFF], [BOOKS], late=[(STAFF, BOOKS)]),
            [],
            [],
            [],
        ),
        # Let in for certain, although the refusal reaches further than the entry before it
        (
            rights([USERS], [BOOKS], late=[(USERS, BOOKS)]),
            rights([USERS], [BOOKS]),
            [],
            [BOOKS],
            [],
        ),
        # The original shows only the names
        (rights([USERS]), rights([USERS], names_only=[USERS]), [], [], [(Doubt.FILES, USERS)]),
        (rights([STAFF]), rights([USERS], names_only=[USERS]), [], [], [(Doubt.FILES, STAFF)]),
        (rights([STAFF]), rights([USERS, STAFF], names_only=[USERS]), [], [], []),
        (
            rights([USERS], names_only=[USERS]),
            rights([USERS], names_only=[USERS]),
            [],
            [],
            [],
        ),
        # Both at once
        (
            rights([STAFF], [BOOKS], late=[(STAFF, BOOKS)]),
            rights([USERS], [BOOKS], names_only=[USERS]),
            [],
            [],
            [(Doubt.FILES, STAFF), (Doubt.ORDER, BOOKS)],
        ),
        # Whoever creates a folder brings his group along
        (
            rights([CREATOR_GROUP]),
            rights([BOOKS]),
            [],
            [],
            [(Doubt.CREATOR_GROUP, CREATOR_GROUP)],
        ),
        (rights([CREATOR_GROUP]), rights([USERS]), [], [], []),
    ],
)
def test_memory_against_original(memory, original, uncovered, not_refused, doubts):
    found = area_overlap.compared(memory, original)
    assert [r.identity for r in found.uncovered] == uncovered
    assert [r.identity for r in found.not_refused] == not_refused
    assert [(doubt, r.identity) for doubt, r in found.doubts] == doubts


@pytest.mark.parametrize(
    ("above", "folder", "expected"),
    [
        (rights([STAFF, BOOKS], [USERS]), rights([BOOKS, STAFF], [USERS]), False),
        (rights(), rights(), False),
        (rights([STAFF]), rights([STAFF, BOOKS]), True),  # wider
        (rights([STAFF, BOOKS]), rights([STAFF]), True),  # narrower
        (rights([STAFF]), rights([BOOKS]), True),
        (rights([USERS]), rights([USERS], [BOOKS]), True),
        (rights([USERS]), rights([USERS], names_only=[USERS]), True),
        (rights([STAFF], [BOOKS], late=[(STAFF, BOOKS)]), rights([STAFF], [BOOKS]), True),
    ],
)
def test_other_rights_than_the_folder_above(above, folder, expected):
    assert area_overlap.differs(folder, above) is expected
