"""Deterministic QA gates for an academic polish.

Every gate is a closed, reproducible verdict: same source + same revision = same result.
The gates are grouped by the four questions the task is scored on:

  改得对 (is it actually fixed?)        error_fixed, error_introduced, coverage
  没改坏 (was anything damaged?)        numbers, citations, floats, math, modality,
                                        negation, quantifiers, relations, language
  说得像 (does it read like the genre?) minimal_edit, sentence_integrity, register flags
  讲得清 (is every change explained?)   declared_vs_actual, needs_reason

A gate marked `hard` fails the run; the agent must fix the named sentences and re-check.
Soft gates are reported for the reviewer and never silently dropped.
"""
from __future__ import annotations

import re
from collections import Counter

from .edits import TAXONOMY, canonical_type, reconcile, summarise
from .lexicon import (detect_lang, hard_errors, modality_profile,
                      negation_profile, quantifier_profile, relation_profile,
                      booster_profile)
from .util import CITE_RES, NUM_RE, citations

REF_RE = re.compile(r"\b(?:Fig(?:ure)?s?|Tab(?:le)?s?|Eq(?:uation)?s?|Sec(?:tion)?s?)\s*\(?\d+(?:\.\d+)*[a-z]?\)?")
PLACEHOLDER_RE = re.compile(r"@@[A-Z]+[0-9]+@@")
MATH_RE = re.compile(r"\$\$?[^$]{1,400}\$\$?|\\\(.*?\\\)|\\\[.*?\\\]|\\[A-Za-z]+(?:\{[^{}]*\})?")

# Thresholds are named and reported, not buried: the reviewer should be able to disagree
# with a number and change it in one place.
#
# Raised in 1.4.0 from 0.50/0.85. The older values encoded "a polish is small" and the
# result was text that had barely changed: a reviewer comparing source and revision saw no
# editorial value. A sentence that is wordy, nominalised or off-register needs real work, and
# the gate should permit it while still catching wholesale replacement.
MIN_EDIT_WARN = 0.65      # above this, a "polish" edit needs a rewrite justification
MIN_EDIT_HARD = 0.92      # above this, the sentence is a different sentence
LENGTH_LO, LENGTH_HI = 0.45, 2.30

# Types that count as editorial depth rather than error repair. Reported as `style_gain` so
# a reviewer can see whether the run tightened the prose or only spell-checked it.
STYLE_TYPES = {"register", "concision", "clarity", "transition", "style", "rewrite",
               "sentence_split", "sentence_merge", "term_unify"}


def _strip_cites(text: str) -> str:
    t = (text.replace("（", "(").replace("）", ")")
             .replace("，", ",").replace("；", ";"))
    for rx in CITE_RES:
        t = rx.sub(" ", t)
    return t


def _nums(text: str) -> Counter:
    return Counter(NUM_RE.findall(_strip_cites(text)))


def _gate(name: str, severity: str, violations: list, detail: str, **extra) -> dict:
    return {"gate": name, "severity": severity, "passed": not violations,
            "detail": detail, "violations": violations[:200], **extra}


def gate_coverage(sentences, revised) -> dict:
    want = [s["sid"] for s in sentences if s.get("editable")]
    have = [sid for sid, v in revised.items() if (v or "").strip()]
    missing = [sid for sid in want if sid not in have]
    extra = [sid for sid in have if sid not in want]
    viol = [{"sid": s, "type": "missing_revision"} for s in missing]
    viol += [{"sid": s, "type": "unexpected_or_locked_sid"} for s in extra]
    return _gate("coverage", "hard", viol,
                 f"{len(have)}/{len(want)} editable sentences revised")


