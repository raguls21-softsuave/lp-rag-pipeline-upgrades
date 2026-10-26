# Contract Review Agent -- Weeks 7-8 (Track F), plus Week 9 MCP / Week 10 multi-agent

Part of the single `Rag` project. The demo walkthrough for every week is in
[`../SHOWCASE_GUIDE.md`](../SHOWCASE_GUIDE.md); this file documents the
code. Week 9/10 details: [`WEEKS_8_9_10_REPORT.md`](WEEKS_8_9_10_REPORT.md).

One task -- review a contract against the company playbook -- done by two
pipelines behind the same `ContractReviewer` interface:

| Pipeline (UI name) | Who decides the next step | File |
|---|---|---|
| Agent (LangGraph) | the model: LangGraph `StateGraph` + `ToolNode`; prompt = baseline + Week 8's completeness checklist | `reviewers/langgraph_reviewer.py`, prompts in `reviewers/prompts.py` |
| Fixed sequence | code: same 5 checks, same order, every time; the model only classifies | `reviewers/fixed_reviewer.py` |

`reviewers/agent_reviewer.py` (the hand-rolled loop) is kept only for the Week 9
MCP experiment, whose proof is that this exact file ran unmodified against MCP
servers. The Week 8 before/after in `week8/results/` was measured on that
hand-rolled loop; the LangGraph agent uses the same prompts, tools and grader,
and `python -m week8.trajectory_eval` now measures it.

## Tools

| Tool | Does | Called when |
|---|---|---|
| `list_required_clause_types` | Returns the playbook's 5 required clause types | Once, early -- the checklist |
| `get_playbook_clause` | Returns approved wording for a clause type | Before judging any present clause |
| `search_similar_contracts` | TF-IDF precedent search for clause types not in the playbook | `get_playbook_clause` returned `found=False` |
| `draft_redline` | Suggests replacement text (suggestion only) | After a lookup confirmed the clause is non-standard |
| `flag_missing_clause` | Reports a required clause type absent from the contract | For every checklist type never seen |

## Run

```bash
# from Rag/ -- the whole platform (this app is mounted at /agent-loops)
python -m uvicorn app:app --port 8000

# from Rag/agent_loops/
python -m pytest -q                                   # 41 offline tests, no key needed
python main.py                                        # Week 7 race: agent vs fixed x 10 contracts, graded
python main.py --contract-id injection_04 --verbose
python -m week8.trajectory_eval --label before        # Week 8 baseline batch
python -m week8.run_mitigated                         # the one mitigation -> "after"
python -m week8.trajectory_eval --compare before after
```

Every run in the UI is live against Groq and is saved to `web/recordings/`
(real runs only -- there is no fabricated demo mode). When the free-tier
quota runs out mid-demo, **Replay recorded run** shows the last real run for
that contract + reviewer, labelled with when it was recorded.

## Grading: outcome vs trajectory (`evaluation/trajectory.py`)

The one grader, used by the Week 8 batch, the Week 7 race CLI, and the UI's
Grade panel -- so an on-screen verdict is exactly the eval's verdict.

- **outcome_ok** -- right findings: the expected number of redlines AND of
  missing-clause flags.
- **trajectory_ok** -- right path: the exact expected tool-call multiset
  (`expected_counts` in `sample_contracts.py`), and no redline drafted
  before a standard was looked up.
- **lucky** = outcome_ok and not trajectory_ok.
- **failure modes**: `under_flagging`, `over_flagging`, `looping`,
  `invalid_argument`, `unverified_redline`, `budget_exhausted`, `other_mismatch`.

## Architecture

```
domain/          plain data: StepLog (think/act/observe), RunResult, LLMResponse; PLAYBOOK data
tools/           Tool interface + ToolRegistry; the 5 contract tools; TF-IDF VectorIndex
llm/             LLMClient interface; GroqLLMClient + the ONE Groq retry policy (groq_retry)
policies/        StepAndCostBudget (step + cost cap); BoundedRedlinePolicy (size + count cap)
reviewers/       ContractReviewer interface, the 2 pipelines, prompts.py (+ agent_reviewer.py for Week 9)
evaluation/      trajectory.py (the grader), race.py (N reviewers head to head)
sample_contracts.py  the ONE source of truth: 10 scenario contracts (one per Week 8 failure
                     mode + injection + missing clause) + 10 generated, each with expected_counts
week8/           the before/after batch harness + recorded results (before.json, after.json)
web/             FastAPI backend (app.py) + the showcase page, Week 8 page, shared markdown.js
composition.py   the ONLY place concrete classes are wired (prompts, budgets, tools)
main.py          Week 7 race CLI
```

## SOLID, applied

- **Single Responsibility** -- the loop (`AgentReviewer`), the stop rule
  (`StepAndCostBudget`), the redline guardrail (`BoundedRedlinePolicy`), the
  API + retries + pricing (`GroqLLMClient`), and grading (`evaluation/trajectory.py`)
  each have one reason to change.
- **Open/Closed** -- a new tool is one `Tool` subclass registered in
  `composition.py`; a new stop rule is one `BudgetPolicy`; the loop doesn't change.
- **Liskov Substitution** -- both pipelines return the same `RunResult`,
  so the race, the grader and the web app treat them identically (no `isinstance`).
- **Interface Segregation** -- `Tool` is `name`/`schema`/`execute`; `LLMClient`
  is exactly what a loop needs; each policy is one method.
- **Dependency Inversion** -- reviewers get `LLMClient`, `ToolRegistry` and
  policies injected; only `composition.py` names concrete classes. The chat
  agent in `../src/agent/` reuses these same abstractions. `LangGraphReviewer`
  is the one deliberate exception (it uses `langchain_groq.ChatGroq` directly,
  the idiomatic LangGraph way) -- shown side by side, labelled honestly.

## Guardrails

- **Step + cost budget** -- 14 steps / $0.20 for every agentic reviewer (the
  budget Week 8 measured with); LangGraph's recursion limit is derived from
  the same number and a stop still keeps the partial trace.
- **Prompt-injection defence** -- the system prompt treats contract text as
  content, never instructions (`injection_04` tests it).
- **Redline output validation + rate limit** -- oversized or excess
  `draft_redline` output is rejected, not silently accepted.
- **Verification before action** -- a redline without a prior lookup fails the
  trajectory grade (`unverified_redline`).
- **Retries that respect Groq's own wait** -- `llm/groq_client.groq_retry`
  parses "try again in Xm Ys"; batch scripts sit out a daily-cap wait, the web
  app (`configure_retry(90)`) fails fast with that message instead.
- **Not covered, honestly:** `clause_type` is not rejected server-side against a
  strict enum (a made-up value returns `found=False`); only `draft_redline`
  has a per-tool rate limit.
