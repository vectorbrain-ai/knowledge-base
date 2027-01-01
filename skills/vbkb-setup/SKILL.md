---
name: vbkb-setup
description: 'Sets up your AI agent for vbkb on the scan machine or on a workstation, and checks it afterwards. Scan machine: goes through the whole config with the administrator (data sources, memory, locks, features, AI), then puts the workstation skills and the setup template into the memory. Workstation: asks the paths on this computer, writes the folder rules and connects the skills from the memory. Use it for "set up vbkb", "set up this workstation", "continue with the setup", "publish the skills", "update vbkb", "set up the mail assistant" ("richte den Mailassistenten ein", "configura el asistente de correo"; optional, for Thunderbird), "set up a protected area" ("richte einen geschützten Bereich ein"), the permissions report, "switch to energy saving mode" or back, a moved memory or drive letter, and every question on what a setting of vbkb means. Also for "show me an example company" ("zeig mir eine Beispielfirma", "enséñame una empresa de ejemplo"), "switch to the example …" and "start with my own data".'
---

# vbkb-setup

One skill for both kinds of computer and for both AI agents: **opencode** (the default) and
**Claude Code with a Claude subscription**. You run inside the AI agent you set up, so you can see
your own skill list and your own rules. The skill knows every setting of vbkb from the
documentation and asks only what it cannot read. Speak plainly; the person in front of you may
never have seen a JSON file. One question per message.

**Scan machine: do not look around.** The company's files may lie right beside the code folder.
Before the answer to "Names" (step 4 of the scan part) list and search nothing outside the code
folder and the config folder, not even the folder above them; look for a place only by its full
path (`Test-Path -LiteralPath '<path>'`), for drive letters with `Get-PSDrive`. In the scan part and in all work on
vbkb itself never open a file of the company, not even after a yes. What vbkb writes (the
reports of the structure and the permissions check, the pages of the test case or folder) you read where a step says so.

**Started by path.** The first time, nothing is installed: the person says "run the skill in the
folder `<folder>`" (scan machine: `<code_dir>/skills/vbkb-setup`; workstation:
`<memory>/Skills/vbkb-setup`). Read `SKILL.md` there and take every `assets/…` path in this skill
relative to that folder. Nobody copies this skill by hand. On the scan machine it installs itself
into the skill folder of your AI agent when it publishes (section "Publish", step 0); on a
workstation the connection to the memory brings it (sections "opencode" and "Claude Code").

## Where the settings of this computer are

All answers of this setup go into **one file**, `setup.json` directly in the **config folder**.
Template with an explanation per field: `assets/setup.template.json` (read it, do not retype it).

| | Config folder | Found how |
|---|---|---|
| Scan machine | `_Config` next to the code folder (the folder with `vbkb.cmd`/`vbkb.sh`); the config of vbkb itself is `_Config/pipeline/config.json` | the code folder |
| Workstation | `_vbkb-Config` in the user's documents (`[Environment]::GetFolderPath('MyDocuments')`; Linux `~/Documents`, else `~`); if the documents are a `\\server\share` path (redirected to the server): `_vbkb-Config` in their drive letter, connected as in section "Network shares" | |

The vbkb block in the rules of your AI agent (opencode: `AGENTS.md` in opencode's config folder;
Claude Code: `~/.claude/CLAUDE.md`), section "My configuration", names the config folder once the
setup has written it. Every folder has its own field in `setup.json`; never derive a place from
where another one lies.

Every backup this setup makes goes to `<config folder>/backup/`; create that folder first if it is
missing (`New-Item -ItemType Directory -Force`, Linux `mkdir -p`).

## Network shares: always a drive letter

Every place the AI agent uses gets a **drive letter**, with both AI agents. Claude Code asks before
every read of a `\\server\share` path, and the program's own Claude Code sessions on the scan
machine cannot answer that question. opencode does not ask; for it the letter does no harm, and the
AI runs of the scan machine need it anyway. When an answer is a `\\server\share\…` path, read
`Get-PSDrive -PSProvider FileSystem`: if the share already has a letter (`DisplayRoot`), use it.
Otherwise propose a free letter and, with the person's yes, connect it:

