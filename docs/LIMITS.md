# LIMITS

Written down so a reviewer does not have to discover them by being surprised.

## What the pipeline cannot do

1. **No OCR.** A PDF without a text layer produces `status: partial`, a `no_text_layer`
   entry in `uncertainty`, and no invented content. `pymupdf` → `pypdf` → `pdftotext` are
   tried in that order; if all fail, the run stops honestly.
2. **The linter is a rule set, not a parser.** It detects objectively decidable defects:
   duplicated words, spacing, bracket balance, `et al` punctuation, repeated punctuation,
   full-width/half-width mixing, plural agreement on a fixed list. It does not detect
   subject–verb agreement in general, article choice in complex noun phrases, or collocation
   errors. Those remain model judgement — declared in the ledger, but not machine-verified.
3. **Claim strength is a word list.** A hedge expressed in vocabulary absent from
   `resources/modality_lexicon.tsv` is not detected, so a shift there passes. The failure is
   silent by nature: an undetected hedge looks exactly like a preserved one. Extending the
   table is the mitigation, and the tier of every sentence is printed in `audit.json` so a
   reviewer can spot a wrong tier.
4. **Term variants are string keys.** `cell viability` / `cellular viability` are not grouped
   automatically; only case/hyphen/space variants are. Cross-language pairs require an
   explicit glossary row.
5. **Whitespace-only changes are invisible to the ledger.** The diff normalises whitespace,
   so "two spaces → one" is repaired by the loader and never appears in `changes.tsv`. On
   plain-text input the loader already collapses runs, so this class of defect cannot be
   reported as an edit.
6. **Sentence splitting is heuristic.** Abbreviations, decimals and protected math spans are
   handled; an unusual abbreviation can still cause a wrong split. The consequence is a
   merged or split `sid`, which shows up as a `sentence_integrity` or `length_band` flag
   rather than as silent text loss.
7. **No semantic truth check.** The skill guarantees the revision says the same thing as the
   source. If the source claim is wrong, the polished text is a well-documented wrong claim.
8. **No DOCX round-trip fidelity.** The `.docx` is generated from the polished markdown;
   original styles, track-changes, comments and cross-references are not preserved. Use the
   markdown as the source of truth for review, or paste back into the author's own template.

## Calibration limits

- `MIN_EDIT_WARN = 0.50` / `MIN_EDIT_HARD = 0.85` are judgement calls. They are named
  constants at the top of `pllib/qa.py` and printed in the report; a reviewer who disagrees
  should change the number, not the evidence.
- The 0.8 threshold in `edit_granularity` means a legitimate large fragment edit (say 75% of
  a long sentence, correctly declared) is accepted while a whole-sentence "grammar fix" is
  not. It is a heuristic against a specific evasion, not a measure of quality.
- `length_band` (0.45×–2.30×) is intentionally wide: it catches empty or duplicated output,
  not stylistic compression.

## Known false-positive risks

| situation | what happens | mitigation |
|---|---|---|
| a legitimate strengthening the author actually wants | `claim_strength` fails | declare `modality_change` with a reason; the sentence is then listed for sign-off instead of blocked |
| a field where `most` is standard and `majority` is wrong | quantifier gate fires on a legitimate swap | extend `quantifier_lexicon.tsv`; declare `quantifier_change` |
| a paper that legitimately uses both UK and US spelling for different terms | terms gate fires | remove or edit the offending seed row; seeds are advisory unless the document mixes forms |
| a heading that is also a sentence | heading sentences are editable and audited like any other | none needed; they are simply short |
| an author who wants a full rewrite | `minimal_edit` fails | declare `rewrite` per sentence with a reason |

## Resource limits under the platform contract

At most 50 UTF-8 text files, 500 KB each, 2 MB total, no symlinks. The shipped skill is well
inside this. `selftest` and `tests/adversarial.py` write only to the current working
directory (never into the installed skill), so running them cannot grow the submitted tree.

## What "success" means here

`status: success` means **the deterministic checks passed and every editable sentence has a
declared revision**. It does not mean the prose is publishable, and it does not mean a human
agreeing with every edit. That is why `needs_human` exists and why the change log — not the
status field — is the artifact a reviewer should read.
