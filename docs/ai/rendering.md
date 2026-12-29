# Pages: dossier, case page, web pages, side sheets

## Purpose

Everything the scan computer writes into the memory (the shared folder that humans and the
workstation AI read) as *generated* text: the case page `_Project.md` of a dossier, its web page
`_Project.html`, the document index, the parties page, the list of logs and images, the overview
pages in the web folder, `_state.js`, `_Dossier_Structure.json`, `_Customization.md` and
`_Folder_Directory.txt`.

Layering rule that holds throughout:

| Layer | Package | Does |
|---|---|---|
| render | `vbkb/render/*` | pure functions: values in, text out. No file, no clock. |
| rules | `vbkb/rules/document_rule.py`, `tally_rule.py`, `facts_list.py`, `findings.py`, `name_rule.py` | pure counting/selection rules used by render and tasks |
| storage | `vbkb/storage/dossier_sheets.py`, `dossier_parts.py`, `dossier_key.py`, `human_task.py`, `web_folder.py` | where files live, atomic whole-file writes, "write only if bytes differ" |
| tasks | `vbkb/tasks/dossier_publish.py`, `web_output.py`, `case_read.py`, `parties_ai.py`, `document_ai.py`, `findings_intake.py`, `findings_filter.py`, `heartbeat.py` | collect values from parts, manifest, ledger, AI cache; call render; call storage |

