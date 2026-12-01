# Edit taxonomy

Every declared edit carries a `type` from this list. The type is not decoration: the
checker uses it to decide whether a reason is required, whether a human must sign off, and
whether the edit is allowed at all. Free-text types are rejected as `unclassified`.

Machine-readable source of truth: `scripts/pllib/edits.py → TAXONOMY`.
Keep this file and that dict in sync.

## Safe types (no reason required)

| type | 中文 | use for |
|---|---|---|
| `grammar` | 语法 | agreement, verb form, pronoun case, dangling modifier |
| `syntax` | 句法/语序 | word order, misplaced clause, parallelism |
| `agreement` | 主谓一致 | subject–verb / pronoun–antecedent number |
| `tense` | 时态 | tense consistency, aspect |
| `voice` | 语态 | active/passive where it does not change emphasis on the actor |
| `article` | 冠词 | a/an/the, determiner choice |
| `preposition` | 介词 | collocation of prepositions |
| `spelling` | 拼写 | typos, misspellings |
| `punctuation` | 标点 | comma splice, semicolon, range dash, bracket spacing |
| `typography` | 排版 | spacing, dash style, quote style, non-breaking space |
| `capitalisation` | 大小写 | proper nouns, headings, sentence start |

## Types that require a reason

| type | 中文 | use for |
|---|---|---|
| `term_unify` | 术语统一 | replacing a variant with the locked canonical form |
| `abbrev` | 缩写规范 | expanding at first use, removing a re-definition |
| `register` | 语域 | formalising colloquial wording, removing promotional tone |
| `concision` | 精简 | deleting redundancy without deleting content |
| `clarity` | 清晰度 | resolving ambiguity, splitting a garden-path clause |
| `transition` | 逻辑连接 | fixing a connective that asserts the wrong relation |
| `sentence_split` | 长句切分 | one sentence → two (required when the count changes) |
| `sentence_merge` | 短句合并 | two sentences → one (required when the count changes) |
| `citation` | 引用格式 | citation style, `et al.` punctuation — never the citation itself |
| `number_format` | 数字格式 | thousands separator, decimal places — never the value |
| `unit_format` | 单位格式 | unit style (µM → μM) — never the value |
| `style` | 期刊风格 | venue-specific conventions |
| `rewrite` | 整体改写 | substantial rewrite; also the only type that permits a high edit ratio |

## Claim-affecting types (reason + human sign-off)

These change what the paper asserts. They are not forbidden — sometimes the author really
did overclaim — but they are never applied silently. The sentence is listed under
`needs_human` in `result.json` and `changes.md`.

| type | 中文 | effect |
|---|---|---|
| `modality_change` | 限定强度改变 | claim strength tier moves (e.g. `may` → `demonstrates`) |
| `relation_change` | 因果/相关关系改变 | association promoted to causation, or the reverse |
| `quantifier_change` | 量词改变 | `some` → `all`, `most` → `every`, `仅` → `所有` |
| `meaning_change` | 语义改变 | **forbidden** in a polish task; if the source must change meaning, stop and ask |

## Machine-emitted type

| type | 中文 | produced by |
|---|---|---|
| `auto_derived` | 自动推导的变更声明 | `polish.py adopt`, when a ledger had to be completed from the verified diff. Rows carrying it are surfaced under `needs_human`, because the editor did not break the change down itself. Never write it by hand. |

## How the checker uses the type

1. `edit_reasons` — a type with `requires_reason` and an empty reason fails the run.
2. `forbidden_meaning_change` — any `meaning_change` fails the run.
3. `collect_needs_human` — types with `requires_human` are surfaced for sign-off even when
   a reason is given.
4. `minimal_edit` — only `rewrite` exempts an edit from the edit-distance ceiling.
5. `edit_granularity` — `rewrite`, `sentence_split`, `sentence_merge` may declare a long
   span; every other type must declare fragments, not whole sentences.
