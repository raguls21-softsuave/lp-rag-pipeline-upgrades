# Week 11 -- the fix, its version bump, and how it ships

## Diagnosis (one hop, from the trace)

`trace.json` lists the request's **retrieved context ids**: five chunks of `C037_Aldermoor_Analytics_MSA.pdf` and **no Amendment No. 1 chunk**. Retrieval served the superseded text, and the model read correctly what it was given. So the fix belongs at the **retrieval** layer, with a matching **prompt** rule. Neither the model nor the data is the problem.

## Version history (every version id is logged on every request as `prompt_version` / `retrieval_version`)

| Version | Change | Suite result | Shipped? |
|---|---|---|---|
| f1-9b9388fc / r1 | baseline: one scoped hybrid search, one generation | RED: 26/41, both new cases fail | was live |
| f2-3dd5d5d3 / r2 | r2: a hit whose clause a later amendment replaced is marked SUPERSEDED and the replacing amendment is added; f2: "answer from IN FORCE, cite the superseded link" | 33/41 on assertions, but **regressed `lol_unlimited_C024`**: it told counsel the IP indemnity *falls within* the cap, ignoring the clause 11.1 carve-out. r2 had also shown the amendment twice. | **no**, rejected by the suite |
| f3-abc3269a / r3 | r3: r2 without the duplicate; f3: "only the SUPERSEDED clause was replaced; exclusions like 11.1 still apply" | **GREEN: 30/41** (judged); both new cases pass at judge 5/5; `lol_unlimited_C024` correct again. One new regression, `def_losses_C009`: it invented an effective date for Schedule 1. | **yes, shipped** (that one regression is a known open item; f4's attempt to close it did not beat f3 overall) |
| f4-323e0395 / r3 | f4: f3 plus "reference documents (Schedule 1, the law table) have no effective date: never give one" | **28/41** (judged, run 2026-10-09/10). Fixed its target (`def_losses_C009`), but 4 other cases flipped to fail (`lol_amended_C023`, `lol_amended_C025`, `lol_amended_C059`, `law_C030`). | **no**: f3/r3 stays shipped. The capstone LLM client did not pin temperature in these runs (seam 21), so a 2-case swing on n=41 is inside run-to-run noise; f4 needs a temperature-0 rerun before it can win |

## Canary and rollback (two lines)

**Canary:** ship f3/r3 to the fixed path for one lawyer's traffic (counsel.priya, about 20 questions/day) for 2 business days, selected by `prompt_version` / `retrieval_version` in config. Promote only if the 43-case suite (41 + the two new cases) passes at least as many as GREEN with no green-to-red case, and `find --superseded --user counsel.priya` stays at 0.

**Rollback:** set `prompt_version=f1`, `retrieval_version=r1` (a config change, no redeploy; both are logged per request so the switch is visible). Trigger: any `superseded_citation=1` or any previously green suite case turning red.

## Why the suite is re-run in full every time

The fix that closed the termination case broke an indemnity answer (f2), and the fix for that broke a defined-term answer (f3). Running only the new case would have shipped both. The full-suite diff (`before` vs `after`, per case) is what caught them.

## Postscript, 2026-10-10: the same lesson on the agent path

Agent prompt v2 (resolve the chain before quoting, defined terms through the tool, ask on ambiguity, cite clause 2.2) fixed the three cases it targeted, but the full-suite diff showed it **broke seven others**: the IP indemnity was again called "subject to the cap", an unknown party was presented as ambiguous, an unretrieved clause 2.2 was cited, and the parties were reversed in an indemnity answer. v2 scored 26/39 against v1's 29/39 and costs more (4,859 vs 3,969 tokens per question). **v2 was rejected; the agent ships prompt v1** with the tool and resolver fixes, and pinned temperature. The verification run is `capstone/evals/run_verify.sh` (label `after_agent_v1`).