Machine parts (`_Parts\`) are the source of truth; pages are always rebuilt **whole** from them,
never parsed back into parts (only the header of `_Project.md` is read, for the list pages). The
case page also reads the notes and the folder key (see [Case page](#case-page-_projectmd-rendercase_pagepy)).

All visible text comes from the wording catalog in the configured `language` (see
[Wording](#wording-catalog-and-language)).

## Files produced

Per dossier folder `<memory>\<dossier folder of the type>\<dossier name>\` (e.g.
`Projects\P-2026-014 Harrogate - Kitchen refit Grand Spa Hotel\` in the demo):

| File | Constant | Built by | From |
|---|---|---|---|
| `_Project.md` | `dossier_sheets.PAGE` | `render/case_page.py` `page()` | `_Parts\state.json`, `header.json`, snippet JSONs, `findings.json`, `inventory.md`, `edit.md`, `errors.md`, `further.md`; `_Notes.md`; `_Parts\key.json` |
| `_Project.html` | `dossier_sheets.WEB_PAGE` | `render/web_pages.py` `dossier_page()` | manifest (work dir), `_Project.md`, `_Parties.md`, `errors.md`, keywords from AI cache (ledger) |
| `_Document_Index.md` | `dossier_sheets.DOCUMENT_INDEX` | `render/document_index.py` `create()` | manifest file lines, series, readable-text set, keywords, stored facts |
| `_Parties.md` | `dossier_sheets.PARTIES` | `tasks/parties_ai.py` `page_text()` (+ `dossier_publish.parties_blocks`) | `_Parts\parties_list.json` |
| `_Logs_and_Images.md` (name = `features.sidecar.file_name`) | any `_<…>.md` allowed by `dossier_sheets._sheet` | `render/side_sheets.py` `sidecar()` | manifest file lines |
| `_Parts\inventory.md` | `dossier_parts.INVENTORY` | `side_sheets.inventory()` | file lines, series, not-readable map |
| `_Parts\edit.md` | `dossier_parts.EDIT` | `side_sheets.edit()` | AI failure type (written by the AI round, see [ai-round.md](ai-round.md)) |
| `_Parts\errors.md` | `dossier_parts.ERRORS` | `side_sheets.errors()` | given-up documents step: number of documents, day, reason (`tasks/document_errors.py`) |

`_Notes.md`, `_Folder.md` placeholders and `_Parts\further.md` are human files
(`storage/human_task.py`); `dossier_sheets._sheet` refuses to write them. Free folders (cases of
an `only_text` source, no dossier) get, besides the full-text sheets
([ingest.md](ingest.md#full-text-sheets)), only `_Document_Index.md` and `_Project.html` under
`<memory>\<dossier_folder or type>\<mirrored rel path>` (`dossier_sheets.free_folder`: names are
cleaned; a former dossier folder of the same name is reused).

In the web folder `<memory>\<dossier.web_folder>\` (default `Web`), `storage/web_folder.py`:

| File | Built by | Notes |
|---|---|---|
| `index.html` | `web_pages.start_page()` | cards; loads `_state.js` (and `_reconcile.js` via `NightRun`) |
| `Activity.html` | `web_pages.activity_page()` | events from ledger attempts `case` |
| one list page per source (`page_name(type, dossier_folder, page)`, e.g. `Projects.html`) | `web_pages.list_page()` | cases of a dossier source |
| list page of the `only_text` source (docstring calls it `General.html`) | `web_pages.general_page()` | free folders: name, documents, state; unreadable files |
| `AI-Quota.html` (`web_output.AI_PAGE`) | `web_pages.ai_page()` | state of the AI and of the quota calculator; with an AI part, which `vbkb service` always has, also without a connector |
| `_state.js` (`web_folder.STATE`) | `tasks/heartbeat.py` `state_write()` → `web_folder.state_write()` | `window.VBKB_STATE = {…};`, rewritten every tick ([faults-and-alerts.md](faults-and-alerts.md)) |
| `_reconcile.js`, `Reconcile\Reconcile_<YYYY-MM-DD>.md` | `render/reconcile_report.py` | see [reconcile.md](reconcile.md) |

At the top of the memory: `_Dossier_Structure.json` (`web_output.dossier_structure_write`),
`_Customization.md` (`web_output.customization_write` → `web_folder.customization_write`; running
add-ons and every setting that differs from its default, from `config_reference.customization`;
see [config-and-addons.md](config-and-addons.md)) and
`_Folder_Directory.txt` (`tasks/folder_directory.py` → `web_folder.folder_directory_write`, sweep
runs only).

## Entry points

No CLI command renders pages on its own; rendering is a step inside other flows.

| Caller | Call | When |
|---|---|---|
| `tasks/case_read.py` `_Read.execute()` | `document_index()`, `sidecar()`, `publish()` → `dossier_publish.change()` | each case read in an ingest run ([ingest.md](ingest.md)) |
| AI round tasks: `dossier_session.py`, `key_facts.py`, `parties_ai.py`, `findings_filter.py` | `dossier_publish.change()` then `dossier_publish.web_page()` | after each AI step that changes parts ([ai-round.md](ai-round.md)) |
| `tasks/document_ai.py` | `dossier_publish.document_index_write()` (rewrites `_Document_Index.md` with fresh keywords), then `web_page()` | after the documents step |
| `tasks/findings_intake.py` `run()` | `dossier_publish.change()` (enters into `findings.json`) and `web_page()`, without AI | the service, for contradictions handed in by workstations ([service.md](service.md)) |
| `tasks/quote_search.py` `search()` | `dossier_publish.change()` (`remarks` of predecessor and successor) | after a sweep that could read everything (`flows/run.py`) |
| `flows/run.py` (`publish`, `afterwards`) | `web_output.maintain(round_, book=, process=dossier_ids)`; at the end, if nothing is left to publish but something was cleaned up: `web_output.overview_write()`; otherwise `web_output.settings_write()` alone (dossier structure and customization) | every `OVERVIEW_S` between two cases and at the end of every run |
| `flows/requests.py` `afterwards()` | `web_output.maintain()` | after inbox requests ([requests.md](requests.md)) |
| `flows/ai_round.py` `_Round.errors_align()` | `document_errors.align()`: writes or removes `errors.md`; only on a change `dossier_publish.change()` and `web_page()` | AI round: after a documents step, and for the dossiers the task list reports in `errors` ([ai-round.md](ai-round.md)) |
| `flows/ai_round.py` `_Round.line_align()` | `dossier_session.line_align()`: writes the "Not possible:" line into `edit.md` if a step is given up and no fitting line stands there; only then `dossier_publish.change()` and `web_page()` | AI round: at the start for the dossiers the task list reports in `not_possible`, and after successful key facts removed the line ([ai-round.md](ai-round.md)) |
| `tasks/dossier_refill.py` `work()` | `dossier_publish.change()` notes the ordered parts in the state (`rewrite`), their content stays; `web_page()` for each dossier noted | AI round, before its task list, while refill orders are open ([ai-round.md](ai-round.md)) |
| `flows/run.py` `errors_clear()` (also from `flows/requests.py`) | `document_errors.clear()`: removes `errors.md`, rebuilds as above | the documents are asked for anew (case read by hand, request) |
| `flows/tick.py` | `heartbeat.state_write()`; `_ai_page_write()` → `web_output.ai_page_write()` or `overview_write(with_lists=False, ai=ai)` | every tick ([service.md](service.md)) |
| `tasks/clean_up.py` `_exclude()` | `dossier_sheets.delete()` of `_Document_Index.md`, `_Project.html`, sidecar list (and removal of the full-text sheets); then `dossier_publish.change()` (state `excluded` = today) | case excluded |
| `tasks/clean_up.py` `_release()` | `dossier_publish.change()` (remove `excluded`) | exclusion lifted |

## Main flow: one case read → pages

```mermaid
flowchart TD
    A["_Read.execute (tasks/case_read.py)"] --> B["scaffold: folder, _Parts/key.json, state.json"]
    B --> C["file_read: file lines, series, texts"]
    C --> S["sheets: analyses.write, one full-text sheet per document"]
    S --> D["document_index: dossier_publish.document_index_write"]
    D --> D2["dossier_sheets.write _Document_Index.md"]
    C --> E{"features.sidecar.enabled?"}
    E -- yes --> E2["side_sheets.sidecar -> _Logs_and_Images.md"]
    C --> F["publish: side_sheets.inventory"]
    F --> G["dossier_publish.change (under _Parts\\.lock)"]
    G --> H["dossier_parts.change: write state + inventory.md"]
    H --> I["afterwards: _page_write -> case_page.page"]
    I --> J["dossier_sheets.write _Project.md (if text differs)"]
    J --> K["manifest.write (work dir)"]
    K --> L["during the run and at its end: web_output.maintain"]
    L --> M["dossier_page_write -> dossier_publish.web_page -> _Project.html"]
    L --> N["overview_write: _Dossier_Structure.json, _Customization.md, index.html, Activity.html, list pages"]
```

Steps:

1. `case_read._Read.document_index()` builds `_Document_Index.md` directly (not under the
   dossier lock) from the manifest just built, through `dossier_publish.document_index_write()`.
   `with_text` is `document_rule.texts(case.files)`. Keywords come from
   `ai_cache.keywords_load(book)`; stored facts (`ai_cache.facts_load`) only if the page shape
   has a `facts` snippet.
2. `sidecar()` runs only for dossiers with `features.sidecar.enabled`; `side_sheets.sidecar`
   returns `None` (nothing written) when there are no logs/images and the file never existed.
3. `publish()` computes `inventory.md` text, then `dossier_publish.change()` writes state fields
   (`type`, `num`, `name`, `folder_path`, `count_documents`, `still_not_incorporated`) and the
   inventory block; the `afterwards` hook rebuilds `_Project.md` from the parts as now on disk.
4. The manifest is written last. Because `_Project.html` needs the new manifest, the web page is
   **not** built inside step 3; it is built at run end by `web_output.dossier_page_write()` for
   exactly the processed dossier IDs.
5. `web_output.overview_write()` writes `_Dossier_Structure.json` and `_Customization.md`
   (by-products, only with `with_lists=True`), then start page,
   activity and (with `with_lists=True`) all list pages; finally `AI-Quota.html` or its removal.

### The publish gate (`tasks/dossier_publish.py`)

```mermaid
sequenceDiagram
    participant T as task (case_read / AI step)
    participant P as dossier_publish.change
    participant S as dossier_parts.change
    participant R as case_page.page
    participant D as dossier_sheets.write
    T->>P: calculate(parts) -> Change
    P->>S: under _Parts\.lock, names = header + findings + snippet parts
    S->>P: under the lock: under_lock(parts)
    P->>P: _belongs: key.json dossier_id must match (else UnitError), then calculate
    S->>S: plan: JSON parts, text blocks, state last
    S->>S: write changed files
    S->>R: afterwards(new parts) via _page_write
    R-->>D: text of _Project.md
    D-->>S: written only if bytes differ
    S-->>T: on any exception: restore all written files byte for byte
```

- `dossier_publish.change(dossier, calculate, *, dossier_id, values, names=())` is the only way
  part changes reach `_Project.md`; `calculate(parts)` gets state, header, contradictions
  (`findings`), the page's snippet parts and the extra `names`, returns a `dossier_parts.Change`
  or `None` (nothing, no page). `values` = `dossier_publish.values(round_, lists=...)` (shape,
  `field_type`, checksum of `dossier.findings_filter`, locations, web folder,
  `dossier.list_columns` field names).
- `dossier_publish.maintain()` = `change()` with an empty `Change` → rebuild page only.
- `_page_write` skips when `state` is `None`; with an invalid page shape it logs
  `Page shape invalid — page of %s not rebuilt: …` and leaves the old page (parts still written).
- `_existing_one_sheets` decides the reference links: in order `_Notes.md`,
  `_Document_Index.md`, `_Parties.md`, then the `lists` passed in (`features.sidecar.file_name`
  when the sidecar is enabled) — only files that exist — then the state's `refs`.

## Case page `_Project.md` (`render/case_page.py`)

`page(shape, state, header, parts, texts, refs, field_type, findings, filed_under="")` raises
`ValueError` if `shape.valid` is false. Layout:

1. **Front matter** (`_header`): `<field_type>: <state.type>` (key from `dossier.field_type`,
   default `type`), `num`, `name` (JSON-quoted), then each `dossier.header_fields` field from
   `_Parts\header.json`, then header-flagged fields from snippets (first value wins), then
   program fields: `folder_path` (single-quoted), `incorporated_until`,
   `change_incorporated_until` (from `state.change_until`), `still_not_incorporated`,
   `count_documents`, `excluded`, `tags: [...]`. Names in
   `page_shape.PROGRAM_FIELDS` (also `base`) cannot be overridden by company fields.
2. `# <num> — <name>`.
3. The literal line `wording.text("web.index_ref")` — `web_pages.dossier_page` searches for this
   exact line and drops it from the HTML view.
4. `> [!info] <case_page.status>: **<type>**`, in the same box `<case_page.filed_under>: …` if
   the case lies in folders above it (`name_rule.filed_under` of the folder name in
   `_Parts\key.json`, e.g. `2024 › Meyer, Anna`; no line if the key is missing or broken).
5. If no snippet has content (`page_shape.has_content`): the skeleton comment
   `%% <case_page.skeleton> %%` and nothing else.
6. Otherwise boxes (`_box`): excluded warning, each `state.remarks` entry verbatim (written by
   e.g. `tasks/quote_search.py`), [open contradictions](#open-contradictions),
   `facts_missing` (`[!warning]`), `facts_from_notes` (`[!info]`), `facts_not_adopt`
   (`[!note]-`, folded).
7. One `## <title>` per section of `dossier.page`, by `source`:
   - `ai` / `facts`: snippets rendered by `field_render`; empty → `*<case_page.still_not_captured>*`.
   - `script`: text block `inventory`, `edit` or `further`; empty and no links → section omitted.
     The `edit` block is the line of `edit.md` with that of `errors.md` below it, as far as they
     exist (`dossier_publish._processing`).
   - `fixed`: `section.text` verbatim.
   - `links: true`: appends `- [[target]]` lines; lines in the content that only link to a target
     are removed (`_without_refs`).

`field_render(values, fields)` is reused by `dossier_publish.entry_render` and
`parties_blocks` (parties page) so every surface shows fields identically. Dates `YYYY-MM-DD` /
`YYYY-MM` go through `time.date` / `time.month`; periods use `case_page.period_from/until`.

### Open contradictions

`dossier_publish._page_write` loads `_Parts\findings.json` and the marks of `_Notes.md` and hands
`findings.view(...)` to `page()` (`case_page._finding_box`).

- Shown: entries in state open or reopened, as one `[!warning]` box with their number; per entry
  subject, each value with document name and date, the description for an `unclear` entry, and
  "see also" for a further document.
- Only counted, in one closing line: settled by a note, resolved by a document, or hidden by a
  judgement under today's filter text (`dossier.findings_filter`). With nothing shown, that line
  stands alone as `[!info]`.
- Foreign text in the box is written with numeric character references (`case_page._literal`,
  `&#42;`), so it has no effect as markup; `web_pages.markdown_html` lets these references through.
- The list is filled by the AI steps (`dossier_session.py`, `key_facts.py`, `parties_ai.py`) and
  `findings_intake.py`; `findings_filter.py` adds the judgements ([ai-round.md](ai-round.md)).
  Format of an entry and of the inbox files:
  [memory-interface.md](../memory-interface.md).

### Facts boxes

`tasks/key_facts.py` computes a facts list with `rules/facts_list.py` `compose()` (a note takes
precedence over documents, but a deviating document value stays beside it with the mark
`note_differs`; revokes, deviations, company de-duplication, fingerprint). It stores `facts_fingerprint`, `facts_missing`
(`FactsList.missing(required)`), `facts_from_notes`, `facts_not_adopt`
(`facts_list.not_adopt`) in `state.json`, and the AI-filled `facts` snippets as parts. The case
page renders only those stored values; `facts_list` itself is never called by render code
(`FactsList.text` is the AI's input, see [ai-round.md](ai-round.md)).

No page shows AI text as a file the AI wrote: the AI answers in lines, `rules/answer_lines.py`
reads them (the block heads come from `render/ai_jobs.py`), and the program builds the part JSONs
and contradictions from them.

## Document index `_Document_Index.md` (`render/document_index.py`)

`create(...)` — pure, order-independent:

- Front matter `tags: [<company.tag>, document_index, automatic]` (`AUTOMATIC_TAG = "automatic"`,
  English in every language).
- `# <document_index.title>`, `[[_Project]]` if `with_dossier`, hint, `document_index.state`
  (time via `clock.time_fact`), figures: files, series, with keywords, AI-without (only if >0),
  open, without facts (`document_index.figure.without_facts`, only if >0), without text. "Without
  facts" counts documents with text whose stored facts are empty; a document without a facts
  entry was not asked and does not count.
- One `## <folder>` per folder (`""` → `document_index.stem_folder`, sorted last); members
  of packed files under `<packed file> › <folder in it>` (`rel_path_text.ARCHIVE_SEPARATOR = " › "`).
- Per folder: files with text (`- name — kind · date · phase · keywords · remark`), then single
  files without text, then grouped lines per extension when ≥ `read.index_group_starting_at`
  files without text (showing at most `read.index_group_names` names), then series lines
  (`series_line`).
- `document_rule.tally(files, loose)` decides which copies count; series members are omitted.
- Keyword states: key missing = open; empty list = "AI found none"
  (`document_index.without_keywords`).

## Side sheets (`render/side_sheets.py`)

- `inventory(...)` → `_Parts\inventory.md`: totals and one line per folder of the top two
  levels (`_LAYERS = 2`, deeper counted with `side_sheets.inventory.subfolders`); not-readable
  list with reasons (`not_readable_text`); `side_sheets.new_save` for `CRASHED`, and
  `web.general.once_more` for `ERROR`/`TIMEOUT`. Shown on the case page through a `script`
  section with `script: inventory`.
- `edit(at, reason, papers_from)` → `_Parts\edit.md`, one line starting with `not_possible()`
  (`side_sheets.edit.not_possible`, e.g. en `Not possible:`, de `Nicht möglich:`). Code in
  `ai_round`/feedback recognizes the line by this prefix in the *current* language — changing the
  wording changes recognition.
- `errors(count=, at=, reason=)` → `_Parts\errors.md` (`side_sheets.errors.one|many`): documents
  and notes not evaluated because the documents step is given up; it never begins with the
  `edit.md` prefix, since here a new request helps. `tasks/document_errors.py` `align()` writes it
  while `task_list.documents_given_up` says so and removes it otherwise; `clear()` removes it when
  someone asks anew. Both go through `dossier_publish.change` and `web_page`, and only if
  something changes.
- `sidecar(...)` → list of logs and images. Logs: files under a folder whose name contains a
  word of `read.protocol_folder`; images: folder named exactly one of `read.image_folder`
  (`document_rule.is_log` / `is_image`). Front matter tag `stock` (`SIDECAR_TAG`) + `automatic`.
  Dates in names are parsed by `date_in_names` (`YYYY.MM.DD`, `YYYYMMDD_`, `YYYY-MM-DD`; image
  folders also bare `YYYYMMDD`). In the folder matching `features.sidecar.group_folder`, files
  are grouped by `features.sidecar.identifier_pattern` (group 1 or the match).

## Web page of a dossier `_Project.html`

`dossier_publish.web_page(dossier, dossier_id, values, back_refs, text_only)`:

- Checks `_belongs` (key mismatch → `UnitError`; with `text_only`, a source without dossiers, the
  folder is the rest of a former dossier and the page is built from the manifest alone, without its
  page, parties and parts). Returns `False` without writing when
  `values.work_dir`/`memory` missing, state has `excluded`, or no manifest.
- Calls `web_pages.dossier_page(...)`: header line (type, values of `dossier.list_columns`
  fields found in the `_Project.md` front matter, `incorporated_until`,
  `still_not_incorporated`, link back to `<web_folder>/index.html` and `back_refs`), tabs:
  - project view (only if `_Project.md` exists): Markdown converted by `markdown_html`
    (headings, lists, tables, callouts, wikilinks as plain text, `%%…%%` removed, everything
    escaped);
  - files: grouped by first-level folder, one copy per checksum (shortest path; members of
    packed files shown as "name in packed file" and linking the outer packed file), series after
    them, Office files linked via `ms-excel:ofe|u|…` etc., others via `file:///`; script maps each link to
    `data_rel_path` so that over `http(s)` it resolves to `/daten/<path>` (`DATA_LOCATION`);
    "copy path" button; keywords per file; hint for files still without keywords (not for free
    folders, no AI runs there); if `errors.md` exists, its line stands above the files instead of
    that hint, and the project view shows no hint;
  - parties (only if `_Parties.md` exists).
- `depth` (levels below memory) controls `../` back links. Free folders get
  `back_refs = ((web.general.title, <general page name>),)`.

Pages are self-contained (inline style and script), set no HTML from file data
(`_e` = `html.escape`, `_script_json` escapes `<`, `>`, `&`, U+2028/9), store nothing in the
browser. `<html lang>` comes from `wording.language()` (`en_gb` → `en-GB`).

## Overview pages (`tasks/web_output.py`)

`maintain(round_, *, book, process, now=None)`: no-op if `process` is empty; else
`dossier_page_write(round_, process)` then `overview_write(...)`. Returns `Result(pages,
dossiers)`.

`overview_write(round_, book, with_lists, now, ai)`:

1. `web_folder.web_create(web)` — raises `FileNotFoundError` if the memory is missing; never
   creates the memory.
2. Only with `with_lists` (not in the tick): `settings_write`, that is `dossier_structure_write` and
   `customization_write`, each inside `log.by_product` (failure
   does not stop pages). The dossier structure raises
   `domain.UnitError` on invalid page shape. Content: `header` (file `header.json`, fields),
   `snippet` list (file, section, fields), `parties` when `features.parties.enabled`,
   `value_lists`, `hint` (German literal `HINT` in `web_output.py`, not from the catalog),
   `findings` (file, inbox folder, filter text with checksum, definition `ai_jobs.FINDING_DEFINITION`;
   empty values left out). The format is promised in
   [memory-interface.md](../memory-interface.md#dossier-structure). If that checksum differs from the one in the file on disk
   (missing or unusable file = changed), `_hidden_rebuild` first runs `dossier_publish.maintain` and
   `web_page` for every dossier with a judgement `show: false`, without AI, each in its own
   `log.by_product`; the file is written last, so an aborted rebuild is repeated by the next run. A
   dossier whose rebuild fails is reported but not repeated.
3. `dossier_key.read_all(location)` + `manifest.stock(work_dir)`.
4. Per source of `storage.sources` (fields `type`, `dossier_folder`, `page`, `icon`, `order`,
   `only_text`): `only_text` → `general_page` with free folders (`_units`: documents count,
   time of the last read as state, not-readable list: files not read in the last read plus those
   given up according to the ledger);
   otherwise `list_page` with `_lines` (front matter of each `_Project.md` via
   `dossier_sheets.header_read`, excluded skipped, sorted by num descending, columns from
   `dossier.list_columns` with `field`, `title`, `filter`). `list_page` adds the column "Filed
   under" (`Line.filed_under`, from the folder key) after No. and name if any case of the list has
   folders above it; its search covers No., name, that column and the columns without a filter.
   `general_page` rows link each free folder to its `_Project.html` (`dossier_ref`) and list
   unreadable files per folder; its card on the start page counts the folders.
5. `start_page`: title `company.page_title` or `wording.text("company.page_title")`, cards
   activity → AI (if `ai`) → sources by `order`, blocklist count `len(storage.blocklist)` (names
   never shown), `NightRun(file="_reconcile.js", old_starting_at_days=reconcile.old_starting_at_days)`
   (the page loads `_state.js` and `_reconcile.js` as scripts; the night-run script gets the
   `web.night_run.*` texts; see [reconcile.md](reconcile.md)).
6. `activity_page` over `times.overview_days`: first successful `case` attempt per dossier =
   new, later = supplement.
7. `web_folder.page_write` per page (only if bytes differ). With `ai is None` → `page_remove(AI-Quota.html)`;
   else `ai_page_write`.

`AI-Quota.html` content (`ai_page_content`): `heartbeat.ai_situation`, pending hub requests
from the inbox with core-document size (capped by `ai.core_document_max_kb`) and connector
`may_launch` decision, count of dossiers whose parties must catch up, the waiting lines of
`maintenance` and `legacy` from `situation.wait` (`AiPage.maintenance`, `AiPage.initial_fill` →
"Archived cases waiting: <reason>", only while `task_list.initial_fills` > 0: the initial fills of
resting cases the night task list would plan — no dossiers without documents, no given-up ones,
none without `ai.legacy_prepare`), figures and forecast of the archived cases only with `ai.legacy_prepare`
(`FORECAST_DAYS = 7`), otherwise the sentence `web.ai.legacy_rests`. With a cutoff date
(`ai.legacy_prepare_from`, `time_rule.cutoff_from`), resting unfilled cases from before it are
counted apart as full text only, not as open (`web.ai.legacy_state_cutoff`). Built without a timestamp, so the
tick can call it every time. Details of the connector display: [ai-connector-claude.md](ai-connector-claude.md).

## Page shape (`vbkb/config/page_shape.py`)

`shape(round_)` reads `dossier.page`, `dossier.header_fields`, `dossier.value_lists` and checks
them; messages go to `PageShape.error` (`valid` = none). Invalid shape: no `_Project.md` rebuild,
no `_Dossier_Structure.json` (`UnitError`), `vbkb check` reports each message as a warning.
`of_values(values)` builds the same shape from the values of all settings, without a round
(`rules/refill_order.py` compares the shape before and after a change).

- Section `source`: `ai`, `facts` (carry `snippet` parts, `_Parts\<part>.json`), `script`
  (`script`: `inventory`/`further`/`edit`, each at most once), `fixed` (needs `text`). Exactly one
  section has `links: true`. Part names: `[A-Za-z0-9_-]+`, unique case-insensitively, not
  reserved (`state header inventory further edit key parties_list end findings`; the last two are
  heads in the AI answer); a snippet needs
  `instruction` and `fields`.
- Field types: `text texts date period value values case entries`; header fields only
  `text value date`; `value`/`values` need a known `value_list`; `entries` only top level with
  `subfields` (one level); `header: true` only top level with a header type; a header name comes
  from exactly one place.
- Every snippet gets one extra field `dossier.misc` (default `misc`, type `texts`, caption
  `dossier.misc_caption`) unless it already has that name; empty `dossier.misc` = none.
- Values: `value_check`/`missing`/`only_known`/`has_content`; empty is always valid; dates
  `YYYY`, `YYYY-MM` or `YYYY-MM-DD`; foreign fields are dropped when rendering. `party_field_check`
  checks `features.parties.fields` the same way.

## Refill sentences (`render/refill_text.py`)

Turns `refill_order.Consequences` (what a change of the page shape or value lists means for
finished dossiers) into sentences of the set language, for `vbkb set` and the admin interface
([config-and-addons.md](config-and-addons.md#writing-the-config)); nothing of it goes onto a page.

- `groups()`: up to three `Group`s in fixed order, `quota` (AI writes anew), `free` (without AI),
  `keep` (stays until a refill is ordered); one `refill.line` per reason with all its parts. A part
  that is refilled, or written in every finished dossier, shows only its decisive reason.
- `notes()`: `refill.note.*` for the change as a whole, `waiting` naming parts with an earlier order.
- `staying()`: parts that stay in at least some dossiers, what an order could fill anew.
- `name()`: section title with file name, or header / project page (`refill.part.*`).
- Keys: `refill.group.<kind>`, `refill.line`, `refill.part.*`, `refill.reason.<reason>` (values of
  `rules/shape_change.py` `Reason`; `refill.reason.page` for the page itself), `refill.note.*`.

## Structure test report (`render/structure_report.py`)

Not a page of the memory: the texts of `vbkb structure`. `short()` is the report on the screen,
`full()` the values of the JSON file that `storage/structure_folder.py` writes into
`<work_dir>\structure\` or to the place named in the call; it holds folder and file names and
belongs neither into the memory nor the log. Wording keys `structure.*`. What the test checks and
reports: [reconcile.md](reconcile.md#structure-test).

## Wording catalog and language

- `vbkb/base/catalog.py`: languages = core language files `vbkb/render/wording/<code>.py`
  (`de`, `en`, `en_gb`, `es`; code `[a-z]{2}(_[a-z]{2})?`), each with `NAME`, `TEXTS`, and
  `DEFAULTS` (language-dependent setting defaults, e.g. `dossier.page`, `dossier.misc_caption`,
  `dossier.value_lists`). A new language = a new file; detected once (`recognize`).
- `catalog.use(language)` is the only state (initially `en`; unknown language → `ValueError`);
  called by `config/settings.py` when settings load and by `config/module_directory.py` (before
  add-ons are loaded/checked), with setting `language` (default `en`). `catalog.language_name()`
  gives the language's `NAME` (e.g. `German`) for the AI job. Add-ons bring their own catalogs
  (`Catalog.of_package`).
- The admin interface takes its texts from the same catalogs: `admin.*` for its pages (add-ons
  theirs in their own), `admin.ui.*` for the interface itself, whose placeholders are doubled
  (`{{time}}`) because the browser fills them; the explanations of the settings are the
  `config.*` keys ([admin-interface.md](admin-interface.md)).
- `wording.text(key, **values)` = `CORE.text` → `str.format` on the template of the current
  language. Missing key or placeholder → `KeyError`; no fallback language.
- Key prefixes used here: `case_page.*`, `document_index.*`, `side_sheets.*`, `web.*`
  (`web.start_page.*`, `web.list.*`, `web.activity.*`, `web.dossier.*`, `web.general.*`,
  `web.ai.*`, `web.night_run.*`), `parties.*`, `time.*`, `weekday.*`, `ai.forecast_*`;
  `refill.*` for [refill sentences](#refill-sentences-renderrefill_textpy).
- Date forms come from the catalog (`time.date`, `time.month`, `time.date_time`), e.g. de
  `DD.MM.YYYY`, en ISO. `web.night_run.*` templates are shipped wholesale into the start page
  script (`_night_script`).
- Settings with "empty = text of the language": `company.page_title`,
  `features.sidecar.title`, `.name_logs`, `.name_images`, `.name_identifier`.
- Data values (tags, keywords, field values, file names, `automatic`, `stock`,
  `document_index`) are never translated. Page section titles/captions come from
  `dossier.page` (translated per language default; instructions to the AI stay English).
- Changing the language changes recognisable text: the `web.index_ref` line and the
  `Not possible:` prefix are matched against the current language; pages are rewritten in the new
  language on their next rebuild.

## Locks, files and ledger

- `_Parts\.lock` (`dossier_parts.LOCK`, `locks.short`, re-entrant per thread): held during
  `dossier_publish.change` including the `_Project.md` rebuild and by `dossier_key.write`. The
  document index, sidecar, `_Parties.md` and `_Project.html` are written outside it.
- All writes: whole file, atomic (`files.write_bytes`), UTF-8 with `backslashreplace`, skipped
  when bytes are equal (`dossier_sheets.write`, `web_folder._write`). Exceptions: `_state.js`
  (always rewritten), reconcile files (new every night). `page_create` creates `_Project.md`
  exclusively for a new dossier.
- Ledger reads: `ledger.attempts` (activity, forecast), `ledger.once_more_lines` (AI page),
  `ai_cache.keywords_load` (keywords), `ai_cache.facts_load` (document index),
  `attempt.tallies` (given-up files of free folders). Nothing is written to the ledger by rendering.
  Table details: [data-and-storage.md](data-and-storage.md).

## Settings that steer it

`language`; `company.tag`, `company.page_title`; `dossier.page`, `dossier.header_fields`,
`dossier.value_lists`, `dossier.misc_caption`, `dossier.field_type`, `dossier.list_columns`,
`dossier.web_folder`, `dossier.tags`, `dossier.findings_filter`; `storage.sources` (`page`,
`icon`, `order`, `only_text`, `dossier_folder`), `storage.blocklist`; `times.overview_days`,
`times.active_days` (AI page); `ai.legacy_prepare_from`;
`reconcile.old_starting_at_days`; `read.phases`, `read.index_group_starting_at`,
`read.index_group_names`, `read.protocol_folder`, `read.image_folder`, `read.core_documents`;
`features.sidecar.*`, `features.parties.enabled`, `features.parties.fields`,
`ai.legacy_prepare`, `ai.core_document_max_kb`. Registry: `vbkb/config/registry.py`; see
[config-and-addons.md](config-and-addons.md).

## Failure behavior

- Every page/overview call in flows is wrapped in `log.by_product(what, __name__, log_as=…)`:
  the exception is logged as `"<log_as> skipped (<reason>)"` (English), appended to the
  failed-by-products list, and shown on the start page via `_state.js`; the case itself does not
  fail. `log_as` values: `web output` (`run.WEB_OUTPUT`), `dossier structure`, `customization`,
  `web page of <name>`, `document index of <name>`, `list of logs and images of <name>`,
  `AI quota page`.
- `dossier_page_write`: one failing web page does not stop the others.
- `errors.md` not writable or removable → warning (`errors.md not updated` / `not removed`); the
  run goes on, and the task list names the dossier again.
- "Not possible:" line not writable (`_Round.line_align`) → warning (`edit.md not updated`); the
  run goes on, and the task list names the dossier again.
- Part change failing (write or page rebuild) → all files restored byte for byte, exception
  propagates to the task.
- Key of another dossier ID in the folder → `domain.UnitError`, nothing written.
- Invalid page shape → no `_Project.md` rebuild (warning), no `_Dossier_Structure.json`.
- Excluded dossier: `_Project.html` not written; `clean_up._exclude` deletes index, web page,
  sidecar list.
- Unreadable dossier in the AI page census → warning `[AI] AI quota page: %s not readable (%s)`,
  skipped.

## Where to change what

| File | Responsibility |
|---|---|
| `vbkb/render/case_page.py` | layout of `_Project.md`, front matter, boxes, field rendering, dates |
| `vbkb/render/document_index.py` | `_Document_Index.md`, grouping, series lines |
| `vbkb/render/side_sheets.py` | inventory, edit and errors line, logs-and-images list, date parsing in names |
| `vbkb/tasks/document_errors.py` | when `errors.md` is written or removed |
| `vbkb/rules/answer_lines.py` | reading the AI's answer lines into the data of the parts |
| `vbkb/render/web_pages.py` | all HTML: style, scripts, start/list/activity/general/AI pages, dossier web page, Markdown→HTML, file links |
| `vbkb/render/wording/<code>.py` | every visible text and language defaults; add a key to all language files |
| `vbkb/render/wording/__init__.py` | composed texts (times, incidents, mail texts) |
| `vbkb/render/refill_text.py` | sentences on what a settings change means for finished dossiers |
| `vbkb/render/structure_report.py` | short and full report of the structure test |
| `vbkb/rules/findings.py` | states, marks and view of the contradictions |
| `vbkb/tasks/findings_intake.py`, `findings_filter.py` | contradictions from workstations; judgements by the filter text |
| `vbkb/tasks/dossier_publish.py` | gate parts → page; web page assembly; reference order; `NAMES` of linked pages |
| `vbkb/tasks/web_output.py` | collecting values for overview pages, AI page, dossier structure |
| `vbkb/tasks/case_read.py` | when index/sidecar/inventory are built during ingest |
| `vbkb/tasks/parties_ai.py` | `_Parties.md` text |
| `vbkb/storage/dossier_sheets.py` | sheet names, allowed generated sheets, folder creation/rename, front-matter reader |
| `vbkb/storage/dossier_parts.py` | `_Parts` files, lock, transactional change, state validation |
| `vbkb/storage/dossier_key.py` | `key.json`, directory of dossiers used for links |
| `vbkb/storage/web_folder.py` | web folder file names and atomic writes; `state_read` reads `_state.js` back for the overview of the admin interface |
| `vbkb/rules/facts_list.py` | facts list semantics feeding the boxes (via `tasks/key_facts.py`) |
| `vbkb/config/page_shape.py` | validity of `dossier.page` and field types |

## Related docs

[overview.md](overview.md) · [ingest.md](ingest.md) · [ai-round.md](ai-round.md) ·
[requests.md](requests.md) · [reconcile.md](reconcile.md) ·
[service.md](service.md) · [faults-and-alerts.md](faults-and-alerts.md) ·
[data-and-storage.md](data-and-storage.md) · [config-and-addons.md](config-and-addons.md) ·
[admin-interface.md](admin-interface.md) ·
[ai-connector-claude.md](ai-connector-claude.md)
