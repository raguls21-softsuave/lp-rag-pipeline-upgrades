"""
The interface both the agentic and fixed-sequence reviewers implement.
Anything that consumes a reviewer (the race harness, the trajectory
evaluator) depends on this abstraction, never on AgentReviewer or
FixedReviewer directly -- either can be substituted for the other
wherever a ContractReviewer is expected (Liskov Substitution), and a
third reviewer strategy (e.g. a hybrid) can be added later without
changing eval code (Open/Closed).
"""

from __future__ import annotations
from abc import ABC, abstractmethod

from domain.models import RunResult


class ContractReviewer(ABC):
    @abstractmethod
    def run(self, contract_id: str, contract_text: str, verbose: bool = False) -> RunResult: ...
