# Architecture -- one page

![architecture](architecture.svg)

## Where the model calls happen, and where the money goes

| Step | Model call? | Cost per question (measured) | Latency (mean) |
|---|---|---|---|
| Router (`route_path`), guard, citation expansion | no (code) | $0 | under 1 ms |
| Agent loop: about 3.3 calls to gpt-oss-120b | **yes** | $0.000554 (3,969 tokens; 51% of input from the prompt cache) | 4.6 s (rate-limit waits included) |
| Fixed path: 1 call to gpt-oss-120b | **yes** | $0.000209 (916 tokens) | 1.5 s |
| MCP hop (client to contract-review server) | no | $0 | 7-124 ms |
| Scoped retrieval (bge-small, Qdrant, BM25) | no (local CPU) | $0; its passages are billed as model input: 24% of fixed-path cost | 90-110 ms |
| Chain / defined-term resolvers | no | $0; their results are about 12% of agent cost as model input | 1-60 ms |
| Ingest + OCR (once) | no | $0 | about 3 min for 154 PDFs |
| Eval judge (Qwen), suite only | **yes** | about $0.0012 per judged answer | -- |

**The agent's biggest cost line is not the question or the evidence.** It is about 955 tokens of system prompt and tool schemas re-sent on every call. Groq's automatic prompt cache bills that repeated prefix at half price, which is why the prompt is kept first and stable.

## The hops one trace id crosses

1. `ContractAssistant.ask()` opens the root span (`invoke_agent`) with a 32-hex trace id.
2. Every model call is a `chat` span carrying tokens, cached tokens, cost and latency.
3. Every tool call is an `execute_tool` span on the client. Its span id goes into the MCP request's `_meta` as a W3C `traceparent`.
4. The contract-review server parses the traceparent and writes its own `execute_tool` span with that trace id and that parent. It runs in a separate process, and its spans are written to `logs/mcp_server_spans.jsonl`.
5. `python contract_assistant.py trace <id>` merges both into one tree. A client that sends no traceparent (an external one) still gets a server span, under a fresh id, so its calls are never invisible.

## What leaves the process (the PII / privilege line)

| Data | Leaves to Groq (the model)? | Leaves to an MCP client? | In the request log? |
|---|---|---|---|
| Clause text needed for the answer | yes (it is the evidence) | yes, PII-masked | context ids only, not the text |
| Signatory names, emails, phones, IBANs | no: masked before the model sees tool results | no: masked on the server | no: masked in question and answer |
| The fallback playbook (privileged legal advice) | only for a counsel token | **never** to a sales or external token | -- |
| Questions and answers | yes | -- | yes, PII-masked |
