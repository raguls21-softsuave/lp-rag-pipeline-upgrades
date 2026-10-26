# Week 11 -- cost per query, by stage

## The request from the drill (trace `5b97fd3db47a...`, fixed path, prompt f1, retrieval r1)

| Stage | What it is | Tokens | Cost | Latency |
|---|---|---|---|---|
| Retrieval | `search_clauses` over MCP: bge-small embedding + Qdrant + BM25, scoped to account C037; its 5 passages billed as model input | 295 in | $0.0000346 | 110 ms (59 ms inside the MCP server) |
| Generation | system prompt + question + the model's answer | 291 in / 222 out | $0.0001673 | 1,161 ms |
| Tools | none on the fixed path | 0 | $0 | 0 ms |
| **Total** | 256 of the 586 input tokens were served from Groq's prompt cache | 586 / 222 | **$0.0002019** | 1,272 ms |

## Per question, across the suite (real runs, mean)

| Path | n | Generation | Retrieval | Tools | Total / question | LLM time | Retrieval time | Tool time |
|---|---|---|---|---|---|---|---|---|
| Agent (v1/r1) | 39 | $0.000485 (87%) | $0.000002 (0%) | $0.000068 (12%) | **$0.000554** (3,969 tokens) | 4,610 ms | 7 ms | 124 ms |
| Fixed, before (f1/r1) | 41 | $0.000119 (71%) | $0.000048 (29%) | $0 | **$0.000167** (766 tokens) | 864 ms | 90 ms | 0 ms |
| Fixed, after (f3/r3) | 41 | $0.000159 (76%) | $0.000050 (24%) | $0 | **$0.000209** (916 tokens) | 1,516 ms | 96 ms | 0 ms |

How it is attributed (`capstone/assistant.py: cost_by_stage`). Each LLM call's input tokens are split by where the characters came from:

- system prompt, tool schemas, question and the model's own earlier turns are **generation**;
- `search_clauses` results are **retrieval**;
- every other tool result (amendment chain, defined terms, counterparty record) is **tools**.

Output tokens are generation, and cached tokens are priced at the cache rate. Embedding, Qdrant and the MCP server run locally and cost no tokens, so they appear as latency only. The split is a char-proportional estimate, because Groq bills one total per call.

## What the split says (attribute first, then optimise)

- **Retrieval is not where the money is.** On the agent path it is 0%: the agent uses the chain resolver, not search. On the fixed path it is about 25-30%.
- **The agent's biggest line is overhead, not reasoning.** About 955 tokens of system prompt plus four tool schemas go out with *every* model call, about 3.3 calls per question. That is roughly 3,100 of the 3,154 "generation" input tokens. Groq's automatic prompt cache already serves 51% of the agent's input tokens at half price; the stable prefix (system prompt first, schemas next) is what makes the cache hit.
- **The fix cost money:** f3/r3 is +$0.000042 per question (+25%) over f1/r1. r3 adds the replacing amendment's passage and f3 asks for the superseded link to be cited too, so more input and longer answers. That is the price of not quoting a superseded clause.

## The one measured cost improvement (Week 11 deliverable)

**Route by path: the fixed path (f3/r3) for clause lookups, the agent for everything else.** It is measured on the same suite cases, not projected. See `capstone/reports/routing.md` (written after the agent's after-run): per-question cost and pass rate under the routing policy, against all-agent.
