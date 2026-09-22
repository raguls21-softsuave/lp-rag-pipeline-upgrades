"""
Week 7: race harness. Takes any two ContractReviewer implementations --
it doesn't know or care whether they're AgentReviewer, FixedReviewer, or
something else entirely, as long as they satisfy the interface (Liskov
Substitution). Add a third reviewer strategy later and this file still
doesn't change.
"""

from __future__ import annotations
import statistics
from dataclasses import dataclass

from reviewers.base import ContractReviewer


@dataclass
class RaceRow:
    contract_id: str
    left_name: str
    left_steps: int
    left_cost: float
    left_time: float
    right_name: str
    right_steps: int
    right_cost: float
    right_time: float


class Race:
    def __init__(self, left: ContractReviewer, left_name: str, right: ContractReviewer, right_name: str):
        self._left, self._left_name = left, left_name
        self._right, self._right_name = right, right_name

    def run(self, contracts: list[dict], verbose: bool = False) -> list[RaceRow]:
        rows = []
        for c in contracts:
            lr = self._left.run(c["id"], c["text"], verbose=verbose)
            rr = self._right.run(c["id"], c["text"], verbose=verbose)
            rows.append(RaceRow(
                contract_id=c["id"],
                left_name=self._left_name,
                left_steps=len(lr.tool_call_sequence) or len(lr.steps),
                left_cost=lr.total_cost_usd,
                left_time=lr.elapsed_seconds,
                right_name=self._right_name,
                right_steps=len(rr.tool_call_sequence) or len(rr.steps),
                right_cost=rr.total_cost_usd,
                right_time=rr.elapsed_seconds,
            ))
        return rows

    @staticmethod
    def summarize(rows: list[RaceRow]) -> str:
        left_cost = statistics.mean(r.left_cost for r in rows)
        right_cost = statistics.mean(r.right_cost for r in rows)
        ratio = left_cost / max(right_cost, 1e-9)
        return (f"Average cost -- {rows[0].left_name}: ${left_cost:.4f}  "
                f"{rows[0].right_name}: ${right_cost:.4f}  "
                f"({rows[0].right_name} is {ratio:.1f}x cheaper on average)")
