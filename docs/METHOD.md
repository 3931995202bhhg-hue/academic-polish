# METHOD

## The problem, stated precisely

Ask a strong model to "polish this abstract" and it will return fluent English. The
failures that matter are not fluency failures; they are **invisible** failures:

1. a hedge disappears — `may reduce` becomes `reduces`, and the abstract now claims more
   than the experiment supports;
2. a term drifts — `cell viability` in the Introduction, `cellular viability` in Methods,
   and a reviewer cannot tell whether both are meant;
3. an association is promoted to a mechanism — `associated with` becomes `causes`;
4. a number or citation is quietly reformatted or dropped;
5. the sentence is rewritten wholesale, so the author's own framing and information order
   are gone, and the change log says "improved flow".

None of these are detectable by the model that produced them. It has no memory of the
source once it has written the revision, and it cannot diff its own output honestly. Asking
it to "be careful" changes nothing, because the information it would need is not in the
context.

So this skill moves the checkable part out of the model and into code: the model does what
only a model can do (decide what a sentence should say, and why), and deterministic scripts
do what only a script can do reliably (freeze the facts, diff the result, enforce the
invariants).

## The five mechanisms

### 1. Freeze before writing (audit)

`prepare` records, per sentence, everything that must survive: numbers, citations, figure
and table references, math and placeholders, claim-strength tier, quantifier classes,
causal/correlational class, negation cues, intensity words, and the locked term forms.

The same frozen record is then used twice — as the constraint sent to the model in the
batch, and as the criterion when the result comes back. Writing and judging against the
same facts is what makes the verdict auditable rather than a second opinion.

### 2. Claim-strength conservation

Every claim verb and hedge is mapped to a tier (4 asserted → 1 possible). The effective
strength of a sentence is the weaker of its strongest claim verb and any hedge in it:

```
we demonstrate that X may cause Y      tier_eff = 1   (not 4)
these results suggest that X causes Y  tier_eff = 1
results show that X causes Y           tier_eff = 3
```

A change of `tier_eff` fails the run unless the editor *declares* a `modality_change` with
a reason — and even then the sentence goes to `needs_human`, because "this claim was
over-hedged" is the author's decision, not the tool's.

The same shape covers three adjacent failure modes: **quantifier** class changes
(`some → all`), **relation** changes (`associated with → causes`), and **negation** count
changes. They share one idea: the parts of a sentence that carry scientific commitment are
named, extracted, and compared — not left to a reviewer's attention.

### 3. Glossary as an enforced object, not a hint

The table is built **once for the whole document**, from domain seeds plus detected
variants (normalised on case, hyphenation and spacing). It is then re-scanned against every
revised sentence.

Two deliberate calibrations:

- **A seed term is locked only when the manuscript itself mixes forms.** Most listed
  variants are style choices, not errors — UK vs US spelling, hyphenation preferred by one
  journal. Forcing a canonical form on an author who is internally consistent would be the
  tool inventing a defect. With only one spelling present, the row stays advisory: visible,
  not enforced.
- **Sentence-initial capitalisation is not drift.** `Sparse attention has emerged …` at the
  start of a sentence and `sparse attention` in running text are the same form. Only
  title-case mid-sentence and hyphenation differences count.

Abbreviation policy is checked over the whole document: expansion once at first use, bare
thereafter, no re-definition, no conflicting expansions.

### 4. The ledger: declared changes vs actual changes

This is the mechanism that makes "每一处修改都要有理由" checkable. Instead of trusting the
editor's list, the checker diffs source and revision character by character and requires
every non-trivial hunk to be covered by a declared edit:

- a change with no declared edit → `declared_vs_actual` fails (this is where silent
  rewriting hides);
- a declared edit whose text is not in the pair → `phantom_edits` fails;
- one declared edit spanning most of the sentence → `edit_granularity` fails.

That last gate exists because of a loophole: if "one edit per sentence, orig = whole
sentence" were allowed, every hunk would be trivially covered and the change log would say
nothing. Granularity is the point of the artifact, so it is enforced.

Whitespace and quote style are normalised before diffing (a collapsed double space is not a
semantic change). Nothing else is: punctuation changes must be declared, because in
academic prose punctuation carries meaning.

### 5. Minimal edit

Normalised character edit distance per sentence. Above 0.50 the editor must declare
`rewrite` and justify it; above 0.85 the sentence is treated as a different sentence. This
protects the author's sentence architecture and is exactly where a base agent over-reaches:
it rewrites prose that has no defect because rewriting is easier than diagnosing.

## Why this is a capability, not a prompt

| Claim | What a base agent does | What the pipeline does |
|---|---|---|
| term consistency | keeps terms consistent within one response, drifts across responses | one table for the whole document, re-scanned after editing |
| claim strength | changes it silently while "improving flow" | tier extracted per sentence and compared; change requires declaration + sign-off |
| causality | promotes association to causation because it reads better | relation class extracted and compared |
| change log | writes plausible reasons that may not match the edit | diff recomputed from the actual strings; unclaimed changes fail |
| over-editing | rewrites healthy sentences | edit-distance ceiling with a declared escape hatch |
| reproducibility | different output each run, no verdict | gates are deterministic; same input → same verdict |

The distinguishing property is not that the scripts are clever — each is simple. It is that
the verdict is **recomputable by someone else from the artifacts alone**, without trusting
the agent and without re-reading the whole manuscript.

## Budget discipline

The platform grants 64 model requests, 900 s, 16 384 tokens per reply, per case. The
pipeline spends model calls only in step 3 (read batch, write batch ≈ 2 calls per batch) and
keeps batches at 6 sentences / ~9000 characters by default. A truncated batch shows up
immediately as `coverage` failures rather than as a silently half-edited document, so the
failure mode is loud. Guidance: ≤ 80 sentences is comfortable; beyond that, process the
sections that carry the claims and mark the rest `unresolved` — never claim full coverage
you did not perform.

## How to measure the gain (comparison protocol)

The task asks for a skill-vs-base-agent comparison under identical conditions. The honest
protocol, which this skill only enables rather than performs:

1. **Same input**: the same `case.json`, `task.md` and manuscript for both conditions.
2. **Same constraints**: both conditions get the same glossary and the same style profile
   text — otherwise the comparison measures the glossary, not the skill.
3. **Blind**: the reviewer sees two change logs and two polished texts with the condition
   label stripped, and does not know which is which.
4. **Same rubric**, scored per sentence: was the defect real; was it fixed; was anything
   damaged; is the reason sufficient for a third party to accept or reject the edit.
5. **Count what costs human time**: number of edits a human must reverse, number of
   sentence-level re-checks required, number of round trips.

The measurable claims are narrow and checkable: the number of unlogged changes (0 vs
however many), the number of claim-strength shifts detected (all of them vs none), and the
number of over-edited sentences. Those are the numbers to report; a general impression of
"reads better" is not evidence.

## Deliberate non-goals

- **Not a grammar engine.** The mechanical linter is a rule set covering objectively
  decidable defects (duplicated words, spacing, bracket balance, `et al`). Semantic
  collocation errors remain the model's judgement — they are simply no longer undocumented.
- **Not a plagiarism or correctness checker.** The skill guarantees the text says the same
  thing; it cannot know whether the original claim is true.
- **No OCR.** A scan without a text layer yields `partial` and a page list, not invented
  content.
- **No cross-language synonym folding.** `机器学习` and `machine learning` are not merged
  automatically; that requires an explicit glossary row, because guessing the pairing is how
  terminology tools corrupt manuscripts.
