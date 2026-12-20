"""The daemon of the mail channel: one pass of the watcher as its own process, started by the
tick of the core (`python -m vbkb.addons.mail.daemon`).

It runs through `watcher.run` and thereby through the core helper `daemon_run.execute`, which
holds its lock and at the end writes "end" into its log `_channel_mail.log`; log,
lock and the location of the config are named to it by the tick through the environment. Per
pass it reads config and secrets anew.
"""

from vbkb.addons.mail import channel
from vbkb.addons.questions import watcher
from vbkb.base import log
from vbkb.flows import daemon_run


def main() -> int:
    log.from_environment()
    log.setup()
    return watcher.run(channel.CHANNEL, channel.access, daemon_run.config())


if __name__ == "__main__":
    raise SystemExit(main())
