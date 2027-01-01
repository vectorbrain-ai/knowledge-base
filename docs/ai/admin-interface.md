# Admin interface

`vbkb admin` opens the administration in the browser of the scan computer: an overview, every
setting of the core and of all add-ons, passwords, the actions of the channels and backups of the
settings. It is a tool for the administrator, not a service, and it changes nothing that
`vbkb set`, the secrets file or an add-on command could not change as well.

| Path | Responsibility |
|---|---|
| `vbkb/cli/__init__.py` `admin_launch` | the command: arguments, idle time, start of the server |
| `vbkb/cli/admin/server.py` | web server: access check, routes, order of the requests, end; knows no setting but its idle time |
| `vbkb/cli/admin/logic.py` | `Admin`: read, plan, check, save, secrets, backups, actions; knows no web server, returns only JSON values |
| `vbkb/cli/admin/actions.py` | how an action runs: allowed commands, arguments, lock until the first connection, collected log lines |
| `vbkb/cli/admin/overview.py` | data of the overview; only reads |
| `vbkb/cli/admin/pages.py` | `PAGES`: which core setting stands on which page, pure data |
| `vbkb/cli/admin/static/` | `index.html`, `app.js`, `app.css`: draws what the server describes; `editor.js`: the editor of the dossier |
| `vbkb/cli/admin/dossier_editor.py` | what the editor needs besides the settings: rules of the page shape, fixed search patterns, templates; reads dates for trying out |
| `vbkb/cli/settings_change.py` | `set_values`: the one way for `vbkb set` and the interface to change settings, with the refill orders a change needs |
| `vbkb/config/dossier_templates.py`, `vbkb/config/templates/` | the templates for the structure of a dossier |
| `vbkb/rules/shape_change.py`, `vbkb/rules/refill_order.py` | what a change means for finished dossiers, and which orders it needs; pure rules |
| `vbkb/config/admin_shape.py` | check of page descriptions (`problems`), simple page (`fallback`), groups and names of the core pages; its head lists all text keys |
| `vbkb/config/backup.py` | where backups lie and how they are built |
| `vbkb/config/write.py`, `vbkb/config/secret_store.py` | the only ways anything is written ([config-and-addons.md](config-and-addons.md)) |
| `domain.AdminPage`, `AdminSection`, `AdminField` | the page description, for core and add-ons |

## Start and end

`vbkb admin [--no-browser] [--port N] [--config FILE]`, or a double-click on `vbkb_admin.cmd`
(Linux: `vbkb_admin.sh`). Without `--port` the system picks a free port. The command prints the
address and opens the browser.

- **From another computer:** start with `--no-browser --port 8765`, forward the same port over SSH
  (`ssh -L 8765:127.0.0.1:8765 <user>@<host>`), then open the printed address there.
- **Return value:** 0 after closing; 1 without a config file; 2 on a wrong argument or if the port
  cannot be used.
- **Unusable config:** the server starts all the same and the page shows the reason. Language and
  idle time are then the ones that can still be read (`logic.readable`: file, base, default).
- **End:** the button on the page, Ctrl+C, or `machine.admin_idle_min` minutes without use (default
  30, read once at the start). Every request with the right key counts as use except
  `/api/overview`, so an overview left open does not keep the server alive. While somebody types or
  clicks, the page sends an empty `/api/plan` at most once a minute. The end waits up to
  `END_WAIT_S` for requests still being answered (`Server.finish`).

No lock and no process of its own beside the command: two servers can run at once, the stamp (see
"Saving") keeps them from overwriting each other.

## Protection

The login at the scan computer is the lock; there is no password.

- Listens only on `127.0.0.1` (`HOST`).
- A random key per start. The files take it as `?k=`, the API only as the header `X-Vbkb-Key`,
  which a foreign web page cannot send. `Host` must be this computer with this port, and an
  `Origin`, if sent, must match it (`_Request._check_access`). Otherwise 403.
