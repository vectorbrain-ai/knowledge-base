# vbkb — scan machine

## My configuration
The settings of this computer are in the config folder:
{{CONFIG_FOLDER}}
`setup.json` there names the code folder (`code_dir`), the memory and the data sources;
`pipeline/config.json` is the config of vbkb itself. Read them before you need one of these
places.

## Changing the config
Only with `vbkb set <key> <value> --reason "…"`, never by editing the file: the command checks
the value, keeps a backup and logs why. Lists and objects as JSON in a file, passed with
`--value-file <file>` instead of the value. Afterwards `vbkb check`. Every key with its default and
an explanation is in `<code_dir>/vbkb/config/config_reference.json` (Linux:
`config_reference_linux.json` next to it); read the entry before you explain or change a value. Setup and questions about a setting: skill `vbkb-setup`.

<!-- vbkb:end -->
