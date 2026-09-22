"""
Output validation + rate limiting for the one tool that produces
user-facing text (`draft_redline`). Pulled out as its own policy, same
shape as BudgetPolicy, so it's independently testable and swappable
(Single Responsibility, Open/Closed) -- this is the concrete fix for the
"no output validation, no tool sandboxing" gap the README used to just
name and not address.
"""

from __future__ import annotations
from abc import ABC, abstractmethod


class RedlinePolicy(ABC):
    @abstractmethod
    def check(self, suggestion: str, redlines_so_far: int) -> tuple[bool, str]:
        """Return (allowed, reason). `reason` explains a rejection, or is
        empty when allowed."""


class BoundedRedlinePolicy(RedlinePolicy):
    """
    Two independent guardrails:
      - max_redlines_per_run: least-privilege cap -- even a fully tricked
        agent can't flood a contract with unlimited redline suggestions.
      - max_suggestion_chars: output validation -- rejects a suspiciously
        oversized "suggestion" (e.g. a runaway generation, or an attempt
        to smuggle something other than a short clause replacement).
    """

    def __init__(self, max_redlines_per_run: int = 10, max_suggestion_chars: int = 2000):
        self._max_redlines_per_run = max_redlines_per_run
        self._max_suggestion_chars = max_suggestion_chars

    def check(self, suggestion: str, redlines_so_far: int) -> tuple[bool, str]:
        if redlines_so_far >= self._max_redlines_per_run:
            return False, (
                f"rejected: max_redlines_per_run ({self._max_redlines_per_run}) "
                f"reached"
            )
        if len(suggestion) > self._max_suggestion_chars:
            return False, (
                f"rejected: suggestion length {len(suggestion)} exceeds "
                f"max_suggestion_chars ({self._max_suggestion_chars})"
            )
        return True, ""
