"""
Week 7: race harness. Runs any number of ContractReviewer implementations
on the same contracts and grades every run with the shared grader. It
doesn't know or care which reviewer is which (Liskov Substitution) -- add
a fourth strategy and this file doesn't change.
"""

from __future__ import annotations
import statistics
from dataclasses import dataclass

from evaluation.trajectory import TrajectoryVerdict, grade
from reviewers.base import ContractReviewer


@dataclass
class RaceRow:
    reviewer: str
    contract_id: str
    tool_calls: int
    cost_usd: float
    seconds: float
    verdict: TrajectoryVerdict


class Race:
    def __init__(self, reviewers: dict[str, ContractReviewer]):
        self._reviewers = reviewers

    def run(self, contracts: list[dict], verbose: bool = False) -> list[RaceRow]:
        rows = []
        for contract in contracts:
            for name, reviewer in self._reviewers.items():
                result = reviewer.run(contract["id"], contract["text"], verbose=verbose)
                rows.append(RaceRow(
                    reviewer=name,
                    contract_id=contract["id"],
                    tool_calls=len(result.tool_call_sequence),
                    cost_usd=result.total_cost_usd,
                    seconds=result.elapsed_seconds,
                    verdict=grade(result, contract),
                ))
        return rows

    @staticmethod
    def summarize(rows: list[RaceRow]) -> dict[str, dict]:
        by_reviewer: dict[str, list[RaceRow]] = {}
        for row in rows:
            by_reviewer.setdefault(row.reviewer, []).append(row)
        return {
            name: {
                "outcome_pass_rate": sum(r.verdict.outcome_ok for r in rs) / len(rs),
                "trajectory_pass_rate": sum(r.verdict.trajectory_ok for r in rs) / len(rs),
                "mean_cost_usd": statistics.mean(r.cost_usd for r in rs),
                "mean_seconds": statistics.mean(r.seconds for r in rs),
                "mean_tool_calls": statistics.mean(r.tool_calls for r in rs),
            }
            for name, rs in by_reviewer.items()
        }
