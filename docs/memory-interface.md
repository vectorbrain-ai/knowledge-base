# Memory interface

The scan machine knows nothing about the AI or the tools at the workstations. It writes fixed
places and formats into the memory (`machine.memory`), and it reads a few places that people or
tools write. That is the whole interface: build your own monitoring, sync or workstation assistant
against what is listed here.

All names in the memory are fixed and English, whatever `language` is set to. Only the texts
inside the files follow the language file. Paths below are relative to the memory.

## Rules for every file

- **Encoding:** UTF-8 without BOM, LF line endings. JSON is indented by 2 and keeps non-ASCII
  characters as they are.
- **Atomic writes:** the scan machine writes `<name>.<pid>.tmp` in the same folder and then
  replaces the target. A reader never sees half a file. Ignore `*.tmp` files.
- **Only on change:** most files are rewritten only when their content changes. `_pulse.json` and
  `Web/_state.js` are the exceptions; they are rewritten on every tick.
- **Times:** local time without zone, `YYYY-MM-DDTHH:MM:SS`, unless a format below says otherwise.
- **Names starting with `_`** belong to the scan machine. Do not create files with such names
  yourself, except where this page says so.

## What lies where

| Path | Written by | Read by | Section |
|---|---|---|---|
| `_Requests/` | workstations | scan machine | [Inbox](#inbox) |
| `_Requests/_pulse.json` | scan machine, every tick | monitoring, workstations | [Pulse](#pulse) |
| `_Requests/_notices/` | scan machine, add-ons | workstations | [Notice board](#notice-board) |
| `<dossier folder>/<case>/` | scan machine and people | everyone | [Case folders](#case-folders) |
| `_Dossier_Structure.json` | scan machine | the AI at the workstation | [Dossier structure](#dossier-structure) |
| `_Folder_Directory.txt` | scan machine, in each sweep before reading | search and mail assistant at the workstation | [Folder directory](#folder-directory) |
| `_Customization.md` | scan machine | people and the AI at the workstation | [Customization](#customization) |
| `Web/` | scan machine | browsers | [Web folder](#web-folder) |
| `Knowledge-Base-Docs/` | `vbkb docs` | people and AIs | copy of `docs/` from the code; the docs of an add-on module under `addons/<module>/` |
| `Skills/` | your skills distributor | workstations | [Skills distributor](#skills-distributor); not touched by the scan machine |

`machine.exchange` moves the inbox (with pulse and notice board) to another full path.
`dossier.web_folder` renames `Web`. The dossier folder of a case type is
`storage.sources[].dossier_folder`, or the type itself if empty.

Not in the memory, and not part of the interface: the config folder, the work folder
(`machine.work_dir`), the ledger and logs (`machine.log_folder`), and everything the scan machine
needs only for itself, such as its delivered config and its own skills. Those stay local on the
scan machine. What the memory shows of the config is [`_Customization.md`](#customization).

There are no fault files. Faults show up in `_pulse.json` (`faults`, `failed`), in
`Web/_state.js` (`incident`), in the reconcile reports and as notice-board entries of kind
`stoerung`.

## Inbox

`_Requests/` takes requests and [findings](#findings) from the workstations. One request is one JSON
file:

| File | Request |
|---|---|
| `_Requests/<case>.json` | deep scan: read this case or free folder now, before all others |
| `_Requests/hub/<case>.json` | dossier: build or refresh the case page now |

```json
{
  "case": "P-2026-014",
  "computer": "WS-01",
  "time": "2026-12-17T09:30:00+01:00",
  "identifier": "WS-01_jsmith"
}
```

- `case` is the case number, the folder name or the dossier ID. It is the only required key.
- `computer` is shown in the ledger as the one who asked.
- `time` is ISO 8601, with or without zone. The oldest request goes first, and requests without
  `time` go before all others.
- `identifier` names the requester's subfolder on the notice board and must match
  `^[A-Za-z0-9_.-]{1,80}$`. Without it, the requester gets no notice.
- Other keys are ignored and stay in the file. The skill `vbkb-deep-scan` puts `before` there, the
  "As of" time of `_Document_Index.md` before the request: if it is still the same once the request
  lies in `_done/`, the reading failed.

The scan machine reads only `*.json` files whose names do not start with `_`, using
`utf-8-sig`, so a BOM is accepted. A file that is not valid JSON counts as a request for the case
named like the file. Write the file atomically, under a temporary name followed by a rename. Once
the result is there, the scan machine moves the request to `_done/<case>_<YYYYmmdd_HHMMSS_ffffff>.json`
in the same folder. There is no answer file. The answer is the changed case folder plus a
notice-board entry.

### Findings

A workstation hands in contradictions and unclear places of a case as
`_Requests/findings/<dossier_id>_<6 hex digits>.json`, one or many per file:

```json
{
  "dossier_id": "0123456789ab",
  "computer": "WS-01",
  "time": "2026-12-17T09:30:00",
  "findings": [
    {
      "id": "a3f9c1",
      "kind": "contradiction",
      "subject": "Delivery date",
      "places": [
        {"rel_path": "Order/Order.pdf", "value": "2026-03-14"},
        {"rel_path": "Mail/Confirmation.msg", "value": "2026-03-21"}
      ],
      "what": "The confirmation names a later delivery date than the order.",
      "filter": {"show": true, "reason": "Dates always count.", "checksum": "…"}
    }
  ]
}
```

- `dossier_id` stands in `_Parts/key.json` of the case. The file name must begin with it.
- `id` is six random characters of `0-9a-f`, at least one of them a letter: digits alone could be a
  case number. With it the finding can be settled in `_Notes.md` at once.
- `kind` is `contradiction` with two places or `unclear` with one. Each place needs `rel_path`, the
  path of the document in the case, and `value` as text, both not empty.
- `filter` is optional: the judgement by the filter text of the company. It counts only with the
  current `filter_checksum` from [`_Dossier_Structure.json`](#dossier-structure).
- `computer` becomes `found_by`, the day of `time` becomes `found_on` (without `time` today).

Write the file atomically; names starting with `_` or `.` are ignored. The scan machine enters the
findings into `_Parts/findings.json` at the latest in its next round (while it reads case folders,
already between two of them) and moves the file to
`findings/_done/<name>_<YYYYmmdd_HHMMSS_ffffff>.json`. While the case folder is locked or cannot be
read, the file stays and is tried again later. An unusable finding is left out, and an unusable file, or
one for an unknown or excluded case, goes to `_done/` as well; only the log says so.

**Recognition:** a finding counts as already there if an entry has the same `kind`, the same
`subject`, the same values, and at least one document in common (same `rel_path` or same checksum).
Upper and lower case do not matter, and certain dates and euro amounts are compared in a uniform
notation (`14.03.2026` is `2026-03-14`). Then no second entry arises: the new `id` goes to `also`, a
`filter` brought along replaces the old one, and `resolved` becomes `null`. A line in `_Notes.md`
that settled the entry still applies. A subject worded differently makes a new entry. An `id` that
another entry already has is not used; a new entry then gets one from the scan machine.

## Pulse

`_Requests/_pulse.json` is rewritten on every tick (`times.tick_s`), also while a long case is being
read. If it is older than `alarm_min` minutes, the scan machine is down.

| Key | Content |
|---|---|
| `base_scan` | `{time, process}`: end of the last reading run that ended without an error or an interruption, and the number of cases it processed, 0 if nothing was due. Absent if there was none |
| `window` | `{start: "HH:00", end: "HH:00", rest_days: ["saturday", …]}`: quiet window and rest days. The weekday names are English |
| `alarm_min` | minutes after which a missing pulse means an outage: six ticks. In energy saving mode (all seven weekdays are rest days) with waking set up, the scan machine may sleep, and it is the time to the next planned wake time plus six ticks |
| `notices` | `{enabled: false}` or `{enabled: true, sender, valid_min, folder}`, where `folder` is relative to the inbox, `null` if it lies outside |
| `faults` | open faults: `{<trigger>: {since, text}}`. `text` follows the language. Triggers: `precheck`, `logout`, `halted`, `ai_from`, `quota`, `connector`, `round`, `encryption`, `daemon` |
| `failed` | `[{folder, since, reason}]`: cases the scan machine gave up on |
| `running` | `{run_type, since}`: present only while a run is going |
| `ai_condition` | state of the AI on the scan machine: `{condition, since?, reason?, running: [{dossier, category, step, since}], wait?, connector}`. `condition` is `disabled`, `logout`, `halted`, `running_not` or `ok`; `since` and `reason` are there only while a fault stops the AI. `wait` is `{<category>: {until, reason}}` for each of `request`, `maintenance` and `legacy` that may not start now (`until` may be `null`). `connector` is `{name, display}`, or `null` without an AI connector (`condition` is then `disabled`) |

## Notice board

Short messages for the people at the workstations. The feature is off by default; switch it on
with `features.notices.enabled`. The folder is `_Requests/_notices/`, and `features.notices.folder`
changes it, relative to the inbox.

vbkb ships no window that shows these entries. At a workstation with the shipped skills, the skill
`vbkb-deep-scan` reads the requester's own entry when the user asks how a request stands:
`anf-deep_scan-<case>.json` for a deep scan, `anf-hub-<case>.json` for a dossier. A window or tool of
your own can read them; the keys below are fixed.

- There is one subfolder per requester, named by the request's `identifier`.
- The scan machine writes and removes only `anf-<deep_scan|hub>-<case>.json`.
- Add-ons and your own tools may write entries with their own prefix (`^[a-z0-9]+-$`, never
  `anf-`). The scan machine leaves them alone.

The entry keys are fixed. They are German, and they do not follow the language:

```json
{
  "art": "meldung",
  "titel": "…",
  "text": "…",
  "absender": "Scan machine",
  "zeit": "2026-12-17T09:31:00+01:00",
  "gueltig_bis": "2026-12-17T09:34:00+01:00"
}
```

- `art` is one of:
  - `meldung`: still waiting; it carries `gueltig_bis` and is renewed each tick;
  - `hinweis`: the result;
  - `stoerung`: a dossier request waits because the AI is logged out or switched off; like
    `meldung` it carries `gueltig_bis` and is renewed.
- `titel` and `text` follow the language.
- Results are removed after `features.notices.retain_days` days (default 7).

## Case folders

One flat folder per case under its dossier folder. Free folders, which have no case number, lie
under the folder of the data source that is for search only (`only_text`): its `dossier_folder`, else
its `type`. Below it follows the path from the root of the volume. For every volume except the first
one of this source, also for a volume with cases, the name of the volume stands in front:
`<volume> – <path>`. Files that lie directly in a volume of this source form one free folder of their
own, `<volume> (loose files)` (the words follow the language).

| File | Written by | Content |
|---|---|---|
| `_Project.md` | scan machine | the case page: a `---` header (`key: value`, lists as `[a, b]`), then the sections of `dossier.page`. Rebuilt whole from `_Parts/` on every change, **never edit it** |
| `_Project.html` | scan machine | the same page for the browser |
| `_Document_Index.md` | scan machine | every document of the case with keywords and phase. The line "As of: `YYYY-MM-DDTHH:MM:SS`" at the top (the words follow the language) is when the last successful reading began, on the clock of the scan machine |
| `_Parties.md` | scan machine | only with `features.parties.enabled` |
| `_Logs_and_Images.md` | scan machine | only with `features.sidecar.enabled`; the name is `features.sidecar.file_name` |
| `_Notes.md` | **people** | notes and corrections, see below. The scan machine creates an empty one once and then only reads it |
| `<sub>/_Folder.md` | scan machine once, then people | placeholder per subfolder for your own analyses. Removed with the folder only while unchanged |
| `<sub>/Analysis_<file>.md` | scan machine | full text of one document, see below |
| `_Parts/` | scan machine, AI at the workstation | the building blocks of the page, see below |

### `Analysis_<file>.md`

Every case and every free folder that has been read has one per document the scan machine can read,
mails included. File kinds it cannot read, such as photos, have none.

- **Contents of archives and mails** lie next to their container:
  `<sub>/Analysis_<container> › <path in it>.md`, with ` › ` in place of each `/` as well, e.g.
  `Analysis_plans.zip › floor1 › north.pdf.md`.
- **The header** has `type: deep_scan`, `source` (the path of the original in the case), `kind`,
  `text_source`, `truncated`, `scanned_at`, `source_hash` (checksum of the original) and `tags`.
- **The same content more than once:** if a file from an archive or mail also lies loose in the case,
  or in another archive, it gets no second sheet. Every loose file has its own.
- **No text:** if the file could not be read, the header has `reason` (`environment`, `crashed`,
  `timeout` or `error`) instead of `text_source` and `truncated`, `kind` is `error`, and a short
  explanation stands in place of the text.
- **Names:** a name that is too long or not allowed on Windows is cut or cleaned and ends in
  ` ~<8 characters>.md`. Take the original from `source`, not from the name.
- **Your own files:** the scan machine replaces and removes only files with `type: deep_scan`. A file
  of yours under such a name stays, and the full text is then missing.

### `_Notes.md`

People write here, and the scan machine works corrections into the case page. Two kinds of entry:

```markdown
## 2026-12-17
Customer called, wants the delivery moved to March.

## Changes to the dossier
- 2026-12-17 09:40 jsmith: site manager is now A. Turner
<!-- End of changes -->
```

- A `## YYYY-MM-DD` heading starts a day note; the lines below it are its text.
- A `## Changes to the dossier` heading opens a block of corrections. Each line
  `- YYYY-MM-DD HH:MM <who>: <text>` is one change (the time also as `HH.MM`), and other lines in
  the block form one undated note.
- The block ends at the `block_end` line, or at the next heading.
- A `## Changes to the dossier — taken over` heading opens a second block, for changes that people
  regard as done. The scan machine never moves a line there and never renames a heading; it reads
  the lines of both blocks alike. Moving a line between the two blocks does not make it new.
- **Settling a finding:** the text of a change may begin with the `id` of an entry of
  `_Parts/findings.json` in brackets, or with one of its `also`. The latest line of all these ids
  counts, the earlier ones no longer do:

  | Text | Meaning |
  |---|---|
  | `[a3f9c1] <text>` | settled: what the text says applies, like any correction |
  | `[a3f9c1-] <text>` | settled: it is none or does not matter; the text is not taken as a fact |
  | `[a3f9c1?] <text>` | open again; the text names both values |

The three block names come from the language file (`human_task.block_open`, `block_adopt`,
`block_end`), and only those of the configured `language` are recognised. A tool that writes
corrections must use the names of the company's language. Otherwise the corrections are silently
ignored. German: `Änderungen an der Akte`, `Änderungen an der Akte — übernommen`,
`<!-- Ende der Änderungen -->`; the other languages are in `vbkb/render/wording/`.

The file is read as UTF-8 or UTF-16, with or without BOM.

### `_Parts/`

| File | Content |
|---|---|
| `.lock` | lock of the case while it is being changed; wait or read tolerantly |
| `key.json` | links the case to its server folder (`dossier_id`, `number`, `type`, `path`, …). Do not touch |
| `state.json` | state of the case for the scan machine. Do not touch |
| `header.json` | header fields of the page, filled from the AI's answer or by an AI at the workstation |
| `<part>.json` | one building block of the page per part named in `dossier.page`, filled from the AI's answer or by an AI at the workstation |
| `parties_list.json` | only with the parties feature |
| `findings.json` | contradictions and unclear places, see below. Only the scan machine writes it; hand in new ones through the [inbox](#findings) |
| `inventory.md`, `edit.md` | text blocks of the scan machine |
| `errors.md` | one line of the scan machine in the language of the installation: how many documents or notes are not evaluated because the AI evaluation of the case failed twice, when, why and what to do. **Only there while that is so**; it goes when the documents succeed, change, are gone or someone requests anew |
| `further.md` | free text by **people**, shown on the page |

An AI at the workstation may fill `header.json` and the `<part>.json` files. The fields are
described in `_Dossier_Structure.json`. The scan machine changes `_Parts/` only under the lock,
and either all files change or none do. After an order in `dossier.refill` the AI of the
scan machine writes the named part anew once in all finished dossiers, whoever filled it. Until then
the part stays as it is.

`findings.json` is `{"findings": […]}`. Each entry has:

| Key | Content |
|---|---|
| `id`, `also` | its id, and further ids under which others reported the same |
| `kind`, `subject`, `what` | `contradiction` or `unclear`, what it is about, one sentence |
| `places` | `[{checksum, rel_path, date, value}]`: two for a contradiction, one for `unclear`. `checksum` and `date` of the document may be empty |
| `found_by`, `found_on` | who found it, and the day |
| `resolved` | `null` or `{rel_path, reason, on}`: the document, newer than all places, that makes clear what applies |
| `touched` | `null` or `{rel_path, reason, on}`: a further document that concerns the entry, but it is not certain that it makes clear what applies. The entry stays open |
| `filter` | `null` or `{show, reason, checksum}`: the judgement by the filter text with this checksum |

Whether an entry is open is not stored. The first that applies: a line in `_Notes.md` with one of its
ids (settled, or open again), `resolved` (resolved), `show: false` with the current
`filter_checksum` (filtered), otherwise open. A judgement by an earlier filter text does not count.

## Dossier structure

`_Dossier_Structure.json` describes the `_Parts/` files for an AI, so it knows what to fill in:

- `header`: `{file: "header.json", fields}`
- `snippet`: `[{file, section, fields}]`
- `parties`: `{file: "parties_list.json", fields}`, only with the parties feature
- `value_lists`: `{name: [values]}`
- `hint`: a short note for the AI
- `findings`: `{file: "findings.json", inbox: "findings", filter, filter_checksum, definition}`: the
  file in `_Parts/`, the folder in the inbox, the filter text of the company with the checksum a
  judgement must carry (both missing without a filter text), and what counts as a finding

Each field is `{name, type, caption, value_list, subfields}`, where `caption` and `section`
follow the config or the language; empty keys are left out. The file is brought up to date by ingest
runs and written only if its content changes.

## Folder directory

`_Folder_Directory.txt` lists the folders of all volumes, also those without a case folder in the
memory, for finding a folder by name. It is there with `features.folder_directory.enabled` (on by
default) and is removed when the feature is switched off:

```
# Folder directory: type<TAB>path relative to the drive of the type (folders only, down to the recognized case)
# project<TAB>\\fileserver\projects
project<TAB>2026/P-2026-014 Kitchen Riverside
```

The listing reaches down to the recognised case, or to `features.folder_directory.depth` levels
(default 4) for free and unrecognised folders. Locked and excluded folders are missing. Paths use
`/`. If a volume cannot be reached, the previous file stays.

The `# <type><TAB><path>` lines at the top name the volumes on the scan machine, one line each; a
type with several volumes has several. With them
a workstation turns `folder_path` from the header of `_Project.md` into the folder on its own drive.
The window of the mail assistant needs them: without this file it files nothing into a case.

## Customization

`_Customization.md` says how this installation is set, in the language of the installation: the
running add-ons, AI connector and quota calculator by name, and every setting that differs from
its default, with value and explanation. A private setting, such as a blocklist, is named as set
without its value. The file is brought up to date by ingest runs and written only if its content
changes.

## Web folder

`Web/` (`dossier.web_folder`) holds static pages for the browser:

| File | Content |
|---|---|
| `index.html`, `Activity.html` | start page and activity |
| `<page>.html` | case list per source (`storage.sources[].page`) |
| `AI-Quota.html` | state of the AI: what runs, what waits, and the display of the quota calculator |
| `_state.js` | `window.VBKB_STATE = {…};` with `time`, `time_text`, `alarm_min`, `incident: [{text, fix}]`, `running?`, rewritten every tick |
| `_reconcile.js`, `Reconcile/Reconcile_<YYYY-MM-DD>.md` | nightly reconcile; the newest `reconcile.report_keep` reports are kept |

You can serve the folder as it is from any web server (see the [tinkerer's guide](tinkerers-guide.md)).

## Skills distributor

`Skills/` is where the workstations take their AI skills from. The scan machine program never
reads or writes it. The shipped setup skill `vbkb-setup` fills it on
the scan machine ("publish the skills", from `skills/` in the code folder). The workstations read
it at each session start: opencode directly through its `skills` setting, Claude Code through the
skill sync.

| Path | Content |
|---|---|
| `Skills/<skill>/` | one folder per skill with its `SKILL.md`; the shipped skills (`vbkb-*`, except the optional ones below) are replaced on every publish, other folders are left alone |
| `Skills/.optional/<skill>/` | shipped skills that a workstation gets only when its user asks for them, today `vbkb-mail` (mail assistant for Thunderbird, with its helper program and add-on in `assets/`); replaced on every publish too. A workstation takes a copy; a later publish does not change that copy. A dot folder, so that no AI loads them by itself |
| `Skills/_stand.txt` | one line: time of the last publish (`yyyy-MM-dd HH:mm`), then the git commit of the code if there is one |
| `Skills/_Template/setup.json` | template for the setup of a workstation: the data sources with `type`, `name`, `purpose` and their path on the scan machine, `inbox_moved` |
| `Skills/.backup/<skill>.<yyyy-MM-dd-HHmm>/` | the old version of a skill, kept on every publish; a dot folder, so that opencode does not load it |

Folders starting with `_` or `.` are not skills and never reach a workstation by themselves. opencode
skips only dot folders, so `_Template` never holds a `SKILL.md`. Your own tools for another AI can
use the same folder.

## Stability

**Interface version 2.** Changed from version 1:

- **Gone:** the key `deep_scan` in `_pulse.json`, because there is only one kind of reading now
  (`base_scan`), and the line `deep_scan_state` in the header of `_Project.md`.
- **Full-text sheets** (`Analysis_<file>.md`): every case that has been read has them, not only one
  with a deep scan, and contents of archives and attachments of mails have their own. Names that are
  too long are cut and end in ` ~<8 characters>.md`.

What holds from version to version:

- **Additions:** new files, new keys and new values may come with any release. Your tools should
  ignore what they do not know.
- **Breaking changes:** renaming or removing a place, a key or a value listed here comes only with
  a new major version of this interface, announced in the release notes.
- **Not covered:** anything not listed here may change without notice. That includes the HTML
  markup, the wording of the pages and the inner fields of `state.json` and `key.json`.
