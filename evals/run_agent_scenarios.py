"""
Runs the 10 chat scenarios (evals/agent_scenarios.py) through each answer
path and grades them -- the Week 8 method applied to the chatbot:

    fixed   rag_service.ask()   retrieve -> gate -> generate (code decides)
    agent   LangGraph agent     plan -> table of contents -> read -> verify (the model decides)

v1 (the retired search-only agent, the "before") is kept as recorded
results only -- its code was removed, so it is reported but not re-runnable.

    python -m evals.run_agent_scenarios                 # both arms
    python -m evals.run_agent_scenarios --arms agent    # one arm
    python -m evals.run_agent_scenarios --summary       # print saved results only

Run from Rag/ with the web app STOPPED (Qdrant's embedded mode allows one
process at a time). Results: evals/agent_results/<arm>.json, saved after
every case so a rate-limit crash never loses finished work.
"""

from __future__ import annotations
import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from src.agent.chat_agent import build_chat_agent, fixed_path_steps  # noqa: E402
from src.services.llm_service import CITATION_RE  # noqa: E402
from evals.agent_scenarios import SCENARIOS, SCENARIOS_BY_ID, grade, grade_raw, seen_evidence  # noqa: E402

RESULTS_DIR = Path(__file__).parent / "agent_results"
ARMS = {
    "fixed": "Fixed path (retrieve -> gate -> generate)",
    "agent": "Agent (LangGraph: plan -> read sections -> verify)",
}
RECORDED_ONLY = {"v1": "Agent v1, retired (search only) -- the before"}
REPORT_ARMS = {"fixed": ARMS["fixed"], **RECORDED_ONLY, "agent": ARMS["agent"]}
_PRICE = (0.15, 0.60)  # openai/gpt-oss-120b, $ per million tokens (input, output)
_LOCK = RESULTS_DIR / ".run.lock"


def _run(arm: str, question: str) -> dict:
    from src.services.shared import rag_service  # opened only when a run needs the index

    if arm == "fixed":
        outcome = rag_service.ask(question)
        usage = outcome["usage"]
        return {**outcome, "steps": fixed_path_steps(outcome), "tool_call_sequence": ["retrieve", "generate"],
                "stopped_reason": "completed",
                "cost_usd": usage["input_tokens"] / 1e6 * _PRICE[0] + usage["output_tokens"] / 1e6 * _PRICE[1]}
    return build_chat_agent(rag_service.retriever).ask(question)


def _row(arm: str, scenario, outcome: dict, elapsed: float) -> dict:
    heading = lambda h: f"{h['heading'][:60]} ({h['page']})"  # noqa: E731
    return {
        "scenario_id": scenario.id,
        "category": scenario.category,
        "question": scenario.question,
        "needed_steps": scenario.needed_steps,
        "arm": arm,
        "answer": outcome["answer"],
        "refused": outcome["refused"],
        "refused_by": outcome.get("refused_by"),
        "seen": [heading(h) for h in seen_evidence(outcome)],
        "cited": [heading(h) for h in outcome["sources"]],
        "tool_call_sequence": outcome["tool_call_sequence"],
        "steps": outcome["steps"],
        "stopped_reason": outcome["stopped_reason"],
        "input_tokens": outcome["usage"]["input_tokens"],
        "output_tokens": outcome["usage"]["output_tokens"],
        "cost_usd": round(outcome["cost_usd"], 6),
        "elapsed_seconds": round(elapsed, 1),
        # raw inputs to the grader, so the row can be re-graded offline
        "invalid_citations": outcome["invalid_citations"],
        "seen_texts": [h["text"] for h in seen_evidence(outcome)],
        "cited_texts": [h["text"] for h in outcome["sources"]],
        **grade(scenario, outcome),
    }


