# Contract Review Assistant (Week 12 capstone, Track F)

A lookup tool for Kestrel's four-lawyer legal team. Given a counterparty and a question, it:

- resolves the **amendment chain before quoting anything**,
- cites **clause number, document and effective date**, with a link to the page,
- resolves **defined terms** to their Schedule 1 definition instead of the ordinary meaning,
- **refers to counsel** instead of calling anything standard or acceptable.

It is auditable: every request is one trace, across the agent and the MCP hop.

Everything below was run on Windows 11 with Python 3.13. All company and person names are fictional.

## 1. Install (once)

1. **Python 3.11+** and a virtual environment:
   ```
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. **Tesseract OCR**, for the scanned contracts. Windows installer: https://github.com/UB-Mannheim/tesseract/wiki (the default path `C:\Program Files\Tesseract-OCR` is found automatically). macOS: `brew install tesseract`. Linux: `apt install tesseract-ocr`.
3. **A Groq API key** (free tier works, see the limits in section 6). Copy `.env.example` to `.env` and set `GROQ_API_KEY=gsk_...`.

## 2. Run it: one command

```
.venv\Scripts\python.exe contract_assistant.py
```

The first run builds the corpus and the index: 154 PDFs, OCR on 23 scanned ones, about 3 minutes. It then starts the contract-review MCP server on `127.0.0.1:8790` and the web app on **http://127.0.0.1:8000**. Later runs skip the build.

The first thing to try, from a second terminal, is a real question:

```
.venv\Scripts\python.exe contract_assistant.py ask "What is the liability cap in our contract with Corrivale Energy?"
```

You get the answer, citations in the form `[S2] clause 11.3, Amendment No. 2, Corrivale Energy Ltd, effective 2024-11-11, p.1`, the trace id, the tools it called, the tokens, the cost and the latency. Then look at that request hop by hop:

```
.venv\Scripts\python.exe contract_assistant.py trace <the trace id it printed>
```

Other subcommands:

| Command | What it does | Costs tokens? |
|---|---|---|
| `ask "..." --path fixed` | the Week 3-4 RAG pipeline (1 search, 1 answer) instead of the agent | yes, about 900 |
| `ask "..." --path auto` | the router: code decides fixed or agent | yes |
| `check` | resolver check on all 60 accounts against ground truth. Expected: every `*_doc_ok` 60/60 and `VERDICT: OK`; `cap_text_ok` is 57/60 because three scanned MSAs carry OCR misspellings inside the quoted cap (a known limit) | no |
| `eval --label mine --prompt v1 --retrieval r3` (the shipped agent; v2 was rejected) | the 39-case suite against the integrated system | yes, about 155k |
| `eval --judge-only mine --judge-model qwen/qwen3.8-27b` | the judge phase over a saved run | yes (judge only) |
| `find --text "terminat*" --day Thu` | the support-drill finder. `--text` searches the question, the answer AND the cited clause refs (so "survives termination" in a confidentiality answer matches too). A leading `!` marks an answer that relied on a clause already superseded for that account | no |
| `mcp` | only the MCP server, in the foreground | no |
| `setup --rebuild` | rebuild the corpus and index (stop the MCP server first) | no |

Offline tests: `.venv\Scripts\python.exe -m pytest -q tests` (26) and `cd agent_loops && ..\.venv\Scripts\python.exe -m pytest -q` (48).

## 3. Connect your own MCP client (the fresh-eyes reviewer)

The server is ours; your client should be yours. Connection details:

- URL: `http://127.0.0.1:8790/mcp` (Streamable HTTP)
- Header: `Authorization: Bearer fresh-eyes-reviewer`
- Discover the tools with `tools/list`. There are four: `lookup_counterparty`, `resolve_amendment_chain`, `resolve_defined_term`, `search_clauses`.
- Arguments, from `tools/list`: `lookup_counterparty(name)`, `resolve_amendment_chain(counterparty, clause)`, `resolve_defined_term(term, counterparty="")`, `search_clauses(counterparty, query, top_k=4)`. Results come back as **JSON text** in the first content item. With the Python SDK 2.x the fields are snake_case (`tool.input_schema`, `result.content[0].text`).
- Optional: send a W3C `traceparent` in the request `_meta`, and the server logs its span under your trace id. `python contract_assistant.py trace <your trace id>` shows it, marked `path: external MCP client`.
- `search_clauses` returns a `searched` field saying what your token could see, so "excluded for your token" is never confused with "does not exist".

