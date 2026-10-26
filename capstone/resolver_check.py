"""
Offline check of the knowledge layer against the corpus ground truth -- no
model call, so it costs nothing and runs in CI. For every one of the 60
accounts: does resolve_chain() put the right document in force for clause
11.3 (liability cap) and clause 13.2 (termination for convenience), and does
resolve_term("Affiliate") return the amended definition where there is one?

A miss here is a tool bug, not a model bug: the agent cannot cite the right
clause if the resolver hands it the wrong one. Misses on scanned documents
are the OCR x resolver interaction the capstone taxonomy calls out.

    python -m capstone.resolver_check
"""

from __future__ import annotations
import json
from pathlib import Path

from capstone.knowledge import Knowledge

TRUTH = Path(__file__).resolve().parent / "corpus" / "ground_truth.json"
REPORT = Path(__file__).resolve().parent / "reports" / "resolver_check.json"


def main():
    k = Knowledge()
    truth = json.loads(TRUTH.read_text(encoding="utf-8"))
    rows, misses = [], []
    for t in truth:
        cap = k.resolve_chain(t["id"], "11.3")
        term = k.resolve_chain(t["id"], "termination for convenience")
        aff = k.resolve_term("Affiliate", t["id"])
        got_cap = (cap.get("in_force") or {}).get("doc_title")
        want_cap = "Amendment No. 2" if t["amendment2"] else t["msa_id"]
        cap_ok = bool(got_cap) and (got_cap == want_cap if t["amendment2"] else got_cap.startswith("MSA"))
        cap_text = next((c["text"] for c in cap.get("chain", []) if c["status"] == "in_force"), "")
        cap_terms_ok = all(term_.lower() in cap_text.lower() for term_ in t["cap"]["key_terms"])
        got_term = (term.get("in_force") or {}).get("doc_title")
        term_ok = bool(got_term) and (got_term == "Amendment No. 1" if t["amendment1"] == "termination" else got_term.startswith("MSA"))
        term_text = next((c["text"] for c in term.get("chain", []) if c["status"] == "in_force"), "")
        days_ok = f"({t['termination_convenience']['days']})" in term_text
        aff_in_force = next((c for c in aff.get("chain", []) if c["status"] == "in_force"), {})
        aff_ok = (aff_in_force.get("doc_title") == "Amendment No. 1") == (t["amendment1"] == "affiliate")
        row = {"account": t["id"], "scanned": t["scanned"], "amendment1": t["amendment1"], "amendment2": t["amendment2"],
               "cap_doc_ok": cap_ok, "cap_text_ok": cap_terms_ok, "termination_doc_ok": term_ok, "termination_days_ok": days_ok,
               "affiliate_ok": aff_ok, "warnings": cap.get("warnings", []) + term.get("warnings", [])}
        rows.append(row)
        if not all([cap_ok, cap_terms_ok, term_ok, days_ok, aff_ok]):
            misses.append(row)
    n = len(rows)
    summary = {key: sum(r[key] for r in rows) for key in ("cap_doc_ok", "cap_text_ok", "termination_doc_ok", "termination_days_ok", "affiliate_ok")}
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps({"n": n, "summary": summary, "misses": misses, "rows": rows}, indent=1), encoding="utf-8")
    print(f"Resolver check: {n} accounts, offline, against capstone/corpus/ground_truth.json")
    for key, value in summary.items():
        print(f"{key:22} {value}/{n}")
    doc_level = all(summary[k] == n for k in ("cap_doc_ok", "termination_doc_ok", "termination_days_ok", "affiliate_ok"))
    ocr_only = all(m["scanned"] and set(k for k, v in m.items() if v is False) == {"cap_text_ok"} for m in misses)
    print("VERDICT:", "OK -- every account resolves to the right document" + (
        "; the cap_text misses are OCR misspellings inside quoted text of scanned MSAs (known limit, taxonomy M3)" if misses and ocr_only else "")
          if doc_level and (not misses or ocr_only) else "REGRESSION -- a document-level resolution is wrong; see MISS lines")
    for miss in misses:
        print("MISS", miss["account"], "scanned:", miss["scanned"], {k: v for k, v in miss.items() if v is False}, miss["warnings"][:2])


if __name__ == "__main__":
    main()
