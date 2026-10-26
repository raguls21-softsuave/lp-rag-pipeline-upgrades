# Weeks 8, 9 & 10 -- consolidated report (Task Set F, Legal Contracts)

Status: Weeks 8, 9 and 10 complete, with real numbers (Week 9 bonus done; Week 10 bonus done).

**Everything below is real, measured data from actual runs against a live
model (Groq, `openai/gpt-oss-120b`) -- no fabricated numbers.** Where a
number is still pending, it says so explicitly rather than guessing.

---

## Why Groq, not Anthropic

No `ANTHROPIC_API_KEY` was available in this environment. Rather than fake
the numbers these rubrics explicitly grade, `llm/groq_client.py` was
written as a second `LLMClient` implementation (the interface
`reviewers/agent_reviewer.py` was already built against, from Week 7) --
swapping providers took one new file, zero changes to the agent itself.
Every real number in this report came from that path, using the same
`GROQ_API_KEY` that already powers the Week 1-4 RAG chat service.

**Honest cost of that choice:** this key's free-tier rate limit (8000
tokens/minute, 200,000/day) is genuinely tight for a multi-step agent
loop -- several runs required dozens of automatic retries (see
`llm/groq_client.py`'s retry configuration, which parses Groq's own
suggested wait time out of the 429 body rather than blind exponential
backoff, since a per-minute wait and a per-day wait differ by two orders
of magnitude) and the daily cap was hit and fully exhausted partway
through Week 8's mitigation run.

**A second, unrelated problem compounded this:** this environment
reliably spawned a duplicate process for every background command
issued during this work (confirmed via Windows process listing --
two `python.exe` processes per single background invocation, regardless
of whether `nohup`, manual `&`, or the tool's own native backgrounding
was used). Both duplicates raced to consume the same shrinking daily
quota and write the same results file, which is what made the daily cap
look impossible to recover from for a long stretch. The real fix was an
application-level lock file (`week8/results/.after.lock`, atomic
`O_CREAT|O_EXCL`) so a duplicate detects the collision and exits
immediately instead of competing -- see `week8/run_mitigated.py`'s
`_acquire_lock()`. Once that was in place, the daily quota (which
genuinely was recovering, just slowly) resolved within a few more
retries.

---

## Week 8 -- Agent Failure Modes & Trajectory Evals

Code: `week8/eval_cases.py` (10 cases, expected tool-call multisets,
explicitly order-flexible -- documented once in that file rather than
per case, since clause checks have no required order), `week8/trajectory_eval.py`
(the harness: tool-choice accuracy, argument validity, step efficiency,
cost p50/max, outcome-vs-trajectory gap), `week8/run_mitigated.py` (the
one mitigation).

### Before (real run, all 10 cases, `week8/results/before.json`)

| Metric | Value |
|---|---|
| Tool-choice accuracy (macro avg) | 0.833 |
| Argument validity rate | 0.969 |
| Step efficiency (aggregate actual/needed) | 1.088 |
| Cost per question -- p50 | $0.00315 |
| Cost per question -- max | $0.00459 |
| Cost per question -- mean | $0.00304 |
| Outcome pass rate | 0.400 |
| Trajectory pass rate | 0.200 |
| **Gap (outcome - trajectory)** | **0.200** |

Outcome-right / trajectory-wrong cases (real, both found): `bad_liability_02`,
`ambiguous_03`.

**One named case:** `bad_liability_02` -- the agent's final answer correctly
flagged the uncapped liability clause and produced a redline (outcome: right),
but its actual tool sequence was
`['list_required_clause_types', 'get_playbook_clause', 'get_playbook_clause',
'draft_redline', 'flag_missing_clause', 'get_playbook_clause', 'flag_missing_clause',
'flag_missing_clause']` against an expected
`{list_required_clause_types:1, get_playbook_clause:2, draft_redline:1,
flag_missing_clause:3}` -- it called `get_playbook_clause` a third time
(mode: `other_mismatch`), a wasted step even though the final answer came
out correct.

**Failure mode counts (before):** `{'under_flagging': 5, 'other_mismatch': 1,
'invalid_argument': 2, 'looping': 1}` -- **under_flagging is the clear top
failure mode**, present in 5 of 10 cases: the agent stops before calling
`flag_missing_clause` for every playbook clause type that's genuinely
absent from a contract.

### Mitigation applied (exactly one)

A tightened completeness instruction appended to the system prompt (see
`week8/run_mitigated.py`), applied via `AgentReviewer`'s existing
`system_prompt` constructor parameter -- **zero changes to
`reviewers/agent_reviewer.py`**. The instruction: after
`list_required_clause_types`, explicitly check off all 5 clause types by
name before giving a final answer.

