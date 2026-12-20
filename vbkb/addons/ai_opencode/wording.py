"""Texts of the package `ai_opencode` — the catalog of display texts (`CATALOG`): the reasons of a
failed session and the explanations of the settings, per language in `texts/de.py`,
`texts/en.py`, `texts/en_gb.py` and `texts/es.py`, keys with `ai_opencode.` in front. The
connector hands it over at the extension point (`domain.AiConnector(..., wording=CATALOG)`);
`text` reads in the configured language.

It is in the package, not in `render.wording`: otherwise the core would name the connector.
"""

from vbkb.base import catalog

CATALOG = catalog.Catalog.of_package("vbkb.addons.ai_opencode.texts")
text = CATALOG.text
