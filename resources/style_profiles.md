# Style profiles

The pipeline picks one profile per case, from `task.md` first, then `case.json`, then
`generic`. The choice and its evidence are recorded in `result.json → style`
(`matched`, `evidence`), because a wrong genre assumption is a legitimate reason for a
reviewer to reject an edit.

Override explicitly with `prepare --genre {journal|thesis|grant|rebuttal|abstract|bilingual|generic}`.

---

## journal — research article

- **Register**: impersonal and measured. Past tense for what was done, present tense for
  what is true.
- **Person**: first person plural is acceptable when it names the work ("we evaluate"),
  not when it editorialises ("we believe").
- **Prefer**: active voice where it names the actor; plain verbs over nominalisations;
  one claim per sentence; hedges matched to the design.
- **Avoid**: promotional adjectives (novel, groundbreaking, perfect), rhetorical
  questions, unsupported universals (all, always, never).
- **Trap**: compressing a hedged result into a bare assertion to "sound stronger".
  Strength is a property of the evidence, not of the prose.

## thesis — graduate thesis

- **Register**: formal and self-contained. Every term is defined before it is used, and
  definitions survive across chapters.
- **Person**: impersonal, or first person singular used consistently.
- **Prefer**: explicit road-maps ("This chapter ..."), repeated definitions where a new
  chapter starts, one terminology across all chapters.
- **Avoid**: journal-style compression that drops the definition, unexplained
  abbreviations inherited from an earlier chapter without a reminder.
- **Trap**: chapter-by-chapter polishing that renames a concept in chapter 4 only.

## grant — 基金申请书 / proposal

- **Register**: persuasive but evidence-bound. A feasibility claim must be traceable to
  preliminary data or cited work.
- **Person**: first person plural for the team's plan.
- **Prefer**: concrete deliverables, stated risk with a mitigation, bounded claims.
- **Avoid**: guaranteed outcomes, promissory language without evidence, and — for
  Chinese-to-English drafts — word-order calques and stacked nominalisations
  (对……进行研究 → study …).
- **Trap**: turning "we will attempt" into "we will achieve". Funding language tolerates
  ambition, not false certainty.

## rebuttal — response to reviewers

- **Register**: courteous, direct, point-by-point. No defensiveness, no sarcasm.
- **Person**: first person plural.
- **Prefer**: quote the reviewer's point, then answer it; say what changed and where
  ("we added a paragraph in Section 3.2, lines 210-218"); concede what is fair.
- **Avoid**: restating the original text without addressing the point; claiming new
  results that are not in the revision.
- **Trap**: softening a concession until it no longer concedes anything.

## abstract — 摘要

- **Register**: compressed. Every sentence load-bearing.
- **Structure**: background → gap → method → result → implication.
- **Prefer**: quantified results, hedges proportional to evidence, no citations unless the
  venue requires them.
- **Avoid**: vague openers (In recent years, ...), new abbreviations, conclusions stronger
  than the results.
- **Trap**: the abstract is where "may" most often becomes "does" during polishing, because
  the sentence reads better that way. That is exactly what `claim_strength` blocks.

## bilingual — 中英对照

- **Register**: each language idiomatic in its own right; the pair agrees on facts, not on
  syntax.
- **Prefer**: term-for-term parity against the glossary; restructured information focus in
  English (subject and main clause carry the point).
- **Avoid**: word-order calques, redundant nominalisation (进行……分析), dropping hedges in
  translation, translating a term two different ways in one document.
- **Trap**: a translation that is grammatical in English but weaker or stronger than the
  Chinese source. The `claim_strength` gate applies across the pair.

## generic — academic prose

Used when nothing identifies the genre. Conservative defaults: minimal edits, consistent
terms, claim strength preserved, no register gymnastics. When in doubt the pipeline
prefers to under-edit and flag, not to over-edit and hope.
