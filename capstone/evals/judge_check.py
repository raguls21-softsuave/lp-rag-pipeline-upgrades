"""
Re-validating the Week 6 judge on the INTEGRATED system's outputs (capstone
requirement 4: report agreement against hand labels as a number; it must
still clear 85%).

Procedure, in this order:
  1. hand_labels.json is written FIRST: for a sample of real suite outputs, a
     1-5 grade against the corpus ground truth, using the same rubric as the
     judge prompt, with a one-line reason. The judge has not seen them.
  2. this script runs the judge (each model given) on exactly those outputs and
     reports agreement.

Agreement is reported two ways:
  pass/fail agreement   judge >= 4 vs label >= 4 -- what the suite actually uses the judge for
  exact agreement       identical score

    python -m capstone.evals.judge_check --models openai/gpt-oss-120b openai/gpt-oss-20b
"""

from __future__ import annotations
import argparse
import json
from pathlib import Path

from capstone.evals.judge import judge

HERE = Path(__file__).resolve().parent
LABELS = HERE / "hand_labels.json"
OUT = HERE / "results" / "judge_check.json"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--models", nargs="+", default=["openai/gpt-oss-120b"])
    a = p.parse_args()
    labels = json.loads(LABELS.read_text(encoding="utf-8"))
    runs = {}
    previous = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"models": {}}
    report = {"n": len(labels["items"]), "labelled_by": labels["labelled_by"], "labelled_at": labels["labelled_at"],
              "models": previous.get("models", {})}
    for model in a.models:
        rows = []
        for item in labels["items"]:
            run, case_id = item["run"], item["case"]
            if run not in runs:
                runs[run] = {r["id"]: r for r in json.loads((HERE / "results" / f"{run}.json").read_text(encoding="utf-8"))["rows"]}
            row = runs[run][case_id]
            verdict = judge(row["question"], row["answer"], row["evidence"], model=model)
            rows.append({"run": run, "case": case_id, "label": item["label"], "judge": verdict["score"],
                         "judge_reason": verdict["reason"], "label_reason": item["why"],
                         "pass_agree": (verdict["score"] or 0) >= 4 and item["label"] >= 4 or (verdict["score"] or 0) < 4 and item["label"] < 4,
                         "exact_agree": verdict["score"] == item["label"], "tokens": verdict["tokens"]})
            print(f"  {model.split('/')[-1]:13} {run}:{case_id:28} label {item['label']} judge {verdict['score']}  "
                  f"{'agree' if rows[-1]['pass_agree'] else 'DISAGREE'}", flush=True)
        n = len(rows)
        report["models"][model] = {
            "pass_fail_agreement": round(sum(r["pass_agree"] for r in rows) / n, 3),
            "exact_agreement": round(sum(r["exact_agree"] for r in rows) / n, 3),
            "judge_tokens": sum(r["tokens"] for r in rows),
            "disagreements": [r for r in rows if not r["pass_agree"]], "rows": rows,
        }
        print(f"{model}: pass/fail agreement {report['models'][model]['pass_fail_agreement']:.0%}, "
              f"exact {report['models'][model]['exact_agreement']:.0%} on n={n}")
    OUT.write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
