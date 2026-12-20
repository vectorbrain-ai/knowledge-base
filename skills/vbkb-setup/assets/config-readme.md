# What is this folder?

The settings your AI agent works with on this computer: where the memory and the data sources are, and
your own folders. The skill `vbkb-setup` made it.

**Back up this folder.** It holds everything that makes this computer different from a fresh one.
If the computer fails, put the folder back and run the setup again ("set up vbkb"); it takes the
values from here.

**Change nothing here by hand.** Tell your AI agent what you want ("my results should go to the desktop
from now on"); it says first what changes.

Inside:
- `setup.json`: the settings of this computer
- `backup/`: skills the Claude Code skill sync or the setup replaced or took away
- `pipeline/`: only on the scan machine, the config of vbkb itself (change it with `vbkb set`)
