import pytest

from tests import mail_helper_path  # noqa: F401

# isort: split
from vbkb_mail import ai_form
from vbkb_mail.formats import MailError

SCHEMA = {
    "type": "object",
    "properties": {
        "sure": {"type": "boolean"},
        "count": {"type": "integer"},
        "file": {"type": "string", "enum": ["none", "mail"]},
        "names": {"type": "array", "items": {"type": "string"}, "maxItems": 2},
        "reply": {
            "type": "object",
            "properties": {"text": {"type": "string"}, "all": {"type": "boolean"}},
            "required": ["text"],
        },
    },
    "required": ["sure"],
}


def _reason(answer):
    with pytest.raises(MailError) as caught:
        ai_form.checked(answer, SCHEMA)
    assert caught.value.code == "ai_failed"
    return caught.value.values["reason"]


def test_fitting_answer_comes_back_unchanged():
    answer = {
        "sure": True,
        "count": 3,
        "file": "mail",
        "names": ["a", "b"],
        "reply": {"text": "Hi", "all": False},
    }
    assert ai_form.checked(answer, SCHEMA) == answer


@pytest.mark.parametrize(
    "text",
    [
        ' {"sure": true}\n',
        '```json\n{"sure": true}\n```',
        'Here it is:\n```\n{"sure": true}\n```\nDone.',
    ],
)
def test_json_as_text_or_in_a_code_block(text):
    assert ai_form.checked(text, SCHEMA) == {"sure": True}


def test_code_block_inside_a_value():
    text = '{"sure": true, "reply": {"text": "```\\n{}\\n```"}}'
    assert ai_form.checked(text, SCHEMA)["reply"] == {"text": "```\n{}\n```"}


def test_null_counts_as_missing_only_where_nothing_is_required():
    answer = {"sure": True, "count": None, "reply": {"text": "Hi", "all": None}}
    assert ai_form.checked(answer, SCHEMA) == {"sure": True, "reply": {"text": "Hi"}}
    assert "answer.sure" in _reason({"sure": None})


@pytest.mark.parametrize(
    ("answer", "place"),
    [
        ({}, "answer.sure"),
        ({"sure": "yes"}, "answer.sure"),
        ({"sure": 1}, "answer.sure"),
        ({"sure": True, "count": True}, "answer.count"),
        ({"sure": True, "count": "3"}, "answer.count"),
        ({"sure": True, "file": "both"}, "answer.file"),
        ({"sure": True, "names": "a"}, "answer.names"),
        ({"sure": True, "names": ["a", 1]}, "answer.names[1]"),
        ({"sure": True, "names": ["a", "b", "c"]}, "answer.names"),
        ({"sure": True, "reply": {}}, "answer.reply.text"),
        ("[1]", "answer"),
    ],
)
def test_wrong_answer_names_the_place(answer, place):
    assert _reason(answer).startswith(place + ":")


@pytest.mark.parametrize("text", ["Sorry, no.", '{"sure": tr', "[" * 100_000])
def test_no_json(text):
    assert _reason(text) == text[:300]


def test_empty_answer():
    assert _reason(" ") == "empty answer"


def test_short():
    assert ai_form.short("\x1b[91mError\x1b[0m " + "x" * 400) == "Error " + "x" * 294
