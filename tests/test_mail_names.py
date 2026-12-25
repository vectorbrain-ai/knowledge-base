import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import names


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("log: datei 1.txt", "log_datei_1.txt"),
        ("../../x", "x"),
        ("..\\..\\x", "x"),
        ("Angebot für Müller.pdf", "Angebot_für_Müller.pdf"),
        ("Mu\u0308ller.pdf", "M\u00fcller.pdf"),
        ("plan-2 & 50%.pdf", "plan-2_50_.pdf"),
        (".hidden.", "hidden"),
        ("CON.txt", "_CON.txt"),
        ("con", "_con"),
        ("Lpt1.tar.gz", "_Lpt1.tar.gz"),
        ("com¹", "_com¹"),
        ("console.txt", "console.txt"),
        ("", "unnamed"),
        (" ../ ", "unnamed"),
    ],
)
def test_safe_name(name, expected):
    assert names.safe_name(name, 80) == expected


@pytest.mark.parametrize(
    ("name", "length", "expected"),
    [
        ("abcdefghij.pdf", 8, "abcd.pdf"),
        ("abc def.pdf", 8, "abc.pdf"),
        ("abcdefghij", 4, "abcd"),
        ("a.abcdefghij", 5, "a.abc"),
        ("console.txt", 7, "_co.txt"),
    ],
)
def test_safe_name_shortens_and_keeps_the_extension(name, length, expected):
    assert names.safe_name(name, length) == expected


def test_free_path_counts_up_before_the_extension(tmp_path):
    path = tmp_path / "plan.pdf"
    assert names.free_path(path) == path
    path.touch()
    assert names.free_path(path) == tmp_path / "plan_2.pdf"
    (tmp_path / "plan_2.pdf").touch()
    assert names.free_path(path) == tmp_path / "plan_3.pdf"


def test_free_path_does_not_split_a_folder_name(tmp_path):
    folder = tmp_path / "offer_v1.2"
    folder.mkdir()
    assert names.free_path(folder) == tmp_path / "offer_v1.2_2"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Re: Offer no. 5 and the plans", "Re_Offer_no._5_and_t"),
        ("Offer no. 5 for you. Thanks", "Offer_no._5_for_you"),
        ("- Mu\u0308ller -", "M\u00fcller"),
        ("?! -- ...", ""),
        ("", ""),
    ],
)
def test_safe_title(text, expected):
    assert names.safe_title(text, 20) == expected
