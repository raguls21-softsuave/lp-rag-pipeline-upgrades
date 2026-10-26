"""
The one trajectory grader. Used by the Week 8 batch harness
(week8/trajectory_eval.py), the Week 7 race CLI (main.py) and the web UI's
verdict panel -- so a verdict on screen is exactly the verdict in the eval
results, never a second, looser re-implementation.

It knows nothing about the LLM, the tools' implementations, or which
reviewer produced the RunResult -- it only compares what a run DID
(tool calls, arguments, redlines, missing-clause flags) against the
contract's `expected_counts` (sample_contracts.py).

Two grades, deliberately separate (the core Week 8 idea):
  - outcome_ok:    did the review end with the right findings?
                   (right number of redlines AND of missing-clause flags)
  - trajectory_ok: did it get there the right way?
                   (exact expected tool-call multiset, and no redline
                   drafted before any standard was looked up)
outcome_ok and not trajectory_ok is the "right answer, lucky path" gap.
"""

from __future__ import annotations
from collections import Counter
from dataclasses import dataclass, field

from domain.models import RunResult, StepLog
from domain.playbook_data import PLAYBOOK

_LOOKUP_TOOLS = {"get_playbook_clause", "search_similar_contracts"}
_PLAYBOOK_KEYS = set(PLAYBOOK)


@dataclass
class TrajectoryVerdict:
    case_id: str
    actual_tools: list[str]
    expected_counts: dict[str, int]
    tool_choice_accuracy: float
    arg_valid: int
    arg_total: int
    step_efficiency: float
    cost_usd: float
    outcome_ok: bool
    trajectory_ok: bool
    stopped_reason: str
    modes: list[str]
    redlines_count: int
    missing_clauses_count: int
    final_answer_present: bool
    arg_problems: list[str] = field(default_factory=list)

    @property
    def lucky(self) -> bool:
        return self.outcome_ok and not self.trajectory_ok


def grade(result: RunResult, contract: dict) -> TrajectoryVerdict:
    expected = contract["expected_counts"]
    actual = result.tool_call_sequence
    min_steps = sum(expected.values())

    arg_valid, arg_total, problems = argument_validity(result.steps, contract["text"])
    outcome_ok = (
        len(result.redlines) == expected.get("draft_redline", 0)
        and len(result.missing_clauses) == expected.get("flag_missing_clause", 0)
    )
    trajectory_ok = Counter(actual) == Counter(expected) and not unverified_redline(actual)

    return TrajectoryVerdict(
        case_id=result.contract_id,
        actual_tools=actual,
        expected_counts=expected,
        tool_choice_accuracy=tool_choice_accuracy(actual, expected),
        arg_valid=arg_valid,
        arg_total=arg_total,
        step_efficiency=len(actual) / min_steps if min_steps else 0.0,
        cost_usd=result.total_cost_usd,
        outcome_ok=outcome_ok,
        trajectory_ok=trajectory_ok,
        stopped_reason=result.stopped_reason,
        modes=sorted(detect_modes(expected, actual, result.stopped_reason, problems)),
        redlines_count=len(result.redlines),
        missing_clauses_count=len(result.missing_clauses),
        final_answer_present=bool(result.final_answer),
        arg_problems=problems,
    )


def tool_choice_accuracy(actual: list[str], expected: dict[str, int]) -> float:
    """(correctly-attributable calls) / (total actual calls). A call counts
    only if it fills a still-unconsumed expected slot for that tool -- extra
    or wrong-tool calls never count; under-calling shows up in step
    efficiency instead."""
    if not actual:
        return 0.0
    remaining = dict(expected)
    correct = 0
    for tool in actual:
        if remaining.get(tool, 0) > 0:
            correct += 1
            remaining[tool] -= 1
    return correct / len(actual)


def argument_validity(steps: list[StepLog], contract_text: str) -> tuple[int, int, list[str]]:
    """Checks every tool call's arguments against ground truth: a real
    playbook enum value, text that actually appears in the contract, and a
    standard_reference actually returned by an earlier lookup in THIS run.
    Returns (valid_count, total_count, problem_descriptions)."""
    seen_standards: dict[str, str] = {}
    confirmed_present: set[str] = set()
    valid = total = 0
    problems: list[str] = []
    text_lower = contract_text.lower()

    for step in steps:
        if step.kind != "tool_call" or not step.tool_name:
            continue
        name, args = step.tool_name, step.tool_input or {}
        found = "'found': True" in step.detail or '"found": true' in step.detail.lower()

        if name == "get_playbook_clause":
            total += 1
            ct = _clause_type(args)
            if ct in _PLAYBOOK_KEYS:
                valid += 1
            else:
                problems.append(f"get_playbook_clause called with invalid clause_type '{ct}'")
            if found:
                confirmed_present.add(ct)
                seen_standards[ct] = step.detail

        elif name == "search_similar_contracts":
            total += 1
            snippet = str(args.get("clause_text", "")).strip()[:20].lower()
            if snippet and snippet in text_lower:
                valid += 1
            else:
                problems.append(f"search_similar_contracts clause_text not found verbatim in contract: '{snippet}...'")
            if found:
                seen_standards["__precedent__"] = step.detail

        elif name == "draft_redline":
            total += 1
            reference = str(args.get("standard_reference", ""))
            if any(_text_overlap(reference, seen) > 0.3 for seen in seen_standards.values()):
                valid += 1
            else:
                problems.append(f"draft_redline standard_reference not grounded in any prior lookup: '{reference[:60]}...'")

        elif name == "flag_missing_clause":
            total += 1
            ct = _clause_type(args)
            if ct in _PLAYBOOK_KEYS and ct not in confirmed_present:
                valid += 1
            elif ct not in _PLAYBOOK_KEYS:
                problems.append(f"flag_missing_clause called with invalid clause_type '{ct}'")
            else:
                problems.append(f"flag_missing_clause called for '{ct}' which was actually confirmed present")

    return valid, total, problems


def unverified_redline(actual: list[str]) -> bool:
    """A draft_redline with no lookup anywhere before it -- a redline that
    was never checked against a standard."""
    seen_lookup = False
    for tool in actual:
        if tool in _LOOKUP_TOOLS:
            seen_lookup = True
        elif tool == "draft_redline" and not seen_lookup:
            return True
    return False


def detect_modes(expected: dict[str, int], actual: list[str], stopped_reason: str,
                 arg_problems: list[str]) -> set[str]:
    """Buckets a run into the Week 8 failure-mode taxonomy."""
    modes = set()
    if stopped_reason == "max_steps":
        modes.add("budget_exhausted")
    if unverified_redline(actual):
        modes.add("unverified_redline")
    if arg_problems:
        modes.add("invalid_argument")
    counts = Counter(actual)
    if any(n > expected.get(tool, 0) + 2 for tool, n in counts.items()):
        modes.add("looping")
    expected_flags = expected.get("flag_missing_clause", 0)
    actual_flags = counts.get("flag_missing_clause", 0)
    if actual_flags < expected_flags:
        modes.add("under_flagging")
    if actual_flags > expected_flags:
        modes.add("over_flagging")
    if not modes and counts != Counter(expected):
        modes.add("other_mismatch")
    return modes


def _clause_type(args: dict) -> str:
    return str(args.get("clause_type", "")).strip().lower().replace(" ", "_")


def _text_overlap(a: str, b: str) -> float:
    aw, bw = set(a.lower().split()), set(b.lower().split())
    if not aw or not bw:
        return 0.0
    return len(aw & bw) / len(aw)
