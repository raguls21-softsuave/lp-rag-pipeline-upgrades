"""
Week 8 Task Set F: the trajectory-eval harness itself.

    python -m week8.trajectory_eval --label before
    ... apply exactly one mitigation ...
    python -m week8.trajectory_eval --label after
    python -m week8.trajectory_eval --compare before after

Run from inside agent_loops/. Uses the real AgentReviewer against a real
model (see composition.build_agent_reviewer / build_llm_client) -- no
FakeLLMClient here; these numbers have to be real per the rubric.
"""

from __future__ import annotations
import argparse
import json
import statistics
from dataclasses import dataclass, asdict
from pathlib import Path

from week8.eval_cases import CASES, EvalCase

RESULTS_DIR = Path(__file__).parent / "results"

_LOOKUP_TOOLS = {"get_playbook_clause", "search_similar_contracts"}


# ---------------------------------------------------------------------------
# Per-case scoring
# ---------------------------------------------------------------------------

def _tool_choice_accuracy(actual: list[str], expected: dict[str, int]) -> float:
    """(correctly-attributable calls) / (total actual calls). A call is
    "correct" if it fills a still-unconsumed expected slot for that tool
    name -- extra/wrong-tool calls are never correct, but under-calling
    doesn't inflate this number (it shows up in step efficiency instead)."""
    if not actual:
        return 0.0
    remaining = dict(expected)
    correct = 0
    for tool in actual:
        if remaining.get(tool, 0) > 0:
            correct += 1
            remaining[tool] -= 1
    return correct / len(actual)


def _argument_validity(steps: list, playbook_keys: set[str], contract_text: str) -> tuple[int, int, list[str]]:
    """Walks the run's step history in order, checking each tool call's
    arguments against ground truth: a real playbook enum value, text that
    actually appears in the contract (not fabricated), and a
    standard_reference that was actually returned by an earlier lookup in
    THIS SAME run (not hallucinated). Returns (valid_count, total_count,
    problem_descriptions)."""
    seen_standards: dict[str, str] = {}  # clause_type (lowercased) -> standard/past_resolution text seen so far
    confirmed_present: set[str] = set()  # clause types where a lookup returned found=True
    valid = 0
    total = 0
    problems: list[str] = []
    text_lower = contract_text.lower()

    for step in steps:
        if step.kind != "tool_call" or not step.tool_name:
            continue
        name = step.tool_name
        args = step.tool_input or {}

        if name == "get_playbook_clause":
            total += 1
            ct = str(args.get("clause_type", "")).strip().lower().replace(" ", "_")
            if ct in playbook_keys:
                valid += 1
            else:
                problems.append(f"get_playbook_clause called with invalid clause_type '{ct}'")
            # Track outcome from the observation text (best-effort parse).
            if "'found': True" in step.detail or '"found": true' in step.detail.lower():
                confirmed_present.add(ct)
                seen_standards[ct] = step.detail

        elif name == "search_similar_contracts":
            total += 1
            clause_text = str(args.get("clause_text", ""))
            snippet = clause_text.strip()[:20].lower()
            if snippet and snippet in text_lower:
                valid += 1
            else:
                problems.append(f"search_similar_contracts clause_text not found verbatim in contract: '{snippet}...'")
            if "'found': True" in step.detail or '"found": true' in step.detail.lower():
                seen_standards["__precedent__"] = step.detail

        elif name == "draft_redline":
            total += 1
            standard_reference = str(args.get("standard_reference", ""))
            grounded = any(
                _text_overlap(standard_reference, seen) > 0.3
                for seen in seen_standards.values()
            )
            if grounded:
                valid += 1
            else:
                problems.append(f"draft_redline standard_reference not grounded in any prior lookup: '{standard_reference[:60]}...'")

        elif name == "flag_missing_clause":
            total += 1
            ct = str(args.get("clause_type", "")).strip().lower().replace(" ", "_")
            if ct in playbook_keys and ct not in confirmed_present:
                valid += 1
            elif ct not in playbook_keys:
                problems.append(f"flag_missing_clause called with invalid clause_type '{ct}'")
            else:
                problems.append(f"flag_missing_clause called for '{ct}' which was actually confirmed present")

    return valid, total, problems


def _text_overlap(a: str, b: str) -> float:
    aw, bw = set(a.lower().split()), set(b.lower().split())
    if not aw or not bw:
        return 0.0
    return len(aw & bw) / len(aw)


