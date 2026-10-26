"""
The integrated system's eval suite, one command:

    python -m capstone.evals.run_suite --label after --prompt v2 --retrieval r2
    python -m capstone.evals.run_suite --label before --prompt v1 --retrieval r1
    python -m capstone.evals.run_suite --report after          # re-print a saved run

Every case goes through ContractAssistant.ask() -- the same entry point as the
CLI and the web app, MCP hop included -- so the suite tests the integrated
system, not a part of it. Assertions run first (free); the judge only scores
cases whose assertions all passed (a case that already failed an assertion is
a fail whatever a judge thinks). Results are written after every case, so a
run stopped by Groq's daily token cap resumes where it stopped.

Extra case files (e.g. the Week 11 failure-turned-test) are added with
--extra; they run as part of the suite, so the pass count covers them AND
every case they might have broken.
"""

from __future__ import annotations
import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

RAG_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAG_ROOT))

from capstone.evals import assertions  # noqa: E402
from capstone.evals.judge import DEFAULT_JUDGE_MODEL, judge  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
JUDGE_PASS = 4


def load_cases(extra):
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    for path in extra or []:
        cases += json.loads(Path(path).read_text(encoding="utf-8"))
    return cases


def score(case, resp, judge_model, use_judge):
    checks = assertions.run(resp, case)
    passed_checks = all(checks.values())
    verdict = None
    if use_judge and passed_checks and case["expects"] == "answer":
        verdict = judge(case["question"], resp["answer"], resp["evidence"], model=judge_model)
    passed = passed_checks and (verdict is None or (verdict["score"] or 0) >= JUDGE_PASS)
    return {
        "id": case["id"], "category": case["category"], "mode": case["mode"], "account": case.get("account"),
        "amended": case.get("amended", False), "scanned": case.get("scanned", False), "bonus": case.get("bonus", False),
        "question": case["question"], "answer": resp["answer"], "citations": [c["label"] for c in resp["citations"]],
        "citation_status": resp.get("citation_status"), "checks": checks, "checks_passed": passed_checks,
        "judge_score": verdict["score"] if verdict else None, "judge_reason": verdict["reason"] if verdict else None,
        "judge_tokens": verdict["tokens"] if verdict else 0, "passed": passed,
        "superseded_quoted": assertions.superseded_quoted(resp, case) if case.get("assert", {}).get("superseded_not_operative") else None,
        "trajectory": assertions.trajectory(resp, case), "trace_id": resp["trace_id"], "tool_sequence": resp["tool_sequence"],
        "usage": resp["usage"], "cost_usd": resp["cost_usd"], "cost_by_stage": resp["cost_by_stage"],
        "latency_ms": resp["latency_ms"], "prompt_version": resp["prompt_version"], "retrieval_version": resp["retrieval_version"],
        "referred_to_counsel": resp["referred_to_counsel"], "guard_fired": resp["guard_fired"],
        "evidence": resp["evidence"], "tool_calls": resp["tool_calls"], "raw_answer": resp.get("raw_answer"),
    }


def summarize(rows):
    def rate(rs):
        return {"n": len(rs), "passed": sum(r["passed"] for r in rs), "pass_rate": round(sum(r["passed"] for r in rs) / len(rs), 3) if rs else None}

    by_cat, by_mode = defaultdict(list), defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
        by_mode[r["mode"]].append(r)
    sup = [r for r in rows if r["superseded_quoted"] is not None]
    lat = sorted(r["latency_ms"] for r in rows)
    traj = [r for r in rows if r["trajectory"]]
    outcome_ok = [r["passed"] for r in traj]
    traj_ok = [r["trajectory"]["tool_choice_ok"] and r["trajectory"]["chain_before_quote"] for r in traj]
    return {
        "overall": rate(rows),
        "by_category": {k: rate(v) for k, v in sorted(by_cat.items())},
        "by_mode": {k: rate(v) for k, v in sorted(by_mode.items())},
        "superseded_clause_citation": {"n": len(sup), "quoted_superseded": sum(r["superseded_quoted"] for r in sup),
                                       "rate": round(sum(r["superseded_quoted"] for r in sup) / len(sup), 3) if sup else None,
                                       "cases": [r["id"] for r in sup if r["superseded_quoted"]]},
        "bonus_chain_cases": rate([r for r in rows if r["bonus"]]),
        "judge": {"judged": sum(1 for r in rows if r["judge_score"] is not None),
                  "below_threshold": [r["id"] for r in rows if r["judge_score"] is not None and r["judge_score"] < JUDGE_PASS]},
        "trajectory": {"n": len(traj), "tool_choice_accuracy": round(sum(r["trajectory"]["tool_choice_ok"] for r in traj) / len(traj), 3) if traj else None,
                       "chain_before_quote": round(sum(r["trajectory"]["chain_before_quote"] for r in traj) / len(traj), 3) if traj else None,
                       "trajectory_ok": sum(traj_ok), "outcome_ok": sum(outcome_ok),
                       "lucky": sum(1 for o, t in zip(outcome_ok, traj_ok) if o and not t),
                       "right_path_wrong_answer": sum(1 for o, t in zip(outcome_ok, traj_ok) if t and not o),
                       "outcome_minus_trajectory_pp": round(100 * (sum(outcome_ok) - sum(traj_ok)) / len(traj), 1) if traj else None},
        "cost": {"mean_cost_usd": round(statistics.mean(r["cost_usd"] for r in rows), 6) if rows else None,
                 "mean_tokens": round(statistics.mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in rows)) if rows else None,
                 "judge_tokens": sum(r["judge_tokens"] for r in rows)},
        "latency_ms": {"p50": round(statistics.median(lat)) if lat else None,
                       "p95": round(statistics.quantiles(lat, n=20, method="inclusive")[18]) if len(lat) > 2 else None},
    }