def regrade(row: dict) -> dict:
    """Re-applies the current grader to a saved row. Rows saved before raw
    texts were stored fall back to their recorded evidence flags (the
    required passage itself stands in for the text it was found in)."""
    scenario = SCENARIOS_BY_ID[row["scenario_id"]]
    if "seen_texts" in row:
        # [S#] numbering is the order of the seen passages, so citations can be
        # re-parsed from the saved answer with the CURRENT citation parser.
        seen = row["seen_texts"]
        numbers: list[int] = []
        invalid = []
        for tag in CITATION_RE.findall(row["answer"].replace("\u200b", "")):
            n = int(tag)
            if 1 <= n <= len(seen):
                if n not in numbers:
                    numbers.append(n)
            else:
                invalid.append(f"[S{tag}]")
        cited = [seen[n - 1] for n in numbers]
        row = {**row, "cited_texts": cited, "invalid_citations": invalid, "cited": [row["seen"][n - 1] for n in numbers]}
    else:
        seen = [p for p, ok in row["evidence_seen"].items() if ok] + row["seen"]
        cited = [p for p, ok in row["evidence_cited"].items() if ok] + row["cited"]
        invalid = ["?"] if "invalid_citation" in row["modes"] else []
    return {**row, **grade_raw(scenario, row["answer"], row["refused"], invalid, seen, cited, row["stopped_reason"])}


def summarize(rows: list[dict]) -> dict:
    mode_counts: dict[str, int] = {}
    for r in rows:
        for m in r["modes"]:
            mode_counts[m] = mode_counts.get(m, 0) + 1
    return {
        "n": len(rows),
        "outcome_pass_rate": sum(r["outcome_ok"] for r in rows) / len(rows),
        "trajectory_pass_rate": sum(r["trajectory_ok"] for r in rows) / len(rows),
        "lucky": [r["scenario_id"] for r in rows if r["lucky"]],
        "mode_counts": mode_counts,
        "mean_cost_usd": statistics.mean(r["cost_usd"] for r in rows),
        "mean_tokens": statistics.mean(r["input_tokens"] + r["output_tokens"] for r in rows),
        "mean_tool_calls": statistics.mean(len(r["tool_call_sequence"]) for r in rows),
        "mean_seconds": statistics.mean(r["elapsed_seconds"] for r in rows),
    }


def run_arm(arm: str) -> dict:
    path = RESULTS_DIR / f"{arm}.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"rows": []}
    done = {r["scenario_id"]: r for r in saved["rows"]}
    rows = []
    for scenario in SCENARIOS:
        if scenario.id in done:
            rows.append(done[scenario.id])
            continue
        print(f"[{arm}] {scenario.id} ...", flush=True)
        start = time.time()
        row = _row(arm, scenario, _run(arm, scenario.question), time.time() - start)
        print(f"   outcome={row['outcome_ok']} path={row['trajectory_ok']} lucky={row['lucky']} "
              f"modes={row['modes']} tools={row['tool_call_sequence']}", flush=True)
        rows.append(row)
        path.write_text(json.dumps({"arm": arm, "label": ARMS[arm], "rows": rows, "summary": summarize(rows)},
                                   indent=2), encoding="utf-8")
        time.sleep(3)
    return summarize(rows)


def _verdict(row: dict | None) -> str:
    if row is None:
        return "not run"
    label = "EARNED" if row["outcome_ok"] and row["trajectory_ok"] else ("LUCKY" if row["lucky"] else "FAIL")
    return label + (f" ({', '.join(row['modes'])})" if row["modes"] else "")


