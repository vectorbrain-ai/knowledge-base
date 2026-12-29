---
name: vbkb-deep-scan
description: 'Moves one case or free folder to the front of the queue of the vbkb scan machine. Use it for "make a dossier for 4711", "erzeuge eine Akte für 4711", "crea un expediente para 4711", "prepare 4711 now", "read 4711 now", "deep scan of project 4711", "try again for project 4711" (the case page says so when a file could not be read), when the user asks how such a request stands ("is 4711 done?"), "bring 4711 up to date", or when the skill vbkb-navigation finds a case without a written dossier or with new documents that are not in it yet. Only drops one request file into the inbox; the scan machine does the work.'
---

# vbkb-deep-scan

The scan machine reads every new or changed case whole by itself; where the company uses the AI part of
vbkb, the AI then writes the dossiers, one after the other. With a large stock the reading is through after
several days, with a very large one later, the dossiers of old cases only after months, or never if the company set a cutoff date. This
skill moves one case to the front. There are two requests, the first for two purposes:

| Request | For | What happens |
|---|---|---|
| **Create a dossier** | a case without a written dossier, where the AI part is on | read now what has not been read yet, then the AI writes the dossier, both before all others |
| **Bring up to date** (the same request as for a dossier) | a case that has its dossier, but with new documents that are not read or not in the dossier yet, where the AI part is on | read now what is new, then the AI works it into the dossier, both before all others |
| **Deep scan** | a free folder; a file that could not be read; a case whose dossier is up to date; every case where there is no AI part | read now, before all others, with a new attempt for files that failed. No dossier is written for it |

The user need not know the difference: take the one that fits. After reading there is an
`Analysis_<file>.md` with the full text for each document the scan machine can read. Only ever on the
user's **yes**: never request on your own, and one case at a time, because every dossier uses AI quota. A
question that is cancelled or cannot be asked is no yes: request nothing, put the question into your
answer and stop. If the user asked for it in so many words, that is the yes.

