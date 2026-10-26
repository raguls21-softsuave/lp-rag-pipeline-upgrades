"""
Week 10 Task Set F: race the single agent against the orchestrator on the SAME
10 Week-6 eval cases (week10/case_selection.py), graded by the SAME Week 6
rule checks + judge.

    python -m agent_loops.week10.race            # run (resumable), judge, write the report files
    python -m agent_loops.week10.race --report   # rewrite the report files from saved results only

Run from Rag/ with the web app stopped (one process may open the index).

Measurement design, so the four numbers mean something:
  - Phase 1 runs both arms, alternating per case, with a cool-down between runs
    so Groq's 8k tokens-per-minute window resets: latency then measures the arm,
    not the rate limiter. Any rate-limit wait that still happens is recorded per run.
  - Phase 2 judges every answer afterwards (the judge's tokens are the same for both
    arms and are NOT counted in either arm's cost).
  - Everything is saved after each step (week10/results/), so the daily token cap
    pausing the run loses nothing.
"""

from __future__ import annotations
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

RAG_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAG_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(RAG_ROOT / ".env")

import groq  # noqa: E402
import src  # noqa: E402,F401  (puts agent_loops on sys.path)
from llm.groq_client import _WAIT_PATTERN  # noqa: E402

from agent_loops.week10.case_selection import select_cases  # noqa: E402

WEEK10_DIR = Path(__file__).parent
RESULTS = WEEK10_DIR / "results"
PASS_JUDGE_THRESHOLD = 4
COOL_DOWN_SECONDS = 45
FAILURE_CASE_ID = "q07"  # "...before Delivery of the AI System..." -- 'Delivery' is a defined term
ARMS = ("single", "orchestrator")


def _with_rate_limit_retry(fn, *args):
    """Runs fn, sitting out Groq 429s using Groq's own suggested wait. Returns
    (result, seconds spent waiting) so throttling is reported, not hidden in latency."""
    waited = 0.0
    for _ in range(8):
        try:
            return fn(*args), waited
        except groq.RateLimitError as error:
            match = _WAIT_PATTERN.search(str(error))
            wait = (float(match.group(1) or 0) * 60 + float(match.group(2)) + 2) if match else 30
            print(f"   rate limited, waiting {wait:.0f}s", flush=True)
            time.sleep(wait)
            waited += wait
    raise RuntimeError("still rate limited after 8 attempts")


def _load(name: str) -> dict:
    path = RESULTS / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _save(name: str, data: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(data, indent=2), encoding="utf-8")


# --- phase 1: run both arms --------------------------------------------------
def run_arms(cases: list[dict]) -> None:
    from src.agent.chat_agent import build_chat_agent
    from src.services.shared import rag_service

    from agent_loops.week10.orchestrator import Orchestrator

    retriever = rag_service.retriever
    orchestrator = Orchestrator(retriever)
    runs = _load("runs")
    for case in cases:
        for arm in ARMS:
            key = f"{case['id']}:{arm}"
            if key in runs:
                continue
            print(f"[{arm}] {case['id']} {case['question'][:70]}", flush=True)
            start = time.time()
            if arm == "single":
                out, waited = _with_rate_limit_retry(lambda q: build_chat_agent(retriever).ask(q), case["question"])
            else:
                out, waited = _with_rate_limit_retry(orchestrator.run, case["question"])
            elapsed = time.time() - start
            runs[key] = {
                "case_id": case["id"], "arm": arm, "question": case["question"],
                "answer": out["answer"], "refused": out["refused"],
                "sources": [{"source": s["source"], "heading": s["heading"], "text": s["text"]} for s in out["sources"]],
                "retrieved": [{"source": h["source"], "heading": h["heading"], "page": h.get("page", ""), "text": h["text"]}
                              for h in out["retrieved"]],
                "invalid_citations": out["invalid_citations"],
                "input_tokens": out["usage"]["input_tokens"], "output_tokens": out["usage"]["output_tokens"],
                "cost_usd": out["cost_usd"],
                "latency_seconds": round(elapsed - waited, 2), "rate_limit_wait_seconds": round(waited, 1),
                "tool_call_sequence": out.get("tool_call_sequence"),
                "handoffs": out.get("handoffs"), "plan": out.get("plan"),
            }
            _save("runs", runs)
            print(f"   {runs[key]['input_tokens'] + runs[key]['output_tokens']} tokens, "
                  f"{runs[key]['latency_seconds']}s", flush=True)
            time.sleep(COOL_DOWN_SECONDS)


