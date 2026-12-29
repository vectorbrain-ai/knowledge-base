---
name: vbkb-case-notes
description: 'Team notes on a case (project, offer …) in the vbkb memory: things from calls, meetings and agreements nobody should forget. Use it when the user wants to note something on a case ("note on project 4711 …", "keep for everyone that …"), read the notes ("what did we note on 4711?", "what was changed on the dossier?"), correct or add a detail of the case page ("the client is X, not Y", "this is missing on the page"), or settle a contradiction between documents ("the 14th applies", "that is none", "open that again"). Writes dated entries into `_Notes.md` in the case folder, visible to the whole team. Not for the user''s own work state or to-dos.'
---

# vbkb-case-notes

One log per case: free team notes next to the case page. No tasks, no due dates, nothing pops
up — people read it when they work on the case. Three modes: **note**, **correct the dossier**,
**read**.

## Where and how

- File: `_Notes.md` in the case folder, next to `_Project.md`. Find the case as in the skill
  `vbkb-navigation` (several hits: ask, never guess).
- The file belongs to **people**. The scan machine creates it once for every new case and then
  only reads it; it works corrections into the case page in a later AI round. Never write into `_Project.md`
  or `_Parts/`.
- Write with the normal file tools (`Read`, then `Edit`). If the file is missing, create it with
  this head (number and name from `num:` and `name:` in the header of `_Project.md`, else the
  folder name; the word "Notes" in the company's language):
  ```
  # Notes – <number> <name>
  [[_Project]]
  ```
- **Language of the block names.** The scan machine recognises only the names of the company's
  language. The first word of the file's title tells you which:

  | Title | Open block | Block taken over | End mark |
  |---|---|---|---|
  | `# Notes – …` | `## Changes to the dossier` | `## Changes to the dossier — taken over` | `<!-- End of changes -->` |
  | `# Notizen – …` | `## Änderungen an der Akte` | `## Änderungen an der Akte — übernommen` | `<!-- Ende der Änderungen -->` |
  | `# Notas – …` | `## Cambios en el expediente` | `## Cambios en el expediente — incorporados` | `<!-- Fin de los cambios -->` |

  Write the names exactly; with any other wording the corrections are silently ignored.

**Note or own work?** Do colleagues need it to go on with this case? Yes → here. No — own work
state, own to-dos → not here. "Note on <number> …" counts as a case note without asking; if it is
unclear, ask once. When in doubt, not here: everyone sees a note here at once.

## Mode 1 — Note

1. Find the case.
2. Take the content over freely, nothing smoothed. Several points → several bullets.
3. Under a heading with today's date; if there is one for today, add below it:
   ```
   ## 2026-12-18
   - Access only via the west gate (agreed by phone with the client).
   ```
4. Confirm in one sentence what was noted on which case.

## Mode 2 — Correct the dossier

For "the client is X, not Y", "the deadline is 24.07.2026", "this is missing on the page" — a
detail of the case page that is wrong or missing. Background for colleagues is Mode 1.

1. Find the case.
2. One line per detail, understandable on its own, with **old and new value**: "Client is
   Müller Ltd, not Meier Ltd". Dates always with the year; if the user does not know it, ask,
   never guess.
3. Time and login name:
   `(Get-Date).ToString('yyyy-MM-dd HH:mm', [Globalization.CultureInfo]::InvariantCulture)` and
   `$env:USERNAME` (on Linux `date '+%Y-%m-%d %H:%M'` and `$USER`). Always this form, whatever the
   language of the computer (some languages write `14.05`; the scan machine reads that too, but
   one form keeps the notes alike).
   Put the line at the **top of the open block**:
   ```
   - YYYY-MM-DD HH:MM <login name>: <text>
   ```
   The login name without a colon, or the line is not recognised. If the open block is missing,
   create it with its end mark right below the head, before all other text.
4. Never change or delete a line in the block taken over; to undo a correction, write a **new**
   one ("Client is Meier Ltd, not Müller Ltd").
5. **Settle a finding** (contradiction or unclear place, skill `vbkb-findings`): the same line, its
   text beginning with the id of the finding in brackets. The sign behind the id says what applies:

   | The user says | Id | Text behind it |
   |---|---|---|
   | what applies | `[a3f9c1]` | the value that applies, and the other one; it goes into the case page like any correction |
   | "that is none", "does not matter" | `[a3f9c1-]` | why; nothing on the page changes except that the finding goes |
   | "open that again" | `[a3f9c1?]` | **both values**, never empty; the finding is shown again |

   ```
   - 2026-12-18 14:05 jsmith: [a3f9c1] Delivery date is 2026-03-21, not 2026-03-14
   - 2026-12-18 14:07 jsmith: [77b0e2-] Same address, only written differently
   - 2026-12-18 14:09 jsmith: [c41d08?] Quantity open again: 40 (order) or 80 (confirmation)
   ```
   One line per finding, each written as soon as it is decided. The user never has to name the id:
   take it from `vbkb-findings`. If several findings fit what the user said, ask which one is meant.
6. Tell the user: the case page shows it after the scan machine's next run; until then the
   change stands in the notes. Never say the page is already changed.

## Mode 3 — Read

1. Find the case, read `_Notes.md`.
2. Show it clearly, newest first. No notes: say so.
3. "What was changed on the dossier?": show the open block and the block taken over, with time
   and author. Whether a change really made it onto the page, the page itself shows.
