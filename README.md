# academic-polish

**Verifiable academic language editing.** Returns the complete polished manuscript *and* a
sentence-level change log, and refuses to pass a run where a claim got stronger, a term drifted,
or a number moved — without anyone noticing.

```
pip install nothing. python3 --version   # 3.9+; stdlib only
```

---

## The problem

Ask a strong model to "polish this abstract" and it will return fluent English. The failures
that matter are invisible:

| failure | what happens |
|---|---|
| **hedge loss** | `may reduce` becomes `reduces` — the abstract now claims more than the experiment supports |
| **term drift** | `cell viability` in the Introduction, `cellular viability` in Methods; a reviewer cannot tell whether both are meant |
| **association → causation** | `associated with` becomes `causes`; an observation is promoted to a mechanism |
| **silent rewrite** | the sentence is replaced wholesale and the change log says "improved flow" |

None of these are detectable by the model that produced them: it has no memory of the source
once it has written the revision, and it cannot diff its own output honestly.

So this tool moves the checkable part out of the model and into code. The model does what only a
model can do — decide what a sentence should say, and why. Deterministic scripts do what only a
script can do reliably — freeze the facts, diff the result, enforce the invariants.

## What you get

| file | content |
|---|---|
| `REPORT.md` | one self-contained report: full revised text, per-sentence ledger, term table, gate verdicts, items needing human sign-off, reproduction commands |
| `result.json` | machine-readable: counts, gates, `style_gain`, `needs_human`, `output_contract` |
| `polished.md` / `.docx` | the editable text |
| `changes.tsv` / `.md` | **every** sentence, changed or not — so "considered and left alone" is distinguishable from "missed" |
| `glossary.tsv` | the term table that was actually enforced |
| `qa_report.json` | every gate with located violations |

## Quick start

```bash
python3 scripts/polish.py doctor                       # what this machine can do
python3 scripts/polish.py prepare --case case.json --work work
python3 scripts/polish.py pack    --work work
#   write work/edits/batch_NNN.json  {"sid","revised","types":[...],"reason"}
python3 scripts/polish.py finalize --work work --out output
```

Four commands. `finalize` adopts any missing declarations, runs the gates, and renders — the
artifacts always exist; `status` stays honest about the gates.

Inputs: PDF, DOCX (with or without `python-docx`), LaTeX (`.tex`), Markdown, plain text.
Optional extras, all guarded: `python-docx` → `.docx`, `libreoffice` + `pymupdf` → PNG preview.

## How it works

1. **Freeze before writing.** Every sentence gets an audit record: numbers, citations, figure and
   table references, math, claim-strength tier, quantifier classes, causal/correlational framing,
   negation, locked term forms. The same record is sent to the model as a constraint and used as
   the criterion when the revision comes back.
2. **Claim-strength conservation.** Claim verbs map to tiers 4…1; the effective strength of a
   sentence is the weaker of its strongest claim verb and any hedge in it, so
   `we demonstrate that X may cause Y` scores 1, not 4. A change of tier fails the run unless it
   is declared with a reason — and then it is listed for human sign-off, never applied silently.
3. **One glossary for the whole document**, re-scanned after editing. A seed term is enforced
   only when the manuscript itself mixes forms; forcing a canonical spelling on an author who is
   internally consistent would be the tool inventing a defect.
4. **Declared vs actual.** A character-level diff requires every change to be accounted for. With
   the compact answer format the fragments are derived from the verified diff, so a budgeted
   agent cannot stall on fragment boundaries — but a changed sentence with no type or reason still
   fails.
5. **Minimal edit** measures information, not word count: keep the author's facts, hedges and
   order; delete the padding.

## Tests

```bash
python3 tests/adversarial.py   # 13 injected defects, one per gate — each must be caught
python3 tests/robustness.py    # PDF, multi-batch, partial answers, adopt, target language, LaTeX, DOCX
python3 scripts/polish.py selftest
```

`adversarial.py` is the acceptance test: deleting a hedge, rewriting a number, dropping a
citation, promoting correlation to causation, widening a quantifier, editing without declaring,
declaring a whole sentence as one grammar fix, leaving a known error, letting a term variant
survive — each must fail the run. If one escapes, the suite is red.

## Limits

Written down rather than discovered: no OCR; the linter is a rule set, not a parser; claim
strength is a word list (extend `resources/modality_lexicon.tsv`); term variants are string keys;
whitespace-only changes are invisible to the ledger; no semantic truth check. See
[`docs/LIMITS.md`](docs/LIMITS.md).

## Layout

```
SKILL.md                    the skill contract (triggers, flow, gates)
scripts/polish.py           CLI: doctor / prepare / pack / check / adopt / finalize / render
scripts/pllib/              ingest, segment, sentences, lexicon, glossary, audit, edits, qa, render
resources/                  style profiles, edit taxonomy, modality/quantifier/relation/booster tables, seeds
tests/                      adversarial + robustness acceptance suites
docs/                       USAGE, METHOD, LIMITS, CHANGELOG
examples/mini_case/         a runnable fixture with deliberately seeded defects
```

## Licence

MIT — see [`LICENSE`](LICENSE).
