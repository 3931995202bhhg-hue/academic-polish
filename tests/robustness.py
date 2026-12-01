#!/usr/bin/env python3
"""End-to-end robustness checks on the CLI, with a real PDF and multiple batches.

The adversarial suite proves the gates bite; this suite proves the pipeline survives the
shapes a real case can take — a PDF rather than a text file, a document large enough to need
several batches, a partially answered run, and an input that is not there at all.

Run:  python3 tests/robustness.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "polish.py"
WORK = Path.cwd() / "_robustness"

PARAGRAPHS = [
    "Retrieval augmented generation couples a parametric model with an external index. The index supplies evidence that the model alone cannot recall. Prior studies measure retrieval quality with recall at k. They measure generation quality with human preference judgments.",
    "Long context models extend the window in which attention is computed. Cost grows with the square of the window length. Practitioners therefore truncate inputs before inference. Truncation discards evidence that later queries require.",
    "Sparse attention reduces the number of attended pairs. It preserves the topology of local neighbourhoods. The approach keeps full attention on a small set of global tokens. It approximates the remaining interactions.",
    "We compare a sparse variant against a dense baseline on three retrieval benchmarks. Each benchmark supplies between four thousand and twelve thousand passages. We report recall at five and answer accuracy. We hold the backbone and the training schedule fixed.",
    "Accuracy improves on two of the three benchmarks. The gain is largest when the evidence spans several documents. Latency stays within the budget of the dense baseline. Memory use falls as the window grows.",
    "The design assumes that relevant evidence clusters near the query. This assumption may fail for queries about a single rare entity. We leave that regime for future work. The present results describe multi document questions.",
]


def make_pdf(path: Path) -> bool:
    try:
        import pymupdf  # type: ignore
    except Exception:
        return False
    doc = pymupdf.open()
    for para in PARAGRAPHS:
        page = doc.new_page()
        rect = pymupdf.Rect(54, 54, 540, 760)
        page.insert_textbox(rect, textwrap.fill(para, 78), fontsize=11, align=0)
    doc.save(str(path))
    doc.close()
    return True


def run(*args, cwd=None):
    # Decode explicitly: on a Windows console the default is the ANSI code page, and the
    # CLI legitimately prints UTF-8 (Chinese findings). Without this the reader thread
    # raises inside subprocess and the failure looks like a test crash rather than output.
    return subprocess.run([sys.executable, str(CLI), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          cwd=str(cwd or WORK))


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    failures = []

    pdf = WORK / "manuscript.pdf"
    if not make_pdf(pdf):
        print("SKIP: pymupdf unavailable, cannot build a PDF fixture")
        return 0
    (WORK / "case.json").write_text(json.dumps({
        "case_id": "robustness-pdf",
        "paper": "manuscript.pdf",
        "output_contract": {"polished_text": "revised text", "change_log": "per-sentence log"},
    }, indent=2), encoding="utf-8")
    (WORK / "task.md").write_text(
        "Polish the manuscript for a machine learning journal. Preserve all numbers and "
        "the strength of every claim.\n", encoding="utf-8")

    # ---- 1. prepare on a PDF -------------------------------------------------
    r = run("prepare", "--case", str(WORK / "case.json"), "--work", str(WORK / "w"))
    seg = json.loads((WORK / "w" / "segments.json").read_text(encoding="utf-8")) \
        if (WORK / "w" / "segments.json").exists() else {}
    n = len(seg.get("sentences", []))
    ok = r.returncode == 0 and n >= 18
    print(f"{'PASS' if ok else 'FAIL'}  pdf prepare                    exit={r.returncode} sentences={n}")
    if not ok:
        failures.append("pdf prepare")
        print(r.stdout[-800:], r.stderr[-800:])

    # ---- 2. multi-batch packing ---------------------------------------------
    r = run("pack", "--work", str(WORK / "w"), "--batch-size", "4", "--batch-chars", "1200")
    batches = sorted((WORK / "w" / "batches").glob("batch_*.json"))
    ok = r.returncode == 0 and len(batches) >= 3
    print(f"{'PASS' if ok else 'FAIL'}  multi-batch packing            exit={r.returncode} batches={len(batches)}")
    if not ok:
        failures.append("batch packing")

    # ---- 3. answering only one batch must fail coverage ----------------------
    edir = WORK / "w" / "edits"
    edir.mkdir(exist_ok=True)
    first = json.loads(batches[0].read_text(encoding="utf-8"))
    (edir / batches[0].name).write_text(json.dumps({
        "batch": 1,
        "items": [{"sid": i["sid"], "revised": i["src"], "edits": []} for i in first["items"]],
    }, ensure_ascii=False), encoding="utf-8")
    r = run("check", "--work", str(WORK / "w"))
    report = json.loads((WORK / "w" / "qa_report.json").read_text(encoding="utf-8"))
    ok = r.returncode == 1 and "coverage" in report["failed_gates"]
    print(f"{'PASS' if ok else 'FAIL'}  partial answer caught          exit={r.returncode} "
          f"failed={report.get('failed_gates')}")
    if not ok:
        failures.append("partial answer")

    # ---- 4. answering every batch with no-op edits must pass ----------------
    for b in batches:
        spec = json.loads(b.read_text(encoding="utf-8"))
        (edir / b.name).write_text(json.dumps({
            "batch": spec["batch"],
            "items": [{"sid": i["sid"], "revised": i["src"], "edits": []} for i in spec["items"]],
        }, ensure_ascii=False), encoding="utf-8")
    r = run("check", "--work", str(WORK / "w"))
    report = json.loads((WORK / "w" / "qa_report.json").read_text(encoding="utf-8"))
    ok = r.returncode == 0 and report["passed"]
    print(f"{'PASS' if ok else 'FAIL'}  full no-op answer passes       exit={r.returncode} "
          f"failed={report.get('failed_gates')}")
    if not ok:
        failures.append("no-op pass")

    # ---- 5. render with an output_contract ----------------------------------
    r = run("render", "--work", str(WORK / "w"), "--out", str(WORK / "out"))
    res_path = WORK / "out" / "result.json"
    res = json.loads(res_path.read_text(encoding="utf-8")) if res_path.exists() else {}
    filled = (res.get("output_contract") or {}).get("filled") or {}
    ok = (r.returncode == 0 and res.get("status") == "success"
          and "polished_text" in filled and "change_log" in filled
          and (WORK / "out" / "changes.tsv").exists())
    print(f"{'PASS' if ok else 'FAIL'}  render + contract fill         status={res.get('status')} "
          f"filled={sorted(filled)}")
    if not ok:
        failures.append("render")

    # ---- 6. missing input is reported, not invented -------------------------
    empty = WORK / "empty"
    empty.mkdir()
    (empty / "case.json").write_text('{"case_id": "nothing"}', encoding="utf-8")
    r = run("prepare", "--case", str(empty / "case.json"), "--work", str(empty / "w"))
    ok = r.returncode == 2 and (empty / "w" / "BLOCKED.json").exists()
    print(f"{'PASS' if ok else 'FAIL'}  missing input reported         exit={r.returncode}")
    if not ok:
        failures.append("missing input")

    # ---- 7. explicit target language changes the language gate ---------------
    zh = WORK / "zh"
    zh.mkdir()
    (zh / "draft.md").write_text(
        "稀疏注意力已被用于扩展小语言模型的上下文窗口（Smith 等，2020）。"
        "我们的结果表明该方法可能降低长上下文推理的成本。\n", encoding="utf-8")
    (zh / "task.md").write_text("把这份摘要润色并译成英文，保留引用与结论强度。\n",
                                encoding="utf-8")
    (zh / "case.json").write_text(json.dumps({
        "case_id": "robustness-zh", "paper": "draft.md", "target_language": "en",
    }, ensure_ascii=False), encoding="utf-8")
    r = run("prepare", "--case", str(zh / "case.json"), "--work", str(zh / "w"))
    seg = json.loads((zh / "w" / "segments.json").read_text(encoding="utf-8"))
    detected = seg.get("target_lang")
    r = run("pack", "--work", str(zh / "w"))
    specs = sorted((zh / "w" / "batches").glob("batch_*.json"))
    (zh / "w" / "edits").mkdir(exist_ok=True)
    for b in specs:
        spec = json.loads(b.read_text(encoding="utf-8"))
        (zh / "w" / "edits" / b.name).write_text(json.dumps({
            "batch": spec["batch"],
            "items": [{"sid": i["sid"], "revised": i["src"], "edits": []} for i in spec["items"]],
        }, ensure_ascii=False), encoding="utf-8")
    r = run("check", "--work", str(zh / "w"))
    report = json.loads((zh / "w" / "qa_report.json").read_text(encoding="utf-8"))
    ok = detected == "en" and r.returncode == 1 and "language_target" in report["failed_gates"]
    print(f"{'PASS' if ok else 'FAIL'}  target-language mode enforced   detected={detected} "
          f"failed={report.get('failed_gates')}")
    if not ok:
        failures.append("target language")

    # ---- 8. compact answer format (types + reason) converges ----------------
    ex = ROOT / "examples" / "mini_case"
    comp = WORK / "compact"
    comp.mkdir()
    for name in ("case.json", "task.md", "paper.txt"):
        shutil.copy(ex / name, comp / name)
    run("prepare", "--case", str(comp / "case.json"), "--work", str(comp / "w"))
    run("pack", "--work", str(comp / "w"))
    base_items = json.loads((ex / "example_edits.json").read_text(encoding="utf-8"))["items"]
    compact = []
    for it in base_items:
        types = [e["type"] for e in it.get("edits") or []]
        reason = " | ".join(e.get("reason", "") for e in it.get("edits") or [])
        compact.append({"sid": it["sid"], "revised": it["revised"],
                        "types": types, "reason": reason or "no change required"})
    (comp / "w" / "edits").mkdir(exist_ok=True)
    (comp / "w" / "edits" / "batch_001.json").write_text(
        json.dumps({"batch": 1, "items": compact}, ensure_ascii=False), encoding="utf-8")
    r = run("check", "--work", str(comp / "w"))
    rep = json.loads((comp / "w" / "qa_report.json").read_text(encoding="utf-8"))
    ok = r.returncode == 0 and rep["passed"] and rep.get("compact_derived", 0) >= 1
    print(f"{'PASS' if ok else 'FAIL'}  compact answer format          exit={r.returncode} "
          f"derived={rep.get('compact_derived')} failed={rep.get('failed_gates')}")
    if not ok:
        failures.append("compact format")

    # ---- 9. adopt completes an undeclared ledger ---------------------------
    adop = WORK / "adopt"
    adop.mkdir()
    for name in ("case.json", "task.md", "paper.txt"):
        shutil.copy(ex / name, adop / name)
    run("prepare", "--case", str(adop / "case.json"), "--work", str(adop / "w"))
    run("pack", "--work", str(adop / "w"))
    bare = [{"sid": it["sid"], "revised": it["revised"]} for it in base_items]
    (adop / "w" / "edits").mkdir(exist_ok=True)
    (adop / "w" / "edits" / "batch_001.json").write_text(
        json.dumps({"batch": 1, "items": bare}, ensure_ascii=False), encoding="utf-8")
    before = run("check", "--work", str(adop / "w")).returncode
    adopt_rc = run("adopt", "--work", str(adop / "w")).returncode
    after = run("check", "--work", str(adop / "w")).returncode
    rep2 = json.loads((adop / "w" / "qa_report.json").read_text(encoding="utf-8"))
    ok = before == 1 and adopt_rc == 0 and after == 0 and rep2["passed"]
    print(f"{'PASS' if ok else 'FAIL'}  adopt repairs ledger           before={before} "
          f"adopt={adopt_rc} after={after}")
    if not ok:
        failures.append("adopt")

    # ---- 10. finalize produces artefacts in one command --------------------
    fin = WORK / "finalize"
    fin.mkdir()
    for name in ("case.json", "task.md", "paper.txt"):
        shutil.copy(ex / name, fin / name)
    run("prepare", "--case", str(fin / "case.json"), "--work", str(fin / "w"))
    run("pack", "--work", str(fin / "w"))
    (fin / "w" / "edits").mkdir(exist_ok=True)
    (fin / "w" / "edits" / "batch_001.json").write_text(
        json.dumps({"batch": 1, "items": bare}, ensure_ascii=False), encoding="utf-8")
    r = run("finalize", "--work", str(fin / "w"), "--out", str(fin / "out"))
    res_path = fin / "out" / "result.json"
    rep_path = fin / "out" / "REPORT.md"
    ok = (r.returncode == 0 and res_path.exists() and rep_path.exists()
          and (fin / "out" / "changes.tsv").exists())
    status = json.loads(res_path.read_text(encoding="utf-8")).get("status") if res_path.exists() else None
    report_text = rep_path.read_text(encoding="utf-8") if rep_path.exists() else ""
    ok = ok and "逐句修改说明" in report_text and "润色后全文" in report_text
    print(f"{'PASS' if ok else 'FAIL'}  finalize one-shot              exit={r.returncode} "
          f"status={status} report={rep_path.exists()}")
    if not ok:
        failures.append("finalize")

    # ---- 11. LaTeX manuscript is a supported input -------------------------
    tex = WORK / "tex"
    tex.mkdir()
    (tex / "manuscript.tex").write_text(
        r"""\documentclass{article}
