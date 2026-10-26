# Week 11 Task Set F -- deliverables

The complaint: *"a lawyer said it cited the wrong clause on termination, maybe Thursday."*

| Checklist item | File | The number |
|---|---|---|
| drill.md: mm:ss, the slice, who timed it | [drill.md](drill.md) | **00:44** (time + answer text, then resolver checks). Bonus: **00:21** after adding `superseded_citation` |
| trace.json: per-span latency / tokens / cost, prompt version, context ids | [trace.json](trace.json) | 5 spans incl. the MCP server's own; prompt f1-9b9388fc, retrieval r1; 5 context ids, **no amendment chunk among them** |
| The eval case, added to the Week-6 suite | [eval_case_termination_get_out.json](eval_case_termination_get_out.json) | 2 cases (the drill case + a sibling) |
| Suite output RED before, GREEN after, pass counts both | [suite_RED_before_fix.txt](suite_RED_before_fix.txt), [suite_GREEN_after_fix.txt](suite_GREEN_after_fix.txt) | **26/41, then 30/41**; both new cases red, then green (judge 5/5) |
| cost_by_stage.md | [cost_by_stage.md](cost_by_stage.md) | the drill request: generation $0.000167 / retrieval $0.0000346 / tools $0 |
| tenx.md | [tenx.md](tenx.md) | **Groq's daily token cap breaks first:** 4.2M tokens/day vs 200K (21x over); cost $0.59/day |
| Prompt version bump + two-line canary and rollback | [fix.md](fix.md) | f1 to f2 (rejected: indemnity regression) to f3 (GREEN) to f4 (fixes f3's one regression; run queued) |

Run it yourself: `python contract_assistant.py find --text "terminat*" --day Thu`, then `python contract_assistant.py trace 5b97fd3db47a`.
UI: the **Observability W11** tab.
