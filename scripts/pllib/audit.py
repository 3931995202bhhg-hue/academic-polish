"""Pre-edit audit and batch packing.

The audit is the half of the contract that the *editor* cannot invent after the fact:
before a single word is changed we record, per sentence, everything that must survive
(numbers, citations, float references, math, claim strength, quantifiers, causal framing,
the glossary forms in play). Batch packing then hands those invariants to the model as
constraints *and* keeps them for the checker, so the same facts are used to write and to
judge. That is what makes the change log auditable rather than self-reported.

Batching exists for the platform budget (64 model requests, 900 s, 16k tokens per reply):
a whole manuscript does not fit in one exchange, and a section-by-section pass with no
shared state is exactly how term drift happens. Each batch carries the glossary subset and
the tail/head context, so consecutive batches see the same rules.
"""
from __future__ import annotations

import re

from .lexicon import (CJK_RE, booster_profile, detect_lang, lint, modality_profile,
                      negation_profile, quantifier_profile, relation_profile)
from .util import NUM_RE, citations

PLACEHOLDER_RE = re.compile(r"@@[A-Z]+[0-9]+@@")
LATEX_RE = re.compile(r"(?:\\[A-Za-z]+(?:\{[^{}]*\})?|\$[^$]*\$|\\\(.*?\\\)|\\\[.*?\\\])")
REF_RE = re.compile(r"\b(?:Fig(?:ure)?s?|Tab(?:le)?s?|Eq(?:uation)?s?|Sec(?:tion)?s?|Refs?)\.?\s*\(?\d+(?:\.\d+)*[a-z]?\)?")

STYLE_PROFILES = {
    "journal": {
        "label": "journal research article",
        "register": "impersonal, measured, past tense for what was done, present tense for what is true",
        "prefer": ["active voice where it names the actor", "plain verbs over nominalisations",
                   "one claim per sentence", "hedges matched to the design (observational vs interventional)"],
        "avoid": ["we believe / we feel", "novel / groundbreaking / perfect", "rhetorical questions",
                  "unsupported universals (all, always, never)", "promotional adjectives"],
        "person": "first person plural is acceptable when it names the work",
    },
    "thesis": {
        "label": "graduate thesis",
        "register": "formal, complete, self-contained; terms defined before use",
        "prefer": ["explicit chapter road-maps", "definitions at first use", "consistent terminology across chapters"],
        "avoid": ["journal-style compression that drops definitions", "unexplained abbreviations"],
        "person": "impersonal or first person singular, consistent throughout",
    },
    "grant": {
        "label": "grant proposal / 基金申请书",
        "register": "persuasive but evidence-bound; feasibility claims must be traceable",
        "prefer": ["concrete deliverables", "explicit feasibility evidence", "bounded claims with stated risk"],
        "avoid": ["guaranteed outcomes", "promissory language without evidence", "直译腔 in the English version"],
        "person": "first person plural for the team's plan",
    },
    "rebuttal": {
        "label": "response to reviewers",
        "register": "courteous, direct, point-by-point; no defensiveness",
        "prefer": ["quote the reviewer, then answer", "state what changed and where", "concede what is fair"],
        "avoid": ["sarcasm", "restating the original text without addressing the point", "overclaiming new results"],
        "person": "first person plural",
    },
    "abstract": {
        "label": "abstract / 摘要",
        "register": "compressed, no citations unless the venue requires them, every sentence load-bearing",
        "prefer": ["background -> gap -> method -> result -> implication", "quantified results", "hedges proportional to evidence"],
        "avoid": ["introducing abbreviations", "vague openers (In recent years...)", "conclusions stronger than the results"],
        "person": "impersonal or first person plural",
    },
    "bilingual": {
        "label": "bilingual / 中英对照",
        "register": "each language idiomatic in its own right; the pair agrees on facts, not on syntax",
        "prefer": ["term-for-term parity against the glossary", "restructured information focus in English"],
        "avoid": ["word-order calques", "redundant nominalisation (对...进行研究)", "dropping hedges in translation"],
        "person": "follow the target venue for each language",
    },
    "generic": {
        "label": "academic prose",
        "register": "formal academic register",
        "prefer": ["minimal edits", "consistent terms", "claim strength preserved"],
        "avoid": ["register shifts", "unsupported universals", "silent meaning change"],
        "person": "consistent",
    },
}

