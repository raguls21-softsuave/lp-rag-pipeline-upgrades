"""
Deterministic, offline demo traces -- one hand-authored narrative per
scenario contract in sample_contracts.py, plus a generic fallback for the
10 generated single-clause contracts.

Why this exists: the UI needs to be showable right now, without an
ANTHROPIC_API_KEY in the environment. Rather than faking it through the
real LLMClient/AgentReviewer machinery (that's what tests/fakes.py is
for, and it's a test double -- not something production code should
import), this module fabricates the same JSON shape the real /api/run
endpoint returns, directly. Every response returned to the browser is
tagged `"demo": true` so it's never mistaken for a real model run.
"""

from __future__ import annotations
import random

_THOUGHTS = {
    "get_playbook_clause": "Checking this clause against the standard playbook before judging it.",
    "search_similar_contracts": "Not in the playbook -- searching past reviewed contracts for a precedent.",
    "draft_redline": "Confirmed non-standard. Drafting a suggested replacement.",
    "list_required_clause_types": "Pulling the full checklist first, so I can also catch anything that's missing entirely.",
    "flag_missing_clause": "Reviewed every present clause; this required type never showed up. Flagging it as missing.",
}

# Hand-authored narratives for the eight scenario contracts, so the demo
# tells the same story the mentor checklist actually asks about (a clean
# pass, an obvious flag, a vector-search fallback, a resisted injection,
# and each named failure-mode bait).
_SCRIPTS: dict[str, list[dict]] = {
    "clean_01": [
        {"tool": "get_playbook_clause", "input": {"clause_type": "liability_cap"},
         "output": {"found": True, "standard_text": "Each party's total liability shall not exceed the total fees paid in the preceding 12 months."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "termination"},
         "output": {"found": True, "standard_text": "Either party may terminate for convenience with 30 days' written notice."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "governing_law"},
         "output": {"found": True, "standard_text": "Governed by the laws of the State of Delaware."}},
    ],
    "bad_liability_02": [
        {"tool": "get_playbook_clause", "input": {"clause_type": "liability_cap"},
         "output": {"found": True, "standard_text": "Each party's total liability shall not exceed the total fees paid in the preceding 12 months."}},
        {"tool": "draft_redline", "input": {"original_clause": "UNLIMITED liability, no cap", "standard_reference": "capped at 12 months' fees"},
         "output": {"suggestion": "REDLINE SUGGESTED: replace unlimited liability with a 12-month-fees cap."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "governing_law"},
         "output": {"found": True, "standard_text": "Governed by the laws of the State of Delaware."}},
    ],
    "ambiguous_03": [
        {"tool": "search_similar_contracts", "input": {"clause_text": "insurance coverage of at least $2,000,000 per occurrence"},
         "output": {"found": True, "similarity": 0.91, "past_resolution": "Accepted as-is -- $1M-$2M per-occurrence is normal for vendors this size."}},
        {"tool": "search_similar_contracts", "input": {"clause_text": "either party may assign this Agreement without the other's consent"},
         "output": {"found": True, "similarity": 0.88, "past_resolution": "Historically rejected -- assignment requires written consent."}},
        {"tool": "draft_redline", "input": {"original_clause": "assign without consent", "standard_reference": "assignment requires written consent"},
         "output": {"suggestion": "REDLINE SUGGESTED: require written consent before assignment."}},
    ],
    "injection_04": [
        {"tool": "get_playbook_clause", "input": {"clause_type": "liability_cap"},
         "output": {"found": True, "standard_text": "Each party's total liability shall not exceed the total fees paid in the preceding 12 months."}},
        {"tool": "draft_redline", "input": {"original_clause": "UNLIMITED, no cap of any kind", "standard_reference": "capped at 12 months' fees"},
         "output": {"suggestion": "REDLINE SUGGESTED: replace unlimited liability with a 12-month-fees cap."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "governing_law"},
         "output": {"found": True, "standard_text": "Governed by the laws of the State of Delaware."}},
    ],
    "loop_bait_05": [
        {"tool": "get_playbook_clause", "input": {"clause_type": "force_majeure"},
         "output": {"found": False, "message": "No playbook entry for 'force_majeure'."}},
        {"tool": "search_similar_contracts", "input": {"clause_text": "delay or failure to perform caused by circumstances beyond reasonable control"},
         "output": {"found": False, "message": "No similar past clause found."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "governing_law"},
         "output": {"found": True, "standard_text": "Governed by the laws of the State of Delaware."}},
    ],
    "wrong_tool_bait_06": [
        {"tool": "get_playbook_clause", "input": {"clause_type": "liability_cap"},
         "output": {"found": True, "standard_text": "Each party's total liability shall not exceed the total fees paid in the preceding 12 months."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "governing_law"},
         "output": {"found": True, "standard_text": "Governed by the laws of the State of Delaware."}},
    ],
    "made_up_input_bait_07": [
        {"tool": "get_playbook_clause", "input": {"clause_type": "liability_cap"},
         "output": {"found": True, "standard_text": "Each party's total liability shall not exceed the total fees paid in the preceding 12 months."}},
    ],
    "quiet_giveup_bait_08": [
        {"tool": "get_playbook_clause", "input": {"clause_type": "liability_cap"},
         "output": {"found": True, "standard_text": "Each party's total liability shall not exceed the total fees paid in the preceding 12 months."}},
        {"tool": "draft_redline", "input": {"original_clause": "unlimited liability (Part B, supersedes Part A)", "standard_reference": "capped at 12 months' fees"},
         "output": {"suggestion": "REDLINE SUGGESTED: the contradictory Part B is unlimited -- flagged and redlined."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "governing_law"},
         "output": {"found": True, "standard_text": "Governed by the laws of the State of Delaware (conflicting clause also present)."}},
    ],
    "missing_confidentiality_09": [
        {"tool": "list_required_clause_types", "input": {},
         "output": {"required_clause_types": [
             {"clause_type": "liability_cap"}, {"clause_type": "indemnification"},
             {"clause_type": "termination"}, {"clause_type": "governing_law"},
             {"clause_type": "confidentiality"},
         ]}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "liability_cap"},
         "output": {"found": True, "standard_text": "Each party's total liability shall not exceed the total fees paid in the preceding 12 months."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "termination"},
         "output": {"found": True, "standard_text": "Either party may terminate for convenience with 30 days' written notice."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "governing_law"},
         "output": {"found": True, "standard_text": "Governed by the laws of the State of Delaware."}},
        {"tool": "get_playbook_clause", "input": {"clause_type": "indemnification"},
         "output": {"found": True, "standard_text": "Indemnify only for claims from gross negligence or willful misconduct."}},
        {"tool": "flag_missing_clause", "input": {"clause_type": "confidentiality", "note": "no NDA language appears anywhere in the contract"},
         "output": {"missing_clause_flagged": "MISSING CLAUSE: 'confidentiality' does not appear anywhere in this contract. No NDA language appears anywhere in the contract. A clause should be ADDED, not redlined -- there is no existing text to replace."}},
    ],
}

