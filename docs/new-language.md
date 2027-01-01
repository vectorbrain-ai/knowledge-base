# Adding a language

Everything a person reads — pages, dossiers, commands, mails, answers, the admin interface —
comes from language files. A new language is a set of new files, no code. vbkb ships English (`en`, US),
British English (`en_gb`), German (`de`) and Spanish (`es`); one language per installation, chosen with `language` in the config.

## The files

A language is named by its two-letter code (ISO 639-1, lower case), e.g. `fr`. You need one file
for the core and one for every add-on you use:

| File | Contents |
|---|---|
| `vbkb/render/wording/<code>.py` | `NAME`, `DEFAULTS`, `TEXTS` — the core; this file makes the language exist |
| `vbkb/addons/ai_opencode/texts/<code>.py` | `TEXTS` of the AI connector opencode (the default) |
| `vbkb/addons/quota_budget/texts/<code>.py` | `TEXTS` of the budget (the default quota calculator) |
| `vbkb/addons/ai_claude/texts/<code>.py` | `TEXTS` — only with Claude Code and a Claude subscription |
| `vbkb/addons/quota_brake/texts/<code>.py` | `TEXTS` — only with the brake (Claude Code) |
| `vbkb/addons/questions/texts/<code>.py` | `DEFAULTS`, `TEXTS` — only if you use questions from the road |
| `vbkb/addons/mail/texts/<code>.py` | `TEXTS` — only with the mail add-on |
| `vbkb/addons/telegram/texts/<code>.py` | `TEXTS` — only with the Telegram add-on |
| `vbkb/addons/mobile_upload/texts/<code>.py` | `TEXTS` — only with filing from the road |

If an add-on that is switched on lacks the configured language, vbkb stops and says so — there is
no fallback to English.

- `NAME` — the English name of the language (`"French"`); it tells the AI which language to
  write in.
- `TEXTS` — every text shown, by key. Keep the keys and the placeholders in braces (`{case}`,
  `{count}`) exactly as they are; translate only the text around them. Double braces
  (`{{time}}`, texts of the admin interface) stay double.
- `DEFAULTS` — settings that depend on the language: month names and date forms for finding
  dates in documents, words for periods (`to`, `until` …), postal code pattern, legal forms of companies (`ltd`, `gmbh` …), keywords
  for deadlines and amounts, role names, the names of the AI skills, and in `questions` the
  patterns that recognise quoted mail headers (`On … wrote:`). These are regular expressions and
  lists; adapt them to how documents in your language actually look. A company can still
  override each of them in its config.

## Step by step

1. Copy the files of the language closest to yours, e.g. every `es.py` to `fr.py`.
2. Translate them. An AI does this well — give it one file at a time with the instruction to
   keep keys, placeholders and Python syntax unchanged, and to adapt `DEFAULTS` (dates, postal
   codes, legal forms) to the country.
3. Check that nothing is missing:

   ```sh
   uv run python -m pytest tests/test_wording_languages.py
   ```

   It compares every language with the others: same keys, same placeholders, a `NAME`.
4. Install the OCR language data for Tesseract (Linux: `sudo apt install tesseract-ocr-fra`;
   Windows: tick the language in the Tesseract installer).
5. Set the language in the config:

   ```json
   "language": "fr",
   "read": { "ocr_language": "fra" }
   ```

   With the Telegram add-on also `"telegram": { "language": { "language": "fr" } }` for the
   speech recognition.
6. Restart the service (the languages are detected once at start) and run `vbkb check`.

## Before you switch an existing installation

The language is chosen once, at setup. Role names, captions and some values stored with the
dossiers come from the language file; after a switch, what is already stored no longer matches
the new language. Choose the language before the first run. File and folder names in the memory
(`_Project.md`, `_Parts/` …) are fixed in English and do not change with the language.

## Give it back

If your language works on your own documents, a pull request with the files is welcome — that is
how tested languages get into vbkb.
