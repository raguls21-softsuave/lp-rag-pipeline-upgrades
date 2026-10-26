"""
Week 6 - before/after comparison.

    python -m evals.compare before after
"""

import argparse
import json
from pathlib import Path

RESULTS_DIR = Path(__file__).parent / "results"


def main() -> int:

    parser = argparse.ArgumentParser()
    parser.add_argument("before_label")
    parser.add_argument("after_label")
    args = parser.parse_args()

    before = json.loads((RESULTS_DIR / f"{args.before_label}.json").read_text(encoding="utf-8"))
    after = json.loads((RESULTS_DIR / f"{args.after_label}.json").read_text(encoding="utf-8"))

    print(f"\n{'problem type':30} {'checks before->after':>22} {'judge before->after':>22}")
    for problem_type, after_stats in after["summary"].items():
        before_stats = before["summary"].get(problem_type)
        if not before_stats:
            continue

        checks_delta = f"{before_stats['checks_pass_rate']:.0%} -> {after_stats['checks_pass_rate']:.0%}"

        before_judge = before_stats["avg_judge_score"]
        after_judge = after_stats["avg_judge_score"]
        if before_judge is not None and after_judge is not None:
            judge_delta = f"{before_judge:.2f} -> {after_judge:.2f}"
        else:
            judge_delta = "n/a"

        print(f"{problem_type:30} {checks_delta:>22} {judge_delta:>22}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
