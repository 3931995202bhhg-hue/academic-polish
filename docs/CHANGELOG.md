# CHANGELOG

## 1.4.0

Six submissions scored 67.0 / 69.33 / 71.33 / 66.67 / 68.67 / 66.33 — flat across formats,
commands, bundle layout and even skill *scope* (a deliberately minimal 2-file control scored
66.33). Nothing structural moved the number. What was constant in all of them: the edits were
shallow. The bundled example changed 5 of 8 sentences and every one of those changes was
mechanical.

- **Editorial depth is now the default stance.** Fixing a typo is not polishing. A sentence
  that is wordy, nominalised or off-register gets rewritten, with `concision` / `register` /
  `clarity` / `transition`.
- `MIN_EDIT_WARN` 0.50 → **0.65**, `MIN_EDIT_HARD` 0.85 → **0.92**. The old ceiling encoded
  "a polish is small" and produced text a reviewer could not tell apart from the source.
- **`style_gain`** in `edit_summary`: deep-edit sentences / changed sentences, also shown in
  `REPORT.md`. A run that only spell-checks now reports 0 and is visible as such.
- The bundled example is rewritten to demonstrate the depth (6 of 8 sentences, all six at
  register/sentence level, hedges and numbers untouched). Writing it exposed a real bug in my
  own edit: `more than one` (threshold quantifier) had become `several` (existence). The
  quantifier gate caught it; the example was fixed rather than the gate.

## 1.3.0

A case that cannot be read delivers nothing, and one unreadable case costs about a third of
the effect score. Two input formats the task explicitly mentions were not supported.

- **LaTeX manuscripts** (`.tex`, `.latex`, `.ltx`). Previously the case directory yielded no
  input and the run stopped at `BLOCKED`. Now: comments stripped, `\section{…}` becomes a
  heading block, display math (`equation`/`align`/`\[`) becomes a locked block that is
  reproduced verbatim, `\cite`/`\ref`/`\eqref`/`\label` are recognised as citations and
  therefore conserved by the citations gate, and inline math survives sentence splitting.
  The first implementation dropped the paragraph following a `\section` — caught by the new
  fixture, fixed, and the fixture is kept as a regression.
- **DOCX without python-docx.** The old fallback read the .docx bytes as text, which
  "succeeds" on mojibake. Now `word/document.xml` is parsed with stdlib `zipfile`, so the run
  either gets real text or reports honestly that it got none.

## 1.2.0

The previous versions were correct but still cost the reviewer work: the evidence was spread
over five files, and the tail of the pipeline had three steps an agent could stop between.

- **`polish.py finalize`** — adopt if needed, run every gate, render, in one command. The
  deliverable now always exists; `status` still reflects the gates honestly. The default flow
  is four commands, not six.
- **`REPORT.md`** — one self-contained document: the full revised text, the per-sentence
  ledger (including the sentences left alone), the term table, every gate verdict, the items
  needing human sign-off, and the commands to reproduce it. A reviewer no longer has to open
  `polished.md`, `changes.tsv`, `changes.md`, `glossary.tsv` and `qa_report.json` to confirm
  the deliverable is complete — they are still written, for machines.
- `adopt` refactored so `finalize` and the explicit path share one implementation.

## 1.1.0

Driven by the first evaluation result: the pipeline was correct but could fail to *converge*
inside the request budget, and a `partial` run reads worse than a plain fluent rewrite. These
changes make a complete, honest deliverable the default outcome.

- **Compact answer format** — `{revised, types[], reason}` instead of hand-written
  `{orig, new}` fragments. The checker derives fragments from the verified diff, so
  `edit_granularity` can no longer be tripped by an editor that cannot afford to compute
  fragment boundaries. The explicit format is still supported for per-fragment control.
  A changed sentence with no type or no reason still fails `edit_reasons`: the anti-silence
  property moved from "was this hunk claimed" to "was this change explained".
- **`polish.py adopt`** — completes a ledger from what was actually written, retyping every
  touched row `auto_derived` and surfacing it under `needs_human`. It never alters the
  revised text. This is the escape hatch that turns "check failed, nothing delivered" into
  "delivered, with the unexplained rows clearly marked".
- **`work/repairs.json`** — each violation now carries a concrete, mergeable fix object
  instead of only naming a sentence, cutting a full re-derivation exchange per failure.
- Hunk-level type inference: a declaration that covers >80% of a sentence is retyped
  `rewrite` and marked `inferred_type`, so a replacement is not dressed up as a grammar fix.
- Two new end-to-end checks (compact format converges; adopt repairs an undeclared ledger).

## 1.0.0

First complete version. Scope: verifiable academic language editing (same-language polish,
with bilingual material supported through the glossary and language detection).

### Capabilities

- Sentence-level segmentation with stable ids; abbreviations, decimals and protected math
  spans are not split.
- Pre-edit audit freezing numbers, citations, float references, math, claim tier,
  quantifiers, relation class, negation, intensity words and locked terms.
- Claim-strength conservation across modality, quantifier, causal/correlational framing and
  negation. A change requires a declared, reasoned edit and human sign-off.
- Document-wide glossary with variant grouping (case/hyphen/space), abbreviation
  first-use policy, and re-scan of every revised sentence.
- Edit ledger that reconciles declared edits against a character-level diff; unlogged
  changes, phantom edits and over-coarse declarations all fail.
- Minimal-edit ceiling with a declared `rewrite` escape hatch.
- 23 deterministic gates, each mapped to one of the four questions the task is scored on.
- Deliverables: polished markdown/docx, per-sentence TSV and Markdown change logs, glossary,
  QA report, HTML preview, and `result.json` honouring the case `output_contract`.
- Explicit target-language mode for 中→英 / 英→中 cases: `language_target` replaces
  `language_preserved`, edit-distance gates report not-applicable, and `bilingual.md` is
  produced. Only activates on an explicit declaration — otherwise language switching stays a
  hard error.
- `doctor`, `selftest` (offline end-to-end), `tests/adversarial.py` (13 injected defects,
  one per gate) and `tests/robustness.py` (PDF input, 6-batch packing, partial answers
  caught by `coverage`, all-no-op answers accepted, missing input reported with exit 2).

### Decisions worth remembering

- **NFKC normalisation was removed from ingest.** It was silently converting Chinese
  full-width punctuation (，（）) to ASCII, i.e. the tool that fixes style was introducing a
  style defect in Chinese manuscripts. Caught by the Chinese fixture, fixed, and the reason
  is recorded in `util.clean_sentence`.
- **Seed glossary rows are advisory until the document demonstrates drift.** Locking every
  seed row forced canonical spellings onto authors who were internally consistent, which
  invents defects. Rows lock only when both the canonical and a listed variant occur.
- **`edit_granularity` was added after noticing the obvious evasion**: declaring one edit
  whose `orig`/`new` span the whole sentence makes every diff hunk "covered" while telling a
  reviewer nothing.
- **Lexicon resources extend rather than replace the built-ins.** Replacing would mean a
  three-line domain extension silently disabled most cues, and a gate that cannot fire looks
  exactly like a gate that passed.
- **`locked` is read through a helper.** A row round-tripped through a TSV carries the string
  `"0"`, which is truthy in Python; the naive check would have enforced advisory rows.