def gate_invariants(sentences, revised) -> list:
    """numbers / citations / floats / math in one pass, four separate gates."""
    num_v, cite_v, float_v, math_v = [], [], [], []
    for s in sentences:
        if not s.get("editable"):
            continue
        new = revised.get(s["sid"])
        if not new:
            continue
        a, b = _nums(s["src"]), _nums(new)
        if a != b:
            num_v.append({"sid": s["sid"],
                          "missing": list((a - b).elements())[:8],
                          "added": list((b - a).elements())[:8]})
        ca, cb = Counter(citations(s["src"])), Counter(citations(new))
        if ca != cb:
            cite_v.append({"sid": s["sid"],
                           "missing": list((ca - cb).elements())[:8],
                           "added": list((cb - ca).elements())[:8]})
        fa, fb = Counter(REF_RE.findall(s["src"])), Counter(REF_RE.findall(new))
        if fa != fb:
            float_v.append({"sid": s["sid"],
                            "missing": list((fa - fb).elements())[:8],
                            "added": list((fb - fa).elements())[:8]})
        ma = Counter(PLACEHOLDER_RE.findall(s["src"]) + MATH_RE.findall(s["src"]))
        mb = Counter(PLACEHOLDER_RE.findall(new) + MATH_RE.findall(new))
        if ma != mb:
            math_v.append({"sid": s["sid"],
                           "missing": list((ma - mb).elements())[:6],
                           "added": list((mb - ma).elements())[:6]})
    return [
        _gate("numbers", "hard", num_v, f"{len(num_v)} sentence(s) changed a numeric value"),
        _gate("citations", "hard", cite_v, f"{len(cite_v)} sentence(s) changed a citation"),
        _gate("floats", "hard", float_v, f"{len(float_v)} sentence(s) broke a figure/table/section reference"),
        _gate("math", "hard", math_v, f"{len(math_v)} sentence(s) altered math or a placeholder"),
    ]


def _declared(entry: dict) -> list:
    return [canonical_type(e.get("type")) for e in (entry.get("edits") or [])
            if isinstance(e, dict)]


def _has_reason(entry: dict, types: set) -> bool:
    for e in (entry.get("edits") or []):
        if not isinstance(e, dict):
            continue
        if canonical_type(e.get("type")) in types:
            if (e.get("reason") or "").strip():
                return True
    return False


def gate_claim_strength(sentences, revised, answers) -> list:
    """modality / quantifier / relation / negation — the 'don't strengthen the claim' family."""
    mod_v, quant_v, rel_v, neg_v, boost_w = [], [], [], [], []
    for s in sentences:
        if not s.get("editable"):
            continue
        entry = answers.get(s["sid"]) or {}
        new = revised.get(s["sid"])
        if not new:
            continue
        src, tgt = s["src"], new
        declared = set(_declared(entry))

        ms, mt = modality_profile(src), modality_profile(tgt)
        if ms["tier_eff"] != mt["tier_eff"]:
            allowed = "modality_change" in declared and _has_reason(entry, {"modality_change"})
            item = {"sid": s["sid"], "source_tier": ms["tier_eff"],
                    "revised_tier": mt["tier_eff"],
                    "direction": "strengthened" if mt["tier_eff"] > ms["tier_eff"] else "weakened",
                    "source_cues": [c["cue"] for c in ms["cues"]],
                    "revised_cues": [c["cue"] for c in mt["cues"]],
                    "declared": "modality_change" in declared}
            (mod_v if not allowed else boost_w).append(item)

        qs = set(quantifier_profile(src)["classes"])
        qt = set(quantifier_profile(tgt)["classes"])
        if qs != qt and not ("quantifier_change" in declared
                             and _has_reason(entry, {"quantifier_change"})):
            quant_v.append({"sid": s["sid"], "source": sorted(qs), "revised": sorted(qt)})

        rs = set(relation_profile(src)["relations"])
        rt = set(relation_profile(tgt)["relations"])
        if rs != rt and not ("relation_change" in declared
                             and _has_reason(entry, {"relation_change"})):
            rel_v.append({"sid": s["sid"], "source": sorted(rs), "revised": sorted(rt)})

        ns = negation_profile(src)["count"]
        nt = negation_profile(tgt)["count"]
        if ns != nt and not ({"negation", "meaning_change"} & declared):
            neg_v.append({"sid": s["sid"], "source": ns, "revised": nt,
                          "source_cues": negation_profile(src)["cues"],
                          "revised_cues": negation_profile(tgt)["cues"]})

        bs = set(booster_profile(src)["cues"])
        bt = set(booster_profile(tgt)["cues"])
        if bs != bt:
            boost_w.append({"sid": s["sid"], "source": sorted(bs), "revised": sorted(bt),
                            "note": "intensity word added or removed; review, do not fail",
                            "declared": bool({"register", "concision", "style"} & declared)})

    return [
        _gate("claim_strength", "hard", mod_v,
              f"{len(mod_v)} sentence(s) changed hedging tier without a declared, reasoned change"),
        _gate("quantifiers", "hard", quant_v,
              f"{len(quant_v)} sentence(s) changed a quantifier"),
        _gate("causal_framing", "hard", rel_v,
              f"{len(rel_v)} sentence(s) changed causal/correlational framing"),
        _gate("negation", "hard", neg_v,
              f"{len(neg_v)} sentence(s) changed negation"),
        _gate("intensity_words", "soft", boost_w,
              f"{len(boost_w)} sentence(s) gained or lost an intensity word"),
    ]


