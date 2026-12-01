"""Lexicons and mechanical-error detection.

Why this module exists
----------------------
A base language model asked to "polish this abstract" reliably produces fluent text.
What it does *not* reliably do is (a) leave the strength of the claim alone, (b) notice
that "may" became "demonstrates", (c) keep "associated with" from silently becoming
"caused by". Those are the failure modes this skill is built to stop, and they cannot be
stopped by prompting, because the model cannot see its own drift.

So every hedged/boosted/quantified/causal cue is mapped to a small closed vocabulary
here, and the edit ledger is compared against it mechanically. The tables live in
`resources/*.tsv` so a user can extend them for their own field without touching code;
the defaults below keep the skill functional if the resources directory is missing.

Tier scale (higher = stronger claim):
    4  proof/assert      demonstrate, prove, establish, confirm
    3  evidence report   show, find, observe, report, indicate
    2  suggestion        suggest, appear, seem, likely, consistent with
    1  possibility       may, might, could, possibly, cannot be excluded
    0  no cue
"""
from __future__ import annotations

import os
import re
from pathlib import Path

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN_RE = re.compile(r"[A-Za-z]")

RESOURCE_DIR = Path(os.environ.get(
    "POLISH_RESOURCES",
    str(Path(__file__).resolve().parents[2] / "resources"),
))

# ---------------------------------------------------------------------------
# Default tables. (lang, tier, cue) — multi-word cues are matched case-insensitively
# with word boundaries; inflections are listed explicitly because a stemmer would also
# fold "proves" (tier 4) into "prove" but would wrongly fold "showed" and "shows" too.
# ---------------------------------------------------------------------------
MODALITY_DEFAULT = [
    # --- tier 4: asserted / proven
    ("en", 4, "demonstrate"), ("en", 4, "demonstrates"), ("en", 4, "demonstrated"),
    ("en", 4, "prove"), ("en", 4, "proves"), ("en", 4, "proven"), ("en", 4, "proved"),
    ("en", 4, "establish"), ("en", 4, "establishes"), ("en", 4, "established"),
    ("en", 4, "confirm"), ("en", 4, "confirms"), ("en", 4, "confirmed"),
    ("en", 4, "conclusively"), ("en", 4, "definitively"), ("en", 4, "unambiguously"),
    ("en", 4, "definitive"), ("en", 4, "conclusive"),
    # --- tier 3: evidence reported
    ("en", 3, "show"), ("en", 3, "shows"), ("en", 3, "showed"), ("en", 3, "shown"),
    ("en", 3, "find"), ("en", 3, "finds"), ("en", 3, "found"),
    ("en", 3, "observe"), ("en", 3, "observes"), ("en", 3, "observed"),
    ("en", 3, "report"), ("en", 3, "reports"), ("en", 3, "reported"),
    ("en", 3, "reveal"), ("en", 3, "reveals"), ("en", 3, "revealed"),
    ("en", 3, "indicate"), ("en", 3, "indicates"), ("en", 3, "indicated"),
    ("en", 3, "determine"), ("en", 3, "determines"), ("en", 3, "determined"),
    ("en", 3, "identify"), ("en", 3, "identifies"), ("en", 3, "identified"),
    # --- tier 2: suggestion
    ("en", 2, "suggest"), ("en", 2, "suggests"), ("en", 2, "suggested"),
    ("en", 2, "imply"), ("en", 2, "implies"), ("en", 2, "implied"),
    ("en", 2, "appear"), ("en", 2, "appears"), ("en", 2, "appeared"),
    ("en", 2, "seem"), ("en", 2, "seems"), ("en", 2, "seemed"),
    ("en", 2, "likely"), ("en", 2, "unlikely"), ("en", 2, "probably"),
    ("en", 2, "consistent with"), ("en", 2, "support"), ("en", 2, "supports"),
    ("en", 2, "point to"), ("en", 2, "points to"), ("en", 2, "expect"),
    ("en", 2, "expected"), ("en", 2, "presumably"),
    # --- tier 1: possibility
    ("en", 1, "may"), ("en", 1, "might"), ("en", 1, "could"), ("en", 1, "can"),
    ("en", 1, "possibly"), ("en", 1, "potential"), ("en", 1, "potentially"),
    ("en", 1, "perhaps"), ("en", 1, "cannot be excluded"), ("en", 1, "cannot rule out"),
    ("en", 1, "unclear"), ("en", 1, "tentative"),
    # --- zh
    ("zh", 4, "证明"), ("zh", 4, "证实"), ("zh", 4, "确立"), ("zh", 4, "确认"),
    ("zh", 4, "无疑"), ("zh", 4, "充分说明"), ("zh", 4, "确凿"),
    ("zh", 3, "表明"), ("zh", 3, "显示"), ("zh", 3, "发现"), ("zh", 3, "观察到"),
    ("zh", 3, "揭示"), ("zh", 3, "说明"), ("zh", 3, "指出"),
    ("zh", 2, "提示"), ("zh", 2, "暗示"), ("zh", 2, "似乎"), ("zh", 2, "看来"),
    ("zh", 2, "很可能"), ("zh", 2, "支持"), ("zh", 2, "一致"),
    ("zh", 1, "可能"), ("zh", 1, "或许"), ("zh", 1, "也许"), ("zh", 1, "大概"),
    ("zh", 1, "推测"), ("zh", 1, "假定"), ("zh", 1, "不排除"), ("zh", 1, "尚不清楚"),
]

