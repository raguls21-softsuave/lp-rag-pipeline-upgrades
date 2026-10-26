# Week 10 -- race table

Same 10 Week-6 cases for both arms: q01, q02, q03, q04, q06, q07, q10, q12, q13, q19. Same Week 6 rule checks + judge.
Pass = all rule checks pass AND (no judge needed, or judge score >= 4/5).

| Metric | Single agent | Orchestrator |
|---|---|---|
| Pass rate | 50% | 50% |
| (pass rate with Week 6's checker as it was) | (50%) | (40%) |
| Latency p50 (s) | 4.0 | 2.6 |
| Latency p99 (s) | 69.3 | 8.2 |
| Total tokens | 77,000 | 48,619 |
| Cost per question | $0.00136 | $0.00097 |

Single agent = the LangGraph chat agent (list_sections / read_section / search_contracts).
Orchestrator = LangGraph plan -> clause worker || defined-terms worker -> synthesizer.
Tokens and cost count only the arm's own LLM calls; the judge is identical for both and excluded.
Checker fix (same for both arms, disclosed): Week 6's expected-terms check compared raw text, so
'risk‑management' (U+2011 hyphen) and '4th of July' (U+202F spaces) counted as missing terms.
It now folds typography only -- wording is unchanged ('6 June' still fails the expected term '6th').
p99 over n=10 is interpolated between the two slowest runs -- with 10 samples it is close to the max.
Rate-limit waits removed from latency (and reported): single 0s, orchestrator 0s.

| Case | Question | Single: pass / tokens / s | Orchestrator: pass / tokens / s |
|---|---|---|---|
| q01 | By what date and time must suppliers register on the DPS? | FAIL / 5,746 / 4.69 | FAIL / 3,056 / 2.29 |
| q02 | What is the maximum contract value for the first year of the | FAIL / 5,831 / 2.65 | FAIL / 6,041 / 1.99 |
| q03 | What is the contract reference number for this AI infrastruc | pass / 5,705 / 2.78 | pass / 6,991 / 2.81 |
| q04 | What is the deadline for all incoming tender submissions? | FAIL / 5,670 / 3.77 | pass / 3,675 / 1.91 |
| q06 | Which procurement framework is the Home Office using for thi | pass / 5,781 / 3.11 | pass / 6,172 / 2.41 |
| q07 | What must the Supplier do before Delivery of the AI System r | FAIL / 5,603 / 4.2 | FAIL / 4,567 / 3.97 |
| q10 | What must the Supplier do with the AI System's logs at the e | pass / 4,982 / 2.8 | pass / 4,086 / 8.6 |
| q12 | What obligations does the Supplier have on the Public Organi | pass / 10,090 / 12.81 | pass / 6,525 / 4.61 |
| q13 | What must the technical documentation contain about how the  | FAIL / 8,710 / 8.99 | FAIL / 3,344 / 2.45 |
| q19 | Summarize this contract for me. | pass / 18,882 / 74.86 | FAIL / 4,162 / 3.28 |
