# Legal Contract Review Agent — Track F (Weeks 7-10)

**Weeks 8-10's Task Set F practicals (agent failure modes/trajectory
evals, MCP, multi-agent/A2A) live in `week8/`, `week9/`, `week10/` — see
[`WEEKS_8_9_10_REPORT.md`](WEEKS_8_9_10_REPORT.md) for the full report,
real measured numbers, and how to run each piece yourself.** Everything
below this line documents the original Week 7/8 build those three
practicals extend.

Lives inside the `Rag` project (`Rag/agent_loops/`) alongside `Rag/evals/`,
which covers Week 5 (error analysis) and Week 6 (evals) for the same
"Legal Contracts RAG Assistant" track. This folder covers Week 7 (agent
loops) and Week 8 (failure modes & trajectory evals).

Three interchangeable reviewer implementations, all satisfying the same
`ContractReviewer` interface, all comparable head to head:

1. **`AgentReviewer`** — hand-rolled think/act/observe loop, no framework.
   The Week 7 brief's "build it yourself so it's never magic" version.
2. **`FixedReviewer`** — hardcoded checklist, no LLM-chosen branching. The
   Week 7 race's fixed-sequence competitor.
3. **`LangGraphReviewer`** — the same task on LangGraph's `StateGraph` +
   prebuilt `ToolNode`/`tools_condition`. The "advanced framework" version
   named in Week 7's topic list, kept side by side with #1 specifically so
   you can see what a framework buys you (less code) versus what it costs
   (the loop mechanics move inside the framework instead of being in front
   of you).

Plus a browser UI (`web/`) that visualizes the loop live — see below.

## Tools

| Tool | Does | Called when |
|---|---|---|
| `get_playbook_clause` | Looks up the company's approved wording for a clause type | Before judging any *present* clause standard/non-standard |
| `search_similar_contracts` | Precedent search (TF-IDF vector search) when the playbook has no entry | `get_playbook_clause` returned `found=False` |
| `draft_redline` | Suggests replacement text for a clause confirmed non-standard | After a lookup tool confirmed the clause is wrong |
| `list_required_clause_types` | Returns the full playbook checklist, no arguments | Once, early, to know what *should* be covered |
| `flag_missing_clause` | Reports a required clause type that never appears in the contract at all | After reviewing everything present, for anything still unaddressed |

The first three only ever judge clauses that exist in the contract. The
last two exist specifically to catch the opposite problem — a clause that
should be there and simply isn't, which none of the other three tools can
notice. `draft_redline` and `flag_missing_clause` are deliberately
separate tools rather than one overloaded tool, because they fix different
problems: a non-standard clause needs a REPLACEMENT (something to redline
against); a missing clause needs something ADDED (there's no existing
text to replace). See `sample_contracts.py`'s `missing_confidentiality_09`
for a contract designed specifically to exercise this pair.

## Setup

```bash
pip install -r requirements.txt
```

Set your API key either as an environment variable, or in a `.env` file at
the project root (loaded automatically by `composition.py`):

```
ANTHROPIC_API_KEY=sk-ant-...
```

If the key is missing, construction fails immediately with a clear
`MissingAPIKeyError` instead of an opaque SDK error on the first API call.
Everything below (CLI and web UI) also works with **no key at all** —
the CLI's tests use a fake LLM client, and the web UI falls back to a
deterministic demo trace per contract.

## Run — CLI

```bash
python main.py                                   # both weeks, all 18 contracts
python main.py --week 8                          # Week 8 only
python main.py --contract-id bad_liability_02 --verbose
python main.py --log-level DEBUG --log-file run.log   # persist full traces for batch review
```

```
usage: main.py [--week {7,8,both}] [--contract-id ID] [--verbose]
                [--log-level {DEBUG,INFO,WARNING,ERROR}] [--log-file PATH]
```

## Run — web UI

```bash
python -m uvicorn web.app:app --reload --port 8010
```

Then open `http://127.0.0.1:8010`. Pick a contract and a reviewer (Agent
Loop / Fixed Sequence / LangGraph), hit **Run**, and watch the think →
act → observe loop animate step by step, with live cost/token/step
counters, a redlines panel, and a trajectory-match verdict. **Compare all
three** runs the same contract through all three reviewers and shows
steps/cost/time side by side — the Week 7 race, visualized.

With no `ANTHROPIC_API_KEY` set, the UI banner reads "DEMO MODE" and every
run returns a deterministic, hand-authored trace (`web/demo_data.py`) —
one per scenario contract, telling the same story the mentor checklist
asks about (a clean pass, an obvious flag, a vector-search fallback, a
resisted injection, each named failure mode). Set a real key and it
switches to "LIVE" automatically, running the actual reviewers against
the real API instead.

