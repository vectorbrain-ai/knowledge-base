# Example companies

Invented companies with documents, settings and a finished memory, to look at and try out on this
computer. A person sees at once: these settings make this result. Later the settings can be the
start for the own company. Nothing of it touches the file server or the real memory: each company
is one folder, there is no scheduled task and no continuous operation, and deleting the folder
removes everything.

It needs the code folder of vbkb (`<code_dir>`) and the internet. On a computer that is only a
workstation there is no code folder: say in one sentence that the examples are on the scan machine.

`<python>` below is `uv run --no-project --python 3.14 python -X utf8`, `<script>` is `example_company.py` beside
this file. `<example>` is the folder of one company.

**This conversation is not in the folder of the example.** There the person looks and asks; changing
settings (part 3) and starting with their own data (part 4) is done here. If you were started in such
a folder (its `README.md` and `config.json` lie side by side), say so and let the person start you elsewhere.

**A no to "Names" holds for the real company only.** The example is invented: read and set everything there
yourself. The folder `Examples` beside the code folder you may list at any time, also before the question
about names. For the real config it stays as the skill says ("Values with a name"): then the administrator runs
`vbkb check` and `vbkb set` themselves, and you do not open the real `config.json`.

## 1. Choose

`<python> <script> list <language> --code "<code_dir>"` prints the companies in the language of the
person (`de`, `en`, `es` …). If it fails, say its sentence in the language of the person and go on
with their own folders; a missing example never holds up the setup.

Show **all** companies it prints in one message, each with `title`, `filing` and its `tree` as a code
block, numbered. Ask: "Which filing is most like yours?" and add that the trade does not matter: an
electrician may well recognize their folders in the refrigeration company. They can have one or all. If there
is only one, show it the same way and ask whether you shall fetch it.
Name only what the list prints, never a company from memory.

## 2. Fetch and show

1. Say where it goes and how big it is (`size`): `<folder above the code folder>/Examples/<name>`,
   `<name>` a short name of the company in the language of the person, with its accents. Another place is fine, but
   never the file server, the memory or the code folder. Go on after a yes.
2. `<python> <script> get "<file>" "<example>" --code "<code_dir>"`. Never unpack a package by hand:
   paths and times would be wrong, and the program would read everything again. If the folder is
   there already, the company was fetched before: use it, or take another name for a fresh one. A
   folder ending in `.part` is a broken attempt, never use it; the person may delete it.
3. `vbkb check "<example>/config.json"`. Exit code 1 with only a program missing is fine here: a program it misses (text recognition) is not needed for
   looking; it is needed before the first change that reads documents anew.
4. Open `<example>/memory/Web/index.html` in the browser. Read `<example>/README.md` and tell the person
   in a few sentences how this company files, what to look at first, and which settings make the
   result, one plain sentence each. Use the word of the README for a dossier (German "Akte") from here on.
5. **Questions:** the person starts the AI agent **in the folder `<example>`** (its `CLAUDE.md` or
   `AGENTS.md` names this memory) and asks there. In this conversation you do not answer questions
   about its cases. **Switching** between companies, or back to the real one, is starting the AI
   agent in the other folder.

**Tell the person how to come back**, as the last thing and written out in full, because during the first
setup a new conversation knows neither this skill nor what was settled: start the AI agent outside the folder of
the example and say

> Run the skill in the folder `<code_dir>/skills/vbkb-setup`: I want to start with my own data.

In the language of the person; to try out a setting the end is "I want to change a setting of the example
company." Say too that they can just as well go on in this conversation, and ask which they would like.

## 3. Try out settings

Only in `<example>/config.json`; there is no continuous operation, and a request is not served.

- **Before the first change** say which file you change, with its full path. Every `vbkb` command gets
  `--config "<example>/config.json"` (`vbkb check "<example>/config.json"`). A command without it changes
  the real company: read the command once more before you run it.
- Say before each change what it sets off, and wait for a yes: shown differently or read again (both only after
  `vbkb run --sweep`, free; then reload the page), or written anew by the AI. For the structure of the dossier the preview says it (section
  "Questions about a setting").
