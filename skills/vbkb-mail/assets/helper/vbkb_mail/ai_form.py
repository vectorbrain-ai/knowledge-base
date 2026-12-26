"""Checks the answer of the AI against the schema it was given, the same way for every AI."""

import json
import re

from .formats import MailError

_TYPES = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}
_BLOCK = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.DOTALL | re.IGNORECASE)
_COLOR = re.compile(r"\x1b\[[0-9;]*m")


def with_schema(prompt: str, schema: dict) -> str:
    """The prompt for a program that cannot take the schema as an argument."""
    return (
        f"{prompt}\n\nAnswer with one JSON object only, no other text, in this JSON schema:\n"
        f"{json.dumps(schema)}"
    )


def is_batch(program: str) -> bool:
    """Whether Windows runs `program` through `cmd.exe`, which breaks quotes in arguments."""
    return program.lower().endswith((".cmd", ".bat"))


def short(text: str) -> str:
    """The message of a program, as the reason in an error."""
    return _COLOR.sub("", text).strip()[:300]


def checked(answer: str | dict, schema: dict) -> dict:
    """The answer as an object that fits `schema`; the text may hold it in a code block."""
    value = _parsed(answer) if isinstance(answer, str) else answer
    try:
        return _fitting(value, schema, "answer")
    except ValueError as error:
        raise MailError("ai_failed", reason=short(str(error))) from None


def _parsed(text: str) -> object:
    block = _BLOCK.search(text)
    for candidate in (text, block[1] if block else ""):
        try:
            return json.loads(candidate)
        except (ValueError, RecursionError):
            pass
    raise MailError("ai_failed", reason=short(text) or "empty answer")


def _fitting(value: object, schema: dict, place: str) -> object:
    """`value` without optional fields that are `null`; `ValueError` if it does not fit."""
    # Exactly this type: `True` is an `int` in Python.
    if type(value) is not _TYPES[schema["type"]]:
        raise ValueError(f"{place}: not of type {schema['type']}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{place}: not one of {', '.join(map(str, schema['enum']))}")
    if isinstance(value, list):
        if len(value) > schema.get("maxItems", len(value)):
            raise ValueError(f"{place}: more than {schema['maxItems']} entries")
        if "items" in schema:
            return [_fitting(v, schema["items"], f"{place}[{n}]") for n, v in enumerate(value)]
    if isinstance(value, dict):
        required = schema.get("required", [])
        for name in required:
            if name not in value:
                raise ValueError(f"{place}.{name}: missing")
        fields = schema.get("properties", {})
        return {
            name: _fitting(v, fields[name], f"{place}.{name}") if name in fields else v
            for name, v in value.items()
            if v is not None or name in required
        }
    return value
