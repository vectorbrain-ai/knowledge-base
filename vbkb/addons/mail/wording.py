"""Texts of the add-on `mail` — lines in the channel's log; plus `CATALOG`, the catalog of the
display texts (notices of the check, what a secret is for, short texts and messages of the commands
as `mail.cli.*`, explanations of the keys as `config.<key>`), per language in
`texts/de.py` and `texts/en.py`, keys with `mail.` or `config.mail.` in front. The add-on hands
it over at the extension point (`WORDING`); `text` reads in the configured language.

They are in the add-on, not in `render.wording`: otherwise the core would name the add-on. The fixed
answer texts to the staff belong to `questions`.
"""

from vbkb.base import catalog

CATALOG = catalog.Catalog.of_package("vbkb.addons.mail.texts")
text = CATALOG.text

# --- Outgoing mail account: what for (only in the reason of `NotSend`, an error text, English) --

PURPOSE_ACCOUNT = "outgoing mail account for questions by mail"

# --- Lines in the channel's log (fixed English) ------------------------------------------------

NEW_NUMBERED = (
    "[mail] READ POINTER: folder {folder} renumbered (validity {old} → {new}) — continuing by "
    "arrival time"
)
NEW_NUMBERED_WITHOUT_TIME = (
    "[mail] READ POINTER: folder {folder} renumbered (validity {old} → {new}), read pointer "
    "without arrival time — continuing by number; mails may be missing or come twice. Create the "
    "read pointer anew: vbkb mail-read-pointer --new"
)
UNREADABLE = "[mail] UNREADABLE uid={uid}: {reason}"
WITHOUT_CONTENT = "server reply without content"
MARK_UNREADABLE = (
    "Read pointer of the channel mail unreadable: {mark!r} — expected "
    '"UID:validity:arrival time". Do not guess: find out where it comes from, then create it '
    "anew (vbkb mail-read-pointer --new)."
)
