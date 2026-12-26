"""What the editor of the dossier in the admin interface needs besides the settings: the rules of
the page shape, the search patterns fixed in the program and the templates of the set language."""

from typing import Any

from vbkb.config import dossier_templates, page_shape, registry
from vbkb.tasks import document_ai, parties_occurrences

# Stands in the whole pattern for the postal code of the config.
POSTAL_CODE_MARK = "{postal_code}"


def data(language: str) -> dict[str, Any]:
    """`rules` (what `page_shape` allows; `program_fields` are the header fields the program writes
    itself), `patterns` (regular expressions of Python; `postal_code`
    and the date forms with the mark the page fills in) and `templates`."""
    return {
        "rules": {
            "types": list(page_shape.FIELD_TYPE),
            "header_types": list(page_shape.HEADER_TYPE),
            "sources": list(page_shape.SOURCES),
            "with_snippets": list(page_shape.WITH_SNIPPETS),
            "blocks": list(page_shape.BLOCKS),
            "reserved": list(page_shape.RESERVED),
            "program_fields": list(page_shape.PROGRAM_FIELDS),
        },
        "patterns": {
            "address": parties_occurrences.MAIL_EXPRESSION,
            "postal_code": parties_occurrences.postal_code_expression(POSTAL_CODE_MARK),
            "postal_code_mark": POSTAL_CODE_MARK,
            "month_mark": registry.MONTH_NAME,
            "month_abbreviation": document_ai.ABBREVIATION_LENGTH,
        },
        "templates": dossier_templates.of_language(language),
    }
