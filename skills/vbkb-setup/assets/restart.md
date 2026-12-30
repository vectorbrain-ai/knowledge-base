## opencode: take up the new settings

opencode has not taken up the new settings yet. Run `opencode reload` once in a terminal, or quit
opencode and start it again (that also works if the terminal does not know the command
`opencode`). Then send a new message (a new session is not needed): "continue with the setup"
(German: "Mach mit der Einrichtung weiter", Spanish: "Continúa con la configuración").

Only if you changed environment variables such as `OPENCODE_CONFIG`, run
`opencode service restart`.

If I do not know where we were: the settings are in `{{CONFIG_FOLDER}}`.

### For the AI agent (do not read out)

- Only when the check found `vbkb-navigation` or "My configuration" missing (SKILL.md, section
  "Check"). Normally opencode takes up the settings by itself and the setup goes on without this.
- Say all of it in the language of the person, also the sentence to type, and only that one.
- `{{CONFIG_FOLDER}}` is the config folder, written out.
- Everything is saved before, including `setup_state`. The session may go on; the next message
  starts the check.

## Claude Code: close it completely

The new settings take effect only after Claude was closed completely.

- **Desktop app:** close all Claude windows, then quit Claude from its icon next to the clock
  (Windows: right-click, "Quit"; if you do not see it, click the small arrow ^ first). Check in the
  Task Manager (Ctrl + Shift + Esc) that no "Claude" is left; end it there if one is.
- **Terminal:** leave `claude` (`/exit`) and start it again.

Then start a new conversation and type: "continue with the setup" (German: "Mach mit der Einrichtung
weiter", Spanish: "Continúa con la configuración").

If I do not know where we were: the settings are in `{{CONFIG_FOLDER}}`.

### For Claude Code (do not read out)

- Say all of it in the language of the person, also the sentence to type, and only that one: the new
  conversation answers in the language of its first message.
- `{{CONFIG_FOLDER}}` is the config folder, written out.
- Everything is saved before, including `setup_state` and `progress`. Closing ends this session too: this is the
  last message.
- If after the start `~/.claude/CLAUDE.md` has no "My configuration", Claude was not fully closed:
  give these steps once more.
