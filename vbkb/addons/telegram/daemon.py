"""The service of the Telegram channel: one cycle of the watcher as its own process, started by
the tick of the core (`python -m vbkb.addons.telegram.daemon`).

It runs via `questions.watcher.run` and thus via the core helper `daemon_run.execute`, which
holds its lock and at the end writes "End" into its log `_channel_telegram.log`; log, lock and
the location of the config are given to it by the tick through the environment. Each cycle it
reads config and secrets anew.
"""

from vbkb.addons.questions import watcher
from vbkb.addons.telegram import channel
from vbkb.base import log
from vbkb.flows import daemon_run


def main() -> int:
    log.from_environment()
    log.setup()
    return watcher.run(channel.CHANNEL, channel.access, daemon_run.config())


if __name__ == "__main__":
    raise SystemExit(main())
