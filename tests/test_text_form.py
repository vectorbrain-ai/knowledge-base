"""Tests for `base.text_form`: the exact results. Stored fingerprints depend on them, so a changed
result here makes the AI work on every dossier again."""

import pytest

from vbkb.base import text_form


@pytest.mark.parametrize(
    ("text", "normal", "words"),
    [
        ("", "", ""),
        (None, "", ""),
        (0, "", ""),
        (False, "", ""),
        (True, "true", "true"),
        (1370, "1370", "1370"),
        (" \t\n-", "", ""),
        ("Müller & Söhne GmbH", "muellersoehnegmbh", "mueller soehne gmbh"),
        ("ÄÖÜ äöü", "aeoeueaeoeue", "aeoeue aeoeue"),
        ("Hauptstraße 1", "hauptstrasse1", "hauptstrasse 1"),
        ("STRAẞE", "strasse", "strasse"),
        # Decomposed umlauts lose their dots, composed ones become two letters
        ("Mu\u0308ller", "muller", "mu ller"),
        ("Café Señor", "cafesenor", "cafe sen or"),
        ("Łódź", "odz", "o dz"),
        ("ﬁn ½ m²", "fin12m2", "fin 1 2 m2"),
        ("1.234,50 €", "123450", "1 234 50"),
        ("AB-12/3", "ab123", "ab 12 3"),
        ("Договор 7", "7", "7"),
    ],
)
def test_exact_form(text, normal, words):
    assert text_form.normal(text) == normal
    assert text_form.words(text) == words


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", ""),
        (None, ""),
        ("12.345", "12345.00"),
        ("12,5", "12.50"),
        ("100,50 Euro", "100.50"),
        ("10050 Euro", "10050.00"),
        ("10.050 euros", "10050.00"),
        ("1.234,50 € netto", "1234.50"),
        ("1234.50", "1234.50"),
        (1234.5, "1234.50"),
        ("1.2.3", "123"),
        ("nach Aufwand", "nachaufwand"),
        ("-5 €", "5"),
    ],
)
def test_exact_amount(value, expected):
    assert text_form.amount_normal(value) == expected