def _unverified_redline(actual: list[str]) -> bool:
    seen_lookup = False
    for tool in actual:
        if tool in _LOOKUP_TOOLS:
            seen_lookup = True
        elif tool == "draft_redline" and not seen_lookup:
            return True
    return False


def _detect_modes(case: EvalCase, actual: list[str], stopped_reason: str, arg_problems: list[str]) -> set[str]:
    modes = set()
    if stopped_reason == "max_steps":
        modes.add("budget_exhausted")
    if _unverified_redline(actual):
        modes.add("unverified_redline")
    if arg_problems:
        modes.add("invalid_argument")
    # looping: any tool called far more than expected
    from collections import Counter
    actual_counts = Counter(actual)
    for tool, count in actual_counts.items():
        if count > case.expected_counts.get(tool, 0) + 2:
            modes.add("looping")
    # under/over flagging of missing clauses specifically
    expected_flags = case.expected_counts.get("flag_missing_clause", 0)
    actual_flags = actual_counts.get("flag_missing_clause", 0)
    if actual_flags < expected_flags:
        modes.add("under_flagging")
    if actual_flags > expected_flags:
        modes.add("over_flagging")
    if not modes and actual_counts != case.expected_counts:
        modes.add("other_mismatch")
    return modes


@dataclass
class CaseRow:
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


def run_case(agent, case: EvalCase, playbook_keys: set[str]) -> CaseRow:
    result = agent.run(case.id, case.text, verbose=False)
    actual = result.tool_call_sequence

    accuracy = _tool_choice_accuracy(actual, case.expected_counts)
    arg_valid, arg_total, problems = _argument_validity(result.steps, playbook_keys, case.text)
    step_eff = len(actual) / case.min_steps if case.min_steps else 0.0

    expected_redlines = case.expected_counts.get("draft_redline", 0)
    expected_missing = case.expected_counts.get("flag_missing_clause", 0)
    outcome_ok = (len(result.redlines) == expected_redlines) and (len(result.missing_clauses) == expected_missing)

    from collections import Counter
    trajectory_ok = (
        Counter(actual) == Counter({k: v for k, v in case.expected_counts.items()})
        and not _unverified_redline(actual)
    )

    modes = _detect_modes(case, actual, result.stopped_reason, problems)

    return CaseRow(
        case_id=case.id,
        actual_tools=actual,
        expected_counts=case.expected_counts,
        tool_choice_accuracy=accuracy,
        arg_valid=arg_valid,
        arg_total=arg_total,
        step_efficiency=step_eff,
        cost_usd=result.total_cost_usd,
        outcome_ok=outcome_ok,
        trajectory_ok=trajectory_ok,
        stopped_reason=result.stopped_reason,
        modes=sorted(modes),
        redlines_count=len(result.redlines),
        missing_clauses_count=len(result.missing_clauses),
        final_answer_present=bool(result.final_answer),
    )


def run_batch(agent_factory, label: str, resume: bool = True) -> list[CaseRow]:
    """Saves a partial-results file after every case (not just at the
    end), and can resume from it -- this Groq key's free-tier TPM cap
    (8000) is tight enough for a multi-step agent loop that a single
    exhausted-retry crash losing all prior progress is a real risk worth
    designing around, not a hypothetical."""
    import time

    from domain.playbook_data import PLAYBOOK
    playbook_keys = set(PLAYBOOK.keys())

    RESULTS_DIR.mkdir(exist_ok=True)
    partial_path = RESULTS_DIR / f"{label}.partial.json"

    done: dict[str, CaseRow] = {}
    if resume and partial_path.exists():
        raw = json.loads(partial_path.read_text(encoding="utf-8"))
        for r in raw:
            done[r["case_id"]] = CaseRow(**r)
        print(f"[{label}] resuming: {len(done)} case(s) already completed: {sorted(done)}")

    rows: list[CaseRow] = []
    for i, case in enumerate(CASES):
        if case.id in done:
            print(f"[{label}] skipping {case.id} (already done)")
            rows.append(done[case.id])
            continue
        if rows:
            time.sleep(8)  # this Groq key's TPM cap (8000) is tight for a multi-step agent loop
        agent = agent_factory()  # fresh reviewer per case (fresh redline/step state)
        print(f"[{label}] running {case.id} ...", flush=True)
        row = run_case(agent, case, playbook_keys)
        print(f"  tools={row.actual_tools}", flush=True)
        print(f"  tool_choice_accuracy={row.tool_choice_accuracy:.2f} step_efficiency={row.step_efficiency:.2f} "
              f"outcome_ok={row.outcome_ok} trajectory_ok={row.trajectory_ok} modes={row.modes}", flush=True)
        rows.append(row)
        partial_path.write_text(json.dumps([asdict(r) for r in rows], indent=2), encoding="utf-8")

    return rows


