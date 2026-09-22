"""
Week 8: trajectory evaluation, pulled out as its own single-purpose class
so it has no knowledge of the LLM, tools, or which reviewer produced the
RunResult it's grading.
"""

from __future__ import annotations
from dataclasses import dataclass

from domain.models import RunResult

_LOOKUP_TOOLS = {"get_playbook_clause", "search_similar_contracts"}
_REDLINE_TOOL = "draft_redline"


@dataclass
class TrajectoryVerdict:
    contract_id: str
    outcome_ok: bool
    trajectory_ok: bool
    note: str
    cost_usd: float
    actual_tools: list[str]
    expected_tools: list[str]


class TrajectoryEvaluator:
    def evaluate(
        self, result: RunResult, expected_tools: list[str], expect_redline: bool
    ) -> TrajectoryVerdict:
        matched, note = self._trajectory_match(expected_tools, result.tool_call_sequence)
        redlined = "draft_redline" in result.tool_call_sequence
        outcome_ok = redlined == expect_redline
        return TrajectoryVerdict(
            contract_id=result.contract_id,
            outcome_ok=outcome_ok,
            trajectory_ok=matched,
            note=note,
            cost_usd=result.total_cost_usd,
            actual_tools=result.tool_call_sequence,
            expected_tools=expected_tools,
        )

    @staticmethod
    def _trajectory_match(expected: list[str], actual: list[str]) -> tuple[bool, str]:
        """Two checks, not one:
          1. Same multiset of tool calls as expected (coverage).
          2. Every draft_redline call is preceded by at least one lookup
             call (get_playbook_clause / search_similar_contracts) earlier
             in the sequence -- this is the specific "right answer, wrong
             path" shape called out in the Week 8 brief: a redline drafted
             without ever having looked anything up.
        Order is checked only for the lookup-before-redline relationship,
        not for the whole sequence -- the brief doesn't require a strict
        total order across different clauses, just that verification
        happens before action for each flagged clause.
        """
        missing = [t for t in expected if t not in actual]
        extra = [t for t in actual if t not in expected]
        coverage_ok = not missing and not extra

        unverified_redline = False
        seen_lookup = False
        for tool_name in actual:
            if tool_name in _LOOKUP_TOOLS:
                seen_lookup = True
            elif tool_name == _REDLINE_TOOL and not seen_lookup:
                unverified_redline = True
                break

        if coverage_ok and not unverified_redline:
            return True, "trajectory matches expected"

        notes = []
        if not coverage_ok:
            notes.append(f"missing={missing} extra={extra}")
        if unverified_redline:
            notes.append(
                "draft_redline called before any playbook/search lookup "
                "-- redline was not verified against a standard"
            )
        return False, "; ".join(notes)
