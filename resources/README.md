# Resources

Every file here is either enforced at runtime or is the authoritative description of
something that is enforced. Nothing is decorative.

| file | enforced by | role | how to extend |
|---|---|---|---|
| `style_profiles.md` | `pllib/audit.py → STYLE_PROFILES` | the six genre profiles (journal / thesis / grant / rebuttal / abstract / bilingual / generic): register, person, what to prefer, what to avoid, and the characteristic trap | add a profile to the dict and mirror it here |
| `edit_taxonomy.md` | `pllib/edits.py → TAXONOMY` | the closed set of edit types, which require a reason, which require human sign-off, which are forbidden | add to `TAXONOMY`, then mirror here |
| `modality_lexicon.tsv` | `pllib/lexicon.py` | claim-strength cues by tier (4 asserted → 1 possible), English and Chinese | append `lang<TAB>tier<TAB>cue`; **extends**, never replaces |
| `quantifier_lexicon.tsv` | `pllib/lexicon.py` | quantifier classes (universal / majority / existence / exclusive / threshold) | append `lang<TAB>class<TAB>cue` |
| `relation_lexicon.tsv` | `pllib/lexicon.py` | causal vs correlational vs conditional cues | append `lang<TAB>relation<TAB>cue`; keep cues unambiguous |
| `booster_lexicon.tsv` | `pllib/lexicon.py` | intensity words that do not name a tier | append `lang<TAB>cue` |
| `glossary_seed_physics.tsv` | `pllib/glossary.py` | 45 physics concepts with same-language variants (30 en, 15 zh) | append `canonical<TAB>alts(;)<TAB>lang<TAB>domain<TAB>note` |
| `glossary_seed_csml.tsv` | same | 45 ML/CS concepts | same |
| `glossary_seed_biomed.tsv` | same | 45 biomedical concepts | same |
| `lexicon_extension.md` | — | why the tables extend instead of replace, and the cues that were deliberately removed | narrative |
| `input_format.md` | `pllib/contract.py`, `pllib/glossary.py` | case.json discovery, output_contract filling, glossary format, edit-JSON format | narrative |
| `result_schema.json` | — | JSON Schema for `result.json` | keep in sync with `render.build_result` |

## Two rules that are easy to get wrong

1. **Seeds are advisory until the document shows drift.** A glossary seed row locks only
   when the manuscript uses both the canonical form and a listed variant. Locking on
   presence alone forces a canonical spelling onto an author who is internally consistent,
   which invents a defect.
2. **Lexicon TSVs extend the built-ins.** A file that replaced them would let a three-line
   domain extension silently disable most cues — and a gate that cannot fire looks exactly
   like a gate that passed.

## Versions

Skill `1.0.0`. The resource formats above are stable within 1.x; the tables carry no
explicit version because they are append-only. If a table ever needs a structural change,
it becomes a new filename rather than an incompatible edit, so an existing user table keeps
working.