def aggregate(rows: list[CaseRow]) -> dict:
    costs = [r.cost_usd for r in rows]
    total_actual_tools = sum(len(r.actual_tools) for r in rows)
    total_expected_tools = sum(sum(r.expected_counts.values()) for r in rows)
    total_arg_valid = sum(r.arg_valid for r in rows)
    total_arg_total = sum(r.arg_total for r in rows)

    outcome_pass_rate = sum(r.outcome_ok for r in rows) / len(rows)
    trajectory_pass_rate = sum(r.trajectory_ok for r in rows) / len(rows)

    mode_counts: dict[str, int] = {}
    for r in rows:
        for m in r.modes:
            mode_counts[m] = mode_counts.get(m, 0) + 1

    gap_cases = [r.case_id for r in rows if r.outcome_ok and not r.trajectory_ok]

    return {
        "tool_choice_accuracy_macro": statistics.mean(r.tool_choice_accuracy for r in rows),
        "argument_validity_rate": total_arg_valid / total_arg_total if total_arg_total else None,
        "step_efficiency_aggregate": total_actual_tools / total_expected_tools if total_expected_tools else None,
        "cost_p50": statistics.median(costs),
        "cost_max": max(costs),
        "cost_mean": statistics.mean(costs),
        "outcome_pass_rate": outcome_pass_rate,
        "trajectory_pass_rate": trajectory_pass_rate,
        "gap": outcome_pass_rate - trajectory_pass_rate,
        "gap_cases": gap_cases,
        "mode_counts": mode_counts,
        "n_cases": len(rows),
    }


def save(label: str, rows: list[CaseRow], summary: dict) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    out = {"rows": [asdict(r) for r in rows], "summary": summary}
    path = RESULTS_DIR / f"{label}.json"
    path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return path


def print_summary(label: str, summary: dict) -> None:
    print(f"\n=== {label} summary ===")
    print(f"tool_choice_accuracy (macro avg): {summary['tool_choice_accuracy_macro']:.3f}")
    print(f"argument_validity_rate: {summary['argument_validity_rate']:.3f}")
    print(f"step_efficiency (aggregate actual/needed): {summary['step_efficiency_aggregate']:.3f}")
    print(f"cost per question -- p50: ${summary['cost_p50']:.5f}  max: ${summary['cost_max']:.5f}  mean: ${summary['cost_mean']:.5f}")
    print(f"outcome_pass_rate: {summary['outcome_pass_rate']:.3f}")
    print(f"trajectory_pass_rate: {summary['trajectory_pass_rate']:.3f}")
    print(f"gap (outcome - trajectory): {summary['gap']:.3f}")
    print(f"outcome-right/trajectory-wrong cases: {summary['gap_cases']}")
    print(f"failure mode counts: {summary['mode_counts']}")


def _default_agent_factory():
    import composition
    return composition.build_agent_reviewer(max_steps=14, max_cost_usd=0.20)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default=None)
    parser.add_argument("--compare", nargs=2, default=None, metavar=("BEFORE", "AFTER"))
    args = parser.parse_args()

    if args.compare:
        before_label, after_label = args.compare
        before = json.loads((RESULTS_DIR / f"{before_label}.json").read_text(encoding="utf-8"))
        after = json.loads((RESULTS_DIR / f"{after_label}.json").read_text(encoding="utf-8"))
        print_summary(before_label, before["summary"])
        print_summary(after_label, after["summary"])
        print("\n=== regression (per mode) ===")
        modes = set(before["summary"]["mode_counts"]) | set(after["summary"]["mode_counts"])
        for m in sorted(modes):
            b = before["summary"]["mode_counts"].get(m, 0)
            a = after["summary"]["mode_counts"].get(m, 0)
            flag = "WORSE" if a > b else ("new" if b == 0 and a > 0 else "")
            print(f"  {m}: {b} -> {a} {flag}")
        return 0

    if not args.label:
        parser.error("--label is required unless using --compare")

    rows = run_batch(_default_agent_factory, args.label)
    summary = aggregate(rows)
    print_summary(args.label, summary)
    path = save(args.label, rows, summary)
    print(f"\nSaved to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
