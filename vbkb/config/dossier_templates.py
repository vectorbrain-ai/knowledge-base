"""The templates for the structure of a dossier that the admin interface offers.

They are files `templates/<language>/<name>.json`, pure data. A new file is a new template, without
a change to the program. A template belongs to exactly one language and needs no counterpart in
another one. Its fields:

- `title`, `text`: its name and one or two sentences about it.
- `notes`: a list of sentences to read before it is taken over; may be missing.
- `settings`: values for all settings in `SETTINGS` and, if wanted, those in `OPTIONAL`, written as
  in the config; missing fields get their default. Keywords are added to those of the company,
  the filter text is taken over only where the company has none.

A template with a mistake is left out with a warning in the log.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vbkb.base import files, log
from vbkb.config import load, page_shape, registry

FOLDER = Path(__file__).resolve().parent / "templates"
SETTINGS = (page_shape.PAGE, page_shape.HEADER, page_shape.VALUE_LISTS)
OPTIONAL = ("features.facts.keywords", "dossier.findings_filter")

_log = log.logger(__name__)


def of_language(language: str) -> list[dict[str, Any]]:
    """The templates of the language by file name; none is an empty list."""
    result = []
    for file in sorted((FOLDER / language).glob("*.json")):
        try:
            result.append(read(file))
        except (OSError, ValueError) as error:
            _log.warning("Template %s left out: %s", file.name, log.error_text(error))
    return result


def read(file: Path) -> dict[str, Any]:
    """One template (`name` is that of the file) with all fields of its settings; `ValueError`
    names a mistake."""
    raw = files.read_json(file)
    if not isinstance(raw, Mapping):
        raise ValueError("not an object")
    notes = raw.get("notes", [])
    texts = [raw.get("title"), raw.get("text"), *(notes if isinstance(notes, list) else [None])]
    if not all(isinstance(text, str) and text.strip() for text in texts):
        raise ValueError("title, text and notes must be texts")
    settings = raw.get("settings")
    if not isinstance(settings, Mapping) or set(settings) - set(OPTIONAL) != set(SETTINGS):
        needed, optional = ", ".join(SETTINGS), ", ".join(OPTIONAL)
        raise ValueError(f"settings must be exactly {needed}; only {optional} may be added")
    values = {}
    for key, value in settings.items():
        check = load.value_check(key, registry.ENTRIES[key], value, expand=False)
        if mistakes := (*check.error, *check.warnings):
            raise ValueError("; ".join(mistakes))
        values[key] = check.value
    return {
        "name": file.stem,
        "title": raw["title"],
        "text": raw["text"],
        "notes": notes,
        "settings": values,
    }
