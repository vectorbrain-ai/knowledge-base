# Night reconciliation, overall check and structure test

## Purpose

Four related checks, all of which only report:

| Check | What it answers | Code |
|---|---|---|
| Night reconciliation (`vbkb reconcile`) | Do the folders on the file-store volumes and the dossiers in the memory still match? Where does every folder and loose file on the volumes belong (the account)? Plus everything `vbkb check` reports. Writes a Markdown report and the start-page file `_reconcile.js`. | `vbkb/flows/reconcile.py`, `vbkb/rules/reconcile_rule.py`, `vbkb/rules/account_rule.py`, `vbkb/render/reconcile_report.py` |
| Overall check (`vbkb check`) | Is this machine's config consistent and is everything it names present and working (programs, OCR languages, locations, exclusions, volumes that overlap or share a name, add-ons, AI connector)? | `vbkb/tasks/overall_check.py`, `vbkb/config/self_check.py` |
| Start check | Are memory, work folder, log folder, ledger (and optionally the volumes) reachable/writable before a round reads anything? | `vbkb/tasks/start_check.py` |
| Structure test (`vbkb structure`) | Before the first ingest: what would be missing or be read wrongly, judged by the names of folders and files alone? See [Structure test](#structure-test). | `vbkb/flows/structure_check.py`, `vbkb/rules/structure_pattern.py`, `vbkb/render/structure_report.py`, `vbkb/storage/structure_folder.py` |

The start check is also used by every round (service, ingest by hand, AI round); see [service.md](service.md), [ingest.md](ingest.md), [ai-round.md](ai-round.md).

## Entry points

| Entry | Function | Exit codes |
|---|---|---|
| `vbkb reconcile [--config FILE]` | `vbkb/cli/__init__.py::reconcile_launch` → `vbkb/flows/reconcile.py::running(config, load=ai_connector)` | 0 = `Outcome.FINISHED` (report written, even if parts were "not checked"); 1 = `IMPOSSIBLE` or `FAILED`; 2 = argument error |
| `vbkb check [FILE]` | `vbkb/cli/__init__.py::config_check` → `_check` → `vbkb/tasks/overall_check.py::check(config, ai_load=ai_connector)` (wrapped in `_attempt`, which turns `RunImpossible` into output via `run.impossible_text`). `vbkb set` runs the same `_check` after writing a value. | 0 = no findings (prints `cli.check.ok`); 1 = findings (one line each `<severity>: <text>`, then `cli.check.count`) or config impossible; 2 = argument error |
| `vbkb structure [--report FILE] [--config FILE]` | `vbkb/cli/__init__.py::structure_launch` → `vbkb/flows/structure_check.py::running(config, report)` | 0 = `Outcome.FINISHED` (the test ran, whatever it found); 1 = `IMPOSSIBLE`; 2 = argument error |
| Start check | `vbkb/tasks/start_check.py::check(location, volumes=True)` → tuple of lines; `require(...)` raises `start_check.Failed` (a `domain.RunImpossible`); `volume_lines(location)` gives only the lines of the volumes | — |

Callers of the start check: `overall_check._locations` (lines become `Severity.FAULT`), `flows/run.py` (`require`; `volume_lines` in a sweep), `flows/service.py` (`check`, result in `Round.start_check`), `flows/ai_round.py` and `tasks/dossier_refill.py` (`check(..., volumes=False)`), `cli/__init__.py` (`require`).

### Process

`vbkb reconcile` is a separate OS process started by the OS scheduler, once a day:

- Windows (`vbkb_setup.ps1`): scheduled task `vbkb-reconcile`, daily at `-ReconcileAt` (default `04:30`), `MultipleInstances IgnoreNew`, no time limit, runs `vbkb.cmd reconcile`. Start log `_reconcile.log` in the log directory (passed as env `VBKB_LOG_FILE`). Unlike service and AI process it does **not** wait for the memory (`Wait-ForMemory` is skipped for `Reconcile`).
- Linux (`vbkb_setup.sh`): `vbkb-reconcile.service` + `vbkb-reconcile.timer`, `OnCalendar=*-*-* <RECONCILE_AT>` (default `04:30`), `Persistent=true`; log `_reconcile.log`.

The reconciliation takes **no lock**; the scheduler's "no second instance" is the only guard (module docstring of `flows/reconcile.py`). Once the settings are loaded it keeps the computer awake until it ends (`processes.awake_held`); if that fails, it logs a warning and runs without. An update run of the setup keeps the time of the present task unless a time is given.

## Main flow: night reconciliation

```mermaid
flowchart TD
    A["vbkb reconcile (cli.reconcile_launch)"] --> B["settings.start + module_directory.read + locations.compose"]
    B -- "RunImpossible" --> X1["Outcome.IMPOSSIBLE, exit 1"]
    B --> C["_Night.overall_check: overall_check.check(config)"]
    C --> D["_Night.alert: alert.run_round(process=RECONCILE)"]
    D --> E["_Night.server: list every volume once (folders, collection folders to case depth, number of loose files)"]
    E --> F["_Night.manifests + _Night.stock: manifests, dossiers, units, failures from ledger"]
    F --> G["reconcile_rule.check(stock, today) -> hits NL-xx"]
    G --> G2["_Night.account: every folder and loose file into one pot, header line"]
    G2 --> H["reconcile_report.previous(_reconcile.js of last night)"]
    H --> I["reconcile_report.carry_forward: since / new"]
    I --> J["web_folder.reconcile_write: Reconcile/Reconcile_YYYY-MM-DD.md, then _reconcile.js"]
    J --> K["web_folder.reconcile_keep(reconcile.report_keep)"]
    K --> L["Outcome.FINISHED, exit 0"]
    C -. "exception" .-> C2["one FAULT line in header, continue"]
    D -. "exception" .-> D2["logged, continue"]
    J -. "exception" .-> X2["Outcome.FAILED, exit 1"]
```

Steps (`vbkb/flows/reconcile.py`):

1. `running`: `settings.start(config)`, `module_directory.read(start, ai_load=load)` (config plus keys of chosen AI connector and enabled add-ons), `locations.compose(round_)`. `domain.RunImpossible` → `Result(outcome=IMPOSSIBLE)`, logged `"[Reconcile] does not start: …"`.
2. `_Night.running` records `begin` (no microseconds, local, no zone).
3. `_Night.overall_check`: calls `overall_check.check(self.round.start.config, ai_load=self.load)`. Each `CheckFinding` becomes a header line `reconcile.report.check` (de: `"{text} (vbkb check)"`) in `self.error`, and one log warning. If the check itself raises (including `RunImpossible`), one line `reconcile.report.overall_check` (de: `"Prüfung nicht möglich ({reason})"`) is added; the night continues.
4. `_Night.alert`: `alert.run_round(round_, connector=..., process=domain.Process.RECONCILE)` — connector check plus due fault mails, exactly as in a service round (see [faults-and-alerts.md](faults-and-alerts.md)). Errors are logged `"[Reconcile] Alert skipped: …"` and ignored. **Reconcile hits are never mailed.**
5. `_Night.server` (timed → `duration_server`):
   - Every `locations.Volume` is listed once via `_Night.lists` even if several sources share it.
   - `lists`: first level via `file_store.subfolder(volume.path)`; each folder marked `locked` if the name-rule checker (`name_rule.checker` over `storage.sources` exclusions and `storage.blocklist`) matches. For non-`only_text` sources, folders matching `name_rule.collection_folder` are descended `collect.depth` levels by `_List.beneath`. Locked folders are listed but not entered.
   - Loose files (`case_read.loose_files`: without `read.ignore_file_names`, `_Notes.md`, Office lock files and `name_rule.NOT_COUNTED`) are counted directly in the volume and in every collection folder and intermediate level entered → `_List.loose`. On an open volume (of the `only_text` source) they form a free folder of their own (`dossier_assignment.loose_name`) → `_List.itself`, passed on as a `ServerFolder` but not in `tally`.
   - Unreadable volume → `_List.reason`; the source type goes to `not_check` (no hits for that type). Unreadable collection folder → entry in `unreadable` (header line `reconcile.report.unreadable`) and the type also goes to `not_check`.
   - Volumes of other types seen by the `only_text` source (folders without a case): locked folders are dropped, `rel_path` is prefixed `"<volume label> – "` (`name_rule.unit`, `name_rule.volume_label`). From its second own volume on, the `only_text` source prefixes too.
   - `tally` (header "folders") counts only folders on volumes of the source's own type.
6. `_Night.stock` (timed → `duration_dossiers`), builds `reconcile_rule.Stock`:
   - `manifests`: `manifest.stock(work_dir)`; `OSError` → every source without `dossier_folder` goes to `not_check` (`reconcile.report.manifests`).
   - `dossiers`: per distinct `source.dossier_folder` (skipped if type already in `not_check`), `dossier_key.dossiers_of_type`. `OSError` → type in `not_check` (`reconcile.report.dossier_folder`).
   - `dossier`: key state from `dossier_key`; `NOT_OPENED` → header line for `IDENTIFIER_KEY` (`NL-09`), no hit. Present key → `dossier_parts.state_read` (fields `num`, `folder_path`, `excluded`, `folder_delete`); failure → line for `IDENTIFIER_STATE` (`NL-04`, `NL-05`) and the dossier counts as `NOT_OPENED`. Then `from_manifest`: series (`Row`) and packed files (`Archive`; `readable=False` if in `without_result` as not read this time (`was_read` false) or its warning starts with one of `archives.not_readable_prefix()`: the current words of the language and the former ones, because a stored warning keeps its words until the file is read again); failure → line for `IDENTIFIER_MANIFEST` (`NL-13`, `NL-18`, `NL-19`). Header line key: `reconcile.report.failed`.
   - `units`: manifest entries whose `header.dossier is None` (free folders, i.e. units of the `only_text` source).
   - `failures`: `ledger.open_ledger(log_folder)`, `ledger.attempts(types=[AttemptType.CASE])`, `ledger.once_more_lines`, then `tally_rule.failures` → twice-failed cases. `domain.Environment` → `not_check["Logbuch"]` (`reconcile_report.LEDGER`), `failures=None`.
7. `reconcile_rule.check(stock, today=..., word_according_to=wording.text)` → sorted `Hit`s.
8. `_Night.account` → `account_rule.Account`, see [Account of the file store](#account-of-the-file-store).
9. `_Night.write`: `web_folder.web_create(memory / dossier.web_folder)`; read previous `_reconcile.js` (`OSError` → everything new); `carry_forward`; one log warning per hit `"[Reconcile] <NL-xx> <type> <topic>"`; `web_folder.reconcile_write` (report first, then `_reconcile.js`, both atomic); `web_folder.reconcile_keep(web, reconcile.report_keep)` (`OSError` only logged). Result notice `reconcile.notice.finished` (de: `"Abgleich fertig: {hits} Treffer, davon {new} neu — {location}"`).

Any other exception in the night → `Outcome.FAILED`, notice `reconcile.notice.failed` (de: `"Abgleich gescheitert: {reason}"`).

### Account of the file store

One header line of the report (`reconcile.report.account`) that says where everything on the volumes belongs. `_Night.pots` gives each listed folder its pot by `account_rule.folder`, loose files get theirs by `account_rule.loose`; collection folders and intermediate levels themselves never count.

| Number | Counts |
|---|---|
| cases, free folders, with their files | folders with a manifest; the number of files is `file_count` of the manifest |
| left out on purpose | locked or excluded folders, and cases without a manifest below a collection folder that ingest does not read by itself |
| left over | loose files next to the cases, and folders nobody reads (`Pot.LEFT_OVER`, e.g. without a number) |
| not ingested yet | cases and free folders without a manifest |

Types in `not_check` are left out; without readable manifests there is no account. If a checked source with cases has `without_number: as_case`, the line `reconcile.report.account_limit` follows: there every folder counts as a case, so only loose files can be left over. The account is not in `_reconcile.js`.

### Read-only scope

Memory dossiers, work folder and manifests are never changed. Writes: `Reconcile/Reconcile_<date>.md`, `_reconcile.js`, deleting old reports, possibly creating the web folder. Side effects through reused code: `alert.run_round` writes mail/fault lines to the ledger and may send mail; the start check inside the overall check creates a missing work folder, opens (possibly creates) the ledger and writes/removes a probe file.

## Reconcile rules (`vbkb/rules/reconcile_rule.py`)

Pure function: everything passed in, including wording. Types in `stock.not_check` produce **no hits at all** ("never hits from an outage"). A failed-case check without a known type runs only if no type is in `not_check` (`all_check`).

Matching dossier → server folder (`_Check.slot_of_dossier`): folder at the dossier's `rel_path` (exact case) if it is a case; else the single case folder of the same type with the same `identifier` **and** equal number. If several dossiers share a path and exactly one carries the identifier of the folder, those with a different identifier count as without a folder (`_displaced`). Whether a listed folder is a case: `name_rule.place` (a candidate is a first-level non-collection folder, or one exactly `depth` below a collection folder, judged by `name_rule.classify`; every folder of an `only_text` source is `FREE_FOLDER`). `from_itself` is false under collection folders with `only_known` or before `starting_at_year`, which ingest does not read by itself.

An equal number alone means the same case only in the same place (`_same_place`): both paths in the same parent folder, or one of them at the top of the volume. Every collection folder may start its numbers anew.

`CATALOG` (identifier → weight, sentence name; sentences `reconcile.sentence.<name>`, extras `reconcile.extra.*`, fix texts `reconcile.fix.<name>`). `NL-10`, `NL-14`, `NL-15`, `NL-16` are never assigned.

| Id | Weight | Name | Fires when | Method |
|---|---|---|---|---|
| NL-01 | important | `folder_without_dossier` | free case folder (not locked, no dossier) — skipped if a key-less dossier's name fits it, or if ingest does not read it by itself and no rename hint exists | `without_dossier` |
| NL-02 | important | `two_dossiers` | several dossiers on one folder path; or a dossier without a folder with the same number in the same place as an occupied folder; or several dossiers without a folder with the same dossier ID | `two_dossiers` |
| NL-03 | important | `dossier_without_folder` | non-excluded dossier with no folder; extra names where the folder probably is: the only unlocked case folder with the dossier's identifier, even if it already has a dossier; else a free folder equal except for case and Unicode form, or with the same number in the same place (`large_small` if only the spelling differs, else `renamed_to`) | `without_folder` |
| NL-04 | important | `remark_trotz_folder` | dossier with `excluded`/`folder_delete` date but the folder exists, unlocked | `with_folder` |
| NL-05 | important | `deviates` | number (key or state), folder path (key or state) or dossier name differ from the server folder | `with_folder`, `deviations` |
| NL-06 | important | `locked_with_content` | non-excluded dossier, or a unit with content, under a blocklisted/excluded path (also via identifier) | `locked_with_content`, `units` |
| NL-07 | important | `without_number` | folder whose verdict is `WITHOUT_NUMBER` | `server` |
| NL-08 | important | `number_multiple` | several unlocked case folders of one type with the same number in the same place, or exactly two with the same number and the same name anywhere (`_same_number`) | `server` |
| NL-09 | important | `key_unreadable` | dossier key `MISSING` or `UNREADABLE` (not `NOT_OPENED`) | `without_key` |
| NL-11 | hint | `error_notice_without_folder` | twice-failed case in the ledger whose folder no longer exists | `failures` |
| NL-12 | important | `folder_time_impossible` | folder time before 1970-01-01 (`IMPOSSIBLE_BEFORE`) | `server` |
| NL-13 | hint | `row_without_text` | document series counted only (`without_text`) | `from_manifest` |
| NL-17 | hint | `two_bereiche` | same case/free-folder path present in several types | `server` |
| NL-18 | important | `archive_duplicate` | packed file with duplicate entry paths | `from_manifest` |
| NL-19 | important | `archive_unreadable` | packed file not readable at ingest | `from_manifest` |
| NL-20 | important | `free_folder_without_folder` | unit in memory without a shared server folder at its path (first missing prefix reported); also after its volume was taken out of `machine.volumes` | `units` |
| NL-21 | important | `loose_files` | files directly in a volume with cases or in a collection folder or intermediate level that ingest goes through by itself; one hit per type with the number of files and places, extra names the `PLACES_NAMED` (5) places with the most files | `loose_files` |

Dedup: `notify` ignores repeats of `(identifier, type, topic, extra)`. Sort: important before hint, then identifier.

## Report and start-page file (`vbkb/render/reconcile_report.py`, `vbkb/storage/web_folder.py`)

Location: `<memory>/<dossier.web_folder>/` (default web folder `Web`).

| File | Content |
|---|---|
| `Reconcile/Reconcile_<YYYY-MM-DD>.md` | `report(header, entries)`: title `reconcile.report.title`, header bullet lines (begin, end, durations in s with locale decimal mark, folder count, dossier count, account of the file store, `nicht geprüft: …` or `—`, unreadable collection folders, error lines), then `## Wichtig` / `## Hinweise` (only with hits), one `### NL-xx · <n>` section each with `Beheben: <fix>` and a fenced `text` block (sentence line + data line `id | type | topic | extra | seit <date>`, `|` escaped), then `## Zusammenfassung`. German shown; actual text follows the configured language. A second run the same day replaces the report. |
| `_reconcile.js` | One line `window.VBKB_RECONCILE = {JSON};` with `header` (`begin`, `end`, `duration.server/dossiers`, `folder`, `dossiers`, `dossier_all`, `not_check`, `unreadable`, `error`, `everything`), `report` (relative link from `web_folder.reconcile_ref`), `findings` (`identifier`, `weight`, `sentence`, `type`, `topic`, `extra`, `since`, `new`). U+2028/2029 and lone surrogates escaped. |

`_reconcile.js` is the **only state** of the reconciliation. `previous` parses it (UTF-8, exact prefix and trailing `;`, all header fields, zone-less `begin`, valid findings) or returns `None` → everything new. `carry_forward`: a hit keeps the old `since` when identifier+type+topic+extra match, or when the extra changed but the topic had exactly one hit of that identifier in both nights; else `new=True`, `since=today`. Order: weight, identifier, most recent `since` first.

The start page (`vbkb/render/web_pages.py::start_page(night_run=NightRun(...))`, wired in `vbkb/tasks/web_output.py`) loads `_reconcile.js` and shows a "Night run" part under faults (filter buttons All / Operation / Night run; select important / hints / all and a "new since" date; a red outage line if `header.begin` is more than a day old); hits older than `reconcile.old_starting_at_days` are folded as old. The report link is shown only if it matches `Reconcile/Reconcile_YYYY-MM-DD.md`. See [rendering.md](rendering.md).

## Overall check (`vbkb/tasks/overall_check.py::check`)

```mermaid
flowchart TD
    A["load.load(config) + module_directory.directory (connector, quota calculator, add-ons)"] --> B["load.load(config, addons=...) -> round"]
    B --> C1["1 self_check.check (WARNING)"]
    C1 --> C2["2 _alert: required values + password in secrets file (WARNING)"]
    C2 --> C3["3 _programs, _languages (WARNING)"]
    C3 --> C4["4 _locations: incomplete paths (WARNING) else start_check (FAULT) + _excludes, _nested, _same_label (WARNING)"]
    C4 --> C5["5 directory.findings: add-ons / connector not loadable"]
    C5 --> C6["6 _ai: connector.check(round) via _foreign (composed: connector + quota calculator)"]
    C6 --> C7["7 _addons: addon.check(round, secrets file) via _foreign"]
```

Findings are `domain.CheckFinding(text, severity)` in this fixed order:

1. `self_check.check(loaded)` (`vbkb/config/self_check.py`), all `WARNING`: load warnings (unknown keys); required `machine.*` locations; `machine.work_dir`/`machine.log_folder` on a network path; per `storage.sources[i]`: `type`, `number_pattern` with group `(?P<number>…)` (may be empty with `without_number: as_case`), `collection_folder[j].pattern`, `starting_at_year` needs `(?P<year>…)`; duplicate type / dossier folder / page; at most one `only_text` source, which needs `key_prefix`; `without_number: general` needs an `only_text` source; `machine.volumes` entries, missing volume per type, several volumes only for `only_text` and from the second one with `name`; `read.phases[i].abbreviation`, `dossier.list_columns[i].field`; `dossier.refill[i]`: `part` empty, or an entry without effect (a part that `dossier.page` does not have, `header` without `dossier.header_fields`); empty `read.core_documents` although a connector is set, a source has cases and `dossier.page` has an AI section (new documents would not update the dossiers); `features.quote_search.from/to`; `features.parties.template` and party fields (`page_shape.party_field_check`); `company.tag` format, and — only if `company.tag` is empty — a `{tag}` placeholder in `ai.skill_initial_fill`/`ai.skill_refresh` (if `ai.connector` is set) or `features.parties.template` (if parties on); project-page shape errors (`page_shape.shape`).
2. `_alert` (only if alert enabled): `ALERT_REQUIRED` values, absolute secrets-file path (`secret_store.KEY`), password presence via `secret_store.missing` (never the value).
3. `_programs`: each configured program in `PROGRAMS` (`machine.tesseract`, `machine.pdftotext`, `machine.soffice`, `machine.tar`) found via `processes.program_find`. `_languages`: runs tesseract `--list-langs` (with `--tessdata-dir` from `machine.tessdata`, deadline `read.deadline_text_s`) and compares `read.ocr_language` (`+`-separated).
4. `_locations`: non-absolute paths (`check.path_incomplete`) for `settings.LOCATIONS`, `machine.exchange`, `machine.volumes[i].path`. Only if all present and absolute: `start_check.check(location)` lines as `FAULT`, then as `WARNING`:
   - `_excludes`: each `exclude` entry of a source that matches no folder on any reachable volume of its type (`*` one name, `**` any depth, case-insensitive; unreadable volume → unknown, silent).
   - `_nested` (`check.volume_in_volume`): a volume that lies inside another one and is neither excluded nor locked there, so its files may be read twice. Compares only the paths as text.
   - `_same_label` (`check.volume_same_name`): a volume with the same label as an earlier one (`name_rule.same_label`), where both use it to name free folders. Of two free folders with the same name only the first is read.
5. `directory.findings`: add-ons, connector and quota calculator (`ai.quota`, keys `check.quota_missing|unloadable|unfit`) that failed to load (module directory, see [config-and-addons.md](config-and-addons.md)).
6. `_ai`: `connector.check(round_)`; the connector is the composed one (`module_directory.compose`), so its `check` returns the messages of connector and quota calculator; severities as delivered.
7. `_addons`: each enabled add-on's `check(round_, secrets_file)`; disabled add-ons are not checked.

`_foreign` guards 6 and 7: an exception or a non-`CheckFinding` item yields one `FAULT` `check.connector_not_possible` / `check.addon_not_possible` (de: `"KI-Anschluss {name}: Prüfung nicht möglich ({reason})"`, `"Paket {name}: Prüfung nicht möglich ({reason})"`); other checks continue. Unreadable config → `RunImpossible` raised (CLI prints it, exit 1). Severity rule: "does not look as intended" = `WARNING`, "does not run now" = `FAULT`.

## Start check (`vbkb/tasks/start_check.py::check`)

Order and rules:

1. Memory (`start_check.memory`, de `Gedächtnis`): is a directory, then write probe.
2. Work folder (`Arbeitsordner`): created with `os.mkdir` if missing (parent is not created), then write probe.
3. Log folder (`Log-Ordner`): must exist, never created.
4. Ledger: `ledger.open_ledger(log_folder)`; `ledger.NotReadable` → line `"<Log-Ordner>: Logbuch nicht lesbar — <error>"`.
5. If `volumes=True`: each volume path once (normcase/abspath), named after the first type (`Laufwerk {type}`); not listable or without content → not reachable (`volume_lines`, `_without_content`). A volume with cases needs subfolders, loose files alone do not count (`enthält keine Unterordner`), also if the same path is an open volume too. An open volume has content if it holds a subfolder or a file other than those of the operating system (else `leer`).

Line format: `"<What>: <nicht erreichbar|lässt sich nicht beschreiben> (<path>) — <system text>"`. Write probe: file `_vbkb_write_test_<pid>_<hex>` created with `O_EXCL`, content `TEST_CONTENT`, removed at once. The check itself writes nothing to log or ledger; the caller decides what a failure means. `Failed.lines` carries the lines; its message is `"Start check failed: …"`.

## Structure test

`vbkb structure` tells from the names of folders and files what an ingest with this config would miss or read wrongly. It is meant for the setup, before the first ingest, and for later changes to the filing or to `storage.sources`. It is started by hand and only reports: it changes neither the file server nor the config nor the memory. Ingest does not use it, nothing depends on its result; with the night reconciliation it shares the pots of `account_rule`. The skill `vbkb-setup` describes how its findings are settled with the administrator.

### Flow

```mermaid
flowchart TD
    A["vbkb structure (cli.structure_launch)"] --> B["load.load + overall_check.round_unchecked + locations.compose"]
    B --> C["_require_place: is there a place for the full report, tried by writing"]
    B -- "no volume of a source" --> X["Outcome.IMPOSSIBLE, exit 1"]
    C -- "no usable place" --> X
    C --> D["_tree, _neighbours: names of every volume to the bottom, names of the folders next to it"]
    D --> E["structure_pattern.account: every file into one pot"]
    E --> F["structure_pattern.learn: how the cases of each type look"]
    F --> G["structure_pattern.suspicious: what is read in but does not fit"]
    G --> H["structure_folder.write / write_to: full report (JSON)"]
    H --> I["structure_report.short + place of the full report on the screen, exit 0"]
```

1. **Config:** data sources and volumes suffice; memory, work folder and log folder may be missing. Without a work folder `--report` is required.
2. **Listing** (`file_store.names`): only names, no contents. Exclusions, the blocklist and ignored files apply as in ingest; an excluded folder is named but not entered. A folder that is not readable is recorded with its reason and the rest goes on. A junction is recorded as not checked and not entered. A volume without content counts as not reachable, as in the start check.
3. **Account** (`structure_pattern.account`): each file counts once, also if volumes lie in one another.
4. **Comparison:** `learn` derives usual subfolders, spellings of the names and the range of the numbers per type; `suspicious` compares the cases and free folders with them. `one_per_folder` keeps the heaviest finding of each folder.

### What it reports

The verdict (`structure_report.Verdict`), the first that applies: `not_checkable` (something was not readable or is a junction), `open` (at least one finding `missing` or `wrong`), `explained`. Suspicions and hints do not count.

| Weight | Meaning | Kinds (`structure_pattern.Kind`) |
|---|---|---|
| `missing` | nobody would read these files | `loose_files`, `subfolder_beside`, `unknown_collection_folder`, `case_without_number`, `unknown_folder`, `same_name`; without files only a `hint` |
| `wrong` | would be read, but wrongly | `read_twice`, `subfolder_as_case`; if the signs are strong also `case_in_case`, `copy_in_case`, `collection_folder_as_case`, `case_as_free_folder`, `unknown_collection_folder` |
| `suspicion` | does not look like the other cases, can be wrong | the kinds with weaker signs, and `in_itself`, `exists_twice`, `level_too_high`, `level_too_low`, `no_case`, `looks_different`, `subfolder_beside` read in as a case |
| `hint` | for information | `not_given`: a folder next to a volume that no volume covers |

Findings of the account have `part: account` (calculated), those of the comparison `part: suspicious`. Each has a sentence `structure.sentence.*` and a suggestion `structure.suggestion.*` (`structure_report._message` picks the key).

### Where the reports go

- **Short report:** on the screen (`structure_report.short`): verdict, account, "How you file" per type for the administrator to confirm, then the findings, bundled and at most 15 entries per section.
- **Full report:** JSON for the AI of the administrator (`structure_report.full`), every finding on its own with full paths, for loose files their names. It goes to `<work_dir>/structure/Structure_<YYYY-MM-DD>.json`, a further one of the same day with `_2`, `_3` …; with `--report FILE` to that file, which must be new, in an existing folder, and neither in the memory nor in a volume. Nothing is overwritten and nothing is cleaned up.
- Both hold names of folders and files. These names never go into the log or the memory.

### What it cannot do

- It does not recognize confidential folders. What must not be read has to be entered in `storage.blocklist` or `exclude` before the first ingest.
- It does not notice a single subfolder or file in the wrong case, and it judges no contents.
- Files in excluded folders are not counted, only the folders.
- Where the cases have no common subfolders it notices misplaced folders less well; the short report says so.

## Settings that steer it

| Key | Default | Effect |
|---|---|---|
| `reconcile.report_keep` | 14 (min 1) | number of `Reconcile_*.md` kept |
| `reconcile.old_starting_at_days` | 30 (min 0) | start page folds hits older than this |
| `dossier.web_folder` | `Web` | folder under memory for report and `_reconcile.js` |
| `storage.sources` | — | types, number patterns, collection folders, `only_text`, `exclude`, `dossier_folder` |
| `storage.blocklist` | — | locked folders (listed, not entered, NL-06) |
| `machine.volumes` | — | volumes listed by the reconciliation, the start check and the structure test |
| `machine.memory`, `machine.work_dir`, `machine.log_folder` | — | locations for start check, manifests, ledger; full report of the structure test in the work folder |
| `read.ignore_file_names` | `thumbs.db` | files that count neither as loose files nor in the structure test |
| `structure.office_words`, `structure.template_words` | by language | names of office and template folders for the structure test (`structure_pattern.Words`); see [config-and-addons.md](config-and-addons.md) |
| alert keys, `ai.connector`, `ai.quota` (default `budget`), add-on enable list | — | used by step 3/4 of the night and items 2, 5–7 of the overall check (`check(config, *, ai_load, quota_load, programs)`; the night passes only `ai_load`) |

Setup-only: `-ReconcileAt` / `--reconcile-at` (time of day).

## Failure behavior (summary)

| Failure | Effect |
|---|---|
| Config/locations missing | `IMPOSSIBLE`, nothing written, exit 1 |
| Overall check raises | one header line, night continues |
| Alert raises | log only |
| Volume / collection folder / dossier folder / manifests unreadable | type in `not_check` (header line "nicht geprüft"), no hits for it, not in the account; manifests unreadable: no account at all |
| Ledger unreadable | `not_check["Logbuch"]`, NL-11 skipped |
| Single dossier part unreadable | header line `reconcile.report.failed` naming the affected NL ids; that check missing for that dossier only |
| Previous `_reconcile.js` unreadable/broken | all hits `new` |
| Web folder missing at write or other exception | `FAILED`, exit 1 |
| Deleting old reports fails | log only |
| Structure test: no volume of a source, or no usable place for the full report | `IMPOSSIBLE` before anything is listed, exit 1 |
| Structure test: folder or volume unreadable | named with its reason, verdict `not_checkable`, exit 0 |
| Structure test: full report cannot be written at the end | short report with the reason, exit 0 |

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/flows/reconcile.py` | orchestration, listing volumes, collecting dossiers/manifests/ledger, header lines, outcome |
| `vbkb/rules/reconcile_rule.py` | `CATALOG`, matching and all NL-xx conditions |
| `vbkb/rules/account_rule.py` | pots of the account, for the reconciliation and the structure test |
| `vbkb/render/reconcile_report.py` | report Markdown, `_reconcile.js` format, `previous`, `carry_forward` |
| `vbkb/storage/web_folder.py` | file names/paths, `reconcile_write`, `reconcile_keep` |
| `vbkb/render/wording/{de,en,en_gb,es}.py` | `reconcile.*`, `check.*`, `start_check.*`, `structure.*`, `cli.check.*` texts |
| `vbkb/tasks/overall_check.py` | order and content of `vbkb check` |
| `vbkb/config/self_check.py` | config-consistency warnings |
| `vbkb/tasks/start_check.py` | location checks and write probe |
| `vbkb/flows/structure_check.py` | flow of the structure test, listing, place of the full report |
| `vbkb/rules/structure_pattern.py` | account with all files, learned pattern, all findings with kind and weight |
| `vbkb/render/structure_report.py` | verdict, short and full report |
| `vbkb/storage/structure_folder.py` | name and writing of the full report |
| `vbkb/cli/__init__.py` | `reconcile_launch`, `config_check`, `_check`, `structure_launch`, exit codes |
| `vbkb/config/registry.py` | `reconcile.*` and `structure.*` defaults |
| `vbkb_setup.ps1`, `vbkb_setup.sh` | scheduling of the night run |

New check: add identifier to `_CATALOG`, emit via `_Check.notify`, add `reconcile.sentence.<name>` and `reconcile.fix.<name>` in every wording file.

## Related docs

- [overview.md](overview.md) — overall flow
- [service.md](service.md) — rounds that also use the start check and alert
- [faults-and-alerts.md](faults-and-alerts.md) — `alert.run_round`, faults in the ledger
- [config-and-addons.md](config-and-addons.md) — config loading, module directory, add-on `check`
- [data-and-storage.md](data-and-storage.md) — dossier key, state, manifests, ledger
- [rendering.md](rendering.md) — start page "Night run" part
- [ingest.md](ingest.md) — name rule, collection folders, failed cases
- [ai-connector-claude.md](ai-connector-claude.md) — connector `check`
