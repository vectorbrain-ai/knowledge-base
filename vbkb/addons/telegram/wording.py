"""Texts of the add-on `telegram` — lines in the log of the channel; plus `CATALOG`, the
catalog of the display texts (messages of the check and the commands, what a secret is for,
explanations of the keys as `config.<key>`), per language in `texts/de.py` and `texts/en.py`,
keys prefixed with `telegram.` or `config.telegram.`. The add-on passes it at the extension
point (`WORDING`); `text` reads in the configured language.

They are in the add-on, not in `render.wording`: otherwise the core would name the add-on.
The fixed answer texts to the employees belong to `questions`.
"""

from vbkb.base import catalog

CATALOG = catalog.Catalog.of_package("vbkb.addons.telegram.texts")
text = CATALOG.text

# --- Lines in the log of the channel ----------------------------------------------------------

NEW_BEGIN = (
    "[telegram] READ POINTER: Telegram has restarted its numbers (read pointer {old}, now from "
    "{new}) — new messages detected by send time"
)
MARK_UNREADABLE = (
    "Read pointer of channel telegram unreadable: {mark!r} — expected 'number:send time'. Do "
    "not guess: find out where it comes from, then create it again (vbkb telegram-read-pointer "
    "--new)."
)
LANGUAGE_FETCH_ERROR = "[telegram] Voice message mark={mark} not evaluated: {reason}"
FILE_FETCH_ERROR = "[telegram] File mark={mark} not fetched: {reason}"
WITHOUT_INTERMEDIATE_FOLDER = "Channel telegram without intermediate folder: cannot place files"
DETECT_MISSING = "Speech recognition missing ({reason}) — set up with: uv sync --extra telegram"
MODEL_LOAD_NOT = "Model {model!r} of the speech recognition does not load ({reason})"
TONE_UNREADABLE = "Voice message not recognized ({reason})"

# --- Commands -----------------------------------------------------------------------------------

# What a command reports in the terminal is in the catalog (`telegram.cli.*`); here remains the
# reason of the change (log text, fixed English).
REASON_RELEASE = "vbkb release telegram {identifier} ({name})"
