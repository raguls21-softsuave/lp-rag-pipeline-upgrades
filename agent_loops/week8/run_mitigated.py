"""
Week 8 Task Set F, requirement 4: exactly ONE mitigation for the top
failure mode found in the "before" run -- under_flagging (5/10 cases:
the agent stops before calling flag_missing_clause for every playbook
clause type that's genuinely absent).

The mitigation: a tighter completeness instruction appended to the
system prompt -- a single change, isolated to this experiment via
AgentReviewer's existing `system_prompt` constructor parameter (already
present in reviewers/agent_reviewer.py from Week 7 -- using it needs zero
changes to that file). Nothing else about the agent, its tools, or its
budget changes between before/after.

    python -m week8.run_mitigated
"""

from __future__ import annotations
import os
import sys
from pathlib import Path

from week8.trajectory_eval import run_batch, aggregate, save, print_summary, RESULTS_DIR
from reviewers.agent_reviewer import SYSTEM_PROMPT as ORIGINAL_SYSTEM_PROMPT

_LOCK_PATH = RESULTS_DIR / ".after.lock"

MITIGATED_SYSTEM_PROMPT = ORIGINAL_SYSTEM_PROMPT + """

COMPLETENESS CHECKLIST (do this before giving your final answer):
After calling list_required_clause_types, you now have exactly 5 clause
type names. Before your final answer, go through that list of 5 one by
one. For EACH one, confirm you have called either get_playbook_clause /
search_similar_contracts (if the clause is present) OR flag_missing_clause
(if it is not) for that exact clause type. Do not give your final answer
until all 5 are accounted for by name. If you are unsure whether a type
was covered, call flag_missing_clause for it rather than silently
skipping it.
"""


def _mitigated_agent_factory():
    import composition
    llm = composition.build_llm_client()
    from reviewers.agent_reviewer import AgentReviewer
    from policies.budget import StepAndCostBudget
    from policies.redline_policy import BoundedRedlinePolicy

    registry = composition.build_tool_registry()
    return AgentReviewer(
        llm=llm,
        tools=registry,
        budget=StepAndCostBudget(max_steps=14, max_cost_usd=0.20),
        redline_policy=BoundedRedlinePolicy(),
        system_prompt=MITIGATED_SYSTEM_PROMPT,
    )


def _acquire_lock() -> bool:
    """This environment has repeatedly spawned a second, duplicate
    process for a single background command (confirmed by non-monotonic
    rate-limit usage across supposedly-sequential retries -- two
    processes were racing the same shrinking daily quota, and both
    racing to write results/after.partial.json). An atomic
    O_CREAT|O_EXCL lock file makes any duplicate detect the collision
    and exit immediately instead of silently doubling API usage."""
    RESULTS_DIR.mkdir(exist_ok=True)
    try:
        fd = os.open(_LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        return False


def main() -> int:
    if not _acquire_lock():
        held_by = _LOCK_PATH.read_text(encoding="utf-8") if _LOCK_PATH.exists() else "unknown"
        print(f"Another run_mitigated process is already running (lock held by pid {held_by}). "
              f"Exiting immediately rather than double-consuming the rate limit. "
              f"Delete {_LOCK_PATH} if that process is actually dead.", file=sys.stderr)
        return 1
    try:
        rows = run_batch(_mitigated_agent_factory, "after")
        summary = aggregate(rows)
        print_summary("after", summary)
        path = save("after", rows, summary)
        print(f"\nSaved to {path}")
        return 0
    finally:
        _LOCK_PATH.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
