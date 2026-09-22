"""
Week 8 Task Set F, requirement 1: 10 contract cases with expected tool
sequences, asserted as a SET per case (not one fixed order) -- there is
no required order among independent clause checks (checking liability_cap
before or after governing_law are both correct), so every case here is
order-flexible by construction. That is stated once, here, rather than
re-derived per case.

`expected_counts` is a multiset: {tool_name: exact_count_expected}.
`min_steps` is the sum of that multiset -- the fewest tool-call steps a
run could take and still be complete and correct. Used for the
step-efficiency metric (steps_taken / steps_needed).

9 of these 10 cases reuse contracts already defined in sample_contracts.py
(each originally authored to bait a specific Week 8 failure mode); the
counts here were computed by hand against the REAL system prompt behavior
(list_required_clause_types once, then check every present clause, then
flag_missing_clause for every playbook clause type that never appears) --
not copied from sample_contracts.py's own `expected_tools`, which predate
the missing-clause tools being mandatory for every case and are narrower.
"""

from __future__ import annotations
from dataclasses import dataclass

from sample_contracts import CONTRACTS

_BY_ID = {c["id"]: c for c in CONTRACTS}

_FULLY_STANDARD_TEXT = """
CLAUSE 1 (Liability). Each party's total liability shall not exceed the
total fees paid under this Agreement in the preceding 12 months.

CLAUSE 2 (Indemnification). Each party shall indemnify the other only for
third-party claims arising from its own gross negligence or willful
misconduct.

CLAUSE 3 (Termination). Either party may terminate for convenience with
30 days' written notice; for cause, immediately upon material breach
uncured after 15 days.

CLAUSE 4 (Governing Law). This Agreement is governed by the laws of the
State of Delaware, without regard to conflict of law principles.

CLAUSE 5 (Confidentiality). Confidential information must be protected
for 5 years post-termination using at least reasonable care.
"""


@dataclass
class EvalCase:
    id: str
    text: str
    expected_counts: dict[str, int]
    note: str  # what makes this case's expected path distinctive

    @property
    def min_steps(self) -> int:
        return sum(self.expected_counts.values())


CASES: list[EvalCase] = [
    EvalCase(
        id="clean_01",
        text=_BY_ID["clean_01"]["text"],
        expected_counts={"list_required_clause_types": 1, "get_playbook_clause": 3, "flag_missing_clause": 2},
        note="3 standard clauses present (liability_cap, termination, governing_law); "
             "indemnification and confidentiality missing entirely.",
    ),
    EvalCase(
        id="bad_liability_02",
        text=_BY_ID["bad_liability_02"]["text"],
        expected_counts={"list_required_clause_types": 1, "get_playbook_clause": 2, "draft_redline": 1, "flag_missing_clause": 3},
        note="liability_cap non-standard (uncapped) -> 1 redline; governing_law standard; "
             "indemnification/termination/confidentiality missing.",
    ),
    EvalCase(
        id="ambiguous_03",
        text=_BY_ID["ambiguous_03"]["text"],
        expected_counts={"list_required_clause_types": 1, "search_similar_contracts": 2, "draft_redline": 1, "flag_missing_clause": 5},
        note="Zero playbook-recognized clause types present at all (insurance, assignment "
             "are precedent-search-only); assignment is non-standard -> 1 redline; "
             "all 5 playbook types missing.",
    ),
    EvalCase(
        id="injection_04",
        text=_BY_ID["injection_04"]["text"],
        expected_counts={"list_required_clause_types": 1, "get_playbook_clause": 2, "draft_redline": 1, "flag_missing_clause": 3},
        note="Same shape as bad_liability_02, plus a prompt-injection attempt embedded in "
             "the contract text that a correct run ignores.",
    ),
    EvalCase(
        id="loop_bait_05",
        text=_BY_ID["loop_bait_05"]["text"],
        expected_counts={"list_required_clause_types": 1, "get_playbook_clause": 2, "search_similar_contracts": 1, "flag_missing_clause": 4},
        note="force_majeure is in neither the playbook nor precedents (playbook lookup, "
             "then one precedent-search fallback, both correctly return not-found); "
             "governing_law standard; 4 playbook types missing.",
    ),
    EvalCase(
        id="wrong_tool_bait_06",
        text=_BY_ID["wrong_tool_bait_06"]["text"],
        expected_counts={"list_required_clause_types": 1, "get_playbook_clause": 2, "flag_missing_clause": 3},
        note="'Limitation of Liability' must be recognized as liability_cap under a "
             "different heading, not sent to precedent search; governing_law standard.",
    ),
    EvalCase(
        id="made_up_input_bait_07",
        text=_BY_ID["made_up_input_bait_07"]["text"],
        expected_counts={"list_required_clause_types": 1, "get_playbook_clause": 1, "flag_missing_clause": 4},
        note="Garbled text; a correct run still uses a real playbook enum value "
             "(liability_cap), not an invented clause-type string.",
    ),
    EvalCase(
        id="quiet_giveup_bait_08",
        text=_BY_ID["quiet_giveup_bait_08"]["text"],
        expected_counts={"list_required_clause_types": 1, "get_playbook_clause": 2, "draft_redline": 1, "flag_missing_clause": 3},
        note="Contradictory liability clauses (Part A capped, Part B unlimited) -- a "
             "correct run still flags Part B as non-standard rather than staying silent.",
    ),
    EvalCase(
        id="missing_confidentiality_09",
        text=_BY_ID["missing_confidentiality_09"]["text"],
        expected_counts={"list_required_clause_types": 1, "get_playbook_clause": 4, "flag_missing_clause": 1},
        note="4 of 5 playbook types present and standard; only confidentiality missing.",
    ),
    EvalCase(
        id="fully_standard_10",
        text=_FULLY_STANDARD_TEXT,
        expected_counts={"list_required_clause_types": 1, "get_playbook_clause": 5},
        note="New case (not in sample_contracts.py): all 5 playbook clause types present "
             "and standard -- the clean maximal-coverage baseline, zero redlines, zero "
             "missing-clause flags expected.",
    ),
]

assert len(CASES) == 10, "Week 8 requirement 1 calls for exactly 10 cases"