Your token is rate-limited to 30 calls per minute. It never receives the privileged playbook, and all personal data in results is masked. Every call is logged with your token's name in `logs/mcp_server_spans.jsonl`.

Every log line records `prompt_version` (e.g. `v2-5417557f`, `f4-323e0395`: the version plus a hash of the exact prompt text) and `retrieval_version` (`r1` plain scoped search, `r3` amendment-aware). The history is in `capstone/prompts.py` and `week11/fix.md`.

## 4. Where everything is

| Deliverable | File |
|---|---|
| Architecture sketch (where the model calls are, where the money goes) | `capstone/docs/ARCHITECTURE.md`, `architecture.svg` |
| Seam list, as found | `capstone/docs/SEAMS.md` |
| Top 3 weaknesses, dated, before anyone asked | `capstone/docs/WEAKNESSES.md` |
| Eval report: per-run pass rates, indemnity and liability broken out, judge agreement, non-coverage | `capstone/reports/EVAL_REPORT.md` |
| Re-scored error taxonomy (modes, frequency, severity, trace ids, OCR rate, the integration-created modes) | `capstone/reports/TAXONOMY.md` |
| Trajectory eval and the outcome-vs-trajectory gap | `capstone/reports/TRAJECTORY.md` |
| Routing: the measured cost improvement | `capstone/reports/routing.md` |
| OCR error measurement | `capstone/reports/ocr_report.json` |
| Demo script (10 minutes, four parts) | `capstone/docs/DEMO_SCRIPT.md` |
| Fresh-eyes note | `capstone/docs/FRESH_EYES.md` |
| Week 11: drill, trace, eval case, RED/GREEN, cost by stage, 10x | `week11/` |
| Eval cases (frozen) and every run's raw results | `capstone/evals/cases.json`, `capstone/evals/results/` |

## 5. How it is built (pointers into the code)

| Part | Week | File |
|---|---|---|
| Single entry point | 12 | `contract_assistant.py` |
| One request = one trace; guard; citations; cost by stage; log record | 11-12 | `capstone/assistant.py` |
| Hand-built agent loop (no framework) | 7 | `capstone/agent.py` (reuses `agent_loops` LLMClient, budget, StepLog) |
| Fixed RAG path | 3-4 | `capstone/fixed_path.py` |
| Our MCP server (Streamable HTTP, token scopes, PII line, server spans) | 9/12 | `capstone/mcp_server.py` |
| MCP client with runtime discovery (stdio + HTTP) | 9 | `agent_loops/week9/mcp_tool_registry.py` |
| Amendment-chain / defined-term resolvers, counterparty lookup | 12 | `capstone/knowledge.py` |
| Counterparty-scoped hybrid retrieval (r1 / r2 / r3) | 3-4, 11 | `capstone/retrieval.py` |
| Ingest with the OCR fallback and OCR measurement | 3-4, 12 | `capstone/ingest.py` |
| Prompts, versioned and hashed into every log line | 11 | `capstone/prompts.py` |
| Counsel referral, enforced in code | 12 | `capstone/guard.py` |
| Traces, spans, log store, finder, drill, plant, backfill | 11 | `observability/` |
| Eval suite, assertions, judge, judge check | 6, 8 | `capstone/evals/` |
| Corpus generator (60 accounts, amendments, scans) | 12 | `capstone/corpus/` |

## 6. Known limits (read before trusting a number)

- **The corpus is generated**: one template and 60 fictional accounts, because the client's contracts are not available. The OCR errors are real Tesseract errors on generated scans.
- **Groq's free tier allows 200,000 tokens/day per model.** One full agent suite run is about 155k, so the eval runs are resumable and simply wait when the cap is hit.
- **The request log's background traffic is synthetic**, for the support drill. Which records are synthetic is listed in `logs/haystack_manifest.json`.
