# USAGE

Everything below is runnable without the platform: the skill is a plain CLI plus text
resources, stdlib-only.

## 0. Requirements

- Python 3.9+ (developed and tested on 3.12). No third-party package is required for the
  core pipeline.
- Optional, improves output only:
  - `python-docx` → `polished.docx`
  - `libreoffice`/`soffice` + `pymupdf` → PNG preview
  - `pymupdf` or `pypdf` → PDF text extraction (without either, PDFs fall back to
    `pdftotext`; with neither, `prepare` reports a partial)

Check what the current machine actually has:

```bash
python3 scripts/polish.py doctor
```

## 1. Prepare

```bash
python3 scripts/polish.py prepare --case /input/case.json --work /app/work
```

Reads the case, extracts the manuscript, splits it into sentences with stable ids, freezes
the invariants, builds the glossary, and writes the editorial brief.

Useful flags:

| flag | effect |
|---|---|
| `--paper PATH` | override document discovery |
| `--glossary TABLE.tsv` | add a user glossary (`canonical<TAB>alts<TAB>domain`); rows are always locked |
| `--genre journal\|thesis\|grant\|rebuttal\|abstract\|bilingual\|generic` | force a style profile |
| `--limit N` | cap auto-detected glossary rows (default 120) |

Read `work/BRIEF.md` before editing: it states the source, the assumed genre **and why**,
the glossary size, and how many mechanical errors were found before any edit.

### Language change

By default this is a same-language edit: a revision in another language fails
`language_preserved`. When — and only when — the case declares a target language
(`target_language` in `case.json`, or an explicit "译成英文 / translate into English /
英文版" in `task.md`), the pipeline switches modes:

- `language_preserved` becomes `language_target`;
- `length_band` widens to 0.2–6.0× (Chinese and English character counts differ);
- `minimal_edit` and `edit_granularity` report as not applicable;
- an extra `bilingual.md` is produced with 原文/改文 paired per sentence;
- `prepare` prints `language: zh -> en` so the mode switch is visible, and
  `result.json → language` records it.

There is no translation without that declaration. A model that decides on its own to
answer in English is a defect, not a feature.

## 2. Pack

```bash
python3 scripts/polish.py pack --work /app/work
```

Writes `work/batches/batch_001.json …`. Each batch carries the style profile, the locked
glossary subset for those sentences, and the per-sentence invariants. Tune with
`--batch-size` (default 6) and `--batch-chars` (default 9000).

## 3. Edit

For each batch, read `work/batches/batch_NNN.json` and write
`work/edits/batch_NNN.json`. The format is in `work/EDIT_FORMAT.md` and
`resources/input_format.md`.

**Use the compact shape.** State what kind of change you made and why; the fragments are
derived from the verified diff:

```json
{"sid": "s0007", "revised": "…", "types": ["agreement"], "reason": "plural subject …"}
```

This costs far fewer output tokens than hand-writing `orig`/`new` pairs, and it cannot fail
on fragment boundaries. The explicit `edits[]` shape is still accepted when you want
per-fragment control; then every textual difference must be claimed.

## 4. Check

```bash
python3 scripts/polish.py check --work /app/work   # exit 1 = not acceptable yet
```

Reads `work/qa_report.json`, prints one line per gate, and exits non-zero if any hard gate
failed. It also writes `work/repairs.json`: one concrete fix per violation, ready to merge.
Fix only the named `sid`s and re-run. `--soft` always exits 0 (use it only to inspect, never
to fake a pass).

If the request budget is nearly gone and what remains is declaration shape rather than prose
quality, `python3 scripts/polish.py adopt --work /app/work` completes the ledger from the
diff, labels every touched row `auto_derived`, and surfaces them under `needs_human`. It
never changes the revised text.

Common failures and what they actually mean:

| gate | usual cause |
|---|---|
| `declared_vs_actual` | you changed something and did not list it |
| `claim_strength` | a hedge disappeared, or a weaker verb became a stronger one |
| `edit_granularity` | one declared edit spans most of the sentence |
| `known_errors_fixed` | a detected error (duplicated word, missing space, `et al`) is still there |
| `terms` | a locked variant survived, or the canonical form was replaced |
| `minimal_edit` | the sentence was rewritten rather than polished |
| `coverage` | a sentence was skipped |

## 5. Render

```bash
python3 scripts/polish.py render --work /app/work --out /app/output
```

Produces `result.json`, `polished.md`, `changes.tsv`, `changes.md`, `glossary.tsv`,
`qa_report.json`, `preview.html`, and — when the engines exist — `polished.docx` and
`preview_p*.png`. `result.status` is `success` only if the checker passed; otherwise
`partial`, with the failed gates listed in `uncertainty`.

## 6. Verify the tool itself

```bash
python3 scripts/polish.py selftest      # offline end-to-end on the bundled example
python3 tests/adversarial.py            # 13 injected defects, one per gate
```

`selftest` writes to `./polish_selftest/`, not into the skill directory, so the skill stays
clean and packageable. Both are safe to run on a machine with no network.

## Non-platform use

Nothing requires `/input` or `/app`. If you have a document and no `case.json`:

```bash
cat > /tmp/case.json <<'JSON'
{ "case_id": "my-draft", "paper": "/path/to/draft.md",
  "output_contract": { "polished_text": "revised text", "change_log": "per-sentence log" } }
JSON
python3 scripts/polish.py prepare --case /tmp/case.json --work ./work --genre journal
```

## Troubleshooting

| symptom | check |
|---|---|
| `BLOCKED: no input document` | `case.json` paths resolve relative to the case file; or pass `--paper` |
| `status: partial`, `no_text_layer` | scanned PDF: OCR it first, the skill will not invent text |
| glossary empty | no repeated term variants and no seed match — normal for a very short text |
| every sentence flagged `coverage` | you wrote edits under a filename the loader ignores; it reads `work/edits/*.json` |
| `no_new_errors` fires | your revision introduced a mechanical error the source did not have |