- `SECURITY_HEADERS`: only own scripts and styles, no embedding, no caching.
- Requests are JSON objects of at most `MAX_BODY` bytes with exactly the fields in `FIELDS`.
- Secrets never leave the server: an answer only says whether one is set. Messages never repeat a
  value that was sent.
- The page puts every value in as text, never as HTML, because names of senders come from outside.
- The address with the key is never logged.

## Routes of the server

| Route | Calls | Does |
|---|---|---|
| `GET /`, `/app.js`, `/editor.js`, `/app.css` | – | the four files in `static` |
| `GET /api/state` | `Admin.state` | everything but the overview: `stamp`, pages, settings with type, limits, default and texts, values, modules, secrets, `dossier_editor` (`dossier_editor.data`); or only `problem` |
| `GET /api/overview` | `overview.read` | see "Overview" |
| `GET /api/backups` | `Admin.backups` | list of the backups, their folder, a base that is in none of them |
| `POST /api/plan` | `Admin.plan` | the week (wake times, quiet window, archive hours) with changes not saved yet, calculated by `rules/time_rule.py`; if they concern the structure of the dossier, also `dossiers`, see "Consequences for finished dossiers" |
| `POST /api/read-dates` | `dossier_editor.read_dates` | for trying out a date form: which day the program reads in each hit (`hits`, `months`), or none |
| `POST /api/save` | `Admin.save` | save changes and resets; the answer holds `dossiers` like the plan |
| `POST /api/secret` | `Admin.secret` | set a password or key |
| `POST /api/backup`, `/api/backup-comment` | `Admin.backup`, `backup_comment` | create a backup, change its comment |
| `POST /api/backup-compare`, `/api/restore` | `Admin.compare`, `restore` | show what a backup would change, restore it |
| `POST /api/action` | `Admin.action` | run a command of an add-on |
| `POST /api/stop` | `Server.stop` | end |

**Answers.** Status 200 means the logic answered, also when it refuses (`"ok": false` with
`reason` and/or `messages`). Any other status has the same message form: `no_access` 403,
`not_found` 404, `too_large` 413, `not_json` 415, `bad_request` 400, `aborted` 500. A message is
`{"code", "key", "label", "detail"}`: the page has the sentence for the code, `detail` is the
English reason. The codes of the logic are listed in the head of `logic.py`.

**Order.** Requests to the logic run one after the other under `Server.lock`, because language and
search path of the add-ons belong to the whole process. Exceptions: the overview holds the lock only
while it reads the config, and an action gives it up as soon as it opens a connection.

## Pages and outline

The page builds itself from `/api/state`; `app.js` knows no list of settings. The core pages by
group (`admin_shape.GROUPS`), in their order:

| Group | Pages (`pages.PAGES`) |
|---|---|
| `operation` | `times`, `waking`, `ai`, `quota`, `faults` |
| `reading` | `sources`, `reading`, `packed_files` |
| `dossiers` | `dossier` (one view, see "Editor of the dossier") |
| `on_the_road` | none; the shipped add-ons `questions`, `mail`, `telegram`, `mobile_upload` |
| `support` | `notices` |
| `system` | `company`, `machine`, `modules`, `backups` |

- **Pages hold no rules.** A page says only where a setting stands. Type, limits, selection and
  default come from the registry, the explanation from `config.<key>`, names from `admin.*` keys.
- **Every core setting stands on exactly one page.** The test suite checks this with
  `admin_shape.problems`, together with the texts in every language.
- **Sections** are normal, `advanced` (only with the switch for the advanced view), a table (`rows`
  × `columns`) or have a view of their own (`widget`, drawn by `WIDGETS` in `app.js`: `mode`,
  `week_plan`, `waking`, `connector`, `quota`, `modules`, `actions`, `senders`, `backups`,
  `dossier_editor`). With a `condition` a section only counts while a setting has a certain value.
- **On the page `dossier`** the switch for the advanced view shows nothing more: what is marked
  `advanced` there stands folded under "Fine settings" at its place in the tree, or openly if the
  place has nothing else.
- **Another connector** (`suggestCalculator` in `app.js`): if the calculator does not suit it, the page
  offers the one the connector names (`quota`); it never changes it unasked.
