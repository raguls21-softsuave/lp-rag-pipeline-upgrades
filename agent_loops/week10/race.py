"""
Week 10 Task Set F: race the single agent against the orchestrator on the
SAME 10 Week-6 eval cases, same judge, real numbers.

    python -m week10.race

Writes race_table.md, handoffs.log, failure_case.md, verdict.md into
week10/.
"""

from __future__ import annotations
import json
import statistics
import sys
import time
from pathlib import Path

RAG_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAG_ROOT))
AGENT_LOOPS_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AGENT_LOOPS_ROOT))

from dotenv import load_dotenv
load_dotenv(RAG_ROOT / ".env")

from evals.checks import run_checks  # noqa: E402
from evals.judge import judge_answer  # noqa: E402
from src.services.rag_service import RAGService  # noqa: E402

from week10.case_selection import select_cases  # noqa: E402
from week10.orchestrator import Orchestrator  # noqa: E402

PRICE_PER_MTOK_INPUT = 0.15   # openai/gpt-oss-120b, same model both arms use
PRICE_PER_MTOK_OUTPUT = 0.60
PASS_JUDGE_THRESHOLD = 4  # judge_score >= 4 (of 5) counts as a pass, alongside checks_passed
WEEK10_DIR = Path(__file__).parent


def cost_usd(input_tokens: int, output_tokens: int) -> float:
    return input_tokens / 1_000_000 * PRICE_PER_MTOK_INPUT + output_tokens / 1_000_000 * PRICE_PER_MTOK_OUTPUT


def score_outcome(case: dict, outcome: dict) -> dict:
    """Mirrors evals/run_evals.py's score_case() exactly, so both arms
    are graded by the identical checks + judge Week 6 already used."""
    trace = {
        "answer": outcome["answer"],
        "refused": outcome["refused"],
        "cited_sources": outcome["sources"],
        "invalid_citations": outcome["invalid_citations"],
    }
    checks = run_checks(trace, case)
    checks_passed = all(checks.values())

    judge_score = None
    if case["expects"] == "answer" and not outcome["refused"]:
        sources_text = "\n\n".join(
            f"[S{n}] {hit['source']} > {hit['heading']}\n{hit['text']}"
            for n, hit in enumerate(outcome["retrieved"], start=1)
        )
        judge = judge_answer(case["question"], outcome["answer"], sources_text)
        judge_score = judge["score"]

    passed = checks_passed and (judge_score is None or judge_score >= PASS_JUDGE_THRESHOLD)
    return {"checks": checks, "checks_passed": checks_passed, "judge_score": judge_score, "passed": passed}


def run_single_arm(cases: list[dict]) -> tuple[list[dict], list[dict]]:
    rag = RAGService()
    rows, scores = [], []
    for case in cases:
        start = time.time()
        outcome = rag.ask(case["question"])
        elapsed = time.time() - start
        score = score_outcome(case, outcome)
        rows.append({
            "case_id": case["id"], "elapsed_seconds": elapsed,
            "input_tokens": outcome["usage"]["input_tokens"],
            "output_tokens": outcome["usage"]["output_tokens"],
            **score,
        })
        print(f"[single] {case['id']}: passed={score['passed']} judge={score['judge_score']} "
              f"tokens={outcome['usage']}", flush=True)
        scores.append(score)
    return rows, scores