# Boosters intensify without naming a tier; they are tracked separately because
# "significantly improved" -> "improved" weakens a claim just as surely as dropping "may".
BOOSTER_DEFAULT = [
    ("en", "significantly"), ("en", "substantially"), ("en", "markedly"),
    ("en", "dramatically"), ("en", "greatly"), ("en", "clearly"), ("en", "strongly"),
    ("en", "considerably"), ("en", "notably"), ("en", "strikingly"), ("en", "robustly"),
    ("zh", "显著"), ("zh", "明显"), ("zh", "大幅"), ("zh", "极大"),
    ("zh", "强烈"), ("zh", "完全"), ("zh", "充分"), ("zh", "尤其"),
]

# Quantifier classes. Changing class (some -> all) changes the claim, not the style.
QUANTIFIER_DEFAULT = [
    ("en", "universal", "all"), ("en", "universal", "every"), ("en", "universal", "each"),
    ("en", "universal", "any"), ("en", "universal", "always"), ("en", "universal", "never"),
    ("en", "universal", "none"), ("en", "universal", "entire"),
    ("en", "majority", "most"), ("en", "majority", "majority"),
    ("en", "existence", "some"), ("en", "existence", "several"), ("en", "existence", "many"),
    ("en", "existence", "a few"), ("en", "existence", "few"), ("en", "existence", "certain"),
    ("en", "exclusive", "only"), ("en", "exclusive", "solely"), ("en", "exclusive", "merely"),
    ("en", "threshold", "at least"), ("en", "threshold", "at most"),
    ("en", "threshold", "up to"), ("en", "threshold", "more than"),
    ("en", "threshold", "less than"),
    ("zh", "universal", "所有"), ("zh", "universal", "全部"), ("zh", "universal", "每一"),
    ("zh", "universal", "任何"), ("zh", "universal", "总是"), ("zh", "universal", "从不"),
    ("zh", "universal", "从未"), ("zh", "universal", "均"), ("zh", "universal", "皆"),
    ("zh", "majority", "大多数"), ("zh", "majority", "多数"), ("zh", "majority", "大部分"),
    ("zh", "existence", "一些"), ("zh", "existence", "部分"), ("zh", "existence", "若干"),
    ("zh", "existence", "某些"), ("zh", "existence", "少数"), ("zh", "existence", "许多"),
    ("zh", "exclusive", "仅"), ("zh", "exclusive", "只"), ("zh", "exclusive", "唯一"),
    ("zh", "threshold", "至少"), ("zh", "threshold", "至多"), ("zh", "threshold", "超过"),
    ("zh", "threshold", "不足"), ("zh", "threshold", "以上"), ("zh", "threshold", "以下"),
]

