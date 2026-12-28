"""Texts of the mobile upload: job for the AI, replies to the sender, lines in the daemon log and
of the commands. The explanations of the keys are in the catalog as `config.<key>`.

The replies to the sender (stored, not stored, reasons) are in `texts/de.py` and `texts/en.py`
per language (keys `mobile_upload.…`); `CATALOG` is their catalog, `text` reads in the
configured language."""

from vbkb.base import catalog

CATALOG = catalog.Catalog.of_package("vbkb.addons.mobile_upload.texts")
text = CATALOG.text

# --- Job for the AI ---------------------------------------------------------------------------

JOB = (
    "An employee of the company {company} sent files while on the road, to be stored on the "
    "data server.\n\n"
    "Their message: {text}\n"
    "Files: {files}\n\n"
    "Find the matching folder that already exists. All folders are listed in {directory} in "
    "the memory {memory} (one line each: type, tab, path relative to the drive of that type); "
    "the dossiers in the memory help to match numbers and names. "
    "Do not create or change anything."
)
# The form of the answer, appended to the job (`answer_lines.block_section`).
FOLDER_HINT = (
    "path of the folder relative to the drive, separated by /, without drive letter and without "
    "machine"
)
ANSWER_RULES = (
    "Name exactly one folder. If no folder fits with certainty, leave `folder:` empty; do not "
    "guess. If the folder directory lists the same path for several drives, name the path all the "
    "same: which drive is meant is settled without you."
)
WITHOUT_TEXT = "(no text)"

# --- Daemon log -------------------------------------------------------------------------------

LOG_STORE = (
    "[{channel}] STORED identifier={identifier} source={source} target={target} checksum={checksum}"
)
LOG_NOT_STORE = "[{channel}] NOT STORED identifier={identifier} source={source}: {reason}"
LOG_LOCKED = "[{channel}] LOCKED identifier={identifier}: {count} attachment(s) not accepted"
LOG_TARGET_REFUSE = "[{channel}] TARGET REFUSED identifier={identifier} target={target}: {reason}"
# Reasons for these (only in the log; for the sender the catalog names the reason).
LOG_REASON_NONE_TARGET = "no target named"
LOG_REASON_BLOCKED = "blocked"

# --- Command `vbkb storage-take-back` ----------------------------------------------------------
# What the command reports in the terminal is in the catalog (`mobile_upload.cli.*`); only an
# error when reading the arguments and the reason for the change remain here (fixed English).

SINCE_INVALID = "not a date: {text} (YYYY-MM-DD or YYYY-MM-DDThh:mm)"
REASON_LOCK = "take-back of the mobile upload: identifier {identifier} locked"
