"""Prüftest: Fehlertexte und Protokollzeilen im Code sind englisch (nicht in der Sprachdatei)."""

import ast
import re
from pathlib import Path

from tests.environment import private_addons

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "vbkb"
# Own add-on folder, then the extra folders (`VBKB_ADDON_PATHS`): their add-ons count too.
FOLDERS = private_addons.addon_folders()
SKIPPED = tuple(folder / name for folder in FOLDERS for name in private_addons.NOT_ENGLISH)
LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical"}
# Umlaute, sechs feste Wörter und häufige deutsche Wörter ohne englischen Doppelgänger.
GERMAN_WORDS = (
    "nicht kein keine fehlt gescheitert ungültig "
    "ohne schon vorhanden erwartet keinen einen eine und oder ist wird nur noch liegt steht "
    "kann muss bei nach aus Datei Ordner Akte"
)
GERMAN = re.compile(
    r"[äöüÄÖÜß]|\b(?:" + "|".join(GERMAN_WORDS.split()) + r")\b",
    re.IGNORECASE,
)


def _is_catalog_call(node: ast.AST) -> bool:
    """`wording.text(...)`, `<paket>.WORDING.text(...)`, `catalog.text(...)`: Terminal-Ausgabe."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "text"
    )


def _strings(node: ast.AST):
    """Alle Zeichenketten unterhalb von `node` (auch f-String-Teile), Katalogaufrufe ausgenommen."""
    if _is_catalog_call(node):
        return
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node
    for child in ast.iter_child_nodes(node):
        yield from _strings(child)


def _names(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def _is_log_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in LOG_METHODS
    )


def _module_constants(tree: ast.Module) -> dict[str, ast.AST]:
    found: dict[str, ast.AST] = {}
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and stmt.value is not None:
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    found[target.id] = stmt.value
        elif (
            isinstance(stmt, ast.AnnAssign)
            and stmt.value is not None
            and isinstance(stmt.target, ast.Name)
        ):
            found[stmt.target.id] = stmt.value
    return found


def _local_assignments(func: ast.AST) -> dict[str, list[ast.AST]]:
    """Zuweisungen (Assign/AnnAssign) im Rumpf einer Funktion: Name -> zugewiesene Ausdrücke."""
    found: dict[str, list[ast.AST]] = {}
    for node in ast.walk(func):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    found.setdefault(target.id, []).append(node.value)
        elif (
            isinstance(node, ast.AnnAssign)
            and node.value is not None
            and isinstance(node.target, ast.Name)
        ):
            found.setdefault(node.target.id, []).append(node.value)
    return found


def _error_and_log_roots(scope: ast.AST) -> tuple[list[ast.AST], set[str]]:
    """Ausdrücke von `raise` und Protokollaufrufen unter `scope` und die dort benutzten Namen."""
    roots: list[ast.AST] = []
    used: set[str] = set()
    for node in ast.walk(scope):
        if isinstance(node, ast.Raise) and node.exc is not None:
            roots.append(node.exc)
            used |= _names(node.exc)
        elif _is_log_call(node):
            roots.append(node)
            used |= _names(node)
    return roots, used


def _findings(path: Path, root: Path = ROOT) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    constants = _module_constants(tree)
    roots, used = _error_and_log_roots(tree)
    roots.extend(constants[name] for name in sorted(used) if name in constants)
    for func in ast.walk(tree):
        if isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
            _, func_used = _error_and_log_roots(func)
            local = _local_assignments(func)
            for name in sorted(func_used & local.keys()):
                roots.extend(local[name])
    seen: set[tuple[int, str]] = set()
    lines: list[str] = []
    rel = path.relative_to(root)
    for expr in roots:
        for const in _strings(expr):
            key = (const.lineno, const.value)
            if key not in seen and GERMAN.search(const.value):
                seen.add(key)
                lines.append(f"{rel}:{const.lineno}: {const.value!r}")
    return lines


def _code_files() -> list[Path]:
    extra = [p for folder in FOLDERS[1:] for p in folder.rglob("*.py")]
    return sorted(p for p in [*PACKAGE.rglob("*.py"), *extra] if not set(SKIPPED) & set(p.parents))


def _root(path: Path) -> Path:
    """The folder a reported line names the file from: the code folder or its extra folder."""
    return next(root for root in (ROOT, *FOLDERS[1:]) if path.is_relative_to(root))


def test_no_german_in_errors_and_logs():
    found = [line for path in _code_files() for line in _findings(path, _root(path))]
    assert not found, f"{len(found)} deutsche Texte in Fehlern/Protokoll:\n" + "\n".join(found)


def test_checker_flags_german_and_spares_catalog(tmp_path):
    """Der Prüfer selbst: Fehler, Protokoll und Konstante schlagen an, Katalogaufrufe nicht."""
    source = (
        'MSG = "Datei fehlt"\n'
        "def f(log, wording):\n"
        '    log.info(f"Wert {1} nicht da")\n'
        '    log.warning("All fine")\n'
        "    log.error(MSG)\n"
        '    raise ValueError("Größe falsch")\n'
        "def g(wording):\n"
        '    raise ValueError(wording.text("kein_key"))\n'
        'OTHER = "keine Konstante im Fehler"\n'
    )
    probe = tmp_path / "probe.py"
    probe.write_text(source, encoding="utf-8")
    found = _findings(probe, tmp_path)
    texts = " ".join(found)
    assert "Datei fehlt" in texts
    assert "nicht da" in texts
    assert "Größe falsch" in texts
    assert "kein_key" not in texts
    assert "keine Konstante" not in texts
    assert "All fine" not in texts


def test_checker_follows_local_variables_and_broader_words(tmp_path):
    """Lokale Variablen im selben Funktionsrumpf zählen wie Konstanten; Wortliste ohne Umlaut."""
    source = (
        "def f(log):\n"
        '    reason = f"Ziel {1} schon vorhanden"\n'
        "    raise ValueError(reason)\n"
        "def g(log):\n"
        '    notice: str = "Ordner liegt da"\n'
        "    log.warning(notice)\n"
        "def h(log):\n"
        '    unused = "Datei und Ordner"\n'
        '    log.info("Target exists and is in use")\n'
        "def i():\n"
        '    reason = "Target already exists"\n'
        "    raise ValueError(reason)\n"
    )
    probe = tmp_path / "probe.py"
    probe.write_text(source, encoding="utf-8")
    texts = " ".join(_findings(probe, tmp_path))
    assert "schon vorhanden" in texts
    assert "Ordner liegt da" in texts
    assert "Datei und Ordner" not in texts
    assert "Target" not in texts