def gate_granularity(rows: list, translation: bool = False) -> dict:
    """Reject "the whole sentence changed" declared as one grammar fix.

    Without this, an editor can satisfy the ledger by declaring a single edit whose
    orig/new span the entire sentence — every diff hunk is then trivially "covered" and
    the change log stops telling a reviewer anything. Granularity is the point.
    """
    if translation:
        return _gate("edit_granularity", "hard", [],
                     "not applicable: a translated sentence is declared whole")
    viol = []
    for r in rows:
        src = r.get("src") or ""
        n = len(src)
        if n < 40:
            continue
        for e in r["entry"].get("edits") or []:
            if not isinstance(e, dict):
                continue
            t = canonical_type(e.get("type"))
            if t in ("rewrite", "sentence_split", "sentence_merge"):
                continue
            frag = (e.get("orig") or e.get("original") or "").strip()
            if len(frag) > 0.8 * n:
                viol.append({"sid": r["sid"], "declared_type": t,
                             "fragment_len": len(frag), "sentence_len": n,
                             "note": "declare the changed fragments, not the whole sentence; "
                                     "use type=rewrite if the sentence really was replaced"})
    return _gate("edit_granularity", "hard", viol,
                 f"{len(viol)} declared edit(s) too coarse to audit")


def gate_declared_vs_actual(rows: list) -> list:
    unlogged, phantom, no_reason, forbidden = [], [], [], []
    for r in rows:
        sid = r["sid"]
        for u in r["reconcile"]["unlogged"]:
            unlogged.append({"sid": sid, "old": u["old"][:120], "new": u["new"][:120]})
        for p in r["reconcile"]["phantom"]:
            phantom.append({"sid": sid, **p})
        for e in r["entry"].get("edits") or []:
            if not isinstance(e, dict):
                continue
            t = canonical_type(e.get("type"))
            meta = TAXONOMY.get(t)
            if t == "unclassified":
                no_reason.append({"sid": sid, "type": e.get("type"),
                                  "issue": "unknown edit type"})
                continue
            if meta.get("forbidden"):
                forbidden.append({"sid": sid, "type": t,
                                  "reason": (e.get("reason") or "")[:200]})
            if meta.get("requires_reason") and not (e.get("reason") or "").strip():
                no_reason.append({"sid": sid, "type": t,
                                  "issue": "missing reason for a type that requires one"})
    return [
        _gate("declared_vs_actual", "hard", unlogged,
              f"{len(unlogged)} textual change(s) not covered by any declared edit"),
        _gate("phantom_edits", "hard", phantom,
              f"{len(phantom)} declared edit(s) whose text is not in the pair"),
        _gate("edit_reasons", "hard", no_reason,
              f"{len(no_reason)} declared edit(s) missing a reason or using an unknown type"),
        _gate("forbidden_meaning_change", "hard", forbidden,
              f"{len(forbidden)} edit(s) declared as a meaning change (out of scope for polish)"),
    ]


