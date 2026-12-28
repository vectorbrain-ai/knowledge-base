"""The names of the mobile upload: add-on, config keys, add-on type, state folder.

Here they stand once; the extension point reads them through `__init__`, the modules of the
add-on here.
"""

from vbkb import domain

ADDON = "mobile_upload"

FILE_TYPE = f"{ADDON}.file_type"
MAX_MB = f"{ADDON}.max_mb"
PER_DAY = f"{ADDON}.per_day"
LOCKED = f"{ADDON}.locked"
BLOCKED_FOLDERS = f"{ADDON}.blocked_folders"

# Default of the open add-on: PDF, Office, images, plans, ZIP (never unpacked), mails (a mail
# forwarded as attachment; like ZIP it is never split up).
DEFAULT_FILE_TYPE = (
    "pdf",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "ppt",
    "pptx",
    "jpg",
    "jpeg",
    "png",
    "gif",
    "tif",
    "tiff",
    "bmp",
    "webp",
    "heic",
    "dwg",
    "dxf",
    "zip",
    "eml",
    "msg",
)

IDENTIFIER = "identifier"
CHANNEL = "channel"
SOURCE = "source"
TARGET = "target"
CHECKSUM = "checksum"

# One attempt per storage: who, over which channel, which file (name as sent), where to (full
# path) and its checksum — the take-back calculates from it.
STORAGE = domain.AddonType(
    name=f"{ADDON}_storage",
    addon=ADDON,
    fields=(IDENTIFIER, CHANNEL, SOURCE, TARGET, CHECKSUM),
)

# State folder `<log folder>\mobile_upload\`, in it the quarantine per take-back.
QUARANTINE = "quarantine"
QUARANTINE_TIME = "%Y-%m-%d_%H%M%S"
