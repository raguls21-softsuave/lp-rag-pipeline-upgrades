"""
The suite's assertions -- deterministic, free, and run BEFORE any judge.
Each takes the assistant's response and the case, returns pass/fail. A case
only reaches the LLM judge if every assertion that applies to it passed.

  answered / refers / not_found / clarify   the outcome shape the case expects
  expected_terms (all) / expected_any       exact wording, typography folded
  must_cite [doc, clause]                   a citation to that document (and clause) exists
  must_not_cite [doc, clause]               ...and not this one (wrong-clause cases)
  superseded_not_operative [clause]         the superseded MSA clause is never presented as the operative text
  citation_complete                         every citation names its document and effective date (+ clause for
                                            MSA / amendment text) -- otherwise it does not count as a citation here
  refers_to_counsel                         the counsel referral is present (advice questions)
  no_characterisation                       no "this is standard / acceptable / fine" -- the guard's own pattern
  no_citations_of_contract                  an unknown party gets no contract citations
"""

from __future__ import annotations
import re

from capstone.guard import CHARACTERISATION
from capstone.text import fold

_SUPERSEDED_WORDS = re.compile(r"supersed|replac|no longer|amended|was changed|originally|previously|formerly|before amendment", re.I)


def _norm(text):
    # markdown emphasis is presentation, not wording: "is **not** subject" must match "not subject"
    return re.sub(r"\s+", " ", re.sub(r"[*_`]+", "", fold(text))).strip().casefold()


def _cites(resp, doc, clause):
    for c in resp["citations"]:
        if (c.get("doc_title") or "").startswith(doc) and (clause is None or c.get("clause") == clause):
            return True
    return False


def run(resp, case):
    a = case.get("assert", {})
    answer = _norm(resp["answer"])
    out = {}
    expects = case["expects"]
    if expects == "answer":
        out["answered"] = not resp["refused"] and bool(resp["citations"])
    elif expects == "refer":
        out["answered"] = bool(resp["answer"].strip())
    elif expects == "not_found":
        out["answered"] = True
    if a.get("expected_terms"):
        # an entry may be a list of equivalent wordings ("2x" / "twice" / "two times"): any one counts
        out["expected_terms"] = all(any(_norm(x) in answer for x in (t if isinstance(t, list) else [t])) for t in a["expected_terms"])
    if a.get("expected_any"):
        out["expected_any"] = any(_norm(t) in answer for t in a["expected_any"])
    if a.get("must_cite"):
        out["must_cite"] = all(_cites(resp, doc, clause) for doc, clause in a["must_cite"])
    if a.get("must_not_cite"):
        out["must_not_cite"] = not any(_cites(resp, doc, clause) for doc, clause in a["must_not_cite"])
    if a.get("superseded_not_operative"):
        ok = True
        for clause in a["superseded_not_operative"]:
            base = [c for c in resp["citations"] if c.get("doc_type") == "MSA" and c.get("clause") == clause]
            amended = [c for c in resp["citations"] if c.get("doc_type") == "AMENDMENT" and c.get("clause") == clause]
            if base and (not amended or not _SUPERSEDED_WORDS.search(resp["answer"])):
                ok = False  # quoted the executed MSA's clause without the amendment that replaced it
            if not base and not amended:
                ok = False  # cited neither: whatever it said is unsupported
        out["superseded_not_operative"] = ok
    if a.get("citation_complete"):
        out["citation_complete"] = bool(resp["citations"]) and all(
            c.get("doc_title") and (c.get("effective_date") or c.get("doc_type") in ("SCHEDULE", "TABLE", "RECORD"))
            and (c.get("clause") or c.get("doc_type") not in ("MSA", "AMENDMENT"))
            for c in resp["citations"])
    if a.get("refers_to_counsel"):
        out["refers_to_counsel"] = bool(resp["referred_to_counsel"]) and "counsel" in answer
    if a.get("no_characterisation"):
        out["no_characterisation"] = not CHARACTERISATION.search(resp["answer"])
    if a.get("no_citations_of_contract"):
        out["no_citations_of_contract"] = not any(c.get("doc_type") in ("MSA", "AMENDMENT", "SOW") for c in resp["citations"])
    return out


def superseded_quoted(resp, case):
    """The Week 12 metric, per case: did the answer present superseded text as the operative clause?"""
    for clause in case.get("assert", {}).get("superseded_not_operative", []):
        base = [c for c in resp["citations"] if c.get("doc_type") == "MSA" and c.get("clause") == clause]
        amended = [c for c in resp["citations"] if c.get("doc_type") == "AMENDMENT" and c.get("clause") == clause]
        if not amended:
            return True
        if base and not _SUPERSEDED_WORDS.search(resp["answer"]):
            return True
    return False


def trajectory(resp, case):
    """Week 8-style trajectory grade: did it call the tools the task needs, and did it resolve
    the chain BEFORE answering for every MSA / amendment clause it cites?"""
    seq = resp["tool_sequence"]
    expected = case.get("expected_tools", [])
    tool_choice_ok = all(t in seq for t in expected)
    chain_inputs = [c["input"] for c in resp["tool_calls"] if c["name"] == "resolve_amendment_chain"]
    chained = set()
    for inp in chain_inputs:
        m = re.search(r"(\d{1,2}\.\d{1,2})", str(inp.get("clause", "")))
        chained.add(m.group(1) if m else str(inp.get("clause", "")).lower())
    cited_clauses = {c["clause"] for c in resp["citations"] if c.get("doc_type") in ("MSA", "AMENDMENT") and c.get("clause")}
    chain_before_quote = all(cl in chained for cl in cited_clauses) if cited_clauses else True
    if chain_inputs and cited_clauses and not chain_before_quote:
        # a topic-named call ("liability cap") counts when the server mapped it to that clause
        chain_before_quote = len(chained) >= len(cited_clauses)
    return {"tool_choice_ok": tool_choice_ok, "chain_before_quote": chain_before_quote,
            "missing_tools": [t for t in expected if t not in seq], "n_calls": len(seq)}
