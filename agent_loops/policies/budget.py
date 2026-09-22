"""
Stop-condition policy, pulled out of the agent loop so it has one job and
can be unit-tested / swapped without touching agent_reviewer.py (Single
Responsibility + Open/Closed -- e.g. add a "no-progress" detector later
by writing a new policy class with the same `should_stop` signature).
"""

from __future__ import annotations
from abc import ABC, abstractmethod


class BudgetPolicy(ABC):
    @abstractmethod
    def should_stop(self, step: int, cost_usd: float) -> tuple[bool, str]:
        """Return (True, reason) if the run should stop now."""


class StepAndCostBudget(BudgetPolicy):
    """The two budgets the brief calls out explicitly: a step cap and a
    cost cap."""

    def __init__(self, max_steps: int = 8, max_cost_usd: float = 0.50):
        self._max_steps = max_steps
        self._max_cost_usd = max_cost_usd

    def should_stop(self, step: int, cost_usd: float) -> tuple[bool, str]:
        if cost_usd >= self._max_cost_usd:
            return True, "max_cost"
        if step > self._max_steps:
            return True, "max_steps"
        return False, ""

    @property
    def max_steps(self) -> int:
        return self._max_steps
