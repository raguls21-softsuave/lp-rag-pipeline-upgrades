# Weeks 11 and 12 -- what to study, what was built, how to explain it

## Part A -- what to study (the topics in both briefs, in plain terms)

| Topic | What it means here | Where to see it in this project |
|---|---|---|
| What to log per request | Everything needed to find and replay one answer later: the question **and** the answer, user, time, prompt version, retrieval version, input type, model, tokens, cost, latency, the **retrieved context ids**, what was cited | `observability/store.py` (fields + index), `capstone/assistant.py` (the record) |
| Traces and spans | One request is a trace; every step inside it is a span with a parent, start, duration and attributes | `observability/tracing.py`; Week 11 tab waterfall |
| OpenTelemetry / Phoenix / LangSmith | Standard trace formats and viewers. We use the OTel GenAI attribute names (`gen_ai.usage.input_tokens`, `gen_ai.tool.name` ...) so the data could be exported to any of them | span attrs in `capstone/agent.py` |
| Context propagation | Carrying the trace id across a process boundary. We use the W3C `traceparent` in the MCP request `_meta`, the same format HTTP services use | `capstone/agent.py` (sends), `capstone/mcp_server.py` (reads) |
| The support drill | Find one bad answer among thousands from a vague complaint, on the clock | `observability/find.py`, `plant.py`, `drill.py`; `week11/drill.md` |
| Cost per query, by stage | Attribute cost to retrieval / generation / tools **before** optimising, so you know what a saving came from | `cost_by_stage()` in `capstone/assistant.py`; `week11/cost_by_stage.md` |
| Prompt caching | Groq caches a repeated prompt prefix on gpt-oss and bills it at half price. Keep the system prompt and tool schemas first and stable | `cached_tokens` on every LLM span; 51% of agent input was cached |
| Semantic caching | Reuse an earlier answer for a near-identical question. **Not built**, deliberately: a cached contract answer goes stale the day an amendment is signed. Mention it as a known option with that risk | -- |
| Model routing (LiteLLM) | Send each request to the cheapest path or model that handles it. We route by a code rule (fixed path vs agent) and measured it on the suite | `route_path()` in `capstone/assistant.py`; `capstone/reports/routing.md` |
| Fallbacks and rate limits | What happens at 429: `groq_retry` sleeps exactly as long as Groq says; runs are resumable; the 10x plan names the limit | `agent_loops/llm/groq_client.py`; `week11/tenx.md` |
| The data flywheel / failure-to-test loop | Every real failure becomes a permanent eval case; it must be seen RED before the fix and the whole suite re-run after | `week11/eval_case_termination_get_out.json`, `week11/fix.md` |
| The 10x plan | What breaks first if traffic grows 10x: cost, latency or a rate limit, with the number | `week11/tenx.md` |
| Fine-tuning (last resort) | Only after prompts, retrieval, tools and routing are exhausted, and only with an eval suite to prove it helped. Nothing here needed it | -- |
| Integration, seams, single entry point | Week 12: join the parts behind one command; the bugs live where parts meet | `contract_assistant.py`; `capstone/docs/SEAMS.md` |
| Fresh-eyes test, packaging | A stranger runs it from the README alone | `README_CAPSTONE.md`; `capstone/docs/FRESH_EYES.md` |
| The four-part demo, defending numbers | Real run, real failures, a number that moved, what is next -- under hostile questions | `capstone/docs/DEMO_SCRIPT.md` |

## Part B -- Week 11, requirement by requirement

**R1, find it from logs alone.** A squadmate plants one bad answer; you get only the complaint.

