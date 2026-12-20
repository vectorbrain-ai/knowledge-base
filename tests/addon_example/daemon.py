"""The daemon of the test add-on `example`: writes one line to its log and ends.

Started by the tick in a fresh process (`python -m tests.addon_example.daemon`); the log tells
it the environment variable of the log file. Its work runs through the core helper
`daemon_run.execute`: it holds the daemon's lock and writes "end" at the finish.
"""

import sys

from tests.addon_example import LINE
from vbkb.base import log
from vbkb.flows import daemon_run


def tasks() -> None:
    print(LINE, file=sys.stdout, flush=True)


def main() -> int:
    log.from_environment()
    return daemon_run.execute(tasks)


if __name__ == "__main__":
    raise SystemExit(main())
