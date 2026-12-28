---
name: vbkb-deep-scan
description: 'Asks the vbkb scan machine for a deep scan: read a case or a free folder once more and its documents in full (full text; keywords only for cases). Use it for "deep scan of project 4711", "read everything in 4711 again", "try again for project 4711" (the case page says so when a file could not be read), or when the skill vbkb-navigation finds documents without full text. Only drops one request file into the inbox; the scan machine does the work.'
---

# vbkb-deep-scan

A deep scan reads a case once more and then every document in full: afterwards there is an
`Analysis_<file>.md` with the full text next to each document and, only for cases, keywords in
`_Document_Index.md`. It works for a case (by number, without one by its ID) and for a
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

## Request it

1. **Name:** the case number, or for a free folder its folder name, as the user means it. Look the
   case up with `vbkb-navigation` and take `num:` from its `_Project.md`.
   **Several cases with this number:** show them with where they are filed and ask which one is
   meant. **Only for one of these, and for a case without a number** (`num: null`), `<name>` is the
   `dossier_id` from `_Parts/key.json` of that case; never `null` and never its folder name in the
   memory.
2. **Already asked?** If `<inbox>/<name>.json` exists, it is pending: say so and stop.
3. **Write the request**, atomically (temporary name, then rename), UTF-8 without BOM. Replace
   `<inbox>` and `<name>`, nothing else:
   ```powershell
   $inbox = '<inbox>'; $name = '<name>'
   $id = ($env:COMPUTERNAME + '_' + $env:USERNAME).Normalize('FormD') -replace '\p{Mn}', '' -replace '[^A-Za-z0-9_.-]', '-'
   $id = $id.Substring(0, [Math]::Min(80, $id.Length))
   $request = [ordered]@{ case = $name; computer = $env:COMPUTERNAME; identifier = $id
     time = (Get-Date).ToString("yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture) }
   $utf8 = New-Object Text.UTF8Encoding $false
   [IO.File]::WriteAllText("$inbox\.$name.json.tmp", ($request | ConvertTo-Json -Compress), $utf8)
   Move-Item -Force -LiteralPath "$inbox\.$name.json.tmp" -Destination "$inbox\$name.json"
   ```
   Folder names may contain `[ ]`: in PowerShell always `-LiteralPath`, also for `Test-Path` in
   step 2. On Linux the same with `hostname` and `$USER`. If the inbox does not exist, it is not
   reachable or the setup is out of date: say so, do not write anywhere else.

## Tell the user

- "The deep scan is requested; the scan machine starts it within a few minutes, or, if it is
  asleep, after it wakes. Ask me later whether it is done."
- Nothing reports back by itself: you look when the user asks. Do not wait for it.

## Asked how it stands

The user asks later ("is the deep scan of 4711 done?"). `<name>` is what was requested: with several
cases of this number, or a case without one, the `dossier_id`, found as in step 1 of "Request it". Name the case in your
answer, not the ID. Look, in this order:

1. **Notice:** read `<inbox>/_pulse.json`. If its block `notices` says `enabled: true`, read
   `<inbox>/<notices.folder>/<id>/anf-deep_scan-<name>.json` (`<id>` as computed in step 3 of
   "Request it", `<name>` as requested). Its `titel` and `text` say how it stands — waiting,
   running, done, does not exist, several folders, not possible; tell the user in your own words.
   `art: meldung` means still on its way, `hinweis` is the result. Results stay a few days, then
   the entry is gone; then go on with step 2. "Several folders": ask which case is meant and request
   again with its `dossier_id`; free folders have none here, send the user to the administrator.
   If `notices.folder` is `null` (the notice folder lies outside the inbox), go on with step 2
   straight away.
2. **Without a notice:** `<inbox>/<name>.json` still there → not done yet (long: see below).
   Moved to `<inbox>/_done/<name>_<time>.json` → served: with `vbkb-navigation` open the case or
   folder; `Analysis_<file>.md` next to its documents → done. No such sheets → it did not work
   (wrong name, or not readable); without notices the reason is not visible here. Check the name
   with the user; otherwise send them to the administrator.

## When it does not come

The scan machine moves a request it has served to `<inbox>/_done/`. Still lying in
`<inbox>` after a while: if `_pulse.json` is not older than its `alarm_min` minutes, the scan
machine may just be asleep (energy saving mode) and takes the request after waking. Otherwise it
is down; or the deep scan is switched off (`features.deep_scan.enabled`). These two only the
administrator at the scan machine can fix: send the user to them, do not request again.
