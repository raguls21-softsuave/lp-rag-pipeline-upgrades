# Week 10 -- verdict

Sunk-cost bias, named out loud first: I spent the week building this orchestrator (planner, two parallel workers, retry, hand-off log), and that effort is NOT a reason to keep it; only the table decides.
Pass rate: tied, 50% vs 50% on the same 10 Week-6 cases (5/10 each). It is not a quality win: the orchestrator won q04, lost q19 (refused "Summarize this contract") and q13 (judge 1/5, an unsupported claim).
Cost per question: orchestrator $0.00097 vs single $0.00136 (-29%); total tokens 48,619 vs 77,000, a 0.6x re-send multiplier (0.76x without the single agent's 18,882-token q19).
Latency: p50 2.6s vs 4.0s, p99 8.2s vs 69.3s -- the single agent's p99 is the summary question that read four whole articles.
Where the orchestrator's tokens go: "orchestrator -> clause_worker" is 70% of them; it is cheaper only because the synthesizer gets extracts, not whole chunks.
Worker failure: it retried once, then answered without the definitions and did not disclose it -- the worst of the three behaviours.
**Verdict: KEEP, conditionally** -- same pass rate at 29% lower cost and a 8.5x better p99, but only after two fixes: answer summary questions instead of refusing, and disclose a failed defined-terms lookup in the answer itself.
If those two fixes do not hold on the same 10 cases, KILL it: equal accuracy is not worth a pipeline that hides its own failures.
