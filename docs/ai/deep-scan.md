# Deep scan and full text

## Purpose

The normal ingest (see [ingest.md](ingest.md)) reads cases at a shallow depth. The **deep scan**
reads *every* file of an already ingested case at depth `text_cache.FULL` ("full") and writes one
analysis sheet per file into the dossier (`<dossier>\<subfolder>\Analysis_<file with extension>.md`,
header `type: deep_scan`). Two triggers feed it, both under one lock, the **deep scan trace**:

- **Deep scan request**: a workstation drops `<inbox>\<case>.json`; the service re-ingests the
  case and deep-scans it at once (feature `deep_scan`).
- **Full text**: at night (quiet window), with a minute budget per service round, the service works
  through a queue of all ingested cases, dormant ones too, and folders without a case (feature
  `full_text`, requires `deep_scan`).

Code:

| File | Role |
|---|---|
| `vbkb/flows/deep_scan_trace.py` | The trace: lock, run events, `request_serve`, `full_text`, queue, stop check `Halt`, quiet window `rest` |
| `vbkb/tasks/deep_scan.py` | One pass over one case: `scan` → `_Cycle.execute` |
| `vbkb/flows/requests.py` | `deep_scan_serve` and `_Tasks.deep_scan`: one request = find folder, re-ingest, `deep_scan.scan`, notice, acknowledge |
| `vbkb/flows/service.py` | Calls the trace once per round (`_Round.requests`, `_Round.full_text_read`) |

## Entry points

There is **no CLI command** for the deep scan or the full text. Both run only inside the service
process (`vbkb service` → `service.launch` → round after round, see [service.md](service.md)):

| Caller | Function | When |
|---|---|---|
| `service._Round.requests` | `deep_scan_trace.request_serve(round_, service=True, meanwhile=checkmark)` | Step 3 of every round, before dossier requests |
| `service._Round.read` → `full_text_read` | `deep_scan_trace.full_text(round_, service=True, meanwhile=checkmark)` | Step 4, only if the nightly sweep is **not** due; followed by the poll |
| `deep_scan_trace._FullText.requests` | `requests.deep_scan_serve(...)` | Before each queue item and after the last, inside the full-text run |

Request files are written by workstations (the Claude skill on the user's computer, or the add-ons
in [questions-on-the-road.md](questions-on-the-road.md)); the inbox format is in
`vbkb/storage/inbox.py` and [requests.md](requests.md).

`service=True` means: process `domain.Process.SERVICE` in the ledger events and waiting entries
("running") may be written to the notice board. With `service=False` the process is `HAND`.

## Main flow

```mermaid
flowchart TD
    R["service round (service._Round.steps)"] --> RQ["requests: deep_scan_trace.request_serve"]
    RQ --> SW{"time_rule.sweep_due?"}
    SW -- yes --> SWEEP["run.traverse run_type sweep (no full text)"]
    SW -- no --> FT["deep_scan_trace.full_text"]
    FT --> POLL["run.traverse run_type poll"]
    POLL --> HB["heartbeat; pause = not (full_text.reason == budget)"]
    SWEEP --> HB

    RQ --> E1{"features.deep_scan.enabled?"}
    E1 -- no --> D1["Result reason disabled"]
    E1 -- yes --> P1{"pending inbox requests of type deep_scan?"}
    P1 -- no --> D2["empty Result, no lock, no run"]
    P1 -- yes --> L1{"take running/deep_scan.lock"}
    L1 -- held --> D3["Result reason locked"]
    L1 -- taken --> RUN1["run deep_scan-...: RUN_BEGIN, requests.deep_scan_serve, RUN_FINISH"]
```

```mermaid
flowchart TD
    A["deep_scan_trace.full_text"] --> B{"deep_scan AND full_text enabled?"}
    B -- no --> X1["reason disabled"]
    B -- yes --> C{"features.full_text.budget_min > 0?"}
    C -- no --> X1
    C -- yes --> D{"in quiet window?"}
    D -- no --> X2["reason window"]
    D -- yes --> E{"take running/deep_scan.lock"}
    E -- held --> X3["reason locked"]
    E -- taken --> F["run full_text-...: build queue (_FullText.row)"]
    F --> G["serve pending deep scan requests"]
    G -- "item just scanned on request: next item" --> G
    G --> H{"Halt(): budget or window?"}
    H -- reason --> Y1["return reason, remainder"]
    H -- none --> I["meanwhile (tick checkmark)"]
    I --> J["_FullText.scan(item) -> deep_scan.scan(halt=Halt)"]
    J -- "Halted" --> Y2["return reason, halted item"]
    J -- "done / failed / left out" --> K{"more items?"}
    K -- yes --> G
    K -- no --> L["serve requests once more; reason None"]
    Y1 --> W["if free folders got something or halted: web_output.overview_write"]
    Y2 --> W
    L --> W
```

