# Lexicon extension tables

These files **extend** the built-in tables in `scripts/pllib/lexicon.py`; they never
replace them. A user who adds one term keeps every default cue. Comment lines start with
`#`; columns are tab-separated; the cue is always the last column.

Beware of the opposite design: if a resource file *replaced* the built-ins, shipping a
three-line domain extension would silently shrink the lexicon to three cues and every gate
built on it would go quiet without failing. Extending is the safe direction.

## `modality_lexicon.tsv` — `lang <TAB> tier <TAB> cue`

Tier scale: 4 asserted · 3 evidence reported · 2 suggested · 1 possible · 0 none.

The effective strength of a sentence is the weaker of its strongest claim verb and any
hedge it contains, so `demonstrate that X may cause Y` scores 1. Add domain vocabulary
here when a field uses claim verbs the defaults do not cover (e.g. `underpin`,
`corroborate`) — until you do, a strength change there will not be caught.

## `booster_lexicon.tsv` — `lang <TAB> cue`

Intensity words that raise or lower the force of a claim without naming a tier
(`significantly`, `显著`). Loss of a booster during editing is reported as an
`intensity_words` warning rather than a hard failure, because some boosters
(`clearly`, `明显`) are also used as filler.

## `quantifier_lexicon.tsv` — `lang <TAB> class <TAB> cue`

Classes: `universal`, `majority`, `existence`, `exclusive`, `threshold`. Changing class
(`some` → `all`) changes the claim, so it is a hard gate. Add field-specific quantifiers
here.

## `relation_lexicon.tsv` — `lang <TAB> relation <TAB> cue`

Relations: `causal`, `correlational`, `conditional`. Promoting `associated with` to
`causes` is the single most damaging silent edit in a paper — it turns an association into
a mechanism — so a change of relation class is a hard gate unless declared and signed off.

## Adding a table safely

1. Append rows; do not rewrite the file.
2. Keep the cue unambiguous: a cue that also occurs as ordinary prose will fire on ordinary
   prose. `与` was removed from the relation table for exactly this reason.
3. Re-run `python3 tests/adversarial.py` after editing: it asserts that every gate still
   catches its injected defect, which is also the cheapest check that a new cue did not
   break an existing one.