- **Controls** follow the type of the setting (`CONTROLS` in `app.js`). A setting of the type `day`
  gets a date field that may be emptied: `ai.legacy_prepare_from` on the page `ai`, the cutoff date
  for preparing dormant cases (empty: none). A free text gets several lines if its `AdminField` says
  `long`, as `dossier.findings_filter` does (`textControl` also does so by itself for a value or
  default with line breaks, a default of more than 100 characters and the keys `*.texts.*`).
- **Read-only:** `machine.memory`, `machine.work_dir` and `machine.log_folder` are only shown.
- **Add-ons switched on or not** all appear (`module_directory.offers`), so one can be set up before
  it is switched on. One that cannot be loaded, or for which the config holds a wrong value, has no
  settings there, only the reason on the page `modules`; the others still appear.
- **Term lists** show the entered words and the learned ones (`supplement.read.*`) separately; paths
  appear as written, with their `%NAME%`.

## Editor of the dossier

The page `dossier` is one view (`static/editor.js`, widget `dossier_editor`): on the left the
structure of the dossier as a tree, on the right the chosen place. It covers what stands in a
dossier (`dossier.page`, `dossier.header_fields`, `dossier.value_lists`, `features.parties.*`) and
how the AI reads for it (`features.facts.*`).

The editor keeps no values of its own. Every step is an unsaved change like on any other page, so
nothing reaches the config before the common saving. "Undo" takes back the last step only, as long
as nothing else has changed the same settings; typing in one field is one step.

**Terms.** The project page consists of *sections* (headings). A section with the source `ai`
(from the documents) or `facts` (from the facts recorded per document) holds *snippets*: each is one
file of the dossier (`<part>.json`) that the AI writes in one go, with its own instruction and its
*fields*. A field of the type `entries` is a table with subfields. Sections with the source `script`
(a program block) or `fixed` (a fixed text) are written without AI. Fields of the types `value` and
`values` only allow the terms of a *value list*.

### Tree

| Branch | Holds |
|---|---|
| What is a snippet? | explanation only |
| header | header fields, required facts, columns of the web lists, tags |
| project page | sections → snippets → fields → subfields |
| misc | the extra field every snippet gets |
| parties | switch, search for places in the text, fields of the parties list |
| How the AI reads documents | allowed terms, "What matters to your company", comparing and looking up |
| search patterns | date forms and months, words for periods, postal code, mail address (fixed, only shown) |
| value lists | one entry per list; one that a field uses cannot be removed |
| predecessor, start page, technical | the settings of these sections |
| More settings | only if there are any: settings of the page that no other branch shows, such as those an add-on brings with `into="dossier"` (a section with a view or passwords of its own stands below the tree) |

- **Changing:** sections, snippets and fields are moved by dragging or with the buttons (up, down,
  "Move to"). A place that does not fit refuses the entry and says why, for example a table in the
  header.
- **Names:** the technical name of a new field follows its caption until the page is read again or
  somebody sets a name. After that it only changes by hand, and another name means a new field. The
  same holds for the file name of a snippet; only its case makes no difference. The columns of the
  web lists follow a renamed header field, and a renamed value list is renamed in all its fields.
- **Mistakes** (`flawsOf`) are marked with "!" at the place, and at the folded branch above it. These
  are the frequent ones; saving checks all of them (see "Saving").
- **At a snippet** the page shows an example of the stored file, which fields can be found reliably
  (`value`, `values`, `date`, `period`, `case`) and which only by their wording. From five fields on
  it advises dividing the snippet.
- **Search:** the tree has none of its own. The search of the interface finds settings (by name, key,
  page, section, explanation), not single snippets or fields; a hit on this page unfolds the tree
  and opens the place (`jump` in `app.js`, `editor.show`). Refused values lead there the same way.
- **"Copy structure as text"** puts the whole tree with its values on the clipboard.

### What matters to your company

