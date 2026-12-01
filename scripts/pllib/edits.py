"""The edit ledger: reconcile what the editor *claims* it changed with what actually changed.

This is the module that makes "每一处修改都要有理由" checkable instead of taken on trust.
A model can report six edits and have made nine; the three unreported ones are exactly
where silent meaning changes hide. So instead of trusting the declared list, we diff the
source sentence against the revision character by character and demand that every
non-trivial hunk be claimed by a declared edit.

Outputs three things per sentence:
  * `unlogged` — a real textual change no declared edit accounts for  -> gate failure
  * `phantom`  — a declared edit whose old/new text is not in the pair -> gate failure
  * `ratio`    — normalised character edit distance, used by the minimal-edit gate

Deliberate conservatism: whitespace and Unicode form are normalised before diffing, so a
pure spacing change is not reported as an unlogged semantic change. Everything else —
including punctuation — must be declared, because punctuation carries meaning in academic
prose (ranges, lists, citation brackets).
"""
from __future__ import annotations

import difflib
import re

from .sentences import split_sentences

# The closed taxonomy. A change log whose types are free text cannot be audited; a
# reviewer has to be able to sort and count by type.
TAXONOMY = {
    "grammar":        {"label": "grammar", "zh": "语法", "requires_reason": False},
    "syntax":         {"label": "syntax/word order", "zh": "句法/语序", "requires_reason": False},
    "agreement":      {"label": "agreement", "zh": "主谓一致", "requires_reason": False},
    "tense":          {"label": "tense", "zh": "时态", "requires_reason": False},
    "voice":          {"label": "voice", "zh": "语态", "requires_reason": False},
    "article":        {"label": "article/determiner", "zh": "冠词", "requires_reason": False},
    "preposition":    {"label": "preposition", "zh": "介词", "requires_reason": False},
    "spelling":       {"label": "spelling", "zh": "拼写", "requires_reason": False},
    "punctuation":    {"label": "punctuation", "zh": "标点", "requires_reason": False},
    "typography":     {"label": "typography (spacing, dash, quotes)", "zh": "排版", "requires_reason": False},
    "capitalisation": {"label": "capitalisation", "zh": "大小写", "requires_reason": False},
    "term_unify":     {"label": "terminology unified", "zh": "术语统一", "requires_reason": True},
    "abbrev":         {"label": "abbreviation policy", "zh": "缩写规范", "requires_reason": True},
    "register":       {"label": "register/formality", "zh": "语域", "requires_reason": True},
    "concision":      {"label": "concision", "zh": "精简", "requires_reason": True},
    "clarity":        {"label": "clarity/ambiguity", "zh": "清晰度", "requires_reason": True},
    "transition":     {"label": "logical connective", "zh": "逻辑连接", "requires_reason": True},
    "sentence_split": {"label": "sentence split", "zh": "长句切分", "requires_reason": True},
    "sentence_merge": {"label": "sentence merge", "zh": "短句合并", "requires_reason": True},
    "citation":       {"label": "citation style", "zh": "引用格式", "requires_reason": True},
    "number_format":  {"label": "number formatting", "zh": "数字格式", "requires_reason": True},
    "unit_format":    {"label": "unit formatting", "zh": "单位格式", "requires_reason": True},
    "style":          {"label": "journal style", "zh": "期刊风格", "requires_reason": True},
    "rewrite":        {"label": "substantial rewrite", "zh": "整体改写",
                       "requires_reason": True, "allow_over_edit": True},
    # These change what the paper claims. They are not forbidden, but they are never
    # applied silently: the gate requires a reason and flags the sentence for a human.
    "modality_change":   {"label": "claim strength changed", "zh": "限定强度改变",
                          "requires_reason": True, "requires_human": True},
    "relation_change":   {"label": "causal/correlational framing changed", "zh": "因果/相关关系改变",
                          "requires_reason": True, "requires_human": True},
    "quantifier_change": {"label": "quantifier changed", "zh": "量词改变",
                          "requires_reason": True, "requires_human": True},
    "meaning_change":    {"label": "meaning changed", "zh": "语义改变",
                          "requires_reason": True, "requires_human": True, "forbidden": True},
    # Emitted only by `derive_edits` when the editor used the compact answer format or when
    # `polish.py adopt` had to complete a ledger. It is honest by construction — the fragment
    # is the real diff — but it says "the editor did not break this change down", so it is
    # flagged for review instead of being presented as a considered declaration.
    "auto_derived":     {"label": "auto-derived declaration", "zh": "自动推导的变更声明",
                         "requires_reason": True, "requires_human": True},
}

