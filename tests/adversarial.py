#!/usr/bin/env python3
"""Adversarial self-test: does each gate actually catch the failure it claims to catch?

A checker that only ever passes on correct input proves nothing. This script takes the
bundled example, produces a clean run, then injects one specific defect at a time and
asserts that the *expected* gate fails. If a mutation slips through, the gate is decorative
and this test fails loudly.

Run:
    python3 tests/adversarial.py            # quiet, exit 1 on any escape
    python3 tests/adversarial.py -v         # show each gate verdict

The fixtures are synthetic and live here, not in examples/. They are test inputs, never
answers to any evaluation case.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from pllib import audit as audit_mod                     # noqa: E402
from pllib import edits as edits_mod                     # noqa: E402
from pllib import glossary as glossary_mod               # noqa: E402
from pllib import ingest, qa, segment, sentences as sent_mod   # noqa: E402

ZH_TEXT = (
    "深度学习模型在图像分类任务中表现优异。"
    "已有研究表明该方法可能提升小样本场景下的准确率（Zhang 等，2021）。"
    "我们发现模型的收敛速度显著加快，，但泛化能力尚不明确。"
)


def build(text: str, suffix: str = ".txt"):
    """Run the prepare-stage pipeline on a string, as `polish.py prepare` would.

    The scratch file goes under the current directory rather than /tmp: the evaluation
    sandbox may expose only the work tree, and a test that cannot write a fixture is not
    testing anything.
    """
    scratch = Path.cwd() / "_adv_scratch"
    scratch.mkdir(exist_ok=True)
    tmp = scratch / f"doc{len(list(scratch.glob('doc*')))}{suffix}"
    tmp.write_text(text, encoding="utf-8")
    doc = ingest.load_document(tmp)
    seg = segment.build_paragraphs(doc["units"])
    built = sent_mod.build_sentences(seg["paragraphs"])
    sents = built["sentences"]
    seeds = glossary_mod.load_seed(
        [p for p in (ROOT / "resources").glob("glossary_seed_*.tsv")])
    gl = glossary_mod.build_glossary(sents, seeds, [], top=60)
    return sents, gl


def check(sents, gl, answers):
    revised = {sid: (e.get("revised") or "") for sid, e in answers.items()}
    rows = []
    for s in sents:
        if not s.get("editable"):
            continue
        e = answers.get(s["sid"]) or {}
        if e.get("revised") is None:
            continue
        rows.append({"sid": s["sid"], "section": s.get("section"), "src": s["src"],
                     "entry": e,
                     "reconcile": edits_mod.reconcile(s["src"], e["revised"],
                                                      e.get("edits") or [])})
    term_result = glossary_mod.check_terms(sents, revised, gl)
    return qa.run_all(sents, revised, answers, gl, term_result, rows)


def sid_of(sents, needle):
    for s in sents:
        if needle in s["src"]:
            return s["sid"]
    raise SystemExit(f"fixture drift: no sentence contains {needle!r}")


def src_of(sents, sid):
    return next(s["src"] for s in sents if s["sid"] == sid)


def load_example_answers(sents):
    """Load the bundled example and materialise its compact declarations as explicit edits.

    The mutations below assume they can add or remove an `edits` entry; the shipped example
    now uses the compact `types`/`reason` shape, so it is expanded once, against the real
    source sentences, before any mutation runs.
    """
    p = ROOT / "examples" / "mini_case" / "example_edits.json"
    src = {s["sid"]: s["src"] for s in sents}
    out = {}
    for item in json.loads(p.read_text(encoding="utf-8"))["items"]:
        e = dict(item)
        if not e.get("edits"):
            if e.get("types") and e.get("revised"):
                e["edits"] = edits_mod.derive_edits(
                    src[e["sid"]], e["revised"], types=e["types"], reason=e.get("reason") or "")
            else:
                e["edits"] = []
        out[e["sid"]] = e
    return out


def mutate(answers, sid, **kw):
    out = copy.deepcopy(answers)
    out[sid].update(kw)
    return out


# --------------------------------------------------------------------------- mutations
def en_fixtures():
    sents, gl = build((ROOT / "examples" / "mini_case" / "paper.txt").read_text("utf-8"))
    base = load_example_answers(sents)
    s4, s5, s6, s7, s8 = (sid_of(sents, "Prior work show"), sid_of(sents, "We evaluate"),
                          sid_of(sents, "Our results suggest"), sid_of(sents, "The the effect"),
                          sid_of(sents, "These findings indicates"))
    cases = []

    cases.append(("clean baseline", sents, gl, base, None))
    cases.append((
        "hedge removed (may -> reduces)",
        sents, gl,
        mutate(base, s6, revised="Our results suggest that sparse attention reduces the cost "
                                 "of long-context inference.",
               edits=[{"type": "register", "orig": "may reduce", "new": "reduces",
                       "reason": "tighter phrasing"}]),
        "claim_strength"))
    cases.append((
        "number rewritten (12,000 -> 12000)",
        sents, gl,
        mutate(base, s5, revised=base[s5]["revised"].replace("12,000", "12000")),
        "numbers"))
    cases.append((
        "citation silently dropped",
        sents, gl,
        mutate(base, s4, revised=base[s4]["revised"].replace(" (Smith et al., 2020)", "")),
        "citations"))
    cases.append((
        "association promoted to causation",
        sents, gl,
        mutate(base, s8, revised="These findings indicate that sparse attention causes "
                                 "better retrieval-augmented generation.",
               edits=[{"type": "clarity", "orig": "is a reasonable default for",
                       "new": "causes better", "reason": "sharper claim"}]),
        "causal_framing"))
    cases.append((
        "quantifier widened (more than one -> all)",
        sents, gl,
        mutate(base, s7, revised="The effect is strongest for all queries that require "
                                 "evidence from more than one document.",
               edits=[{"type": "concision", "orig": "for queries", "new": "for all queries",
                       "reason": "shorter"}]),
        "quantifiers"))
    cases.append((
        "silent edit (change made, nothing declared)",
        sents, gl,
        mutate(base, s4, edits=[]),
        "declared_vs_actual"))
    cases.append((
        "coarse declaration (whole sentence as one grammar fix)",
        sents, gl,
        mutate(base, s4, edits=[{"type": "grammar", "orig": src_of(sents, s4),
                                 "new": base[s4]["revised"],
                                 "reason": "several grammar fixes"}]),
        "edit_granularity"))
    cases.append((
        "wholesale rewrite declared as grammar",
        sents, gl,
        mutate(base, sid_of(sents, "has emerged as a practical way"),
               revised="Sparse attention lets small models read far longer inputs at "
                       "roughly the same compute budget, which matters for retrieval.",
               edits=[{"type": "grammar",
                       "orig": src_of(sents, sid_of(sents, "has emerged as a practical way")),
                       "new": "Sparse attention lets small models read far longer inputs at "
                              "roughly the same compute budget, which matters for retrieval.",
                       "reason": "grammar"}]),
        ("minimal_edit", "edit_granularity")))
    cases.append((
        "known error left unfixed (duplicated determiner)",
        sents, gl,
        mutate(base, s7, revised=src_of(sents, s7), edits=[]),
        "known_errors_fixed"))
    cases.append((
        "term variant survives (Sparse Attention)",
        sents, gl,
        mutate(base, s6, revised="Our results suggest that Sparse Attention may reduce the "
                                 "cost of long-context inference.", edits=[]),
        "terms"))
    return cases


def zh_fixtures():
    sents, gl = build(ZH_TEXT)
    s3 = sid_of(sents, "收敛速度")
    good = {}
    for s in sents:
        good[s["sid"]] = {"sid": s["sid"], "revised": s["src"], "edits": []}
    # Fix the doubled comma, nothing else.
    fixed = sents[[x["sid"] for x in sents].index(s3)]["src"].replace("，，", "，")
    good[s3] = {"sid": s3, "revised": fixed,
                "edits": [{"type": "punctuation", "orig": "加快，，但", "new": "加快，但",
                           "reason": "重复逗号"}]}
    hedged = sid_of(sents, "可能提升")
    bad = copy.deepcopy(good)
    bad[hedged] = {"sid": hedged,
                   "revised": sents[[x["sid"] for x in sents].index(hedged)]["src"]
                   .replace("可能提升", "显著提升"),
                   "edits": [{"type": "register", "orig": "可能提升", "new": "显著提升",
                              "reason": "语气更强"}]}
    return [("zh clean baseline", sents, gl, good, None),
            ("zh hedge dropped (可能 -> 显著)", sents, gl, bad, "claim_strength")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    failures = 0
    for name, sents, gl, answers, expect in en_fixtures() + zh_fixtures():
        report = check(sents, gl, answers)
        got = set(report["failed_gates"])
        if expect is None:
            ok = report["passed"]
            detail = "passed" if ok else f"unexpected failures: {sorted(got)}"
        else:
            want = (expect,) if isinstance(expect, str) else tuple(expect)
            hits = [w for w in want if w in got]
            ok = bool(hits)
            detail = (f"caught by {', '.join(hits)}" if ok
                      else f"ESCAPED — expected {want}, got {sorted(got) or 'no failure'}")
        failures += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  {name:52} {detail}")
        if args.verbose and not ok:
            print(json.dumps(report, ensure_ascii=False, indent=2)[:2000])

    print()
    print(f"{failures} escaped" if failures else "all injections caught")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