GENRE_KEYS = {
    "journal": ["journal", "paper", "article", "manuscript", "期刊", "论文", "投稿"],
    "thesis": ["thesis", "dissertation", "学位论文", "毕业论文"],
    "grant": ["grant", "proposal", "funding", "基金", "申请书", "标书"],
    "rebuttal": ["rebuttal", "response to reviewer", "reviewer", "审稿", "回复"],
    "abstract": ["abstract", "摘要"],
    "bilingual": ["bilingual", "translation", "translate", "双语", "翻译", "中英"],
}


LANG_EN_HINTS = ("译成英文", "译成英语", "翻成英文", "译为英文", "英文版", "英文稿",
                 "translate into english", "translated into english", "into english",
                 "english version", "polish into english")
LANG_ZH_HINTS = ("译成中文", "翻成中文", "译为中文", "中文版", "中文稿",
                 "translate into chinese", "translated into chinese", "into chinese",
                 "chinese version")


def detect_target_lang(raw_case: dict, task_text: str) -> str:
    """Return 'en' / 'zh' only when the case explicitly asks for a language change.

    Otherwise returns None, which means "polish in place" — and in that mode switching
    language is a hard gate failure. The distinction matters: a Chinglish grant proposal
    that must become English is a legitimate task, while an English abstract that comes back
    in Chinese is a defect.
    """
    for key in ("target_language", "targetLanguage", "target_lang", "output_language"):
        v = (raw_case or {}).get(key)
        if isinstance(v, str) and v.strip():
            low = v.strip().lower()
            if low.startswith("en"):
                return "en"
            if low.startswith("zh") or "chinese" in low or "中文" in low:
                return "zh"
    t = (task_text or "").lower()
    if any(h in t for h in LANG_EN_HINTS):
        return "en"
    if any(h in t for h in LANG_ZH_HINTS):
        return "zh"
    return None


def detect_genre(task_text: str, doc_text: str = "", fallback: str = "generic") -> dict:
    """Pick a style profile from the task statement, then the document, then the default.

    Returning the evidence (`matched`) matters: the report has to say *why* a style was
    assumed, because a wrong genre assumption is a legitimate reason to reject an edit.
    """
    blob = (task_text or "")[:6000].lower()
    for genre, keys in GENRE_KEYS.items():
        for k in keys:
            if k in blob:
                return {"genre": genre, "profile": STYLE_PROFILES[genre],
                        "matched": k, "evidence": "task.md"}
    if fallback and fallback in STYLE_PROFILES:
        return {"genre": fallback, "profile": STYLE_PROFILES[fallback],
                "matched": "default", "evidence": "default"}
    return {"genre": "generic", "profile": STYLE_PROFILES["generic"],
            "matched": "default", "evidence": "default"}


def _numbers(text: str) -> list:
    return NUM_RE.findall(text)


def _floats(text: str) -> list:
    return REF_RE.findall(text)


def sentence_audit(s: dict, glossary: list) -> dict:
    text = s["src"]
    lang = detect_lang(text)
    mod = modality_profile(text, lang)
    neg = negation_profile(text)
    quant = quantifier_profile(text, lang)
    rel = relation_profile(text, lang)
    boost = booster_profile(text, lang)
    terms = [r["canonical"] for r in glossary
             if r.get("locked") and r["canonical"].lower() in text.lower()]
    issues = lint(text, lang)
    return {
        "sid": s["sid"],
        "pid": s.get("pid"),
        "section": s.get("section") or "",
        "kind": s.get("kind"),
        "editable": s.get("editable", True),
        "lang": lang,
        "char_len": len(text),
        "must_keep": {
            "numbers": _numbers(text),
            "citations": citations(text),
            "floats": _floats(text),
            "math": PLACEHOLDER_RE.findall(text) + LATEX_RE.findall(text),
            "modality": {"tier_eff": mod["tier_eff"], "tier_max": mod["tier_max"],
                         "cues": [c["cue"] for c in mod["cues"]]},
            "negation": {"count": neg["count"], "cues": neg["cues"]},
            "quantifiers": quant["classes"],
            "relations": rel["relations"],
            "boosters": boost["cues"],
            "terms": terms,
        },
        "issues": issues,
        "hard_issue_count": sum(1 for i in issues if i["severity"] == "error"),
    }


