# Inbox requests

## Purpose

A workstation (outside this package) drops a JSON file into the inbox to ask the scan machine for one case. Two kinds exist (`domain.RequestType`):

| Kind | `RequestType` | File location | Meaning |
|---|---|---|---|
| Deep scan request | `DEEP_SCAN` (`"deep_scan"`) | `<inbox>\<case>.json` | "once more, read everything": re-ingest the case, then deep-read all documents |
| Dossier request | `HUB` (`"hub"`) | `<inbox>\hub\<case>.json` | "bring the dossier up to date": re-ingest the case, then leave it pending for the AI round |

Every request is treated as "once more" for its case: it writes a `once_more` line into the ledger (every unit of the dossier gets two new attempts) before ingesting, and removes the dossier's `_Parts\errors.md` (given-up documents). The scan machine only reads and moves request files; it never writes them. Progress and results go back to the workstation as entries in the notice folder (the "notice board", module `vbkb/tasks/feedback.py`).

Main code:

- `vbkb/flows/requests.py`: serving both kinds (`deep_scan_serve`, `dossier_serve`) and the AI-side state reports of dossier requests (`dossier_running`, `dossier_wait`, `dossier_finish`).
- `vbkb/storage/inbox.py`: list, parse, order and acknowledge request files.
- `vbkb/tasks/feedback.py`: entries in the notice board (states, wording, validity, tick).
- `vbkb/flows/deep_scan_trace.py`: `request_serve` wraps deep scan requests in the deep-scan lock and run.

## Entry points

There is no CLI command for requests; they are served only by the service (`vbkb/flows/service.py`, see [service.md](service.md)) and, for deep scan requests, also from inside the nightly full text.

| Caller | Call | Kind |
|---|---|---|
| `service._Round.requests` (round step 3, see service.md) | `deep_scan_trace.request_serve(round_, service=True, meanwhile=checkmark)` | deep scan |
| same, right after | `requests.dossier_serve(round_, service=True, meanwhile=checkmark)` | dossier |
| `deep_scan_trace._FullText.requests` (before each full-text case and after the last) | `requests.deep_scan_serve(..., run=<full_text run>)` | deep scan |
| `ai_round` (AI process) | `requests.dossier_running` / `dossier_wait` / `dossier_finish` | dossier, AI part |
| notices tick thread of the service | `feedback.tick(...)` | both: backfill / renew / clean entries |

An exception in either service call is caught in `service.requests` and logged ("Deep-scan requests skipped: …" / "Dossier requests skipped: …"); it costs only that step of the round.

While requests of a kind are pending, serving them (including the web pages afterwards) keeps the computer awake (`processes.awake_held`). A request that arrives while the computer sleeps is served after it wakes, see [service.md](service.md).

Readers of the inbox that do not serve: `tasks/task_list.build` (AI work list), `flows/ai_round._requests` (AI report), `tasks/web_output._ai_requests` (pending requests on the web page `AI-Quota.html`), `feedback.tick`.

## Request file format and inbox location

Inbox location (`config/locations.compose`): `machine.exchange` if set, else `<memory>\_Requests` (`locations.INBOX`). The service creates the inbox folder itself (`service.inbox_create`) if memory is reachable.

```json
{"case": "P-2026-014", "computer": "WS-01", "time": "2026-12-17T09:30:00+01:00", "identifier": "WS-01_jdoe"}
```

Parsed by `inbox._read` into `domain.Request`:

| JSON key | `Request` field | Notes |
|---|---|---|
| `case` | `case` | number, folder name or dossier ID; required non-blank text |
| `computer` | `computer` | becomes `who` of the `once_more` line; missing → `requests.WITHOUT_COMPUTER` = `"unknown"` |
| `time` | `time` | ISO; with zone converted to local naive time; unreadable → `None` |
| `identifier` | `workplace` | notice-board subfolder of the workstation (`<MACHINE>_<USER>`) |
| (file name) | `file` | e.g. `P-2026-014.json` |
| (from `_done`) | `previous_receipt` | latest acknowledgment time of a file with the same name, see below |