### Deep scan request (one request)

`requests._Tasks.deep_scan`, inside the deep-scan run that `request_serve` or the full text opened:

1. `unique`: `requests.find` the folder (number, folder name or dossier ID; for a folder without a
   case the dossier ID is looked up in the manifest stock). None → `Outcome.NOT_FIND` ("gibt es
   nicht"); several → `Outcome.AMBIGUOUS` ("mehrere Ordner"). Both acknowledged.
2. `assign`: `dossier_assignment.assign`; no dossier → `Outcome.ERROR`.
3. `ingest(..., once_more=True)`: take the **ingest lock** `running\ingest.lock` without waiting.
   Held → `_Occupied` → this and all further deep scan requests stay pending, reason `occupied`,
   nothing written. Otherwise write a `once_more` line in the ledger (who = `request.computer` or
   `"unknown"`, request = file name), remove `_Parts/errors.md` (`run.errors_clear`), then
   `case_read.read` the case. Run identifier = the trace's.
   Failure or nothing read → `Outcome.ERROR` with the technical detail.
4. Notice `feedback.State.RUNNING` ("running · since …"), `meanwhile`.
5. `deep_scan.scan(assignment, ..., run=...)` **without halt** — a request is never interrupted by
   budget or window.
6. Exception or `scanned=False` (manifest missing, or given up at this state → text
   `run.twice_failed`) → `Outcome.ERROR` ("nicht möglich"). Else `Outcome.FINISHED` with
   `documents` ("fertig", count; 0 = "already complete").
7. `_Tasks.result`: notice first, then `inbox.acknowledge` (moves to `<inbox>\_done\<case>_<timestamp>.json`).
8. After all requests: `_Tasks.afterwards` → `web_output.maintain` for the ingested dossiers.

```mermaid
sequenceDiagram
    participant WS as Workstation
    participant IN as inbox folder
    participant SV as service round
    participant TR as deep_scan_trace
    participant RQ as requests._Tasks
    participant CR as case_read (ingest)
    participant DS as tasks.deep_scan
    participant NB as notice board (feedback)
    WS->>IN: write "<case>.json"
    SV->>TR: request_serve(service=True)
    TR->>TR: take running/deep_scan.lock, RUN_BEGIN deep_scan-...
    TR->>RQ: deep_scan_serve
    RQ->>RQ: find + assign folder
    RQ->>CR: under running/ingest.lock: once_more line + read
    RQ->>NB: RUNNING ("running")
    RQ->>DS: scan(assignment) without halt
    DS-->>RQ: Result(scanned, documents)
    RQ->>NB: FINISHED / ERROR
    RQ->>IN: acknowledge -> _done
    TR->>TR: RUN_FINISH, release lock
```

### One deep scan pass (`tasks/deep_scan.py`)

`scan(assignment, *, round_, book, run, halt=None)`:

1. Assignment without `dossier_id`/`dossier` → `ValueError`.
2. `manifest.read(work_dir, dossier_id)`; missing → `Result(scanned=False, reason=WITHOUT_MANIFEST)`.
   A deep scan never creates a manifest (otherwise the sweep would treat the case as read).
3. `case_read.list_files`; unit `AttemptCase(folder_name, state=case_read.state(items))`.
4. `attempt.tally` of type `depth_case`: if abandoned (two failures at this state) →
   `Result(scanned=False, abandon=tally)`, untouched.
5. Inside `attempt.attempt(kind=depth_case, ...)`, `_Cycle.execute`:
   1. `stop()` (halt check before the first document).
   2. Files = `read_pipeline.depth_readable(files, features.deep_scan.extensions)` (extension in
      list and a reader of depth "full" exists).
   3. `read_pipeline.check_totals` (checksums, reusing those known from the manifest). Files
      without checksum → warning, skipped.
   4. `already_done`: analysis header has same `source_hash`, no `reason`, and text is present in
      the text cache "full" → counted, not read.
   5. `subfolder`: create missing dossier subfolders (`dossier_sheets.subfolder_create`).
   6. `from_ingest_decide`: tally type `read` abandoned → final placeholder with that fail type;
      listed in manifest `without_result` and not in text cache → provisional placeholder
      (`reason: environment`). Neither file is opened.
   7. Remaining jobs in pieces of `round.worker_depth()` (only one piece if no halt); `stop()`
      before each piece; `read_pipeline.read(..., depth=text_cache.FULL)` (tally type `depth`).
   8. `classify`: `WasRead` → `analyses.write` (heading text `deep_scan.full_text`). Otherwise
      placeholder: abandon → final; `ERROR` → final `error`; `TIMEOUT` → provisional, becomes
      final if this was the second failure (tally `depth` rechecked); else provisional
      `environment`. Provisional sentence = `deep_scan.just_not_readable`; final = 
      `deep_scan.not_readable_sentence` + hint (`side_sheets.new_save` for `crashed`, else
      `deep_scan.once_more_hint` with the case number).
   9. `clean_up.analysis_clean_up`: delete analyses (`type: deep_scan` only) whose original is gone.
   10. `state_set`: only for a dossier with a case page (`dossier_name` not None) and an existing
       state: `dossier_publish.change` sets `deep_scan_state` = pass begin (time fact).
6. `Halted(reason)` (subclass of `domain.Environment`) ends a pass early: finished analyses stay,
   no clean-up, no `deep_scan_state`; the attempt is recorded as `environment` and does not count
   toward abandon. The next pass skips finished files via `already_done`.

Keywords from deep-scanned documents are produced only by the AI round
(`ai_round.features`: `keywords=round_.enabled("deep_scan")`; `task_list.FRESH` = 3 days raises
documents of a dossier whose `depth_case` attempt succeeded in a run of type `deep_scan` — i.e. a
requested deep scan, not the full text — to request level), see [ai-round.md](ai-round.md).
`deep_scan_state` being set is also what `task_list` and `document_ai` read to allow keywords.

#### Analysis sheet (`vbkb/storage/analyses.py`)

`<dossier>\<subfolder of the file>\Analysis_<file name with extension>.md` (`analyses.path`; name not
cleaned). Atomic whole-file write, never creates folders. Header: `type: deep_scan`, `source`,
`kind`, `text_source`, `truncated`, `scanned_at`, `source_hash` (checksum of the original),
`tags: [company, deep_scan]`; below it title, source line (with ` · [[_Project]]` only if
`case_page`, i.e. not for a free folder), then heading `deep_scan.full_text` and the text in a
fenced block (fence longer than any backtick run in the text); a reader warning stands as callout
before the text. **Placeholder**: header has `reason` (`environment`, `crashed`, `timeout`,
`error`; `kind` only if known), no `text_source`/`truncated`; body is the sentence. A placeholder
identical to the existing file except `scanned_at` is not rewritten (`placeholder_write` → `False`,
then not counted in `Result.placeholder`). `analyses.existing_one` lists only files with
`type: deep_scan`; hand-made files are never touched or deleted.

### Full-text queue (`_FullText.row`)

Built from the manifest stock (`manifest.stock(work_dir)`; type and path from the manifest header,
never from the volume), per source in the order of `round_.sources()`; a source with no location
is skipped:

1. **front**: cases whose last `depth_case` attempt this night was `environment` (halted) and that
   are not done — they come first.
2. **cases**: sources with a dossier folder; every case that is not `already_current`, active or
   dormant; per source sorted newest file first (tie: dossier ID).
3. **folders without a case** (source whose `dossier_folder is None`, i.e. an `only_text` source):
   first those in `features.full_text.precedence` (case-insensitive, list order), then newest
   changed first.

Excluded: dossier IDs with a `depth_case` attempt since the start of tonight's quiet window
(`_night_begin`, back in full hours, at most 24×31; in energy saving mode, where the window never
ends, the current day from `times.quiet_window_start`, `time_rule.day_begin`) whose result is
`ok`, `error` or `timeout` (`_DONE`). There is no in-process marker; the ledger is the memory.
`already_current`: `deep_scan_state` in the dossier state is ≥ the manifest header `was_read`.

Before each item pending requests are served; an item scanned that way is skipped.
Per item (`_FullText.scan`): re-assign via `dossier_assignment.assign`; ID mismatch or no dossier
→ warning, left out. `domain.Environment` (e.g. folder gone) → left out, collected for the closing
log line. Other exception → item
added to `failed`, next item continues. `scanned=True` → added to `scanned`.

### Stop check `Halt`

Constructed once per `full_text` call. `Halt()` returns `"budget"` when
`clock.monotonic() >= start + 60 * features.full_text.budget_min`, `"window"` when the quiet
window has ended, otherwise `None`. Asked before each queue item (by `_FullText.work`) and before
the first document and each read piece (by `_Cycle.stop`). A halted case does not count as done
and leads the next round's queue.

## Quiet window

`deep_scan_trace.rest(round_)` builds `time_rule.Rest` from `times.quiet_window_start` (default
22), `times.quiet_window_end` (default 6), `times.rest_days` (default `[5, 6]`, 0 = Monday) and
`times.holiday` (ISO dates). `time_rule.in_quiet_window`: whole day on rest days/holidays;
otherwise hour in `[start, end)`, wrapping midnight if `start > end`. With all seven days in
`rest_days` (energy saving mode) the window never ends. The same `rest` is used by the service for
`sweep_due` (sweep interval 20 h) and by the AI round to detect energy saving mode.

Consequence in the service: in the quiet window the first round finds the sweep due and runs only
the sweep; later rounds (sweep done) run full text then poll. When `full_text.reason == "budget"`
the service skips the pause (`Round.pause=False`) so the next round continues at once.

## Locks, files and ledger

| Item | Exact name | Notes |
|---|---|---|
| Trace lock | `<work_dir>\running\deep_scan.lock` (`DEEP_SCAN_LOCK`, `lock_file`) | `locks.take` without waiting; held (also by the same process) → `locked`, logged `"Deep-scan trace locked (<holder>) — skipped."` |
| Ingest lock | `<work_dir>\running\ingest.lock` (`run.INGEST_LOCK`) | Taken **only** by the request path for the re-ingest, always *after* the trace lock. The full-text scan itself does not take it |
| Run types | `deep_scan` (`RUN_TYPE_DEEP_SCAN`), `full_text` (`RUN_TYPE_FULL_TEXT`) | Identifier `<run type>-<YYYYMMDD>T<HHMMSS>-<6 hex>` (`run.run_identifier`) |
| Ledger events | `RUN_BEGIN`, `RUN_FINISH` (text = error on failure) | Written by `_Locked.event`; the ingest of a request writes into the same run |
| Ledger attempts | `depth_case` (per case + state), `depth` (per file + checksum), `read` (consulted only) | Two failures per state/checksum = abandon (`tally_rule`) |
| Ledger `once_more` | per deep scan request | who, request file |
| Inbox | `<inbox>\<case>.json`, acknowledged to `<inbox>\_done\<case>_<timestamp>.json` | dossier requests live in `<inbox>\hub\`, not this trace |
| Dossier | `Analysis_<file>.md` sheets; state field `deep_scan_state` | written by `analyses`, `dossier_publish` |
| Text cache | depth `full` | `text_cache.present(work_dir, FULL, checksum)` |

Ingest (sweep/poll/hand runs) and the deep scan trace do **not** lock each other; while the trace
holds its lock, a running ingest makes requests wait (`occupied`) but the full text goes on.
The machine is kept awake (`processes.awake_held`) only for work: requests are served under a hold
only if some are pending; the full-text queue holds it from the first case really scanned
(`_FullText.halt_holding`/`hold`) to the end of the queue, so a queue that is only halted, left out
or given up does not hold it (a refused hold is a warning). The trace writes no heartbeat;
the tick does (`meanwhile` = tick checkmark). See [data-and-storage.md](data-and-storage.md).

## Settings that steer it

| Key | Default | Effect |
|---|---|---|
| `features.deep_scan.enabled` | `true` | Off: `request_serve`/`deep_scan_serve` return `disabled`, requests stay pending; notices tick marks them with `deep_scan.disabled`; full text off; AI keywords off |
| `features.deep_scan.extensions` | `["pdf","docx","xlsx","xlsm","txt","md"]` | Files read in depth; self-check warns for extensions without a "full" reader |
| `features.full_text.enabled` | `true` | Nightly queue; needs `deep_scan` (self-check warns: "the full text never runs") |
| `features.full_text.budget_min` | `60` | Minutes per service round; `0` = only on request (`disabled`) |
| `features.full_text.precedence` | `[]` | Folder names without a case read first |
| `times.quiet_window_start` / `_end` / `rest_days` / `holiday` | 22 / 6 / [5,6] / – | Quiet window |
| `machine.worker_depth` | `0` | Parallel readers and piece size; ≤0 → `machine.worker` |
| `features.sidecar.file_name` | – | List passed to `dossier_publish` when setting `deep_scan_state` |

Full settings model: [config-and-addons.md](config-and-addons.md).

## Failure behavior

- Exception inside a trace run: `RUN_FINISH` with error text, lock released, exception re-raised;
  the service catches it in `_Round.requests` (`"Deep-scan requests skipped: …"`) or
  `_Round.full_text_read` (`"Full text skipped: …"`). Only that step is lost; no fault opened.
- Request: every failure becomes "nicht möglich" (`Outcome.ERROR`) with detail, then acknowledged.
  Exception: ingest lock busy → whole type stays pending silently.
- Full-text item: environment → left out; other error → `failed` list, counted as a `depth_case`
  failure (abandon after two at the same state); queue continues.
- Per file: errors and timeouts become placeholders (see pass step 8), never abort the pass.
- `FullText` result fields: `reason` (`disabled`, `locked`, `window`, `budget`, `None` = queue
  done), `run`, `scanned`, `failed`, `halted`, `remainder`, `served`. Log line
  `"Full text <run>: <n> scanned, <n> failed, end: <reason or all done>, open: <n>."`, with
  `, <n> left out (first: <case>: <reason>)` after the failed count if items were left out.
- If folders without a case got analyses, or a case was halted, `web_output.overview_write` runs
  as by-product (failures logged as `run.WEB_OUTPUT`). See [rendering.md](rendering.md) and
  [faults-and-alerts.md](faults-and-alerts.md).

## Where to change what

| Change | File / function |
|---|---|
| Queue order, what counts as done/current | `vbkb/flows/deep_scan_trace.py` `_FullText.row`, `this_night`, `already_current`, `free_folder_sort` |
| Budget / window stop | `deep_scan_trace.Halt` |
| Lock, run events | `deep_scan_trace._Locked` |
| When the service calls it | `vbkb/flows/service.py` `_Round.requests`, `_Round.read`, `_Round.expire` (pause) |
| Request handling, notices, acknowledgment | `vbkb/flows/requests.py` `deep_scan_serve`, `_Tasks.deep_scan`, `_Tasks.ingest`, `_Tasks.result` |
| Per-file decisions, placeholders, `deep_scan_state` | `vbkb/tasks/deep_scan.py` `_Cycle` |
| Which files are depth-readable | `vbkb/tasks/read_pipeline.py` `depth_readable` |
| Analysis sheet format | `vbkb/storage/analyses.py` |
| Notice texts, sheet texts | `vbkb/render/wording/<lang>.py` keys `deep_scan.*` (`title_*`, `text_*`, `finished_*`, `disabled` = notices; `title`, `source`, `full_text`, `just_not_readable`, `not_readable_sentence`, `once_more_hint` = analysis sheet) |
| Full-text column of the free-folder web page | `full_text.finished` / `.pending` / `.disabled` (`web_output._units`; not notices) |
| Defaults, validation | `vbkb/config/registry.py`, `vbkb/config/self_check.py` `_features` |

Example: in the demo data the case P-2026-014 has a manifest after ingest; a request file
`<inbox>\P-2026-014.json` re-ingests it and writes `Analysis_<file>.md` sheets under its dossier.

## Related docs

[overview.md](overview.md) · [service.md](service.md) · [ingest.md](ingest.md) ·
[requests.md](requests.md) · [ai-round.md](ai-round.md) · [data-and-storage.md](data-and-storage.md) ·
[config-and-addons.md](config-and-addons.md) · [rendering.md](rendering.md) ·
[faults-and-alerts.md](faults-and-alerts.md)
