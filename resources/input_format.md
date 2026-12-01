# Runtime input format

## `case.json`

The pipeline never assumes a fixed schema. It walks the JSON for any string that looks like
a document path (`.pdf/.docx/.md/.txt`), resolves it relative to `case.json`, and if that
finds nothing it scans the case directory. `case_id` is taken from `case_id` / `caseId` /
`id` / `case`, falling back to the filename stem.

```json
{
  "case_id": "optional-id",
  "title": "optional display title",
  "paper": "manuscript.pdf",
  "inputs": { "manuscript": "manuscript.pdf" },
  "target_language": "en",
  "gene": "journal",
  "output_contract": {
    "polished_text": "the complete revised text, still editable",
    "change_log": "one row per sentence with type and reason",
    "glossary": "the term table that was enforced",
    "status": "success | partial | failed"
  }
}
```

Any key may hold the document path — `paper`, `manuscript`, `document`, `input`, a nested
object, an array — discovery is recursive (depth ≤ 6) and prefers `.pdf`/`.docx`, then
`.md`, then `.txt`, then the largest file.

### `output_contract`

Every field declared here is reproduced in `result.json → output_contract.declared`, filled
in `filled`, and **promoted to a top-level key of the same name**. A field the pipeline
cannot produce is set to `null` and explained in `field_status`; it is never faked.
Aliases (`change_log` ↔ `changes` ↔ `revision_log`, `glossary` ↔ `terms`) are resolved
automatically.

## `task.md`

Free text. The first 6000 characters decide the style profile: keywords for journal /
thesis / grant / rebuttal / abstract / bilingual are matched in that order, and the matched
keyword is recorded in `result.json → style.matched` with `evidence: "task.md"`. Explicit
numbered requirements in this file are the ones the change log is expected to answer; any
question-shaped line is listed in `work/questions.json` so it cannot be silently ignored.

## Glossary input (`--glossary`)

Tab-separated, no header, comment lines starting with `#` ignored:

```
canonical<TAB>alts(;)<TAB>domain
```

`alts` are same-language non-preferred variants. A row supplied this way is always
**locked** (the user asked for it explicitly), unlike seed rows which lock only when the
manuscript itself mixes forms. Language is detected from the canonical string; a row only
polices text in its own language.

## Editing batch (`work/edits/batch_NNN.json`)

Compact shape (default — fragments are derived from the diff):

```json
{"batch": 1, "items": [
  {"sid": "s0007", "revised": "The complete revised sentence.",
   "types": ["agreement"], "reason": "plural subject requires a plural verb",
   "needs_human": null, "uncertain": null}
]}
```

Explicit shape (per-fragment control):

```json
{"batch": 1, "items": [
  {"sid": "s0007", "revised": "…",
   "edits": [{"type": "agreement", "orig": "results was", "new": "results were",
              "reason": "plural subject requires a plural verb"}]}
]}
```

- one entry per `sid` in the matching `work/batches/batch_NNN.json`, no extras;
- `revised` is the whole sentence; if no change is needed, repeat the source verbatim with
  `"types": []` or `"edits": []`;
- compact: a changed sentence with no `types` or no `reason` fails `edit_reasons`;
- explicit: every textual difference must be covered by a declared edit, or
  `declared_vs_actual` fails, and `edits[].orig`/`new` must be fragments —
  `edit_granularity` rejects a whole-sentence "grammar fix";
- `type` comes from `resources/edit_taxonomy.md`;
- claim-affecting types (`modality_change`, `relation_change`, `quantifier_change`) require
  a reason **and** a non-null `needs_human` string.

## Runtime paths

| Path | Role |
|---|---|
| `/input/case.json`, `/input/task.md` | provided by the platform |
| `/skills/weekly-skill/` | where the skill is installed |
| `/app/work/` | scratch: segments, audit, glossary, batches, edits, qa_report |
| `/app/output/` | deliverables, including `result.json` |

All commands accept `--work` and `--out`, so nothing depends on those paths existing.
