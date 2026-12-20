"""Tests der Sprache der KI-Aufträge: englisch im Code, Sprachsatz in jedem Auftrag, Anpassung
der Firma wörtlich."""

import ast
import re
from datetime import date
from pathlib import Path

from tests import test_ai_jobs as base
from vbkb.config import page_shape
from vbkb.render import ai_jobs as aj

SOURCE = Path(aj.__file__)
_GERMAN_LETTERS = re.compile(r"[äöüÄÖÜß]")
_GERMAN_WORDS = ("Antworte", "Schreibe", "Liefere", "Akte", "Vorgang", "Beteiligte")


def _jobs() -> dict[str, str]:
    dossier = base.dossier(corrections=("Note.",), hints=("Hint.",))
    return {
        "initial_fill": aj.initial_fill(dossier),
        "update": aj.update(dossier, parts={"status": base.STATUS_TODAY}, header=base.HEADER_TODAY),
        "refill": aj.refill(dossier, missing=["status"], header_missing=True),
        "key_facts": aj.key_facts(folder_name="4711", shape=base.SHAPE, items=base._list()),
        "keywords": aj.document_job([base.document()], keywords=aj.KeywordValue()).text,
        "facts": aj.document_job([base.document()], facts=base.FACTS).text,
        "notes": aj.document_job([base.document()], facts=base.FACTS, notes=True).text,
        "both": aj.document_job(
            [base.document()],
            keywords=aj.KeywordValue(),
            facts=base.FACTS,
            read_day=date(2026, 12, 10),
        ).text,
        "parties": base.parties(),
        "calibration": base.cal(),
    }


def test_every_job_has_language_line():
    for name, job in _jobs().items():
        assert aj.language_line() in job, name


def _docstrings(tree: ast.AST) -> set[int]:
    nodes = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, nodes) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def test_no_german_in_job_code():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    skip = _docstrings(tree)
    german = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            text = node.value
            if _GERMAN_LETTERS.search(text) or any(w in text for w in _GERMAN_WORDS):
                german.append((node.lineno, text))
    assert german == []


def test_job_keeps_company_page_text():
    parties = base.snippet(
        "parties", [base.field("name")], instruction="Wer ist beteiligt.", section="C. Beteiligte"
    )
    shape = page_shape.PageShape(
        sections=(base.section("C. Beteiligte", "ai", parties),),
        header_fields=base.SHAPE.header_fields,
        value_lists=base.SHAPE.value_lists,
        error=(),
    )
    job = aj.initial_fill(base.dossier(shape=shape))
    assert "C. Beteiligte" in job and "Wer ist beteiligt." in job