Rules in `vbkb/storage/inbox.py`:

- Only `*.json` files not starting with `_` count (`_pulse.json`, `_done`, `_notices` are not requests). A missing inbox = no requests.
- Broken file (not UTF-8, not JSON, not an object, no text `case`): counts as a request for the case taken from the file name, without computer, time, workplace. It never blocks the inbox.
- Unreadable file (locked etc.) is an `OSError` (propagates). A file vanishing between list and read is skipped.
- Order (`inbox.requests`): requests without time first, then by `time`, ties by file name. No expiry.
- `previous_receipt` (`inbox._receipts`): scans `<trace>\_done` for `<case>_<timestamp>.json`, timestamp format `TIMESTAMP = "%Y%m%d_%H%M%S_%f"` parsed from the end of the name (so cases containing `_` work). Used to tell which ledger lines belong to *this* request when the same file name was requested before.

## Main flow

### How the folder is found

`requests.find(round_, search)`:

1. `run.find(round_, location, search)` (`vbkb/flows/run.py`) searches the volumes, as the run by hand does: by number, folder name or last member via `name_rule.find`; failing that, if `search` matches `dossier_key.DOSSIER_ID`, via the dossier keys (type + folder name). Locked and excluded folders (`storage.blocklist`) do not exist; `starting_at_year` and `only_known` do not apply. The volumes count, not the manifests: a vanished folder is gone, a never-read one is found.
2. If nothing: look up `search` as a dossier ID in `manifest.stock(work_dir)`; if found, search again by the manifest's `header.folder_name`, keep only hits of the same `header.type`. This covers folders without a case (no dossier key).
3. Result: tuple of `dossier_assignment.Folder`.

`_Tasks.unique`: 0 hits → outcome `NOT_FIND`; >1 → `AMBIGUOUS` with all folder names; both are reported and acknowledged, nothing is read.

### Overview

```mermaid
flowchart TD
    A["service round step 3"] --> B["deep_scan_trace.request_serve"]
    B --> B1{"feature deep_scan on?"}
    B1 -- no --> Bx["Result(reason=disabled), requests stay pending"]
    B1 -- yes --> B2{"deep scan requests in inbox?"}
    B2 -- no --> A2
    B2 -- yes --> B3{"take running/deep_scan.lock"}
    B3 -- held --> By["Result(reason=locked)"]
    B3 -- got --> B4["run_begin (run type deep_scan)"]
    B4 --> L["for each request (oldest first)"]
    L --> F["find folder: unique()"]
    F -- "0 / >1" --> R1["notify not_find / several, acknowledge"]
    F -- "1" --> AS["dossier_assignment.assign"]
    AS -- "no dossier" --> R2["notify error, acknowledge"]
    AS -- ok --> I{"take running/ingest.lock"}
    I -- held --> OCC["_Occupied: stop, rest stays pending (reason occupied)"]
    I -- got --> OM["ledger.once_more_enter, case_read.read"]
    OM -- "failed / nothing read" --> R2
    OM -- ok --> RUN["notify running"]
    RUN --> DS["deep_scan.scan"]
    DS -- "error / not scanned" --> R2
    DS -- scanned --> R3["notify finished (count), acknowledge"]
    A2["requests.dossier_serve"] --> D1["for each hub request"]
    D1 --> DF["unique()"]
    DF -- "0 / >1" --> R1
    DF -- "1" --> DD{"source has dossier_folder?"}
    DD -- no --> R4["notify error (request.none_dossier), acknowledge"]
    DD -- yes --> DA["assign"]
    DA --> DI{"already_ingest?"}
    DI -- yes --> P1["outcome ingest: stays pending, no notice"]
    DI -- no --> DI2["ingest (once_more once per request)"]
    DI2 -- held --> OCC
    DI2 -- failed --> R4
    DI2 -- ok --> W["notify wait, stays pending for the AI round"]
```

### Deep scan request (`requests.deep_scan_serve` → `_Tasks.deep_scan`)

