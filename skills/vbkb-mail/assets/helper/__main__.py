"""Starts the helper: for Thunderbird, or with a command for the AI and the setup."""

import os
import sys
from pathlib import Path

from vbkb_mail import cli, protocol


def main() -> int:
    arguments = sys.argv[1:]
    home = Path(os.environ.get("VBKB_MAIL_HOME") or Path.home() / "vbkb-mail")
    # Thunderbird passes the path of the manifest and the ID of the add-on.
    if not arguments or arguments[0].lower().endswith(".json"):
        stdout = sys.stdout.buffer
        # Only replies may go there; a stray `print` would break the connection.
        sys.stdout = sys.stderr
        protocol.serve(sys.stdin.buffer, stdout, home)
        return 0
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    return cli.main(arguments, home)


if __name__ == "__main__":
    sys.exit(main())