1. `net use Z: "\\server\share" /persistent:yes`, then `Test-Path Z:\`. A letter that is taken and
   points elsewhere: stop, disconnect nothing, ask who looks after the network.
2. **Reconnect at every sign-in.** Windows keeps the letter but after a restart often shows it as
   "unavailable", and then the AI agent does not find its settings and skills at the start. So put
   a shortcut `vbkb - connect Z.lnk` into the user's startup folder
   (`[Environment]::GetFolderPath('Startup')`):
   target `powershell.exe`, window minimized, arguments `-NoProfile -WindowStyle Hidden
   -ExecutionPolicy Bypass -Command "<command>"` with
   `for($i=0;$i -lt 24;$i++){ if(Test-Path 'Z:\*'){exit 0}; if(Test-Path '\\server\share'){ cmd /c net use Z: /delete /y; cmd /c net use Z: \"\\server\share\" /persistent:yes }; Start-Sleep 5 }`.
   No scheduled task instead: one at sign-in connects the drive where the user does not see it.
   Check: `net use Z: /delete /y`, start the shortcut, after a few seconds Z: is back.

Then go on with the letter. This holds for every place in this skill, also for the config of vbkb
on the scan machine (`machine.memory`, `machine.volumes`): the program hands the memory to its own
AI sessions, so a `\\server\share` path there fails the same way. Windows puts nothing that is
deleted on a network drive into its recycle bin; a NAS may keep one of its own in the share (step 5).

**At every start of this skill**, also after "continue with the setup", first look for
`setup.json` silently (the vbkb block in your rules, then the places above). On a computer that
is both, your rules hold two blocks, `# vbkb — scan machine` (naming `_Config`) and
`# vbkb — workstation` (naming `_vbkb-Config`): "set up this workstation" and everything about
the workstation go by the workstation's `setup.json` (none yet: the workstation part from the
start), everything else by the scan machine's; "continue with the setup" means each one that is not
`done`, the workstation first. **The two are set up separately:** `done` in the scan machine's
`setup.json` says nothing about the workstation. If only the scan machine's file is there, "set up
this workstation" starts the workstation part, never answer that this computer is already set up.

These sentences count in every language ("Richte diesen Arbeitsplatz ein", "Mach mit der
Einrichtung weiter").

**Language of your answers:** the one the person writes in. The bare English sentence "continue with
the setup" is not their language, it is only the start command: before your first answer to it run
`vbkb value language` (scan machine; in the code folder, `code_dir` in `setup.json`) and write from
the first message on in that language (`de`: German, formal "Sie").

`progress` in `setup.json` holds what is settled already: read it first, and neither ask nor do
again what is in it. **Asked for an example company, to change one, or to start with own data after
one:** whatever the state, and also without a file, `assets/example-company.md` first; afterwards go
on where the setup was. Then:

| `setup_state` | go on with |
|---|---|
| no file | ask the machine type, then its part below from the start |
| `""` | its part, at the first value that is still missing; what is in the file is not asked again. Scan machine: step 10 if the block is missing, then step 11, at the first point still open (service already set up, section "Check": after its start) |
| `written` | the check (section "Check") |
| `done` | asked for the mail assistant: only section "Mail assistant". Otherwise a new setup: name the values found in one sentence, ask only what is missing or no longer exists on this computer (a path that is gone, a new data source in the template) |

**Machine type** (`machine_type`): `scan` for the one scan machine, `workstation` for every
computer people work on. On one computer that is both (README, "Two ways to set it up"), run the
scan part first, then the workstation part with the same memory. Then "also a workstation" goes into
`progress` when you write the `setup.json` of the scan machine (step 9).

## Scan machine

The administrator sits in front of it the whole time; everything runs in one go, with one restart
at the end; only the yes to the AI (step 11) comes later. Before you start: the code is installed and `uv sync` ran (`docs/setup-vbkb.md`, "Installing the
programs"). `vbkb` means `.\vbkb.cmd` in the code folder (Linux `./vbkb.sh`), until
`vbkb_setup.sh --setup` links the command. If it does not start, say so and stop. "The config is
missing" is normal on a fresh install only: before you create anything, ask once whether vbkb was
set up here before; if so, have the administrator look beside the code folder for a renamed `_Config*` and
rename it back. If there is none any more, go on as on a fresh install, on their yes; do not use the reset
the message names.

**The config.** It lives in `_Config/pipeline/config.json`. You change it **only** with
`vbkb set <key> <value> --reason "…"` (it checks the value, keeps a backup, logs the reason, and
creates the file if it is missing, never its folder). One `vbkb set` at a time, never several in
parallel: they overwrite each other's values. Lists and objects: write the JSON with the
Write tool into a file in the work folder and pass `vbkb set <key> --value-file <file> --reason
"…"`, never on the command line (the shell changes quotes, `<` and `>`). A list is always
replaced as a whole: before each `vbkb set` on a list (`machine.volumes`, `storage.sources` with
its `exclude` …), read it with `vbkb value <key>` and write the complete list, with the new
entry, into the file (after a no to "Names": step 6, "Values with a name"). On a fresh install there
is no `_Config` yet: in step 1, with the administrator's yes, create `<parent>\_Config\pipeline`
(Linux `mkdir -p`). If `_Config` exists without `pipeline`, it is no fresh install: create nothing,
follow what `vbkb set` says. Only what differs from the default goes in. **Every key** with its
default and a plain explanation is in `vbkb/config/config_reference.json` (Linux:
`config_reference_linux.json`), the keys of an add-on in `vbkb/addons/<add-on>/config_reference.json`;
how things work is in `docs/` (`setup-vbkb.md`, `tinkerers-guide.md`, `docs/ai/`). Before you
explain or propose a value, read its entry there. Never answer from memory, never guess a key. After
every block: `vbkb check`; it changes nothing and names what is wrong. Put that right before
the next block: say what you propose, and set it only on a yes. An `exclude` that matches nothing
may be a lock with a typing error or a renamed folder: ask which folder is meant, and never take
the entry out on your own. (After a no to "Names" the administrator corrects it: step 6, "Values
with a name".) Once there are finished dossiers, a change to the structure of the dossier needs the
preview first (section "Questions about a setting").

Go through it in this order, one question per message, each point explained in one or two sentences:

0. **Dossiers, search only, or both?** "Does the company keep cases (projects, clients …) for which
   vbkb should write a dossier, should it only make the files searchable, or both?" Say with
   it: dossiers pay off only with really many cases **and** a clean folder structure, otherwise search
   only is the better choice; whoever is unsure starts with search only, dossiers can be added later.
   Whoever wants dossiers, or hesitates, but does not know what they look like: offer an example
   company right here (the question of step 1, `assets/example-company.md`); it shows finished ones at
   once. Whoever knows them and is unsure how their own should look works that out on a small
   trial copy first, right after step 5, before anything real is read in (both: section "From search only to dossiers"). Do not look the answer
   up in `storage.sources`: names may stand there. **Search only** means no case numbers, no
   dossiers and no AI budget: where a step has a "Search only" branch, take that one. Both: every
   drive goes its own way.
1. **Language and company:** `language`, `company.name`, `company.tag`.
   Before you write anything, once, and only if there is no `machine.memory` yet and the person has
   not said that they want to start with their own data: "What would you like to
   start with: your own folders or an example company?" Say with it that an example company is
   invented, comes with finished dossiers, costs nothing and can be deleted again. Own folders: go on
   here and do not mention it again. Example company: `assets/example-company.md`; the setup goes on
   here when the person wants to start with their own data.
2. **Memory:** `machine.memory`, the folder the workstations will read (network share or local
   folder). Say that it is a **new, empty folder of the administrator's choice**; vbkb fills it.
   Proposal: `<parent>/memory` next to the code folder, or a folder on a share the workstations
   reach. It may lie in a share that is read in, vbkb skips its own memory; then recommend hiding it.
   It is recognized only by way of that share: if the folder also has a share of its own, do not use that
   one; if there is no other way, lock the folder (step 5). Linux with a mount of its own for the memory:
   the same server name in both lines of `/etc/fstab`, not once the name and once the IP address.
3. **Local folders of the scan machine:** `machine.work_dir`, `machine.log_folder`,
   `machine.secrets_file`: on this computer, not on the network, not in the memory, not in the
   code folder. Propose folders next to the code folder (`<parent>\work`, `<parent>\logs`,
   `<parent>\secrets.txt`). With the yes, create the work folder if it is missing.
4. **Drives — as many as there are.**
   - **Names**, first and in a message of its own: "May I see the names of your folders and files, not
     what is in the files? If not, I list nothing: you describe how they are named, run the structure
     check yourself and tell me only its verdict. Later I still see the name and the pages of one
     test case or folder; pick a harmless one."
     If this computer is also a workstation or may become one, add in the same message: "A no holds
     for setup and settings; when you search the knowledge base with me on this computer later, I
     always see the names."
   - **Which** drives or folders are to go into the knowledge base? Ask, even if you could guess, and
     list nothing before this answer and the locks (step 5). The rest is not entered at all. Then for
     each one:
   - **Cases or search only?** Only if the answer to step 0 was "both".
   - **What it is for, in one sentence** ("all projects since 2015", "templates and forms"). Not a
     setting of vbkb: note it for `setup.json` and the template (steps 9 and 12).
5. **Locks:** which folders must never be read (personnel, payroll, private)? If a whole disk is
   given (`D:\`), propose `System Volume Information` and `$RECYCLE.BIN` too, as far as they exist
   (hidden: `Test-Path 'D:\$RECYCLE.BIN'`): they are not readable, and the verdict of the structure
   check would always be "not checkable". If the documents lie on a NAS, ask whether the share has a
   recycle bin (`#recycle`, `@Recycle`) and propose it too: otherwise deleted files are read in again.
   Written in step 6: per source `exclude` (paths from the
   root of the volume, `*` one folder, `**` any depth), and for single folders that must stay locked
   even after renaming `storage.blocklist` with `identifier`
   (`uv run --no-project python -c "import os,sys;print(os.stat(sys.argv[1]).st_ino)" "<folder>"`).
   Every lock needs `type` (the case type of its volume, as in `storage.sources`), else it locks
   nothing; then `rel_path` and `identifier`. It does not hold for a folder below it that is a data
   source of its own: lock there too. What is locked is not sent by mail or Telegram either.
6. **Sources and structure check.** Nothing is read in before this step is finished. So if continuous
   operation is already set up (section "Check", no. 2), do it on a copy of the config, as in "A data
   source added later". Without a `setup.json`, sources that are already in the config do not count
   as checked: do this step all the same.
   - **Look.** Names allowed: list all first-level folders of every drive, with cases one or two levels
     deeper wherever a name does not look like a case, never into a locked folder. Names not
     allowed: go by what the administrator describes.
   - **Propose, cases** (each case type is a source of its own with one drive), all in one message:
     which folders are cases, which hold cases (years, archive, clients), what is left.
     - Cases: `number_pattern` with the group `(?P<number>…)`; show which names it matches. Cases
       without a number: `without_number: "as_case"` and no pattern. Then look twice: an archive
       folder that is overlooked becomes a case itself, with everything in it.
     - Folders that hold cases: `collection_folder`. End the pattern with `$`, otherwise a pattern
       for years also takes a case like `2024-015 New building`. It is compared only with the
       first folder below the drive, never with one further down. A folder per client: a pattern for
       the clients; a client whose folder is itself the case gets a rule before it with `depth: 0`.
     - What is left: `exclude`, or searchable without a dossier (`without_number: "general"`; needs
       a source with `only_text`).
   - **Propose, search only:** all these drives are **one** source with `only_text: true`, from the
     second drive on each with a `name`. Every first-level folder becomes a searchable folder, loose
     files beside them are read too; ask only which folders to leave out. Set `key_prefix` yourself,
     short, from the type (`Files`: `FI-`), without asking.
   - **Write** on the yes, in this order, so that nothing is ever readable without its lock:
     `storage.blocklist`, `storage.sources` with `exclude`, last `machine.volumes` (type, path on
     this computer, `name`); `vbkb check` (it also names an `exclude` that matches nothing).
   - **Values with a name**, after a no to "Names": you write the list with `<NAME>` in its place and
     do not set it. The administrator copies your file into a folder of their own, fills in the copy,
     never your file (Claude Code shows you what changed in it), and sets it in their own terminal:
     `vbkb set <key> --value-file <copy> --reason "…"`, if you work on a copy of the config also
     `--config <copy of the config>`; in a pattern `.`, `(`, `)` become `\\.`, `\\(`, `\\)`. The rest
     of "Write" is theirs too. From then on, and for a list that is not from you, you read neither
     `storage.sources`, `storage.blocklist` nor `config.json`; they make every change to these lists
     this way, from `vbkb value <key>` in their terminal. Every later `vbkb check` and `vbkb set`,
     for any key, is theirs as well: both print an `exclude` that matches nothing. So is every
     `vbkb ai-run --quota-report`: it names cases. You give them the command, they tell you
     without names whether it worked and what it reports, and from the quota report the numbers, any
     fault, and what it says about the test case.
   - **`vbkb structure`** reads only names and changes nothing. The last line of its short report names
     the full one, a JSON in the work folder, never in the memory. The verdict is "Not checkable" (a
     folder was not readable), "Still open" (something would be missing or read wrongly) or
     "Everything is explained".
     - **Names allowed:** you run it (big file server: in the background) and go through the next three
       points with the administrator. Read the full report too as soon as the short one says "and …
       more" or bundles ("12 folders: …", "in many places").
     - **Names not allowed:** the administrator runs it and does the next three points alone. Read
       neither report. What a setting has to solve they describe without names; you write the value,
       they set it ("Values with a name"). Go on when they tell you the verdict and that all is done.
   - **Settle the findings**, what would be missing or read wrongly first. Suspicion can be wrong:
     ask, do not claim. What a setting solves, propose and set. What lies in the wrong place, the
     company moves itself: you move and rename nothing on the server, and write no script for it
     unless asked. The check does not look for confidential folders: what must never be read has to
     be locked (step 5) before anything is read in. A folder that was not readable: the
     administrator gives access or excludes it. A linked folder (junction) is reported as not
     checked: look together at where it leads and what is in it, do not explain it away.
     With cases: if many findings are left that a few settings do not solve, do not go on turning
     the rules. Propose search only for this source ("Propose, search only" above); dossiers can
     follow once the folders are tidy. The administrator decides.
   - **Repeat** after every change, until everything is explained, or the administrator has said of
     each open finding that it is meant to be so. Then say the verdict and the number of files.
   - **Confirm**, only with cases: show the overview "How you file" of the short report (number and
     form of the cases, usual subfolders) and ask whether it is right. Go on only on a yes.
   - **Permissions check**, before anything is read in: whoever can open the memory can read all of
     it. Ask who is to open it; the administrator creates the empty folder with these permissions, if
     not done yet, and work and log folder for the scan user only. Then `vbkb permissions` (several
     areas: `--config <file>` for **every** one). Big file server: in the background, and names go as
     with `vbkb structure`. Go through the result as in "The report of the permissions check".
7. **Programs and features.** `machine.tesseract`, `machine.pdftotext`, `machine.soffice` only if
   they are not on `PATH`; `read.ocr_language` for the language of the documents. Then go through
   the table "Features of the core that are off by default" in `tinkerers-guide.md` without the
   parties (they belong to step 8) and ask for each one: on or off. **Search only:** only
   `features.notices.enabled` and `features.alert.enabled`. `features.folder_directory` stays on (the
   workstations search with it). Fault report by mail: SMTP data and the secret, then `vbkb test-mail`.
8. **AI agent of the program.** **Search only:** reading and searching need no AI here; the AI at the
   workstations is separate. Ask only whether questions by mail or Telegram are wanted. No: go on as
   "Without AI" below. Yes: this step as with cases, the answers use this AI.
   First read the section "Installing the AI agent" in `docs/setup-vbkb.md` and
   the sections "AI budget" and "AI quota (the brake)" in `docs/tinkerers-guide.md` of the code
   folder. Then explain plainly: the program reads the documents of a case and writes the dossier
   with an AI agent, opencode (any model: an API key, a local or a free model) or Claude Code with
   a Claude subscription. Free models send the documents to a foreign server: only for demo and
   test data, never for real files. With opencode a budget in dollars per day and month limits the
   cost; with a Claude subscription the brake leaves the archived cases only a part of the
   subscription. Either way running cases (newest file at most `times.active_days` days old) come
   first and may use the whole budget or subscription; the resting ones, the archived cases, are held
   back and follow in their own time. Say what the numbers and the time window do, with their
   defaults. If the model costs nothing (free or local), the daily **and** the monthly limit must be
   set to `-1` (no limit): `0` stops the AI altogether, and with any other limit the archived
   cases stand still, because no cost is reported.
   Then the administrator runs, in a terminal in the code folder, first `vbkb ai-agent` (it asks for
   the AI agent and, with opencode, the model), then `vbkb ai-quota` (with opencode the budget, with
   a Claude subscription the brake). Both ask their own questions; go on only when they say it is
   done, and show the values with `vbkb ai-agent --show` and `vbkb ai-quota --show`.
   Without AI: `ai.connector` is `""` (`vbkb set`), and both commands are skipped. Add-ons
   (questions by mail or Telegram …) only on wish, from their documents.

   **What the dossier holds**, only with cases: propose all four in **one** message. Without AI only
   the last one. They hold for all case types together; say so if these differ much.
   - **Structure:** the template in `vbkb/config/templates/<language>/` that fits the company
     (`title`, `text`), with what its `notes` say about data protection. On the yes, set its
     `settings` one by one: `dossier.value_lists`, `dossier.header_fields`, `dossier.page`. None
     fits: the default stays. If the `notes` lead to a new `exclude`: write and check it as in step 6.
   - **Core documents**, `read.core_documents`: the AI writes its sections from them, and only they
     bring a dossier up to date. Parts of words, the most important first: from the `notes` of the
     template, compared with the file names in three to five cases; without a template from the file
     names alone. If you may not see the names, ask for the usual words instead. Never empty.
   - **Parties**, `features.parties.enabled`: propose off if the structure has sections of its own for
     them, else on; either way with the roles and what each one means in this same message. On, write
     them into the template of the list, a text file in the config folder that says who belongs on
     the list; its full path into `features.parties.template`. The value list `roles` must be in
     `dossier.value_lists`: a template for the structure drops it, so add it again.
   - **Series**, `read.series_enabled`: propose off (`false`) for a law office or an accounting firm,
     where files with similar names differ in content; otherwise it stays on.

   **Old cases, full text only**, only with cases and AI, once, in a message of its own and before
   the AI works for the first time: "Did the company change its filing at some point, for example
   with new software or a new law? Is the full text enough for the cases from before, without a
   written dossier?" The structure check names no date for it, the company knows it. No such change,
   or dossiers wanted for all: `ai.legacy_prepare_from` stays empty. Otherwise ask for the day:
   - **Say what counts:** the date the newest file of a case was last changed, not the year in the
     name of its folder; the day itself counts as new. Older cases are read, and
     whoever works on one works with its full text. But a search across all cases ("all jobs with
     Meier") goes through the dossiers and does not find them. A single old case gets its dossier
     when the staff want it (their AI offers it when they work on the case), or by itself when a newer
     file is added.
   - **Check the dates first:** a move to another server can have set them anew. Look at the date of
     a few files in two or three old cases, only the date (`(Get-Item -LiteralPath
     '<file>').LastWriteTime`, Linux `stat -c %y '<file>'`), never in a locked folder. Names not
     allowed: the administrator looks alone and tells you only whether the dates fit the age of the
     cases. If they do not, the setting cannot tell old from new: say so and leave it empty.
   - **Set it:** `vbkb set ai.legacy_prepare_from <YYYY-MM-DD> --reason "…"`, after a no to "Names"
     the administrator does it. `ai.legacy_prepare` stays on. From then on the quota report counts
     these cases on their own as "full text only" (German "nur Volltext").

Then:

9. **`setup.json`** of the scan machine (template above): `machine_type: "scan"`, `memory`,
   `distributor` = `<memory>\Skills`, `code_dir` = the code folder, `sources` = one entry per volume
   with `type`, `name`, `purpose` (step 4) and `path` (the path here), `setup_state: ""`. Ask "Which
   AI agent do you work with on this computer?" (proposal: the one you are running in) → `ai_agent`
   (`opencode` or `claude`). This is the administrator's own, say so, not the one `vbkb ai-agent`
   chose for the program. With opencode also `opencode_config` (section "opencode", step "Place").
   Next to it `README.md` from `assets/config-readme.md`, unchanged.
10. **Rules for your AI agent on the scan machine:** the block from `assets/rules-scan-machine.md`
    in the rules file of your AI agent (section "The block in the rules file"). opencode: as in
    section "opencode", steps "Place" and "`AGENTS.md`"; no field `skills` here. Claude Code:
    `~/.claude/CLAUDE.md`. **After a no to "Names"** a new conversation knows of it only from this
    block: add this paragraph at the end of its "My configuration", word for word. A block that has
    it keeps it when it is replaced; it goes only when the administrator now says yes.
    ```text
    **Folder and file names are not for you when you set up, check, update or change vbkb or explain
    a setting.** The administrator does not want you to see them there. For all this work it goes
    before the rest of this block and before every skill: list nothing in the data sources or in the
    case folders of the memory, open neither `_Folder_Directory.txt` nor the web folder of the memory
    (overview pages, night reports), and print or open no setting that holds names
    (`vbkb value storage.sources`, `vbkb value storage.blocklist`, `pipeline/config.json`, its
    copies and backups). Read any other setting with `vbkb value <key>`. Whatever needs or shows the
    names, ask the administrator to do. They also run every `vbkb check`, `vbkb set`,
    `vbkb structure`, `vbkb permissions` and `vbkb ai-run --quota-report` themselves, because these
    can print names, and tell you without names whether it worked and what it reports: from
    `vbkb structure` the verdict, from `vbkb permissions` the numbers and the reasons, from the last
    one the numbers, any fault, and what it says about the test case.
    You may open only a case or folder that they name to you.
    An example company (a folder with invented documents, `README.md` and `config.json` side by side) is free
    of this: there you read, check and set everything yourself.
    The daily work with the other vbkb skills (finding cases, folders and documents, filing mail, case notes)
    is free of this: there do as the skill says. Never use them to see names for the work above.
    ```
11. **First run:** one case as a test, then continuous operation reads the rest, and nobody waits
    for it. Write every point that is settled, and every answer, into `progress` in `setup.json` at
    once, one short entry each ("one case read and shown", "test folder requested", "runs all the
    time"), without names after a no to "Names": the restart ends this conversation. In this order;
    without AI or **search only** leave out the points marked (AI):
    - **Read one.** In scans the text recognition reads only so many pages per file
      (`vbkb value read.ocr_pages`; default 30, 300 if taken over from an example company): name this limit and ask whether it fits; raised later, only the files that
      were cut off are read again. Then `vbkb run --sweep --one`, in the background, until it has
      ended: it lists all folders (large stock: about 20 minutes) and reads the one with the newest
      files (a very large one: hours). Settle what it names below the three numbers (read, failed,
      skipped). Look with the administrator at what was read, so far the only folder in
      `<memory>/<type>`: one `Analysis_<file>.md` per document, with its text; `reason` in the
      header = not readable. Read, but no document readable: the same command reads the next one.
      After a no to "Names" the administrator does all this alone; you hear only the numbers and
      whether the text is right.
    - **(AI) The AI waits** for a yes to its amount of work, known only later. Tell the
      administrator the value of `ai.connector`, then set it empty, in PowerShell or bash, not cmd:
      `vbkb set ai.connector '""' --reason "AI off until the yes to the amount, then <value>
      again"`. The last line on `ai.connector` in `config_changes.log` next to `config.json` tells a
      later conversation the value and that the AI waits: print only that line, others hold names.
      Until the yes nobody runs `vbkb ai-agent`, it would switch the AI on, and `vbkb check` reports
      the settings of the AI agent and its budget as "unknown key … (has no effect)": leave them in.
    - **Start continuous operation.** The administrator does it in a terminal in the code folder:
      `powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup` (Linux
      `./vbkb_setup.sh --setup`). It sets up the service and the AI process (Windows: up to 15
      minutes until both run) and puts the docs into the memory. When it is done, say: vbkb now
      reads the rest by itself, around the clock, the newest first, with a large stock for days,
      later what is new or changed; after a restart it goes on (Windows: once this user has signed
      in). Meanwhile they can search what has been read (start page `index.html` in the web folder
      of the memory), have you request a case or folder that is to come first, and go on testing.
      They set up the workstations of the staff when they are satisfied.
    - **One folder as a test**, with free folders. Ask for a small one with a readable document
      (PDF, Word, Excel, text or mail) and for a word that is in the document but not in its file
      name. Request it: a file `<case>.json` in the inbox (`machine.exchange`, empty =
      `<memory>/_Requests`), format in `docs/ai/requests.md`; `case` is the name of the folder on
      the first search-only drive; on every other drive, also one with cases, `<drive> – <folder>`
      (`<drive>`: its `name`, else the last folder of its path, for `Z:\` the letter `Z`). Done
      means both: the file has moved to `_done`, **and** in `<memory>/<type>/<case>` the document
      has an `Analysis_<file>.md` without `reason`. Search the word there and show the administrator
      where it is. Requests run at any hour, after the case that is being read (a very large one:
      two to three hours); otherwise still in the inbox after half an hour: does the service run?
    - **(AI) Go on with step 12** until the numbers stand. Say, and repeat in your last message: the
      AI is off, requested dossiers wait too, and it starts only when the administrator comes back,
      says "continue with the setup" and agrees to the amount. Time for it: two reports of `vbkb
      ai-run --quota-report`, an hour apart, name the same number under "Running, not yet prepared"
      (German "Laufend, noch nicht aufbereitet") and the open "Archived cases" (German "Archive")
      have risen in between, or, with `ai.legacy_prepare_from` set, those with "full text only"
      (German "nur Volltext"); or half a day without a change and no fault on the start page.
    - **(AI) How much the AI starts with.** Name the number of cases and the amount of text in the
      line "Running, not yet prepared" (only cases with documents, and the text of their core
      documents) and say that these are prepared first and may use up the budget or the
      subscription; the archived cases follow by themselves, with `ai.legacy_prepare_from` (step 8)
      only those from that day on. Ask whether to start with that many.
      - **Fewer:** a smaller `times.active_days`; the rest then counts as archived. The yes counts
        only once the report shows the smaller number. Note the value; the default comes back once
        these cases are prepared. All files carry the date of the copying: propose `1`, which helps
        from the next day on, and the default after a week at the earliest.
      - **Yes:** set `ai.connector` to the value from before; it takes effect without a restart.
      - **No:** the AI stays off, without a test case, and no longer waits; whoever wants it later
        gets this point again.
    - **(AI) One case as a test.** Choose with the administrator (after a no to "Names" they choose
      alone) a small case with readable documents that is **not prepared yet**: its `_Project.md`
      shows the line "Not prepared yet …" (German "Noch nicht aufbereitet …"). A running case if
      there is one, else a resting one. Request it as above, but in the folder `hub` of the inbox;
      for a case without a number `<case>` is the `dossier_id` from its `_Parts/key.json`. Done
      means both: the file has moved to `hub/_done` (a failed or empty case too), **and** the line
      is gone. Otherwise read `vbkb ai-run --quota-report` and `vbkb check`:
      - File moved, line still there, not under "Abandoned dossiers": nothing to read, take another.
      - Under "Abandoned dossiers", or the file still in `hub` after about half an hour: the AI does
        not answer. Put it right first; if the report says that the AI was switched off after
        several failures, then `vbkb ai-run --ai-reenable`. Request again only what was moved.
    - **`vbkb check`.** If it says that the last AI session reported no quota level or no cost, say
      that the archived cases do not run by themselves until it does. A model that costs nothing:
      both limits to `-1` (step 8). Otherwise offer to work by hand: on the administrator's word you
      request the cases whose newest file is from the last week or month (after a no to "Names":
      those they name), one file each as above. Before more, check the provider's figures.

    Then ask **one** question: "Does this computer run all the time, or does it sometimes sleep?"
    - **It runs all the time:** change nothing, do not mention the wake intervals. Say: the heavy AI
      work runs at night and at weekends; "switch to energy saving mode" changes that at any time.
    - **It sleeps:** ask whether vbkb may wake it by itself, to work off cases and answer requests;
      both are left undone while it sleeps, and waking now and then is advisable if questions come
      by mail or Telegram. On a yes let the administrator say in their own words how they work, and
      propose fitting values from the config reference, not one setting after the other. Yes or no,
      do steps 2 to 5 of "Switch to energy saving mode" (own section), then go on.
12. **Publish** (section below), then section "opencode", step 6, or "Claude Code", step 3.

## Publish: skills and template into the memory

The workstations get their skills and the template from the folder `Skills/` in the memory (the
skills distributor; the scan machine program never touches it). Publish at the end of the scan
part, and again after every update of the code (`docs/setup-vbkb.md`, "Updating") when the administrator says
"publish the skills":

0. **Install yourself from the code.** Your installed copy lives in the skill folder of your AI
   agent: opencode `<opencode_config>/skills/vbkb-setup`, Claude Code `~/.claude/skills/vbkb-setup`.
   Compare it with `<code_dir>/skills/vbkb-setup`: `SKILL.md` and every file in `assets/`
   (Windows `Get-FileHash`, Linux `cmp`). Missing: create the `skills` folder if needed and copy
   the code's folder there, the target named in full (`Copy-Item -Recurse`, Linux `cp -r`).
   Differs: first move the old one (`Move-Item`, Linux `mv`) to
   `<config folder>/backup/vbkb-setup.<yyyy-MM-dd-HHmm>`, then copy. If the text you are running
   differs from the code's (you were installed before an update), read
   `<code_dir>/skills/vbkb-setup/SKILL.md` now and go on from its section "Publish": it is the
   current one. From then on "continue with the setup" and "publish the skills" find this skill
   without a path; with Claude Code only after the restart.
1. Copy every skill folder from `<code_dir>/skills/` to
   `<memory>/Skills/<skill>/`. First create `<memory>/Skills` and `<memory>/Skills/.backup` if
   they are missing (`New-Item -ItemType Directory -Force`, Linux `mkdir -p`; without them the
   move or the copy fails). If `<memory>/Skills/<skill>` exists, move it (`Move-Item`, Linux `mv`)
   to `<memory>/Skills/.backup/<skill>.<yyyy-MM-dd-HHmm>`; if that name is taken already (a
   second publish in the same minute), append `-2`, `-3` …; then copy the folder with
   the target named in full (`Copy-Item -Recurse <code_dir>/skills/<skill>
   <memory>/Skills/<skill>`, Linux `cp -r`). Never copy a folder onto an existing one (it lands
   inside it as `<skill>/<skill>`), never delete recursively. If a move fails, stop and say so;
   do not copy that skill. **Exception `vbkb-mail`:** it is optional and goes to
   `<memory>/Skills/.optional/vbkb-mail` (create `.optional` if needed), never to `Skills/` itself;
   the backup works the same way. Other folders in `Skills/` belong to
   the company (its own skills): leave them alone.
2. Write the template `<memory>/Skills/_Template/setup.json`: `assets/setup.template.json`
   with `sources` from the `setup.json` of the scan machine, each entry with `type`, `name`,
   `purpose`, `scan_machine_path` (its path here) and `path: ""`. Everything else stays empty.
   If `machine.exchange` is set, `inbox_moved: true`. For a further area read its present template first
   (none yet: only the sources of this area) and keep those `sources`, changed only by what is new or
   replaced; the `setup.json` of the scan machine names only the first area. `machine.exchange` is then that of its config (`--config`).
3. Write `<memory>/Skills/_stand.txt` (one line, `yyyy-MM-dd HH:mm`, then the git commit of the
   code if there is one). The workstations compare it.

The description of the settings in the memory (`_Customization.md`) follows by itself: the next
successful run of the scan machine rewrites it. Nothing to do here, no step of its own.

Folders in `Skills/` starting with `_` or `.` are not skills; opencode skips only `.` folders, so
`_Template` never holds a `SKILL.md`. The skill sync of Claude Code skips both.

## Workstation

The person who works here, alone. Ask in this order, one question per message; every answer goes
into `setup.json` at once (create the config folder and the file at the first answer), so an
interruption loses nothing.

0. **AI agent:** "Which AI agent do you work with? opencode, or Claude Code with a Claude
   subscription." Proposal: the AI agent you are running in right now; Enter (or "ok") takes it. → `ai_agent` (`opencode` or
   `claude`).
1. **Memory:** "Where is the knowledge base memory on this computer?" (network drive or local
   folder; a `\\server\share` path: section "Network shares"). Check that `<memory>/Skills/_Template/setup.json` exists. If not: either
   the path is wrong, or the scan machine was set up without this skill; then ask the administrator
   to run "publish the skills" there, and stop. `distributor` = `<memory>\Skills`. Read the
   template.
2. **Data sources, one per entry of the template's `sources`:** "Where are the files of
   <type/name> (<purpose>) on this computer? On the scan machine it is `<scan_machine_path>`." The
   same share can have another drive letter here (a `\\server\share` path: section "Network
   shares"). Check it with `Test-Path -LiteralPath`; copy `type`, `name`
   and `purpose`, put the answer into `path`. If the template has `inbox_moved: true`, ask for the
   inbox too (`inbox`).
3. **Own memory:** "Do you already have a memory of your own, a folder where your AI keeps its
   notes?" Yes → that folder, as it is; nothing in it is moved or renamed. No → "Where shall I
   create it?", proposal `<documents>\vbkb-Workplace\Memory`. Only the folder: what the AI writes
   there and how is up to the user.
4. **Working folders** — one proposal in one message, any other place is fine:
   `Input`, `Output`, `Scripts` in `<documents>\vbkb-Workplace\`, `Temp` outside the backed-up
   area (Windows `C:\vbkb-Temp`, Linux `~/vbkb-temp`). Fields `input`, `output`, `scripts`, `temp`.
   Never the documents folder, the desktop or the user profile itself as one of them.
5. **Write, in one go:**
   - create the folders that are missing; existing ones stay as they are;
   - `setup.json` complete, and `README.md` in the config folder from `assets/config-readme.md`;
   - then, by `ai_agent`, section **"opencode"** or section **"Claude Code"** below.

Not part of this setup, on purpose, with either AI agent: how the AI addresses the user, roles,
write locks in the memory, automatic note-taking, and any rule on what the AI agent may read,
write, run or delete (Claude Code: permissions, auto mode, allow and deny lists; opencode:
`permission`), and with opencode its providers and models. That is the user's own AI agent;
whoever wants such rules sets them up on their own. With Claude Code auto mode is
recommended (section "Check", step 4); the user switches it on. With Claude Code the setup writes nothing into
`~/.claude/settings.json` except the hook of the skill sync; with opencode nothing into
`opencode.json(c)` except the field `skills`.

## opencode

opencode reads the skills straight from the memory, through the field `skills` in its config
file, and the rules from `AGENTS.md` in its config folder. The person may have set up opencode
already, with skills, rules and providers of their own: ask opencode where things are, never
guess, and touch only our entries. Before every change to a file of the person, say in one
sentence what changes. Two folders, two names: `<config folder>` is the vbkb config folder of
this computer (`_vbkb-Config` on a workstation, `_Config` on the scan machine; section "Where the
settings of this computer are"); opencode's own is always "opencode's config folder".

1. **Place.** Run `opencode debug paths config`: one line, opencode's config folder; `AGENTS.md`
   and our entry go there. Then `opencode debug config --standalone`: its `document` entries name
   the config files opencode reads. The ones in that folder (`opencode.json`, `opencode.jsonc`;
   if both are there, both count) are the ones to look at; entries outside it belong to a project:
   leave them. If opencode does not answer (not on `PATH` or similar): name the default
   `%USERPROFILE%\.config\opencode` (Linux `~/.config/opencode`; with `XDG_CONFIG_HOME` set, the
   folder `opencode` in it) and let the person confirm it. If `OPENCODE_CONFIG` is set
   (`echo $env:OPENCODE_CONFIG`, Linux `echo $OPENCODE_CONFIG`), name it; we still write into
   opencode's config folder, because opencode merges the `skills` lists of both files. The folder
   goes into `opencode_config` in `setup.json`.
2. **`opencode.json(c)`: only the field `skills`.** The file: the one in opencode's config folder
   that already has a `skills` list; else `opencode.jsonc`, if there is one (opencode reads it
   last); else `opencode.json`, if there is one; only if there is neither, a new `opencode.json`. Before changing an existing file, copy it to
   `<config folder>/backup/<file>.<yyyy-MM-dd-HHmm>`. Change it **as text**; never read it in and
   write it out again (comments, order and commas stay as they are):
   - no `skills`: insert the entry `"skills": ["<memory>/Skills"]` before the closing brace of the
     top-level object, with a comma after the entry before it where JSON needs one;
   - a `skills` list: append the path at its end, unless it is in it already (compare without case,
     with `\` and `/` alike and without a trailing slash; if both files have a list, a path in either
     counts);
   - a comma goes right after the value, before any `//` comment on that line; if the last entry
     already ends with a comma, add none;
   - no file: a new `opencode.json` with only `{ "skills": ["<memory>/Skills"] }`.

   The path is absolute, with its drive letter (Linux from `/`), written with `/` in JSON, e.g.
   `"Z:/Memory/Skills"`; never relative (opencode would read it from wherever it is started).
   Then run `opencode debug config --standalone` again: the file is still among the `document`
   entries (so it is valid) and `skills` holds the path. If not: put the backup back and say so.
   If opencode did not answer in step 1: read the file back, show the person the changed lines; the
   check looks again.
3. **`AGENTS.md`** in opencode's config folder: the block from `assets/rules-workstation.md`
   (scan machine: `assets/rules-scan-machine.md`), as in section "The block in the rules file". **No `AGENTS.md` there, but a `~/.claude/CLAUDE.md`:**
   say "opencode reads your `~/.claude/CLAUDE.md` today; once an `AGENTS.md` exists it no longer
   does." and ask whether its rules shall go into the new `AGENTS.md` too. Yes → copy its content
   into the new `AGENTS.md` first, our block below it; a vbkb block in it (its marker heading up to
   `<!-- vbkb:end -->`) is not copied, ours takes its place. `CLAUDE.md` stays unchanged.
4. **Same names.** Look in `skills/` of opencode's config folder, in `~/.agents/skills/` and in
   `~/.claude/skills/` for a skill named like one of the `vbkb-*`. Found one: say so in one
   sentence: ours wins (the field `skills` comes first), nothing is deleted. Exceptions:
   - `vbkb-setup` in `skills/` of opencode's config folder (an old hand copy, or installed by the
     scan part on a computer that is both): move it (`Move-Item`, Linux `mv`, never delete) to
     `<config folder>/backup/vbkb-setup.<yyyy-MM-dd>`. From then on read this skill's assets from
     `<memory>/Skills/vbkb-setup/`.
   - a `vbkb-*` with `.vbkb-managed` in `~/.claude/skills` comes from the skill sync of Claude
     Code: only say so.
   - `vbkb-mail` in `skills/` of opencode's config folder or in `~/.claude/skills/`: the mail
     assistant, installed on request (section "Mail assistant"); leave it.
5. **Not touched:** the person's own skills, providers, models, `permission`/`permissions`, and
   everything else in `opencode.json(c)` and `AGENTS.md`.
6. `setup_state: "written"`, then **no stop and no restart**: opencode takes up `opencode.json(c)`,
   `AGENTS.md` and the skills by itself, from the next message on. Run `opencode reload` once to
   be sure; if it fails or `opencode` is not on `PATH`, go on anyway. Then go straight on with
   section "Check", in the same message. Never end with a summary that reads like "done" while the
   check is still open.

## Claude Code

Claude Code reads skills only from `~/.claude/skills/`, so a sync brings them there from the
memory at every session start; the sync is for Claude Code only.

1. The block from `assets/rules-workstation.md` in `~/.claude/CLAUDE.md` (section "The block in
   the rules file").
2. The skill sync (below) and its first run.
3. `setup_state: "written"`, then the restart (`assets/restart.md`, part "Claude Code") as the
   last message.

**Skill sync.** It copies what is new or changed in `Skills/` of the memory, and moves skills that
left the distributor into `<config folder>/backup/`. A shipped skill the user changed here is
**left alone** (said once); to get the standard back, the user deletes the folder, and the next
start brings it again. Deletes nothing.

1. Copy `assets/skill-sync.ps1` (Linux `assets/skill-sync.sh`) to `~/.claude/vbkb/`.
2. Hook in the global `~/.claude/settings.json` (never a project file; existing entries stay,
   add it):

   ```json
   "hooks": { "SessionStart": [ { "hooks": [ { "type": "command",
     "command": "powershell -NoProfile -ExecutionPolicy Bypass -File \"<profile>\\.claude\\vbkb\\skill-sync.ps1\" -Setup \"<config folder>\\setup.json\"" } ] } ] }
   ```

   `<profile>` is the full `%USERPROFILE%` (e.g. `C:\\Users\\anna`); paths in JSON with `\\`.
   Linux: `"command": "bash \"$HOME/.claude/vbkb/skill-sync.sh\" \"<config folder>/setup.json\""`.
3. If `~/.claude/skills/vbkb-setup` has no `.vbkb-managed` (an old hand copy, or installed by the
   scan part on a computer that is both), move it
   (`Move-Item`, Linux `mv`) to `<config folder>/backup/vbkb-setup.<yyyy-MM-dd>`; the sync
   counts a folder without that file as the user's own and would never update it.
4. Run the same command once now. It brings the shipped `vbkb-setup`; read `assets/restart.md`
   from there (or from the backup, if the memory is not reachable).

The sync is quiet when the memory is not reachable; it never blocks a session.

## The block in the rules file

The same for `AGENTS.md` in opencode's config folder (opencode) and `~/.claude/CLAUDE.md`
(Claude Code). The asset (`rules-workstation.md` or `rules-scan-machine.md`) starts with its marker
heading (`# vbkb — workstation`, `# vbkb — scan machine`) and ends with the line
`<!-- vbkb:end -->`. Before changing an existing file, copy it to
`<config folder>/backup/<file>.<yyyy-MM-dd-HHmm>`. Not there yet: append the block; there already:
replace it from the marker heading up to and including the next `<!-- vbkb:end -->`. If the end line is
missing (a block from an earlier version, or removed by hand), do not guess where the block ends:
show the person, in one message, the text below the headings of the asset, and ask whether it is
theirs; theirs stays, below the new block. Never touch anything else in the file. Replace
`{{CONFIG_FOLDER}}` with the config folder, written out; nothing else in the asset changes, except
for the paragraph after a no to "Names" (scan part, step 10).

## Mail assistant

Optional, for people who work with Thunderbird, and only on a workstation. **Only when the user asks
for it** ("set up the mail assistant"); the setup neither installs it nor asks about it. The skill
`vbkb-mail` lies in `<distributor>/.optional/`, where neither AI agent takes it by itself. The same
steps renew it: mails, answers and settings stay. `setup_state` must be `"done"`; if not, finish
the setup first.

1. **Skill.** Copy the folder `<distributor>/.optional/vbkb-mail` to
   `<opencode_config>/skills/vbkb-mail`, with Claude Code to `~/.claude/skills/vbkb-mail`. First
   create `skills` if it is missing. If the target exists, move it to
   `<config folder>/backup/vbkb-mail.<yyyy-MM-dd-HHmm>` first; never copy onto an existing folder.
   The skill sync leaves this copy alone.
2. **Copy for the setup.** Copy the contents of `assets` in that skill into the folder
   `<temp>/vbkb-mail-setup` (`temp` from `setup.json`), fresh every time; empty an older copy first.
   Never have the setup started in the memory: it can be on a share that does not allow running
   programs, and Windows then only says "Access is denied".
3. **Python.** The helper program that links Thunderbird and the AI needs Python 3.14. Look first
   (Windows `python --version`, Linux `python3.14 --version` or `python3 --version`). It is 3.14, or
   the folder `vbkb-mail/program/python` is already in the user's profile (Windows, from an earlier
   setup): say nothing about it. Otherwise say, before the double-click, that the setup gets it: on
   Windows from www.python.org (about 12 MB), only into the folder `vbkb-mail/program` of the user's
   profile, nothing is installed in Windows; on Linux with `uv`, for the user's account. No admin
   rights are needed.
4. **Offer both ways in one sentence:** the setup does it, or the user does every step by hand. By
   hand: open `<temp>/vbkb-mail-setup`, go through `manual-setup.md` there with the user, in their
   language, then step 6. The setup: open the folder for the user (Windows `Invoke-Item`, Linux
   `xdg-open`) and ask them to double-click `mail_setup.cmd`; on Linux to run `sh mail_setup.sh` in
   a terminal in that folder. **Never start it yourself and never make the entry for Thunderbird
   yourself:** Thunderbird may not see an entry made by a program the AI agent started.
5. When it says it is finished: in Thunderbird "Add-ons and Themes", gear wheel, "Install Add-on
   From File…", the file `vbkb-mail.xpi` in the folder `vbkb-mail` of the user's profile. If
   nothing is saved yet, the settings page opens; the user checks the two folders, the setup file
   (`setup.json`) and the AI program there, filled in as far as they were found, and saves.
6. "Check", step 6. If `vbkb-mail` is not in your skill list afterwards, the user restarts the AI
   agent once.

## Check

`setup_state` is `written`. **opencode:** straight after writing (section "opencode", step 6),
without waiting for the user. **Claude Code:** after the restart, when the user says "continue
with the setup"; if the rules you see in this session have no "My configuration", Claude Code was
not fully closed: give its part in `assets/restart.md` once more. Otherwise, without the user's
help except where noted:

1. **Places:** the memory, every data source and every own folder can be read. List no names:
   `$null = Get-ChildItem -LiteralPath '<path>'` (Linux `ls '<path>' >/dev/null`); no error = readable.
2. **Scan machine**, in this order:
   - Does the AI still wait (step 11, "The AI waits")? If the numbers stand, go on there with "How
     much the AI starts with"; after a no go on there with "`vbkb check`". If not, leave its unknown keys in, and
     at the end say again what "Go on with step 12" says; `setup_state` stays `written`.
   - **`vbkb check`** is clean. If your rules say that folder names are not for you: ask the
     administrator to run it, and wait for the answer before you go on. What it reports is put
     right as in section "Scan machine", "The config": nothing without a yes.
   - `<memory>/Skills/_Template/setup.json` and `<memory>/Skills/_stand.txt` exist. If one is
     missing, do section "Publish" again; never write only the missing file.
   - Is continuous operation set up (Windows `Get-ScheduledTask -TaskName vbkb-service`, Linux
     `systemctl --user status vbkb-service`)? If not, step 11 is still open: do it now.
3. **Workstation with opencode:** read the files: `opencode.json(c)` in opencode's config folder
   has the memory's `Skills` in `skills`, and `AGENTS.md` there has "My configuration" with the
   real path (no `{{`). Then ask for the probe (step 5): the user's answer is the next message, and
   in it `vbkb-navigation` is in your own skill list, with its path in the memory, and your rules
   have "My configuration". If one of them is missing: is the memory reachable (opencode does not
   report a folder it cannot read)? Then give the part "opencode" of `assets/restart.md` as the
   last message; `setup_state` stays `written`, and "continue with the setup" checks again.
4. **Workstation with Claude Code:** the skills `vbkb-*` lie in `~/.claude/skills/`, each with
   `.vbkb-managed` (`vbkb-mail`, if it is there, without); `~/.claude/CLAUDE.md` has "My
   configuration" with the real path (no `{{`). Then recommend **auto mode** in two or three sentences,
   unless it is on already: Claude Code then checks most steps itself instead of asking before each,
   and vbkb can usually enter notes and contradictions without interrupting. It is right for normal office work;
   whoever has to approve every single step stays with asking. It lowers the number of questions, it is
   no guarantee. The user switches it on: in the desktop app with the mode selector under the message
   box, in the terminal with Shift+Tab. If it is not offered, their administrator can have turned it
   off. Never switch it on yourself, and do not wait for it: go on with step 5.
5. **Workstation, both:** one probe with the user: they name a case or a folder they know, and
   `vbkb-navigation` finds it, including the original in its data source.
6. **Mail assistant**, only on a workstation where `<home>` exists, the folder `vbkb-mail` in the
   user's profile. `<python>` is the line in `<home>/program/python.txt` (in PowerShell put `& ` in
   front):
   ```text
   "<python>" -I -X utf8 "<home>/program/helper" check
   ```
   `"settings": "saved"`: good. `missing` or `unreadable`: the user opens the settings of the
   add-on in Thunderbird and saves them. No `python.txt`, or the command does not start: section
   "Mail assistant" once more. This step never changes `setup_state`: vbkb works without the mail
   assistant.

Something fails: say in one sentence what and who can fix it; `setup_state` stays `written`. All
good: `setup_state: "done"`, and say in one sentence where the settings are. Scan machine with "also a
workstation" in `progress`, and the workstation has no `setup.json` yet: go on with section
"Workstation" at once, with its first question in the same message.

## Update

"Update vbkb", on the scan machine only, with the administrator. One command of the setup script
brings the code folder (a git clone) to the newest release, or to exactly one commit: it stops the
tasks, checks out, runs `uv sync --frozen` and the setup, and starts the tasks again. There is no
`vbkb update`. Never start it unasked.

| | Call, in the code folder |
|---|---|
| Windows | `powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Update [-Commit <sha>] [-Extra <name> …] [-DryRun]` |
| Linux | `./vbkb_setup.sh --update [--commit <sha>] [--extra <name> …] [--dry-run]` |

`-Commit` only when a commit is named to you. On exactly that commit already, the call still stops
the tasks, runs the setup and starts them again: for changed add-ons. Without `-Extra` the extras installed now stay; name
it only to change them, then all that are wanted.

1. **Trial first:** the call with `-DryRun`. It fetches from the remote and changes nothing else.
   Show in plain words where the code is, where it goes, which extras, and that vbkb stands still
   for some minutes. "Already on the target … nothing changed" or "Already newer": say so, done.
   "… setup would be renewed": the code stays, only the setup runs again; go on with 2.
2. **Wait for the yes.**
3. The same call without `-DryRun`. It takes minutes: give it no short time limit (at least
   30 minutes) and do not interrupt it.
4. "Updated to …" or "Setup renewed …": `vbkb check`, then "Publish the skills" (section above).

With several areas one call updates all of them, without `-Area` and `-Config`; if the setup fails
for one, the old state comes back for all. Afterwards `vbkb check <config>` and "Publish" for each.

| Output | What you do |
|---|---|
| "the code folder has changes of its own" | nothing was changed. Show the list, ask who changed the files. Never discard or stash them yourself. If vbkb also stands still, an update was probably killed during the checkout: say so; once the folder is clean again, `-Setup` (Linux `--setup`) switches the tasks on |
| "these tasks belong to another code folder" | nothing was changed. Ask which folder is the installation; only if this one is to take over, `-Setup` first |
| other "Update aborted, nothing changed" | show the reason; repeat once it is fixed |
| "vbkb still runs after …" | the code is unchanged. The administrator ends the named processes (Windows: Task Manager), then repeat. Never end them yourself |
| "Update aborted, the old state is back" | the step that failed is named: `vbkb check`, show the reason, repeat only once its cause is fixed |
| "Reason: interrupted" | someone pressed Ctrl+C: ask whether to repeat |
| "The way back failed too" | vbkb stands still, and repeating the call does not switch the tasks on. Fix the named reason, then go through the printed steps with the administrator (`-Setup` in them switches the tasks on), then `vbkb check` |
| "Task stays off as before" for all tasks, or "All tasks of vbkb are off" (Linux: "All timers …") | an earlier update was probably killed and left them off. Ask whether they are off on purpose; if not, `-Setup` (Linux `--setup`) switches them on, with the config and the time of the reconcile as before (`-Config`, `-ReconcileAt`). Before the setup run `uv sync --frozen` in the code folder with all extras in use (`--extra <name>` for each): the killed update may have left the packages half changed, no output shows it, and the setup installs none |

A version whose setup script has no `-Update` yet: `docs/setup-vbkb.md`, "Updating".

## Questions about a setting

"What does X mean?", "can I switch off Y?", "I want to set it up by hand": read the entry in the
config reference and the document it points to, explain it plainly with its default, and say how
to change it (`vbkb set …`). Whoever prefers to do it by hand opens the admin interface on the scan
machine: `vbkb admin` in a terminal shows every setting with its explanation in the browser, checks
what is entered and takes passwords too (`docs/ai/admin-interface.md`). Editing the JSON works as
well; after that, `vbkb check`.

**The structure of the dossier** (`dossier.page`, `dossier.header_fields`, `dossier.value_lists`):
a change can make the AI write parts of all finished dossiers anew, and that uses AI quota. So
before every change there, and before an order in `dossier.refill`:

1. Preview, with the value complete in a file: `vbkb set <key> --value-file <file> --preview`. It
   writes nothing and needs no `--reason`.
2. Show the administrator the output and say in plain words what it means for the finished
   dossiers: what the AI writes anew (until it gets there, the text so far stays; where it no
   longer fits the structure, the page says "not captured yet"), what works without
   AI, and what stays as it is. "Nothing changes for finished dossiers" is worth a sentence too.
   If it says that the structure is not valid yet, show the reasons: until it is valid, no project page is rebuilt. If the change needs several keys, preview each one before its
   own `vbkb set`; the preview compares with what is set now.
3. Only on a yes the same call with `--reason "…"` instead of `--preview`. It enters the orders to
   fill anew in `dossier.refill` by itself and names them.
4. What stays can be filled anew too: `vbkb set` prints the finished value for `dossier.refill`. Set
   it only if the administrator wants that; it uses AI quota as well.

In the admin interface, the page "Dossier" has an editor for the structure, with templates; it shows
the same consequences. Whoever changes the structure directly in the JSON gets no preview and no
orders.

## Energy saving mode

On the scan machine there are two modes, and they are one setting, `times.rest_days` (a rest day
counts as quiet window all day; `rules/time_rule.py`):

| Mode | `times.rest_days` | What happens |
|---|---|---|
| **Continuous operation** (default) | `[5, 6]` | New and changed cases are read around the clock. The heavy AI work (first fills, archived cases, maintenance) and the complete sweep wait for the quiet window (`times.quiet_window_start`/`_end`, default 22 to 6) and the weekend. The computer stays on. |
| **Energy saving mode** | `[0, 1, 2, 3, 4, 5, 6]` | Every day is a rest day: vbkb works everything off as soon as the computer is awake, and the computer may sleep in between; vbkb wakes it at set times. What still holds the AI work back is the budget or the subscription and, if set, hours of their own for archived cases (`times.legacy_window_start`/`_end`). |

All seven days = energy saving mode; anything else = continuous operation. "Which mode am I in?":
`vbkb value times.rest_days`.

**Waking** happens only in energy saving mode, at three intervals in hours; `0` = never wake then:

| Setting | Default | When |
|---|---|---|
| `times.wake_every_h` | 2 | working days, from `times.wake_window_start` (8) until before `times.wake_window_end` (20) |
| `times.wake_free_day_every_h` | 2 | the free days in `times.legacy_rest_days` (Saturday and Sunday), same hours |
| `times.wake_night_every_h` | 6 | every night, in the hours of their own for archived cases, without them in the quiet window |

`vbkb wake-times` shows the times this gives for each weekday, or why there are none. The operating
system does the waking and learns the times only from the setup: **after every change of the mode or
of a setting behind the wake times, run the setup again**, otherwise the old plan wakes the
computer. vbkb keeps the computer awake while it works and for `times.afterglow_min` minutes after
an answer; it never sends it to sleep. That is the idle setting of the system: without one, the
computer stays awake after waking.

**"Switch to energy saving mode":**

1. Ask whether vbkb may wake the computer, as in "First run" (step 11 of the scan part).
2. Say in one sentence each: with a Claude subscription the scan machine now works during the
   day, in the same windows the people use themselves; with a very large stock and a lot of new
   files every day, continuous operation stays the better choice.
3. Write all seven days into `times.rest_days` (section "Scan machine", "The config": a file and
   `--value-file`). Then the wake settings: read the three intervals with `vbkb value`; no waking =
   all three `0`; waking = the values agreed on, else the defaults, also in place of a `0` from an
   earlier "no". Then `vbkb check`, and read out `vbkb wake-times`.
4. The administrator runs the setup again in a terminal, as in "First run" ("Start continuous
   operation"), with the config and the time of the reconcile if they were set (`-Config`,
   `-ReconcileAt`; Linux `--config`, `--reconcile-at`).
5. Read its output:
   - **Windows**, only with wake times: "Check of the wake timers" says whether Windows may wake the
     computer. "off", "important wake timers only" or "not readable": name the place in the power
     options it prints; the administrator sets it to Enable, not you. "Modern Standby (S0)": say
     that waking is not certain there; the start page shows whether it worked.
   - **Linux:** "This computer cannot be woken by vbkb": the right to wake or a suitable clock is
     missing. Everything else runs, and vbkb carries on whenever the computer is awake.
   - "Wake plan unknown" or "wake plan is unknown": `vbkb check`, put it right, run the setup again.
   - **Always:** ask whether the system puts the computer to sleep when it is idle. If not, the
     administrator switches that on, not you (Linux: power settings of the desktop, or `IdleAction`
     in `logind.conf`; Windows: power options); otherwise it stays awake. Recommend no idle time.

**"Switch to continuous operation":** ask which days are rest days (proposal `[5, 6]`, Saturday
and Sunday), write them into `times.rest_days` as above, `vbkb check`, then the administrator runs
the setup again as in step 4 above: it takes the waking out. Under Windows vbkb then keeps the
computer awake all the time; under Linux only while it works and shortly after, so the
administrator switches off the automatic sleep there.

## A data source added later

"Take in the offers folder too", on the scan machine, after the setup:

1. Steps 4 to 6 of the scan part for the new source: names, ask whether dossiers or search
   only, locks, proposal, structure check. The service reads a new source in by itself as soon as it
   is in the config, so do step 6 on a copy: copy `config.json` into the work folder and add
   `--config <copy>` to every `vbkb value`, `vbkb set` and `vbkb structure` (the check:
   `vbkb check <copy>`). If the copy names a `base`, edit it there by hand (`vbkb set` does not know it), in
   the copy only, to the full path of `shared.json`, with `/`.
   Only when the findings are settled and the overview is confirmed, set the
   same values in the real config, in the order of "Write" in step 6; `vbkb check`. `vbkb permissions`
   takes the copy too, instead of the real config, never both. After a no to
   "Names" the administrator does all of this, on the copy and in the real config ("Values with a
   name"). If the answer differs from the one before, write the rules block again (step 10).
   The first source with cases: before that also step 8, afterwards the test case of step 11. The
   first one for search only: afterwards the test folder of step 11.
2. The new entry with `purpose` and its path into `sources` of the scan machine's `setup.json`.
   For a further area not there, only into the template of its memory (3).
3. Publish (section above): it writes the template anew, now with the new source.
4. Say: "Every workstation needs the path of the new source: there say 'set up this workstation'
   once more; it asks only for the new source." Without it, `vbkb-navigation` on a workstation
   finds the dossiers of the new source but not their originals.

## The report of the permissions check

"Go through the permissions report", or step 6 above. What is compared, every result and every reason:
`docs/ai/reconcile.md`, "Permissions check"; read it before you explain anything.

- **You never change permissions**, neither on the server nor on this computer. Write no script for
  it unless asked, and never run one. The check answers for the account it runs under: it must be the scan
  user. You explain, the administrator decides and does it. Then run the check again.
- **Violation:** say in one sentence who gets at what. For a subfolder with narrower permissions name the
  four ways out: exclude it; take the scan user's read permission there; share the memory only with those
  who may open everything; a main folder of its own with an area of its own. Of these you set only
  the exclusion, on a yes. Nothing is read in while a violation is open that the administrator has not
  expressly accepted: what has been read stays in the memory.
- **Not checkable:** no error and no all-clear. Say why, and how the administrator looks it up on the file
  server or NAS (table in `reconcile.md`). Try nothing out on that system yourself.
- **"The permissions change here":** the memory did not exist yet. Go through the folders: does each belong
  in this memory? Then create the memory folder and run it again.
- **Old content:** the check compares permissions only. It does not see what a memory has already read from
  a folder that is locked or moved by now. Removing it: "A protected area", no. 2.
- **Nothing found** is no proof; never say "safe". Proof is a user who does not belong there and cannot open
  folder and memory.

## A protected area

"Set up a protected area", "accounting gets its own memory": a further memory on this scan machine that
the others do not see. The guide is `docs/setup-vbkb.md`, "Setting up a protected area" (German:
`setup-vbkb.de.md`, Spanish: `setup-vbkb.es.md`), the technique `docs/ai/service.md`, "Areas". One area at
a time, with the administrator, and every command as the scan user, the setup too:

1. **Does it fit?** The department needs a main folder of its own. A locked folder inside a shared drive is
   not turned into an area: say so, and that its content has to move first. Say too that whoever is
   administrator on this computer sees every area.
2. **Clean the memory for all first**, if there is one, before a folder is created or a document moved.
   Neither locking nor moving removes the dossiers there.
   - **Lock**, on a yes, in the config of that memory (`storage.blocklist`, step 5 of "Scan machine"): the
     place where the documents lie today, or lay if they have moved already, and the new main folder if it
     will lie in one of its drives. If the folder is itself a volume there, do not take it out yet: the
     sweep would clean up nothing. If its source has **only this volume**, set `exclude` of the source to
     `**`. If it has others, `**` would empty those too: lock each first-level folder of this volume instead
     (a folder of the same name on another volume of the source is locked with it). Take the volume out of
     `machine.volumes` only after the deleting; locked folder by folder, its folder of loose files in the
     memory stays and is deleted last, on a yes too.
   - **Sweep:** `vbkb run --sweep` with that config, or wait for the night; done only at "Sweep fertig" (its text
     follows the language). It removes the full texts and the search-only folders itself.
   - **Show** the dossiers that are left, with their paths: `excluded:` in the head of `_Project.md`, and the
     dossier of a case of which only a subfolder is locked (no mark, but the AI may have written from
     it; deleted, it is made anew without that folder, which costs AI budget). `_Parts`, parties and
     notes are still in them. For a case with a locked subfolder the list also has its files in
     `_Requests/findings` and `_Requests/findings/_done`: they hold values from the documents, and their
     names begin with the dossier ID (`dossier_id` in `_Parts/key.json`; read it before the dossier goes).
     After a no to "Names" the administrator looks for them.
   - **Delete nothing without an express yes of the administrator** to exactly this list; better, they delete
     the dossier folders themselves. Ask before which notes they want to keep.
   - **Look:** search the whole memory folder, file contents too, for the name of one of these cases and for a
     word that stands only in a document of this area. The word must not be found anywhere. The name can
     remain in `Web/Activity.html` (30 days), `Web/Reconcile/`, under `_Requests` and as a reference in
     another dossier; name the places, the administrator decides. With `machine.exchange` set, that folder
     stands in place of `_Requests`. Under Windows search with the prefix `\\?\` (share: `\\?\UNC\server\share\…`),
     otherwise files with long paths are missing. Mention recycle bin, previous versions and backups of the
     server, and that texts and names also remain on this computer, in the work and log folder and in the
     session records of the AI agent: only the scan user may open those. Go on only when no content is left.
3. **Folders.** Propose the protected share the department already has: a new folder for the memory in it, beside
   the documents. No new network drive, nothing to copy; the whole share is the volume, vbkb skips its own
   memory (how it recognizes it: scan machine, step 2; recycle bin of a NAS: step 5).
   Recommend hiding this folder (Windows: attribute "Hidden", this folder only), so that nobody deletes it by accident, and say that this is no protection. Another place is fine too if only the same people
   can open it. Work folder, log folder, config folder and `machine.secrets_file` are new ones for this area,
   local, for the scan user only; the check does not look at the last two. The administrator creates them
   and sets all permissions.
4. **Config.** The folder `<parent>/_Config/<area>/` must exist; the first `vbkb set` writes its
   `config.json` (`vbkb set machine.memory <path> --reason "new area" --config <file>`; a value that is the
   default anyway, such as `language en`, writes nothing), before that `vbkb admin` refuses.
   From here on **every** command names it: `--config <file>`, only `vbkb check <file>` without the
   switch. Without it you change the first area. Steps 1 to 8 of "Scan machine" with this config; never copy
   the config of another area: its allowlist, secrets file and mailbox would come along. What is to be
   the same everywhere goes into the shared file first ("Settings shared by several areas"); then ask only
   for what is left.
5. **Checks**, as in step 6: `vbkb permissions` with the configs of **all** areas, `vbkb check`,
   `vbkb structure`.
6. **Setup**, by the administrator, once the violations are settled and what was not checkable has been
   looked up. Step 11 of "Scan machine" applies
   here too (one case read as a test, the AI waits), only the call is another one:
   `powershell -NoProfile -ExecutionPolicy Bypass -File .\vbkb_setup.ps1 -Setup -Area <name> -Config <file>`,
   Linux `./vbkb_setup.sh --setup --area <name> --config <file>` (name: letters without umlauts, digits,
   `_`, `-`). As long as the AI waits here, `setup_state` in `setup.json` is `"written"` and `progress`
   names the area and the path of its config: only so does "continue with the setup" find it.
   "Check" is then for this area: its config, its memory, its task `vbkb-service-<name>`. Reading in starts at once. If the script says that the tasks use another config, or that another area already uses this one, stop and
   show it.
7. **Publish** into this memory; its template names only the sources of this area. `setup.json` of the scan
   machine stays that of the first area. The skills work with one memory per workstation so far.
8. **Final test**, all three by people: somebody who does not belong there cannot open folder nor memory;
   a search in the memory for all, and its AI agent, find no content of a case of this area; whoever
   is not on the list gets no answer by mail or Telegram.

Mail and Telegram are off in a new area. If wanted: a bot, a mailbox, a secrets file and a
`telegram.whitelist` / `mail.whitelist` of its own, because on the road only the list decides. If a memory
for all has `mobile_upload`, propose `mobile_upload.blocked_folders` `false` there.

Take an area out: `-Remove -Area <name>` (Linux `--remove --area <name>`), only when asked; its folders and
its config stay.

## Settings shared by several areas

"Change this for both", "keep the areas in step", "compare the two configs", and with every second area:
what is to be the same everywhere stands once, in `<parent>/_Config/shared.json`. Each area names it in
its `config.json` with `"base": "../shared.json"`. A value of the area's own wins over the shared one;
sections are mixed key by key, lists are replaced as a whole. With one area there is no shared file.

| | Settings |
|---|---|
| **Shared, without asking** | `times.*` (continuous operation or energy saving, quiet window, holidays, waking: it is one computer), paths of the programs and `machine.worker`, `language`, `company.name`, `features.alert.smtp.*`, limits for reading (`read.ocr_*`, `read.*_max_*`, `read.deadline_*`), `features.archives.*`, `structure.*`, `permissions.*` |
| **Ask the administrator**, one question each | the **dossier** (`dossier.*`, `features.facts.*`, `features.parties.*`, `company.tag`; only as a whole); the **rules for reading** (the lists under `read.*`); **AI** provider and model (`ai.connector` and `ai.quota`, always together, then the connector's own keys: may the protected documents go to the same provider?); the **AI budget** (`quota_budget.*` or `quota_brake.*`; it counts per area, so two areas can use twice the amount) |
| **Never shared** | memory, volumes, work and log folder, `machine.log_archive`, `machine.exchange`, `machine.secrets_file`; `storage.*`; `features.addons`, mail and Telegram with their allowlists; `features.alert.recipient`; `company.page_title`; `supplement.*` (learned terms can hold confidential names) |

A key in none of the rows stays with the area. If a shared value would name a case, a person or a
confidential folder, it stays with the area too.

**Move settings there**, on a yes to the list of keys:

1. Write down what applies now: `vbkb value <key> --config <file>` for every key, in every area that exists.
   Copy each `config.json` to a file beside it.
2. Here, and only here, you edit the JSON of a real config itself: `vbkb set` does not know `base`, cannot take a key out,
   and would take a dossier structure moved into an empty file for a change and have all finished
   dossiers written anew, at the cost of AI quota. First write `shared.json` complete, with the values as
   they stand in the `config.json`, never from `vbkb value`: it mixes the learned terms (`supplement.*`)
   into the lists under `read.*`. Then in one go the `config.json` with `base` and without the moved keys.
   After a no to "Names" the administrator does it.
3. `dossier.page`, `dossier.header_fields`, `dossier.value_lists` and **`dossier.refill`** move together. An area
   that keeps a `dossier.refill` of its own misses every later order from the shared file, without a
   message: its finished dossiers stay as they were.
4. Compare: every key from 1 has the same value as before, in every area. Then `vbkb check <file>` for each.
   If one differs, put the copies back and say so.

`shared.json` is for the scan user only, like the configs. The backups of the admin interface do not hold
it, since it lies in another folder: copy it before a change.

**Change a setting**

- **For all:** `vbkb set <key> <value> --reason "…" --config <parent>/_Config/shared.json`. Read a list
  before with this `--config` too, never with that of an area: its learned terms would come along. That the check then
  misses memory, work and log folder is right for this file. For the dossier the preview first, as in
  "Questions about a setting". Afterwards `vbkb value <key> --config <file>` in
  **every** area: where the old value still shows, the area has one of its own. Name it and ask whether it is
  to go. After a change to the structure compare `dossier.refill` too: an area that follows the shared
  structure but has a list of its own lacks the new orders, and its finished dossiers would stay as they were. Add them to its list with the same
  `mark`, in place of an older one for the same `part` (`vbkb set dossier.refill --value-file <file>
  --reason "…" --config <config of the area>`).
- **For one area:** the same with its `config.json`; from then on it no longer follows the shared value, say
  so. `vbkb admin` always saves into the config of the area, too.
- `times.rest_days`, `times.quiet_window_*`, `times.wake_*` and `times.legacy_*` need the setup again, for
  **each** area with its name and config.
- **Not clear which is meant?** Ask: for all areas or only for this one?

**Compare:** read the values of both with `vbkb value` and show three groups: shared, the same but entered
twice, different. Propose the second group for the shared file; for the third ask whether it is meant to
differ. Move nothing by yourself.

## From search only to dossiers

"We want dossiers for the projects drive after all", on the scan machine. The drive leaves the
search-only source and gets a source of its own with cases. Say first what it costs: vbkb reads
every folder of the drive anew, and with AI every case is prepared from scratch, out of the budget
or the subscription, the running cases first. Not sure how the dossiers should look: first the trial
copy (below).

1. **Switch.** "A data source added later", all four steps, with this drive as the new source:
   structure check on a copy of the config, step 8, one case as a test (step 11). What differs:
   - The new source gets a `type` of its own; path and `name` of the drive stay.
   - Copy the locks (`storage.blocklist`, `exclude`) for the new type too, before `machine.volumes`:
     they hang on the type. Leave the old ones: they hold for every drive of that source. Take one
     out only if `vbkb check` says that it matches nothing, and on a yes. If the search-only source
     has no drive left, it goes out last, with its locks.
   - In `setup.json` (a further area: in the template of its memory) the new entry replaces the old one of this drive.
2. **Wait until the dossiers are there:** at least two nights, and `<memory>/<new type>` holds as many
   as the overview "How you file" counted. Until then the old entries stay: the search still needs them.
   If this drive was the first of the search-only source, the folders of the next one lose the drive
   name in front; the entries under the old names go by themselves in these nights.
3. **Clean up**, or the search finds every document twice, once in an old state. vbkb does not do
   it, and you cannot count on a report: the night report names the old entries (NL-20) only in some
   cases, never once the search-only source is gone.
   - Which ones: all files in `manifests` in the work folder (`machine.work_dir`) whose **first line**
     has `"dossier": null`, the old `type` and a `folder_path` on this drive. The new dossiers have
     files there too; `dossier` is filled in, they stay. Folders that are still only searchable
     (`without_number: "general"`) go as well and are read again the next night, without AI.
   - Name the number and the folders, and say that what somebody wrote into them goes too. Only on
     a yes delete, for each one, the folder `<memory>/<old type>/<folder_name>` and its file in
     `manifests`. Nothing on the server.
   - After a no to "Names" the administrator does the clean-up alone: these lines hold names.

**Trial copy: work out the dossiers on a small scale.** For whoever is unsure how the dossiers should
look, before the first setup or before a switch: a folder with the folder structure of the company
and only a few real cases in it, with a config and a memory of its own. The original stays
as it is.

1. **Create it**, the administrator or you on their yes (after a no to "Names" only the
   administrator), after the questions "Names", "Which" and "Locks" (steps 4 and 5): a folder
   on this computer outside the memory and the data sources, proposal `<parent>\Trial`. First the
   folders without files, without the locked ones, in PowerShell: `robocopy "<drive>"
   "<parent>\Trial\files" /E /XF * /XJ /XD "<drive>\<locked folder>" … /R:1 /W:1 /NFL /NDL` (exit code
   below 8: good; 8: a folder was not readable, lock it or get access; Linux `rsync -a
   -f'- /<locked folder>/' -f'+ */' -f'- *' "<drive>/" "<parent>/Trial/files/"`). For a whole drive
   write the locked folder with one backslash, `/XD "P:\Payroll"`: with two, robocopy copies it
   without a word. Before you go on, check that no locked folder is in `Trial\files`. Then
   three to five cases the administrator names, with their files, again without locked folders. Copying is all: open none of them.
2. **Its own config**, `<parent>\Trial\config.json`: `machine.memory`, `machine.work_dir` and
   `machine.log_folder` in folders of their own below `Trial`, `machine.exchange` empty,
   `machine.volumes` on `Trial\files`. Every command gets `--config <this file>`
   (`vbkb check <this file>`). The copy of the config in "A data source added later" is something
   else: it names the real memory and is only for checking, never read in with it.
3. **Work it out:** steps 1, 6, 7 and 8, then `vbkb run --sweep` until it has ended: it reads
   everything (broken off, the same command goes on). There is no continuous operation here, and a
   request ("One case as a test") is not served. Instead set, only in this config, `times.rest_days`
   to all seven days and `times.active_days` to `36500` (`vbkb set` then asks to run the setup again:
   not for a copy, it would point the tasks of the real company at it): then `vbkb ai-run --once` prepares the few
   cases with documents at any hour; run it until "Not prepared yet …" is gone from their
   `_Project.md`; if it stays, read `vbkb ai-run --quota-report` as in step 11. The AI costs as
   usual, and the budget of the real config does not count it. Change patterns, collection folders
   and the structure of the dossier until the administrator likes the result.
4. **Then the real files:** set the settled values in the real config, with the real paths, and do
   the structure check (step 6) there again: the copy shows neither loose files nor what is in the other
   cases. The administrator deletes `Trial` when it is no longer needed.