Precondition: feature `deep_scan` (`features.deep_scan.enabled`). Otherwise `Result(reason="disabled")`; the request stays in the inbox, and the notices tick writes the hint `deep_scan.disabled` to the workstation.

The caller holds `running\deep_scan.lock` (`deep_scan_trace.lock_file`) and owns the run identifier (`run` argument): run type `deep_scan` from `request_serve`, or `full_text` when served inside the full text. `run_begin`/`run_finish` system events are written by `deep_scan_trace._Locked`, process `service` or `hand`.

Steps per request:

1. `unique` → folder, else `NOT_FIND` / `AMBIGUOUS`.
2. `assign` → `dossier_assignment.assign([folder])`; no `dossier_id` or no `dossier` → `ERROR` with `wording.text("run.not_assigned", reason=…)` ("nicht zugeordnet (…)").
3. `ingest(once_more=True)`: always writes a `once_more` line, then ingests (details below). Failure → `ERROR` with the technical detail.
4. `notify(RUNNING, since=begin)` ("Deep scan … running · since HH:MM"), run `meanwhile`.
5. `deep_scan.scan(assignment, round_, book, run)` without halt check (never `Halted` here). Exception → `ERROR` with `log.error_text`. `not depth.scanned` → `ERROR` with `depth.reason` or `wording.text("run.twice_failed")` ("an diesem Stand zweimal gescheitert").
6. `FINISHED` with `documents=depth.documents` → text "{count} Dokumente eingelesen." or, for 0, "Der Vorgang war schon vollständig eingelesen."; acknowledged.

No full text is attached and no AI process is started. Side effect for the AI: `task_list.build` gives dossiers whose requested deep scan (attempt `depth_case` in a deep-scan run) succeeded in the last `FRESH` = 3 days a `DOCUMENTS` step at request level, see [ai-round.md](ai-round.md) and [deep-scan.md](deep-scan.md).

### Dossier request (`requests.dossier_serve` → `_Tasks.dossier`)

No feature switch. Opens the ledger itself; process `service` if `service=True`, else `hand`.

1. `unique` → folder, else `NOT_FIND` / `AMBIGUOUS`.
2. `location.source(folder.type)` must have a `dossier_folder` (source rule not `only_text`); otherwise `ERROR` with `request.none_dossier` ("Zum Ordner {folder} gibt es keine Akte, nur den Volltext seiner Dokumente").
3. `assign` as above.
4. `already_ingest(dossier_id, request)`: `remark` finds this request's own last `once_more` line (`z.request == request.file` and `z.time > request.previous_receipt`); if a `case` attempt with result `OK` exists with ledger `id` greater than that line's `id` (one shared id sequence, `ledger._new_id`), the outcome is `INGEST`: nothing is written, nothing reported, request stays pending. This is the steady state between serving and the AI round.
5. `ingest(once_more=False)`: writes a `once_more` line only if `remark` found none, i.e. once per request. Because `remark` filters by `previous_receipt`, a second request for the same dossier with the same file name reads anew.
6. `notify(WAIT)` ("Akte … wird aufbereitet · wartet"), log "Dossier request %s: ingested, waiting for the AI.", outcome `WAIT`. Not acknowledged.

Run: `current_run_identifier` begins a run of type `case` (`run.RUN_TYPE_CASE`) only when something is really read, writing `run_begin`; `dossier_serve` writes `run_finish` (with the error text if an exception escapes, then re-raises).

### Shared ingest step (`_Tasks.ingest`)

```mermaid
sequenceDiagram
    participant S as service (requests.py)
    participant L as running/ingest.lock
    participant B as ledger
    participant V as volumes
    S->>L: locks.take (no wait)
    alt held (e.g. run by hand)
        L-->>S: None
        S-->>S: raise _Occupied (nothing written)
    else got
        S->>S: processes.awake_held()
        S->>B: once_more_enter(dossier_id, who=computer or "unknown", request=file)
        S->>S: run.errors_clear (remove errors.md, only with a new once_more line)
        S->>S: meanwhile()
        S->>V: case_read.list_files + case_read.read(run=identifier)
        S->>L: locks.release
        S-->>S: None (ok) or technical detail (error)
    end
```

