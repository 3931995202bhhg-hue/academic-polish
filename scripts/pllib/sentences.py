"""Sentence-level segmentation with stable ids.

Every downstream artifact (batch files, edit ledger, QA report, polished text) is keyed
by a sentence id `s0001`. The id depends only on the source document, never on the
editing, so a reviewer can hold the original and the revision side by side and check any
single row without re-deriving anything.

Two deliberate choices:
  * Non-prose blocks (reference entries, display equations) are emitted as sentences with
    `locked: true`. They stay in the polished document verbatim; the editor must not touch
    them, and the ledger treats them as out of scope rather than silently dropping them.
  * Sentence splitting is punctuation-driven but respects abbreviations, decimals and
    protected math spans, because "Fig. 3" and "0.05" are the two things that break a
    naive splitter and produce phantom sentence merges in the diff.
"""
from __future__ import annotations

import re

CJK_CHAR = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

# Words whose trailing period is not a sentence end.
ABBREV = {
    "al", "e.g", "i.e", "fig", "figs", "eq", "eqs", "ref", "refs", "sec", "secs",
    "tab", "tabs", "no", "nos", "vs", "approx", "ca", "cf", "resp", "etc", "dr",
    "prof", "inc", "ltd", "co", "corp", "univ", "dept", "est", "min", "max",
    "avg", "std", "vol", "vols", "pp", "p", "ch", "chap", "suppl", "supp", "am",
    "pm", "st", "mt", "mr", "mrs", "ms", "jr", "sr", "phd", "es", "ed", "eds",
    "w.r.t", "s.t", "viz", "sc", "bio", "chem", "phys", "med", "eng",
}

# Math is opaque to a sentence splitter; a period inside $...$ is not a sentence end.
PROTECT_RX = [
    re.compile(r"\$\$[\s\S]{1,4000}?\$\$"),
    re.compile(r"\$[^$\n]{1,400}?\$"),
    re.compile(r"\\\([\s\S]{1,400}?\\\)"),
    re.compile(r"\\\[[\s\S]{1,800}?\\\]"),
    re.compile(r"\\begin\{(equation|align|eqnarray|array)\*?\}[\s\S]{1,4000}?\\end\{\1\*?\}"),
    re.compile(r"@@[A-Z]+[0-9]+@@"),
]

CLOSERS = "”’）】\"')]}"


def protected_spans(text: str) -> list:
    spans = []
    for rx in PROTECT_RX:
        for m in rx.finditer(text):
            spans.append((m.start(), m.end()))
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def _inside(spans, i: int) -> bool:
    for a, b in spans:
        if a <= i < b:
            return True
        if a > i:
            break
    return False


def _period_is_abbrev(text: str, i: int) -> bool:
    """True when the '.' at i closes an abbreviation, a decimal or a numbered list item."""
    prev = text[i - 1] if i > 0 else ""
    nxt = text[i + 1] if i + 1 < len(text) else ""
    if prev.isdigit() and nxt.isdigit():
        return True                      # 0.05
    if prev.isdigit() and nxt == "%":
        return True
    # trailing token, including dotted forms like "e.g" / "U.S"
    m = re.search(r"([A-Za-z][A-Za-z.]*)$", text[:i])
    if m:
        tok = m.group(1).lower().rstrip(".")
        if tok in ABBREV:
            return True
        if len(tok) == 1 and m.group(1).isupper():
            return True                  # initials: "J. Smith"
        if re.fullmatch(r"(?:[A-Z]\.)+[A-Z]?", m.group(1)):
            return True                  # U.S.A.
    return False


def split_sentences(text: str) -> list:
    """-> [(start, end)] covering the whole string, no gaps."""
    if not text:
        return []
    spans = protected_spans(text)
    n = len(text)
    out, start, i = [], 0, 0
    while i < n:
        ch = text[i]
        terminator = ch in "。！？" or (ch in ".!?" and not _inside(spans, i))
        if not terminator:
            i += 1
            continue
        if ch == "." and _period_is_abbrev(text, i):
            i += 1
            continue
        j = i + 1
        while j < n and text[j] in CLOSERS:
            j += 1
        nxt = text[j] if j < n else ""
        # A terminator only ends a sentence at a real boundary; "3.5" or "Fig.3" must not.
        if nxt == "" or nxt.isspace() or CJK_CHAR.match(nxt) or nxt in "（【「『":
            chunk = text[start:j]
            if chunk.strip():
                out.append((start, j))
            start, i = j, j
            continue
        i += 1
    if start < n:
        tail = text[start:n]
        if tail.strip():
            out.append((start, n))
    return out


LOCKED_KINDS = {"reference", "equation"}


def build_sentences(paragraphs: list) -> dict:
    """Paragraph list (from segment.build_paragraphs) -> flat sentence list.

    Headings are kept whole: they are short, they carry no sentence-final punctuation, and
    splitting them would destroy the section map that the section-wise report relies on.
    """
    sentences = []
    for p in paragraphs:
        src = p.get("src") or ""
        base = {
            "pid": p["pid"],
            "section": p.get("section") or "",
            "kind": p.get("kind") or "body",
            "page_start": p.get("page_start"),
            "page_end": p.get("page_end"),
            "page": p.get("page_start"),
            "bbox": p.get("bbox"),
            "continued_from": p.get("continued_from"),
        }
        locked = (p.get("kind") in LOCKED_KINDS) or (p.get("translate") is False
                                                     and p.get("kind") in LOCKED_KINDS)
        if p.get("kind") == "heading":
            offsets = [(0, len(src))] if src.strip() else []
        else:
            offsets = split_sentences(src)
        for k, (a, b) in enumerate(offsets):
            piece = src[a:b].strip()
            if not piece:
                continue
            sentences.append({
                **base,
                "sid": f"s{len(sentences) + 1:04d}",
                "idx_in_para": k,
                "src": piece,
                "offset_in_para": a,
                "char_len": len(piece),
                "locked": bool(locked),
                "editable": not locked,
            })
    stats = {
        "sentences": len(sentences),
        "editable": sum(1 for s in sentences if s["editable"]),
        "locked": sum(1 for s in sentences if not s["editable"]),
        "headings": sum(1 for s in sentences if s["kind"] == "heading"),
        "sections": sorted({s["section"] for s in sentences if s["section"]}),
        "source_chars": sum(len(s["src"]) for s in sentences),
    }
    return {"sentences": sentences, "stats": stats}


def join_paragraph(sentences: list) -> str:
    """Reassemble one paragraph from its (possibly revised) sentences.

    English needs a joining space; Chinese does not. Using the terminator that ends the
    previous sentence to decide keeps the polished text byte-faithful for both.
    """
    out = ""
    for s in sentences:
        piece = s.get("revised") if s.get("revised") is not None else s["src"]
        if not piece:
            continue
        if out and not CJK_CHAR.search(out[-1:]) and not CJK_CHAR.search(piece[:1]):
            out += " "
        out += piece
    return out


def sentence_span(text: str, sent: dict) -> str:
    a = sent["offset_in_para"]
    return text[a:a + len(sent["src"])]
