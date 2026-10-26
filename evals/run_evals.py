"""
Week 6 - the one-command eval runner.

Runs every case in dataset.json through the live RAG pipeline (whatever
ingest.py currently has indexed), scores each answer with the free
rule checks plus the LLM judge, and prints a report grouped by problem
type - the same problem types named in error_analysis.md.

    python -m evals.run_evals --label before
    ... make one improvement, re-run ingest.py if it changed chunking ...
    python -m evals.run_evals --label after
    python -m evals.compare before after

A case whose expected outcome is "refuse" skips the judge entirely -
grading the tone of a refusal isn't the point; getting the refusal
right is, and the rule check already covers that for free.
"""

import argparse
import json
from pathlib import Path

from evals.checks import run_checks
from evals.judge import judge_answer
from src.services.shared import rag_service

EVALS_DIR = Path(__file__).parent
DATASET_PATH = EVALS_DIR / "dataset.json"
RESULTS_DIR = EVALS_DIR / "results"


def score_case(case: dict) -> dict:

    result = rag_service.ask(case["question"])
    trace = {
        "answer": result["answer"],
        "refused": result["refused"],
        "cited_sources": result["sources"],
        "invalid_citations": result["invalid_citations"],
    }

    checks = run_checks(trace, case)

    judge = None
    if case["expects"] == "answer":
        sources_text = "\n\n".join(
            f"[S{number}] {hit['source']} > {hit['heading']}\n{hit['text']}"
            for number, hit in enumerate(result["retrieved"], start=1)
        )
        judge = judge_answer(case["question"], trace["answer"], sources_text)

    return {
        "id": case["id"],
        "problem_type": case.get("problem_type", "uncategorized"),
        "question": case["question"],
        "answer": trace["answer"],
        "checks": checks,
        "checks_passed": all(checks.values()),
        "judge_score": judge["score"] if judge else None,
        "judge_reason": judge["reason"] if judge else None,
    }


def summarize(rows: list[dict]) -> dict:
    """Average pass rate and judge score, grouped by problem type."""

    groups: dict[str, list[dict]] = {}
    for row in rows:
        groups.setdefault(row["problem_type"], []).append(row)

    summary = {}
    for problem_type, group_rows in groups.items():
        judged = [row["judge_score"] for row in group_rows if row["judge_score"] is not None]
        summary[problem_type] = {
            "cases": len(group_rows),
            "checks_pass_rate": sum(row["checks_passed"] for row in group_rows) / len(group_rows),
            "avg_judge_score": sum(judged) / len(judged) if judged else None,
        }
    return summary


def print_report(summary: dict) -> None:

    print(f"\n{'problem type':30} {'cases':>6} {'checks pass':>12} {'judge avg':>10}")
    for problem_type, stats in summary.items():
        judge = f"{stats['avg_judge_score']:.2f}" if stats["avg_judge_score"] is not None else "n/a"
        print(
            f"{problem_type:30} {stats['cases']:>6} "
            f"{stats['checks_pass_rate']:>11.0%} {judge:>10}"
        )


def main() -> int:

    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="latest", help="name for this results file, e.g. before / after")
    args = parser.parse_args()

    if rag_service.chunk_count() == 0:
        print("The index is empty. Run: python ingest.py")
        return 1

    cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

    rows = []
    for case in cases:
        print(f"[{case['id']}] {case['question']}")
        rows.append(score_case(case))

    summary = summarize(rows)
    print_report(summary)

    RESULTS_DIR.mkdir(exist_ok=True)
    out_path = RESULTS_DIR / f"{args.label}.json"
    out_path.write_text(json.dumps({"rows": rows, "summary": summary}, indent=2), encoding="utf-8")
    print(f"\nSaved results to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
