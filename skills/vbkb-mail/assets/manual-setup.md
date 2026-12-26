# Setting up the mail assistant by hand

For people who want to do every step themselves. `mail_setup.cmd` (Linux `mail_setup.sh`) does
exactly this; read it if you want to know more. No step needs admin rights.

The add-on alone is not enough. Thunderbird does not let an add-on write files, so there are three
parts: the **add-on**, a small **helper program** in Python that saves mails and reads answers, and
an **entry** that tells Thunderbird where the helper is.

You need Thunderbird 140 or newer, Python 3.14 (the standard library is enough) and the folder this
file lies in, with `helper` and `thunderbird`.

## Windows

1. Create the folder `%USERPROFILE%\vbkb-mail\program` and copy the folder `helper` into it.
2. **Python.** Use a Python 3.14 you have, or take the "Windows embeddable package (64-bit)" from
   <https://www.python.org/downloads/windows/> and unpack it to
   `%USERPROFILE%\vbkb-mail\program\python`. It is not installed, only unpacked.
3. In `program`, create `python.txt` with one line, the full path of `python.exe`. Save it as UTF-8
   without BOM, like the next two files.
4. In `program`, create `start.cmd`:

   ```bat
   @chcp 65001 <nul >nul
   @for /f "usebackq delims=" %%p in ("%~dp0python.txt") do @"%%p" -I -X utf8 "%~dp0helper" & exit /b
   ```

5. In `program`, create `de.vectorbrain.vbkb_mail.json`. The odd path is on purpose: it also works
   if your user name contains `&`.

   ```json
   {
     "name": "de.vectorbrain.vbkb_mail",
     "description": "Mail assistant",
     "path": "with space\\..\\start.cmd",
     "type": "stdio",
     "allowed_extensions": ["vbkb-mail@vectorbrain.de"]
   }
   ```

6. **Entry for Thunderbird**, in the command prompt (`cmd`, not PowerShell):

   ```text
   reg add "HKCU\Software\Mozilla\NativeMessagingHosts\de.vectorbrain.vbkb_mail" /ve /t REG_SZ /d "%USERPROFILE%\vbkb-mail\program\de.vectorbrain.vbkb_mail.json" /f
   ```

7. **Add-on.** Open the folder `thunderbird`, select everything in it, pack it as a ZIP file in the
   Explorer and rename that to `vbkb-mail.xpi`. `manifest.json` must be at the top of the ZIP file,
   not in a subfolder. Do not use `Compress-Archive` of Windows PowerShell; Thunderbird cannot read
   its paths.
8. Go on with "In Thunderbird".

## Linux

1. `mkdir -p ~/vbkb-mail/program`, then copy the folder `helper` into it.
2. In `program`, create `python.txt` with one line, the full path of Python 3.14.
3. In `program`, create `start.sh` and make it executable (`chmod +x`):

   ```sh
   #!/bin/sh
   here=$(dirname -- "$0")
   exec "$(cat "$here/python.txt")" -I -X utf8 "$here/helper"
   ```

4. Create `~/.mozilla/native-messaging-hosts/de.vectorbrain.vbkb_mail.json` with the content from
   step 5 for Windows, but with the full path of `start.sh` as `path`. Put a copy into `program`.
5. In the folder `thunderbird`: `zip -r ~/vbkb-mail/vbkb-mail.xpi .`
6. Go on with "In Thunderbird".

## In Thunderbird

1. "Add-ons and Themes", gear wheel, "Install Add-on From File…", choose `vbkb-mail.xpi`.
2. The settings page of the add-on opens and proposes two folders; the setup file and the AI
   program are filled in where they are found. Check everything and save. If it says
   that the setup should be started again, Thunderbird does not find the helper: check the entry,
   `python.txt` and the starter.

Your AI agent also needs the skill `vbkb-mail`: copy its folder into the skills folder of your AI
agent (Claude Code `~/.claude/skills/`, opencode `skills` in its config folder).

## Renewing and removing

Renewing: close Thunderbird, replace `helper` and install the newly packed add-on. Removing: remove
the add-on in Thunderbird, then delete the entry and the folder `program`. Your mails, answers and
settings lie next to it in `vbkb-mail`. `mail_setup` works on a setup made by hand, too.
