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
| `vbkb/cli/admin/overview.py` | data of the overview; only reads |
| `vbkb/cli/admin/pages.py` | `PAGES`: which core setting stands on which page, pure data |
| `vbkb/cli/admin/static/` | `index.html`, `app.js`, `app.css`: draws what the server describes |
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
| `GET /`, `/app.js`, `/app.css` | – | the three files in `static` |
| `GET /api/state` | `Admin.state` | everything but the overview: `stamp`, pages, settings with type, limits, default and texts, values, modules, secrets; or only `problem` |
| `GET /api/overview` | `overview.read` | see "Overview" |
| `GET /api/backups` | `Admin.backups` | list of the backups, their folder, a base that is in none of them |
| `POST /api/plan` | `Admin.plan` | the week (wake times, quiet window, archive hours) with changes not saved yet, calculated by `rules/time_rule.py` |
| `POST /api/save` | `Admin.save` | save changes and resets |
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
| `reading` | `sources`, `reading`, `deep_scan` |
| `dossiers` | `dossier`, `facts` |
| `on_the_road` | none; the shipped add-ons `questions`, `mail`, `telegram`, `mobile_upload` |
| `support` | `notices` |
| `system` | `company`, `machine`, `modules`, `backups` |

- **Pages hold no rules.** A page says only where a setting stands. Type, limits, selection and
  default come from the registry, the explanation from `config.<key>`, names from `admin.*` keys.
- **Every core setting stands on exactly one page.** The test suite checks this with
  `admin_shape.problems`, together with the texts in every language.
- **Sections** are normal, `advanced` (only with the switch for the advanced view), a table (`rows`
  × `columns`) or have a view of their own (`widget`, drawn by `WIDGETS` in `app.js`: `mode`,
  `week_plan`, `waking`, `connector`, `quota`, `modules`, `actions`, `senders`, `backups`). With a
  `condition` a section only counts while a setting has a certain value.
- **Another connector** (`suggestCalculator` in `app.js`): if the calculator does not suit it, the page
  offers the one the connector names (`quota`); it never changes it unasked.
- **Read-only:** `machine.memory`, `machine.work_dir` and `machine.log_folder` are only shown.
- **Add-ons switched on or not** all appear (`module_directory.offers`), so one can be set up before
  it is switched on. One that cannot be loaded, or for which the config holds a wrong value, has no
  settings there, only the reason on the page `modules`; the others still appear.
- **Term lists** show the entered words and the learned ones (`supplement.read.*`) separately; paths
  appear as written, with their `%NAME%`.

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
4. `write.set_values` writes everything or nothing, with `<config>.bak` and the change log
   `config_changes.log`. Only the named file changes, never its base.

In an object list the entries nobody touched stay in the file exactly as they are, with comments
and unknown keys (`_merged`). `aborted` means that writing failed on the way and the config is no
longer the one before. A save takes effect with the next round; `setup_again` in the answer means
the wake plan changed and the setup has to run again ([service.md](service.md)).

## Actions, senders, passwords

- **Actions** are commands of a running add-on, only those in `logic.ACTIONS`: `<add-on>-check`,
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
Beside them the page shows the plan of the week. While it is visible it asks again every 30 seconds.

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

## A page of an add-on

An add-on without a page gets a simple one: one section with all its settings under their
technical names, in the group `system`. For a page of its own:

1. Define `ADMIN_PAGE = domain.AdminPage(name=..., group=..., order=..., sections=...)` in the
   module. Connectors and calculators pass it as `admin_page` of `CONNECTOR` / `CALCULATOR`.
2. Name every own setting in exactly one `AdminField`; only `hidden` ones may be missing. Settings
   of the core are not allowed there.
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
- [service.md](service.md) — wake plan, heartbeat
- [questions-on-the-road.md](questions-on-the-road.md) — channels, read pointer, release
- [quota-budget.md](quota-budget.md), [ai-connector-claude.md](ai-connector-claude.md) — the
  calculators behind the levels
