"""Example companies: list them, fetch one and unpack it ready to use.

    python example_company.py list <language> --code <code folder>
    python example_company.py get <file> <target folder> --code <code folder>

The packages are attached to the release of the installed version, next to `vbkb-examples.json`, the
directory that describes them. `--from <folder>` takes them from a folder instead of the net.

Never unpack a package by hand: its files hold marks where the paths of this computer belong, and
the program compares the times of files and folders with what it remembers. A ZIP keeps neither the
times of folders nor fractions of a second; without them every case would be read again.

Standard library only, Windows and Linux.
"""

import argparse
import datetime
import hashlib
import http.client
import io
import json
import math
import os
import re
import shutil
import sys
import time
import tomllib
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

RELEASES = "https://github.com/vectorbrain-ai/knowledge-base/releases/download"
DIRECTORY = "vbkb-examples.json"
TIMES = "times.json"
DOCUMENTS = "files/"  # the invented documents: taken over byte by byte
TEXT = (".json", ".jsonl", ".md", ".html", ".txt", ".js", ".css")
# A path as this system writes it, alone or in JSON; the rest of it up to a character no path has.
OWN = re.compile(r"(')?@@VBKB_(NATIVE|JSON)@@([^\"'<>|*?`\r\n]*)")
# The line of a document index in every language, as `new_files` of the navigation skill reads it.
STATE = re.compile(r"^((?:As of|Stand|Estado a): )(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)$", re.MULTILINE)


class Refused(Exception):
    """Nothing was set up; the text says why in one sentence."""


def release(code: Path) -> str:
    """Where the attachments of the installed version are."""
    with (code / "pyproject.toml").open("rb") as f:
        return f"{RELEASES}/v{tomllib.load(f)['project']['version']}"


def load(place: str, name: str) -> bytes:
    try:
        if "://" not in place:
            return (Path(place) / name).read_bytes()
        with urllib.request.urlopen(f"{place}/{urllib.parse.quote(name)}", timeout=60) as answer:
            return answer.read()
    except (OSError, http.client.HTTPException) as error:
        raise Refused(f"{name} cannot be loaded from {place} ({error}).") from error


def of_language(companies: list[dict], language: str) -> list[dict]:
    """The companies in this language, British and American English as one; none: the English."""

    def among(wanted: str) -> list[dict]:
        return [c for c in companies if c["language"].split("_")[0] == wanted]

    return among(language.split("_")[0]) or among("en")


def insert(text: str, target: str, *, windows: bool) -> str:
    """The text with `target` in place of every mark."""

    def own(mark: re.Match[str]) -> str:
        quote, kind, rest = mark.groups(default="")
        path = json.dumps(target, ensure_ascii=False)[1:-1] if kind == "JSON" else target
        if quote:  # the header of a page (YAML): a single quote inside is doubled
            path = path.replace("'", "''")
        if not windows:
            rest = rest.replace("\\\\", "/").replace("\\", "/")
        return f"{quote}{path}{rest}"

    slashes = target.replace("\\", "/") if windows else target
    url = urllib.parse.quote(slashes, safe="/:")
    text = OWN.sub(own, text)
    text = text.replace("file:///@@VBKB_URL@@", ("file:///" if windows else "file://") + url)
    text = text.replace("@@VBKB_BELOW@@", re.sub(r"^([A-Za-z]:)?/", "", url))
    return text.replace("@@VBKB_SLASH@@", slashes)


def read_now(index: Path) -> None:
    """Sets the time of the last reading in a document index to now, rounded up to the second.

    `new_files` of the navigation skill also looks at when a file was created here, and that is
    after the time in the package. The file keeps its own time, so no case is read again.
    """
    now = datetime.datetime.fromtimestamp(math.ceil(time.time())).isoformat()
    before = index.stat()
    text = STATE.sub(lambda m: m[1] + max(m[2], now), index.read_bytes().decode("utf-8"), count=1)
    index.write_bytes(text.encode("utf-8"))  # in place: the time of the folder stays
    os.utime(index, ns=(before.st_atime_ns, before.st_mtime_ns))


def unpack(package: bytes, target: Path, code: Path) -> None:
    """Beside the target first, so that a break never leaves half a company under its name."""
    part = target.with_name(target.name + ".part")
    if target.exists():
        raise Refused(f"{target} already exists; nothing was changed.")
    if part.exists():
        raise Refused(f"{part} is left over from a broken attempt. Delete it, then try again.")
    try:
        with zipfile.ZipFile(io.BytesIO(package)) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            for name in names:
                if not (part / name).resolve().is_relative_to(part.resolve()):
                    raise Refused(f"The package names a path outside its folder: {name}")
            part.mkdir(parents=True)
            for name in names:
                raw = z.read(name)
                if not name.startswith(DOCUMENTS) and name.lower().endswith(TEXT):
                    text = insert(raw.decode("utf-8"), str(target), windows=os.name == "nt")
                    text = text.replace("@@VBKB_CODE@@", str(code))
                    raw = text.encode("utf-8")
                file = part / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(raw)
        times = json.loads((part / TIMES).read_text("utf-8"))
        (part / TIMES).unlink()
        shutil.copytree(
            code / "skills" / "vbkb-navigation",
            part / ".claude" / "skills" / "vbkb-navigation",
        )
        # Folders last and from the inside out: every new file changes the time of its folder.
        for name in sorted(times, key=lambda n: (n.endswith("/"), -n.count("/"))):
            # Local time without a zone, as the program remembers it.
            changed = datetime.datetime.fromisoformat(times[name]).timestamp()
            if (part / name).exists():  # an empty folder is not in the package
                os.utime(part / name, (changed, changed))
        # Only now: on Linux setting the time of a file counts as a change of its entry.
        for name in names:
            if name.startswith("memory/") and name.endswith("/_Document_Index.md"):
                read_now(part / name)
        part.rename(target)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)  # only what this call has made
        raise


def get(file: str, target: Path, code: Path, place: str) -> None:
    companies = json.loads(load(place, DIRECTORY))["companies"]
    company = next((c for c in companies if c["file"] == file), None)
    if company is None:
        raise Refused(f"{file} is not in the directory of this version.")
    package = load(place, file)
    if hashlib.sha256(package).hexdigest() != company["sha256"]:
        raise Refused(f"The checksum of {file} is wrong; the download is damaged. Try again.")
    unpack(package, target, code)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Example companies of vbkb.")
    command = parser.add_subparsers(dest="command", required=True)
    of = command.add_parser("list")
    of.add_argument("language")
    fetch = command.add_parser("get")
    fetch.add_argument("file")
    fetch.add_argument("target", type=Path)
    for one in (of, fetch):
        one.add_argument("--code", type=Path, required=True)
        one.add_argument("--from", dest="place")
    args = parser.parse_args(argv)
    try:
        place = args.place or release(args.code)
        if args.command == "list":
            companies = json.loads(load(place, DIRECTORY))["companies"]
            print(json.dumps(of_language(companies, args.language), ensure_ascii=False, indent=1))
        else:
            target = Path(os.path.abspath(args.target))
            get(args.file, target, args.code.resolve(), place)
            print(f"ready: {target}")
    except (Refused, OSError, ValueError, zipfile.BadZipFile) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
