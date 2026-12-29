---
name: vbkb-navigation
description: 'Finds cases, documents and folders of the company in the vbkb memory. Use it first whenever a question is about a case (project, offer …) by number or name, about a document in a case, about a folder of the file store ("where is …", "start project 4711", "what do we have on Riverside?"), or about what a document of the company says ("which water invoices do we have", "what notice period does the rental contract state?"). Reads only; the scan machine writes the memory.'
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
| `<dossier folder>/<case>/<sub>/Analysis_<file>.md` | full text of one document, also of a mail. Attachments and the contents of ZIP files have their own next to it: `Analysis_<container> › <file>.md` |
| `<dossier folder>/<case>/_Notes.md` | notes and corrections by people |
| `<free folder>/_Document_Index.md` | every document of a free folder, one `##` per subfolder, without keywords |
| `<free folder>/<sub>/Analysis_<file>.md` | the same for the documents in it |
| `_Folder_Directory.txt` | the folders of the file store: down to the case, free folders to a set depth |

There is one folder per data source (e.g. `Projects/`, `Offers/`, `General/`); which ones exist, the
memory shows. **Free folders** (no case number, no dossier) lie in the folder of their own data
source, named as on the file store: `General/Invoices/`. Folders from a further volume carry its
name in front: `<volume> – <folder>`. A free folder `<volume> (loose files)`, named in the company's
language, holds the files directly in the volume: the originals lie there, not in a subfolder of that
name. You recognize a free folder by a `_Document_Index.md` without a
`_Project.md` and without `_Parts/`. Some companies have only free folders and no case at all.

## Letters with a mark: both stored forms

A Mac can store the mark separately (`n` + tilde instead of `ñ`); a plain search misses it. In
**every** search below, from the first on, replace only the marked letters the user typed, **each**
one, and compare the names. In Grep (always any case; opencode: `caseSensitive: false`) by
`(ñ|n.)`: "Muñoz" is `Mu(ñ|n.)oz`, "Núñez" `N(ú|u.)(ñ|n.)ez`, "Álvarez" `(Á|A.)lvarez`. In Glob by
`*` in the source's folder: `*Mu*oz*/_Project.md`, free folders `*Mu*oz*/_Document_Index.md` (only
files, capitals count). Both forms are the same name, no need to ask. But a name typed **without**
the mark ("Munoz") that exists only with it is another name: ask before you open or report anything
(section "No hit: once more without accents").

## Find a case

Search **level by level**, never with a deep glob over the whole memory (network drive,
thousands of folders): list the dossier folders, then the case folders in them whose name contains
the number or the word (any case), and keep only those with a `_Project.md`. For a name, always
search `_Folder_Directory.txt` too (below), even after a hit: a folder above the cases may carry it.