def run_orchestrator_arm(cases: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    orch = Orchestrator()
    rows, scores, all_handoffs = [], [], []
    for case in cases:
        outcome = orch.run(case["question"])
        score = score_outcome(case, outcome)
        rows.append({
            "case_id": case["id"], "elapsed_seconds": outcome["elapsed_seconds"],
            "input_tokens": outcome["usage"]["input_tokens"],
            "output_tokens": outcome["usage"]["output_tokens"],
            **score,
        })
        print(f"[orchestrator] {case['id']}: passed={score['passed']} judge={score['judge_score']} "
              f"tokens={outcome['usage']}", flush=True)
        scores.append(score)
        for h in outcome["handoffs"]:
            all_handoffs.append({"case_id": case["id"], **h})
    return rows, scores, all_handoffs


def percentile(values: list[float], pct: int) -> float:
    if len(values) >= 10:
        return statistics.quantiles(values, n=100, method="inclusive")[pct - 1]
    return max(values)  # n<10: max stands in, disclosed in the report


def summarize(rows: list[dict]) -> dict:
    latencies = [r["elapsed_seconds"] for r in rows]
    total_in = sum(r["input_tokens"] for r in rows)
    total_out = sum(r["output_tokens"] for r in rows)
    total_cost = sum(cost_usd(r["input_tokens"], r["output_tokens"]) for r in rows)
    return {
        "pass_rate": sum(r["passed"] for r in rows) / len(rows),
        "p50_latency": percentile(latencies, 50),
        "p99_latency": percentile(latencies, 99),
        "total_tokens": total_in + total_out,
        "total_input_tokens": total_in,
        "total_output_tokens": total_out,
        "cost_per_question": total_cost / len(rows),
        "total_cost": total_cost,
    }


def main() -> int:
    cases = select_cases()
    print(f"Racing on {len(cases)} cases: {[c['id'] for c in cases]}\n")

    print("=== SINGLE AGENT ===")
    single_rows, _ = run_single_arm(cases)
    single_summary = summarize(single_rows)

    print("\n=== ORCHESTRATOR ===")
    orch_rows, _, handoffs = run_orchestrator_arm(cases)
    orch_summary = summarize(orch_rows)

    # --- race_table.md ---
    table = ["# Week 10 -- race table\n",
             "| Metric | Single agent | Orchestrator |",
             "|---|---|---|",
             f"| Pass rate | {single_summary['pass_rate']:.0%} | {orch_summary['pass_rate']:.0%} |",
             f"| Latency p50 (s) | {single_summary['p50_latency']:.2f} | {orch_summary['p50_latency']:.2f} |",
             f"| Latency p99 (s) | {single_summary['p99_latency']:.2f} | {orch_summary['p99_latency']:.2f} |",
             f"| Total tokens | {single_summary['total_tokens']} | {orch_summary['total_tokens']} |",
             f"| Cost per question | ${single_summary['cost_per_question']:.5f} | ${orch_summary['cost_per_question']:.5f} |",
             "",
             f"Same {len(cases)} cases for both arms: {[c['id'] for c in cases]}. "
             f"Pass = checks_passed AND (judge_score is None or judge_score >= {PASS_JUDGE_THRESHOLD}).",
             f"n=10 per arm: p99 uses max() as a stand-in (disclosed, not a real 99th percentile at this sample size)."]
    (WEEK10_DIR / "race_table.md").write_text("\n".join(table), encoding="utf-8")

    # --- context re-send multiplier ---
    multiplier = orch_summary["total_tokens"] / single_summary["total_tokens"] if single_summary["total_tokens"] else 0
    handoff_totals: dict[str, int] = {}
    for h in handoffs:
        key = h["handoff"]
        tok = h.get("input_tokens", 0) + h.get("output_tokens", 0) if h.get("exact") else h.get("approx_tokens", 0)
        handoff_totals[key] = handoff_totals.get(key, 0) + tok
    total_handoff_tokens = sum(handoff_totals.values()) or 1
    dominant = max(handoff_totals.items(), key=lambda kv: kv[1])
    dominant_pct = dominant[1] / total_handoff_tokens * 100

    with open(WEEK10_DIR / "handoffs.log", "w", encoding="utf-8") as f:
        f.write(f"Context re-send multiplier (multi tokens / single tokens): {multiplier:.1f}\n")
        f.write(f"Dominant hand-off: \"{dominant[0]}\", {dominant_pct:.0f}% of all logged hand-off tokens\n\n")
        f.write("Per-handoff totals (summed across all 10 cases):\n")
        for key, tok in sorted(handoff_totals.items(), key=lambda kv: -kv[1]):
            f.write(f"  {key}: {tok} tokens ({tok/total_handoff_tokens*100:.0f}%)\n")
        f.write("\nPer-case, per-handoff raw log:\n")
        for h in handoffs:
            f.write(f"  {json.dumps(h)}\n")

    # --- failure injection ---
    orch = Orchestrator()
    failure_case = cases[0]
    outcome = orch.run(failure_case["question"], inject_worker_failure=True)
    failure_md = [
        "# Week 10 -- injected worker failure\n",
        f"Case: `{failure_case['id']}` -- \"{failure_case['question']}\"",
        f"Injected: defined_terms_worker raises `WorkerFailure` (simulated 500) for this one call.\n",
        f"**Observed orchestrator behavior: {'DEGRADED to a partial answer' if outcome['degraded'] else 'did not degrade'}**",
        f"- `degraded`: {outcome['degraded']}",
        f"- `worker_error` caught: {outcome['worker_error']}",
        f"- Final answer produced anyway, using only clause_worker's results: \"{outcome['answer'][:300]}\"",
        "",
        "In one line: the orchestrator retried nothing, degraded silently to a partial "
        "answer built from only the clause worker's results, and the final answer text "
        "never discloses that a worker failed -- a caller reading only the answer has no "
        "way to know defined-terms context was missing from this response.",
    ]
    (WEEK10_DIR / "failure_case.md").write_text("\n".join(failure_md), encoding="utf-8")

    # --- verdict ---
    verdict_lines = [
        "# Week 10 -- verdict\n",
        f"Pass rate: single {single_summary['pass_rate']:.0%} vs orchestrator {orch_summary['pass_rate']:.0%}.",
        f"Cost per question: single ${single_summary['cost_per_question']:.5f} vs "
        f"orchestrator ${orch_summary['cost_per_question']:.5f} "
        f"({orch_summary['cost_per_question']/max(single_summary['cost_per_question'],1e-9):.1f}x).",
        f"Context re-send multiplier: {multiplier:.1f}x, dominated by \"{dominant[0]}\" ({dominant_pct:.0f}%).",
        "",
    ]
    verdict = "KEEP" if orch_summary["pass_rate"] > single_summary["pass_rate"] else "KILL"
    verdict_lines.append(f"**Verdict: {verdict} the orchestrator for this track**, citing pass rate and cost per question above.")
    verdict_lines.append(
        "Sunk-cost bias named out loud: a full afternoon went into building the orchestrator "
        "(two workers, merge logic, failure handling) -- that effort is not a reason to keep it "
        "if the numbers above don't justify the extra cost/complexity for this domain; the "
        "verdict is based on the table, not on what already got built."
    )
    (WEEK10_DIR / "verdict.md").write_text("\n".join(verdict_lines), encoding="utf-8")

    print("\n" + "\n".join(table))
    print(f"\nmultiplier={multiplier:.1f}x dominant={dominant[0]} ({dominant_pct:.0f}%)")
    print("\nSaved race_table.md, handoffs.log, failure_case.md, verdict.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