- Lock: `run.lock_file(work_dir)` = `<work_dir>\running\ingest.lock`, taken without waiting. For deep scan requests it is taken while already holding `deep_scan.lock`.
- `_Occupied` is caught in `_Tasks.all`: loop stops, `Result.reason = "occupied"`, log warning "Ingest is busy — requests wait until the next round.". This and all later requests of the kind stay pending without a notice and without a `once_more` line.
- If `errors.md` cannot be removed, a warning is logged and the reading goes on.
- Exception in reading → error text returned. `was_read.was_read` false → `request.not_ingest` ("{folder} konnte nicht eingelesen werden (Laufwerk oder Dateien gerade nicht lesbar)").
- Success appends the dossier ID to `was_read`; after the loop `_Tasks.afterwards` runs `web_output.maintain(round_, book, process=was_read)` as a by-product (`log.by_product`, `log_as=run.WEB_OUTPUT`), see [rendering.md](rendering.md).

### AI part of the dossier request

The AI round (separate process, [ai-round.md](ai-round.md)) picks a request up via `task_list._Ledger.ready(request)` (called as `context.book.ready`) — same rule as `already_ingest`: a successful read after the request's own `once_more` line. It writes no `once_more` line.

- `dossier_running(round_, request, since)` → "running · since …", when its sequence starts (`ai_round` item).
- `dossier_wait(round_, request, state, until=None)`, allowed states `_AI_WAIT`: `WAIT` (round stopped before the end of the sequence), `QUOTA` (optional `until`), `NOT_REACHABLE`, `LOGOUT`, `AI_FROM`. Called from `ai_round.end` for unfinished running requests and, if the round waits for the AI, for every pending `hub` request.
- `dossier_finish(round_, request, state, reason="")`, allowed `_AI_ENDS`: `FINISHED` ("ist aufbereitet"), `EMPTY` ("ist noch leer"), `ERROR` ("nicht möglich"); writes the entry, then `inbox.acknowledge`. Wrong state → `ValueError`.

How a request ends (`ai_round` `sequence_end`, `task_list.given_up`): documents the AI has given up do not stop `FINISHED` (`errors.md` in the dossier names how many were not evaluated), nor does a given-up parties step. Any other given-up step ends it as `ERROR` ("nicht möglich"), with the reason in words: the dossier line "Nicht möglich: …", or the same line rebuilt from the failure.

`_ai_notify` uses `feedback.target(round_, service=True)`, so the AI process may write waiting entries; the service tick renews their validity.

## States and the report back

Request lifecycle (file position + notice entry):

```mermaid
stateDiagram-v2
    [*] --> pending: workstation writes json
    pending --> pending: occupied / disabled / locked
    pending --> running: deep scan started or AI sequence started
    pending --> waiting: dossier ingested (wartet)
    waiting --> running: AI round
    running --> waiting: AI round ends early or waits for AI
    running --> done: result entry written
    pending --> done: not_find / several / error
    done --> acknowledged: inbox.acknowledge moves file to _done
    acknowledged --> [*]
```

