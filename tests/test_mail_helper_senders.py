import json
import os
from datetime import date

import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import formats, senders

ANNA = "anna@example.com"
DAY_1 = date(2026, 12, 25)
DAY_2 = date(2026, 12, 26)


def entry(case: str, confirmed: date, case_type: str = "Projects", name: str = "") -> dict:
    return {"type": case_type, "case": case, "name": name, "confirmed": confirmed.isoformat()}


def stored(home) -> dict:
    return json.loads((home / "senders.json").read_text(encoding="utf-8"))


def test_without_a_file_nobody_is_known(tmp_path):
    assert senders.find(tmp_path, ANNA) == []
    assert senders.remove(tmp_path, ANNA, "Projects", "3715") == []
    assert list(tmp_path.iterdir()) == []


def test_assign_and_find(tmp_path):
    expected = [entry("3715", DAY_1, name="Müller")]
    assert senders.assign(tmp_path, ANNA, "Projects", "3715", "Müller", DAY_1) == expected
    assert senders.find(tmp_path, ANNA) == expected
    assert senders.find(tmp_path, "ben@example.com") == []
    assert stored(tmp_path) == {ANNA: expected}
    assert [path.name for path in tmp_path.iterdir()] == ["senders.json"]


@pytest.mark.parametrize(
    "address",
    [
        "Anna <Anna@Example.com>",
        "<ANNA@example.com>",
        " anna@example.com ",
        "Smith, Anna <anna@example.com>",
        '"Smith, Anna" <anna@example.com>',
        "anna@example.com <anna@example.com>",
        'Anna 5" <anna@example.com>',
        '"ben@example.com <ben@example.com>" <anna@example.com>',
    ],
)
def test_spellings_of_one_address(tmp_path, address):
    senders.assign(tmp_path, address, "Projects", "3715", "", DAY_1)
    assert list(stored(tmp_path)) == [ANNA]
    assert senders.find(tmp_path, address) == senders.find(tmp_path, ANNA) != []


def test_assigning_again_renews_the_date(tmp_path):
    senders.assign(tmp_path, ANNA, "Projects", "3715", "Riverside", DAY_1)
    assert senders.assign(tmp_path, ANNA, "Projects", "3715", "Riverside 2", DAY_2) == [
        entry("3715", DAY_2, name="Riverside 2")
    ]


def test_assigning_again_without_a_name_keeps_it(tmp_path):
    senders.assign(tmp_path, ANNA, "Projects", "3715", "Riverside", DAY_1)
    assert senders.assign(tmp_path, ANNA, "Projects", "3715", "", DAY_2) == [
        entry("3715", DAY_2, name="Riverside")
    ]


def test_newest_first(tmp_path):
    senders.assign(tmp_path, ANNA, "Projects", "3715", "", DAY_2)
    senders.assign(tmp_path, ANNA, "Projects", "3820", "", DAY_1)
    expected = [entry("3715", DAY_2), entry("3820", DAY_1)]
    assert senders.find(tmp_path, ANNA) == expected
    # On the same day the last one said counts.
    assert senders.assign(tmp_path, ANNA, "Projects", "3820", "", DAY_2) == [
        entry("3820", DAY_2),
        entry("3715", DAY_2),
    ]


def test_same_number_with_another_type_is_another_case(tmp_path):
    senders.assign(tmp_path, ANNA, "Projects", "3715", "", DAY_1)
    senders.assign(tmp_path, ANNA, "Offers", "3715", "", DAY_1)
    assert senders.remove(tmp_path, ANNA, "Projects", "3715") == [entry("3715", DAY_1, "Offers")]


def test_removing_the_last_case_removes_the_address(tmp_path):
    senders.assign(tmp_path, ANNA, "Projects", "3715", "", DAY_1)
    senders.assign(tmp_path, "ben@example.com", "Projects", "3715", "", DAY_1)
    assert senders.remove(tmp_path, ANNA, "Projects", "3715") == []
    assert list(stored(tmp_path)) == ["ben@example.com"]


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b'{"anna@example.com": [',
        b"\xff\xfe",
        b"[]",
        b"null",
        b'{"anna@example.com": {}}',
        b'{"ben@example.com": ["3715"]}',
        b'{"anna@example.com": [{"type": "Projects", "case": "3715", "name": ""}]}',
        b'{"anna@example.com": [{"type": "Projects", "case": 3715, "name": "",'
        b' "confirmed": "2026-12-25"}]}',
        b"[" * 200_000,
    ],
)
def test_a_broken_file_is_reported_and_left_alone(tmp_path, content):
    path = tmp_path / "senders.json"
    path.write_bytes(content)
    for call in (
        lambda: senders.find(tmp_path, ANNA),
        lambda: senders.assign(tmp_path, ANNA, "Projects", "3715", "", DAY_1),
        lambda: senders.remove(tmp_path, ANNA, "Projects", "3715"),
    ):
        with pytest.raises(formats.MailError) as info:
            call()
        assert info.value.code == "senders_unreadable"
    assert path.read_bytes() == content
    assert list(tmp_path.iterdir()) == [path]


def test_a_failed_write_keeps_the_old_file(tmp_path, monkeypatch):
    senders.assign(tmp_path, ANNA, "Projects", "3715", "", DAY_1)
    before = (tmp_path / "senders.json").read_bytes()

    def fail(*_):
        raise PermissionError

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(PermissionError):
        senders.assign(tmp_path, ANNA, "Projects", "3820", "", DAY_2)
    assert (tmp_path / "senders.json").read_bytes() == before


@pytest.mark.parametrize(
    "address",
    [
        "",
        "Anna",
        "anna@",
        "@example.com",
        "a b@c",
        "anna@example.com, ben@example.com",
        "Anna <anna@example.com>, Ben <ben@example.com>",
        "Anna <anna@example.com>; ben@example.com",
        "anna@example.com, Ben <ben@example.com>",
        '"Smith, Anna" <anna@example.com>, "Ben" <ben@example.com>',
        "anna\ud83d@example.com",
    ],
)
def test_bad_address(tmp_path, address):
    for call in (
        lambda: senders.find(tmp_path, address),
        lambda: senders.assign(tmp_path, address, "Projects", "3715", "", DAY_1),
        lambda: senders.remove(tmp_path, address, "Projects", "3715"),
    ):
        with pytest.raises(formats.MailError) as info:
            call()
        assert info.value.code == "bad_address"
    assert list(tmp_path.iterdir()) == []


def test_the_first_write_creates_the_folder(tmp_path):
    home = tmp_path / "new" / "home"
    assert senders.find(home, ANNA) == []
    assert not home.exists()
    expected = [entry("3715", DAY_1)]
    assert senders.assign(home, ANNA, "Projects", "3715", "", DAY_1) == expected
    assert stored(home) == {ANNA: expected}


@pytest.mark.parametrize(
    ("values", "field"),
    [
        (("", "3715", ""), "type"),
        (("Projects", " ", ""), "case"),
        (("\ud83d", "3715", ""), "type"),
        (("Projects", "\ud83d", ""), "case"),
        (("Projects", "3715", "\ud83d"), "name"),
    ],
)
def test_bad_values(tmp_path, values, field):
    calls = [lambda: senders.assign(tmp_path, ANNA, *values, DAY_1)]
    if field != "name":
        calls.append(lambda: senders.remove(tmp_path, ANNA, *values[:2]))
    for call in calls:
        with pytest.raises(formats.MailError) as info:
            call()
        assert (info.value.code, info.value.values) == ("bad_value", {"field": field})
    assert list(tmp_path.iterdir()) == []
