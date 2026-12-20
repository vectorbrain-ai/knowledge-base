"""Texte des Pakets `ai_claude` — der Katalog der Anzeigetexte (`CATALOG`): die Anzeige des
Anschlusses und seine Prüfmeldungen, je Sprache in `texts/de.py` und `texts/en.py`, Schlüssel mit
`ai_claude.` vorn. Der Anschluss gibt ihn an der Einhängestelle mit
(`domain.AiConnector(..., wording=wording.CATALOG)`); `text` liest in der eingestellten Sprache.

Er steht im Paket, nicht in `render.wording`: Sonst nennte der Kern den Anschluss.
"""

from vbkb.base import catalog

CATALOG = catalog.Catalog.of_package("vbkb.addons.ai_claude.texts")
text = CATALOG.text
