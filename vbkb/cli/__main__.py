"""Start part for `python -m vbkb.cli`: passes the arguments on to the entry point."""

import sys

from vbkb import cli

if __name__ == "__main__":
    raise SystemExit(cli.main(sys.argv[1:]))
