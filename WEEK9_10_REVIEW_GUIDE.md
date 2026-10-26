# Weeks 9 and 10 -- how to explain them in the review

Two weeks, two questions:
- **Week 9:** can a new tool server be added with config only, and can that be proved?
- **Week 10:** does a multi-agent squad beat the single agent, or just cost more?

Everything below is a real recorded run. The files live in `Rag/agent_loops/week9/` and
`Rag/agent_loops/week10/`. Study notes for MCP are in [WEEK9_MCP_GUIDE.md](WEEK9_MCP_GUIDE.md).

---

# Week 9 -- MCP: bolt on the contract-repository server without touching the agent

## The story in 30 seconds
> "Our agent's tools used to be wired into the code. Now it discovers them over MCP at runtime.
> The knowledge team's contract-repository server went live with five lines of config and zero
> lines of agent code. A real query then used one of its tools. On top of that we put a
> gateway in front of both servers: one front door, an audit line per call, and a scoped token
> whose denials the model can recover from."

## Rubric, line by line

| Criterion (points) | Show | Say |
|---|---|---|
| Config-only swap, zero-line diff (30) | `git diff 82cbc64 7e2f67f --stat` gives one file, `mcp_config.json`, +5. `agent_diff.txt` is empty. Then `cross_server_query.txt` | "Between the two commits the only change in the whole repo is the server block in the config. The agent sees an object with `schemas()` and `execute()`; `MCPToolRegistry` fills it from `tools/list`. The trace shows the new server's tool was actually used: `get_amendment_chain (server: contract-repository)`, with the right answer, 'Clause 12 added by Amendment 2, in force since 2023-06-01'." |
| Raw handshake, annotated, model-call location (25) | `wire.json`, `wire_annotated.md` | "initialize, the server's capabilities, initialized, tools/list, tools/call -- every field annotated. The model call happens nowhere in this exchange. It happens in the host: before tools/call to choose the tool, and after it to read the result." |
| Docstring as prompt, plus a recoverable error (20) | `docstring_rewrite/before_after_tool.py`, `error_before_after.md` | "Same failing call, only the tool's text changed, and the model's behaviour changed. Before the rewrite it retried; after it, it asked the user. That proves the docstring and error text act as a prompt. It also shows why you measure a rewrite instead of assuming it helped." |
| Tool counts from tools/list (15) | `tool_count_before.txt` / `tool_count_after.txt` | "5 before and 8 after, printed by the discovery code: it adds `lookup_contract`, `get_effective_date` and `get_amendment_chain`." |
| 5-line risk note (10) | `risk_note.md` | Who wrote it, what it reaches, what it logs, what a stolen token could do. "Ship, scoped, and audit every call." The gateway is that answer, built. |

## The advanced part: the gateway (bonus)
`week9/gateway/gateway_server.py`
- **One front door:** the agent connects only to the gateway. The gateway connects to both
  servers as an MCP client and re-exposes all 8 tools.
- **Tool-shadowing guard:** it refuses to start if two servers expose the same tool name.
- **Scoped token:** the token comes from the agent's MCP config, and `tokens.json` maps it to
  a caller and a policy. The renewal token denies `get_amendment_chain` but allows
  `lookup_contract`.
- **Recoverable denial:** *"Access denied ... This is a permission decision, not an outage --
  do not retry this tool. Tools this token may use: [...]"*.
- **Audit line per call:** see `audit.log`:
  `{"caller": "renewal-review-agent (scoped)", "tool": "get_amendment_chain", "contract_id": "MSA-2021-0142", "decision": "denied", ...}`
- **Proof with the real model** (`scoped_denial_transcript.txt`): the agent called the denied
  tool once, did not retry, and answered *"I'm unable to verify the presence or effective date
  of clause 12 ... with the tools available to me"*. It didn't invent a date.

Say: "This is the risk note turned into code. Every call is attributable, the token is
least-privilege, and a denial is information the model can act on, not a crash."

## Honest points to have ready
- **"Is the diff against today's code zero?"** No. `agent_reviewer.py` changed later for the
  Week 7-8 work. The proof is the commit pair where only the config changed.
- **The connector bug:** running the live query exposed a latent bug in `mcp_tool_registry.py`
  (SDK v2 renamed `inputSchema` to `input_schema`). It's fixed, and the connector isn't the
  agent module.
