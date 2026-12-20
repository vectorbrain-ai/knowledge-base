"""Texts of the package `quota_budget` — the catalog of its display texts (`CATALOG`): the
reasons of the release, the display and the command `vbkb ai-quota`, per language in
`texts/de.py`, `texts/en.py`, `texts/en_gb.py` and `texts/es.py`, keys with `quota_budget.` or
`config.quota_budget.` in front. The calculator hands it over at the extension point
(`domain.QuotaCalculator(..., wording=wording.CATALOG)`); `text` reads in the set language.

It lives in the package, not in `render.wording`: otherwise the core would name the calculator.
"""

from vbkb.base import catalog

CATALOG = catalog.Catalog.of_package("vbkb.addons.quota_budget.texts")
text = CATALOG.text