**The question for a dossier**, in the user's language: "Shall I have a dossier created for the project?"
(German: "Soll ich eine Akte für das Projekt erzeugen?", Spanish: "¿Quieres que genere un expediente
para el proyecto?"). Use the company's word for the case if it has one.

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

If an `Analysis_<file>.md` says that pages or the whole file were not read, because time ran out or
because of errors, a deep scan reads that file again. If time is the reason again and again, the administrator
raises the setting “Time limit per scanned page” (`read.deadline_page_s`); then request once more.

## Is the AI part on?

Read `<inbox>/_pulse.json`, block `ai_condition`:

- **Block missing, or `condition` is `disabled`:** no dossier would ever come, and the request would lie
  there for good. Never offer a dossier: say that the AI part is off. If the case has not been read yet, a deep scan is the right one.
- **`ok`:** create a dossier.
- **`logout`, `halted` or `running_not`:** the request is possible, but waits until the administrator
  has put the AI right: say so before you ask.

## Request it

1. **Name:** the case number, or for a free folder its folder name, as the user means it. Look the
   case up with `vbkb-navigation` and take `num:` from its `_Project.md`.
   **Several cases with this number:** show them with where they are filed and ask which one is
   meant. **Only for one of these, and for a case without a number** (`num: null`), `<name>` is the
   `dossier_id` from `_Parts/key.json` of that case; never `null` and never its folder name in the
   memory.
2. **Already asked?** If `<inbox>/hub/<name>.json` (dossier) or `<inbox>/<name>.json` (deep scan)
   exists, it is pending: say so and stop. Only a pending deep scan does not stand in the way of
   a dossier.
3. **Note when it was last read:** `<before>` is the time in the line "As of: …" (German "Stand: …",
   Spanish "Estado a: …") above the first `##` in `_Document_Index.md` of the case or free folder,
   copied exactly, e.g. `2026-12-17T09:30:00`. Without this file `<before>` is empty. By it you see
   later whether the reading worked.
4. **Write the request**, atomically (temporary name, then rename), UTF-8 without BOM. Replace
   `<inbox>`, `<name>`, `<before>` and `<kind>`, nothing else. `<kind>` is `hub` for a dossier and
   empty for a deep scan:
   ```powershell
   $inbox = '<inbox>'; $name = '<name>'; $before = '<before>'; $kind = '<kind>'
   if (-not (Test-Path -LiteralPath $inbox)) { throw 'inbox not reachable' }
   $folder = $inbox
   if ($kind) { $folder = "$inbox\$kind"; [void][IO.Directory]::CreateDirectory($folder) }
   $id = ($env:COMPUTERNAME + '_' + $env:USERNAME).Normalize('FormD') -replace '\p{Mn}', '' -replace '[^A-Za-z0-9_.-]', '-'
   $id = $id.Substring(0, [Math]::Min(80, $id.Length))
   $request = [ordered]@{ case = $name; computer = $env:COMPUTERNAME; identifier = $id
     time = (Get-Date).ToString("yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture)
     before = $before }
   $utf8 = New-Object Text.UTF8Encoding $false
   [IO.File]::WriteAllText("$folder\.$name.json.tmp", ($request | ConvertTo-Json -Compress), $utf8)
   Move-Item -Force -LiteralPath "$folder\.$name.json.tmp" -Destination "$folder\$name.json"
   ```
   Folder names may contain `[ ]`: in PowerShell always `-LiteralPath`, also for `Test-Path` in
   step 2. On Linux the same with `hostname` and `$USER`. If the inbox does not exist, it is not
   reachable or the setup is out of date: say so, do not write anywhere else.

## Tell the user

- **Dossier:** "The dossier is requested. The scan machine reads what is missing, then the AI
  writes it, before all others. Until then I work with the full texts. Ask me later whether it is done."
- **Bring up to date:** "Requested. The scan machine reads what is new, then the AI works it into the
  dossier, before all others. Until then I work with the documents themselves."
- **Deep scan:** "The deep scan is requested; the scan machine starts it as soon as it has finished the
  case it is just reading, or, if it is asleep, after it wakes. Ask me later whether it is done."
- Name no time for it: `window` in `_pulse.json` is for the night work, requests are taken at any time.
- Nothing reports back by itself: you look when the user asks. Do not wait for it.

## Asked how it stands

The user asks later ("is 4711 done?"). `<name>` is what was requested: with several
cases of this number, or a case without one, the `dossier_id`, found as in step 1 of "Request it". Name the case in your
answer, not the ID. Which request it was, you see from where the file lies: `<inbox>/hub/` or
`<inbox>/hub/_done/` for a dossier, otherwise a deep scan. Look, in this order:

1. **Notice:** read `<inbox>/_pulse.json`. If its block `notices` says `enabled: true`, read
   `<inbox>/<notices.folder>/<id>/anf-deep_scan-<name>.json`, for a dossier
   `anf-hub-<name>.json` (`<id>` as computed in step 4 of
   "Request it", `<name>` as requested). Its `titel` and `text` say how it stands — waiting,
   running, done, does not exist, several folders, not possible; tell the user in your own words.
   `art: meldung` means still on its way, `hinweis` is the result, `stoerung` a fault of the AI: send
   the user to the administrator. Results stay a few days, then
   the entry is gone; then go on with step 2. "Several folders": ask which case is meant and request
   again with its `dossier_id`; free folders have none here, send the user to the administrator.
   If `notices.folder` is `null` (the notice folder lies outside the inbox), go on with step 2
   straight away.
2. **Dossier, without a notice:** `<inbox>/hub/<name>.json` still there → not done yet; the block
   `ai_condition` in `_pulse.json` says whether the AI is at it (`running`), waits (`wait`, for example
   for its quota) or has a fault. Moved to `<inbox>/hub/_done/<name>_<YYYYmmdd_HHMMSS_ffffff>.json` →
   look at the case:
   - **`_Project.md` no longer has the line "Not prepared yet …"** ("Noch nicht aufbereitet …", "Aún
     sin preparar …") → done. To bring a dossier up to date: done when `still_not_incorporated` is gone
     from the header; still there → part of it did not fit into one go, the rest follows by itself.
   - **`_Parts/edit.md` has the line "Not possible: …"** ("Nicht möglich: …", "No es posible: …") → pass
     it on and send the user to the administrator, do not request again.
   - **Neither** → there was nothing to read in the case, or it was not found. Check the name with
     the user; do not request again without a reason.
3. **Deep scan, without a notice:** `<inbox>/<name>.json` still there → not done yet (long: see below).
   Moved to `<inbox>/_done/<name>_<YYYYmmdd_HHMMSS_ffffff>.json` (several: the newest) → served, but
   that is also where a failed one goes, and `Analysis_<file>.md` may be from an earlier reading. So
   compare `before` in this file with the "As of" line of `_Document_Index.md` now (step 3 of
   "Request it"; every successful reading writes a new time there):
   - **Another time, or `before` was empty and the file is there now** → done. An
     `Analysis_<file>.md` with `reason` in its header stands for a file that could not be read; a
     kind the scan machine cannot read (photos, for example) has none.
   - **The same time, or no `_Document_Index.md`** → it did not work; what is there is the old
     state. The reason is not visible here (wrong name, or the drive was not reachable, for example).
     Check the name with the user and offer one new request; if that fails too, send them to the
     administrator.
   - **No `before` in the file** (an older request): you cannot tell; name the "As of" time.

## When it does not come

The scan machine moves a request it has served to `_done/` beside it, one for a dossier only
when the dossier is finished. Still lying there after a while, look at `_pulse.json`:

- **Not older than its `alarm_min` minutes:** the scan machine is mostly just reading, which can take
  hours for a long case (then the key `running` is there). With `run_type` `deep_scan` it is reading
  requested cases, perhaps this very one: the request stays in the inbox until its case has been read.
  With another `run_type` it is reading another case and takes the request right after it.
  Or it is asleep (energy saving mode) and takes it after waking. Say so and do not request again.
- **Older:** it is down. Only the administrator at the scan machine can fix that: send the user to
  them, do not request again.
