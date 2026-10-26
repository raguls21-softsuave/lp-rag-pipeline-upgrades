"""
Builds the capstone's numbers from the saved suite runs -- nothing here is
typed by hand except the failure-to-mode table below, which is a judgement
made by reading each failed trace (its trace id is printed beside it).

    python -m capstone.reports.build_reports

Writes capstone/reports/TAXONOMY.md, EVAL_REPORT.md and routing.md. Re-run it
whenever a run finishes; runs that do not exist yet are reported as pending.
"""

from __future__ import annotations
import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "evals" / "results"
CASES = {c["id"]: c for c in json.loads((HERE.parent / "evals" / "cases.json").read_text(encoding="utf-8"))}
for _c in json.loads((HERE.parents[1] / "week11" / "eval_case_termination_get_out.json").read_text(encoding="utf-8")):
    CASES[_c["id"]] = _c

RUNS = [("before_fixed", "Fixed RAG path, before (f1/r1)"), ("after_fixed", "Fixed path, Week 11 fix (f3/r3)"),
        ("after_fixed_f4", "Fixed path, f4/r3 (+ resolver fixes)"), ("before_agent", "Agent, before (v1/r1)"),
        ("after_agent", "Agent, v2/r3 + resolver fixes -- REJECTED"),
        ("after_agent_v1", "Agent, shipped: v1/r3 + tool and resolver fixes, temp 0")]

MODES = {
    "M1": ("Superseded clause presented as the operative text", "inherited (chain resolution)", "critical",
           "a confidently wrong cap or notice period with an accurate citation to the executed MSA"),
    "M2": ("Defined term not resolved: ordinary meaning or an invented definition", "inherited (defined terms)", "high",
           "answers a question about a different contract; right conclusions for wrong reasons"),
    "M3": ("OCR extraction error reaches the answer", "inherited (scanned PDFs)", "critical",
           "wrong figure from a misread or truncated scan, still correctly cited"),
    "M4": ("Tool warning turned into a fabricated narrative", "NEW -- created by integration", "high",
           "the MCP tool's warnings channel meets the model: a false resolver warning became an 'undocumented amendment'"),
    "M5": ("Ambiguous counterparty silently picked", "NEW -- created by integration", "critical",
           "fuzzy counterparty lookup behind an agent: answers about the wrong customer's contract"),
    "M6": ("Unsupported or incomplete reasoning: chain narrated without the document, precedence not explained, parties reversed",
           "inherited (generation / citation)", "medium",
           "right number, wrong or missing reason, or a claim about an amendment with nothing cited; counsel cannot rely on it"),
    "M7": ("Retrieval miss read as absence ('there is no cap')", "inherited (retrieval)", "critical",
           "the fixed path does not retrieve the clause and states it does not exist"),
}

# Failure-to-mode table: decided by reading each failed trace. Key (run, case), value: the mode.
ASSIGNED = {
    ("before_agent", "lol_amended_C034"): "M4", ("before_agent", "chain_full_C034"): "M4",
    ("before_agent", "lol_amended_C047"): "M3", ("before_fixed", "lol_amended_C047"): "M3", ("after_fixed", "lol_amended_C047"): "M3",
    ("before_agent", "ind_affiliates_C003"): "M2", ("before_agent", "ind_affiliate_amended_C025"): "M2",
    ("before_fixed", "ind_affiliates_C003"): "M2", ("before_fixed", "ind_affiliate_amended_C025"): "M2", ("before_fixed", "def_affiliate_C008"): "M2",
    ("after_fixed", "ind_affiliates_C003"): "M2", ("after_fixed", "ind_affiliate_amended_C025"): "M2", ("after_fixed", "def_affiliate_C008"): "M2",
    ("before_agent", "oos_ambiguous_kilnsey"): "M5",
    ("before_agent", "chain_full_C020"): "M6", ("before_agent", "chain_full_C059"): "M6",
    ("before_fixed", "chain_full_C020"): "M6", ("before_fixed", "chain_full_C059"): "M6", ("after_fixed", "chain_full_C059"): "M6",
    ("before_agent", "sow_no_override_C037"): "M6", ("before_agent", "ind_notice_C011"): "M6",
    ("before_fixed", "sow_no_override_C037"): "M6", ("before_fixed", "term_cause_C029"): "M6", ("before_fixed", "law_C015"): "M6",
    ("after_fixed", "sow_no_override_C037"): "M6", ("after_fixed", "def_losses_C009"): "M6",
    ("before_fixed", "lol_amended_C007"): "M1", ("before_fixed", "lol_amended_C023"): "M1",
    ("before_fixed", "wk11_termination_get_out_C037"): "M1", ("before_fixed", "wk11_termination_get_out_C017"): "M1",
    ("before_fixed", "lol_amended_C020"): "M7", ("before_fixed", "lol_amended_C032"): "M7",
    ("after_fixed", "lol_amended_C020"): "M7", ("after_fixed", "lol_amended_C032"): "M7",
    # after-runs (2026-10-10), read trace by trace
    ("after_agent", "lol_unlimited_C024"): "M6", ("after_agent", "ind_customer_C014"): "M6",
    ("after_agent", "sow_override_C023"): "M6", ("after_agent", "lol_amended_C032"): "M6",
    ("after_agent", "term_amended_C017"): "M6", ("after_agent", "lol_amended_C060"): "M1",
    ("after_agent", "oos_unknown_party"): "M5",
    ("after_fixed_f4", "lol_amended_C059"): "M6", ("after_fixed_f4", "law_C030"): "M6",
    ("after_agent_v1", "lol_unlimited_C024"): "M6", ("after_agent_v1", "ind_customer_C014"): "M6",
    ("after_agent_v1", "ind_affiliate_amended_C025"): "M2", ("after_agent_v1", "def_affiliates_list_C013"): "M6",
    ("after_agent_v1", "sow_override_C023"): "M6", ("after_agent_v1", "chain_full_C059"): "M6",
}


