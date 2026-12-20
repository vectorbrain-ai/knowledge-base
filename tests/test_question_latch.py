"""Tests for the latches of the addon `questions`: who may ask and what remains of the message
as the question.

The latches are pure rules: list,
secret code and citation pattern are passed in. Whether a channel demands the code is up to
the channel (mail yes, Telegram no); „channel on“ here only means that the addon is loaded —
the latches themselves know no switch. Neutral examples (`chef@beispiel.test`, ID „4711“).
"""

from pathlib import Path

from tests.environment import locations as test_locations
from vbkb.addons import questions
from vbkb.addons.questions import latch
from vbkb.addons.questions.texts import de as texts_de
from vbkb.addons.questions.texts import es as texts_es
from vbkb.config import settings

CODE = "Sesam42"
# The citation pattern: fixed default list, German and English, independent of the language.
PATTERN = texts_de.DEFAULTS["questions.citation_pattern"]
MAIL_LIST = [{"identifier": "chef@beispiel.test", "name": "Chef"}]
TELEGRAM_LIST = [{"identifier": "4711", "name": "Chef"}]


def _mail(sender: str, text: str, *, secret_code: str = CODE, items=None) -> bool:
    return latch.authorized(
        sender,
        MAIL_LIST if items is None else items,
        with_code=True,
        text=text,
        secret_code=secret_code,
    )


def _telegram(sender: str, text: str = "Stand bei 4711?", *, items=None) -> bool:
    return latch.authorized(
        sender, TELEGRAM_LIST if items is None else items, with_code=False, text=text
    )


# --- Authorization ----------------------------------------------------------------------------


def test_valid_if_sender_and_code_match():
    """Mail: sender on the list, the code is in the text — the question is answered."""
    assert _mail("chef@beispiel.test", f"Wie ist der Stand bei 4711? {CODE}")


def test_sender_case_insensitive():
    """Mail: case and whitespace around the address do not matter."""
    assert _mail("  Chef@Beispiel.TEST ", f"{CODE} Stand?")
    assert _mail("CHEF@BEISPIEL.TEST", f"{CODE} Stand?")


def test_is_on_whitelist_case_insensitive():
    """The same list in a different spelling matches; an address that is not on it
    stays out even in the same spelling."""
    items = [{"identifier": "Chef@Beispiel.Test", "name": "Chef"}]
    assert latch.on_list("chef@beispiel.test", items)
    assert latch.on_list(" CHEF@beispiel.test\n", items)
    assert not latch.on_list("Fremd@Beispiel.Test", items)
    assert not latch.on_list("chef@beispiel.test.anderswo", items)


def test_invalid_if_sender_is_foreign():
    """Mail: foreign sender with the right code — no answer (and no message: the rule only
    says no, it writes nothing)."""
    assert not _mail("fremd@anderswo.test", f"Stand bei 4711? {CODE}")


def test_invalid_if_code_is_missing():
    """Mail: an authorized person without code in the text stays unanswered; the code counts only
    written exactly so (case), but may stand in the middle of a word."""
    assert not _mail("chef@beispiel.test", "Wie ist der Stand bei 4711?")
    assert not _mail("chef@beispiel.test", f"{CODE.upper()} Stand?")
    assert not _mail("chef@beispiel.test", f"{CODE.capitalize().swapcase()} Stand?")
    assert _mail("chef@beispiel.test", f"Stand bei 4711?x{CODE}x")


def test_invalid_if_code_demanded_but_not_configured():
    """Mail: if no secret code is configured, nobody is authorized — not even with an empty
    code, which would „occur“ in every text."""
    assert not _mail("chef@beispiel.test", f"Stand? {CODE}", secret_code="")
    assert not _mail("chef@beispiel.test", "Stand?", secret_code="")


def test_without_code_the_whitelist_suffices():
    """Telegram: ID on the list, text without code — answered (the ID is assigned by
    Telegram, it cannot be forged)."""
    assert _telegram("4711")
    assert _telegram(" 4711 ", "/start")


def test_without_code_foreign_sender_stays_out():
    """Telegram: ID 9999 is not on the list."""
    assert not _telegram("9999")
    assert not _telegram("47110")


def test_without_code_empty_sender_is_rejected():
    """Telegram: without a usable sender (group chat, unusable update) no answer —
    not even if the list had an empty entry."""
    assert not _telegram("")
    assert not _telegram("   ")
    assert not _telegram("", items=[{"identifier": "", "name": "empty"}, *TELEGRAM_LIST])


def test_empty_whitelist_lets_nobody_through():
    """Empty list — nobody is answered, with and without code."""
    assert not _mail("chef@beispiel.test", f"Stand? {CODE}", items=[])
    assert not _telegram("4711", items=[])
    assert latch.identifiers([]) == frozenset()