**The original folder of a case:** `folder_path` in the header of `_Project.md` is the path **on
the scan machine**. Take the header line `# <type><TAB><path>` of its type from
`_Folder_Directory.txt` (Grep `^# `), strip that path from the front of `folder_path` (any case,
`\` and `/` alike) and put the rest behind the `path` of the source of that type in `setup.json`.
Never give `folder_path` as it is; if `_Folder_Directory.txt` is missing, say in one sentence
that you cannot translate it here and name `folder_path` as the path on the scan machine.

- **Several hits:** show the list and ask; never pick one yourself. Say for each where it is filed:
  the line "Filed under" ("Abgelegt unter", "Archivado en") near the top of its `_Project.md` names
  the folders above the case. Older pages lack this line: then take the folders above the case from
  `folder_path` in the header, without the path of the volume (as above); only if none is left, it
  lies at the top.
- **No hit, or a name: `_Folder_Directory.txt`.** Never read it whole, only search it (Grep with
  the number or the word; for a number, no digit right before or after it). The lines are
  `<type><TAB><path>`, the path relative to the volume of the type. The header lines
  `# <type><TAB><path>` give the path of the volume **on the scan machine**; on this computer the original
  folder is `<path of the source of that type in setup.json>/<path>` (several sources of that type:
  the line does not say which; it is the one where the folder exists).
- **A hit there: look in the memory before you say anything about it.** If a folder above the cases
  carries the name (a client, a year), the lines below it are the cases. Look for the last part
  of the path among the case folders (with equal names `folder_path` decides), then for its first
  part among the free folders (next section; there perhaps with `<volume> – ` in front). The line
  alone does not prove a case: free folders stand there too, also under the type of a case volume
  and with a number in the name. Only if the memory has neither: the folder exists on the file store
  but is not (yet) in the memory. Name the original folder, and read the original if needed.
- **The file is missing:** the scan machine writes it early in its first complete sweep after setup, and
  only with `features.folder_directory.enabled` (default on). Say so in one sentence and search
  only the memory.
- **Still no hit:** go on with the next three sections.

## Search across all cases

For a question across cases ("which job was that in Hamburg with Meier?", "what have we done with
this surveyor before?"), and whenever neither a case name nor the directory gave a hit. **This is what
the dossiers are for:** the case page holds the key data of a case in fixed fields. Grep one dossier
folder at a time, never the whole memory, any case, first only the names of the files with a hit, in
`_Project.md`, and in `_Parties.md` where it exists.

**Several words:** Grep the rarest first, mostly the name, then the others only in the cases it hit.
**Too many hits or a cut-off list:** a more exact pattern, or the same Grep per part of the case
folders; never take the first ones for all. Open the lines around each hit to see what the name has
to do with the case. Answer with number, name and where it is filed. Several cases fit: show the
list.

**Never go through the full texts of all cases on your own:** every hit has to be read to know what it
means, and that is slow and expensive. If the case pages give nothing, or the user needs really all
cases, say that cases without a written dossier (section "Open a case") are missing in this search, and
ask whether to search the full texts too. Only on a yes Grep the `Analysis_*.md`, with the most exact
pattern the user can give.

## Find something in free folders

For every question without a case, and before you say that a name was not found.

1. **Asked for a folder:** list the folders of the data source and take the one that fits by name or
   by `purpose` in `setup.json`. A folder with neither a document index nor a case page is only a
   level in between: look one level further down. None fits: it may be a subfolder, Grep the
   `_Document_Index.md` of all free folders of the source (subfolders are the `##` headings).
2. **Asked for anything else** (what a document says, a document, a name): **never start in the folder
   whose name fits.** Several data sources: first the one that fits by `purpose`; no hit or unclear:
   the others too. Grep for word, name or date in **all** free folders of the source at once (path
   `<source folder>/`, never the whole memory), in the `Analysis_*.md` **and** in the
   `_Document_Index.md`. The index also lists documents that have no full text: if such a line
   could belong to the subject, read the original.
3. **Then a second Grep, before any answer: other versions.** The valid one often lies elsewhere,
   under a name that says nothing, and may lack the word of the question. Unless the user means one
   certain file or only wants a list, Grep the same path and both kinds of files for what identifies
   the subject in the document you found: contract, customer or policy number, the other party, the
   object, the person. **Open every hit** on the same subject. Too many: use a more exact pattern
   (the number, the full name), never pick by file or folder name.
   The newest one **in force** counts: signed, confirmed or released, start date reached, not replaced.
   A draft, proposal or offer never counts; a supplement changes only what it names, the rest stays.
   File name ("final", "new"), folder and file date prove nothing, the text decides. In the answer
   name the valid version with file and date, the outdated ones in one sentence, and what you
   searched all folders for in this step; if you cannot name that, you are not done: search.

   **A cut-off list is not complete** (opencode: "Results are truncated", after 100 lines): raise the
   limit, or run the same Grep once per free folder, through all of them.
4. For the rest see "Find a document". Free folders never have keywords: that is no reason for a deep
   scan. A document without an `Analysis_*.md` has not been read yet, or the scan machine cannot read
   its kind (photos, for example): read the original.

**The original folder:** `<path of the source in setup.json>/<folder>`. With a name in front: the
source with this `name`; if none has it, the type whose path in a head line of
`_Folder_Directory.txt` (Grep `^# `) ends in this name. If no source fits, name the folder in the
memory and say that you cannot tell the original here.

## No hit: once more without accents

Only for a name without a hit in the case names, the directory, the case pages and the free folders.
One Grep over
`_Folder_Directory.txt` and over the `_Document_Index.md` of the free folders, any case; compare the
names of the free folders the same way. Write each letter that can carry a mark as all its forms plus
`\p{M}*`, whether the user typed the mark or not. "Maria" becomes
`M[aáàâãä]\p{M}*r[iíìîï]\p{M}*[aáàâãä]\p{M}*`; likewise `[eéèêë]\p{M}*`, `[nñ]\p{M}*`,
`[oóòôõö]\p{M}*`, `[uúùûü]\p{M}*`, `[cç]\p{M}*`. Do this for **every** such letter; a shorter
pattern of your own (`I[nñ]igo`) misses names. In Glob `*` instead.

**A hit here is another name, not the same one** (Peña is not Pena), however you came across it. Even
with a single hit your answer is only a question: "Nothing under 'Pena', but there is 'Peña'. Is that
the one you mean?" Then stop, without contents, also if the question is cancelled. Only after the
yes, look in the memory as for every hit in the directory ("Find a case").

**Nothing anywhere** — only after all four searches (cases with the directory, case pages, free folders,
without accents): tell the user the case or document may not be in the file store yet, offer the
search in the full texts of all cases (above), and stop.

## Open a case: is anything missing?

When you open a case, check three things in its folder. None of them there: say nothing about it.
The texts are in the language of the installation.

- **`_Parts/errors.md`** (one line; the evaluation of the case failed twice and is paused; keywords and
  facts from some documents or notes are missing, the line gives only their number): say so in your
  own words, with number and reason.
- **Unreadable files in `_Parts/inventory.md`:** never load the whole sheet. Grep for
  `^### (Not readable|Nicht lesbar|No legibles) \(` with 15 lines after it. Below the heading with
  the number stands one line per file, `- <path> — <reason>`: give the number and the file names
  with their reason, briefly; with many files the first few. If a file made reading crash, the
  block asks to open it by hand and save it again: pass that on, another attempt alone rarely helps.
- **`_Parts/edit.md` with the line "Not possible: …"** ("Nicht möglich: …", "No es posible: …"):
  pass it on, do **not** request again, send the user to the administrator. This counts even if
  one of the other two is there: name them as well, but do not ask.

Otherwise ask once, in the user's language: "Shall I try again?" With failed documents and
unreadable files together: one message, one question. Only on yes request a deep scan (skill
`vbkb-deep-scan`); the one request gives both new attempts. If the user already did that and it is
back: administrator.

## Open a case: is anything new?

The scan machine reads new files by itself, but not at once, and the AI works them into the dossier
later, mostly at night. The user cannot see that, so look both up once per case and conversation, when
you open the case and before you answer:

1. **Not read yet.** Always run this script, never compare by listing the folder yourself: it knows the
   times and what counts. The original folder as in "Find a case";
   `<skill>` is the folder of this file, on Windows:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File "<skill>/assets/new_files.ps1" "<memory>/<dossier folder>/<case>/_Document_Index.md" "<original folder>"
   ```
   On Linux:
   ```sh
   python3 "<skill>/assets/new_files.py" "<memory>/<dossier folder>/<case>/_Document_Index.md" "<original folder>"
   ```
   It prints when the case was last read, then `new`, `changed` or `missing`, time and file, the
   newest first.
   `new` and `changed`: tell the user: "3 new files are not in the memory yet: …" (many: the number and the newest few).
   `missing` has been there for more than two days: say only that it is not in the memory, perhaps
   because the company excluded it, and offer nothing for it. An error, or "stopped after": say in half a sentence that you could
   not check the folder, or not all of it.
2. **Read, but not in the dossier.** `still_not_incorporated: <date>` in the header of `_Project.md`:
   "Documents of <date> are not in the dossier yet." The full texts already have them. The field stands
   only for the kinds of documents the dossier is built from; without it, say nothing.

Nothing new: not a word about it, not even that you looked. **If the new files can matter to the question, read them now:** the
originals for 1, the full texts for 2, and say that the case page does not have them yet.

**Then offer once**, at the end of your answer: "Shall I have the case brought up to date now?"
(German: "Soll ich das Projekt jetzt auf Stand bringen lassen?", Spanish: "¿Quieres que se ponga al
día el caso ahora?"). Without it, it happens by itself. Only
on a yes, with the skill `vbkb-deep-scan`, which says which request fits. Do not offer it if a request is
already pending (say so instead), if `_Parts/edit.md` has the line "Not possible: …", if there are
only `missing` files, or together with another question of this section or the one above: one
question is enough, the one request does it all.

## Work on a case

**Working on one known case, work with its full texts.** The case page is for finding the case and for
an overview; what counts in detail stands in the documents ("Find a document"). Which of their
values contradict each other, and what was decided about it, the skill `vbkb-findings` tells you: load it
before you work with the documents of a case.

**No written dossier.** `_Project.md` then has the line "Not prepared yet …" ("Noch nicht aufbereitet
…", "Aún sin preparar …") and no sections. That is no fault, and with an old case it can stay that
way. Do not stop there: say in one sentence that there is no dossier yet, and get what the user needs
from the full texts. Asked about the case in general, put its key data together: the subfolders from
the `##` headings of `_Document_Index.md`, then the documents that usually hold the facts (order or
contract, offer, latest letters, minutes, final invoice), found by file name or with a Grep over the
`Analysis_*.md` of this case. Name the document for every fact, and say what you did not find. Write
none of it into the memory.

**Then offer the dossier**, once per case and conversation, at the end of your answer: "Shall I have a
dossier created for the project?" (German: "Soll ich eine Akte für das Projekt erzeugen?"). It makes the
case findable across all cases from then on. Only on a yes, with the skill `vbkb-deep-scan`. First check
there whether the AI part is on; if not, do not ask. Do not ask either if a request is already
pending (say so instead), or if `_Parts/edit.md` has the line "Not possible: …".

## Find a document

1. **`_Document_Index.md` of the case or free folder — never load it whole.** Grep for keyword, name or date,
   with a few lines of context; find the subfolder by its `##` heading (Grep `^## ` with line
   numbers). For all documents of a subfolder, read only that section (offset/limit to the next
   `##`).
2. **Then the full texts:** Grep over the `Analysis_*.md` of the case. Free folders: steps 2 and 3 of
   "Find something in free folders"; only to list what lies in one folder, that folder is enough.
   Read only the hits.
3. **Not in the memory** (excluded or not read yet — you need not find out which): read the
   original in its data source: the original folder as in "Find a case" or "Find something in free
   folders", then subfolder and file, without further comment.
4. **No hit, but documents without full text:** they have not been read yet or are of a kind the scan
   machine cannot read. Say so and look into the originals. It reads new cases by itself; only if the
   whole case has no `Analysis_*.md` and cannot wait, offer to have it read now (skill
   `vbkb-deep-scan`, it says which request fits), only on the user's yes. Missing keywords are no reason for one, and do not promise that they will come:
   the AI adds them only if the company uses the AI part of vbkb, and an old case may stay with its
   full text only, because the company has set that. Search the full texts (step 2) instead.

Answer with folder and file name. Content only as far as the page, the index or a full text
gives it; invent nothing.

## A folder must not be read

"This does not belong in the knowledge base", private or confidential folders: only the
administrator at the scan machine decides that, for everyone (`storage.blocklist`). Nothing is
created from the workstation, no file in the original folder either. Name the folder and send the
user to the administrator; the scan machine then removes what it had already read.