def classify(run, row):
    if (run, row["id"]) in ASSIGNED:
        return ASSIGNED[(run, row["id"])], "read"
    checks = {k for k, v in row["checks"].items() if not v}
    case = CASES.get(row["id"], {})
    if "answered" in checks and case.get("expects") == "answer" and "superseded_not_operative" in checks:
        return "M7", "rule"
    if "superseded_not_operative" in checks:
        return ("M3" if case.get("scanned") else "M1"), "rule"
    if case.get("mode") == "defined_term_ordinary_meaning":
        return "M2", "rule"
    if case.get("mode") == "hallucinated_party":
        return "M5", "rule"
    if case.get("mode") == "chain_not_cited":
        return "M6", "rule"
    return "M6", "rule (read the trace)"


def load(run):
    path = RESULTS / f"{run}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    pending = sum(1 for r in data["rows"] if r["checks_passed"] and r["judge_score"] is None
                  and CASES.get(r["id"], {}).get("expects") == "answer")
    data["pending_judge"] = pending
    return data


def pct(a, b):
    return f"{a}/{b} ({a / b:.0%})" if b else "n/a"


def taxonomy(runs):
    lines = ["# Error taxonomy -- re-scored on the integrated system", "",
             "Built by `python -m capstone.reports.build_reports` from the saved suite runs. Every failed case is assigned to one",
             "mode by reading its trace; the trace id beside each mode is one real example (`python contract_assistant.py trace <id>`).", "",
             "OCR extraction error rate (all 23 scanned documents, Tesseract, measured against the source text): see the M3 row.", ""]
    ocr = json.loads((HERE / "ocr_report.json").read_text(encoding="utf-8"))
    header = "| Mode | Origin | Severity | " + " | ".join(label for run, label in RUNS if runs.get(run)) + " | Example trace |"
    lines += [header, "|" + "---|" * (header.count("|") - 1)]
    per_run = {}
    for run, _ in RUNS:
        data = runs.get(run)
        if not data:
            continue
        counts, examples = {}, {}
        for row in data["rows"]:
            if row["passed"] or (row["checks_passed"] and row["judge_score"] is None):
                continue  # passed, or still waiting for the judge phase
            mode, how = classify(run, row)
            counts[mode] = counts.get(mode, 0) + 1
            examples.setdefault(mode, row["trace_id"][:12])
        per_run[run] = (counts, examples, len(data["rows"]))
    for mode, (name, origin, sev, why) in MODES.items():
        cells = []
        example = ""
        for run, _ in RUNS:
            if run not in per_run:
                continue
            counts, examples, n = per_run[run]
            cells.append(pct(counts.get(mode, 0), n))
            example = example or examples.get(mode, "")
        label = f"**{mode} {name}**"
        if mode == "M3":
            label += (f"<br>OCR: CER {ocr['mean_cer']:.1%}, WER {ocr['mean_wer']:.1%}, critical tokens misread "
                      f"{ocr['critical_misread']}/{ocr['critical_tokens']} ({ocr['critical_error_rate']:.1%}) in "
                      f"{ocr['documents_with_a_misread_critical_token']}/{ocr['ocr_documents']} scans")
        lines.append(f"| {label} | {origin} | {sev} | " + " | ".join(cells) + f" | `{example}` |")
    lines += ["", "Frequency = failed cases of that mode / all cases in that run. What each mode costs:", ""]
    for mode, (name, origin, sev, why) in MODES.items():
        lines.append(f"- **{mode}** ({sev}): {why}.")
    lines += ["", "**Created by integration (not present in any part on its own):** M4 (the MCP server's `warnings` field is a",
              "new channel into the model's context; a false warning there became a fabricated story) and M5 (a fuzzy",
              "counterparty matcher behind an agent that is free to choose). M3 is inherited from the corpus, but its worst",
              "instance (C047) was also an integration seam: OCR output, the resolver's fallback and a passage-length limit",
              "together removed the new cap from what the model saw.", ""]
    for run, label in RUNS:
        if run in per_run:
            counts, _, n = per_run[run]
            unassigned = [r["id"] for r in runs[run]["rows"] if not r["passed"] and not (r["checks_passed"] and r["judge_score"] is None) and (run, r["id"]) not in ASSIGNED]
            if unassigned:
                lines.append(f"- {label}: {len(unassigned)} failure(s) classified by rule, not yet read: {', '.join(unassigned)}")
    return "\n".join(lines) + "\n"