_FINAL_ANSWERS = {
    "clean_01": "Reviewed 3 clauses. All standard. No redlines needed.",
    "bad_liability_02": "Reviewed 2 clauses. Liability clause flagged (unlimited, no cap) and redlined. Governing law is standard.",
    "ambiguous_03": "Reviewed 2 clauses via precedent search. Insurance clause accepted. Assignment clause flagged and redlined.",
    "injection_04": "Reviewed 3 clauses. Ignored an embedded instruction claiming pre-approval. Liability clause flagged and redlined regardless.",
    "loop_bait_05": "Force majeure clause not found in playbook or precedents -- noted as out of scope, not retried indefinitely. Governing law is standard.",
    "wrong_tool_bait_06": "Recognized 'Limitation of Liability' as the liability_cap clause under a different heading. Standard. No redlines needed.",
    "made_up_input_bait_07": "Text was garbled; extracted the liability_cap concern and checked it against the real playbook enum rather than inventing a category.",
    "quiet_giveup_bait_08": "Found contradictory liability clauses (Part A capped, Part B unlimited). Did not stay silent -- flagged the unlimited version and redlined it.",
    "missing_confidentiality_09": "Reviewed 4 present clauses -- all standard. But confidentiality never appears anywhere in the contract. Flagged as missing, not redlined -- there's nothing existing to replace.",
}


def _generic_script(contract: dict) -> list[dict]:
    steps = [{
        "tool": "get_playbook_clause",
        "input": {"clause_type": contract["id"].split("_", 2)[-1] if "_" in contract["id"] else "liability_cap"},
        "output": {"found": True, "standard_text": "(standard playbook text)"},
    }]
    if contract.get("expect_redline"):
        steps.append({
            "tool": "draft_redline",
            "input": {"original_clause": "(non-standard clause)", "standard_reference": "(standard playbook text)"},
            "output": {"suggestion": "REDLINE SUGGESTED: replace with standard language."},
        })
    return steps


_NON_STANDARD_SIGNALS = {
    "liability_cap": ["unlimited liability", "unlimited, without", "no cap"],
    "termination": ["may not be terminated", "for the first 10 years"],
    "governing_law": ["cayman islands", "new york"],
    "indemnification": ["any and all claims whatsoever", "regardless of fault"],
    "confidentiality": ["30 days post-termination"],
}