# Causal vs correlational. This is the single most damaging silent edit in a paper:
# promoting an association to a mechanism is a scientific claim, not a language fix.
RELATION_DEFAULT = [
    ("en", "causal", "cause"), ("en", "causal", "causes"), ("en", "causal", "caused"),
    ("en", "causal", "because of"), ("en", "causal", "due to"), ("en", "causal", "leads to"),
    ("en", "causal", "lead to"), ("en", "causal", "result in"), ("en", "causal", "results in"),
    ("en", "causal", "resulted in"), ("en", "causal", "drives"), ("en", "causal", "drive"),
    ("en", "causal", "induces"), ("en", "causal", "induce"), ("en", "causal", "gives rise to"),
    ("en", "causal", "attributable to"), ("en", "causal", "therefore"),
    ("en", "correlational", "associated with"), ("en", "correlational", "association"),
    ("en", "correlational", "correlated"), ("en", "correlational", "correlate"),
    ("en", "correlational", "relationship between"), ("en", "correlational", "related to"),
    ("en", "correlational", "co-occur"), ("en", "correlational", "predicts"),
    ("en", "conditional", "if"), ("en", "conditional", "unless"), ("en", "conditional", "provided that"),
    ("zh", "causal", "导致"), ("zh", "causal", "引起"), ("zh", "causal", "造成"),
    ("zh", "causal", "因为"), ("zh", "causal", "由于"), ("zh", "causal", "因此"),
    ("zh", "causal", "从而"), ("zh", "causal", "使得"), ("zh", "causal", "驱动"),
    ("zh", "correlational", "相关"), ("zh", "correlational", "关联"), ("zh", "correlational", "伴随"),
    ("zh", "correlational", "预测"),
    ("zh", "conditional", "如果"), ("zh", "conditional", "若"), ("zh", "conditional", "除非"),
]

NEGATION_EN = {
    "not", "no", "never", "none", "neither", "nor", "without", "cannot",
    "can't", "don't", "doesn't", "isn't", "aren't", "unable", "absent",
    "exclude", "excluded", "excluding", "lack", "lacks", "lacking", "fail", "fails", "failed",
}
NEGATION_ZH = ["不", "无", "未", "没有", "非", "否", "禁止", "排除", "缺", "勿", "莫", "尚未"]
# Contrastive idioms carry a negation glyph but do not negate the clause; counting them
# would report "A rather than B" as a dropped negation.
ZH_CONTRAST = ["而非", "而不是", "不仅", "不但", "不论", "不管", "不断", "不过",
               "无论", "无疑", "不得不", "否则", "非但", "不同", "不少", "不久",
               "差不多", "不平衡", "不确定"]
EN_CONTRAST = ["rather than", "instead of", "not only", "no longer", "not limited to"]


def _load_tsv(name: str, cols: int) -> list:
    """Read a resource TSV, skipping comments. Returns [] when absent or malformed."""
    path = RESOURCE_DIR / name
    if not path.exists():
        return []
    rows = []
    try:
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) >= cols:
                rows.append([p.strip() for p in parts[:cols]])
    except OSError:
        return []
    return rows


def _table(default, resource, cols):
    """Built-in defaults plus any resource rows.

    The resource file *extends* the built-in table rather than replacing it. Replacing
    would mean a user who adds one term silently loses every other cue, which is a much
    worse failure than an unexpected extra cue.
    """
    rows = _load_tsv(resource, cols)
    return list(default) + rows


_MODALITY = None
_BOOSTER = None
_QUANT = None
_REL = None


def _modality_table():
    global _MODALITY
    if _MODALITY is None:
        rows = _table(MODALITY_DEFAULT, "modality_lexicon.tsv", 3)
        _MODALITY = [(r[0], int(r[1]), r[2].lower()) for r in rows if r[2]]
    return _MODALITY


def _booster_table():
    global _BOOSTER
    if _BOOSTER is None:
        rows = _table(BOOSTER_DEFAULT, "booster_lexicon.tsv", 2)
        _BOOSTER = [(r[0], r[1].lower()) for r in rows if r[1]]
    return _BOOSTER


def _quant_table():
    global _QUANT
    if _QUANT is None:
        rows = _table(QUANTIFIER_DEFAULT, "quantifier_lexicon.tsv", 3)
        _QUANT = [(r[0], r[1].lower(), r[2].lower()) for r in rows if r[2]]
    return _QUANT


def _rel_table():
    global _REL
    if _REL is None:
        rows = _table(RELATION_DEFAULT, "relation_lexicon.tsv", 3)
        _REL = [(r[0], r[1].lower(), r[2].lower()) for r in rows if r[2]]
    return _REL


def detect_lang(text: str) -> str:
    """'zh', 'en' or 'mixed'. Ratio-based so a Chinese abstract full of English terms
    still counts as Chinese."""
    if not text:
        return "en"
    cjk = len(CJK_RE.findall(text))
    latin = len(LATIN_RE.findall(text))
    total = cjk + latin
    if total == 0:
        return "en"
    if cjk / total > 0.75:
        return "zh"
    if latin / total > 0.9:
        return "en"
    return "mixed"


def _norm_quotes(text: str) -> str:
    return (text.replace("\u2019", "'").replace("\u2018", "'")
                .replace("\u201c", '"').replace("\u201d", '"'))


