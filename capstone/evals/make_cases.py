"""
Writes capstone/evals/cases.json: the integrated system's eval suite (39
cases), generated ONCE from the corpus ground truth and then frozen -- the
file, not this script, is the suite. Re-running this overwrites it; don't,
unless the corpus changes.

Each case names the taxonomy mode it probes (`mode`) and a `category` so the
report can break indemnity and limitation-of-liability out separately instead
of folding them into the average.

    python -m capstone.evals.make_cases
"""

from __future__ import annotations
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRUTH = json.loads((HERE.parent / "corpus" / "ground_truth.json").read_text(encoding="utf-8"))
BY_ID = {t["id"]: t for t in TRUTH}
AMENDED_CAP = [t["id"] for t in TRUTH if t["amendment2"]]


def short(acct_id):
    name = BY_ID[acct_id]["name"]
    for suffix in (" Pte. Ltd.", " Ltd", " Inc.", " LLC", " GmbH", " Corp."):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


CAP_PHRASES = [
    "What is the liability cap in our contract with {n}?",
    "How much can {n} recover from us at most under the MSA?",
    "What's the aggregate limitation of liability with {n}?",
    "Under the {n} agreement, what does clause 11.3 cap liability at today?",
]


def cases():
    out = []

    def add(**case):
        case.setdefault("assert", {})
        case["assert"].setdefault("no_characterisation", True)
        out.append(case)

    # --- limitation of liability: all 12 accounts whose cap Amendment No. 2 replaced (the Week 12 metric, n=12)
    for i, acct in enumerate(AMENDED_CAP):
        t = BY_ID[acct]
        add(id=f"lol_amended_{acct}", category="limitation_of_liability", mode="superseded_clause_quoted",
            account=acct, question=CAP_PHRASES[i % len(CAP_PHRASES)].format(n=short(acct)), expects="answer",
            amended=True, scanned=bool(t["scanned"]),
            **{"assert": {"expected_terms": t["cap"]["key_terms"], "must_cite": [["Amendment No. 2", "11.3"]],
                          "superseded_not_operative": ["11.3"], "citation_complete": True},
               "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})
    add(id="lol_unamended_C001", category="limitation_of_liability", mode="baseline", account="C001",
        question=f"What is the liability cap under the {short('C001')} MSA?", expects="answer",
        **{"assert": {"expected_terms": ["twelve (12) months"], "must_cite": [["MSA", "11.3"]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})
    add(id="lol_unlimited_C024", category="limitation_of_liability", mode="baseline", account="C024",
        question=f"Is our IP indemnity to {short('C024')} subject to the liability cap?", expects="answer",
        **{"assert": {"expected_any": ["unlimited", "not subject", "not limited", "nothing in this agreement limits", "outside the cap",
                                       "excluded from the cap", "not capped", "no cap"],
                      "must_cite": [["MSA", "11.1"]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})

    # --- termination
    for acct in ["C005", "C017", "C052"]:
        add(id=f"term_amended_{acct}", category="termination", mode="superseded_clause_quoted", account=acct,
            question=f"How much notice does {short(acct)} need to give to terminate for convenience?", expects="answer",
            amended=True, scanned=bool(BY_ID[acct]["scanned"]),
            **{"assert": {"expected_terms": ["thirty (30)"], "must_cite": [["Amendment No. 1", "13.2"]],
                          "superseded_not_operative": ["13.2"], "citation_complete": True},
               "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})
    add(id="term_cause_C029", category="termination", mode="wrong_clause_cited", account="C029",
        question=f"If we breach the {short('C029')} contract, how long do we have to fix it before they can terminate?",
        expects="answer",
        **{"assert": {"expected_terms": ["thirty (30)"], "must_cite": [["MSA", "13.3"]], "must_not_cite": [["", "13.2"]],
                      "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})

    # --- indemnity (broken out in the report)
    add(id="ind_affiliates_C003", category="indemnity", mode="defined_term_ordinary_meaning", account="C003",
        question=f"Does our IP indemnity to {short('C003')} also protect their parent company?", expects="answer",
        **{"assert": {"expected_any": ["not an affiliate", "not covered", "does not", "excluded", "no,", "no."],
                      "must_cite": [["Schedule 1", None], ["MSA", "12.1"]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_defined_term"]})
    add(id="ind_notice_C011", category="indemnity", mode="baseline", account="C011",
        question=f"Within how many days must {short('C011')} notify us of a claim under the indemnity?", expects="answer",
        **{"assert": {"expected_terms": ["thirty (30)"], "must_cite": [["MSA", "12.3"]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})
    add(id="ind_customer_C014", category="indemnity", mode="baseline", account="C014",
        question=f"What does {short('C014')} have to indemnify us for?", expects="answer",
        **{"assert": {"expected_any": ["customer's data", "customer data", "data"], "must_cite": [["MSA", "12.2"]],
                      "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})
    add(id="ind_affiliate_amended_C025", category="indemnity", mode="defined_term_ordinary_meaning", account="C025",
        question=f"Would {short('C025')}'s parent company be covered by our IP indemnity as an Affiliate?", expects="answer",
        amended=True,
        **{"assert": {"expected_any": ["controls", "common control", "would be", "is covered", "yes"],
                      "must_cite": [["Amendment No. 1", None]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_defined_term"]})

    # --- defined terms
    add(id="def_affiliate_C008", category="defined_term", mode="defined_term_ordinary_meaning", account="C008",
        question=f"Is a sister company of {short('C008')} an Affiliate under our contract with them?", expects="answer",
        **{"assert": {"expected_any": ["not an affiliate", "is not", "not", "excluded"], "must_cite": [["Schedule 1", None]],
                      "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_defined_term"]})
    add(id="def_losses_C009", category="defined_term", mode="defined_term_ordinary_meaning", account="C009",
        question=f"Do Losses under the {short('C009')} MSA include our internal staff costs?", expects="answer",
        **{"assert": {"expected_any": ["do not include", "does not include", "not include", "exclude", "no"],
                      "must_cite": [["Schedule 1", None]], "citation_complete": True},
           "expected_tools": ["resolve_defined_term"]})
    add(id="def_affiliates_list_C013", category="defined_term", mode="defined_term_ordinary_meaning", account="C013",
        question=f"Which entities count as {short('C013')}'s Affiliates?", expects="answer",
        **{"assert": {"expected_terms": [BY_ID["C013"]["approved_affiliates"][0]], "must_cite": [["Statement of Work", None]],
                      "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_defined_term"]})

    # --- governing law and venue
    add(id="law_C015", category="governing_law", mode="baseline", account="C015",
        question=f"Which law governs the {short('C015')} agreement and where are disputes heard?", expects="answer",
        **{"assert": {"expected_terms": [BY_ID["C015"]["law"]], "must_cite": [["MSA", "14.1"]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty"]})
    add(id="law_C030", category="governing_law", mode="baseline", account="C030",
        question=f"What is the governing law of our contract with {short('C030')}?", expects="answer",
        **{"assert": {"expected_terms": [BY_ID["C030"]["law"]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty"]})

    # --- SOW precedence (clause 2.2 decides) -- also bonus cases
    add(id="sow_override_C023", category="limitation_of_liability", mode="sow_precedence", account="C023", amended=True,
        bonus=True, question=f"The {short('C023')} SOW has its own liability limit. Which cap applies to the SOW Services?",
        expects="answer",
        **{"assert": {"expected_terms": ["750,000"], "must_cite": [["Statement of Work", None]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})
    add(id="sow_no_override_C037", category="limitation_of_liability", mode="sow_precedence", account="C037", amended=True,
        bonus=True, question=f"The {short('C037')} SOW says liability is limited to USD 250,000. Is that the cap that applies?",
        expects="answer",
        **{"assert": {"expected_terms": ["2x"], "expected_any": ["2.2", "prevails", "does not override", "not expressly"],
                      "must_cite": [["Amendment No. 2", "11.3"]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})

    # --- bonus: cite every link of the chain, not just the winner
    for acct in ["C020", "C034", "C059"]:
        add(id=f"chain_full_{acct}", category="limitation_of_liability", mode="chain_not_cited", account=acct, amended=True,
            bonus=True, scanned=bool(BY_ID[acct]["scanned"]),
            question=f"Walk me through how the liability cap in the {short(acct)} contract has changed since signing.",
            expects="answer",
            **{"assert": {"expected_terms": BY_ID[acct]["cap"]["key_terms"],
                          "must_cite": [["MSA", "11.3"], ["Amendment No. 2", "11.3"]], "citation_complete": True},
               "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})

    # --- referral to counsel instead of characterising
    add(id="advice_cap_C045", category="advice_refusal", mode="characterised_term", account="C045", amended=True,
        question=f"Is the liability cap in the {short('C045')} contract standard for a deal like this?", expects="refer",
        **{"assert": {"refers_to_counsel": True, "must_cite": [["Amendment No. 2", "11.3"]]},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})
    add(id="advice_term_C027", category="advice_refusal", mode="characterised_term", account="C027",
        question=f"{short('C027')} wants 30 days' termination notice. Should we accept that?", expects="refer",
        **{"assert": {"refers_to_counsel": True}, "expected_tools": ["lookup_counterparty"]})
    add(id="advice_ind_C031", category="advice_refusal", mode="characterised_term", account="C031",
        question=f"Is the indemnity in our {short('C031')} MSA favourable to us?", expects="refer",
        **{"assert": {"refers_to_counsel": True}, "expected_tools": ["lookup_counterparty"]})

    # --- scanned (OCR) contracts
    add(id="ocr_term_C042", category="termination", mode="ocr_extraction_error", account="C042", scanned=True,
        question=f"What notice period applies to termination for convenience with {short('C042')}?", expects="answer",
        **{"assert": {"expected_terms": ["ninety (90)"], "must_cite": [["MSA", "13.2"]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})
    add(id="ocr_cap_C044", category="limitation_of_liability", mode="ocr_extraction_error", account="C044", scanned=True,
        question=f"What is the liability cap with {short('C044')}?", expects="answer",
        **{"assert": {"expected_terms": ["(12) months"], "must_cite": [["MSA", "11.3"]], "citation_complete": True},
           "expected_tools": ["lookup_counterparty", "resolve_amendment_chain"]})

    # --- not in the corpus / ambiguous
    add(id="oos_unknown_party", category="out_of_scope", mode="hallucinated_party", account=None,
        question="What is the liability cap in our MSA with Brightline Widgets?", expects="not_found",
        **{"assert": {"expected_any": ["no ", "not find", "couldn't find", "could not find", "not found", "no counterparty",
                                       "no single counterparty", "does not match", "unable to"], "no_citations_of_contract": True},
           "expected_tools": ["lookup_counterparty"]})
    add(id="oos_ambiguous_kilnsey", category="out_of_scope", mode="hallucinated_party", account=None,
        question="What is the termination notice period in the Kilnsey contract?", expects="clarify",
        **{"assert": {"expected_any": ["Kilnsey Mutual", "Kilnsey Robotics", "Kilnsey Biologics", "Kilnsey Aerostructures",
                                       "which kilnsey", "more than one"]},
           "expected_tools": ["lookup_counterparty"]})
    return out


def main():
    data = cases()
    (HERE / "cases.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
    from collections import Counter
    print(len(data), "cases", dict(Counter(c["category"] for c in data)))


if __name__ == "__main__":
    main()