ALIASES = {
    "grammer": "grammar", "grammatical": "grammar", "word_order": "syntax",
    "word order": "syntax", "subject_verb_agreement": "agreement",
    "determiner": "article", "prep": "preposition", "typo": "spelling",
    "punct": "punctuation", "format": "typography", "formatting": "typography",
    "case": "capitalisation", "capitalization": "capitalisation",
    "terminology": "term_unify", "term": "term_unify", "consistency": "term_unify",
    "abbreviation": "abbrev", "tone": "register", "formality": "register",
    "concise": "concision", "redundancy": "concision", "ambiguous": "clarity",
    "connective": "transition", "split": "sentence_split", "merge": "sentence_merge",
    "citation_style": "citation", "reference": "citation",
    "hedge": "modality_change", "hedging": "modality_change", "modality": "modality_change",
    "claim_strength": "modality_change", "causality": "relation_change",
    "causal": "relation_change", "correlation": "relation_change",
    "quantifier": "quantifier_change", "semantic": "meaning_change",
    "meaning": "meaning_change", "paraphrase": "rewrite", "rephrase": "rewrite",
}


def canonical_type(raw: str) -> str:
    t = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if t in TAXONOMY:
        return t
    return ALIASES.get(t, ALIASES.get(t.replace("_", " "), "unclassified"))


# A single hunk covering more than this share of the sentence is a replacement, not an edit.
REWRITE_HUNK_SHARE = 0.80


def derive_edits(src: str, revised: str, types=None, reason: str = "",
                 force_type: str = None) -> list:
    """Build the declaration list from the actual diff (the compact answer format).

    The editor states intent — which kinds of change it made and why — and the fragments are
    derived here from the real character diff. Two consequences, both intended:

      * every change is claimed, because the claim *is* the diff; the anti-silence gate moves
        to `edit_reasons`: a changed sentence with no type and no reason still fails;
      * fragments are minimal by construction, so `edit_granularity` cannot be tripped by an
        editor that cannot afford to compute fragment boundaries by hand.

    A hunk that replaces most of the sentence is retyped `rewrite` and marked inferred, so the
    ledger tells the truth about scale instead of dressing a replacement up as a grammar fix.
    """
    hunks = diff_hunks(src, revised)
    if not hunks:
        return []
    tlist = [canonical_type(t) for t in (types or []) if t]
    tlist = [t for t in tlist if t != "unclassified"]
    if not tlist:
        tlist = [force_type] if force_type else ["style"]
    n = max(1, len(src))
    out = []
    for i, h in enumerate(hunks):
        t = tlist[min(i, len(tlist) - 1)]
        inferred = False
        if len(h["old"]) > REWRITE_HUNK_SHARE * n and t not in (
                "rewrite", "sentence_split", "sentence_merge"):
            t = "rewrite"
            inferred = True
        entry = {
            "type": t,
            "orig": h["old"],
            "new": h["new"],
            # No default reason: an empty one must reach `edit_reasons` and fail there, or the
            # compact format would quietly turn "no explanation" into an acceptable row.
            "reason": reason,
            "derived": True,
        }
        if inferred:
            entry["inferred_type"] = True
        out.append(entry)
    return out


def taxonomy_entry(raw: str) -> dict:
    t = canonical_type(raw)
    base = TAXONOMY.get(t, {"label": "unclassified", "zh": "未分类",
                            "requires_reason": True})
    return {"type": t, **base}