def _find_cues(text: str, lang: str, rows) -> list:
    """Return the surface cues present in `text`.

    The cue always lives in the last column, whatever the table shape:
    (lang, tier, cue) for modality, (lang, cue) for boosters, (lang, class, cue)
    for quantifiers and relations.
    """
    t = " " + _norm_quotes(text).lower() + " "
    hits = []
    for row in rows:
        if row[0] != lang:
            continue
        cue = row[-1]
        if not cue:
            continue
        if lang == "en":
            pat = r"(?<![A-Za-z])" + re.escape(cue) + r"(?![A-Za-z])"
            if re.search(pat, t):
                hits.append(cue)
        else:
            if cue in t:
                hits.append(cue)
    # Longest first, then drop cues already covered by a longer one at the same place,
    # so "cannot be excluded" is not also counted as "excluded".
    uniq = sorted(set(hits), key=len, reverse=True)
    kept = []
    for c in uniq:
        if not any(c != k and c in k for k in kept):
            kept.append(c)
    return kept


def modality_profile(text: str, lang: str = None) -> dict:
    """Effective claim strength of a sentence.

    `tier_max` is the strongest claim verb present; `tier_eff` additionally caps it by
    any hedge present, because "we demonstrate that X may cause Y" does not assert Y.
    `tier_eff` is what the conservation gate compares.
    """
    lang = lang or detect_lang(text)
    table = _modality_table()
    cues = []
    for lg in ([lang] if lang != "mixed" else ["en", "zh"]):
        rows = [r for r in table if r[0] == lg]
        for cue in _find_cues(text, lg, rows):
            tier = next((r[1] for r in rows if r[2] == cue), 0)
            cues.append({"cue": cue, "tier": tier, "lang": lg})
    tiers = [c["tier"] for c in cues]
    tier_max = max(tiers) if tiers else 0
    hedges = [c for c in cues if c["tier"] <= 2]
    tier_eff = min([tier_max] + [c["tier"] for c in hedges]) if hedges else tier_max
    return {"tier_eff": tier_eff, "tier_max": tier_max,
            "cues": cues, "hedged": bool(hedges)}


def quantifier_profile(text: str, lang: str = None) -> dict:
    lang = lang or detect_lang(text)
    table = _quant_table()
    found = []
    for lg in ([lang] if lang != "mixed" else ["en", "zh"]):
        rows = [r for r in table if r[0] == lg]
        for cue in _find_cues(text, lg, rows):
            cls = next((r[1] for r in rows if r[2] == cue), None)
            if cls:
                found.append({"cue": cue, "class": cls})
    return {"classes": sorted({f["class"] for f in found}), "cues": found}


def relation_profile(text: str, lang: str = None) -> dict:
    lang = lang or detect_lang(text)
    table = _rel_table()
    found = []
    for lg in ([lang] if lang != "mixed" else ["en", "zh"]):
        rows = [r for r in table if r[0] == lg]
        for cue in _find_cues(text, lg, rows):
            rel = next((r[1] for r in rows if r[2] == cue), None)
            if rel:
                found.append({"cue": cue, "relation": rel})
    return {"relations": sorted({f["relation"] for f in found}), "cues": found}


def booster_profile(text: str, lang: str = None) -> dict:
    lang = lang or detect_lang(text)
    table = _booster_table()
    hits = []
    for lg in ([lang] if lang != "mixed" else ["en", "zh"]):
        hits += _find_cues(text, lg, [(lg, c) for l, c in table if l == lg])
    return {"cues": sorted(set(hits))}


def negation_profile(text: str) -> dict:
    low = _norm_quotes(text).lower()
    for phrase in EN_CONTRAST:
        low = low.replace(phrase, " ")
    for phrase in ZH_CONTRAST:
        low = low.replace(phrase, " ")
    padded = f" {low} "
    hits = [w for w in NEGATION_EN
            if re.search(r"(?<![A-Za-z])" + re.escape(w) + r"(?![A-Za-z])", padded)]
    raw = low.replace(" ", "")
    hits += [w for w in NEGATION_ZH if w in raw]
    return {"count": len(hits), "cues": sorted(set(hits))}