def run_failure_injection(cases: list[dict]) -> None:
    if _load("failure"):
        return
    from src.services.shared import rag_service

    from agent_loops.week10.orchestrator import Orchestrator

    case = next(c for c in cases if c["id"] == FAILURE_CASE_ID)
    print(f"[failure injection] {case['id']} defined-terms worker -> HTTP 500", flush=True)
    out, waited = _with_rate_limit_retry(Orchestrator(rag_service.retriever, fail_defined_terms=True).run, case["question"])
    _save("failure", {"case_id": case["id"], "question": case["question"], "answer": out["answer"],
                      "refused": out["refused"], "plan": out["plan"], "handoffs": out["handoffs"],
                      "defined_terms_status": out["defined_terms_status"],
                      "unchecked_terms_used": out["unchecked_terms_used"],
                      "input_tokens": out["usage"]["input_tokens"], "output_tokens": out["usage"]["output_tokens"]})
    time.sleep(COOL_DOWN_SECONDS)


# --- phase 2: judge -------------------------------------------------------------
def judge_all(cases: list[dict]) -> None:
    from evals.checks import run_checks
    from evals.judge import judge_answer

    runs, grades = _load("runs"), _load("grades")
    by_id = {c["id"]: c for c in cases}
    for key, run in runs.items():
        if key in grades:
            continue
        case = by_id[run["case_id"]]
        trace = {"answer": run["answer"], "refused": run["refused"], "cited_sources": run["sources"],
                 "invalid_citations": run["invalid_citations"]}
        checks = run_checks(trace, case)
        judge = None
        if case["expects"] == "answer" and not run["refused"]:
            sources_text = "\n\n".join(f"[S{n}] {h['source']} > {h['heading']}\n{h['text']}"
                                       for n, h in enumerate(run["retrieved"], start=1))
            judge, _ = _with_rate_limit_retry(judge_answer, case["question"], run["answer"], sources_text)
        score = judge["score"] if judge else None
        grades[key] = {"checks": checks, "checks_passed": all(checks.values()), "judge_score": score,
                       "judge_reason": judge["reason"] if judge else None,
                       "passed": all(checks.values()) and (score is None or score >= PASS_JUDGE_THRESHOLD)}
        _save("grades", grades)
        print(f"[judge] {key}: passed={grades[key]['passed']} score={score}", flush=True)
        time.sleep(8)


def regrade(cases: list[dict]) -> None:
    """Re-applies the CURRENT rule checks to saved answers (no model calls). The
    judge scores are kept. The first time, the original strict result is preserved
    as `passed_strict`, so the report can show both."""
    from evals.checks import run_checks

    runs, grades = _load("runs"), _load("grades")
    by_id = {c["id"]: c for c in cases}
    for key, grade in grades.items():
        run, case = runs[key], by_id[runs[key]["case_id"]]
        grade.setdefault("passed_strict", grade["passed"])
        trace = {"answer": run["answer"], "refused": run["refused"], "cited_sources": run["sources"],
                 "invalid_citations": run["invalid_citations"]}
        grade["checks"] = run_checks(trace, case)
        grade["checks_passed"] = all(grade["checks"].values())
        score = grade["judge_score"]
        grade["passed"] = grade["checks_passed"] and (score is None or score >= PASS_JUDGE_THRESHOLD)
    _save("grades", grades)


# --- report files ------------------------------------------------------------------
def _pct(values: list[float], p: int) -> float:
    return statistics.quantiles(values, n=100, method="inclusive")[p - 1]


