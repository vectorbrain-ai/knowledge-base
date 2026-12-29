---
name: vbkb-findings
description: 'Contradictions and unclear places in the documents of a case (project, offer …) in the vbkb memory. Use it whenever you work with the documents of a case: before you rely on a sum, a date, a quantity or a party from them, and as soon as two documents give different values for the same thing. Also for "find all contradictions in project 4711", "such in diesem Projekt alle Widersprüche", "busca todas las contradicciones del proyecto", "give me all findings", "gib mir alle Befunde", "what is still open or unclear on 4711?", "filter that by our rule", "go through the contradictions with me", "that is not a contradiction", "I want to adjust the filter rules", "I never want to see findings about …". Not for folders without a case.'
---

# vbkb-findings

A finding is a contradiction between documents of a case, or a place that can be read in two ways.
Each case has one list of them for everyone. **Every finding goes into the list, none is thrown away;**
the filter only decides what people are shown. When in doubt: it is new, it is open, the filter shows
it. What you bring up during other work is narrower ("While you work on a case").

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

**A folder without a case** (no `_Parts/`) has no list and no filter: never bring up a contradiction
there on your own. If the user asks you to search there, search, answer in the conversation, and write
nothing.

## The list and where each finding stands

Read these at the start of work on a case (find it with `vbkb-navigation`):

- `_Parts/findings.json` of the case: `findings`, each with `id`, `also` (further ids of the same
  finding), `kind`, `subject`, `places` (`rel_path`, `date`, `value`), `what`, `resolved`,
  `touched`, `filter`. No file: no findings yet. Only the scan machine writes it.
- `<inbox>/findings/<dossier_id>_*.json`: handed in, not yet entered. They count like the list.
  `<dossier_id>` stands in `_Parts/key.json` of the case.