- **pending**: file in `<inbox>\` or `<inbox>\hub\`.
- **running**: `feedback.State.RUNNING`.
- **done**: result entry (`FINISHED`, `EMPTY`, `NOT_FIND`, `SEVERAL`, `ERROR`). Invariant: the result entry is written before acknowledgment (`_Tasks.result`, `dossier_finish`); `feedback` itself never acknowledges.
- **acknowledged**: `inbox.acknowledge` moves the file to `<trace>\_done\<case>_<YYYYmmdd_HHMMSS_ffffff>.json` (`os.replace`, creates `_done`); an already vanished file is ignored silently.

`Outcome` (in `requests.py`) → notice state: `FINISHED`→`FINISHED`, `NOT_FIND`→`NOT_FIND`, `AMBIGUOUS`→`SEVERAL`, `ERROR`→`ERROR`; `WAIT` and `INGEST` are not acknowledged (`Served.acknowledged`).

Notice board (`vbkb/tasks/feedback.py`, storage `vbkb/storage/notice_folder.py`):

- Only with feature `notices` (`features.notices.enabled`, default off). Off → `target()` is `None`, nothing written, no folder created. Requests are still served and acknowledged.
- Folder: `<inbox>\<features.notices.folder>` or default `<inbox>\_notices`; one subfolder per workstation (`Request.workplace`, must match `[A-Za-z0-9_.-]{1,80}`, else `ValueError`); file `anf-<type>-<case>.json` (`<type>` = `deep_scan` or `hub`; a case with `\ / : * ? " < > |` or control characters cannot be a file name → no entry, silently); changes under the short lock `<work_dir>\running\notices.lock` (`locks.Occupied` propagates). Writing is atomic and replaces any file of that name; the notice folder and the workstation folder are created, not their parents. An `OSError` on write/delete logs a warning and returns `False` (the run goes on).
- `notice_folder` touches only `anf-*.json`. Add-ons use the separate `addon_entries` / `addon_write` / `addon_delete` with their own prefix (`<prefix>-<rest>.json`, prefix `[a-z0-9]+-`, never `anf-`), same lock, but errors surface as `OSError`; files with another prefix are never listed, written or deleted by the request functions.
- Written to the requesting workstation and to every workstation that has a waiting entry for the same type and case.
- Entry schema (German keys, fixed interface for a notice window; vbkb ships none — at the workstation the skill `vbkb-deep-scan` reads the entry when the user asks, see [skills.md](skills.md) section 9): `art`, `titel`, `text`, `absender`, `zeit`, `gueltig_bis`. `art`: `meldung` for waiting states (`WAIT`, `RUNNING`, `QUOTA`, `NOT_REACHABLE`), `stoerung` for `LOGOUT`, `AI_FROM`, `hinweis` for results. Waiting entries carry `gueltig_bis` = now + 3 × `times.tick_s`, in energy saving mode plus the time to the next planned wake time; they are only written if `Target.wait` (service or AI process).
- `absender`: `features.notices.sender`, empty → wording `feedback.sender`.
- Titles/texts come from `vbkb/render/wording` (`deep_scan.*`, `dossier.*`, `request.*`), e.g. German "Tiefenscan {number} angefordert · wartet", "Akte {number} wird aufbereitet · wartet", "Den Vorgang {number} gibt es nicht.", "Mehrere Ordner". The `{number}` is `request.case` as written by the workstation.
- `feedback.tick` (service notices thread, started only with feature `notices`, once at start, then every `times.tick_s` and after every round; `service._NotifyTick.once`, passes `active={DEEP_SCAN: deep_scan enabled}`, dossier requests always count as active): backfills a missing "wartet" for each pending request with a workplace, writes the `deep_scan.disabled` hint (`State.DISABLED`, text `deep_scan.disabled`; an identical entry is left alone) for deep scan requests while `deep_scan` is off, renews `gueltig_bis`, deletes waiting entries whose request is gone, deletes results older than `features.notices.retain_days`. Details in [faults-and-alerts.md](faults-and-alerts.md).

## Locks, files and ledger tables touched