def write_reports(cases: list[dict]) -> None:
    runs, grades, failure = _load("runs"), _load("grades"), _load("failure")
    ids = [c["id"] for c in cases]
    summary = {}
    for arm in ARMS:
        rows = [runs[f"{i}:{arm}"] for i in ids if f"{i}:{arm}" in runs]
        graded = [grades[f"{i}:{arm}"] for i in ids if f"{i}:{arm}" in grades]
        latencies = [r["latency_seconds"] for r in rows]
        tokens = [r["input_tokens"] + r["output_tokens"] for r in rows]
        summary[arm] = {
            "n": len(rows), "n_graded": len(graded),
            "pass_rate": sum(g["passed"] for g in graded) / len(graded) if graded else None,
            "pass_rate_strict": (sum(g.get("passed_strict", g["passed"]) for g in graded) / len(graded)) if graded else None,
            "p50": _pct(latencies, 50) if len(latencies) > 1 else None,
            "p99": _pct(latencies, 99) if len(latencies) > 1 else None,
            "total_tokens": sum(tokens), "mean_tokens": statistics.mean(tokens) if tokens else 0,
            "cost_per_question": statistics.mean(r["cost_usd"] for r in rows) if rows else 0,
            "rate_limit_wait": sum(r["rate_limit_wait_seconds"] for r in rows),
        }
    s, o = summary["single"], summary["orchestrator"]
    fmt = lambda v, f: "n/a" if v is None else format(v, f)  # noqa: E731

    table = [
        "# Week 10 -- race table", "",
        f"Same {len(ids)} Week-6 cases for both arms: {', '.join(ids)}. Same Week 6 rule checks + judge.",
        f"Pass = all rule checks pass AND (no judge needed, or judge score >= {PASS_JUDGE_THRESHOLD}/5).", "",
        "| Metric | Single agent | Orchestrator |", "|---|---|---|",
        f"| Pass rate | {fmt(s['pass_rate'], '.0%')} | {fmt(o['pass_rate'], '.0%')} |",
        f"| (pass rate with Week 6's checker as it was) | ({fmt(s['pass_rate_strict'], '.0%')}) | ({fmt(o['pass_rate_strict'], '.0%')}) |",
        f"| Latency p50 (s) | {fmt(s['p50'], '.1f')} | {fmt(o['p50'], '.1f')} |",
        f"| Latency p99 (s) | {fmt(s['p99'], '.1f')} | {fmt(o['p99'], '.1f')} |",
        f"| Total tokens | {s['total_tokens']:,} | {o['total_tokens']:,} |",
        f"| Cost per question | ${s['cost_per_question']:.5f} | ${o['cost_per_question']:.5f} |", "",
        "Single agent = the LangGraph chat agent (list_sections / read_section / search_contracts).",
        "Orchestrator = LangGraph plan -> clause worker || defined-terms worker -> synthesizer.",
        "Tokens and cost count only the arm's own LLM calls; the judge is identical for both and excluded.",
        "Checker fix (same for both arms, disclosed): Week 6's expected-terms check compared raw text, so",
        "'risk‑management' (U+2011 hyphen) and '4th of July' (U+202F spaces) counted as missing terms.",
        "It now folds typography only -- wording is unchanged ('6 June' still fails the expected term '6th').",
        f"p99 over n={s['n']} is interpolated between the two slowest runs -- with 10 samples it is close to the max.",
        f"Rate-limit waits removed from latency (and reported): single {s['rate_limit_wait']:.0f}s, "
        f"orchestrator {o['rate_limit_wait']:.0f}s.", "",
        "| Case | Question | Single: pass / tokens / s | Orchestrator: pass / tokens / s |", "|---|---|---|---|",
    ]
    for c in cases:
        cells = []
        for arm in ARMS:
            r, g = runs.get(f"{c['id']}:{arm}"), grades.get(f"{c['id']}:{arm}")
            cells.append("not run" if not r else
                         f"{'pass' if g and g['passed'] else ('FAIL' if g else '?')} / "
                         f"{r['input_tokens'] + r['output_tokens']:,} / {r['latency_seconds']}")
        table.append(f"| {c['id']} | {c['question'][:60]} | {cells[0]} | {cells[1]} |")
    (WEEK10_DIR / "race_table.md").write_text("\n".join(table) + "\n", encoding="utf-8")

    # hand-off log + multiplier
    totals: dict[str, int] = {}
    lines = ["# Week 10 -- hand-off log (orchestrator). Exact billed tokens per hand-off, from the API's usage field.", ""]
    for i in ids:
        r = runs.get(f"{i}:orchestrator")
        if not r:
            continue
        lines.append(f"## {i}: {r['question']}")
        lines.append(f"   plan: sub_question={r['plan']['sub_question']!r} defined_terms={r['plan']['defined_terms']}")
        for h in r["handoffs"]:
            totals[h["handoff"]] = totals.get(h["handoff"], 0) + h["tokens"]
            lines.append(f"   {h['handoff']:<40} tokens={h['tokens']:>6} (in {h['input_tokens']}, out {h['output_tokens']})"
                         f"  payload_chars={h['payload_chars']:>6}  status={h['status']}")
        single = runs.get(f"{i}:single")
        if single:
            lines.append(f"   [single agent, same case] tokens={single['input_tokens'] + single['output_tokens']} "
                         f"tools={single['tool_call_sequence']}")
        lines.append("")
    multiplier = o["total_tokens"] / s["total_tokens"] if s["total_tokens"] else 0
    grand = sum(totals.values()) or 1
    dominant, dominant_tokens = max(totals.items(), key=lambda kv: kv[1]) if totals else ("n/a", 0)
    head = [
        f"Context re-send multiplier (orchestrator tokens / single-agent tokens): {multiplier:.1f}x "
        f"({o['total_tokens']:,} / {s['total_tokens']:,})",
        f"Dominant hand-off: \"{dominant}\", {dominant_tokens / grand:.0%} of all orchestrator tokens",
        "", "Per-hand-off totals across all cases:",
        *[f"  {name:<40} {tok:>7} tokens  {tok / grand:>4.0%}" for name, tok in sorted(totals.items(), key=lambda kv: -kv[1])],
        "", "",
    ]
    (WEEK10_DIR / "handoffs.log").write_text("\n".join(head + lines), encoding="utf-8")

    if failure:
        retries = [h for h in failure["handoffs"] if h["handoff"] == "orchestrator -> defined_terms_worker"]
        used = failure["unchecked_terms_used"]
        disclosed = any(w in failure["answer"].lower() for w in ("could not be checked", "not be verified", "could not verify",
                                                                  "unable to verify", "definition", "not checked"))
        if failure["refused"]:
            behaviour = "DEGRADED: it refused rather than answer without the definition."
        elif used and not disclosed:
            behaviour = (f"LIED: it used {used} in the answer without ever looking the definition up, "
                         "and did not say so.")
        else:
            behaviour = ("RETRIED once, then DEGRADED to a partial answer from the clause worker's evidence"
                         + (", and disclosed that the definition could not be checked." if disclosed else
                            ", without needing the defined term."))
        md = [
            "# Week 10 -- injected worker failure", "",
            f"Case `{failure['case_id']}`: \"{failure['question']}\"",
            f"Planner asked the defined-terms worker for: {failure['plan']['defined_terms'] or 'nothing'}",
            "Injected: the defined-terms worker returns HTTP 500 on every attempt for this case.", "",
            f"**In one line: {behaviour}**", "",
            "What the log shows:",
            *[f"- attempt {h.get('attempt', '-')}: {h['status']}" for h in retries],
            f"- defined_terms_status = {failure['defined_terms_status']}",
            f"- defined terms used in the answer without a lookup: {used or 'none'}", "",
            "Final answer:", "", "> " + failure["answer"].replace("\n", "\n> "), "",
            "Reading of this result:",
            "- The orchestrator's policy is retry once, then degrade. Both 500s are in the log, then it degraded.",
            "- On degrade it TOLD the synthesizer the lookup failed and to say so if the answer depends on a definition.",
            "  The synthesizer ignored that and answered as if nothing was missing, using the defined terms above.",
            "- The detector is strict: it counts a defined term used without a lookup, even when the wording is",
            "  plain (\"the Supplier\"). The behaviour that matters is the missing disclosure, not the word count.",
            "- Fix: disclose in CODE, not in the prompt -- append \"Note: definitions for X could not be checked\"",
            "  to the answer whenever defined_terms_status == failed. Prompt-only disclosure is not dependable.",
        ]
        (WEEK10_DIR / "failure_case.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    _save("summary", {"summary": summary, "multiplier": round(multiplier, 1), "dominant_handoff": dominant,
                      "dominant_share": round(dominant_tokens / grand, 3), "handoff_totals": totals})
    print("\n".join(table[:13]))
    print(head[0]); print(head[1])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="store_true", help="only rewrite the report files from saved results")
    parser.add_argument("--regrade", action="store_true", help="re-apply the rule checks to saved answers, then report")
    args = parser.parse_args()
    cases = select_cases()
    if args.regrade:
        regrade(cases)
    elif not args.report:
        run_arms(cases)
        run_failure_injection(cases)
        judge_all(cases)
    write_reports(cases)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