The section starts with the keywords (`features.facts.keywords`) and the filter text for
contradictions (`dossier.findings_filter`, free text; empty shows all), followed by the hints for
the AI; further settings of the reading are folded under "Fine settings". Both first settings can
mean AI work after saving. Neither is one of `refill_order.KEYS`, so `/api/plan` works out no
consequences for finished dossiers; what a change sets off stands in the explanation below each
field. What the AI does then is described in [ai-round.md](ai-round.md).

### New snippet

"New snippet" opens a guide with five steps: the question the dossier is to answer (only a note, not
saved), the topic (becomes the file name), what the AI should look for (the instruction), the fields
with their type and, if needed, a new value list, and the section it goes into. Without a section it
gets one of its own with the source `ai`. Below, the guide shows the file as it will look. Tables
cannot be made here, only afterwards at the field. What was typed stays while somebody looks
elsewhere in the tree; closing the page asks back.

### Trying out search patterns

At a date form, the postal code and the mail address there is a text to try the pattern on; hits are
marked. The browser searches itself, so a bad pattern never holds up the server. The patterns are
regular expressions of Python: `translated` rewrites them for JavaScript, and where it is not certain
that both mean the same, the page says that it cannot try the pattern out. Only for the hits of date
forms it asks the server (`/api/read-dates`), which day the program reads in them; a hit that is no
date, or lies outside the years that count, is shown as dropped. In a date form the mark
`registry.MONTH_NAME` stands for the names in `features.facts.months` and their abbreviations.

### Templates

A template is a file `vbkb/config/templates/<language>/<name>.json`; a new file is a new template,
without a change to the program. The page offers those of the set `language`; without any, the button
is missing. A template needs no counterpart in another language.

- **Fields:** `title`, `text`, `notes` (sentences to read before; may be missing) and `settings`,
  written as in the config. `settings` holds `dossier.page`, `dossier.header_fields` and
  `dossier.value_lists` (`dossier_templates.SETTINGS`) and may add `features.facts.keywords` and
  `dossier.findings_filter` (`OPTIONAL`), nothing else. Missing fields of an entry get their
  default. A file with a mistake is left out with a warning in the log.
- **Rules the test suite checks:** the structure is valid, uses all three program blocks and every
  list it brings. A snippet with the same file name has the same fields and types in all templates
  of a language and in its default page; otherwise old content would count as valid under another
  structure.
- **Taking over the whole structure** replaces the three settings in `SETTINGS`, after a question.
  The parties list and the value lists it uses stay. Columns of the web lists whose header field is
  gone are named beforehand; they stay in the setting and are empty. Keywords of the template are
  added to the own ones (case does not count); its filter text is taken over only if the company
  has none.
- **Taking over one snippet** puts it into the section with the same title, otherwise into a new
  one, and brings its value lists along, but no keywords and no filter text. Names already taken
  get a number.

Both are steps like any other: unsaved, and they can be undone.

### Consequences for finished dossiers

A change to `refill_order.KEYS` (`dossier.page`, `dossier.header_fields`, `dossier.value_lists`,
`dossier.refill`) can mean work for the AI in every finished dossier. The page decides nothing of
this itself: it sends the unsaved changes to `/api/plan` and shows the answer, at the place in the
tree and again in the comparison before saving. The server compares the shapes before and afterwards
(`shape_change.judge`) and gives each affected part the strongest verdict:

| Verdict | Reasons | What happens |
|---|---|---|
| `refill` | new field, field moved here from another place, type changed between types written alike (`text`, `date`, `value`, `case`; `texts`, `values`), refill ordered | the AI writes the part anew in all dossiers; saving enters the order |
| `fills_itself` | new snippet, first snippet with the source `facts`, written along with another `facts` snippet | the AI writes the part in all dossiers without an order |
| `fills_itself` | type changed to one written differently | the same, but only in dossiers in which the field is filled |
| `keep` | instruction, source, terms added | the content stays until somebody orders "fill anew" |
| `keep` | terms removed | dossiers that hold such a term are filled again without an order, the others stay |
| `display` | order, heading, caption, field or snippet removed, field shown in the header or not | only the page is rebuilt, without AI |