def build_audit(sentences: list, glossary: list, genre: dict) -> dict:
    items = [sentence_audit(s, glossary) for s in sentences]
    editable = [i for i in items if i["editable"]]
    return {
        "style": {"genre": genre["genre"], "label": genre["profile"]["label"],
                  "matched": genre.get("matched"), "evidence": genre.get("evidence")},
        "items": items,
        "stats": {
            "sentences": len(items),
            "editable": len(editable),
            "with_hard_issues": sum(1 for i in editable if i["hard_issue_count"]),
            "hard_issue_total": sum(i["hard_issue_count"] for i in editable),
            "hedged": sum(1 for i in editable if i["must_keep"]["modality"]["tier_eff"] in (1, 2)),
            "with_numbers": sum(1 for i in editable if i["must_keep"]["numbers"]),
            "with_citations": sum(1 for i in editable if i["must_keep"]["citations"]),
        },
    }


CONSTRAINTS = """\
EDIT RULES (violating any of these fails the check and forces a re-run of the batch)

1. Minimal edit. Change only what is wrong or required by the style profile. Keep the
   author's sentence architecture when it is already grammatical; do not "improve" prose
   that has no defect. Typical acceptable edit distance is under 35% of the sentence.
2. Preserve every number, unit, percentage, symbol and range exactly. Do not convert units
   or round values. 3.5 mM stays 3.5 mM.
3. Preserve every citation and float reference exactly: [12], (Smith et al., 2020),
   Fig. 3, Table 2, Eq. (4), Section 3.1. Do not add or remove one.
4. Preserve claim strength. If the source hedges (may, might, suggest, appear, likely,
   possibly), the revision must hedge at the same tier. Never promote "is associated with"
   to "causes", "may" to "demonstrates", or "some" to "all".
5. If a strength change is genuinely required, you must (a) emit an edit with type
   modality_change / relation_change / quantifier_change, (b) give a reason grounded in
   the text, and (c) set needs_human true. The change is then listed for human sign-off
   instead of being applied silently.
6. Preserve negation and its scope. "Not all A are B" is not "No A is B".
7. Use the glossary form exactly as given. Do not introduce a synonym, a re-cased variant,
   or a hyphenated variant of a locked term.
8. Do not add facts, results, citations, or numbers that are not in the source.
9. Keep math, LaTeX macros, placeholders (@@EQ1@@), and code spans byte-identical.
10. Output the complete revised sentence. No ellipses, no "[unchanged]", no commentary
    inside the text field.
"""


def make_batches(items: list, size: int = 6, char_budget: int = 9000,
                 glossary: list = None) -> list:
    """Pack editable sentences into batches that fit one model exchange."""
    editable = [i for i in items if i["editable"]]
    by_sid = {i["sid"]: i for i in editable}
    batches, cur, cur_chars = [], [], 0
    for i in editable:
        n = i["char_len"]
        if cur and (len(cur) >= size or cur_chars + n > char_budget):
            batches.append(cur)
            cur, cur_chars = [], 0
        cur.append(i["sid"])
        cur_chars += n + 40
    if cur:
        batches.append(cur)

    out = []
    for k, sids in enumerate(batches, 1):
        terms = sorted({t for sid in sids for t in by_sid[sid]["must_keep"]["terms"]})
        out.append({
            "batch": k,
            "sids": sids,
            "glossary_subset": [r for r in (glossary or [])
                                if r["canonical"] in terms][:40],
            "constraints": CONSTRAINTS,
        })
    return out