- `_Notes.md` of the case: what people decided.
- `<memory>/_Dossier_Structure.json`, key `findings`: `definition` (what counts as a finding; follow
  it. "Report" there means: into the list, not: tell the user), `filter` (the company's filter text) and `filter_checksum`. Without `filter` the company
  filters nothing: everything open is shown.

The first that applies:

1. **Settled:** a dated line in the notes begins with one of its ids, `[a3f9c1]` or `[a3f9c1-]`. The
   latest such line counts; if that is `[a3f9c1?]`, the finding is open again and always shown.
2. **Resolved:** `resolved` names the later document that makes clear what applies.
3. **Filtered:** `filter.show` is `false` and `filter.checksum` is today's `filter_checksum`. A
   judgement with another checksum, or without a filter text, does not count.
4. **Open:** everything else.

If an open finding has `touched`, a further document concerns it, but it is not certain that it makes
clear what applies: whenever you name the finding, name that document (`rel_path`) and its `reason` too.

Two findings are the same if they are about the same thing, their values are the same and they share a
document. The same values for another thing are a finding of its own. Unsure: it is a new one.

## While you work on a case

1. Do the work and answer first. Never search for contradictions on your own; what counts here is what
   you come across in the documents you read anyway, and what the list already holds.
2. After the answer, one sentence for each open finding that **belongs to the topic of this work** and
   that the filter shows, whether new or long in the list: both values, both documents. The user likes
   to settle these right away. Each only once per conversation.
   - Work on the contract: the contract sum, the payment term, an agreed deadline. Not the date of a
     meeting, not the quantity in a delivery note.
   - A value your answer rests on always belongs.
   - Another topic, or unsure whether it belongs: say nothing, not even that there are more. It is not
     lost: step 4 enters it.
3. Name a filtered one only if it affects this very piece of work. Of a settled one, name only the
   decision, and work with it.
4. Enter what is not in the list yet, those you did not name too, without asking and without
   mentioning it ("Hand in").
5. If the user says what applies, or that it is none: settle it ("Settle").

## Search on request

"Find all contradictions in this project."

1. Go through the full texts of the case and compare with the list.
2. Hand in all new ones at once, without `filter`, before you go on: they are safe even if the
   conversation ends here.
3. Name all new and all open ones, **unfiltered**; the settled and resolved ones separately, with the
   decision or the document. Of those already filtered give the number, and show them if the user wants.
4. **"Filter that by our rule":** judge every open one by the filter text, say how many remain, and
   name those. Then hand in the judged ones once more, now with `filter`: same `id`, `kind`, `subject`
   and `places`. Only open ones: handing in a resolved one opens it again. Without a filter text, say
   that the company has none.
5. Go through what remains one by one. Settle each at once, not at the end: if the user stops after
   ten, ten are settled.

**"Give me all findings":** the whole list, each with where it stands; settled with the decision,
resolved with document and reason, filtered with the reason.

## Hand in

One file per case for everything found so far, never one per finding. What you find later in the
conversation goes into a new file with only that: the first may already have been taken.

1. **Write the list** with your normal file tool as `<list>`, a new file in the folder `temp` of
   `setup.json`:
   ```json
   [
     {
       "id": "NEW",
       "kind": "contradiction",
       "subject": "Delivery date",
       "places": [
         {"rel_path": "Order/Order.pdf", "value": "2026-03-14"},
         {"rel_path": "Mail/Confirmation.msg", "value": "2026-03-21"}
       ],
       "what": "The confirmation names a later delivery date than the order and does not say why.",
       "filter": {"show": true, "reason": "Dates always count.", "checksum": "<filter_checksum>"}
     },
     {
       "id": "NEW",
       "kind": "unclear",
       "subject": "Quantity",
       "places": [{"rel_path": "Order/Order.pdf", "value": "2 x 40 or 80"}],
       "what": "It can mean 40 or 80 pieces.",
       "filter": {"show": false, "reason": "Below the limit.", "checksum": "<filter_checksum>"}
     }
   ]
   ```
   - `id`: `NEW`; the script rolls it. Only a finding that already has an id keeps it.
   - `contradiction` has two places, `unclear` one.
   - `rel_path`: `source` in the header of the `Analysis_<file>.md`; for an original without one, its
     path below the case folder, with `/`.
   - `value`: as it stands in the document, always in quotes. `subject` and `what` in the company's
     language, `what` in one sentence.
   - `filter`: only your judgement by the **company's** filter text, with the `filter_checksum` you read
     beside it. Unsure: `true`. Leave `filter` out if there is no filter text or you have not judged.
2. **Run this**, replacing only `<inbox>`, `<dossier_id>` and `<list>`:
   ```powershell
   $ErrorActionPreference = 'Stop'
   $inbox = '<inbox>'; $case = '<dossier_id>'; $list = '<list>'
   if (-not (Test-Path -LiteralPath $inbox)) { throw 'inbox not reachable' }
   $text = [regex]::Replace([IO.File]::ReadAllText($list), '"id":\s*"NEW"',
     { do { $id = [guid]::NewGuid().ToString('N').Substring(0, 6) } until ($id -match '[a-f]')
       '"id": "' + $id + '"' })
   if ($text -notmatch '^\s*\[') { throw 'not a list' }
   $head = [ordered]@{ dossier_id = $case; computer = $env:COMPUTERNAME
     time = (Get-Date).ToString("yyyy-MM-dd'T'HH:mm:ss", [Globalization.CultureInfo]::InvariantCulture)
   } | ConvertTo-Json -Compress
   $json = $head.TrimEnd('}') + ',"findings":' + $text + '}'
   $count = @{ contradiction = 2; unclear = 1 }
   foreach ($item in (ConvertFrom-Json $json).findings) {
     $bad = @($item.places | Where-Object { -not $_.rel_path -or $_.value -isnot [string] })
     if ($item.id -cnotmatch '^(?=.*[a-f])[0-9a-f]{6}$' -or $bad.Count -or
         $count["$($item.kind)"] -ne @($item.places).Count) {
       throw "id, kind or places wrong: $($item.subject)" }
     "$($item.id) $($item.subject)"
   }
   $folder = "$inbox\findings"; [void][IO.Directory]::CreateDirectory($folder)
   $name = $case + '_' + [guid]::NewGuid().ToString('N').Substring(0, 6) + '.json'
   [IO.File]::WriteAllText("$folder\.$name.tmp", $json, (New-Object Text.UTF8Encoding $false))
   Move-Item -LiteralPath "$folder\.$name.tmp" -Destination "$folder\$name"
   ```
   On Linux the script below the list.
   It prints the id of each finding; you need them to settle.
3. An error: nothing was handed in. Correct the list and run it again. If the inbox is not reachable, say
   so with the number of findings not entered, show them if the user wants, and write nowhere else.

Step 2 on Linux:

```sh
python3 - <<'EOF'
import datetime, json, os, re, secrets, socket
inbox, case, list_ = "<inbox>", "<dossier_id>", "<list>"
assert os.path.isdir(inbox), "inbox not reachable"
with open(list_, encoding="utf-8-sig") as file:
    items = json.load(file)
assert isinstance(items, list), "not a list"
for item in items:
    if item["id"] == "NEW":
        while not re.search("[a-f]", item["id"]):
            item["id"] = secrets.token_hex(3)
    places = item["places"]
    good = re.fullmatch("(?=.*[a-f])[0-9a-f]{6}", item["id"])
    good = good and len(places) == {"contradiction": 2, "unclear": 1}.get(item["kind"])
    good = good and all(p.get("rel_path") and isinstance(p.get("value"), str) for p in places)
    assert good, "id, kind or places wrong: " + item["subject"]
    print(item["id"], item["subject"])
time = datetime.datetime.now().isoformat(timespec="seconds")
content = {"dossier_id": case, "computer": socket.gethostname(), "time": time, "findings": items}
folder = os.path.join(inbox, "findings")
os.makedirs(folder, exist_ok=True)
name = f"{case}_{secrets.token_hex(3)}.json"
with open(os.path.join(folder, f".{name}.tmp"), "w", encoding="utf-8") as file:
    json.dump(content, file, ensure_ascii=False)
os.rename(os.path.join(folder, f".{name}.tmp"), os.path.join(folder, name))
EOF
```

The scan machine enters the file in its next round, without AI; until then it lies in the inbox, where
every colleague's AI reads it too. Never say that a finding is already on the case page.

## Settle

With the skill `vbkb-case-notes`, Mode 2: one line per finding in `_Notes.md`, beginning with its `id`
from the list (not one from `also`), or with the id the script printed. Hand in a finding that is in
neither list nor inbox first. The user never has to name an id: say which finding you mean in words,
and ask if several fit.

## Two filters

| | Company's filter | The user's own filter |
|---|---|---|
| Stands in | `filter` in `_Dossier_Structure.json` | the user's own memory (`personal_memory` in `setup.json`) |
| Decides | the case page, for everyone | what you name to this user; goes before the company's |
| Changed by | the administrator | the user, by telling you |

- "I never want to see …" is the user's own filter: note it in their memory, without asking anyone.
- The own filter works on the **full list**: all open and all filtered findings, never only those the
  company's filter shows. Only settled and resolved ones stay out.
- The own filter never gets into a file you hand in. `filter` there is always the judgement by the
  company's text, even if this user sees something else.

## Adjust the company's filter rules

"I have 150 findings here and want to adjust the filter rules."

1. Rewrite the filter text with the user, in plain sentences: what settles itself, from what amount on
   something counts, which topics matter.
2. Apply the draft to all open and filtered findings of this case and show what would remain, and what
   would newly disappear. Repeat until it fits. Hand in none of these judgements: the draft is not in
   force.
3. Give the user the finished text for the administrator, who enters it at the scan machine (setting
   `dossier.findings_filter`, in the admin interface "Which contradictions are shown"). The scan
   machine then sorts the open findings of all cases again.
