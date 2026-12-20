---
name: vbkb-navigation
description: 'Finds cases, documents and folders of the company in the vbkb memory. Use it first whenever a question is about a case (project, offer …) by number or name, about a document in a case, or about a folder of the file store ("where is …", "start project 4711", "what do we have on Riverside?"). Reads only; the scan machine writes the memory.'
---

# vbkb-navigation

The memory is the shared folder the vbkb scan machine writes: one case page per case, the
document index, the full texts, and a directory of all folders.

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

This is the basic navigation of the community version. It knows only the fixed places below and
the one sentence per data source in `setup.json` (`purpose`). What each folder of the file store is
for in detail, the company tells you itself (its own notes or skills).

## Where things are

| Path in the memory | What |
|---|---|
| `<dossier folder>/<case>/_Project.md` | the case page: header with `num:` (case number) and `name:`, then the sections. Never edit it |
| `<dossier folder>/<case>/_Document_Index.md` | every document of the case: one `##` per subfolder, one line per file with keywords |
| `<dossier folder>/<case>/<sub>/Analysis_<file>.md` | full text of one document, from the deep scan |
| `<dossier folder>/<case>/_Notes.md` | notes and corrections by people |
| `_Folder_Directory.txt` | all folders of the file store, down to the case: the fallback for searching |

There is one dossier folder per case type (e.g. `Projects/`, `Offers/`); which ones exist, the
memory shows. Folders without a case number are mirrored with their full server path under the
first dossier folder.

## Find a case

Search **level by level**, never with a deep glob over the whole memory (network drive,
thousands of folders): list the dossier folders, then the case folders in them whose name contains
the number or the word (any case), and keep only those with a `_Project.md`.

**The original folder of a case:** `folder_path` in the header of `_Project.md` is the path **on
the scan machine**. Take the header line `# <type><TAB><path>` of its type from
`_Folder_Directory.txt` (Grep `^# `), strip that path from the front of `folder_path` (any case,
`\` and `/` alike) and put the rest behind the `path` of the source of that type in `setup.json`.
Never give `folder_path` as it is; if `_Folder_Directory.txt` is missing, say in one sentence
that you cannot translate it here and name `folder_path` as the path on the scan machine.

- **Several hits:** show the list and ask; never pick one yourself.
- **No hit — fallback: `_Folder_Directory.txt`.** Never read it whole, only search it (Grep with
  the number or the word; for a number, no digit right before or after it). The lines are
  `<type><TAB><path>`, the path relative to the volume of the type. The header lines
  `# <type><TAB><path>` give the path of the volume **on the scan machine**; on this computer the original
  folder is `<path of the source of that type in setup.json>/<path>`. A hit means: the folder
  exists on the file store but is not (yet) in the memory. Name the type and the original folder,
  and read the original if needed.
- **The file is missing:** the scan machine writes it at the end of its first run after setup, and
  only with `features.folder_directory.enabled` (default on). Say so in one sentence and search
  only the memory.
- **Nothing anywhere:** tell the user the case may not be in the file store yet, and stop.

## Find a document

1. **`_Document_Index.md` of the case — never load it whole.** Grep for keyword, name or date,
   with a few lines of context; find the subfolder by its `##` heading (Grep `^## ` with line
   numbers). For all documents of a subfolder, read only that section (offset/limit to the next
   `##`).
2. **Then the full texts:** Grep over the `Analysis_*.md` in the case folder. Read only the hits.
3. **Not in the memory** (excluded or not read yet — you need not find out which): read the
   original in its data source: the case's original folder as in "Find a case", then subfolder
   and file, without further comment.
4. **No hit, but documents without full text or keywords:** say so and offer a deep scan (skill
   `vbkb-deep-scan`), only on the user's yes.

Answer with folder and file name. Content only as far as the page, the index or a full text
gives it; invent nothing.

## A folder must not be read

"This does not belong in the knowledge base", private or confidential folders: only the
administrator at the scan machine decides that, for everyone (`storage.blocklist`). Nothing is
created from the workstation, no file in the original folder either. Name the folder and send the
user to the administrator; the scan machine then removes what it had already read.