- **Requirement 5** shows behaviour *change*, not clear *improvement*. That's stated honestly
  in the file.

---

# Week 10 -- race the contract squad against the single agent

## The story in 30 seconds
> "Same 10 Week-6 cases, same Week 6 checks and judge, two arms. The squad tied the single
> agent on pass rate, 50% each, at 29% lower cost and a far better p99. But when one worker
> failed it hid the failure. So the verdict is keep -- conditionally."

## The two arms
| Arm | What it is |
|---|---|
| Single agent | The LangGraph chat agent: it chooses between `list_sections`, `read_section` and `search_contracts` itself |
| Orchestrator | A LangGraph graph. **plan** (an LLM splits the question and names the defined terms it depends on; terms that don't exist in the contract are dropped). Then **clause_worker** and **defined_terms_worker** run **in parallel**: narrow prompts, only their own evidence, the definitions supplied as attached context. Then **synthesize**, using the same Week 6 answer function |

Design choices that answer the brief's "common mistakes":
- **No re-sending everything:** the synthesizer receives the workers' extracts, not whole documents.
- **Narrow workers:** neither worker has the single agent's full toolset.
- **Same ruler:** the same 10 cases, picked by fixed rule (`case_selection.py`), with no new cases.
- **p99 reported:** alongside p50.

## Rubric, line by line

| Criterion (points) | Show | Say |
|---|---|---|
| All four numbers, both arms, same 10 cases (30) | `race_table.md` | Pass rate 50% vs 50%. p50 4.0s vs 2.6s. p99 69.3s vs 8.2s. Tokens 77,000 vs 48,619. Cost $0.00136 vs $0.00097 per question. "Latency is clean: a cool-down between runs and judging afterwards, so the rate limiter and the judge don't inflate it." |
| Re-send multiplier, attributed (25) | Top of `handoffs.log` | "**0.6x** (48,619 / 77,000). The dominant hand-off is 'orchestrator -> clause_worker', **70%** of all orchestrator tokens, because it carries the retrieved passages. Without the single agent's one expensive summary question it is 0.76x, so the saving isn't just one outlier." |
| Worker failure, actual behaviour (20) | `failure_case.md` | "We made the defined-terms worker return 500 on q07. In one line: it **retried once, then answered without the definitions and did not disclose it**. That's the 'lied' outcome, even though the synthesizer had been told to say so. Lesson: disclosure belongs in code, not in a prompt." |
| Verdict with two numbers, sunk cost named (15) | `verdict.md` (10 lines) | "Sunk cost first: I built this all week, and that is not a reason to keep it. It is keep, conditionally: same 50% pass rate, 29% cheaper, p99 8.2s vs 69.3s. But only after fixing the summary-question refusal and the silent failure. Otherwise kill it." |
| Hand-off log with tokens (10) | `handoffs.log` | Every case: the plan, each hand-off with exact billed tokens (input and output, from the API's usage field), payload size and status. The single agent's tokens for the same case are shown alongside. |

## Where the arms actually differ (know these three cases)
- **q04:** the orchestrator passed and the single agent failed.
- **q19, "Summarize this contract":** the single agent passed, after reading four articles
  (18,882 tokens, 75s; that run is its p99). The orchestrator **refused**. That's Week 6's
  "over-broad refusal" problem type showing up again.
- **q13:** the orchestrator's answer cited a source that doesn't support the claim (judge 1/5).

Most other failures are on **both** arms, for the same reason. Week 6's expected terms are
literal: "6 June" fails the expected term "6th", and "GBP 3 million" fails "3m", even with a 5/5
judge score. That's a property of the Week 6 ruler, and it hits both arms equally.

## The checker fix (say it before they find it)
Week 6's expected-terms check compared raw text. "risk-management" written with a U+2011 non-breaking
hyphen and "4th of July" with U+202F spaces counted as missing terms. It now folds typography
only, for both arms; wording is unchanged. The table shows both: **50% / 50%** with the fix,
**50% / 40%** with the checker as it was. One case moved: the orchestrator's q04.

## Bonus: AgentCard and the A2A lifecycle
- `agent_card.json`: two skills (answer with citations, resolve defined terms), modes,
  streaming, and OAuth2 scopes `contracts:read` / `contracts:amendments:read`.
- `a2a_lifecycle.md`:
  - The worker's sub-task should end **failed**: a 500 is an outage the user can't fix.
  - The orchestrator task should end **completed with a stated partial result**, not silently.
  - **input-required** is for a question the requester can answer, e.g. "which date governs:
    before or after Amendment 2 (2023-06-01)?"
- **What A2A adds over plain REST:** a discoverable contract (the card) plus a task lifecycle.
  Work can stream, pause at input-required, and end in an explicit state, instead of a bare
  HTTP 500.

## Likely questions
- **"Why is multi-agent cheaper here? The brief warns it's usually more expensive."** Because
  of the context strategy: workers hand over extracts, and the single agent sometimes reads
  whole articles (q19). If every hop re-sent the documents, the multiplier would be above 1.
- **"Is 10 cases enough?"** It's the brief's fixed set. A one-case swing is 10 points, so 50 vs
  50 is a tie, not a win.
- **"What would you fix first?"** Disclose a failed defined-terms lookup in code, and stop
  refusing summary questions. Then re-run the same 10 cases.

---

---

# Showing it in the app (about 8 minutes)

Start the app (`.venv\Scripts\python.exe -m uvicorn app:app --port 8000`) and open http://127.0.0.1:8000.

**MCP W9 tab** -- the rubric's order, top to bottom (chips at the top jump to each part):
1. *Where everything runs* diagram: "the model is only in the host; servers and the gateway never call one."
2. *Proof 1*: the two commit cards, the diff stat (one file, +5), the green config diff, the big **0** for the
   agent module, then the cross-server trace (`get_amendment_chain`, server: contract-repository) and its answer.
3. *Discovery*: recorded **5 -> 8** with the new tools marked; pick a config and press **Run tools/list live**
   (no model, ~2 s) -- the table is what the model reads.
4. *Raw JSON-RPC*: click messages 1 to 7; JSON on the right, the hand annotation under it.
5. *Gateway*: the token policy table; choose **scoped** + `get_amendment_chain` and press **Call tool** -- the
   denial text appears and a highlighted row lands in the audit log. Then show the real-model card beside it.
6. *Docstring as prompt* and the *risk note* at the bottom.

**Squad race W10 tab**:
1. The verdict banner first, then the five small charts (one per metric, each its own scale; hover any bar).
2. *Multiplier*: **0.6x**, dominant hand-off "orchestrator -> clause_worker" 70%; the squad diagram's node borders
   scale with their token share; the two per-case charts (hover for exact tokens).
3. Click **q19** in the case table: single passes, orchestrator refused; then **q13** (judge 1/5). Each opens both
   answers, failed checks, the plan and the hand-off log for that case.
4. *Failure*: the timeline (plan, 500, 500, degrade, answer) and the **LIED** badge, with the one-line reading.
5. Optional: **Run both arms** live on one question (~10k tokens).
6. Bonus: the A2A state diagram (gold = what happened, red = where the worker task belongs, blue = input-required)
   and the AgentCard skills.

**RAG Chat tab** -- both weeks inside the chat itself:
- **Squad (W10)** path: click the *W10 squad* example. The answer's steps are the four hand-offs, the two workers
  marked *parallel*, each with its billed tokens.
- **Agent + MCP tools (W9)** path: click the *W9 MCP* example. The agent DISCOVERS the contract-repository tools
  through the gateway. With the **full** token it answers "clause 12 added by Amendment 2, in force since
  2023-06-01", citing both live records. Switch the token to **scoped** and ask again: `lookup_contract` is allowed,
  `get_amendment_chain` shows the red denial in the steps, and the answer says clause 12 is not in the base
  contract and that the amendment history could not be checked -- no guessed date.
- **Compare all three**: fixed, agent and squad side by side on the same question.

## Commands (from `Rag/`, app stopped)
```powershell
.\.venv\Scripts\python.exe -m agent_loops.week10.race            # resumable full run (~35 min)
.\.venv\Scripts\python.exe -m agent_loops.week10.race --report   # rewrite reports from saved data
cd agent_loops
..\.venv\Scripts\python.exe -m week9.run_with_mcp --config mcp_config_server1_and_2.json --list-only
..\.venv\Scripts\python.exe -m week9.run_with_mcp --config mcp_config_gateway_scoped.json --query "Contract MSA-2021-0142: does it have a clause 12, and since when?"
..\.venv\Scripts\python.exe -m pytest -q
git diff 82cbc64 7e2f67f --stat
```