- We planted a **copy of a real failure** (the fixed path quoting MSA 13.2's 90 days when Amendment No. 1 says 30), at a random time on Thursday, as a random lawyer, with only a sealed receipt kept.
- A blind finder used `find --text "terminat*" --day Thu`: **35 candidates**. It checked each against the amendment chain and found it in **00:44**. The slice: **time + answer text**.
- The missing field, named: **whether the clause the answer relied on was in force**. That is `citation_status` (schema v2), which also reads clause numbers written in the answer text. The bad answer had no `[S#]` tag at all.
- Bonus: with the field, drill 2 took **00:21**, because one query left 1 candidate.
- Say this: *"Text search finds candidates; 'wrong' is a fact about the amendment chain, so it has to be decided at write time and logged."*

**R2, the trace.** `week11/trace.json` has 5 spans, including the MCP server's own (59 ms) under the client's tool span (110 ms); the LLM call has 586 in / 222 out tokens, 256 cached, $0.000202; prompt `f1-9b9388fc`; retrieval `r1`. The **context ids are all MSA chunks, no amendment**. That is the one-hop diagnosis: retrieval served the superseded text, and the model read correctly what it was given.

**R3, RED then GREEN.** The two cases were added and failed on the unchanged system: **26/41**. After the fix, **30/41**.

- **The real lesson:** the first fix (f2/r2) made an indemnity answer wrong (it said the IP indemnity falls within the cap) and was rejected.
- The second fix (f3/r3) went green but invented a date for Schedule 1, so f4 was written.
- Only the full-suite diff caught these. Show `week11/fix.md`.

**R4, the fix and the canary.** It was a retrieval-layer fix: r3 marks a superseded clause and adds the replacing amendment. It came with a prompt rule. Version ids and hashes are logged per request. Two lines: canary on one lawyer for 2 days behind the version flag; rollback by flipping the flag, triggered by any `superseded_citation=1` or any green case turning red.

**R5, cost by stage and 10x.** On the agent path, generation is 87% of cost, and most of that is about 955 tokens of prompt and schemas re-sent per call. Retrieval is 0% on the agent path and about 25% on the fixed path.

- **10x:** Groq's daily token cap breaks first: 4.2M tokens/day vs 200K. It already binds at about 50 agent questions/day.
- Cost at 10x is only $0.59/day.

## Part C -- Week 12, rubric line by rubric line

| Rubric (points) | What we have | The sentence to say |
|---|---|---|
| Failure-finding (30) | 7-mode taxonomy with frequency, severity and a trace id each; OCR measured (CER 2.6%, **13.1% of critical tokens misread**); two **integration-created** modes (M4 tool warning turned into a story, M5 ambiguous counterparty picked silently); top 3 weaknesses dated | "Every failure was read and assigned; two of them only exist because the parts were joined." |
| A number that moved (25) | Superseded-clause rate on the 12 amended accounts, **5/12 to 3/12** on the fixed path; agent 0/12; judge agreement **88.5%** (Qwen, n = 26 hand labels written first); non-coverage stated | "n = 12, judge re-validated on these outputs, and the suite says nothing about real contracts." |
| Integration (20) | One command; RAG + Week 7 loop + MCP consumed **and** exposed (our server, Streamable HTTP, token scopes) + suite + logging; one trace id across the agent and MCP hops (W3C traceparent) | "Here is a trace where the MCP server's span hangs under the agent's tool span." |
| Application depth (15) | Chain resolved before quoting (tool), defined terms through the tool (amended per account), citation = clause + document + effective date + page link, counsel referral **enforced in code** | "The referral is an assertion in code, not a polite prompt." |
| Iteration (10) | Closed loop (Week 11 case), cost per question ($0.000554 agent / $0.000209 fixed), the router measured (**9% cheaper, +1 case**; the other policy rejected), 10x names the daily cap | "We rejected a routing policy that saved 11% because it lost two cases." |

## Part D -- advanced points the briefs did not ask for (use them in questions)

1. **A groundedness judge cannot see a retrieval miss.** It scored C020 (where the answer said "no cap") at 5/5, because the cap was not in its sources. Only the `must_cite` assertion caught it, which is why assertions run before judges.
2. **Judge self-preference.** gpt-oss grading gpt-oss is a known bias. The Qwen judge is a different model family; it is also about 5x the price per call, so judging an answer costs more than producing it.
3. **The rolling daily token window** is the real production constraint here, not cost. Cached tokens are, per Groq's docs, "subtracted from your limits after processing", so caching cuts cost, not the limit.
4. **A fix is a change too.** Two of three fix attempts regressed other cases. A fix that has only been checked on its own case is untested.
5. **Selection bias in routing.** The shipped router was designed after seeing per-category results; its defence is structural (it routes only behaviours enforced in code), and it still needs a held-out set.
6. **Synthetic haystack honesty.** Synthetic background traffic is marked in a separate manifest, never in the records, so a finder cannot cheat.
7. **Privilege is a per-caller decision, not per-tool.** The same `search_clauses` returns the playbook to counsel and never to sales or an external token, and says so in its `searched` field.

## Part E -- honest status (say it before they ask)

- **Done and measured:**
  - Week 11: drills 1 and 2, trace, RED/GREEN, cost by stage, 10x, version history.
  - Week 12: baselines for both paths, taxonomy, trajectory (gap -15.4 pp), judge re-validation, OCR measurement, resolver check 60/60, router.
  - Docs, UI tabs, chat path, fresh-eyes dry run, 74 offline tests passing.
- **After-runs, done 2026-10-10, and they went the wrong way (say this; it is the strongest part of the story):**
  - **Agent prompt v2 was rejected.** It fixed the 3 cases it targeted and broke 7 others (26/39 vs v1's 29/39, and 22% more tokens). Each break traces to one of its new rules. The agent ships prompt **v1**, plus the tool and resolver fixes.
  - **f4 did not beat f3** (28/41 vs 30/41): it fixed its target but 4 other cases flipped. f3/r3 stays shipped.
  - **Seam 21:** the capstone LLM client had no pinned temperature, so a 2-case difference is within run-to-run noise. Temperature is now 0.
  - **Shipped agent, verified 2026-10-11 (`after_agent_v1`): 33/39 (85%)**, up from 29/39. Superseded clause quoted 0/12. Limitation of liability 17/20, indemnity 2/4. Trajectory gap -5.1 points (was -15.4). Router: 8% cheaper at the same 33/39.
  - **New honest findings from that run:**
    - the indemnity carve-out miss on C024 is reproducible at temperature 0 (weakness #5);
    - throttling cut prompt-cache hits from 51% to 6.5% and raised cost per question 13% (seam 27);
    - that run's latency is invalid, because rate-limit sleeps were counted (seam 26);
    - one empty answer, now handled (seam 28);
    - one case expectation was legally ambiguous (seam 29).
- **Needs people (the brief says so):**
  - the graded drill with a named squadmate (`week11/drill.md` has the steps and an empty row);
  - Thursday's fresh-eyes reviewer from another squad connecting their own MCP client (`README_CAPSTONE.md` section 3);
  - your spot-check of the 26 hand labels (`capstone/evals/hand_labels.json`).
- **Not built, on purpose:** semantic caching (staleness risk on amended contracts) and fine-tuning (nothing needed it).

## Part F -- commands

```
python contract_assistant.py                      # everything: setup if needed, MCP server, web app on :8000
python contract_assistant.py ask "What is the liability cap with Corrivale Energy?"
python contract_assistant.py find --text "terminat*" --day Thu --superseded
python contract_assistant.py trace 5b97fd3db47a
python contract_assistant.py check
python -m pytest -q tests
```
