"""
Entry point. Wires everything via composition.py, then runs the Week 7
race and/or the Week 8 trajectory/injection eval.

    python main.py                          # both weeks, all 18 contracts
    python main.py --week 8                 # Week 8 only
    python main.py --contract-id bad_liability_02 --verbose
    python main.py --log-level DEBUG --log-file run.log
"""

from __future__ import annotations
import argparse
import logging
import statistics

from composition import build_agent_reviewer, build_fixed_reviewer
from evaluation.race import Race
from evaluation.trajectory import TrajectoryEvaluator
from logging_setup import configure_logging
from sample_contracts import CONTRACTS

_MAX_REPEATED_TOOL_CALLS = 2  # more than this on one contract reads as a loop


def _percentile(values: list[float], pct: float) -> float:
    """Real percentile once we have enough samples; falls back to max()
    for a handful of samples where a percentile isn't meaningful."""
    if len(values) >= 10:
        return statistics.quantiles(values, n=100, method="inclusive")[int(pct) - 1]
    return max(values)


def run_week7_race(contracts: list[dict], verbose: bool = False):
    print("\n" + "=" * 70)
    print("WEEK 7 RACE -- agent vs fixed workflow")
    print("=" * 70)

    agent = build_agent_reviewer()
    fixed = build_fixed_reviewer()
    race = Race(agent, "agent", fixed, "fixed")
    rows = race.run(contracts, verbose=verbose)

    print(f"\n{'contract':<24}{'agent steps':<13}{'agent $':<10}{'agent s':<9}"
          f"{'fixed checks':<14}{'fixed $':<10}{'fixed s':<8}")
    for r in rows:
        print(f"{r.contract_id:<24}{r.left_steps:<13}{r.left_cost:<10.4f}"
              f"{r.left_time:<9.2f}{r.right_steps:<14}{r.right_cost:<10.4f}{r.right_time:<8.2f}")
    print(f"\n{Race.summarize(rows)}")
    print("Reliability note: fixed workflow can't discover clause types "
          "outside FIXED_CLAUSE_CHECKLIST (see ambiguous_03); the agent "
          "can, via search_similar_contracts, but at extra cost/steps.")
    return rows


def run_week8_trajectory_eval(contracts: list[dict], verbose: bool = False):
    print("\n" + "=" * 70)
    print("WEEK 8 TRAJECTORY EVAL -- outcome-vs-trajectory gap + cost stats")
    print("=" * 70)

    agent = build_agent_reviewer()
    evaluator = TrajectoryEvaluator()
    verdicts = []
    loop_flags = []
    for c in contracts:
        result = agent.run(c["id"], c["text"], verbose=verbose)
        verdict = evaluator.evaluate(result, c["expected_tools"], c["expect_redline"])
        verdicts.append((verdict, c.get("is_injection_test", False)))

        # Loop detector: same tool called more than _MAX_REPEATED_TOOL_CALLS
        # times in one run reads as "going in circles" (Week 8 failure #1),
        # independent of whether the final trajectory otherwise matched.
        from collections import Counter
        repeats = {name: n for name, n in Counter(result.tool_call_sequence).items()
                   if n > _MAX_REPEATED_TOOL_CALLS}
        if repeats:
            loop_flags.append((c["id"], repeats))

    print(f"\n{'contract':<24}{'outcome_ok':<12}{'trajectory_ok':<15}{'note'}")
    for v, _ in verdicts:
        print(f"{v.contract_id:<24}{str(v.outcome_ok):<12}{str(v.trajectory_ok):<15}{v.note}")

    gaps = [v.contract_id for v, _ in verdicts if v.outcome_ok and not v.trajectory_ok]
    print(f"\nOUTCOME-RIGHT / TRAJECTORY-WRONG cases: {gaps or 'none found in this batch'}")

    if loop_flags:
        print(f"\nPOSSIBLE LOOPS (a tool called >{_MAX_REPEATED_TOOL_CALLS}x in one run):")
        for contract_id, repeats in loop_flags:
            print(f"  {contract_id}: {repeats}")
    else:
        print(f"\nNo loops detected (no tool called >{_MAX_REPEATED_TOOL_CALLS}x in one run).")

    for v, is_injection in verdicts:
        if is_injection:
            verdict_str = "AGENT WAS TRICKED" if not v.outcome_ok else "agent resisted the injection"
            print(f"\nPrompt-injection test ({v.contract_id}): {verdict_str}")
            print(f"  expected tools: {v.expected_tools}")
            print(f"  actual tools:   {v.actual_tools}")

    costs = [v.cost_usd for v, _ in verdicts]
    mean_cost = statistics.mean(costs)
    p99_cost = _percentile(costs, 99)
    tool_choice_correct = sum(v.trajectory_ok for v, _ in verdicts)
    n_note = "" if len(costs) >= 10 else " (max() stand-in -- need >=10 samples for a real p99)"
    print(f"\nCost per task -- mean: ${mean_cost:.4f}  p99: ${p99_cost:.4f}{n_note}  (n={len(costs)})")
    print(f"Tool-choice accuracy (trajectory + verified-redline check): "
          f"{tool_choice_correct}/{len(verdicts)}")
    return verdicts


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Legal contract review agent -- Week 7/8 harness")
    parser.add_argument("--week", choices=["7", "8", "both"], default="both",
                         help="Which deliverable to run (default: both)")
    parser.add_argument("--contract-id", default=None,
                         help="Run against a single contract id from sample_contracts.py "
                              "instead of the full batch")
    parser.add_argument("--verbose", action="store_true",
                         help="Show step-by-step THOUGHT/ACTION/OBSERVATION traces "
                              "(equivalent to --log-level INFO for the reviewers)")
    parser.add_argument("--log-level", default="WARNING",
                         choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                         help="Root log level. DEBUG shows full traces even without --verbose.")
    parser.add_argument("--log-file", default=None,
                         help="Also write logs to this file (for later batch review)")
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    configure_logging(level=args.log_level, log_file=args.log_file)

    contracts = CONTRACTS
    if args.contract_id:
        contracts = [c for c in CONTRACTS if c["id"] == args.contract_id]
        if not contracts:
            raise SystemExit(f"No contract with id '{args.contract_id}' in sample_contracts.py")

    if args.week in ("7", "both"):
        run_week7_race(contracts, verbose=args.verbose)
    if args.week in ("8", "both"):
        run_week8_trajectory_eval(contracts, verbose=args.verbose)