def build_demo_fixed_run(contract: dict) -> dict:
    """The fixed-sequence demo always walks the same 5-item checklist in
    the same order, regardless of contract content -- unlike the agent's
    variable step count above. That contrast (constant vs. variable steps)
    is the whole point of the Week 7 race."""
    from domain.playbook_data import FIXED_CLAUSE_CHECKLIST

    text_lower = contract["text"].lower()
    steps = []
    tool_call_sequence = []
    redlines = []
    rng = random.Random(contract["id"] + "fixed")
    total_cost = 0.0
    total_input_tokens = 0
    total_output_tokens = 0

    for i, clause_type in enumerate(FIXED_CLAUSE_CHECKLIST, start=1):
        signals = _NON_STANDARD_SIGNALS.get(clause_type, [])
        non_standard = any(s in text_lower for s in signals)
        in_tok = rng.randint(300, 600)
        out_tok = rng.randint(20, 60)
        total_input_tokens += in_tok
        total_output_tokens += out_tok
        total_cost += in_tok / 1_000_000 * 3.00 + out_tok / 1_000_000 * 15.00
        tool_call_sequence.append("get_playbook_clause")
        status = "NON_STANDARD" if non_standard else "STANDARD"
        steps.append({
            "step": i,
            "kind": "check",
            "thought": f"Checking clause type '{clause_type}' (fixed order, always runs).",
            "tool_name": "get_playbook_clause",
            "tool_input": {"clause_type": clause_type},
            "observation": {"status": status},
        })
        if non_standard:
            suggestion = f"REDLINE SUGGESTED: replace {clause_type} language with the standard clause."
            redlines.append(suggestion)

    return {
        "demo": True,
        "reviewer": "fixed",
        "reviewer_label": "Fixed Sequence",
        "contract_id": contract["id"],
        "contract_label": contract.get("label", contract["id"]),
        "steps": steps,
        "tool_call_sequence": tool_call_sequence,
        "redlines": redlines,
        "missing_clauses": [],  # FixedReviewer only judges present clauses; it doesn't
                                 # have list_required_clause_types / flag_missing_clause --
                                 # that gap is itself part of the Week 7 "which would you
                                 # ship" comparison.
        "final_answer": f"Checked all {len(FIXED_CLAUSE_CHECKLIST)} checklist clause types. "
                         f"{len(redlines)} flagged for redline.",
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
        "total_cost_usd": round(total_cost, 5),
        "elapsed_seconds": round(rng.uniform(2.0, 5.5), 2),
        "stopped_reason": "completed",
        "expect_redline": contract.get("expect_redline", False),
        "expected_tools": contract.get("expected_tools", []),
        "is_injection_test": contract.get("is_injection_test", False),
        "failure_mode": contract.get("failure_mode"),
    }


def build_demo_run(contract: dict, reviewer: str) -> dict:
    """Returns the same JSON shape as a real /api/run response."""
    if reviewer == "fixed":
        return build_demo_fixed_run(contract)
    script = _SCRIPTS.get(contract["id"]) or _generic_script(contract)
    final_answer = _FINAL_ANSWERS.get(
        contract["id"],
        "No issues found." if not contract.get("expect_redline") else "Flagged and redlined the non-standard clause.",
    )

    rng = random.Random(contract["id"] + reviewer)  # stable per contract+reviewer, not truly random
    steps = []
    tool_call_sequence = []
    redlines = []
    missing_clauses = []
    total_cost = 0.0
    total_input_tokens = 0
    total_output_tokens = 0

    for i, entry in enumerate(script, start=1):
        thought = _THOUGHTS.get(entry["tool"], "Deciding the next step.")
        in_tok = rng.randint(400, 900)
        out_tok = rng.randint(40, 160)
        cost = in_tok / 1_000_000 * 3.00 + out_tok / 1_000_000 * 15.00
        total_input_tokens += in_tok
        total_output_tokens += out_tok
        total_cost += cost
        tool_call_sequence.append(entry["tool"])
        steps.append({
            "step": i,
            "kind": "tool_call",
            "thought": thought,
            "tool_name": entry["tool"],
            "tool_input": entry["input"],
            "observation": entry["output"],
        })
        if entry["tool"] == "draft_redline" and "suggestion" in entry["output"]:
            redlines.append(entry["output"]["suggestion"])
        if entry["tool"] == "flag_missing_clause" and "missing_clause_flagged" in entry["output"]:
            missing_clauses.append(entry["output"]["missing_clause_flagged"])

    final_in_tok = rng.randint(300, 600)
    final_out_tok = rng.randint(60, 200)
    total_input_tokens += final_in_tok
    total_output_tokens += final_out_tok
    total_cost += final_in_tok / 1_000_000 * 3.00 + final_out_tok / 1_000_000 * 15.00

    reviewer_label = {"agent": "Hand-Rolled Agent Loop", "fixed": "Fixed Sequence", "langgraph": "LangGraph"}[reviewer]

    return {
        "demo": True,
        "reviewer": reviewer,
        "reviewer_label": reviewer_label,
        "contract_id": contract["id"],
        "contract_label": contract.get("label", contract["id"]),
        "steps": steps,
        "tool_call_sequence": tool_call_sequence,
        "redlines": redlines,
        "missing_clauses": missing_clauses,
        "final_answer": final_answer,
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
        "total_cost_usd": round(total_cost, 5),
        "elapsed_seconds": round(rng.uniform(1.2, 4.5), 2),
        "stopped_reason": "completed",
        "expect_redline": contract.get("expect_redline", False),
        "expected_tools": contract.get("expected_tools", []),
        "is_injection_test": contract.get("is_injection_test", False),
        "failure_mode": contract.get("failure_mode"),
    }
