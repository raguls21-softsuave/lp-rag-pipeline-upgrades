# Week 6 — results

The one-command eval set: `python -m evals.run_evals --label <name>`.
Full per-case output in [results/](results/); the ranked problems it
scores against are in [error_analysis.md](error_analysis.md).

## The one improvement: fixed citation-bracket parsing

See [error_analysis.md](error_analysis.md#what-im-fixing-next-and-what-i-expect)
for the full write-up. Short version: `openai/gpt-oss-120b` sometimes
writes a citation as `【S1】` (full-width brackets) or `[​S1]` (a
zero-width space glued inside plain ones) instead of `[S1]`, and the
old regex only matched ASCII brackets — so `cited_sources` came back
empty for a real, correct citation.

Proven **deterministically**, by replaying the exact real answer text
already captured in [traces.json](traces.json) through the old regex and
the new one — no live model call, no quota, no flakiness:

```
of 15 real (non-refused) answers: old regex found citations in 6/15, new regex finds citations in 15/15
```

**40% -> 100%**, exactly matching the prediction written before the fix.

## A wrinkle: two of the three problems turned out to be model-specific

Groq's free-tier daily token budget for `openai/gpt-oss-120b` ran out
partway through building this eval set (confirmed: `200000/200000 TPD`,
see the addendum in error_analysis.md). Finishing today's full-suite run
meant temporarily switching `MODEL_NAME` to the smaller `openai/gpt-oss-20b`
for that one run only - the real app's `.env` is untouched.

That substitution accidentally taught something real: on the smaller
model, **q19 and q20 (over_broad_refusal) stopped failing** - not because
of anything I fixed, but because `gpt-oss-20b` doesn't have the same
refuse-if-it-doesn't-fit-the-template habit `gpt-oss-120b` showed. Both
now get real, correctly-cited answers:

- q19 ("Summarize this contract") - full grounded multi-point summary, judge 5/5
- q20 ("Does this set out payment terms?") - "No - ... explicitly state
  that conditions concerning payment ... are not part of these clauses. [S2]", judge 5/5

So of the three ranked problems: **#1 (citation brackets)** and (as it
turns out) **#3 (over-broad refusal)** are specific to how
`gpt-oss-120b` formats/refuses, not the retrieval pipeline. **#2 (Annex
chunking)** is not - q13 and q14 fail the same way on both models,
because it's a retrieval-time defect (the chunk is never surfaced),
not a generation-time one. That's the one still open, and the next
one worth fixing.

## Current state, all 20 cases (checks + grounded judge)

Run on `openai/gpt-oss-20b` (today's quota substitute) with the citation
fix already applied - see [results/current_gpt-oss-20b.json](results/current_gpt-oss-20b.json)
for every row.

| problem type | cases | checks pass | judge avg |
|---|---:|---:|---:|
| broken_citation_format | 8 | 62% | 5.00 |
| baseline_ok | 8 | 75% | 4.33 |
| annex_chunk_swallowed | 2 | **0%** | 3.00 |
| over_broad_refusal | 2 | 100% | 5.00 |

`annex_chunk_swallowed` at 0% checks-pass on *both* models is the
honest signal here - it's the one real fix still outstanding. The other
categories' numbers reflect this run's model swap, not a code fix, and
shouldn't be read as "solved."

## Judge validation

Full write-up in [judge_validation.md](judge_validation.md). Short
version: the first judge (question + answer only, no source text) hit
**50% agreement** with my own grading - perfect on easy cases, 0/5 on
the hard ones, because it had nothing to check a claim against.
Grounding it (giving it the same source text the assistant saw, a
RAGAS-"faithfulness"-style check) fixed 2 of those 5 outright and left
2 as defensible disagreements or genuine remaining judge weaknesses.
**Conclusion: trust it as a triage signal, not a verdict** - it's still
capable of rubber-stamping a wrong-but-real citation or misreading what
a refusal template actually says.

## Reproduce

```powershell
.\.venv\Scripts\python.exe -m evals.run_evals --label before
# ... make a change, re-ingest if it touched chunking ...
.\.venv\Scripts\python.exe -m evals.run_evals --label after
.\.venv\Scripts\python.exe -m evals.compare before after
```