def test_sender_address_normalized_and_extracted_from_display_name():
    """Mail: from „Kurt Chef <Chef@Beispiel.TEST>“ the address `chef@beispiel.test` is taken;
    it is authorized and is the ID that is replied to (`channel`)."""
    sender = latch.sender("Kurt Chef <Chef@Beispiel.TEST>")
    assert sender == "chef@beispiel.test"
    assert _mail(sender, f"{CODE} Stand?")
    assert latch.sender("  chef@beispiel.test ") == "chef@beispiel.test"
    assert latch.sender('"Chef, Kurt" <chef@beispiel.test>') == "chef@beispiel.test"
    assert latch.sender("") == ""


# --- Cutting out the question -----------------------------------------------------------------


def _round(tmp_path: Path, config: dict | None = None) -> settings.Settings:
    reason = {"ai": {"connector": ""}, "features": {"addons": [questions.ADDON]}}
    locations = test_locations.fresh_locations(tmp_path / "world", config=reason, example=False)
    if config:
        locations.config_change(config)
    return settings.for_round(settings.start(locations.config), addons=questions.SETTINGS)


def test_citation_pattern_comes_from_the_config(tmp_path):
    """The citation pattern comes from the config (`questions.citation_pattern`): The default does
    not cut off „###“, a configured pattern does."""
    text = "Stand bei 4711?\n### Signatur\nChef"
    default = _round(tmp_path / "a").value(questions.CITATION_PATTERN)
    own = _round(tmp_path / "b", {"questions": {"citation_pattern": ["^###"]}}).value(
        questions.CITATION_PATTERN
    )
    assert latch.question(text, default) == "Stand bei 4711? ### Signatur Chef"
    assert latch.question(text, own) == "Stand bei 4711?"


def test_empty_citation_pattern_cuts_nothing_off():
    """`[]` (entered or passed to `latch.question`) means: cut nothing off — the lines are
    only joined."""
    text = "Stand bei 4711?\n\nAm 11.12.2026 schrieb chef@beispiel.test:\n> alte Frage"
    assert latch.question(text, []) == (
        "Stand bei 4711? Am 11.12.2026 schrieb chef@beispiel.test: > alte Frage"
    )


def test_removes_secret_code():
    """The secret code is removed from the question (every occurrence), the rest stays."""
    text = f"{CODE} Wie ist der Stand bei 4711? {CODE}"
    assert latch.question(text, PATTERN, CODE) == "Wie ist der Stand bei 4711?"
    assert latch.question(f"Stand{CODE}?", [], CODE) == "Stand?"
    assert latch.question("Stand?", [], "") == "Stand?"


def test_cuts_off_citation():
    """From the line „Am … schrieb …:“ or the first „>“ line the rest is cut off —
    a code in the citation goes with it; what consists only of citation becomes empty
    (quietly done)."""
    text = (
        f"Wie ist der Stand bei 4711? {CODE}\n"
        "\n"
        "Am 11.12.2026 um 10:15 schrieb Chef <chef@beispiel.test>:\n"
        f"> Frage von gestern {CODE}\n"
    )
    assert latch.question(text, PATTERN, CODE) == "Wie ist der Stand bei 4711?"
    citation = "Stand bei 4711?\n> alte Zeile\nnach dem Zitat"
    assert latch.question(citation, PATTERN) == "Stand bei 4711?"
    assert latch.question(f"> nur Zitat {CODE}", PATTERN, CODE) == ""
    assert latch.question(f"  {CODE}  \n", PATTERN, CODE) == ""


def test_trims_whitespace():
    """Whitespace at the front, back and around the code is each joined into one space."""
    text = f"  \n Wie ist  der Stand\tbei   {CODE}   4711? \n\n"
    assert latch.question(text, PATTERN, CODE) == "Wie ist der Stand bei 4711?"


def test_does_not_cut_off_a_real_question_as_citation():
    """A question that begins with „Am …“ and contains „schrieb“ further down is no citation:
    the pattern applies only within one line."""
    text = "Am Montag war ich bei 4711.\nWer schrieb den letzten Bericht:\nbitte kurz"
    assert latch.question(text, PATTERN) == (
        "Am Montag war ich bei 4711. Wer schrieb den letzten Bericht: bitte kurz"
    )


def test_cuts_off_spanish_citation():
    """The default of the language `es` cuts off Spanish quote heads and header blocks."""
    spanish = texts_es.DEFAULTS["questions.citation_pattern"]
    question = "Stand bei 4711?"
    for head in (
        "El lun, 3 mar 2026 a las 10:15, Chef <chef@beispiel.test> escribió:",
        "-----Mensaje original-----",
        "De: Chef <chef@beispiel.test>",
        "Enviado: 3 de marzo de 2026",
    ):
        assert latch.question(f"{question}\n{head}\nvieja pregunta", spanish) == question, head
    assert latch.question(f"{question}\n> vieja pregunta", spanish) == question
