# Eval report -- the integrated system

One command: `python contract_assistant.py eval --label <name> --prompt v2 --retrieval r3` (agent) or
`--prompt f4 --retrieval r3` (fixed path). Every case goes through the same entry point as the app, MCP hop included.
Assertions run first (free); the judge only scores answers whose assertions all passed.

## Results per run

| Run | n | Passed | Pass rate | Limitation of liability | Indemnity | Superseded clause as operative | Judged pending |
|---|---|---|---|---|---|---|---|
| Fixed RAG path, before (f1/r1) | 41 | 26 | 63% | 12/20 (60%) | 2/4 (50%) | 7/17 (41%) | 0 |
| Fixed path, Week 11 fix (f3/r3) | 41 | 30 | 73% | 15/20 (75%) | 2/4 (50%) | 3/17 (18%) | 0 |
| Fixed path, f4/r3 (+ resolver fixes) | 41 | 28 | 68% | 13/20 (65%) | 2/4 (50%) | 4/17 (24%) | 0 |
| Agent, before (v1/r1) | 39 | 29 | 74% | 14/20 (70%) | 1/4 (25%) | 0/15 (0%) | 0 |
| Agent, v2/r3 + resolver fixes -- REJECTED | 39 | 26 | 67% | 12/20 (60%) | 1/4 (25%) | 1/15 (7%) | 0 |
| Agent, shipped: v1/r3 + tool and resolver fixes, temp 0 | 39 | 33 | 85% | 17/20 (85%) | 2/4 (50%) | 0/15 (0%) | 0 |

**Run-to-run noise:** the runs before 2026-10-10 used Groq's default temperature (seam 21), so a single case can flip
between runs; read differences of one or two cases on n=39-41 as noise. `after_agent_v1` is the first run at temperature 0.
**Latency in `after_agent_v1` is not valid:** the run was throttled by the daily token cap and the model-call span counted
the rate-limit sleeps (p50 about 26 minutes). New spans also record Groq's own `total_time` (seam 26). Prompt-cache hits
fell from 51% to 6.5% in that run, because calls were spaced beyond the cache's 2-hour lifetime: cost per question rose
13% on 8% fewer tokens (seam 27).
**Re-grades, disclosed:** stored answers were re-scored with no model call after three grading fixes (citation parser,
markdown emphasis, and '2x / twice / two times'); each results file lists its re-grades.

Pass = every assertion passed AND (no judge needed, or judge >= 4/5). Limitation of liability and indemnity are
broken out because that is where the money is; the headline rate does not average them away.

## Judge agreement on the integrated system's outputs (hand labels written before the judge ran)

| Judge model | n | Pass/fail agreement | Exact agreement | Used? |
|---|---|---|---|---|
| openai/gpt-oss-20b | 26 | 84.6% | 73.1% | no (below 85%) |
| qwen/qwen3.8-27b | 26 | 88.5% | 73.1% | **yes** |

gpt-oss-120b (the Week 6 judge) could not be re-checked on the integrated outputs today: its daily token cap was
exhausted by the system runs. The suite therefore uses the Qwen judge, the one that clears 85% on these outputs.
A different model family also avoids gpt-oss grading its own answers. n=26 is small: one disagreement moves
agreement by about 4 points.

## Pass rate per taxonomy mode (cases designed to probe that mode)

| Probe mode | Fixed RAG path, before (f1/r1) | Fixed path, Week 11 fix (f3/r3) | Fixed path, f4/r3 (+ resolver fixes) | Agent, before (v1/r1) | Agent, v2/r3 + resolver fixes -- REJECTED | Agent, shipped: v1/r3 + tool and resolver fixes, temp 0 |
|---|---|---|---|---|---|---|
| baseline | 5/6 (83%) | 5/6 (83%) | 4/6 (67%) | 5/6 (83%) | 4/6 (67%) | 4/6 (67%) |
| chain_not_cited | 1/3 (33%) | 2/3 (67%) | 3/3 (100%) | 0/3 (0%) | 0/3 (0%) | 2/3 (67%) |
| characterised_term | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) |
| defined_term_ordinary_meaning | 2/5 (40%) | 1/5 (20%) | 2/5 (40%) | 3/5 (60%) | 3/5 (60%) | 3/5 (60%) |
| hallucinated_party | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | 1/2 (50%) | 1/2 (50%) | 2/2 (100%) |
| ocr_extraction_error | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) | 2/2 (100%) |
| sow_precedence | 1/2 (50%) | 1/2 (50%) | 1/2 (50%) | 1/2 (50%) | 0/2 (0%) | 1/2 (50%) |
| superseded_clause_quoted | 10/17 (59%) | 14/17 (82%) | 11/17 (65%) | 13/15 (87%) | 12/15 (80%) | 15/15 (100%) |
| wrong_clause_cited | 0/1 (0%) | 0/1 (0%) | 0/1 (0%) | 1/1 (100%) | 1/1 (100%) | 1/1 (100%) |

## What this suite does NOT cover

- **Real executed contracts.** The 60 accounts are generated from one template (`capstone/corpus/build_corpus.py`); real
  MSAs vary in structure, numbering and wording far more, and the 13.1% OCR critical-token rate is on synthetic scans.
- **Negotiation history, side letters, emails** -- anything outside MSA / SOW / amendment / Schedule 1.
- **Multi-turn conversations.** Every case is one question; follow-ups ('and for the other Kilnsey?') are untested.
- **Answers that are right but phrased differently from the expected terms** beyond the normalisation in assertions.py.
- **Load and concurrency.** Latency numbers are single-user, rate-limit waits included.
- **Sales-role users.** All cases run with the counsel token; the privilege line for the sales token is unit-tested
  (the playbook is excluded), not evaluated end to end.

