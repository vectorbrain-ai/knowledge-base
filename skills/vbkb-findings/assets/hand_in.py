"""Hands in the findings in <temp>/vbkb_findings.json through the inbox and prints their ids.

Everything that changes stands in that file: Claude Code keeps a yes only for exactly the same
command. On Windows: hand_in.ps1.
"""

import datetime
import json
import re
import secrets
import socket
import sys
from pathlib import Path

setup = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
inbox = Path(setup.get("inbox") or Path(setup["memory"], "_Requests"))
if not inbox.is_dir():
    sys.exit("inbox not reachable")
list_ = Path(setup["temp"], "vbkb_findings.json")

# Not strict: a line break inside a text, copied from a table, is no reason to refuse the list.
data = json.loads(list_.read_text(encoding="utf-8-sig"), strict=False)
if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
    sys.exit("not a list")
if not re.fullmatch(r"\w+", str(data.get("dossier_id"))):
    sys.exit("dossier_id wrong")
for item in data["findings"]:
    if item.get("id") == "NEW":
        while not re.search("[a-f]", item["id"]):
            item["id"] = secrets.token_hex(3)
    places = item.get("places")
    good = re.fullmatch("(?=.*[a-f])[0-9a-f]{6}", str(item.get("id"))) and item.get("subject")
    good = good and isinstance(places, list)
    good = good and len(places) == {"contradiction": 2, "unclear": 1}.get(item.get("kind"))
    if not good or not all(p.get("rel_path") and str(p.get("value")).strip() for p in places):
        sys.exit(f"id, subject, kind or places wrong: {item.get('subject')}")
    if not all(isinstance(p.get("value"), str) for p in places):
        sys.exit(f"a value is no text: {item['subject']}")

content = {
    "dossier_id": data["dossier_id"],
    "computer": socket.gethostname(),
    "time": datetime.datetime.now().isoformat(timespec="seconds"),
    "findings": data["findings"],
}
folder = inbox / "findings"
folder.mkdir(exist_ok=True)
name = f"{data['dossier_id']}_{secrets.token_hex(3)}.json"
provisional = folder / f".{name}.tmp"
provisional.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
provisional.rename(folder / name)
list_.unlink()
for item in data["findings"]:
    print(item["id"], item["subject"])
