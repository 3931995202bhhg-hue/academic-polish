"""Term governance: build one glossary for the whole document, then enforce it everywhere.

The failure this module targets is *drift*, not missing vocabulary. A model that polishes
section by section keeps its own memory of what a term is called; by the Methods section
"cell viability" has become "cellular viability" and "machine learning" has become
"Machine-Learning". Neither is a grammar error, both are real defects, and neither is
visible without a document-wide table.

So the table is built once from the complete text, locked, and re-scanned against every
sentence after editing. Three rules are enforced mechanically:

  1. locked canonical  — if the document uses the canonical form, the revision must too;
  2. variant unification — a listed alternate surface form may not survive editing;
  3. abbreviation policy — an acronym is expanded once, at first use, and then used bare.

Chinese and English are both handled; the seeds are domain tables, not translations.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

from .lexicon import CJK_RE, detect_lang

STOP_EN = {
    "the", "a", "an", "of", "and", "or", "for", "in", "on", "at", "to", "with", "by",
    "from", "as", "is", "are", "was", "were", "be", "been", "being", "this", "that",
    "these", "those", "we", "our", "it", "its", "their", "they", "which", "such",
    "has", "have", "had", "can", "may", "not", "also", "than", "then", "there",
    "however", "thus", "more", "most", "both", "all", "some", "into", "using", "used",
    "use", "here", "do", "does", "did", "one", "two", "three", "results", "study",
}
STOP_ZH = {"的", "了", "是", "在", "和", "与", "对", "为", "中", "上", "下", "我们",
           "本文", "可以", "进行", "通过", "以及", "因此", "但是", "如果", "这个",
           "一种", "具有", "不同", "相关", "研究", "结果", "方法"}

WORD = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[-'][A-Za-z0-9]+)*")
ACRONYM = re.compile(r"\b([A-Z][A-Z0-9]{1,7})s?\b")
ZH_RUN = re.compile(r"[\u4e00-\u9fff]{2,}")

# "full name (ABC)" / "全称（ABC）" — expansion at first use.
DEF_RX = re.compile(
    r"([A-Za-z][A-Za-z0-9\-]*(?:\s+[A-Za-z0-9\-]+){0,6})\s*[（(]\s*([A-Z][A-Z0-9]{1,7})s?\s*[)）]"
)

SEED_COLUMNS = ("canonical", "alts", "lang", "domain", "note")


def read_tsv(path) -> list:
    rows = []
    p = Path(path)
    if not p.exists():
        return rows
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [x.strip() for x in line.split("\t")]
        if len(parts) >= 2 and parts[0]:
            rows.append(parts)
    return rows


def write_tsv(path, rows, header=("canonical", "alts", "lang", "domain", "source",
                                  "locked", "count", "first_sid", "note")) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = ["\t".join(header)]
    for r in rows:
        lines.append("\t".join(str(r.get(c, "")) for c in header))
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_seed(paths: list) -> list:
    """Seed rows: canonical, alts (';'-separated), lang, domain, note."""
    out = []
    for path in paths:
        for parts in read_tsv(path):
            while len(parts) < 5:
                parts.append("")
            canonical, alts, lang, domain, note = parts[:5]
            if not canonical:
                continue
            out.append({
                "canonical": canonical,
                "alts": [a for a in (x.strip() for x in alts.split(";")) if a],
                "lang": lang or detect_lang(canonical),
                "domain": domain,
                "note": note,
                "source": "seed",
                "locked": 1,
            })
    return out


def _ngrams(text: str, lang: str, max_n: int = 3) -> Counter:
    """Candidate surface forms with their frequency."""
    c = Counter()
    if lang in ("en", "mixed"):
        toks = WORD.findall(text)
        for n in (1, 2, 3):
            for i in range(len(toks) - n + 1):
                gram = toks[i:i + n]
                low = [g.lower() for g in gram]
                if low[0] in STOP_EN or low[-1] in STOP_EN:
                    continue
                if all(g in STOP_EN for g in low):
                    continue
                phrase = " ".join(gram)
                if len(phrase) < 4:
                    continue
                c[phrase] += 1
    if lang in ("zh", "mixed"):
        for run in ZH_RUN.findall(text):
            for n in (2, 3, 4, 5):
                for i in range(len(run) - n + 1):
                    g = run[i:i + n]
                    if g in STOP_ZH or g[0] in STOP_ZH or g[-1] in STOP_ZH:
                        continue
                    c[g] += 1
    return c


def _key(surface: str) -> str:
    """Normalisation used to decide that two surface forms are the same concept."""
    k = surface.lower().replace("-", " ").replace("_", " ")
    k = re.sub(r"\s+", " ", k).strip()
    return k


def extract_candidates(sentences: list, min_count: int = 2, limit: int = 80) -> list:
    counts = Counter()
    first_sid = {}
    for s in sentences:
        if not s.get("editable"):
            continue
        for gram, n in _ngrams(s["src"], detect_lang(s["src"])).items():
            counts[gram] += n
            first_sid.setdefault(gram, s["sid"])
    # Prefer longer phrases with the same support: "cell viability" over "viability".
    keep = []
    for gram, n in counts.items():
        if n < min_count:
            continue
        if len(gram) < 4 and not CJK_RE.search(gram):
            continue
        keep.append({"surface": gram, "count": n, "first_sid": first_sid[gram],
                     "key": _key(gram)})
    keep.sort(key=lambda r: (-r["count"], -len(r["surface"])))
    return keep[:limit]


def variant_groups(candidates: list) -> list:
    """Group candidate surface forms that normalise to the same concept."""
    by_key = defaultdict(list)
    for c in candidates:
        by_key[c["key"]].append(c)
    groups = []
    for key, items in by_key.items():
        if len(items) < 2:
            continue
        surfaces = {i["surface"] for i in items}
        if len({_key(s) for s in surfaces}) != 1:
            continue
        # A group whose members differ only in case is almost always one spelling seen at
        # sentence starts ("Sparse attention ... that sparse attention ..."), not drift.
        if len({s.lower() for s in surfaces}) == 1:
            continue
        # Prefer the lowercase spelling: a term's running-text form is normally lowercase,
        # and a capitalised occurrence is usually just the sentence-initial position.
        # Ties break on count, then alphabetically, so the choice is reproducible.
        best = sorted(items, key=lambda r: (r["surface"] != r["surface"].lower(),
                                            -r["count"], r["surface"]))[0]
        cap = best["surface"][:1].upper() + best["surface"][1:]
        # Title-cased and hyphenated forms are genuine drift; "Sparse attention" at the
        # start of a sentence is not, so it never becomes a variant to fix.
        variants = sorted(s for s in surfaces
                          if s != best["surface"] and s != cap)
        if not variants:
            continue
        total = sum(i["count"] for i in items)
        if total < 2:
            continue
        groups.append({
            "key": key,
            "canonical": best["surface"],
            "variants": variants,
            "count": total,
            "first_sid": best["first_sid"],
        })
    groups.sort(key=lambda g: -g["count"])
    return groups


def abbreviation_report(sentences: list) -> dict:
    """Expand-once-at-first-use policy, checked over the whole document."""
    definitions = {}          # acronym -> {expansion, sid, order}
    order = {s["sid"]: i for i, s in enumerate(sentences)}
    violations, warnings = [], []
    first_bare = {}

    for s in sentences:
        text = s["src"]
        for m in DEF_RX.finditer(text):
            expansion, acr = m.group(1).strip(), m.group(2)
            # Reject matches where the "expansion" is just noise before the parenthesis.
            if len(expansion.split()) == 0:
                continue
            if acr in definitions:
                prev = definitions[acr]
                if _key(prev["expansion"]) != _key(expansion):
                    violations.append({"type": "abbrev_redefined", "sid": s["sid"],
                                       "abbrev": acr, "first_expansion": prev["expansion"],
                                       "later_expansion": expansion})
                else:
                    violations.append({"type": "abbrev_defined_twice", "sid": s["sid"],
                                       "abbrev": acr, "first_sid": prev["sid"]})
            else:
                definitions[acr] = {"expansion": expansion, "sid": s["sid"],
                                    "order": order[s["sid"]]}

    for s in sentences:
        bare = [m.group(1) for m in ACRONYM.finditer(s["src"])]
        for acr in bare:
            if acr not in definitions:
                continue
            if s["sid"] == definitions[acr]["sid"]:
                continue
            if order[s["sid"]] < definitions[acr]["order"]:
                violations.append({"type": "abbrev_used_before_defined", "sid": s["sid"],
                                   "abbrev": acr, "defined_at": definitions[acr]["sid"]})
            first_bare.setdefault(acr, s["sid"])

    for acr, d in definitions.items():
        if acr not in first_bare:
            warnings.append({"type": "abbrev_defined_never_reused", "sid": d["sid"],
                             "abbrev": acr})
    # Frequent bare acronyms with no definition are a style problem, not a hard error:
    # they may be standard in the field and defined in a previous section of the paper.
    unexplained = defaultdict(int)
    for s in sentences:
        for acr in ACRONYM.findall(s["src"]):
            if acr not in definitions:
                unexplained[acr] += 1
    for acr, n in unexplained.items():
        if n >= 3 and not CJK_RE.search(acr):
            warnings.append({"type": "abbrev_never_defined", "abbrev": acr,
                             "count": n, "hint": "define at first use or add to glossary"})

    return {"definitions": [{"abbrev": k, "expansion": v["expansion"], "sid": v["sid"]}
                            for k, v in sorted(definitions.items(), key=lambda kv: kv[1]["order"])],
            "violations": violations, "warnings": warnings}


def build_glossary(sentences: list, seeds: list, extra: list = None,
                   top: int = 120) -> list:
    """One table for the whole document.

    Seed rows enter only when the document actually uses the concept; otherwise every
    field's seed would swamp the table with terms that never appear.
    """
    text_all = "\n".join(s["src"] for s in sentences)
    low_all = text_all.lower()
    rows = []
    seen = set()

    def add(row):
        key = (row["canonical"], row.get("lang"))
        if key in seen:
            return
        seen.add(key)
        rows.append(row)

    for seed in (seeds or []):
        canonical = seed["canonical"]
        alts = [a for a in (seed.get("alts") or []) if a]
        canon_present = canonical.lower() in low_all
        alts_present = [a for a in alts if a.lower() in low_all]
        if not canon_present and not alts_present:
            continue
        # A seed term is only *locked* when the manuscript itself demonstrates drift,
        # i.e. it uses both the canonical form and a listed variant. Many of the variants
        # are style choices rather than errors (UK vs US spelling, hyphenation preferred by
        # a particular journal), and forcing one on an author who is internally consistent
        # would be the tool inventing a defect. With only one spelling present the row stays
        # advisory: visible in the table, not enforced.
        locked = 1 if (canon_present and alts_present) else 0
        present = ([canonical] if canon_present else []) + alts_present
        count = sum(low_all.count(f.lower()) for f in present)
        first = next((s["sid"] for s in sentences
                      if any(f.lower() in s["src"].lower() for f in present)), "")
        add({**seed, "count": count, "first_sid": first, "locked": locked,
             "variants": alts_present if canon_present else [],
             "note": (seed.get("note") or "") +
                     ("" if locked else " [advisory: only one spelling in use]")})

    for g in variant_groups(extract_candidates(sentences, min_count=1,
                                               limit=max(200, top * 4))):
        add({"canonical": g["canonical"], "alts": g["variants"],
             "lang": detect_lang(g["canonical"]), "domain": "document",
             "note": "auto-detected variant group", "source": "doc",
             "locked": 1, "count": g["count"], "first_sid": g["first_sid"],
             "variants": g["variants"]})

    for row in (extra or []):
        add({**row, "source": row.get("source", "input"), "locked": 1,
             "count": row.get("count", 0), "first_sid": row.get("first_sid", "")})

    rows.sort(key=lambda r: (r.get("source") != "seed", -int(r.get("count") or 0)))
    return rows


def _locked(row: dict) -> bool:
    """Truthiness that survives the round-trip through a TSV.

    A row read back from glossary.tsv carries `locked` as the string "0", which is truthy
    in Python. Every lock test has to go through this, or advisory rows get enforced.
    """
    v = row.get("locked")
    return str(v).strip().lower() in ("1", "true", "yes", "locked")


def check_terms(sentences: list, revised: dict, glossary: list) -> dict:
    """Re-scan every revised sentence against the whole-document table."""
    violations, drift = [], []
    locked_hits = 0
    for s in sentences:
        if not s.get("editable"):
            continue
        new = revised.get(s["sid"])
        if not new:
            continue
        src, tgt = s["src"], new
        slang = detect_lang(src)
        for row in glossary:
            if not _locked(row):
                continue
            # A row only polices text in its own language. Without this, a Chinese
            # sentence would be told to adopt an English canonical form.
            rlang = row.get("lang")
            if rlang and rlang != "mixed" and slang != "mixed" and rlang != slang:
                continue
            canonical = row["canonical"]
            alts = [a for a in (row.get("alts") or []) if a]
            if not alts:
                continue
            canon_in_src = canonical.lower() in src.lower()
            canon_in_tgt = canonical.lower() in tgt.lower()
            for alt in alts:
                # Case-sensitive here on purpose: a variant that only differs by case is
                # real drift ("Sparse Attention" mid-sentence), while the canonical form
                # legitimately appears capitalised at a sentence start and is matched
                # case-insensitively by canon_in_tgt above.
                if alt == canonical or alt not in tgt:
                    continue
                kind = "term_variant_introduced" if alt not in src else "term_variant_survived"
                violations.append({"type": kind, "sid": s["sid"], "term": canonical,
                                   "variant_used": alt,
                                   "expected": canonical,
                                   "canonical_present_in_source": canon_in_src})
                drift.append({"sid": s["sid"], "term": canonical, "variant": alt})
            if (slang == detect_lang(tgt) and canon_in_src and not canon_in_tgt
                    and canonical.lower() not in tgt.lower()):
                # Canonical disappeared; only a violation when nothing replaced it either.
                # Skipped when the revision is in another language: a translation cannot
                # contain the source-language canonical form, and that is not a defect.
                if not any(a in tgt for a in alts):
                    violations.append({"type": "locked_term_dropped", "sid": s["sid"],
                                       "term": canonical})
            if canon_in_tgt:
                locked_hits += 1
    # Deduplicate: the same term can trip several rules in one sentence.
    seen, uniq = set(), []
    for v in violations:
        k = (v["type"], v["sid"], v.get("term"), v.get("variant_used"))
        if k not in seen:
            seen.add(k)
            uniq.append(v)
    return {
        "stats": {
            "glossary_rows": len(glossary),
            "locked_rows": sum(1 for r in glossary if r.get("locked")),
            "sentences_with_locked_term": locked_hits,
            "drift_events": len(uniq),
        },
        "violations": uniq,
        "drift": drift,
    }
