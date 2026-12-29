"""Names the files of a case folder that came or changed after the scan machine last read it.

Call: new_files.py <_Document_Index.md of the case> <original folder>. Reads only names and times.
On Windows: new_files.ps1.
"""

import os
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

LIMIT_S = 20
# Longer there and still not read: probably excluded by the company, so no reason for a request.
MISSING_S = 2 * 24 * 3600
SHOWN = 30
ROOT = {"(root folder)", "(stammordner)", "(carpeta raíz)"}
MORE = re.compile(r"^- (Series|Serie): | (and others|u\. a\.|y otros)$", re.MULTILINE)


def plain(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


index = Path(sys.argv[1]).read_text(encoding="utf-8-sig")
top = sys.argv[2]
if not os.path.isdir(top):
    sys.exit("original folder not reachable")
state = re.search(r"^(?:As of|Stand|Estado a): (\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d)", index, re.M)
if state is None:
    sys.exit("no time in the document index")
as_of = datetime.fromisoformat(state[1]).timestamp()

sections = {}
for block in re.split(r"^## ", index, flags=re.MULTILINE)[1:]:
    heading, _, lines = block.partition("\n")
    heading = plain(heading.strip())
    sections["" if heading in ROOT else heading] = (plain(lines), bool(MORE.search(lines)))

found = []
unreadable = 0
end = time.monotonic() + LIMIT_S
folders = [("", top)]
while folders and time.monotonic() < end:
    rel_path, folder = folders.pop()
    lines, incomplete = sections.get(plain(rel_path), ("", False))
    try:
        # A file moved here keeps its times, but the folder gets a new one.
        folder_new = os.stat(folder).st_mtime > as_of
        entries = list(os.scandir(folder))
    except OSError:
        unreadable += 1
        continue
    for entry in entries:
        path = f"{rel_path}/{entry.name}" if rel_path else entry.name
        try:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                folders.append((path, entry.path))
                continue
            times = entry.stat()
        except OSError:
            unreadable += 1
            continue
        if entry.name.startswith(("~$", ".")) or entry.name.lower() in ("thumbs.db", "desktop.ini"):
            continue
        # On Linux the second is the time of the last change of the entry, so also of a move.
        came = max(times.st_mtime, times.st_ctime)
        name = re.escape(plain(entry.name))
        listed = re.search(rf"(^- |: |, ){name}(?=[ ,]|$)", lines, re.MULTILINE)
        if came > as_of if not listed else times.st_mtime > as_of:
            found.append((came, "changed" if listed else "new", path))
        elif folder_new and not listed and not incomplete:
            found.append((os.stat(folder).st_mtime, "new", path))

sys.stdout.reconfigure(encoding="utf-8")
print(f"last read: {state[1]}")
for came, kind, path in sorted(found, reverse=True)[:SHOWN]:
    if kind == "new" and time.time() - came > MISSING_S:
        kind = "missing"
    print(f"{kind} · {datetime.fromtimestamp(came):%Y-%m-%d %H:%M} · {path}")
if len(found) > SHOWN:
    print(f"and {len(found) - SHOWN} more")
if not found:
    print("nothing new")
if folders:
    print(f"stopped after {LIMIT_S} s, not every folder looked at")
if unreadable:
    print(f"not readable: {unreadable}")
