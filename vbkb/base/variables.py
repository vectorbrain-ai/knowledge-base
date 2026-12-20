"""Environment variables in texts of the config: `%NAME%`, the same on every system.

`%NAME%` is replaced by the value of the environment variable; under Windows the case of the
name does not matter (as the environment there), otherwise it must match exactly. An unknown
variable stays literal, so a check can name the location. `$NAME` and `${NAME}` are never
resolved, `%%` stays as it is.
"""

import os
import re

_VARIABLE = re.compile(r"%([^%]+)%")


def expand(text: str) -> str:
    """`text` with every known `%NAME%` replaced by its value; everything else unchanged."""

    def _value(found: re.Match[str]) -> str:
        value = os.environ.get(found.group(1))
        return found.group(0) if value is None else value

    return _VARIABLE.sub(_value, text)