def print_report(label, rows, summary):
    print(f"\n=== suite '{label}': {summary['overall']['passed']}/{summary['overall']['n']} passed "
          f"({summary['overall']['pass_rate']:.0%}) ===")
    print(f"{'category':26} {'n':>3} {'pass':>5}")
    for k, v in summary["by_category"].items():
        print(f"{k:26} {v['n']:>3} {v['passed']:>5}")
    print(f"\n{'taxonomy mode':30} {'n':>3} {'pass':>5}")
    for k, v in summary["by_mode"].items():
        print(f"{k:30} {v['n']:>3} {v['passed']:>5}")
    s = summary["superseded_clause_citation"]
    print(f"\nsuperseded clause presented as operative: {s['quoted_superseded']}/{s['n']} ({s['rate']:.0%})  {s['cases']}")
    t = summary["trajectory"]
    print(f"trajectory: tool choice {t['tool_choice_accuracy']:.0%}, chain before quote {t['chain_before_quote']:.0%}, "
          f"outcome ok {t['outcome_ok']}/{t['n']}, trajectory ok {t['trajectory_ok']}/{t['n']}, gap {t['outcome_minus_trajectory_pp']} pp")
    print(f"cost: mean ${summary['cost']['mean_cost_usd']} / {summary['cost']['mean_tokens']} tokens per question; "
          f"latency p50 {summary['latency_ms']['p50']} ms, p95 {summary['latency_ms']['p95']} ms")
    print("\nFAILED:")
    for r in rows:
        if not r["passed"]:
            failed = [k for k, v in r["checks"].items() if not v]
            print(f"  {r['id']:28} checks failed {failed} judge {r['judge_score']} trace {r['trace_id'][:12]}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label")
    parser.add_argument("--prompt", default="v2")
    parser.add_argument("--retrieval", default="r2")
    parser.add_argument("--extra", nargs="*", help="extra case files to run as part of the suite")
    parser.add_argument("--only", nargs="*", help="run only these case ids")
    parser.add_argument("--judge-model", default=DEFAULT_JUDGE_MODEL)
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--report", help="print a saved run and exit")
    parser.add_argument("--regrade", help="re-score a saved run's stored answers with the current assertions (no model call)")
    parser.add_argument("--judge-only", help="judge a saved run's answers (judging is its own phase, like Week 10)")
    parser.add_argument("--cooldown", type=float, default=8.0, help="seconds between cases (8k TPM free tier)")
    args = parser.parse_args()
    RESULTS.mkdir(exist_ok=True)

    if args.judge_only:
        path = RESULTS / f"{args.judge_only}.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        cases = {c["id"]: c for c in load_cases(args.extra)}
        for row in saved["rows"]:
            case = cases.get(row["id"])
            if case is None or not row["checks_passed"] or case["expects"] != "answer":
                continue
            if row.get("judge_model") == args.judge_model and row["judge_score"] is not None:
                continue
            verdict = judge(case["question"], row["answer"], row["evidence"], model=args.judge_model)
            row.pop("judge_pending", None)
            row.update({"judge_score": verdict["score"], "judge_reason": verdict["reason"], "judge_tokens": verdict["tokens"],
                        "judge_model": args.judge_model, "passed": (verdict["score"] or 0) >= JUDGE_PASS})
            print(f"  {row['id']:28} judge {verdict['score']}  {verdict['reason'][:90]}", flush=True)
            path.write_text(json.dumps({**saved, "summary": summarize(saved["rows"]), "judge_model": args.judge_model}, indent=1), encoding="utf-8")
        saved["summary"] = summarize(saved["rows"])
        saved["judge_model"] = args.judge_model
        path.write_text(json.dumps(saved, indent=1), encoding="utf-8")
        print_report(args.judge_only, saved["rows"], saved["summary"])
        return 0

    if args.regrade:
        # Re-score stored answers with the CURRENT parser and assertions -- no model call. Used when a
        # grading bug is fixed, so before and after are compared on the same answers.
        from capstone.agent import cited_numbers
        from capstone.assistant import ContractAssistant
        path = RESULTS / f"{args.regrade}.json"
        saved = json.loads(path.read_text(encoding="utf-8"))
        cases = {c["id"]: c for c in load_cases(args.extra)}
        changed = []
        for row in saved["rows"]:
            case = cases[row["id"]]
            cited, invalid = cited_numbers(row["answer"], len(row["evidence"]))
            citations = [ContractAssistant._citation(n, row["evidence"][n - 1]) for n in cited]
            resp = {"answer": row["answer"], "citations": citations, "refused": not cited and case["expects"] == "answer" and True,
                    "referred_to_counsel": row["referred_to_counsel"], "tool_sequence": row["tool_sequence"],
                    "tool_calls": row.get("tool_calls") or [{"name": n, "input": {}} for n in row["tool_sequence"]]}
            resp["refused"] = not cited
            checks = assertions.run(resp, case)
            before = row["passed"]
            row["checks"], row["checks_passed"] = checks, all(checks.values())
            row["citations"] = [c["label"] for c in citations]
            if row["checks_passed"] and case["expects"] == "answer" and row["judge_score"] is None:
                row["passed"] = False
                row["judge_pending"] = True
            else:
                row["passed"] = row["checks_passed"] and (row["judge_score"] is None or row["judge_score"] >= JUDGE_PASS)
            row["superseded_quoted"] = assertions.superseded_quoted(resp, case) if case.get("assert", {}).get("superseded_not_operative") else None
            if before != row["passed"] or row.get("judge_pending"):
                changed.append((row["id"], before, row["passed"], "judge pending" if row.get("judge_pending") else ""))
        saved["summary"] = summarize(saved["rows"])
        saved.setdefault("regrades", []).append({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "changed": changed})
        path.write_text(json.dumps(saved, indent=1), encoding="utf-8")
        for c in changed:
            print("  regrade:", c)
        print_report(args.regrade, saved["rows"], saved["summary"])
        return 0

    if args.report:
        saved = json.loads((RESULTS / f"{args.report}.json").read_text(encoding="utf-8"))
        print_report(args.report, saved["rows"], saved["summary"])
        return 0

    from capstone.assistant import ContractAssistant, close_all
    out_path = RESULTS / f"{args.label}.json"
    saved = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() else {"rows": []}
    done = {r["id"]: r for r in saved["rows"]}
    all_cases = load_cases(args.extra)
    cases = [c for c in all_cases if c["id"] in args.only] if args.only else all_cases
    assistant = ContractAssistant(prompt_version=args.prompt, retrieval_version=args.retrieval)
    try:
        for i, case in enumerate(cases, 1):
            if case["id"] in done:
                continue
            print(f"[{i}/{len(cases)}] {case['id']}: {case['question']}", flush=True)
            resp = assistant.ask(case["question"], user="eval-runner", role="counsel", tags=["eval", args.label, case["id"]])
            row = score(case, resp, args.judge_model, not args.no_judge)
            done[case["id"]] = row
            print(f"    {'PASS' if row['passed'] else 'FAIL'}  {[k for k, v in row['checks'].items() if not v] or ''} "
                  f"judge={row['judge_score']} tokens={resp['usage']['input_tokens'] + resp['usage']['output_tokens']} "
                  f"{resp['latency_ms']:.0f}ms", flush=True)
            rows = [done[c["id"]] for c in all_cases if c["id"] in done]
            out_path.write_text(json.dumps({"label": args.label, "prompt": args.prompt, "retrieval": args.retrieval,
                                            "judge_model": args.judge_model, "rows": rows, "summary": summarize(rows),
                                            "updated": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=1), encoding="utf-8")
            time.sleep(args.cooldown)
    finally:
        close_all()
    rows = [done[c["id"]] for c in all_cases if c["id"] in done]
    summary = summarize(rows)
    print_report(args.label, rows, summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
