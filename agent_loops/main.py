"""
CLI entry point for the Week 7 race: every reviewer on the same contracts,
graded by the shared grader (outcome vs trajectory).

    python main.py                                   # agent vs fixed, the 10 Week 8 scenarios
    python main.py --contract-id injection_04 --verbose
    python main.py --log-level DEBUG --log-file run.log

The Week 8 before/after batch lives in week8/ (python -m week8.trajectory_eval).
"""

from __future__ import annotations
import argparse

from composition import REVIEWER_BUILDERS
from evaluation.race import Race
from logging_setup import configure_logging
from sample_contracts import CONTRACTS_BY_ID, WEEK8_CASE_IDS


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Legal contract review agent -- Week 7 race")
    parser.add_argument("--contract-id", default=None, help="Run one contract id from sample_contracts.py")
    parser.add_argument("--reviewers", nargs="+", choices=sorted(REVIEWER_BUILDERS), default=["agent", "fixed"])
    parser.add_argument("--verbose", action="store_true", help="Show THOUGHT/ACTION/OBSERVATION traces")
    parser.add_argument("--log-level", default="WARNING", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--log-file", default=None, help="Also write logs to this file")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    configure_logging(level=args.log_level, log_file=args.log_file)

    ids = [args.contract_id] if args.contract_id else WEEK8_CASE_IDS
    if any(i not in CONTRACTS_BY_ID for i in ids):
        raise SystemExit(f"No contract with id '{args.contract_id}' in sample_contracts.py")
    contracts = [CONTRACTS_BY_ID[i] for i in ids]

    race = Race({name: REVIEWER_BUILDERS[name]() for name in args.reviewers})
    rows = race.run(contracts, verbose=args.verbose)

    print(f"\n{'contract':<28}{'reviewer':<16}{'tools':>6}{'cost $':>10}{'secs':>7}  outcome  trajectory  modes")
    for r in rows:
        v = r.verdict
        print(f"{r.contract_id:<28}{r.reviewer:<16}{r.tool_calls:>6}{r.cost_usd:>10.5f}{r.seconds:>7.1f}  "
              f"{'ok' if v.outcome_ok else 'FAIL':<9}{'ok' if v.trajectory_ok else 'FAIL':<12}"
              f"{','.join(v.modes) or '-'}{'  <- lucky' if v.lucky else ''}")

    print("\nSummary per reviewer:")
    for name, s in Race.summarize(rows).items():
        print(f"  {name:<16} outcome {s['outcome_pass_rate']:.0%}  trajectory {s['trajectory_pass_rate']:.0%}  "
              f"mean ${s['mean_cost_usd']:.5f}  {s['mean_seconds']:.1f}s  {s['mean_tool_calls']:.1f} tool calls")
    print("\nFixed-sequence trajectory is 'FAIL' by construction: its steps are hardcoded, not chosen, "
          "so only its outcome is comparable.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