# ---------------------------------------------------------------------------
# Mechanical error detection.
# These are *real* errors with objective evidence, which is what makes the
# "was it actually fixed?" question checkable instead of a matter of taste.
# Each hit: {rule, severity, span, evidence, suggestion}
# ---------------------------------------------------------------------------
EN_RULES = [
    ("double_space", "error", re.compile(r"[^\s]  +[^\s]")),
    ("space_before_punct", "error", re.compile(r"\s+[,.;:!?](?=\s|$)")),
    ("missing_space_after_punct", "error", re.compile(r"[,;:][A-Za-z]")),
    ("repeated_word", "error", re.compile(r"\b(\w+)\s+\1\b", re.IGNORECASE)),
    ("double_punct", "error", re.compile(r"([,.;:!?])\1+")),
    ("et_al_no_period", "error", re.compile(r"\bet al(?!\.)\b")),
    ("lowercase_after_period", "error", re.compile(r"[.!?]\s+[a-z]")),
    ("space_before_percent", "style", re.compile(r"\d\s+%")),
    ("stray_hyphen", "style", re.compile(r"\s-\s")),
]

ZH_RULES = [
    ("repeated_punct_zh", "error", re.compile(r"[，。！？；]{2,}")),
    ("repeated_particle", "error", re.compile(r"([的了])[的了]")),
    ("halfwidth_in_cjk", "error", re.compile(r"[\u4e00-\u9fff][,;:!?][\u4e00-\u9fff]")),
    ("space_between_cjk", "style", re.compile(r"[\u4e00-\u9fff] +[\u4e00-\u9fff]")),
]

_PAREN = {"(": ")", "（": "）", "[": "]", "【": "】"}
_OPENERS = set(_PAREN)
_CLOSERS = set(_PAREN.values())

# "had had", "that that" are grammatical in a few constructions; only flag when the
# repetition cannot be a legitimate double-verb.
_REPEAT_OK = {"had had", "that that", "had been been"}

# A period after these does not start a new sentence, so "[.] the" is not a case error.
_ABBREV_TAIL = {
    "al", "e.g", "i.e", "fig", "figs", "eq", "eqs", "ref", "refs", "sec", "secs",
    "tab", "tabs", "no", "nos", "vs", "approx", "ca", "cf", "etc", "dr", "prof",
    "inc", "ltd", "co", "vol", "vols", "pp", "p", "ch", "chap", "suppl", "supp",
    "st", "jr", "sr", "ed", "eds", "viz", "w.r.t", "s.t",
}


def _span(text: str, start: int, end: int) -> str:
    a, b = max(0, start - 12), min(len(text), end + 12)
    return ("…" if a > 0 else "") + text[a:b].strip() + ("…" if b < len(text) else "")


def lint(text: str, lang: str = None) -> list:
    """Mechanical issues with objective evidence. Deterministic: same text, same list."""
    lang = lang or detect_lang(text)
    out = []
    rules = (EN_RULES if lang == "en" else ZH_RULES if lang == "zh" else EN_RULES + ZH_RULES)
    for name, sev, rx in rules:
        for m in rx.finditer(text):
            if name == "repeated_word" and m.group(0).lower() in _REPEAT_OK:
                continue
            if name == "double_punct":
                tok = m.group(0)
                # "…" and "..." are typography, not a doubled comma.
                if set(tok) == {"."} and len(tok) >= 3:
                    continue
            if name == "lowercase_after_period":
                prev = re.search(r"([A-Za-z][A-Za-z.]*)$", text[:m.start()])
                if prev:
                    tail = prev.group(1).lower().rstrip(".")
                    if tail in _ABBREV_TAIL or (len(tail) == 1 and prev.group(1).isupper()):
                        continue
            hit = {"rule": name, "severity": sev,
                   "evidence": _span(text, m.start(), m.end())}
            if name == "repeated_word":
                hit["suggestion"] = m.group(1)
            out.append(hit)
    # Bracket balance needs a scan, not a regex.
    stack = []
    for i, ch in enumerate(text):
        if ch in _OPENERS:
            stack.append((ch, i))
        elif ch in _CLOSERS:
            if stack and _PAREN[stack[-1][0]] == ch:
                stack.pop()
            else:
                out.append({"rule": "unmatched_paren", "severity": "error",
                            "evidence": text[max(0, i - 12):i + 1]})
    for _ch, i in stack:
        out.append({"rule": "unmatched_paren", "severity": "error",
                    "evidence": text[i:i + 13]})
    # Collapse duplicate reports of the same rule+evidence.
    seen, uniq = set(), []
    for h in out:
        key = (h["rule"], h["evidence"])
        if key not in seen:
            seen.add(key)
            uniq.append(h)
    return uniq


def hard_errors(text: str, lang: str = None) -> list:
    return [h for h in lint(text, lang) if h["severity"] == "error"]