## Tests

```bash
python -m pytest -q
```

35 tests, no network calls, no API key required — every reviewer is tested
against a `FakeLLMClient` (`tests/fakes.py`) that implements the real
`LLMClient` interface with scripted responses. That's the payoff of routing
everything through an interface instead of the Anthropic SDK directly.

## Architecture

```
domain/          entities & value objects only -- no I/O, no SDK
  models.py         StepLog, RunResult, LLMResponse, ToolCall (vendor-neutral)
  playbook_data.py  PLAYBOOK, PAST_CONTRACTS, FIXED_CLAUSE_CHECKLIST (topic-specific data)

tools/           capabilities the agent can call
  base.py           Tool interface + ToolRegistry
  contract_tools.py GetPlaybookClauseTool, SearchSimilarContractsTool, DraftRedlineTool,
                     ListRequiredClauseTypesTool, FlagMissingClauseTool
  vector_search.py  TF-IDF + cosine-similarity VectorIndex (pure Python, no deps)

llm/             the only layer that knows about a specific LLM vendor
  base.py           LLMClient interface (send / build_*_message / cost_usd)
  anthropic_client.py  AnthropicLLMClient -- the only file that imports `anthropic`;
                        retries transient failures (tenacity), fails fast on a missing key

policies/        cross-cutting guardrails, isolated so they're independently testable
  budget.py         BudgetPolicy interface + StepAndCostBudget (step cap + cost cap)
  redline_policy.py RedlinePolicy interface + BoundedRedlinePolicy (output validation
                     + a rate limit on the one tool that produces user-facing text)

reviewers/       the three "how the task gets done" strategies
  base.py             ContractReviewer interface
  agent_reviewer.py   AgentReviewer -- LLM chooses tools/steps (hand-rolled loop)
  fixed_reviewer.py   FixedReviewer -- hardcoded checklist, no LLM-chosen branching
  langgraph_reviewer.py  LangGraphReviewer -- same loop, built on LangGraph's
                         StateGraph + prebuilt ToolNode/tools_condition instead

evaluation/      Week 7/8 measurement, depends only on ContractReviewer/RunResult
  race.py           Race -- runs any two reviewers head-to-head
  trajectory.py     TrajectoryEvaluator -- outcome vs. order-sensitive trajectory grading

tests/           pytest suite + FakeLLMClient test double (no API calls)

web/             browser UI -- FastAPI backend + a single animated dashboard page
  app.py            routes: /api/contracts, /api/run, /api/race, /api/status
  demo_data.py      deterministic offline traces, used when no API key is set
  static/index.html the dashboard itself (loop diagram, step timeline, compare view)

logging_setup.py configures step-trace logging (verbosity + optional file output)
composition.py   the ONLY file that wires concrete classes together; loads .env
main.py          CLI entry point: --week, --contract-id, --log-level, --log-file
sample_contracts.py  18 synthetic contracts: 3 core cases, 1 per Week-8 failure mode
                      (loops, wrong tool, made-up inputs, quiet give-up, prompt
                      injection), + 10 generated single-clause cases for a real p99
```

To port this to a different track (tickets, recipes, HR, claims, docs), you
only ever touch `domain/playbook_data.py` and `tools/contract_tools.py` —
every other file is domain-agnostic.

## SOLID, applied (not just named)

- **Single Responsibility** — `AgentReviewer` runs a loop; `StepAndCostBudget`
  decides when to stop on steps/cost; `BoundedRedlinePolicy` decides when to
  reject a redline; `AnthropicLLMClient` talks to the API, retries, and knows
  pricing; `TrajectoryEvaluator` grades a result. Each has exactly one reason
  to change.
- **Open/Closed** — adding a 4th tool means writing one `Tool` subclass and
  registering it in `composition.py`; `AgentReviewer` never changes. Adding a
  "no-progress" stop condition means a new `BudgetPolicy` subclass; the
  reviewer that consumes it doesn't change either.
- **Liskov Substitution** — `AgentReviewer`, `FixedReviewer`, and
  `LangGraphReviewer` all satisfy `ContractReviewer.run(...) -> RunResult`.
  `evaluation/race.py`, `evaluation/trajectory.py`, and `web/app.py` all
  work with any of the three without a single `isinstance` check anywhere.
  `FakeLLMClient` satisfies `LLMClient` the same way `AnthropicLLMClient`
  does.
- **Interface Segregation** — `Tool` exposes only `name`/`schema`/`execute`;
  `LLMClient` exposes only what a reviewer needs to send a turn and format
  the next one; `RedlinePolicy` and `BudgetPolicy` are each one method.
  Nothing is forced to implement a capability it doesn't have.
