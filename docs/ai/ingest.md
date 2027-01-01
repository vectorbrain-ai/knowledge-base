# Ingest run (sweep, poll, single case)

## Purpose

Ingest turns folders on the file store ("volumes" of each source type) into machine text in memory:

- one **manifest** per case (`<work_dir>/manifests/<dossier ID>.jsonl`),
- text-cache entries per content (`<work_dir>/texts/<checksum>.json`),
- per case a **dossier** in memory: `_Parts/` (`key.json`, state, inventory), `_Notes.md`, a [full-text sheet](#full-text-sheets) per document (`Analysis_<file>.md`), `_Document_Index.md`, `_Project.md` (page), later `_Project.html` (web page),
- for **free folders** (folders with no case, see below), a mirrored folder with a document index and the full-text sheets. There is no dossier, no key and no page.

The AI does not run during ingest. Ingest only reads files (whole, up to the limits under `read.*`) and keeps the non-AI parts of the dossier up to date. AI parts are written later by the AI round (see [ai-round.md](ai-round.md)). A manifest therefore means: the case was read whole, its sheets are written, the AI may start.

Three run kinds share one code path in `vbkb/flows/run.py`:

| Run | Run type (system log) | Who starts it | Reads |
|---|---|---|---|
| sweep | `"sweep"` (`time_rule.RUN_TYPE_SWEEP`) | service in the quiet window, or `vbkb run --sweep` | every due case; cleans up; writes folder directory |
| poll | `"poll"` (`run.RUN_TYPE_POLL`) | service in every other round, or `vbkb run --poll` | only new, changed and active cases |
| single case | `"case"` (`run.RUN_TYPE_CASE`) | `vbkb run --case <no>` | exactly one case, always, with "once more" |

Inbox requests also ingest a case under the same lock (`vbkb/flows/requests.py`, method `read`, uses `run.lock_file`, `run.find` and `run.read_again`). See [requests.md](requests.md).

## Entry points

| Entry | Code | Process |
|---|---|---|
| `vbkb run --case NO` | `cli.run_from_hand` → `run.case(config, search)` | `domain.Process.HAND` |
| `vbkb run --sweep [--all] [--one]` | `cli._sweep_or_poll` → `run.sweep` → `run._from_hand` → `run.traverse` | `HAND` |
| `vbkb run --poll [--one]` | `run.poll` → `_from_hand` → `traverse` | `HAND` |
| service round | `vbkb/flows/service.py` `read()` → `run.traverse(round_, run_type=…, process=domain.Process.SERVICE, stop=…)` | `SERVICE` |

CLI rules (`vbkb/cli/__init__.py`, `run_from_hand`): `--case`, `--sweep`, `--poll` are mutually exclusive, and one of them is required. `--all` is allowed only with `--sweep`. `--one` is allowed only with `--sweep`/`--poll`. Any other combination is an argument error (exit 2). Exit codes:
- `--case`: 0 only for `Outcome.WAS_READ`.
- sweep/poll: 0 only for `Outcome.FINISHED`. The `failed` and `overlooked` lines are printed indented.
- everything else: 1.

Service choice (`service.py` `read`): if `time_rule.sweep_due(now, quiet window, last_sweep)`, the round runs a sweep. A sweep is due when the time is in the quiet window and the last *complete* sweep is older than `SWEEP_INTERVAL` = 20 h. Complete means a `RUN_FINISH` with run type `sweep` and empty text. Otherwise the round runs a poll. Either ends early, after the case it is at (`INTERRUPTED`), for a new request, for changed sources or blocklist, or when the next sweep is due, which a running sweep counts from its own start (`service._Round.stop`, [service.md](service.md)). An interrupted sweep is not complete, so a sweep stays due. A `FAILED`/`IMPOSSIBLE` iteration raises a fault with trigger `ROUND`, and `FINISHED` closes that fault (see [faults-and-alerts.md](faults-and-alerts.md), [service.md](service.md)).

Result types: `run.Result` (single case) and `run.Iteration` (sweep/poll). `run.Outcome` has these values:
- `was_read`, `finished`
- `interrupted`: sweep or poll ended early because `stop` said so; no error
- `occupied`: lock held
- `unknown`, `ambiguous`: search input
- `overlooked`: not assignable
- `failed`, `impossible`: config/locations/start check

## Main flow

```mermaid
flowchart TD
    A["CLI vbkb run / service round"] --> B{"by hand?"}
    B -- yes --> C["settings.start + module_directory.for_round + start_check.require"]
    C -- "RunImpossible" --> X1["Outcome.IMPOSSIBLE (nothing in ledger)"]
    C --> D
    B -- "service (start check already done)" --> D["locks.take(work_dir/running/ingest.lock)"]
    D -- "held by other" --> X2["Outcome.OCCUPIED (nothing done)"]
    D --> E["ledger RUN_BEGIN"]
    E --> F{"run type"}
    F -- sweep --> G["clean_up.in_sweep (by-product)"]
    G --> H
    F -- poll --> H["_candidates: walk volumes, name rule, collection folders, blocklist"]
    F -- "case" --> H2["run.find(search): number / folder name / dossier ID"]
    H --> I["_Cycle.selection: starting_at_year, only_known, duplicate units, poll filter"]
    I --> J["dossier_assignment.assign (all at once)"]
    H2 --> J
    J --> K["case_read.list_files per case"]
    K --> L{"case_read.due? (skipped with --all / --case)"}
    L -- "not due" --> M["skip"]
    L -- due --> N["sort: changed folders first, then newest file first; sweep: folder_directory"]
    N --> O["case_read.read per case (attempt type case); web_output every hour"]
    O --> P["link: quote_search (sweep)"]
    P --> P2["afterwards: web_output"]
    P2 --> Q["ledger RUN_FINISH (text = reason if not ok)"]
    Q --> R["release lock"]
```

### Sweep and poll (`run.traverse` → `_Cycle.locked` → `_Cycle.work`)

1. `traverse` checks that the run type is `sweep` or `poll`. Any other value raises `ValueError`.
2. It takes `lock_file(work_dir)` = `<work_dir>/running/ingest.lock` with `locks.take`, which does not wait. If another holder has it, the result is `Iteration(outcome=OCCUPIED)` with notice `run.skipped`, and nothing is written to the ledger.
3. `_Cycle.locked`:
   1. Open the ledger and create the identifier `run_identifier(run_type)` = `<run type>-<YYYYMMDD>T<HHMMSS>-<6 hex>`.
   2. Write the event `RUN_BEGIN` with process and run type.
   - Keeping the machine awake (`processes.awake_held`, in `_Cycle.work`): a sweep holds it throughout; a poll only once due cases are found (reading and by-products), so a poll without work does not hold it.
4. **Sweep only:** `clean_up.in_sweep(round_)` runs inside `log.by_product` (log name `"clean-up"`), so a failure here does not end the run. If the result is not empty, `cleaned_up` is set.
5. `manifest.stock(work_dir)` loads all manifests, cached per file id/mtime/size.
6. `_Cycle.selection` (candidates are described below):
   - A candidate under a collection folder is dropped when `from_itself` is false (its year is before `starting_at_year`).
   - It is also dropped under `only_known` when `_Known` says unknown. Known means a manifest or a dossier key (`dossier_key.read_all`, read at most once per run) names the same type plus folder name or number.
   - For a source with no dossier folder (units/free folders), a second folder with the same case-folded name is skipped with the log line `"FREE FOLDER DUPLICATE: … — skipped."`.
   - The poll keeps only what `_in_poll` accepts: no manifest, a manifest `folder_time` different from the folder time, or `time_rule.is_active(entry.newest, now, times.active_days)`. The folder time is that of the case folder itself, so a change that only touches a subfolder of a dormant case is picked up by the next sweep. The folders it leaves out go on as `seen`.
   - The order comes from `_order`: `name_rule.sort` by source rank, highest number first, with collection-folder cases last.
7. `_Cycle.due_items`:
   1. `dossier_assignment.assign` runs once for all candidates, with the folders the poll left out as `seen`.
   2. An assignment with no dossier is added to `overlooked` as `"<type> <folder name>: <reason>"`.
   3. `ask_stop` before each case is listed: if `stop` says so, the run goes on with step 9 and ends as `INTERRUPTED`.
   4. `case_read.list_files` runs. A `domain.Environment` here sends the case to `overlooked` (`run.read_error`).
   5. Without `--all`, `case_read.due()` must return a reason. If the reason is `WITHOUT_RESULT`, it counts only in the sweep (`Reason.only_in_sweep`). For a case that is not due, the sweep only brings the folder identifier in `key.json` up to date (`dossier_assignment.identifier_catch_up`): a restored backup or a new server gives every folder a new one.
   6. Cases with `Reason.FOLDER_CHANGE` come first, then all others, each by the newest file or folder time, descending.
   7. Sweep only, without `--one`: `start_check.volume_lines` asks each volume once more, by the rule of the start check: one that cannot be listed or has no content (a mount point without its share) is gone. Then the quote search waits (step 9).
   8. Sweep only, still before reading: `folder_directory.maintain(round_)` as a by-product.
8. `read_all`, the loop over the due cases (only the first one with `--one`): `ask_stop`, then `_Cycle.read`, then `case_read.read`. Every `OVERVIEW_S` (one hour) `web_output.maintain` runs for the cases read since.
   - `Environment`: the case goes to `failed` and a warning is logged.
   - Any other `Exception`: the case goes to `failed` and an error with traceback is logged.
   - `was_read=False` (case given up at this state): the case goes to `failed` with `run.twice_failed`.
   - Otherwise the case goes to `was_read`.
9. By-products, each in `log.by_product`:
   - `_Cycle.link`, only at the end of a sweep that was not interrupted, without `--one`, and if no volume was gone after listing (`start_check.volume_lines`) and no case failed while reading: `quote_search.search(round_)` over all cases. Otherwise it waits for the next sweep. A case given up and a single folder that cannot be listed do not hold it up.
   - `_Cycle.afterwards`, also after an interruption: `web_output.maintain(round_, book=…, process=dossier_ids)` for the cases read (or linked) since the last time. If nothing was read but the clean-up changed something, `web_output.overview_write` runs instead; without any work only `web_output.settings_write` runs: the two files that follow the settings, dossier structure and customization, each written if it changed. See [rendering.md](rendering.md).
10. Write `RUN_FINISH`. The text is `None` when the outcome is `FINISHED`. Otherwise it is the notice. Inside the lock, `RunImpossible` becomes `IMPOSSIBLE` and any other exception becomes `FAILED` (`run.failed`, traceback in `error`).
11. The lock is released in `finally`. A run writes no heartbeat and starts no daemons (that is the tick's job, see [service.md](service.md)).

### Single case (`run.case` → `_locked` → `_one`)

1. `settings.start(config)` → `module_directory.for_round` → `locations.compose` → `start_check.require`. A failure raises `RunImpossible`. The result is `Outcome.IMPOSSIBLE`, and nothing goes to the lock or the ledger. Text: `impossible_text`; a failed start check uses catalog key `run.start_check_failed`.
2. Take the lock. If it is held: `OCCUPIED` with notice `run.case.occupied` and nothing else.
3. Write `RUN_BEGIN` (process `HAND`, run type `case`).
4. `run.find(round_, location, search)`:
   - `name_rule.find` over all `_candidates`, by number, folder name or last path member.
   - Otherwise, if `search` matches `dossier_key.DOSSIER_ID` (12 hex characters), the dossier key gives type plus folder name, then the manifest (the only place that knows the ID of a free folder).
   - Locked and excluded folders do not exist for `find`. `starting_at_year`/`only_known` do not apply.
   - No hit gives `UNKNOWN`. More than one hit gives `AMBIGUOUS` (`Result.hit` = folder names).
5. `dossier_assignment.assign([folder])`. With no dossier the result is `OVERLOOKED`. Steps 6 to 8 are `run.read_again`, which the inbox requests use too.
6. `case_read.list_files`. An `Environment` gives `FAILED` (`run.case.read_error`).
7. `ledger.once_more_enter(book, dossier_id, who="von Hand")` (`FROM_HAND`). This resets the two-attempt tally for the dossier. `errors_clear` then removes `_Parts/errors.md` (documents count anew; a failure only logs a warning).
8. `case_read.read` with `again=True`, always, even if the case is unchanged; files with failed pages are read again (see [Missing pages](#missing-pages-in-the-read-text)).
   - An exception gives `FAILED` with traceback.
   - `was_read=False` gives `FAILED` (`run.case.twice_failed`).
   - Otherwise `WAS_READ` (`run.case.was_read`, `Result.dossier` = dossier path).
9. Write `RUN_FINISH` (text `None` only for `WAS_READ`). The lock is released.

No quote search, web output or folder directory runs after a single-case run.

```mermaid
sequenceDiagram
    participant S as "service round / CLI"
    participant R as "flows/run.py"
    participant L as "ledger.sqlite"
    participant A as "dossier_assignment"
    participant C as "case_read"
    participant P as "read_pipeline"
    participant M as "manifests/ + texts/"
    S->>R: traverse(run_type, stop)
    R->>R: locks.take(running/ingest.lock)
    R->>L: RUN_BEGIN
    R->>A: assign(all candidate folders)
    A-->>R: Assignment (dossier ID, path, marker)
    loop each due case, until stop() says so
        R->>C: read(assignment, items)
        C->>L: attempt type "case" (tally, open/close)
        C->>P: check_totals + read(jobs)
        P->>M: text_cache.read / store
        P->>L: attempt type "read" per content
        C->>C: full-text sheets, document index, inventory, page (dossier_publish)
        C->>M: manifest.write (last, atomic)
    end
    R->>L: RUN_FINISH (text or null)
```

## Finding cases on the volumes (`run._candidates`, `_Walk`)

- The sources are `location.sources` (composed from `storage.sources`). Each source has `volumes`, and only volumes whose `type` equals the source type are walked.
- Per volume, `name_rule.checker(type, volume.path, storage.sources, own_folders.blocklist(…))` filters locked folders (entries of `storage.blocklist`: `type`/`rel_path`/`identifier`) and excluded folders (source `exclude`). The program's own folders (memory, work folder, log folder, inbox) that lie on a volume count as locked there without an entry (`storage/own_folders.py`), also if the config names them by another drive letter, share, short name or through a link. Memory, work folder and log folder always count; only the inbox is left out if it is the memory or lies in it. Under Linux a mount of its own counts too: if the folders above do not lead to the volume, the mount table (`/proc/self/mountinfo`) decides, by file system or by `//server/share` (CIFS) or `server:/export` (NFS). The server has to be written the same way in both mounts; a name and an IP address count as two servers. If the table cannot be read, the folder counts as lying elsewhere. A junction on the volume that leads to an own folder is not left out; the permissions check reports it. The server is asked once per volume, own folder and round. If it cannot be told whether the memory, work folder or log folder lies on the volume, the volume is not read (`Environment`). An inbox (`machine.exchange`) that is gone, or whose server is gone, stops nothing: only its path counts then, with one warning per round in the log. If it lies on the volume under another name, it may be read in meanwhile; the next sweep that reaches it cleans that up. The memory of another area is not recognized. Filtered folders are skipped together with everything below them. A lock holds only for its own volume: a folder below it that is entered in `machine.volumes` itself is walked from there and needs a lock of its own. The same locks keep originals from being sent ([questions-on-the-road.md](questions-on-the-road.md)).
- For each top folder (`file_store.subfolder`), `_Walk.top`:
  - Source `only_text` makes every folder a unit (free folder) of that source. The files lying directly in such a volume form one more free folder, `<volume> (loose files)` in the set language (`dossier_assignment.loose_name`); a real folder of the same name wins.
  - `name_rule.collection_folder(name, rule)` checks the first `collection_folder` rule whose `pattern` matches the start of the name (case-insensitive, empty patterns skipped). `starting_at_year` works only if the pattern has a named group `year`. On a match, the walk descends `depth` levels (checker applied). The candidates are the folders at that level, and their folder name is the relative path `a/b`. A collection folder that cannot be listed yields nothing for this run (warning `"Collection folder passed over"`).
  - Otherwise `name_rule.classify`:
    - `CASE` (number pattern hit, or `without_number = "as_case"`) gives a case. Number and name come from `name_rule.split`.
    - `FREE_FOLDER` (`without_number = "general"`) is credited to the source whose `dossier_folder` is empty and whose volumes contain this volume. Without such a source it is ignored.
    - `WITHOUT_NUMBER` is silent. Only the night reconcile reports it (see [reconcile.md](reconcile.md)).
- Name of a free folder (`name_rule.unit`): on the first own volume of the `only_text` source its path, on every other volume `<volume> – <path>`. The volume is called by its `name` in the settings, otherwise by its folder, share or drive letter; characters that folder names may not contain become `_` (`name_rule.volume_label`).
- Each candidate is a `_Candidate(case=domain.Case, folder=dossier_assignment.Folder(type, folder_name, path, identifier, time), time=folder time, collect)`.

Example from the demo data: `demo/projects/P-2026-014 …` is a case of the projects source with number `P-2026-014`.

## Assignment to dossiers (`vbkb/tasks/dossier_assignment.py`)

`assign(folder, round_, book, seen)` runs once per run, before anything is read or created. `seen` are the folders the poll left out; they get no assignment and only show where a renamed folder is now.

- **Known:** a manifest names type and folder name (`manifest.to_rel_path`), and the dossier exists under the remembered `header.dossier` name. The key of this dossier is read only if the folder time differs from the manifest or a second manifest carries the same one (`_other_folder`). If it names the identifier of another folder, the folder counts as unknown.
- **Unknown:** all dossier keys are read once (`dossier_key.read_all`), and `key_rule.distribute` decides:
  - by path: a key with the same type and folder name, unless the identifier of the folder belongs to another dossier;
  - otherwise by identifier, only if the number is the same;
  - otherwise `NEW`. Several candidates are never guessed or merged.
  - `OVERLOOKED` means the dossier belongs to another folder in this run (`assignment.key_taken`).
  - If the keys are unreadable, every unknown folder is overlooked (`assignment.keys_unreadable`). Duplicate keys (copied dossier) produce a warning, and the first dossier wins.
- **Another folder on the old path:** the dossier stays with its own folder, and the folder now on its path gets an empty dossier of its own (`NEW`, with a warning that names the owner). Notes are carried over by a person. This holds in two cases:
  - Swap: in the same run exactly one folder carries the remembered identifier and claims the dossier.
  - Rename (`key_rule._renamed_to`): exactly one other folder of the type, in the run or `seen`, carries the remembered identifier and lies on the same volume.
  - Limits: a single case and a request pass no `seen`, and folders dropped by `only_known` or `starting_at_year` are not in it. The rename is not noticed there, and the new folder gets the old dossier by its path.
- **Marker** (`_Run.marker`): the dossier folder must be named after the file-store folder by the bracket rule (`key_rule.fits` / `key_rule.dossier_name`) and must lie under the dossier folder of its type.
  - If it does not fit, the folder is renamed or moved in one step, but not if its key carries another dossier ID (`Marker.CATCH_UP`). The case is then due, because the manifest still has the old name.
  - If the rename fails, `Marker.FAILED` is set, the case is still read, and the next run retries.
  - Existing dossiers are processed before new ones, so a name freed in the same run can be reused.
- **New:** `dossier_key.new_dossier_id()` gives 12 hex characters, and the name is the first free name (`Marker.NEW`, `new=True`). The dossier is created only while reading.
- **Free folder** (source without `dossier_folder`): `Marker.FREE_FOLDER`. The path is `<memory>/<dossier_folder or type>/<folder name>` (`dossier_sheets.free_folder`; names that not every operating system can carry are cleaned). The ID comes from the manifest, otherwise from the last `case` attempt in the ledger for this folder name that has no manifest, otherwise a new one.
- `key(assignment, round_)` builds the `dossier_key.Key` (dossier_id, number, type, path, folder_name, folder_identifier) that `case_read` writes.

## Reading a case (`vbkb/tasks/case_read.py`)

- `list_files(folder, round_)` calls `file_store.file_list`; for the loose files of a volume it lists only the files directly in it. The locks and excludes are those of the volume the folder is read from (`volume_root`), also if volumes lie in one another or two sources share a path: for a case the volume of its own type, reached by going up its folder name; for a free folder the volume that gives it its present name, otherwise the innermost one above it. It ignores `read.ignore_file_names` (default `thumbs.db`, case-insensitive) plus `_Notes.md`. Office lock files `~$…` and symlinks are always missing (symlinks are never followed). Blocked/excluded subfolders are not entered and are missing with everything below. An unreadable folder raises `domain.Environment`.
- `state(items)` is SHA-256 over folder time plus `(rel_path, date, size)` per file. It is the attempt unit `domain.AttemptCase(folder_name, state)`.
- `due(assignment, items, round_)` returns the first reason that holds, or `None`:
  - `MANIFEST_MISSING`
  - `FOLDER_CHANGE`: the dossier has another name or the folder another type than in the manifest (the AI round finds the dossier by these two), or `change.due` finds another path, folder time, file set, date or size. Contents of packed files do not count.
  - `RATING_DEVIATES`: the imprint of the settings differs.
  - `WITHOUT_RESULT`: the manifest names a file without result.
- The rating is computed by `change.rating(round_.value)` over `read.core_documents`, `features.archives.enabled`, the `read.*` lists, `read.series_enabled` with the version of the series rule, `read.ocr_pages` and the checksum of the page shape: `dossier.page` together with `dossier.header_fields`, without header fields `dossier.page` alone. Its keys are `manifest.RATING_FIELDS`.
- `read(...)`:
  - `attempt.tally(kind=CASE, …)`. If `abandon` is set (`tally_rule.LIMIT` = 2 unsuccessful attempts at the same state since the last "once more"), the case is not touched and `was_read=False`.
  - Otherwise the work runs inside `attempt.attempt(...)`: `_Read(...).execute()`.
  - The extras follow the config (`from_round(round_)`): `Sidecar` if `features.sidecar.enabled`, parties if `features.parties.enabled`.

`_Read.execute` order:

1. Read the old manifest (for checksum reuse).
2. Dossier: `scaffold()` writes `_Parts/key.json` and creates what is missing: dossier folder, state in `_Parts`, `_Notes.md` template, subfolders with placeholder `_Folder.md`. If the existing key carries another dossier ID, it raises `domain.UnitError` and nothing is written. Free folder: `dossier_sheets.free_folder_create`.
3. `file_read`:
   1. `read_pipeline.check_totals`.
   2. Series proposal (`series_rule.proposal`, with thresholds `read.threshold_series*`).
   3. Read everything whole in one go, series and packed files too. Only series without a reader (photos) stay unread and appear in the manifest with their name only.
   4. `series_rule.decide` from the beginnings of the texts; it decides only what the AI leaves out.
   5. `_classify` builds the manifest lines, `without_result` and `not_readable`.
   Then the case folder is asked for once more: if the volume went away meanwhile, that is `Environment`, without a manifest.
4. `sheets`: delete the orphaned full-text sheets, then write the new and changed ones (see [Full-text sheets](#full-text-sheets)).
5. Extras, each in `log.by_product`, so they never cost the case:
   - `occurrences` (parties, `parties_occurrences.find`, stored in the manifest; see [data-and-storage.md](data-and-storage.md)); after it `manifest_build`
   - `document_index`, which writes `_Document_Index.md`. Keywords come from the AI cache; facts come from it only if the page shape has a facts section.
   - for dossiers, `sidecar` (list of logs and images, file `features.sidecar.file_name`).
6. Dossiers only: `publish`, through the gate `dossier_publish.change` (below). It sets state `type`, `num`, `name`, `folder_path`, `count_documents`, `still_not_incorporated` and the text block `inventory`. A failure here fails the case.
7. `manifest.write(work_dir, new)`. This is **last and atomic**. If the run aborts before it, there is no new manifest and the next run reads the case again.

`still_not_incorporated` is the day of the newest core document (`read.core_documents`) whose checksum is not in state `base`. It is set only for a dossier that is already filled.

## Read pipeline (`vbkb/tasks/read_pipeline.py`)

```mermaid
flowchart TD
    A["check_totals: per file"] --> B{"(rel_path, date, size) in old manifest?"}
    B -- yes --> C["adopt checksum"]
    B -- no --> D["file_store.checksum_read (full read)"]
    D -- Environment --> W["Without (not in ledger)"]
    C --> E["read(jobs): dedupe by checksum"]
    D --> E
    E --> F{"text_cache.read(checksum), not cut below today's page limit, no failed pages on a request?"}
    F -- hit --> G["WasRead from_cache=True, no ledger line"]
    F -- miss --> H["attempt.tallies"]
    H -- abandon --> I["Without(abandon=type)"]
    H -- suspicion --> J["read one by one"]
    H -- normal --> K["ThreadPool(machine.worker)"]
    J --> L["reader.read in attempt type read"]
    K --> L
    L -- ok --> M["text_cache.store + WasRead"]
    L -- error --> N["_classify: Environment / Timeout / UnitError -> Without"]
    E --> O["containers (packed files, mails if archives on): one after another"]
    O --> P["archives.content / mail reader -> members -> same path per member"]
```

- `Job(rel_path, path, checksum)`. Identical contents are read once, and duplicates get a copy of the result under their own path. Only a text that is read again and still misses pages is tried anew at each archive it lies in.
- A text in the text cache is read again only for missing pages (see [Missing pages](#missing-pages-in-the-read-text)). An entry without reader (`ohne-leser`) counts as missing once the same content has an extension that can be read or is a packed file (`read_pipeline._Engine.look_up`).
- Workers: `values.worker()` from `machine.worker`. `_parallel` keeps the input order. A base exception (crash) stops new work and propagates.
- Every read is wrapped in `attempt.attempt(kind=READ, unit=AttemptFile(rel_path, checksum))`. The tally counts by content across paths and cases.
- `_classify(error, path)`:
  - `Environment`/`Timeout` pass through.
  - A `reader.ToolError` with an exit code from outside (`ToolError.from_outside`: `reader.FROM_OUTSIDE_FINISH`, negative) becomes `Environment`.
  - `PermissionError`, `FileNotFoundError`, `TimeoutError` and `ConnectionError` become `Environment` ("access failed").
  - A file that is not readable right now becomes `Environment` ("file not reachable").
  - Everything else becomes `UnitError` (an error of the file).
- `Without.warning` texts: `"took too long — …"`, `"… — not remembered, stays open for the next run"`, `"could not be read — …"`, `"unreadable — given up after N unsuccessful attempts (type)"`.
- In `case_read._result_line`:
  - Environment/timeout/first error: the file goes under `without_result`. A member of a packed file is listed under the path of the packed file.
  - First `ERROR`: the file is also marked "not readable".
  - Abandoned: a line with a warning, "not readable", and no `without_result` entry.
  - A file whose checksum could not be formed has no line at all.

### Containers (packed files and mails)

- `is_container`: extension in `archives.EXTENSIONS` = `zip, rar, 7z, tar, tgz, gz`, or, if `archives` is enabled, an extension in `read.mail_extensions` (default `msg`, `eml`). With `archives` off, a mail is a plain file.
- Packed files with `features.archives.enabled` off get an entry with warning `"feature archive off — content not read"` and text source `"baustein-aus"`. It is never cached.
- Nesting beyond `features.archives.depth` (default 3) gets `"nested too deeply, content not captured"`, text source `"zu-tief"`.
- `archives.content` returns the table of contents (path, size, date, checksum; kind `archive`).
  - ZIP and TAR (`tar`, `tgz`, `gz`) are read in-process (`zipfile`/`tarfile`; text source `zipfile`/`tarfile`). Directories are not listed. ZIP member names without the UTF-8 flag are decoded as UTF-8, else CP850/CP1252 (more umlauts wins).
  - RAR, 7z and ZIP with rare methods go through `machine.tar` (text source `tar`): unpacked completely into a work folder, checksums formed there; deadline `features.archives.deadline_s` (default 1800). Symlinks and hardlinks are left out (warning `archives.links`). A missing program is `Environment`, an exceeded deadline `Timeout`.
  - A broken packed file gets an empty table of contents plus warning `archives.not_readable`. Encrypted ZIP members are dropped (warning `archives.encrypted`).
  - Members are stored without their folder part, each in a subfolder of its own (empty/`.`/`..` name becomes `file`).
- Members are read like loose files under `<packed file> › <path>` (`ARCHIVE_SEPARATOR = " › "`). A member that is itself a packed file is opened recursively (level + 1, limit `features.archives.depth`). Only members that are missing in the cache, are not given up and have a reader are extracted (`_Fetch`, in one batch) into `<work_dir>/running/archives/tasks_<pid>_<hex>/h<n>/`. This folder is removed afterwards. Mail attachments are fetched with `reader.attachment_fetch`.

### Readers (`vbkb/tasks/reader.py`)

- `read(path, values)` reads the whole text; it dispatches by extension, after these checks in order: Office lock file, no reader, empty file. `EXTENSIONS` = pdf, docx, xlsx, xlsm, xls, doc, txt, csv, md, msg, eml. Kind = extension (`text-pdf` for PDF, `xlsm` becomes `xlsx`).
- Mails (`.eml` via `email`, `.msg` via olefile) yield subject, sender, mail date and attachment list (name, checksum) into the manifest entry, plus the attachments as container content.
  - `.eml` text (`_eml_shown`): all visible `text/plain` and `text/html` parts in order, joined by a blank line, not into attached mails. Of a `multipart/alternative` one version: plain before HTML, unless it is empty. A named inline text part gets `[name]` in front and stays an attachment; one part alone stays exactly as it is. If the mail text itself has an unknown character set, the read fails.
  - `.eml` attachments (`_eml_files`, for the attachment list and the container content): what `iter_attachments` names, without text parts that stand in the text and are unnamed or the first text of a version of a `multipart/alternative` (also with a name); then files inside any version of a `multipart/alternative`, each once. Embedded images there do not count, nor do style sheets, RTF versions (`text/rtf`) and calendar parts unless marked as an attachment. A further text part with an unknown character set stays an attachment.
  - Only the container content (`_eml_layer`, `_eml_parts`) opens nested multiparts, reads just the signed content of a signed mail (the signature is no attachment there) and goes into attached mails; the text parts `iter_attachments` names in those stay attachments.
- Special text sources (literal values):
  - `"lock_file"` (Office `~$` file)
  - `"ohne-leser"` (no reader: name only, warning `"no text extractor for .<ext>"`)
  - `"leere-datei"` (empty file)
  - `"kein-ocr-grossformat"` (scan whose first page exceeds `read.ocr_max_edge_inch`; kind `scan-plan`)
  - kind `"ohne-endung"` for a file without an extension
- PDF:
  - Text comes from `pdftotext` (`machine.pdftotext`).
  - If the whole text is below `read.scan_threshold_char` (default 20 real characters), the file is a scan: OCR of the first `read.ocr_pages` pages (default 30, 0 = all; `truncated` and a warning if more; pypdfium2 renders a gray PGM at 300 dpi, Tesseract with `--dpi 300` `machine.tesseract` and optional `machine.tessdata`, language `read.ocr_language`, default `eng`), kind `scan-pdf`, source `ocr`. Each OCR page starts with `===== Page N =====`. Only pages with an image or vector drawing are recognized. Each Tesseract call runs with `OMP_THREAD_LIMIT=1`: pages are already recognized in parallel.
  - A single page larger than `read.ocr_max_edge_inch` (default 17) is skipped with a warning and does not count towards the limit.
  - A page that fails in PDFium (also when it cannot even be loaded) or Tesseract (one attempt) is named in the warning (`truncated`), the other pages stay. In a text PDF, a page that cannot be loaded but has any text from `pdftotext` keeps it and has not failed. If the first `OCR_GIVE_UP_PAGES` = 3 pages all fail, the rest is not tried. Without any recognized page a scan fails with the error of the first page; a text PDF keeps its text, and the warning names all pages not read. If PDFium cannot open a text PDF at all, its text stays too, and the warning names the pages with too little text as possibly scanned; a scan fails. Errors of the machine (`Environment`, `OSError`, `MemoryError`, a tool ended from outside) abort the file.
  - In a text PDF, pages below the threshold that contain an image or drawing are OCR'd, with the same limit.
- Word `.docx` uses python-docx. `.doc` uses LibreOffice (`machine.soffice`, deadline `read.deadline_soffice_s`, never two at once, profile under `<work_dir>/running/reader/_soffice_profile`). Excel uses openpyxl/xlrd (`read.xlsx_max_lines`). Excel values are the last saved ones (no formulas). Plain text (txt, csv, md; text source `klartext-<charset>`) is capped by `read.plain_text_max_bytes`.
- Truncation: `read.text_max_char` (default 10,000,000). `pdftotext` uses deadline `read.deadline_text_s`, Tesseract `read.deadline_page_s` per page.

### Missing pages in the read text

A PDF can open normally by hand while its full-text sheet says that pages are missing. The sheet names the reason in a callout before the text, or in the placeholder if no page could be read:

| Reason | Text cache entry | What helps |
|---|---|---|
| Recognizing a page took longer than `read.deadline_page_s` (default 60 s), for example because the machine was busy. The pages stand in a sentence of their own that names the setting. | `pages_failed` | Have the case read once more. If it happens repeatedly, the administrator raises `read.deadline_page_s`. |
| The page failed in PDFium or Tesseract | `pages_failed` | Have the case read once more; if it fails again, save the file anew. |
| The file has more pages to recognize than `read.ocr_pages` (default 30) | `ocr_limit` | The administrator raises `read.ocr_pages` (0 = all). |
| The page is larger than `read.ocr_max_edge_inch` | – | Not read; reading again changes nothing. |

- **In the log**, every freshly read file with failed pages gets a warning with case, path and the warning of its text (`case_read._Read.file_read`).
- **Reading the case again** puts the pages into the full text only. A content the AI has already evaluated is not asked again because of its new text (`task_list.open_questions` goes by the checksum), so its keywords and facts, and what the dossier took from it, stay as they are.
- **Failed pages** make no case due. Only reading the case on request does it: a deep scan or dossier request or `vbkb run --case` (`run.read_again`, `again=True`). It reads exactly the files with failed pages again, the other texts come from the text cache.
- **Cut-off pages** are read by themselves: a changed `read.ocr_pages` makes every case due, and only texts that were cut off at a lower limit are read again (`_Engine.more_allowed`). The case stays due until that worked or was given up.
- In both cases the new text replaces the old one only if no page recognized before is lost (`_Engine.read_whole`, by the `===== Page N =====` marks); a loss is a failed attempt like any other. After a failure the text so far stays with its warning (`_Engine.keep_cut`).
- A scan without any recognized page has no text cache entry and gets a placeholder; if the deadline per page was the reason, it names the setting (`Without.page_late`). The next sweep tries again; after two failed attempts it is given up until the case is read on request.
- A text cut off at another limit (`read.text_max_char`, `read.xlsx_max_lines`, `read.plain_text_max_bytes`) is not read again when that limit changes.

## Full-text sheets

`_Read.sheets` in `vbkb/tasks/case_read.py` decides, `vbkb/storage/analyses.py` writes. A sheet is written whole and atomically, before the manifest.

**Which files get one:** every file with a reader, also members of a series. A file whose checksum could not be formed gets none, not even a placeholder; an existing sheet stays. Contents of packed files and mails get one only if they count as a document (`document_rule.tally`): a content that also lies loose in the case gets none, and of several copies in packed files only the least nested one does.

**Name** (`analyses.path`):

| File in the case | Sheet in the dossier or free folder |
|---|---|
| `a/b/x.pdf` | `a/b/Analysis_x.pdf.md` |
| `c/y.pdf` in the packed file or mail `a/b/x.zip` | `a/b/Analysis_x.zip › c › y.pdf.md` |

A name that had to be cleaned or cut carries a piece of a checksum before `.md` and so stays unique (`rel_path_text.own_name`).

**Header:** `type: deep_scan`, `source` (path in the case), `kind`, `text_source`, `truncated`, `scanned_at`, `source_hash` (checksum of the original), `tags`. Below it stand the title, the source line (with a link to `_Project` only in a dossier), a warning of the reader as a callout, and the whole text from the text cache in a fenced block.

**Placeholder** (`analyses.placeholder_write`): for a file without result. The header has `reason` instead of `text_source` and `truncated`; the body is one sentence with a hint.

| `reason` | Meaning |
|---|---|
| `environment` | the machine or the access was the problem; provisional |
| `timeout` | a deadline ran out; provisional the first time |
| `error` | the file could not be read |
| `crashed` | given up after crashes at this file |

A placeholder never replaces the full text of the same content.

**What is written** (`_outdated`, against the last manifest): a sheet is skipped only if the text came from the text cache, the line of the file in the manifest is the same, the file was not under `without_result`, and the sheet is there. Without an old manifest all are compared. If only `scanned_at` would change, the file stays untouched.

**What is deleted** (`_orphaned_delete`, before writing): sheets of files in the old manifest that get none any more. Without an old manifest, or if it names a container without result (whose contents it does not know), the sheets in the dossier are listed instead. A file that is without result now, or lies in such a container, keeps its sheet. Sheets whose original is gone are also removed by the [clean-up](#clean-up-sweep-only-vbkbtasksclean_uppy).

**Sheets of a person:** only a file with `type: deep_scan` in its header is replaced or deleted. Anything else under such a name stays; if a sheet should be written there, a warning goes to the log.

**Locked sheet:** it costs only itself. Its file goes under `without_result` (with `was_read` if the text itself is there), and the next sweep tries again. If the dossier folder itself is not reachable, the case ends as `Environment`.

## Clean-up (sweep only, `vbkb/tasks/clean_up.py`)

`in_sweep(round_)` checks the whole stock against blocklist and excludes. There is no "list changed" flag, and the poll never cleans up. The locks and excludes are those that apply when reading the same folder (`case_read.volume_root`).

**Dossiers** (from their keys):

- **Fully locked/excluded** (`_exclude`):
  - Deleted: `_Document_Index.md`, `_Project.html`, the sidecar list, all full-text sheets of the program, empty subfolders, and the findings of the workstations for this dossier in the inbox.
  - The state gets `excluded = <today>` through `dossier_publish.change`, which rebuilds the page.
  - Kept: page, `_Parts`, notes and parties.
  - The manifest is deleted **last**, so an aborted clean-up resumes in the next sweep.
- **Free again** (`_release`): the `excluded` mark is removed, and the case is then read like any other.
- **Subfolder locked by name** (`_blocked_subfolders`): its full-text sheets and the empty subfolders go. The path alone shows it, so this also works if the server is unreachable or has a new name.
- **Original gone** (`analysis_clean_up`): full-text sheets whose original is missing, or lies in a subfolder locked by its identifier, go. Nothing happens if the case folder is unreachable. The dossier is skipped, with a log line, if the folder now on its path is not its own or that is in doubt (`_with_other_folder`).
- A vanished **case** folder is never cleaned up, because a rename or move gets a new path.

**Free folders** (`_units`, from the manifests without `dossier`): the folder in memory and the manifest are deleted in these cases:

| Case | Condition |
|---|---|
| Locked or excluded | Goes completely, also with files of a person in it and with the server unreachable. A free folder that only counts as locked because it is now a folder of the program itself is treated like one that is gone: with files of a person in it, it stays, with a warning. |
| Gone from the server (`_vanished`) | Only if the volume is reachable. The loose files of a volume go with the last of them, or when their entry has another name. |
| Called differently (`_renamed`), for example after a new volume name | Only once it is read under the new name and all its full texts are there too. |

- In the last two cases the folder stays with its manifest if it holds a file that the program did not write or cannot read (`_by_hand`). A warning names it, and the reconcile reports it as `NL-20` (see [reconcile.md](reconcile.md)).
- **The folder is a dossier:** if the source was switched between search only and cases, an excluded entry loses only its machine text; page, `_Parts` and notes stay. The same holds for an excluded dossier whose source is for the search only today.
- **Subfolders locked by name** are cleaned as in a dossier.
- **Volume in a volume:** a lock of the outer volume never removes an entry whose folder lies on the inner one.
- **Volume taken out of the settings:** its free folders stay, a warning names them.

**Files that cannot be read or deleted:** a single one (other character set, open, write-protected) stays and is named in a warning; the rest is cleaned up, and the next sweep tries again. An excluded free folder keeps its manifest until nothing locked is left. If nothing at all can be written in the folder concerned, the clean-up ends as a failed by-product.

## Folder directory (sweep only, `vbkb/tasks/folder_directory.py`)

`maintain(round_)` rebuilds the directory of all folders (no files) and writes it through `web_folder.folder_directory_write`, atomically and only if it changed. Rules:
- The volumes of every source are walked, each under its own type, those for the search only included.
- The walk goes down to each recognized case. Below an unrecognized folder, one with a number in its name counts as recognized at any depth; below a free folder none does.
- Free and unrecognized folders are listed down to `features.folder_directory.depth` (default 4).
- Collection folders are listed with all years.
- Locked/excluded folders are left out.
- A folder below the volume root whose listing is denied (`PermissionError`; on Windows only error 5) stays in the directory without anything below it; a warning is logged and the walk goes on.

`features.folder_directory.enabled` is on by default. The workstation navigation searches the directory for folders above the cases, for names and for free folders, and the filing from the road finds its target in it. If it is off, the directory is removed. `maintain` returns `Outcome` `WRITTEN`/`UNCHANGED`/`REMOVE` (was removed)/`DISABLED` (off, nothing there)/`UNREACHABLE` (a volume cannot be listed, or a folder below it fails with any other read error: the old directory stays).

## Publishing the dossier (`vbkb/tasks/dossier_publish.py`)

- `change(dossier, calculate, dossier_id, values)` is the **only gate** from parts to the page `_Project.md`.
  - It runs under the dossier lock `_Parts/.lock` (`dossier_parts.change`; short lock, re-entrant).
  - `_belongs` checks `key.json` first. Another dossier ID raises `UnitError`, and nothing is written.
  - `calculate(parts)` returns a `dossier_parts.Change` (state fields, text blocks). `None` means no change.
  - The page is rebuilt from the parts, the contradictions with their settling lines in `_Notes.md`, and the page shape (`dossier.page`, `page_shape.shape`; see [rendering.md](rendering.md)) and written only if its text changed.
  - If the page shape is invalid, the parts are written, the old page stays, and a warning is logged.
  - All writes are all-or-nothing.
- The page section on the processing shows the line of `_Parts/edit.md` and below it that of `_Parts/errors.md` (documents the AI has given up; written by `tasks/document_errors.py` in the AI round, see [ai-round.md](ai-round.md)). The web page shows the `errors.md` line above the files.
- Page references are listed only for sheets that exist: `_Notes.md`, `_Document_Index.md`, `_Parties.md`, then the caller's lists (sidecar file), then `refs`.
- `values(round_, lists=…)` reads the page shape, `dossier.field_type`, `dossier.findings_filter`, `dossier.web_folder`, `dossier.list_columns` and the locations.
- `web_page(...)` writes `_Project.html` from the manifest, page, parties and AI-cache keywords. Ingest does not call it directly, because the manifest is written after publishing. `web_output.maintain` calls it after the run. There is no web page without a manifest, and none for an `excluded` dossier. See [rendering.md](rendering.md).

`vbkb/tasks/dossier_session.py` and `vbkb/storage/working_copy.py` (`<work_dir>/running/session/<dossier ID>/`) belong to the AI round. They write AI parts through the same `dossier_publish` gate and are not called by ingest. See [ai-round.md](ai-round.md).

## Locks, files and ledger

| Item | Path / name | Notes |
|---|---|---|
| Ingest lock | `<work_dir>/running/ingest.lock` | `locks.take`, no waiting (also refused if the same process holds it). OS file lock, released by the OS on crash. Content `<pid> <time>` is for diagnosis (`locks.holder`). Also taken by inbox requests. |
| Dossier lock | `<dossier>/_Parts/.lock` | short lock, 10 s deadline (`locks.SHORT_DEADLINE_S`) |
| Manifest | `<work_dir>/manifests/<dossier ID>.jsonl` | JSONL lines: `header`, `folder`, `file`, `without_result`, `series`, `series_reject`, `duplicate`, optional `occurrences`, `end` with the line count. An invalid manifest counts as missing; an unreadable one raises `OSError`. Holds no file text and no folder identifier. |
| Text cache | `<work_dir>/texts/<sha256>.json` | whole text only, never errors. Atomic write. A failed store only logs a warning. No reader version: improving a reader means deleting entries and the manifests of the cases by hand. |
| Scratch | `<work_dir>/running/reader/`, `<work_dir>/running/archives/` | removed after use; everything under `running/` may go when no process runs |
| Ledger | `<machine.log_folder>/ledger.sqlite` | events `RUN_BEGIN`/`RUN_FINISH` (process, run, run_type, text), attempts `case` and `read`, `once_more` lines. See [data-and-storage.md](data-and-storage.md). |
| Dossier files | `_Parts/` (`key.json`, `state.json`, `inventory.md`, `findings.json`, `edit.md`, `errors.md`), `_Notes.md`, `_Document_Index.md`, `_Project.md`, `Analysis_<file>.md` | `findings.json` holds the contradictions (see [data-and-storage.md](data-and-storage.md)); `edit.md` and `errors.md` come from the AI round and exist only when there is something to say; a "once more" removes `errors.md` |

Attempt semantics (`vbkb/rules/tally_rule.py`):
- `ERROR`, `TIMEOUT` and an attempt left open by another run (crash) count as unsuccessful. A crash does not count if a fault was detected after it and before the unit was tried again. A crash at a unit also sets `suspicion` (read one by one). `ENVIRONMENT` never counts.
- For cases, an open attempt never counts, because the file attempt carries the crash.
- Counting is per run and only after the last `once_more` of the dossier. At `LIMIT = 2` the unit is given up.

## Settings that steer ingest

- Sources and walk:
  - `storage.sources[]`: `type`, `dossier_folder`, `number_pattern`, `key_prefix`, `name_underscores`, `order`, `without_number` (`omit`/`as_case`/`general`), `only_text`, `exclude`, `collection_folder[]` (`pattern`, `depth`, `only_known`, `starting_at_year`)
  - `storage.blocklist[]` (`type`, `rel_path`, `identifier`)
  - volumes via locations (see [config-and-addons.md](config-and-addons.md))
- `times.active_days` (default 7): the poll's active window. Quiet window `times.quiet_window_start`/`_end` (22/6), `rest_days` (5, 6 = Sat, Sun) and `holiday` decide when the sweep runs.
- Machine: `machine.worker` (0 = all cores), `machine.tessdata`, `machine.pdftotext`, `machine.tesseract`, `machine.soffice`, `machine.tar`, `machine.work_dir`, `machine.memory`, `machine.log_folder`.
- `read.*` lists:
  - `ignore_file_names` (default `thumbs.db`), `mail_extensions` (default `msg`, `eml`)
  - `own_tasks_extensions` (only for the occurrences of the parties), `core_documents`, `series_folder`, `series_file_word`, `never_series_file_word`, `always_ingest`
  - `protocol_folder`, `image_folder`, `phases`
- `read.*` limits:
  - `text_max_char` (10,000,000), `ocr_pages` (30, 0 = no limit), `deadline_page_s` (60), `ocr_language` (`eng`), `ocr_max_edge_inch` (17), `scan_threshold_char` (20)
  - `xlsx_max_lines` (5000), `plain_text_max_bytes` (20 MB), `deadline_text_s` (600), `deadline_soffice_s` (180)
  - `series_enabled`, `threshold_series`, `threshold_series_folder`, `series_sample`, `series_similar`, `series_outlier_share`
  - `index_group_starting_at`, `index_group_names`
- Features:
  - `features.archives.enabled`/`depth`/`deadline_s`
  - `features.sidecar.*`
  - `features.parties.*`
  - `features.folder_directory.enabled`/`depth`
- Rating: a change of `read.core_documents`, `features.archives.enabled`, the `read.*` lists, `read.series_enabled`, `read.ocr_pages`, `dossier.page` or `dossier.header_fields` makes **every** case due (`RATING_DEVIATES`). Texts in the text cache are not read again, except those that were cut off at a lower `read.ocr_pages`.

## Failure behavior

| Situation | Effect |
|---|---|
| Config/locations/start check fail (by hand) | `IMPOSSIBLE`. No lock, no ledger line. |
| Lock held | `OCCUPIED`. Nothing written, no attempt, no "once more". |
| One file cannot be deleted or read during the clean-up | warning; the rest is cleaned up, the next sweep tries again |
| Clean-up, quote search, web output, folder directory fail | logged as a by-product failure. The run still ends `FINISHED`. |
| Keys unreadable | unknown folders are `overlooked` and retried next run |
| Case folder not listable | `overlooked` (sweep/poll) or `FAILED` (single case). No attempt. |
| Case fails (exception) | `failed` list and a `case` attempt with error. The next case continues. After 2 failures at the same state the case is not touched until the state changes or "once more" is entered. |
| One file fails | that file only goes to `without_result` (retried only in the sweep). The rest of the case is written. |
| Full-text sheet locked | its file goes to `without_result`; the next sweep tries again |
| Extras (index, sidecar, occurrences) fail | warning only |
| `dossier_publish` fails | case fails, no manifest written |
| Abort (Ctrl+C, crash) | propagates. `RUN_BEGIN` stays without `RUN_FINISH`. Lock and awake state are released. A missing manifest means the case is re-read next time. |

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/flows/run.py` | run kinds, lock, selection, poll filter, ordering, `find`, volume walk, by-products, system-log events |
| `vbkb/cli/__init__.py` (`run_from_hand`, `_sweep_or_poll`) | CLI flags, exit codes, printing |
| `vbkb/flows/service.py` (`read`) | sweep vs poll in the service round |
| `vbkb/rules/time_rule.py` | quiet window, `SWEEP_INTERVAL`, `is_active`, `last_sweep` |
| `vbkb/rules/name_rule.py` | number patterns, classify, collection folders, checker (blocklist/exclude), find, sort |
| `vbkb/rules/change.py` | due reasons, rating imprint, duplicates |
| `vbkb/tasks/dossier_assignment.py`, `vbkb/rules/key_rule.py` | folder → dossier ID, bracket naming, renames, free-folder IDs |
| `vbkb/tasks/case_read.py` | per-case pass: scaffold, read, full-text sheets, extras, publish, manifest |
| `vbkb/tasks/read_pipeline.py` | checksums, cache, tally, parallelism, error classification, containers |
| `vbkb/tasks/reader.py` | per-format text extraction, OCR, LibreOffice, mails |
| `vbkb/tasks/archives.py` | packed files: table of contents and extraction |
| `vbkb/storage/analyses.py` | full-text sheets: name, header, placeholder, deletion |
| `vbkb/rules/document_rule.py` | phase, core documents, which contents count as documents |
| `vbkb/rules/series_rule.py` | series detection |
| `vbkb/tasks/quote_search.py` | link between a case and its predecessor |
| `vbkb/tasks/clean_up.py` | sweep clean-up |
| `vbkb/tasks/folder_directory.py` | folder directory |
| `vbkb/tasks/dossier_publish.py` | gate for parts → page, web page |
| `vbkb/storage/manifest.py`, `text_cache.py` | formats and atomic I/O |
| `vbkb/render/wording/*.py` | all human texts (`run.*`, `assignment.*`, `heartbeat.*`) |

## Related docs

- [overview.md](overview.md): the whole system
- [service.md](service.md): service round, tick, daemons
- [requests.md](requests.md): inbox requests that ingest one case
- [ai-round.md](ai-round.md): AI fill of dossiers (`dossier_session`, `working_copy`)
- [rendering.md](rendering.md): page, document index, web pages
- [data-and-storage.md](data-and-storage.md): manifest, ledger, dossier layout
- [config-and-addons.md](config-and-addons.md): settings and locations
- [faults-and-alerts.md](faults-and-alerts.md): faults raised by a failed round
- [reconcile.md](reconcile.md): night reconcile (reports folders without a number)
