# What is this folder?

The settings your AI agent works with on this computer: where the memory and the data sources are, and
your own folders. The skill `vbkb-setup` made it.

**Back up this folder.** It holds the settings of vbkb on this computer. If the computer fails, put
the folder back and run the setup again ("set up vbkb"); it takes the values from here.

**With the mail assistant, back up two more files:** `senders.json` (which sender belongs to which
case) and `settings.json`, both in the folder `vbkb-mail` in your user profile. Not the whole folder:
`mails` in it holds private mails.

**Change nothing here by hand.** Tell your AI agent what you want ("my results should go to the desktop
from now on"); it says first what changes.

Inside:
- `setup.json`: the settings of this computer
- `backup/`: skills the Claude Code skill sync or the setup replaced or took away
- `pipeline/`: only on the scan machine, the config of vbkb itself (change it with `vbkb set`)
