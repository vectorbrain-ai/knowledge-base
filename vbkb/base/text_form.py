"""Forms of a text for comparing: without case, umlauts, accents and special characters.

Pure calculation. Stored fingerprints depend on the exact results: another result makes the AI
work on every dossier again.
"""

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any


def _resolved(text: Any) -> str:
    """Lowercase, umlauts resolved, every other accent apart from its letter."""
    word = str(text or "").casefold()
    for umlaut, replace in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        word = word.replace(umlaut, replace)
    return unicodedata.normalize("NFKD", word)


def normal(text: Any) -> str:
    """Lowercase, umlauts resolved, only letters and digits: the form for every comparison."""
    return "".join(char for char in _resolved(text) if char.isalnum() and char.isascii())


def words(text: Any) -> str:
    """Like `normal`, but the words stay apart, with one space between them."""
    word = "".join(char if char.isalnum() and char.isascii() else " " for char in _resolved(text))
    return " ".join(word.split())


def amount_normal(value: Any) -> str:
    """The amount as a number with two decimals, without currency, `net` and thousands dots; if
    no number can be recognized, the normalized spelling."""
    text = str(value or "").casefold()
    for word in ("euros", "euro", "eur", "€", "netto", "brutto", "zzgl", "mwst", "ust"):
        text = text.replace(word, " ")
    text = "".join(text.split())
    if re.fullmatch(r"\d[\d.,]*", text):
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
            text = text.replace(".", "")
        try:
            return f"{Decimal(text):.2f}"
        except InvalidOperation:
            pass
    return normal(value)
