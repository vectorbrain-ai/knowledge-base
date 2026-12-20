"""The setup questions of the opencode connector, asked by `vbkb ai-agent` after the choice.

Flow:
1. The hint on free models (`ai_opencode.free_hint`, lines of at most 80 columns): models with
   `-free` and free providers send the data to a third-party server, only for test data.
2. One question: the model for all task types (`ai_opencode.model`, written `provider/model`),
   the set value as default. Enter (or the end of the input) keeps it — also an empty one; a
   wrong input (no `provider/model`, spaces) gets a hint and the same question again.
3. Only what changed is written through `config.write.set_values` (reason "vbkb ai-agent"), then
   one line on how to change it later, also per task type.

Which config is read like `vbkb set` does: the choice first, then the config with the keys of
the connector, the calculator and the switched-on add-ons. If it does not use this connector,
nothing is asked and nothing written.

Return value 0 done, 1 nothing written (config not readable, other connector, writing failed).
"""

import re
import textwrap
from pathlib import Path
from typing import Any

from vbkb import domain
from vbkb.addons.ai_opencode import defaults, wording
from vbkb.config import load, module_directory, write

REASON = "vbkb ai-agent"
PREFIX = f"{defaults.ADDON}.questions."
WIDTH = 80  # the lines of the hint, as wide as the core warning of `vbkb ai-quota`
_MODEL = re.compile(r"[^\s/]+/\S*[^\s/]\Z")


def questions(config_path: Path, console: domain.Console) -> int:
    """Asks the model and writes it if it changed — see the module docstring."""
    try:
        current, addons = _current(config_path)
    except domain.RunImpossible as error:
        console.say(wording.text(PREFIX + "nothing_written", reason=str(error)))
        return 1
    if current is None:
        console.say(
            wording.text(PREFIX + "nothing_written", reason=wording.text(PREFIX + "not_chosen"))
        )
        return 1
    for line in textwrap.wrap(
        wording.text(f"{defaults.ADDON}.free_hint"),
        WIDTH,
        break_on_hyphens=False,
        break_long_words=False,
    ):
        console.say(line)
    valid = current[defaults.MODEL] or ""
    model = _answer(valid, console)
    if model != valid:
        try:
            write.set_values(config_path, {defaults.MODEL: model}, REASON, addons=addons)
        except (KeyError, ValueError, domain.RunImpossible) as error:
            reason = error.args[0] if error.args else type(error).__name__
            console.say(wording.text(PREFIX + "nothing_written", reason=reason))
            return 1
        console.say(wording.text(PREFIX + "written", values=f"{defaults.MODEL} = {model}"))
    else:
        console.say(wording.text(PREFIX + "unchanged"))
    console.say(wording.text(PREFIX + "later", example=f"vbkb set {defaults.MODEL}"))
    return 0


def _current(config: Path) -> tuple[dict[str, Any] | None, tuple[domain.AddonSettings, ...]]:
    """The valid values and the keys to write with; no values if the config does not use this
    connector. Its keys come along even if no calculator fits (then the AI is switched off, the
    model can still be set)."""
    upfront = load.load(config).values
    if upfront["ai.connector"] != defaults.NAME:
        return None, ()
    directory = module_directory.directory(
        upfront[module_directory.ENABLED],
        upfront["ai.connector"],
        upfront["ai.quota"],
        Path(upfront["machine.work_dir"]),
    )
    addons = directory.settings
    if defaults.MODEL not in {entry.key for entry in addons}:
        addons = (*defaults.SETTINGS, *addons)
    return load.load(config, addons=addons).values, addons


def _answer(valid: str, console: domain.Console) -> str:
    """The answer; Enter (or the end of the input) keeps the valid value, a wrong input gets a
    hint and the same question again."""
    prompt = f"{wording.text(PREFIX + 'ask')} [{valid}]: "
    while True:
        try:
            text = console.ask(prompt).strip()
        except EOFError:
            return valid
        if not text:
            return valid
        if _MODEL.match(text):
            return text
        console.say(wording.text(PREFIX + "invalid"))