- All snippets with the source `facts` are written together: if one is due in every dossier, the
  others are too. With the first one the AI also begins to read the facts of all documents, which
  uses far more quota than the snippet.
- A removed field or snippet disappears from the page. A snippet's file stays; the content of a
  field stays in the file until the AI writes that part the next time.
- **`dossiers`** (`settings_change.as_data`) holds `groups` (sentences by `quota`, `free`, `keep`) and
  `notes` on the whole, and under `parts` the same per part. The sentences come from
  `render/refill_text.py`, so `vbkb set` says the same ([rendering.md](rendering.md)).
- The parties list is not part of this: changed fields only apply to parties found from then on.

**"Fill anew in all finished dossiers"** stands at every saved snippet and at the header. It enters
an order in `dossier.refill` (`part`, and `mark` with date and time). Until it is saved it can be
taken back with the button in the same place; afterwards the entry stays, because the scan computer
remembers by part and mark that it is done. A new order for the same part replaces the entry. In the
next AI round the program notes the part in the finished dossiers and the AI writes it again bit by
bit; until then the text so far stays. Only a part whose content no longer fits the structure says
"not captured yet" ([ai-round.md](ai-round.md#refill-orders-vbkbtasksdossier_refillpy)).

## Saving

Changes collect in the browser and are saved together, after a comparison and with a reason.
Resetting a setting removes its entry from the file, so the base or the default applies again.

1. `/api/state` hands out a **stamp**, the fingerprint of the config file and its base
   (`Admin.stamp`). `/api/save` sends it back. If it no longer fits, the answer is
   `changed_meanwhile` and nothing is written; the page offers to read anew and keeps the entries.
2. Without a reason: `no_reason`. Wrong values, unknown or read-only settings: `invalid`, one
   message per place with its readable name.
3. The new config is read as the next round would read it, with the add-ons that run then
   (`_afterwards`). What would not run is not saved. The stamp is checked once more.
4. If the change concerns the structure of the dossier (`logic.SHAPE_KEYS`), the project page and,
   while it is switched on, the parties list are checked as a whole (`_shape_messages`). One that
   was valid and would not be afterwards is refused with `shape_invalid` or `parties_invalid`,
   because no page would be rebuilt any more. One that already had mistakes can be saved, so they
   can be corrected one by one.
5. `settings_change.set_values` enters the refill orders the change needs in `dossier.refill` and
   takes out those of removed parts, in the same write; `changed` in the answer then names
   `dossier.refill` too. Below it `write.set_values` writes everything or nothing, with
   `<config>.bak` and the change log `config_changes.log`. Only the named file changes, never its
   base.

In an object list the entries nobody touched stay in the file exactly as they are, with comments
and unknown keys (`_merged`). `aborted` means that writing failed on the way and the config is no
longer the one before. A save takes effect with the next round; `setup_again` in the answer means
the wake plan changed and the setup has to run again ([service.md](service.md)).

## Actions, senders, passwords

- **Actions** are commands of a running add-on, only those in `actions.ACTIONS`: `<add-on>-check`,
  `<add-on>-read-pointer`, `<add-on>-look-up`, and `release`. They run inside the server process
  with its config. The answer is what the add-on logs meanwhile, without lines marked
  `log.COMMAND_LINE` (they only help at the command line). One action at a time; a second one is
  refused with `action_running`. Before the read pointer the page asks back (`confirm`).
- **Unknown senders:** an add-on that remembers who wrote without being on its list gives them in
  `AdminPage.senders` (shipped: `telegram`); from there they can be looked up and released. See
  [questions-on-the-road.md](questions-on-the-road.md).
- **Passwords and keys** stand in the sections that name them in `secrets`. They are set one by one
  and at once, not with the other changes, through `secret_store.set_value`. Without
  `machine.secrets_file` none can be set (`no_secrets_file`).

## Overview

`overview.read` only collects what the program already determines: `alive` (last sign of life from
`_state.js`), `faults`, `quota` (`levels`, `refusal` and `display` of the quota calculator), `ai`
(the content of the AI page), `next_wake` and `changes` (the last lines of the change log).
Beside them the page shows the plan of the week and which add-ons are on. While it is visible it asks again every 30 seconds.

Every part has its own `problem` (codes in the head of `overview.py`), so one that fails does not
hide the others. The ledger is opened with `ledger.open_read_only`: never created, only a short wait
for locks. An overview during which the config changed is read again (`Server._steady_overview`).

## Backups

A backup is a copy of the config and, if it lies in the same folder, its base, with an optional
comment. Never in it: the secrets file, a base in another folder (the page names it), the change
log.

- **Place** (`backup.location`): beside the config folder. With the default path that is
  `_Config_backups/pipeline/<YYYY-MM-DD-HHMMSS>/` with `files/` and `comment.txt`. The program never
  deletes a backup.
- **Created** by hand on the page `backups`, and automatically before each restore. Saving creates
  none, only `<config>.bak`.
- **Compare** shows per setting the value now and afterwards, and what would not run then
  (`not_running`, which does not prevent restoring).
- **Restore** takes the whole backup or nothing, with the stamp of the comparison and the same check
  as a save. It writes through `write.restore`: every file atomically, the config last, one line per
  changed setting in the change log. `restart` in the answer: one of the three locations changed,
  which only holds after the processes start again.
- **Not restored: the content of the dossiers.** A backup holds settings only. Restoring does not
  go through `settings_change`: it enters no refill orders, names no consequences for finished
  dossiers and does not check the structure of the dossier as a save does. A field that comes back
  this way stays empty in finished dossiers if its content is no longer in the file, until somebody
  orders "fill anew" for its part. The program does not say so.

## A page of an add-on

An add-on without a page gets a simple one: one section with all its settings under their
technical names, in the group `system`. For a page of its own:

1. Define `ADMIN_PAGE = domain.AdminPage(name=..., group=..., order=..., sections=...)` in the
   module. Connectors and calculators pass it as `admin_page` of `CONNECTOR` / `CALCULATOR`.
2. Name every own setting in exactly one `AdminField`; only `hidden` ones may be missing. Settings
   of the core are not allowed there. Besides `key` a field can be `advanced` or `read_only`, offer
   `suggestions` for a free text, or be `long` (a text of several sentences).
3. Put the texts into the catalog of the add-on, for every language: `admin.page.<page>.title` and
   `.intro`, `admin.section.<page>.<section>.title` and `.text`, `admin.label.<key>`,
   `admin.secret.<name>`; the full list is in the head of `admin_shape.py`. An add-on without a
   catalog uses `AdminPage.texts`.
4. Sections that only count while the add-on is on: `condition=("features.addons", "<name>")`.

**Sections on a core page:** with `into="<core page>"` the page is none of its own and `group` stays
empty. The connectors do this with `into="ai"`, the calculators with `into="quota"`; their sections
stand directly behind the choice, and `title` and `intro` become name and sentence of the choice.

**Views and actions:** `widget="actions"` shows the buttons for the commands named above,
`widget="senders"` together with `AdminPage.senders` the unknown senders. The question before the
read pointer is `admin.confirm.<page>.read_pointer`.

**A wrong page never stops an add-on.** `module_directory.offers` checks it in every language of the
catalog; with a mistake the log names the first one and the simple page appears instead. A round
does not check pages. A secret from `SECRETS` that no section names stands in the last section.

Examples: `vbkb/addons/telegram/__init__.py` (page with views and secrets),
`vbkb/addons/quota_budget/__init__.py` (sections on a core page).

## Related docs

- [config-and-addons.md](config-and-addons.md) — registry, writing, secrets, extension point
- [rendering.md](rendering.md) — page shape, the sentences about finished dossiers
- [ai-round.md](ai-round.md) — how the AI fills dossiers and carries out refill orders
- [service.md](service.md) — wake plan, heartbeat
- [questions-on-the-road.md](questions-on-the-road.md) — channels, read pointer, release
- [quota-budget.md](quota-budget.md), [ai-connector-claude.md](ai-connector-claude.md) — the
  calculators behind the levels