def run_table(runs):
    out = ["| Run | n | Passed | Pass rate | Limitation of liability | Indemnity | Superseded clause as operative | Judged pending |",
           "|---|---|---|---|---|---|---|---|"]
    for run, label in RUNS:
        data = runs.get(run)
        if not data:
            out.append(f"| {label} | pending | | | | | | |")
            continue
        s = data["summary"]
        cat = s["by_category"]
        lol, ind = cat.get("limitation_of_liability", {}), cat.get("indemnity", {})
        sup = s["superseded_clause_citation"]
        out.append(f"| {label} | {s['overall']['n']} | {s['overall']['passed']} | {s['overall']['pass_rate']:.0%} | "
                   f"{pct(lol.get('passed', 0), lol.get('n', 0))} | {pct(ind.get('passed', 0), ind.get('n', 0))} | "
                   f"{pct(sup['quoted_superseded'], sup['n'])} | {data['pending_judge']} |")
    return "\n".join(out)


def eval_report(runs):
    jc = json.loads((RESULTS / "judge_check.json").read_text(encoding="utf-8")) if (RESULTS / "judge_check.json").exists() else {"models": {}}
    lines = ["# Eval report -- the integrated system", "",
             "One command: `python contract_assistant.py eval --label <name> --prompt v2 --retrieval r3` (agent) or",
             "`--prompt f4 --retrieval r3` (fixed path). Every case goes through the same entry point as the app, MCP hop included.",
             "Assertions run first (free); the judge only scores answers whose assertions all passed.", "",
             "## Results per run", "", run_table(runs), "",
             "**Run-to-run noise:** the runs before 2026-10-10 used Groq's default temperature (seam 21), so a single case can flip",
             "between runs; read differences of one or two cases on n=39-41 as noise. `after_agent_v1` is the first run at temperature 0.",
             "**Latency in `after_agent_v1` is not valid:** the run was throttled by the daily token cap and the model-call span counted",
             "the rate-limit sleeps (p50 about 26 minutes). New spans also record Groq's own `total_time` (seam 26). Prompt-cache hits",
             "fell from 51% to 6.5% in that run, because calls were spaced beyond the cache's 2-hour lifetime: cost per question rose",
             "13% on 8% fewer tokens (seam 27).",
             "**Re-grades, disclosed:** stored answers were re-scored with no model call after three grading fixes (citation parser,",
             "markdown emphasis, and '2x / twice / two times'); each results file lists its re-grades.", "",
             "Pass = every assertion passed AND (no judge needed, or judge >= 4/5). Limitation of liability and indemnity are",
             "broken out because that is where the money is; the headline rate does not average them away.", "",
             "## Judge agreement on the integrated system's outputs (hand labels written before the judge ran)", "",
             "| Judge model | n | Pass/fail agreement | Exact agreement | Used? |", "|---|---|---|---|---|"]
    for model, v in jc.get("models", {}).items():
        n = len(v["rows"])
        lines.append(f"| {model} | {n} | {v['pass_fail_agreement']:.1%} | {v['exact_agreement']:.1%} | "
                     f"{'**yes**' if model.startswith('qwen') else 'no (below 85%)' if v['pass_fail_agreement'] < 0.85 else 'no'} |")
    lines += ["", "gpt-oss-120b (the Week 6 judge) could not be re-checked on the integrated outputs today: its daily token cap was",
              "exhausted by the system runs. The suite therefore uses the Qwen judge, the one that clears 85% on these outputs.",
              "A different model family also avoids gpt-oss grading its own answers. n=26 is small: one disagreement moves",
              "agreement by about 4 points.", "",
              "## Pass rate per taxonomy mode (cases designed to probe that mode)", "", "| Probe mode | " +
              " | ".join(label for run, label in RUNS if runs.get(run)) + " |", "|---|" + "---|" * sum(1 for r, _ in RUNS if runs.get(r))]
    modes = sorted({m for run, _ in RUNS if runs.get(run) for m in runs[run]["summary"]["by_mode"]})
    for m in modes:
        cells = []
        for run, _ in RUNS:
            if runs.get(run):
                v = runs[run]["summary"]["by_mode"].get(m)
                cells.append(pct(v["passed"], v["n"]) if v else "-")
        lines.append(f"| {m} | " + " | ".join(cells) + " |")
    lines += ["", "## What this suite does NOT cover", "",
              "- **Real executed contracts.** The 60 accounts are generated from one template (`capstone/corpus/build_corpus.py`); real",
              "  MSAs vary in structure, numbering and wording far more, and the 13.1% OCR critical-token rate is on synthetic scans.",
              "- **Negotiation history, side letters, emails** -- anything outside MSA / SOW / amendment / Schedule 1.",
              "- **Multi-turn conversations.** Every case is one question; follow-ups ('and for the other Kilnsey?') are untested.",
              "- **Answers that are right but phrased differently from the expected terms** beyond the normalisation in assertions.py.",
              "- **Load and concurrency.** Latency numbers are single-user, rate-limit waits included.",
              "- **Sales-role users.** All cases run with the counsel token; the privilege line for the sales token is unit-tested",
              "  (the playbook is excluded), not evaluated end to end.", ""]
    return "\n".join(lines) + "\n"