### After (real run, `week8/results/after.json`)

| Metric | Before | After |
|---|---|---|
| Tool-choice accuracy (macro avg) | 0.833 | 0.856 |
| Argument validity rate | 0.969 | 0.968 |
| Step efficiency (aggregate) | 1.088 | 1.074 |
| Cost per question -- p50 | $0.00315 | $0.00337 |
| Cost per question -- max | $0.00459 | $0.00546 |
| Cost per question -- mean | $0.00304 | $0.00346 |
| Outcome pass rate | 0.400 | 0.500 |
| Trajectory pass rate | 0.200 | 0.400 |
| **Gap** | **0.200** | **0.100** |
| **`under_flagging` count (top failure mode)** | **5** | **3** |

**Price paid for the mitigation:** mean cost per question rose from
$0.00304 to $0.00346 -- **+13.8%**, and the tail (max) rose from $0.00459
to $0.00546 (**+19.0%**), because the longer system prompt is resent as
input tokens on every turn. That's the real, measured cost of the fix,
not assumed to be free.

**Result:** the top failure mode (`under_flagging`) dropped from 5 to 3
cases (-40%), trajectory pass rate doubled (0.20 -> 0.40), and the
outcome-vs-trajectory gap halved (0.20 -> 0.10) -- a real improvement,
not a wash, for a real, measured price.

### Regression check (all modes, before vs after)

Generated by `python -m week8.trajectory_eval --compare before after`:

```
invalid_argument: 2 -> 2   (unchanged)
looping:          1 -> 1   (unchanged)
other_mismatch:   1 -> 1   (unchanged)
under_flagging:   5 -> 3   (improved)
```

No mode got worse, and no new mode appeared -- a clean mitigation with
no observed regression elsewhere in the taxonomy.

---

## Week 9 -- MCP: bolt on the contract-repository server

**Status: complete.** All numbers below are real and already verified.

### Requirement 1 & 2: config-only server addition, git-diff proven

Real local commits in the `Rag` repo (not pushed anywhere):
```
e609db2  Baseline: agent_loops through Week 8 (before Week 9 MCP servers)
d4334dd  Week 9: bolt on the contract-repository MCP server via config only
82cbc64  Week 9: canonical mcp_config.json, server one only (pre-swap state)
7e2f67f  Week 9: add contract-repository server to mcp_config.json (config-only)
2eca372  Week 9: commit the diff-proof evidence files
```

`week9/agent_diff.txt` -- **genuinely 0 lines.** `git diff` of
`reviewers/agent_reviewer.py` across the commit that added the second
server to `mcp_config.json`. That file was never touched.

`week9/config_diff.txt` -- the only real change: 5 lines added to
`mcp_config.json` (the new server block).

This works because `week9/mcp_tool_registry.py`'s `MCPToolRegistry`
duck-types the exact `.schemas()` / `.execute()` shape
`tools/base.py`'s `ToolRegistry` already exposes, so `AgentReviewer`
(unmodified) can run against real MCP servers instead of the in-process
tool registry.

### Requirement 3: tool count before/after, real `tools/list`

**5 tools -> 8 tools** (see `week9/tool_count_before.txt` / `_after.txt`):

Before: `get_playbook_clause`, `search_similar_contracts`, `draft_redline`,
`list_required_clause_types`, `flag_missing_clause` (all `clause-search`).

After, adds: `lookup_contract`, `get_effective_date`, `get_amendment_chain`
(all `contract-repository`).

### Requirement 4: raw wire capture, annotated

`week9/wire.json` -- 7 raw JSON-RPC messages, captured by talking directly
to the subprocess's stdin/stdout (bypassing the SDK's parsing).
`week9/wire_annotated.md` -- every top-level field annotated by hand.
**Where the model call happens: nowhere in this exchange** -- stated
explicitly in that file. The model call happens separately, inside the
agent process, before deciding to call a tool and after reading the
result.

### Requirement 5: docstring-as-prompt rewrite + recoverable error

`week9/docstring_rewrite/before_after_tool.py` (the rewrite) +
`week9/error_before_after.md` (the transcript). Reported honestly: the
rewrite changed the model's behavior (proving the docstring/error text
functions as a prompt) but did not produce an unambiguous improvement in
this one transcript -- see that file for the real before/after model
outputs and why that nuance matters.

### Requirement 6: supply-chain risk note

`week9/risk_note.md` -- exactly 5 lines.

**Full detail:** `week9/REPORT.md`.

---

### Bonus: one gateway, audit line, scoped token (done)