\usepackage{amsmath}
% comment must be stripped
\begin{document}
\section{Introduction}
Sparse attention extends the context window \cite{smith2020}. Prior work show that retrieval quality degrade once the context exceeds the training length.

\section{Method}
We model the score as $s(x)=\sum_i w_i \phi_i(x)$ and optimise it by gradient descent, as in Eq.~\eqref{eq:main}.

\begin{equation}
\mathcal{L} = \sum_{i=1}^{N} \log\left(1+e^{-y_i f(x_i)}\right)
\label{eq:main}
\end{equation}

我们的结果表明该方法可能降低推理成本。
\end{document}
""", encoding="utf-8")
    (tex / "case.json").write_text(json.dumps({
        "case_id": "tex-case", "paper": "manuscript.tex"}, ensure_ascii=False), encoding="utf-8")
    r = run("prepare", "--case", str(tex / "case.json"), "--work", str(tex / "w"))
    seg = json.loads((tex / "w" / "segments.json").read_text(encoding="utf-8"))
    sents = seg["sentences"]
    kinds = {s["kind"] for s in sents}
    locked = [s for s in sents if not s["editable"]]
    joined = " ".join(s["src"] for s in sents)
    ok = (r.returncode == 0 and len(sents) >= 6 and "heading" in kinds
          and locked and "\\cite{smith2020}" in joined and "comment must be stripped" not in joined)
    print(f"{'PASS' if ok else 'FAIL'}  latex manuscript               exit={r.returncode} "
          f"sentences={len(sents)} kinds={sorted(kinds)} locked={len(locked)}")
    if not ok:
        failures.append("latex")

    # ---- 12. DOCX readable without python-docx -----------------------------
    try:
        from docx import Document
        doc = Document()
        doc.add_paragraph("Related work show that results was inconsistent.")
        doc.add_paragraph("We  evaluate on 12,000 passages.")
        dx = WORK / "sample.docx"
        doc.save(str(dx))
        sys.path.insert(0, str(ROOT / "scripts"))
        from pllib import ingest
        pages, meta = ingest._load_docx_xml(dx)
        texts = [b["text"] for b in pages[0]["blocks"]] if pages else []
        ok = meta is not None and meta.get("engine") == "docx-xml" and len(texts) == 2 \
            and "inconsistent" in texts[0]
        print(f"{'PASS' if ok else 'FAIL'}  docx without python-docx      engine="
              f"{meta.get('engine') if meta else None} blocks={len(texts)}")
        if not ok:
            failures.append("docx-xml")
    except ImportError:
        print("SKIP  docx without python-docx      (python-docx absent, cannot build fixture)")

    print()
    print("all robustness checks passed" if not failures
          else f"{len(failures)} failure(s): {failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
