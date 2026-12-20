---
name: vbkb-docs
description: 'Answers questions about the vbkb knowledge base itself from its own documentation in the memory: "how does this work?", "why is document X missing from the case?", "what does this entry mean?", "is the scan machine running?", "how do I file from my phone?". Not for general questions about Windows, Office, printers or the network.'
---

# vbkb-docs

The scan machine puts the documentation of the installed version into the memory, folder
`Knowledge-Base-Docs/`; every setup and update renews it. It fits the version that is running.
Answer from there, not from what you think you know about vbkb.

<!-- read-config:start -->
> **Settings of this computer.** The vbkb block in the rules of your AI agent (opencode:
> `AGENTS.md`, Claude Code: `CLAUDE.md`; with two blocks the one headed `# vbkb — workstation`),
> section "My configuration", names the config folder.
> In it, `setup.json` holds `memory` (the memory on this computer,
> `<memory>` below), `inbox` (empty = `<memory>/_Requests`) and `sources`: per data source `type`,
> `name`, `purpose` and its `path` on this computer. Never take a path from
> an earlier conversation or a guess. If the file or a value you need is missing, say so in one
> sentence, offer to run the setup (skill `vbkb-setup`), and go on only as far as it works without.
<!-- read-config:end -->

Questions on what a setting of the scan machine means or how to set it: skill `vbkb-setup`, at
the scan machine (it reads the config reference in the code).

## Where to read

| Question | Read |
|---|---|
| How do I …? (as a user at the workstation) | `user-guide.<language>.md` in the user's language (`en`, `de`, `es`); for another language the English one, answering in the user's language; the mail and Telegram guides next to it for questions from the road |
| Which file in the memory is what, what may I write? | `memory-interface.md` |
| Why does the system do this, why is X missing, what does a setting do? | `ai/overview.md` first: its table says which page answers what; then only that page |
| Set up, run, configure the scan machine | `tinkerers-guide.md`, `setup-*.md` |

Search with Grep and read only the matching section. The pages are long; never load all of them.

## Is it running? Are there faults?

Read `_pulse.json` in the inbox (the description of its keys is in
`memory-interface.md`, section "Pulse"):

- older than `alarm_min` minutes, or missing: the scan machine is down;
- `faults`: open faults with text and time; `failed`: cases it gave up on, with the reason;
- `ai_condition`: whether the AI of the scan machine works.

Say it in plain words, with date and time. Only the administrator at the scan machine can fix it;
send the user to them.

## What it is not

The docs describe the program. What a folder of the company is for, the company knows, not the
docs: for that, the company's own notes or skills.