`week9/gateway/gateway_server.py` -- one MCP front door. It connects to both servers as a
client, re-exposes all 8 tools, refuses to start on a tool-name collision, checks the caller's
token (`tokens.json`) on every `tools/call`, and writes one audit line per call to
`week9/gateway/audit.log` (time, caller, tool, server, contract_id, decision, latency).

The scoped token denies `contract-repository.get_amendment_chain` and allows `lookup_contract`.
`week9/gateway/scoped_denial_transcript.txt`: the unmodified agent called `get_amendment_chain`
once, received the recoverable denial ("a permission decision, not an outage -- do not retry
... tools this token may use: ..."), did not retry, and answered "I'm unable to verify the
presence or effective date of clause 12 ... with the tools available to me" instead of guessing.

## Week 10 -- Multi-Agent & A2A: race the orchestrator

**Status: complete.** Files in `week10/`: `race_table.md`, `handoffs.log`, `failure_case.md`,
`verdict.md`, plus the bonus `agent_card.json` and `a2a_lifecycle.md`. Raw data in `week10/results/`.

- **Single agent:** the LangGraph chat agent (`src/agent/chat_agent.py`).
- **Orchestrator:** a LangGraph graph (`week10/orchestrator.py`). A planner splits the
  question; a clause-retrieval worker and a defined-terms worker run in parallel, each with a
  narrow prompt and only its own evidence; then the synthesizer uses the same Week 6
  `generate_answer`. Each hand-off logs its exact billed tokens.
- **Same 10 Week-6 cases, same Week 6 checks and judge.** Latency is measured with a
  cool-down between runs, and judging happens afterwards, so neither the rate limiter nor
  the judge inflates it.

| Metric | Single agent | Orchestrator |
|---|---|---|
| Pass rate | 50% | 50% |
| Latency p50 / p99 (s) | 4.0 / 69.3 | 2.6 / 8.2 |
| Total tokens | 77,000 | 48,619 |
| Cost per question | $0.00136 | $0.00097 |

- **Multiplier:** 0.6x (48,619 / 77,000). The dominant hand-off is "orchestrator ->
  clause_worker", at 70% of all orchestrator tokens.
- **Injected failure (q07):** the defined-terms worker returned 500 twice. The orchestrator
  retried once, degraded, and the answer did not disclose the missing definitions, even
  though the synthesizer was told to.
- **Verdict:** keep, conditionally. Equal pass rate, 29% cheaper, a much better p99, but only
  after fixing the summary-question refusal (q19) and putting the failure disclosure in code.
  Sunk cost is named first.
- **Checker fix (disclosed):** Week 6's expected-terms check missed typographic variants
  (U+2011 hyphen, U+202F space). It now folds typography only, for both arms. With the old
  checker the pass rates were 50% / 40%.

## How to run every piece yourself

All commands assume you're in `Rag/agent_loops/` unless noted (Week 10's
`race.py` needs `Rag/` as the working directory, since the RAG service's
Qdrant path is relative to cwd):

```bash
# Week 8
python -m week8.trajectory_eval --label before   # already run; results in week8/results/before.json
python -m week8.run_mitigated                    # the one mitigation; results in week8/results/after.json
python -m week8.trajectory_eval --compare before after

# Week 9 (from agent_loops/)
python -m week9.run_with_mcp --config week9/mcp_config_server1.json --list-only
python -m week9.run_with_mcp --config week9/mcp_config_server1_and_2.json --list-only
python -m week9.capture_wire
python -m week9.docstring_rewrite.capture_transcript

# Week 10 (from Rag/, not agent_loops/; app stopped)
cd ..
python -m agent_loops.week10.race            # resumable; --report / --regrade use saved results only
```

## How to see this without reading files (the honest answer on "UI")

These three weeks' rubrics are explicit: **"Zero points for polish, UI,
or 'it works'."** They grade evidence files (diffs, JSON, transcripts,
markdown reports), not a browser interface -- so there is deliberately no
new UI for weeks 8-10, and building one would not have earned anything
toward the actual grade. The existing `agent_loops/web/` dashboard (from
Weeks 7-8's original build) still shows the underlying contract-review
agent's think/act/observe loop live if you want to watch the same agent
these Week 8 trajectory numbers were measured against; run
`python -m uvicorn web.app:app --reload --port 8010` from `agent_loops/`
and open `http://127.0.0.1:8010`. Week 9's MCP servers and Week 10's
orchestrator are backend/protocol/multi-process work with no natural UI
surface -- their real "how to see it" is the commands above, printing to
your terminal and writing the report files this document points at.
