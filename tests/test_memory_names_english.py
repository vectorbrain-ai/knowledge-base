"""Namen im Gedächtnis fest englisch: die 17 Konstanten tragen die festen englischen Werte, und
im Code (ohne die deutschen Pakete außerhalb des offenen Pakets) steht kein alter Name mehr in
einer Zeichenkette. `Allgemein.html` bleibt: die Seite heißt wie die Quelle in der Anpassung."""

import ast
import datetime
import re
from pathlib import Path

from tests.environment import private_addons
from vbkb.config import locations, registry
from vbkb.render import web_pages
from vbkb.render.wording import de, en
from vbkb.storage import analyses, dossier_parts, dossier_sheets, human_task, web_folder
from vbkb.tasks import docs, dossier_publish, web_output

VBKB = Path(__file__).resolve().parents[1] / "vbkb"
# Own add-on folder, then the extra folders (`VBKB_ADDON_PATHS`): their add-ons count too.
FOLDERS = private_addons.addon_folders()
SKIPPED = {folder / name for folder in FOLDERS for name in private_addons.NOT_ENGLISH}

# Alte Namen, wie sie als Datei- oder Ordnername in einer Zeichenkette stünden. „Abgleich“ und
# „KI-Kontingent“ allein sind Anzeigewörter und bleiben; gesucht wird nur der Name.
OLD_NAMES = re.compile(
    r"(?<![A-Za-z0-9])(_Projekt(?![a-zäöüß])|_Dokumentindex|_Beteiligte(?![a-zäöüß])|_Notizen"
    r"|_Ordner(?=\.md|\]\])|_Teile(?![a-zäöüß])|_Aktenaufbau|_Ordnerverzeichnis"
    r"|Abgleich(?=[/\\]|_[{<(\d\\])|Aktivitaet\.html|KI-Kontingent\.html|Wissensdatenbank-Doku"
    r"|_Anforderungen|_Vorsicht-Claude-Config|_Protokolle_und_Bilder)"
)


def test_memory_names_english():
    assert dossier_sheets.PAGE == "_Project.md"
    assert dossier_sheets.WEB_PAGE == "_Project.html"
    assert dossier_sheets.DOCUMENT_INDEX == "_Document_Index.md"
    assert dossier_sheets.PARTIES == "_Parties.md"
    assert human_task.NOTES == "_Notes.md"
    assert human_task.PLACEHOLDER == "_Folder.md"
    assert dossier_parts.PARTS == "_Parts"
    assert "_Parts" in analyses._EXCEPT
    assert web_folder.DOSSIER_STRUCTURE == "_Dossier_Structure.json"
    assert web_folder.FOLDER_DIRECTORY == "_Folder_Directory.txt"
    assert web_folder.RECONCILE_FOLDER == "Reconcile"
    assert (
        web_folder.reconcile_ref(datetime.date(2026, 12, 11)) == "Reconcile/Reconcile_2026-12-11.md"
    )
    assert r"/^Reconcile\/Reconcile_\d{4}" in web_pages._NIGHT_SCRIPT
    assert dossier_publish.NAMES.activity == "Activity.html"
    assert web_output.AI_PAGE == "AI-Quota.html"
    assert docs.FOLDER == "Knowledge-Base-Docs"
    assert locations.INBOX == "_Requests"
    assert locations.CONFIGURATION == "_Config"
    assert registry.ENTRIES["features.sidecar.file_name"].default == "_Logs_and_Images.md"


def test_docs_folder_not_in_the_catalogs():
    assert "docs.folder" not in de.TEXTS
    assert "docs.folder" not in en.TEXTS


def _strings(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.lineno, node.value


def test_no_old_name_in_strings_of_the_code():
    found = []
    extra = [(folder, p) for folder in FOLDERS[1:] for p in folder.rglob("*.py")]
    for root, file in sorted([*((VBKB, p) for p in VBKB.rglob("*.py")), *extra]):
        if SKIPPED & set(file.parents):
            continue
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for line, value in _strings(tree):
            for hit in OLD_NAMES.finditer(value):
                found.append(f"{file.relative_to(root)}:{line}: {hit.group(0)}")
    assert found == []


def test_no_old_name_in_the_settings_reference():
    text = (VBKB / "config" / "config_reference.json").read_text(encoding="utf-8")
    assert OLD_NAMES.findall(text) == []
    linux = (VBKB / "config" / "config_reference_linux.json").read_text(encoding="utf-8")
    assert OLD_NAMES.findall(linux) == []
