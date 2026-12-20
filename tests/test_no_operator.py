"""Guard "operator": The operator's name appears nowhere in the code.

The operator is called `betreiber` in the code, its name comes from the config; texts contain
the placeholder `{betreiber}`. Every file under `vbkb\\` (addons included) and under `tests\\` is
checked, except this test itself. The searched word is assembled here, so that this file does
not contain it either.

Exceptions: tests that check the exact opposite, that a text does **not** contain the word; the
list only gets shorter (an entry that no longer contains the word makes the second test fail).
"""

from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parent.parent
WORD = ("vector" + "brain").encode("utf-8")
FOLDER = ("vbkb", "tests")
STAGING = {"__pycache__", ".pytest_cache", ".ruff_cache"}
EXCEPTIONS = {
    "tests/test_reconcile_report.py": "prüft, dass der Hinweis den Namen nicht nennt",
    "tests/test_ai_round.py": "prüft, dass die Meldung den Namen nicht nennt",
    "tests/test_feedback.py": "prüft, dass der Eintrag den Namen nicht nennt",
    "tests/test_wording.py": "prüft, dass kein Wortlaut den Namen nennt",
}


def _files() -> list[Path]:
    find = []
    for folder in FOLDER:
        for path in sorted((REPOSITORY / folder).rglob("*")):
            parts = set(path.relative_to(REPOSITORY).parts)
            if path.is_file() and not parts & STAGING and path.suffix != ".pyc":
                find.append(path)
    return find


def _rel_path(path: Path) -> str:
    return path.relative_to(REPOSITORY).as_posix()


def test_no_operator_name_in_the_code():
    itself = Path(__file__).resolve()
    files = _files()
    assert any(_rel_path(p).startswith("vbkb/addons/") for p in files)
    hit = [
        _rel_path(path)
        for path in files
        if path.resolve() != itself
        and _rel_path(path) not in EXCEPTIONS
        and WORD in path.read_bytes().lower()
    ]
    assert hit == []


@pytest.mark.parametrize("rel_path", sorted(EXCEPTIONS))
def test_exceptions_only_get_fewer(rel_path):
    assert WORD in (REPOSITORY / rel_path).read_bytes().lower(), (
        f"{rel_path} nennt den Namen nicht mehr — Eintrag aus AUSNAHMEN streichen"
    )