def gate_minimal_edit(rows: list, translation: bool = False) -> dict:
    if translation:
        # A translation is a new sentence by construction; edit distance against the source
        # measures nothing useful and would fail every correct answer.
        return _gate("minimal_edit", "hard", [],
                     "not applicable: target-language output differs by design")
    viol = []
    rewrites = 0
    for r in rows:
        rec = r["reconcile"]
        if not rec["changed"]:
            continue
        allow = "rewrite" in rec["declared_types"]
        if rec["ratio"] > MIN_EDIT_HARD and not allow:
            viol.append({"sid": r["sid"], "ratio": rec["ratio"], "level": "hard",
                         "note": "sentence replaced wholesale without a rewrite justification"})
        elif rec["ratio"] > MIN_EDIT_WARN and not allow:
            viol.append({"sid": r["sid"], "ratio": rec["ratio"], "level": "warn",
                         "note": "large edit distance; declare type=rewrite with a reason"})
        elif allow:
            rewrites += 1
    hard = [v for v in viol if v["level"] == "hard"]
    return _gate("minimal_edit", "hard", hard,
                 f"{len(hard)} over-edited sentence(s); {len(viol) - len(hard)} warned; "
                 f"{rewrites} declared rewrite(s)", warnings=[v for v in viol if v["level"] == "warn"])


def gate_sentence_integrity(rows: list) -> dict:
    viol = []
    for r in rows:
        rec = r["reconcile"]
        if rec["sentence_delta"] == 0:
            continue
        declared = set(rec["declared_types"])
        ok = ({"sentence_split", "sentence_merge"} & declared
              or (rec["sentence_delta"] > 0 and "sentence_split" in declared)
              or (rec["sentence_delta"] < 0 and "sentence_merge" in declared))
        if not ok:
            viol.append({"sid": r["sid"], "sentence_delta": rec["sentence_delta"],
                         "note": "sentence count changed without a split/merge declaration"})
    return _gate("sentence_integrity", "hard", viol,
                 f"{len(viol)} sentence(s) changed sentence count without declaring it")


def gate_errors(sentences, revised) -> list:
    unfixed, introduced = [], []
    for s in sentences:
        if not s.get("editable"):
            continue
        new = revised.get(s["sid"])
        if not new:
            continue
        before = {h["rule"] for h in hard_errors(s["src"], detect_lang(s["src"]))}
        after = {h["rule"] for h in hard_errors(new, detect_lang(new))}
        still = before & after
        if still:
            unfixed.append({"sid": s["sid"], "rules": sorted(still)})
        new_rules = after - before
        if new_rules:
            introduced.append({"sid": s["sid"], "rules": sorted(new_rules)})
    return [
        _gate("known_errors_fixed", "hard", unfixed,
              f"{len(unfixed)} sentence(s) still carry a mechanical error they started with"),
        _gate("no_new_errors", "hard", introduced,
              f"{len(introduced)} sentence(s) gained a mechanical error during editing"),
    ]


def gate_language(sentences, revised, target_lang: str = None) -> dict:
    """Same-language polish by default; explicit target language when the case asks for it.

    A "polish into English" case is a different task from "polish in Chinese", and applying
    the same-language rule there would fail every sentence of a correct answer. The target is
    only honoured when the case actually declares one (case.json target_language or a
    translate-into directive in task.md); otherwise language switching is a hard error.
    """
    viol = []
    for s in sentences:
        if not s.get("editable"):
            continue
        new = revised.get(s["sid"])
        if not new:
            continue
        ls, lt = detect_lang(s["src"]), detect_lang(new)
        want = target_lang or ls
        if want == ls:
            if (ls == "zh" and lt == "en") or (ls == "en" and lt == "zh"):
                viol.append({"sid": s["sid"], "source_lang": ls, "revised_lang": lt})
        else:
            ok = (lt == want) or (want == "zh" and lt == "mixed")
            if not ok:
                viol.append({"sid": s["sid"], "expected_lang": want,
                             "revised_lang": lt,
                             "note": "the case asks for a target language; this sentence is "
                                     "not in it"})
    detail = (f"{len(viol)} sentence(s) switched language" if not target_lang
              else f"{len(viol)} sentence(s) not in the requested target language "
                   f"'{target_lang}'")
    return _gate("language_preserved" if not target_lang else "language_target",
                 "hard", viol, detail)


def gate_length(sentences, revised, translation: bool = False) -> dict:
    lo, hi = (0.20, 6.00) if translation else (LENGTH_LO, LENGTH_HI)
    viol = []
    for s in sentences:
        if not s.get("editable") or s.get("kind") == "heading":
            continue
        new = revised.get(s["sid"])
        if not new:
            continue
        a, b = len(s["src"]), len(new)
        if a < 12:
            continue
        ratio = b / max(1, a)
        if ratio < lo or ratio > hi:
            viol.append({"sid": s["sid"], "ratio": round(ratio, 2),
                         "src_len": a, "revised_len": b})
    return _gate("length_band", "soft", viol,
                 f"{len(viol)} sentence(s) outside {lo}-{hi}x length")