| Item | Path / table | Who |
|---|---|---|
| deep-scan lock | `<work_dir>\running\deep_scan.lock` | `deep_scan_trace._Locked` (deep scan requests only) |
| ingest lock | `<work_dir>\running\ingest.lock` | `_Tasks.ingest` |
| notices lock | `<work_dir>\running\notices.lock` | `notice_folder` writes |
| requests | `<inbox>\*.json`, `<inbox>\hub\*.json` | read only |
| receipts | `<inbox>\_done\`, `<inbox>\hub\_done\` | `inbox.acknowledge` |
| notice entries | `<inbox>\_notices\<workplace>\anf-<type>-<case>.json` | `feedback.notify` |
| ledger `once_more` | `id, dossier_id, time, who, request` | `ledger.once_more_enter`; read by `once_more_lines` |
| ledger attempts | type `case` (ingest), `depth_case` (deep scan) | `case_read`, `deep_scan` |
| ledger system events | `run_begin` / `run_finish`, run types `deep_scan`, `full_text`, `case` | `_Locked.event`, `_Tasks.event` |

Ledger schema: [data-and-storage.md](data-and-storage.md).

## Settings that steer it

| Key | Effect |
|---|---|
| `machine.exchange` | inbox location; empty → `<memory>\_Requests` |
| `machine.volumes`, `storage.sources`, `storage.blocklist` | where `find` searches; `only_text` sources have no `dossier_folder` → dossier request error |
| `features.deep_scan.enabled` (default `true`) | deep scan requests served or left pending (`deep_scan.disabled`) |
| `features.notices.enabled` (default `false`) | report back at all |
| `features.notices.folder`, `features.notices.sender`, `features.notices.retain_days` (7) | notice folder, sender, result retention |
| `times.tick_s` (300) | validity of waiting entries (3 ticks, in energy saving mode after the next planned wake time), tick interval |

## Failure behavior

| Situation | Effect |
|---|---|
| ingest lock held | `reason="occupied"`, current and all later requests of the kind pending, no notice, no `once_more` |
| deep-scan lock held | `reason="locked"` (from `deep_scan_trace`), deep scan requests pending |
| `deep_scan` off | `reason="disabled"`, pending; tick writes the `deep_scan.disabled` hint |
| folder not found / ambiguous | result entry, acknowledged, nothing read |
| assignment fails, read fails, nothing read, deep scan fails | `ERROR` entry with technical detail (`request.error`: "… (Technisch: {technology})"), acknowledged |
| unexpected exception escaping `_Tasks` | `dossier_serve` writes `run_finish` with error text and re-raises; service logs and continues the round |
| broken request JSON | served as request for its file-name case |
| unreadable request file | `OSError` from `inbox.requests` → step skipped in this round |

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/flows/requests.py` | serving logic, outcomes, `find`, "once more" rule, AI-side state calls |
| `vbkb/storage/inbox.py` | file layout (`hub`, `_done`, `TIMESTAMP`), parsing, order, acknowledge, `previous_receipt` |
| `vbkb/tasks/feedback.py` | notice states, entry schema, wording selection, tick |
| `vbkb/storage/notice_folder.py` | notice folder files and lock |
| `vbkb/flows/deep_scan_trace.py` | lock and run around deep scan requests; serving inside the full text |
| `vbkb/flows/run.py` | `find`, `lock_file`, `run_identifier`, `RUN_TYPE_CASE` |
| `vbkb/tasks/task_list.py` | `_Ledger.ready`: when a dossier request is ready for the AI |
| `vbkb/flows/ai_round.py` | when `dossier_running` / `dossier_wait` / `dossier_finish` are called |
| `vbkb/render/wording/*.py` | texts of entries (`deep_scan.*`, `dossier.*`, `request.*`) |
| `vbkb/domain/__init__.py` | `Request`, `RequestType`, `OnceMore` |

`vbkb/storage/human_task.py` is not part of the request flow: it reads the staff-written `_Notes.md` (`note_read`: entries `change` = line `- YYYY-MM-DD HH:MM <who>: <text>` in the open/adopted block, `day_note` = `## YYYY-MM-DD` section, `note` = other lines of a block; block names and end mark come from the caller's language) and `_Parts\further.md` (`further_read`), never writes them, and creates only missing templates (`_Notes.md` of a new dossier, `_Folder.md` per subfolder); see [data-and-storage.md](data-and-storage.md).

## Related docs

- [overview.md](overview.md) — overall flow
- [service.md](service.md) — round order, notices tick thread
- [ingest.md](ingest.md) — `case_read`, `once_more`, the two-attempts rule
- [deep-scan.md](deep-scan.md) — `deep_scan.scan`, full text, deep-scan lock
- [ai-round.md](ai-round.md) — how dossier requests are worked on by the AI
- [faults-and-alerts.md](faults-and-alerts.md) — notice board and faults
- [data-and-storage.md](data-and-storage.md) — ledger tables, manifests
- [rendering.md](rendering.md) — web output after ingest
- [config-and-addons.md](config-and-addons.md) — settings registry