def write_report() -> Path:
    """REPORT.md generated from the saved JSON -- the numbers in the report
    can never drift from the data."""
    arms = {a: json.loads((RESULTS_DIR / f"{a}.json").read_text(encoding="utf-8"))
            for a in REPORT_ARMS if (RESULTS_DIR / f"{a}.json").exists()}
    lines = ["# Chat agent scenario eval -- results", "",
             "Generated by `python -m evals.run_agent_scenarios --report` from `evals/agent_results/*.json`.",
             "Outcome = right answer. Path = every passage the answer depends on was read AND cited.",
             "LUCKY = right answer without that evidence.", "",
             "| Arm | Outcome | Path | Lucky | Steps / q | Tokens / q | $ / q | Failure modes |",
             "|---|---|---|---|---|---|---|---|"]
    for arm, d in arms.items():
        s = d["summary"]
        modes = ", ".join(f"{m} x{n}" for m, n in s["mode_counts"].items()) or "none"
        lines.append(f"| {d['label']} | {s['outcome_pass_rate']:.0%} | {s['trajectory_pass_rate']:.0%} | "
                     f"{len(s['lucky'])} | {s['mean_tool_calls']:.1f} | {s['mean_tokens']:.0f} | "
                     f"${s['mean_cost_usd']:.5f} | {modes} |")
    lines += ["", "| Scenario | Question type | " + " | ".join(REPORT_ARMS[a] for a in arms) + " |",
              "|---|---|" + "---|" * len(arms)]
    by_arm = {a: {r["scenario_id"]: r for r in d["rows"]} for a, d in arms.items()}
    for s in SCENARIOS:
        lines.append(f"| `{s.id}` | {s.category} | " + " | ".join(_verdict(by_arm[a].get(s.id)) for a in arms) + " |")
    path = RESULTS_DIR / "REPORT.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def print_summaries() -> None:
    print(f"\n{'arm':<8}{'outcome':>9}{'path':>7}  {'lucky':<40}{'$/q':>9}{'tok/q':>8}{'tools':>7}")
    for arm in REPORT_ARMS:
        path = RESULTS_DIR / f"{arm}.json"
        if not path.exists():
            continue
        s = json.loads(path.read_text(encoding="utf-8"))["summary"]
        print(f"{arm:<8}{s['outcome_pass_rate']:>9.0%}{s['trajectory_pass_rate']:>7.0%}  {','.join(s['lucky']) or '-':<40}"
              f"{s['mean_cost_usd']:>9.5f}{s['mean_tokens']:>8.0f}{s['mean_tool_calls']:>7.1f}   modes={s['mode_counts']}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--arms", nargs="+", choices=list(ARMS), default=list(ARMS))
    parser.add_argument("--regrade-arms", nargs="+", default=list(REPORT_ARMS), help=argparse.SUPPRESS)
    parser.add_argument("--summary", action="store_true", help="print saved results only")
    parser.add_argument("--regrade", action="store_true", help="re-apply the grader to saved rows (no API calls)")
    parser.add_argument("--report", action="store_true", help="write agent_results/REPORT.md from saved rows")
    args = parser.parse_args()
    if args.report:
        print(f"Wrote {write_report()}")
        return 0
    if args.regrade:
        for arm in args.regrade_arms:
            path = RESULTS_DIR / f"{arm}.json"
            if path.exists():
                saved = json.loads(path.read_text(encoding="utf-8"))
                rows = [regrade(r) for r in saved["rows"]]
                path.write_text(json.dumps({**saved, "rows": rows, "summary": summarize(rows)}, indent=2), encoding="utf-8")
        args.summary = True
    if args.summary:
        print_summaries()
        return 0

    RESULTS_DIR.mkdir(exist_ok=True)
    try:  # this Windows machine spawns a duplicate of background commands; the lock makes the copy exit
        fd = os.open(_LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
    except FileExistsError:
        print(f"Another run holds {_LOCK}; exiting (delete it if that process is dead).", file=sys.stderr)
        return 1
    try:
        from src.services.shared import rag_service

        if rag_service.chunk_count() == 0:
            print("The index is empty. Run: python ingest.py")
            return 1
        for arm in args.arms:
            run_arm(arm)
        print_summaries()
        return 0
    finally:
        _LOCK.unlink(missing_ok=True)
        from src.services.shared import rag_service
        rag_service.retriever.vector_store.client.close()


if __name__ == "__main__":
    raise SystemExit(main())
