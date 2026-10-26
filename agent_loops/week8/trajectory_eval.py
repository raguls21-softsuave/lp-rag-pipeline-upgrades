"""
Week 8 Task Set F: the trajectory-eval batch harness.

    python -m week8.trajectory_eval --label before     # baseline prompt
    python -m week8.run_mitigated                      # the one mitigation -> "after"
    python -m week8.trajectory_eval --compare before after

Run from inside agent_loops/. The platform's real agent (LangGraph), real
model -- no FakeLLMClient; these numbers have to be real per the rubric.
The recorded before.json / after.json were measured on the earlier
hand-rolled loop, which the LangGraph agent replaced (same prompts, same
tools, same grader); re-running measures the LangGraph agent. Grading
itself lives in evaluation/trajectory.py (shared with the web UI); the
10 cases and their expected tool multisets live in sample_contracts.py.
"""

from __future__ import annotations
import argparse
import json
import statistics
import time
from dataclasses import asdict
from pathlib import Path

from evaluation.trajectory import TrajectoryVerdict, grade
from sample_contracts import CONTRACTS_BY_ID, WEEK8_CASE_IDS

RESULTS_DIR = Path(__file__).parent / "results"


def run_batch(agent_factory, label: str, resume: bool = True) -> list[TrajectoryVerdict]:
    """Saves a partial-results file after every case and resumes from it --
    the free-tier Groq limits are tight enough that an exhausted-retry crash
    losing all prior progress is a real risk, not a hypothetical."""
    RESULTS_DIR.mkdir(exist_ok=True)
    partial_path = RESULTS_DIR / f"{label}.partial.json"

    done: dict[str, TrajectoryVerdict] = {}
    if resume and partial_path.exists():
        for r in json.loads(partial_path.read_text(encoding="utf-8")):
            done[r["case_id"]] = TrajectoryVerdict(**r)
        print(f"[{label}] resuming: {len(done)} case(s) already completed: {sorted(done)}")

    rows: list[TrajectoryVerdict] = []
    for case_id in WEEK8_CASE_IDS:
        if case_id in done:
            rows.append(done[case_id])
            continue
        if rows:
            time.sleep(8)  # Groq TPM cap (8000) is tight for a multi-step agent loop
        contract = CONTRACTS_BY_ID[case_id]
        agent = agent_factory()  # fresh reviewer per case (fresh redline/step state)
        print(f"[{label}] running {case_id} ...", flush=True)
        row = grade(agent.run(case_id, contract["text"], verbose=False), contract)
        print(f"  tools={row.actual_tools}", flush=True)
        print(f"  outcome_ok={row.outcome_ok} trajectory_ok={row.trajectory_ok} modes={row.modes}", flush=True)
        rows.append(row)
        partial_path.write_text(json.dumps([asdict(r) for r in rows], indent=2), encoding="utf-8")

    partial_path.unlink(missing_ok=True)
    return rows


def aggregate(rows: list[TrajectoryVerdict]) -> dict:
    costs = [r.cost_usd for r in rows]
    total_actual = sum(len(r.actual_tools) for r in rows)
    total_expected = sum(sum(r.expected_counts.values()) for r in rows)
    total_arg_valid = sum(r.arg_valid for r in rows)
    total_arg_total = sum(r.arg_total for r in rows)
    outcome_pass_rate = sum(r.outcome_ok for r in rows) / len(rows)
    trajectory_pass_rate = sum(r.trajectory_ok for r in rows) / len(rows)

    mode_counts: dict[str, int] = {}
    for r in rows:
        for m in r.modes:
            mode_counts[m] = mode_counts.get(m, 0) + 1

    return {
        "tool_choice_accuracy_macro": statistics.mean(r.tool_choice_accuracy for r in rows),
        "argument_validity_rate": total_arg_valid / total_arg_total if total_arg_total else None,
        "step_efficiency_aggregate": total_actual / total_expected if total_expected else None,
        "cost_p50": statistics.median(costs),
        "cost_max": max(costs),
        "cost_mean": statistics.mean(costs),
        "outcome_pass_rate": outcome_pass_rate,
        "trajectory_pass_rate": trajectory_pass_rate,
        "gap": outcome_pass_rate - trajectory_pass_rate,
        "gap_cases": [r.case_id for r in rows if r.lucky],
        "mode_counts": mode_counts,
        "n_cases": len(rows),
    }


def save(label: str, rows: list[TrajectoryVerdict], summary: dict) -> Path:
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{label}.json"
    path.write_text(json.dumps({"rows": [asdict(r) for r in rows], "summary": summary}, indent=2), encoding="utf-8")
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
        for m in sorted(set(before["summary"]["mode_counts"]) | set(after["summary"]["mode_counts"])):
            b = before["summary"]["mode_counts"].get(m, 0)
            a = after["summary"]["mode_counts"].get(m, 0)
            flag = "new" if b == 0 and a > 0 else ("WORSE" if a > b else "")
            print(f"  {m}: {b} -> {a} {flag}")
        return 0

    if not args.label:
        parser.error("--label is required unless using --compare")

    import composition
    rows = run_batch(lambda: composition.build_agent(prompt="baseline"), args.label)
    summary = aggregate(rows)
    print_summary(args.label, summary)
    print(f"\nSaved to {save(args.label, rows, summary)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