def gate_duplicates(sentences, revised) -> dict:
    seen, viol = {}, []
    for s in sentences:
        new = (revised.get(s["sid"]) or "").strip()
        if len(new) < 40 or new == s["src"].strip():
            continue
        if new in seen:
            viol.append({"sid": s["sid"], "same_as": seen[new]})
        else:
            seen[new] = s["sid"]
    return _gate("duplicates", "hard", viol,
                 f"{len(viol)} duplicated revision(s)")


def collect_needs_human(sentences, answers, glossary_rows) -> list:
    """Everything a machine must not decide on its own."""
    out = []
    by_sid = {s["sid"]: s for s in sentences}
    for sid, entry in answers.items():
        if not isinstance(entry, dict):
            continue
        if entry.get("needs_human"):
            out.append({"sid": sid, "kind": "declared_by_editor",
                        "reason": str(entry.get("needs_human"))[:300]})
        if entry.get("uncertain"):
            out.append({"sid": sid, "kind": "editor_uncertain",
                        "reason": str(entry.get("uncertain"))[:300]})
        for e in entry.get("edits") or []:
            if not isinstance(e, dict):
                continue
            t = canonical_type(e.get("type"))
            meta = TAXONOMY.get(t) or {}
            if meta.get("requires_human"):
                out.append({"sid": sid, "kind": "claim_affecting_edit", "edit_type": t,
                            "reason": (e.get("reason") or "")[:300],
                            "section": by_sid.get(sid, {}).get("section", "")})
    return out


def run_all(sentences, revised, answers, glossary, term_result, rows,
            target_lang: str = None) -> dict:
    editable = [s for s in sentences if s.get("editable")]
    src_langs = Counter(detect_lang(s["src"]) for s in editable)
    dominant = src_langs.most_common(1)[0][0] if src_langs else "en"
    translation = bool(target_lang) and target_lang not in (dominant, "mixed")

    gates = [gate_coverage(sentences, revised)]
    gates += gate_invariants(sentences, revised)
    gates += gate_claim_strength(sentences, revised, answers)
    gates += gate_declared_vs_actual(rows)
    gates.append(gate_granularity(rows, translation))
    gates.append(gate_minimal_edit(rows, translation))
    gates.append(gate_sentence_integrity(rows))
    gates += gate_errors(sentences, revised)
    gates.append(gate_language(sentences, revised, target_lang))
    gates.append(gate_length(sentences, revised, translation))
    gates.append(gate_duplicates(sentences, revised))

    term_gate = _gate("terms", "hard", term_result["violations"],
                      f"{term_result['stats']['drift_events']} term drift event(s); "
                      f"{term_result['stats']['locked_rows']} locked row(s)")
    gates.insert(2, term_gate)

    hard = [g for g in gates if g["severity"] == "hard" and not g["passed"]]
    soft = [g for g in gates if g["severity"] == "soft" and not g["passed"]]
    summary = summarise([r["reconcile"] for r in rows])

    # Depth, reported rather than enforced: how many changed sentences were actually edited
    # at the register/sentence level, as opposed to having a typo corrected.
    touched = [r for r in rows if r["reconcile"]["changed"]]
    style_level = 0
    for r in touched:
        types = {canonical_type(e.get("type")) for e in (r["entry"].get("edits") or [])
                 if isinstance(e, dict)}
        if types & STYLE_TYPES:
            style_level += 1
    summary["style_gain"] = {"changed": len(touched), "style_level": style_level,
                             "share_of_changed": round(style_level / max(1, len(touched)), 3)}
    return {
        "passed": not hard,
        "failed_gates": [g["gate"] for g in hard],
        "warned_gates": [g["gate"] for g in soft],
        "violation_count": sum(len(g["violations"]) for g in hard),
        "gates": gates,
        "edit_summary": summary,
        "term_stats": term_result["stats"],
        "term_drift": term_result.get("drift", [])[:50],
    }
