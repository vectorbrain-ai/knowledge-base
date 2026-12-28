---
name: vbkb-deep-scan
description: 'Asks the vbkb scan machine for a deep scan: read this case or free folder now, before all others. Use it for "deep scan of project 4711", "read 4711 now", "read everything in 4711 again", "try again for project 4711" (the case page says so when a file could not be read), or when the skill vbkb-navigation finds a case that has not been read yet and cannot wait. Only drops one request file into the inbox; the scan machine does the work.'
---

# vbkb-deep-scan

The scan machine reads every new or changed case whole by itself. A deep scan means: read this one
**now**, before all others, because it cannot wait, or because a file could not be read and shall get
a new attempt. Afterwards the case has an `Analysis_<file>.md` with the full text for each document
the scan machine can read; keywords in `_Document_Index.md` (only for cases) come later, and only if the company uses the AI part of vbkb. It works for a case (by number, without one by its ID) and for a
free folder (by folder name). Only ever on the user's **yes**: never request it on your own. A question that is cancelled or
cannot be asked is no yes: request nothing, put the question into your answer and stop.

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

## Request it

1. **Name:** the case number, or for a free folder its folder name, as the user means it. Look the
   case up with `vbkb-navigation` and take `num:` from its `_Project.md`.
   **Several cases with this number:** show them with where they are filed and ask which one is
   meant. **Only for one of these, and for a case without a number** (`num: null`), `<name>` is the
   `dossier_id` from `_Parts/key.json` of that case; never `null` and never its folder name in the
   memory.
2. **Already asked?** If `<inbox>/<name>.json` exists, it is pending: say so and stop.
3. **Note when it was last read:** `<before>` is the time in the line "As of: …" (German "Stand: …",
   Spanish "Estado a: …") above the first `##` in `_Document_Index.md` of the case or free folder,
   copied exactly, e.g. `2026-12-17T09:30:00`. Without this file `<before>` is empty. By it you see
   later whether the reading worked.
4. **Write the request**, atomically (temporary name, then rename), UTF-8 without BOM. Replace
   `<inbox>`, `<name>` and `<before>`, nothing else:
   ```powershell
   $inbox = '<inbox>'; $name = '<name>'; $before = '<before>'
   $id = ($env:COMPUTERNAME + '_' + $env:USERNAME).Normalize('FormD') -replace '\p{Mn}', '' -replace '[^A-Za-z0-9_.-]', '-'
   $id = $id.Substring(0, [Math]::Min(80, $id.Length))
   $request = [ordered]@{ case = $name; computer = $env:COMPUTERNAME; identifier = $id
     time = (Get-Date).ToString("yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture)
     before = $before }
   $utf8 = New-Object Text.UTF8Encoding $false
   [IO.File]::WriteAllText("$inbox\.$name.json.tmp", ($request | ConvertTo-Json -Compress), $utf8)
   Move-Item -Force -LiteralPath "$inbox\.$name.json.tmp" -Destination "$inbox\$name.json"
   ```
   Folder names may contain `[ ]`: in PowerShell always `-LiteralPath`, also for `Test-Path` in
   step 2. On Linux the same with `hostname` and `$USER`. If the inbox does not exist, it is not
   reachable or the setup is out of date: say so, do not write anywhere else.

## Tell the user

- "The deep scan is requested; the scan machine starts it as soon as it has finished the case it is
  just reading, or, if it is asleep, after it wakes. Ask me later whether it is done."
- Nothing reports back by itself: you look when the user asks. Do not wait for it.

## Asked how it stands

The user asks later ("is the deep scan of 4711 done?"). `<name>` is what was requested: with several
cases of this number, or a case without one, the `dossier_id`, found as in step 1 of "Request it". Name the case in your
answer, not the ID. Look, in this order:

1. **Notice:** read `<inbox>/_pulse.json`. If its block `notices` says `enabled: true`, read
   `<inbox>/<notices.folder>/<id>/anf-deep_scan-<name>.json` (`<id>` as computed in step 4 of
   "Request it", `<name>` as requested). Its `titel` and `text` say how it stands — waiting,
   running, done, does not exist, several folders, not possible; tell the user in your own words.
   `art: meldung` means still on its way, `hinweis` is the result. Results stay a few days, then
   the entry is gone; then go on with step 2. "Several folders": ask which case is meant and request
   again with its `dossier_id`; free folders have none here, send the user to the administrator.
   If `notices.folder` is `null` (the notice folder lies outside the inbox), go on with step 2
   straight away.
2. **Without a notice:** `<inbox>/<name>.json` still there → not done yet (long: see below).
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

The scan machine moves a request it has served to `<inbox>/_done/`. Still lying in
`<inbox>` after a while, look at `_pulse.json`:

- **Not older than its `alarm_min` minutes:** the scan machine is mostly just reading, which can take
  hours for a long case (then the key `running` is there). With `run_type` `deep_scan` it is reading
  requested cases, perhaps this very one: the request stays in the inbox until its case has been read.
  With another `run_type` it is reading another case and takes the request right after it.
  Or it is asleep (energy saving mode) and takes it after waking. Say so and do not request again.
- **Older:** it is down. Only the administrator at the scan machine can fix that: send the user to
  them, do not request again.