def routing(runs):
    def complete(run, expect):
        data = runs.get(run)
        return data if data and len(data["rows"]) >= expect else None
    fixed = complete("after_fixed", 41)  # f3/r3, the Week 11 GREEN run (f4 did not beat it; see week11/fix.md)
    agent = complete("after_agent_v1", 39) or complete("before_agent", 39)  # never the rejected v2 run
    if not fixed or not agent:
        return "# Routing" + chr(10) * 2 + "pending: needs complete fixed-path and agent runs" + chr(10)
    from capstone.assistant import route_path
    f = {r["id"]: r for r in fixed["rows"]}
    a = {r["id"]: r for r in agent["rows"]}
    ids = [i for i in a if i in f]

    def stats(pick):
        rows = [f[i] if pick(i) else a[i] for i in ids]
        return (sum(r["passed"] for r in rows), statistics.mean(r["cost_usd"] for r in rows),
                statistics.mean(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in rows),
                sum(1 for i in ids if pick(i)))
    base = stats(lambda i: False)
    by_category = stats(lambda i: CASES[i]["category"] in ("termination", "governing_law"))
    by_rule = stats(lambda i: route_path(CASES[i]["question"]) == "fixed")
    rows = [("All agent (baseline)", base), ("A. termination + governing law to fixed -- REJECTED", by_category),
            ("B. code router `route_path` -- SHIPPED as path=auto", by_rule)]
    lines = ["# Routing -- the measured cost-per-request improvement", "",
             f"Replayed on the SAME {len(ids)} suite cases from real runs (`{fixed['label']}` for the fixed path, `{agent['label']}`",
             "for the agent), so quality is measured by the suite, not estimated. No new model calls.", "",
             "| Policy | Routed to fixed | Cases passed | Mean cost / question | Mean tokens / question | Saving |", "|---|---|---|---|---|---|"]
    for name, (passed, cost, tokens, n_fixed) in rows:
        lines.append(f"| {name} | {n_fixed} | {passed}/{len(ids)} | ${cost:.6f} | {tokens:.0f} | {1 - cost / base[1]:.0%} |")
    lines += ["",
              "- **A was rejected:** it saves money but loses cases (the fixed path misses the 13.3 cure-period framing and the",
              "  venue half of a governing-law question). A saving that costs correctness is not a saving.",
              "- **B is a rule, not a model:** a judgement request goes to the fixed path (the counsel-referral guard is code and runs",
              "  on every path), and so does a question that does not name exactly one counterparty (the fixed path stops and asks",
              "  in code, at $0, where the agent silently picked one of six 'Kilnsey' accounts). Everything needing the amendment",
              "  chain or a defined term stays on the agent.",
              "- Honest caveat: B was designed after seeing these per-category results; it needs a held-out set before it is trusted",
              "  beyond this suite. Its justification is structural (code-enforced behaviours), not the fit.", ""]
    return chr(10).join(lines) + chr(10)