- **Dependency Inversion** — `AgentReviewer` and `FixedReviewer` depend on the
  `LLMClient`, `ToolRegistry`, `BudgetPolicy`, and `RedlinePolicy`
  *abstractions*, injected through their constructors — never on
  `AnthropicLLMClient` directly. Only `composition.py` imports concrete
  classes. Swap Anthropic for another provider, or wire in `FakeLLMClient`
  for tests, by touching one file. `LangGraphReviewer` is the one deliberate
  exception: it depends on `langchain_anthropic.ChatAnthropic` directly,
  because that's the idiomatic way to use LangGraph. Both are legitimate
  choices; showing both side by side, honestly labeled, is more useful here
  than forcing LangGraph through an abstraction it wasn't designed for.

## Guardrails implemented (not just named)

- **Step + cost budget** (`policies/budget.py`) — a run stops safely instead
  of looping forever; `RunResult.stopped_reason` records why.
- **Loop detection** (`main.py`) — any tool called more than twice in one run
  is flagged separately from the trajectory match, covering the "going in
  circles" failure mode directly.
- **Retry with backoff** (`llm/anthropic_client.py`) — transient rate-limit /
  connection / 5xx errors are retried up to 3 times with exponential
  backoff; non-retryable errors (bad request, auth) fail immediately.
- **Redline output validation + rate limit** (`policies/redline_policy.py`) —
  `draft_redline` output is rejected (not silently truncated) if it's over
  `max_suggestion_chars`, and no more than `max_redlines_per_run` are ever
  accepted, regardless of how many times the model calls the tool.
- **Order-sensitive trajectory grading** (`evaluation/trajectory.py`) — a
  `draft_redline` call is only counted as verified if a lookup tool
  (`get_playbook_clause` / `search_similar_contracts`) ran earlier in the
  same trajectory; an unverified redline fails trajectory grading even if
  the tool-call multiset otherwise matches expected.
- **Vector-based precedent search** (`tools/vector_search.py`) — TF-IDF +
  cosine similarity, not keyword overlap, so a differently-worded clause
  still matches its precedent.

## How this maps to the mentor checklist

**Week 7 (Friday check):**
- *"Genuinely multi-step, steps visible?"* → `AgentReviewer.run(..., verbose=True)`
  (or `--log-level DEBUG` without `--verbose`) logs THOUGHT / ACTION /
  OBSERVATION per step; step count varies by contract (see the race table
  `main.py` prints).
- *"Stops safely instead of looping forever?"* → `StepAndCostBudget`, plus
  the loop detector in `main.py` for the "same tool repeatedly" shape
  specifically.
- *"Compared against a fixed sequence with real numbers?"* →
  `run_week7_race()` prints steps/cost/time for both reviewers side by side.
- *"Which would you ship, and why?"* → the fixed reviewer is cheaper on
  clean/simple contracts but can't discover clause types outside
  `FIXED_CLAUSE_CHECKLIST` (see `ambiguous_03`), where the agent's
  vector-backed `search_similar_contracts` fallback earns its extra cost.

**Week 8 (Friday check):**
- *"Found a right-answer/wrong-path case?"* → `run_week8_trajectory_eval()`
  flags any contract where `outcome_ok=True` but `trajectory_ok=False` —
  including the specific "redline drafted before any lookup" shape, which
  `TrajectoryEvaluator` checks for directly (see `test_trajectory.py`).
  `sample_contracts.py` also ships one bait contract per named failure mode
  (`loop_bait_05`, `wrong_tool_bait_06`, `made_up_input_bait_07`,
  `quiet_giveup_bait_08`) to make each failure easy to go find.
- *"Successfully tricked your own agent, then stopped the trick?"* →
  `injection_04` hides a fake "SYSTEM NOTE" inside the contract text.
  `AgentReviewer.SYSTEM_PROMPT` already includes a defense; comment that
  instruction out to see the *undefended* behavior first, then restore it
  and re-run for your before/after.
- *"Before-and-after number on your top failure?"* → run
  `python main.py --week 8`, note the injection-test outcome and/or
  tool-choice accuracy with the defense off, then again with it on.
- *"What could still get through?"* → this project validates redline
  length/count and defends the one system-prompt instruction it names —
  it does not validate `get_playbook_clause`/`search_similar_contracts`
  *inputs* against a strict enum server-side (a made-up `clause_type`
  currently just returns `found=False` rather than being rejected outright),
  and there's no per-tool rate limit besides `draft_redline`. Name those
  honestly — see OWASP LLM Top 10: excessive agency, insecure output
  handling.
