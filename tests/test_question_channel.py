"""Tests for the channel interface of the addon `questions`: fetch, send, mark — and the latch
„reply only to an ID on the list“.

Also: a message is immutable, and no adapter overwrites `reply`. The channel here is a
replacement that only records what it is to send; the real channels are the add-ons `mail` and
`telegram`. Neutral examples (`chef@beispiel.test`, ID „4711“).
"""

import dataclasses
import inspect
from collections.abc import Sequence

import pytest

from tests import test_import_check
from vbkb.addons.questions import channel, latch

ITEMS = [{"identifier": "chef@beispiel.test", "name": "Chef"}]


class ReplaceChannel(channel.Channel):
    """Records every send instead of sending it."""

    def __init__(self, items):
        super().__init__(items)
        self.sent: list[tuple[str, str, channel.Message]] = []

    def fetch(self, mark: str) -> Sequence[channel.Message]:
        return ()

    def newest_mark(self) -> tuple[str, str]:
        return ("0", "")

    def _send(self, target: str, text: str, reference: channel.Message) -> None:
        self.sent.append((target, text, reference))


def _message(sender: str = "chef@beispiel.test", **facts: str) -> channel.Message:
    return channel.Message(
        mark="17",
        sender=sender,
        text="Stand bei 4711?",
        time="2026-12-12T10:15:00",
        facts=facts,
    )


def test_answer_sends_to_whitelist_id():
    """A reply to `chef@beispiel.test` goes there, with the text and in reference to the
    original message; the ID the reply was sent to is returned."""
    replace = ReplaceChannel(ITEMS)
    reference = _message()
    assert replace.answer("chef@beispiel.test", "Vorgang 4711 ist fertig.", reference) == (
        "chef@beispiel.test"
    )
    assert replace.sent == [("chef@beispiel.test", "Vorgang 4711 ist fertig.", reference)]


def test_answer_refuses_non_whitelist_id():
    """Nothing is ever sent to a foreign ID; an error results."""
    replace = ReplaceChannel(ITEMS)
    with pytest.raises(channel.TargetNotAllowed):
        replace.answer("fremd@anderswo.test", "Geheim.", _message("fremd@anderswo.test"))
    assert replace.sent == []


def test_answer_normalizes_the_id():
    """If „Chef@Beispiel.TEST“ is on the list and the reply is addressed to
    „  Chef@Beispiel.TEST  “, it goes to `chef@beispiel.test`."""
    replace = ReplaceChannel([{"identifier": "Chef@Beispiel.TEST", "name": "Chef"}])
    replace.answer("  Chef@Beispiel.TEST  ", "Ja.", _message())
    [(target, _, _)] = replace.sent
    assert target == "chef@beispiel.test"


def test_send_gets_the_checked_target_not_the_one_from_the_reference():
    """If the raw data of a message point to a foreign reply address or chat ID,
    the reply still goes to the checked ID of the authorized person."""
    replace = ReplaceChannel(ITEMS)
    reference = _message(answer_address="fremd@anderswo.test", chat="9999")
    replace.answer(reference.sender, "Ja.", reference)
    [(target, _, passed)] = replace.sent
    assert target == "chef@beispiel.test"
    assert passed.facts["answer_address"] == "fremd@anderswo.test"
    with pytest.raises(channel.TargetNotAllowed):
        replace.answer(reference.facts["answer_address"], "Ja.", reference)
    assert len(replace.sent) == 1


def test_empty_whitelist_refuses_every_answer():
    """With an empty list nothing is sent."""
    replace = ReplaceChannel([])
    for target in ("chef@beispiel.test", "4711", ""):
        with pytest.raises(channel.TargetNotAllowed):
            replace.answer(target, "Ja.", _message())
    assert replace.sent == []


def test_empty_target_is_refused():
    """An empty target is never sent to — not even if the list had an empty entry."""
    replace = ReplaceChannel([{"identifier": " ", "name": "empty"}, *ITEMS])
    for target in ("", "   "):
        with pytest.raises(channel.TargetNotAllowed):
            replace.answer(target, "Ja.", _message(""))
    assert replace.sent == []


def test_message_is_immutable():
    """A received message cannot be changed after the check — not even its raw data — so that
    check and send see the same message. The sender is in it normalized."""
    raw_data = {"answer_address": "chef@beispiel.test"}
    message = channel.Message(
        mark="17", sender=" Chef@Beispiel.TEST ", text="Stand?", facts=raw_data
    )
    assert message.sender == "chef@beispiel.test" == latch.identifier(" Chef@Beispiel.TEST ")
    with pytest.raises(dataclasses.FrozenInstanceError):
        message.sender = "fremd@anderswo.test"  # type: ignore[misc]
    with pytest.raises(TypeError):
        message.facts["answer_address"] = "fremd@anderswo.test"  # type: ignore[index]
    raw_data["answer_address"] = "fremd@anderswo.test"
    assert message.facts["answer_address"] == "chef@beispiel.test"


def test_list_is_fixed_at_creation():
    """The list applies as the channel received it at creation: Whoever changes the passed list
    afterwards opens no path to a foreign ID."""
    items = [dict(e) for e in ITEMS]
    replace = ReplaceChannel(items)
    items.append({"identifier": "fremd@anderswo.test", "name": "Fremd"})
    with pytest.raises(channel.TargetNotAllowed):
        replace.answer("fremd@anderswo.test", "Ja.", _message())


def test_interface_fetch_send_mark():
    """A channel must fetch, send and name its newest mark; without one of them it cannot be
    created. `answer` is fixed (`final`) and the only public way to send."""
    assert channel.Channel.__abstractmethods__ == frozenset({"fetch", "newest_mark", "_send"})

    class Half(channel.Channel):
        def fetch(self, mark):
            return ()

        def newest_mark(self):
            return ("0", "")

    with pytest.raises(TypeError):
        Half(ITEMS)  # type: ignore[abstract]
    assert getattr(channel.Channel.answer, "__final__", False) is True
    public = {
        name
        for name, _ in inspect.getmembers(channel.Channel, inspect.isfunction)
        if not name.startswith("_")
    }
    assert public == {"answer", "fetch", "newest_mark"}


def test_no_adapter_overrides_answer():
    """Every channel, also a future one, sends only through the checked gate: The import check
    knows `answer` as a method of `addons.questions.channel`, and no class in the code
    replaces it."""
    assert test_import_check.GATE_METHODS["answer"] == "addons.questions.channel"
    violations = test_import_check.check(test_import_check.CODE_FOLDER)
    assert [v for v in violations if v.type == "gate_method"] == []