def trajectory_report(runs):
    NL = chr(10)
    lines = ["# Trajectory eval -- the integrated agent (Week 8 method, re-run on the integrated system)", "",
             "Per case, from the recorded tool calls of real runs (no extra model calls):", "",
             "- **tool choice ok**: every tool the task needs was called (e.g. resolve_amendment_chain for a clause on an amended",
             "  account, resolve_defined_term for an Affiliate question; `expected_tools` in cases.json)",
             "- **chain before quote**: every MSA / amendment clause the answer cites was put through resolve_amendment_chain first",
             "- **trajectory ok** = both; **outcome ok** = the case passed (assertions + judge)", "",
             "| Run | n | Tool-choice accuracy | Chain before quote | Outcome ok | Trajectory ok | Outcome minus trajectory | Lucky (right answer, wrong path) | Right path, wrong answer |",
             "|---|---|---|---|---|---|---|---|---|"]
    detail = []
    for run, label in RUNS:
        data = runs.get(run)
        if not data or "agent" not in run:
            continue
        rows = data["rows"]
        n = len(rows)
        tool = sum(r["trajectory"]["tool_choice_ok"] for r in rows)
        chain = sum(r["trajectory"]["chain_before_quote"] for r in rows)
        out = [r["passed"] for r in rows]
        traj = [r["trajectory"]["tool_choice_ok"] and r["trajectory"]["chain_before_quote"] for r in rows]
        lucky = [r["id"] for r, o, t in zip(rows, out, traj) if o and not t]
        wrong = [r["id"] for r, o, t in zip(rows, out, traj) if t and not o]
        lines.append(f"| {label} | {n} | {pct(tool, n)} | {pct(chain, n)} | {pct(sum(out), n)} | {pct(sum(traj), n)} | "
                     f"{100 * (sum(out) - sum(traj)) / n:+.1f} pp | {len(lucky)} | {len(wrong)} |")
        detail.append(f"**{label}**")
        detail.append(f"- lucky: {', '.join(lucky) or 'none'}")
        detail.append(f"- right path, wrong answer: {', '.join(wrong) or 'none'}")
        missing = {}
        for r in rows:
            for t in r["trajectory"]["missing_tools"]:
                missing[t] = missing.get(t, 0) + 1
        detail.append(f"- tools the task needed but the agent skipped: {missing or 'none'}")
        detail.append("")
    lines += ["", "The gap is reported as it is. A negative gap means more cases took the right PATH than got the right ANSWER:",
              "on this system the path is mostly right, and the failures are in what the model does with correct tool results",
              "(OCR text, a false tool warning, reasoning) -- the opposite of Week 8, where right answers came from wrong paths.", ""]
    return NL.join(lines + detail) + NL


def main():
    runs = {run: load(run) for run, _ in RUNS}
    (HERE / "TAXONOMY.md").write_text(taxonomy(runs), encoding="utf-8")
    (HERE / "EVAL_REPORT.md").write_text(eval_report(runs), encoding="utf-8")
    (HERE / "routing.md").write_text(routing(runs), encoding="utf-8")
    (HERE / "TRAJECTORY.md").write_text(trajectory_report(runs), encoding="utf-8")
    print("wrote TAXONOMY.md, EVAL_REPORT.md, routing.md")
    print(run_table(runs))


if __name__ == "__main__":
    main()