- **The AI is off in the example.** Only when a change needs it, ask whether it shall run and say that it
  costs quota or money. On a yes: `vbkb ai-agent --config "<example>/config.json"` (the person runs it, it
  asks questions), `times.rest_days` to all seven days and `times.active_days` to `36500` in this config, then
  `vbkb ai-run --once --config "<example>/config.json"` until there is nothing left to do.
  `vbkb set times.rest_days` asks to run the setup again: **not here**. Never run `vbkb_setup` for an
  example, it would point the tasks of the real company at it.
- `machine.tesseract` with `machine.tessdata` (first the second, else the check complains about the language)
  and the other programs, if they are not on `PATH`: take them from the real config if there is one, else ask.
- "different folder than remembered — assigning via the keys" in the first run is normal: the folders are new
  on this computer, the dossiers are found again.

## 4. Start with the own data

"I want to start with my own data and take over the settings." The example is not turned into the real
company: its dossiers would stay among the real ones. The real company gets its own config in the usual
place, and only values go across.

| Take over, after a yes | Only as a proposal | Ask anew | Never |
|---|---|---|---|
| `dossier.*` without `dossier.refill`, `read.*`, `features.facts.keywords`, `features.sidecar.*`, `features.parties.*`, `features.quote_search.*` | `storage.sources` (type, `number_pattern`, `collection_folder`, `without_number`) | `company.*`, `machine.*`, locks and `exclude`, `ai.*`, `times.*` | `dossier.refill`, `features.facts.hints` (they speak of the example by name), paths, name or tag of the example, its documents and dossiers |

**Two kinds of values never go across as they stand**, and `vbkb check` does not notice it:
- **Case types.** `features.quote_search.from`/`.to` and `type` in `dossier.required_facts` name the types of
  the example. Put in the types of the real `storage.sources`; without a counterpart leave the entry out.
- **Files.** `features.parties.template` is a path into the example: copy the file into the config folder of the
  company, read it through with the person (it says who belongs on the list) and set the new path.

1. Which example? The one named, else what lies in `Examples` beside the code folder; several: ask. Then go
   through the scan part of the skill as always, from step 0 on; this is the scan machine; ask only
   whether people also work on this computer ("also a workstation", section "Machine type" of the skill).
   Before step 9 there is no `setup.json`: whether a setup was begun shows `vbkb value machine.memory`. The command
   prints defaults too, and a default is no answer: name what is set in one sentence, and ask the rest. Never read
   `storage.sources` or `storage.blocklist`, nor open the real `config.json`, before the question about names is
   answered (again).
2. **Step 6, sources:** compare the folders of the company with those of the example and say the difference
   plainly: "In the example every client has one folder per order below it. With you there is the year in
   between. Shall I set it like that?" After a no to "Names" compare with what the administrator
   describes. A pattern of the example that fits by chance is no proof: the structure check decides.
3. **Steps 7 and 8:** ask about features only as far as the example does not bring them. Instead of a template propose the values of the first column. Read
   them from `<example>/config.json`, so that changes the person made there come along, and show them as a
   short list in plain words. Also without AI: say then that structure and filter take effect only with it.
   **Another trade:** fields, value lists, keywords and the filter text of the example speak of its trade. Name what
   does not fit (refrigerant and filling quantity for an electrician), propose what takes its place from the folder
   names of the company, and take over the adapted version. Look through the `instruction` texts in `dossier.page`
   too, they give examples from the trade. `read.core_documents` and the other word lists: compare with the file names of
   the company, as step 8 says. **Read out in short what `<example>/notes.json` says**, above all on data
   protection and on folders with calculations. Then set each one in the **real** config, `vbkb set <key> …`
   without `--config`. `dossier.value_lists`, `dossier.header_fields` and `dossier.page` belong together: in between
   the check may complain, it counts after the last of the three.
4. **The real company already has values of its own there** (set up earlier, or finished dossiers): show what differs, key by key, and ask for each one; nothing is
   replaced unasked. With finished dossiers the preview comes first.
5. **Check:** no value of the real config holds the path, the name or the tag of the example
   (`company.name`, `company.tag` in `<example>/config.json`).
6. `<example>/.claude/skills/` holds a small skill with what is special about the filing of the example. If the
   own filing has something like that, offer to write one for the company in the same way, with its own rules
   and names; it goes into `<memory>/Skills` like the others.

A single setting later ("take over the section on deadlines too") goes the same way. There is no link
between the two configs.

## 5. Clean up

The person deletes the folder `<example>` when they no longer need it; name it with its full path. Nothing
else has to be undone.