def _norm(text: str) -> str:
    """Normalise only what cannot carry meaning: quotes, dashes and whitespace runs.

    NFKC is not applied: it would fold ，（） into ASCII and, more importantly here, it
    would make a full-width-to-half-width "fix" invisible to the ledger. If an editor
    changes typography, that is a change and it must be declared.
    """
    t = (text or "").replace("\u2019", "'").replace("\u2018", "'")
    t = (t.replace("\u201c", '"').replace("\u201d", '"')
          .replace("\u2013", "-").replace("\u2014", "-"))
    return re.sub(r"\s+", " ", t).strip()


def diff_hunks(src: str, revised: str) -> list:
    """Character-level change hunks on normalised text."""
    a, b = _norm(src), _norm(revised)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    hunks = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        old, new = a[i1:i2], b[j1:j2]
        if not old.strip() and not new.strip():
            continue
        hunks.append({"op": tag, "old": old, "new": new,
                      "a": [i1, i2], "b": [j1, j2]})
    return hunks


def edit_ratio(src: str, revised: str) -> float:
    """0 = untouched, 1 = no characters in common."""
    a, b = _norm(src), _norm(revised)
    if not a and not b:
        return 0.0
    return round(1.0 - difflib.SequenceMatcher(None, a, b, autojunk=False).ratio(), 4)


def sentence_delta(src: str, revised: str) -> int:
    return len(split_sentences(_norm(revised))) - len(split_sentences(_norm(src)))


def _covered(hunk: dict, declared: list) -> bool:
    """A hunk is claimed when some declared edit overlaps it on both sides."""
    old, new = hunk["old"].strip(), hunk["new"].strip()
    for d in declared:
        d_old = _norm(d.get("orig") or d.get("original") or "")
        d_new = _norm(d.get("new") or d.get("revised") or "")
        old_ok = (not old) or (not d_old) or old in d_old or d_old in old
        new_ok = (not new) or (not d_new) or new in d_new or d_new in new
        if old_ok and new_ok:
            return True
    return False


def reconcile(src: str, revised: str, declared: list) -> dict:
    """The auditable core: declared edits vs actual diff."""
    declared = [d for d in (declared or []) if isinstance(d, dict)]
    hunks = diff_hunks(src, revised)
    n_src, n_rev = _norm(src), _norm(revised)
    unlogged, covered = [], 0
    for h in hunks:
        if _covered(h, declared):
            covered += 1
        else:
            unlogged.append({"old": h["old"], "new": h["new"], "op": h["op"]})
    phantom = []
    for d in declared:
        d_old = _norm(d.get("orig") or d.get("original") or "")
        d_new = _norm(d.get("new") or d.get("revised") or "")
        if d_old and d_old not in n_src:
            phantom.append({"type": "orig_not_in_source", "orig": d_old[:120],
                            "declared_type": canonical_type(d.get("type"))})
        if d_new and d_new not in n_rev:
            phantom.append({"type": "new_not_in_revision", "new": d_new[:120],
                            "declared_type": canonical_type(d.get("type"))})
    ratio = edit_ratio(src, revised)
    delta = sentence_delta(src, revised)
    types = [canonical_type(d.get("type")) for d in declared]
    return {
        "hunks": len(hunks),
        "covered_hunks": covered,
        "unlogged": unlogged[:20],
        "phantom": phantom[:20],
        "ratio": ratio,
        "sentence_delta": delta,
        "declared_count": len(declared),
        "declared_types": types,
        "changed": n_src != n_rev,
    }


def summarise(rows: list) -> dict:
    """Aggregate a list of per-sentence reconcile() results."""
    changed = [r for r in rows if r["changed"]]
    ratios = sorted((r["ratio"] for r in changed), reverse=True)
    return {
        "sentences": len(rows),
        "changed": len(changed),
        "unchanged": len(rows) - len(changed),
        "declared_edits": sum(r["declared_count"] for r in rows),
        "unlogged": sum(len(r["unlogged"]) for r in rows),
        "phantom": sum(len(r["phantom"]) for r in rows),
        "mean_ratio_changed": round(sum(ratios) / len(ratios), 4) if ratios else 0.0,
        "max_ratio": ratios[0] if ratios else 0.0,
        "type_histogram": _hist(rows),
    }


def _hist(rows: list) -> dict:
    out = {}
    for r in rows:
        for t in r["declared_types"]:
            out[t] = out.get(t, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))
