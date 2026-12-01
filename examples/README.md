# Examples

## `mini_case/` — the selftest fixture

A six-sentence abstract with defects deliberately seeded so that every gate has something
to bite on:

| seeded defect | gate it exercises |
|---|---|
| `Prior work show`, `findings indicates` | agreement edits that no linter can verify (declared, not gated) |
| `The the effect` | `known_errors_fixed` (duplicated determiner) |
| `et al, 2020` | `citations` + `et al` punctuation |
| `accuracy,latency` | `punctuation` + comma splice |
| `Sparse Attention`, `sparse-attention` vs `sparse attention` | `terms` (document-wide variant grouping) |
| `suggest … may reduce` | `claim_strength` (tier 1 must survive) |
| `12,000`, `7.5%`, `top-5` | `numbers` |

Files:

| file | role |
|---|---|
| `case.json` | minimal case definition with an `output_contract` |
| `task.md` | task statement; also the genre signal (`journal`) |
| `paper.txt` | the manuscript |
| `example_edits.json` | **example output** — the edits in the shape the checker expects |

### `example_edits.json` is not an answer

It is a demonstration of the *format* and of the granularity a real run must produce. It is
not one of the evaluation cases, it is not an answer to any test case, and it must not be
reused as one. The file says so in its own `_note` field, and `selftest` output is created
under the current directory with an "Example output" banner rather than shipped as a result.

Regenerate the demonstration end to end:

```bash
cd /tmp && python3 /skills/weekly-skill/scripts/polish.py selftest
# writes ./polish_selftest/{work,output}/
```

## Building your own fixture

1. Copy `mini_case/` and replace `paper.txt` and `task.md`.
2. Keep `case_id` unique.
3. Run `prepare` and read `work/BRIEF.md` + `work/audit.json` to see what the audit found
   before you write any edit.
4. Write the edits, then `check`. A first run that fails is normal and useful: each failure
   names a `sid` and a rule, which is faster than re-reading your own prose.

Do not commit a fixture whose expected edits you have not actually run through `check` —
an example that does not pass teaches the wrong format.
