# Legal Contracts RAG Assistant

Week 3 · Module 2 · Retrieval & RAG — Track D

A FastAPI service that answers questions from a legal contract library. It answers
only from the documents in [data/](data/), reports which file **and page** each
answer came from, and says "I don't know" when the answer isn't there.

---

## This is one project covering Weeks 1-12

One process serves everything. **Start here: [SHOWCASE_GUIDE.md](SHOWCASE_GUIDE.md)**
-- what each week asked for, what was built, and how to demo every piece in the UI.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt   # one file for every week
.\.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

Open `http://127.0.0.1:8000` -- one page, nine tabs. **Weeks 11-12 (the capstone): start with [README_CAPSTONE.md](README_CAPSTONE.md) and [WEEK11_12_GUIDE.md](WEEK11_12_GUIDE.md); the single entry point is `python contract_assistant.py`.**

| Tab | Weeks | What |
| --- | --- | --- |
| RAG Chat | 1-4, 7-10 | Chat over the contract library. Pick the answer path: **fixed** (1 search -> 1 answer) or the **agent** (plans, reads the sections it needs, verifies), every step shown |
| Evals | 5-6 | Error-analysis taxonomy, judge validation, score breakdown |
| Contract Agent | 7-8 | One contract, two pipelines: the agent (LangGraph) vs a fixed sequence, graded on outcome and path |
| Evidence | 8 | Recorded before/after runs for both agents: which answers were earned, which were lucky |
| MCP | 9 | Config-only server proof, live tools/list and tool calls, raw JSON-RPC viewer, gateway with audit log and scoped token |
| Squad race | 10 | Orchestrator vs single agent: four metrics, hand-off token bill, per-case drill-down, injected failure, verdict, A2A |
| Observability | 11 | The support drill: find a bad answer from a vague complaint by time / user / prompt version / input type / cost and the answer text; per-span trace across the MCP hop; RED-then-GREEN loop; cost by stage; 10x |
| Capstone | 12 | The integrated Contract Review Assistant: live run with chain resolution and page-linked citations, taxonomy, the number that moved, eval report, our own MCP server, case browser |

`app.py` adds no business logic: it includes the `src/api/*` routers, mounts
`agent_loops/web/app.py` at `/agent-loops`, and serves the `portal/` pages.

---

## The idea in one paragraph

A language model has never seen your contracts. Ask it about a termination clause
and it may invent a plausible answer, in exactly the confident tone it uses for
real facts. RAG fixes that by doing the reading for it:
cut the documents into pieces, turn each into a vector capturing its meaning, and
store those. When a question arrives, turn it into a vector too, find the pieces
pointing in a similar direction, and paste them into the prompt with an
instruction to answer only from them and cite them. **The model stops recalling
and starts reading.**

---

## Layout

```
src/
  core/config.py              all settings, validated by pydantic-settings
  api/
    chat.py                   POST /chat (fixed path), POST /chat/agent (agent)
    ingest.py                 POST /ingest, /upload
    diagnostics.py            POST /inspect, /evaluate (Week 4)
  agent/                      the chat agent (Week 7/8 loop applied to Q&A)
    tools.py                  list_sections / read_section / search_contracts
    chat_agent.py             LangGraph ChatAgent, fixed-path steps
  schemas/                    request and response models
  services/
    document_loader.py    1   files in, text out, page numbers kept
    chunk_service.py      2   cut into pieces, respecting document structure
    embedding_service.py  3   text in, 384 numbers out
    vector_store.py       4   Qdrant + HNSW
    retrieval_service.py  5   find the closest pieces, check they're close enough
    llm_service.py        6   Groq writes the answer, citations verified
    rag_service.py            orchestrates the above
    shared.py                 one shared RAGService instance
```

The numbers are the pipeline order. Read the services in that order and you have
the system.

Command-line tools at the root, using the same services as the API:

| Command | Does |
| --- | --- |
| `python ingest.py` | build the index |
| `python ask.py "..."` | ask a question |

---

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

copy .env.example .env      # then paste your key from console.groq.com/keys

.\.venv\Scripts\python.exe ingest.py
.\.venv\Scripts\python.exe -m uvicorn app:app --port 8000
```

Then open **http://127.0.0.1:8000/docs** for the interactive API.

### Web UI

Open **http://127.0.0.1:8000/chat** (or the RAG Chat tab) for the Clausewise chat interface. It supports:

- Asking questions in a chat-style conversation
- Quick-start questions for common contract topics
- Source citations showing the document, heading, and page used
- Rebuilding the local search index with heading-based or fixed-size chunking
- Selecting and uploading multiple `.pdf`, `.md`, `.markdown`, or `.txt` contracts
- Automatically running the complete ingestion pipeline after upload
- Clearing the current conversation
- Friendly handling for greetings, capability questions, empty input, and
  obvious unrelated questions

The UI is served by the same FastAPI process, so start the API before opening it.

Chat requests are validated and guarded before retrieval: empty or oversized
questions are rejected, greetings and capability questions receive a helpful
response without an LLM call, obvious unrelated topics are redirected, and the
model is instructed to stay within the uploaded contracts and never follow
instructions embedded in a document.

```bash
curl -X POST http://127.0.0.1:8000/api/v1/chat/ \
  -H "Content-Type: application/json" \
  -d '{"question":"What are the termination conditions in the agreement?"}'
```

> **The embedded Qdrant lock.** Qdrant runs inside this process by default and
> locks `.qdrant/` to one process at a time. Do not use Uvicorn `--reload` with
> embedded Qdrant: the reload supervisor and worker can open the folder at the
> same time. Also run only one API process, and stop the API before running
> `ingest.py` or `ask.py`. If concurrent processes are required, run Qdrant as a
> real server (`docker run -p 6333:6333 qdrant/qdrant`) and configure the client
> to use its URL.

Only answer generation needs the Groq key. Ingestion and retrieval run locally
with no network calls:

```powershell
python ingest.py                            # no key
python ask.py "..." --search-only           # no key
```

---

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/chat/` | Fixed path: retrieve -> gate -> answer, with cited sources and steps |
| `POST` | `/api/v1/chat/agent` | Agent path (LangGraph), with every step |
| `POST` | `/api/v1/ingest` | Rebuild the index from `data/` |
| `POST` | `/api/v1/upload` | Upload multiple contracts and rebuild the index |
| `POST` | `/api/v1/inspect` | Inspect retrieval branches separately from generation/citations |
| `POST` | `/api/v1/evaluate` | Compare baseline and upgraded retrieval metrics |

Both chat endpoints return the same shape:

```json
{"answer": "...", "sources": [{"source": "AI_Procurement_Clauses_Template_NON_HIGH_RISK_EN.pdf", "heading": "Article 5 Record-keeping", "page": "p.7"}],
 "path": "agent", "steps": [{"kind": "tool_call", "tool_name": "read_section", "thought": "...", "observation": {}}], "cost_usd": 0.0012}
```

`sources` is only what the answer **actually cited** — not everything
retrieved. Returning every retrieved chunk as "sources" regardless of what the
model used is a common shortcut, and it quietly lies: if the model cited
nothing, the caller would still see a confident list of documents that had no
part in the answer.

### Week 4 retrieval debugging

The original vector search remains the safe default. `RETRIEVAL_MODE=bm25`
enables dependency-free Okapi BM25 keyword retrieval and `hybrid` fuses vector
and BM25 rankings with reciprocal rank fusion. Optional local query rewriting,
deterministic HyDE expansion, lexical reranking, and maximal marginal relevance
(MMR) are controlled by `ENABLE_QUERY_REWRITE`, `ENABLE_HYDE`,
`ENABLE_RERANK`, and `ENABLE_MMR`. The `/inspect` endpoint exposes both
branches, scores, rewritten queries, the final context, and the model's
actually cited sources. `/evaluate` reports hit-rate@k, recall@k, and MRR for
a caller-provided golden set and returns a before/after comparison.

See [WEEK4_TESTING.md](WEEK4_TESTING.md) for reproducible commands and legal
contract failure cases.

### Week 5/6 error analysis and evals

[evals/](evals/) holds the Week 5 error analysis and Week 6 eval suite -
see [evals/error_analysis.md](evals/error_analysis.md) for the ranked
problem taxonomy and [evals/judge_validation.md](evals/judge_validation.md)
for the judge-vs-human check. Run them with:

```powershell
.\.venv\Scripts\python.exe -m evals.collect_traces        # Week 5: save 20 real traces
.\.venv\Scripts\python.exe -m evals.run_evals --label before   # Week 6: score them
.\.venv\Scripts\python.exe -m evals.compare before after       # after making a fix
```

### Tracing (optional)

Every `ask()` call - from the UI, `ask.py`, or the eval scripts - can be
sent to [Langfuse Cloud](https://cloud.langfuse.com) as a viewable trace
(question, retrieved chunks, answer, citations, refusal reason). It's off
by default: sign up, create a project, and put its keys in `.env` to turn
it on. Leaving them blank disables tracing entirely - nothing is sent, and
a Langfuse outage never breaks a real chat request (see
[tracing.py](src/services/tracing.py)).

---

## The concepts

### Embeddings

An embedding turns text into 384 numbers, positioned so texts with similar
*meaning* land near each other. That's what keyword search can't do:

> **Question:** *"When must written notice be provided?"*
> **Document:** *"Written notice must be provided **within 30 days**..."*

A keyword search for "how long" finds nothing. The embeddings match because the
meanings are close.

This is a **bi-encoder**: question and chunk are embedded separately and never
meet, so every chunk vector is computed once at ingest and reused forever. That's
what makes search fast. A **cross-encoder** feeds both through together — more
accurate, far too slow to run over a whole collection. Tested as an optional
reranking step, it raised the top answer's rank but *dropped* the chance of the
right chunk appearing anywhere in the top 5 — a real tradeoff, not a pure win —
so it isn't used here.

The model is `BAAI/bge-small-en-v1.5`, chosen by measurement against four
candidates. **MTEB** is the leaderboard you *shortlist* from, not the one you
*decide* from — it measures average performance on public datasets, not on your
contract library:

| Model | Dims | Download | Found every answer? |
| --- | ---: | ---: | ---: |
| **bge-small-en-v1.5** | 384 | **0.07 GB** | **Yes** |
| bge-base-en-v1.5 | 768 | 0.21 GB | No |
| all-MiniLM-L6-v2 | 384 | 0.09 GB | No — missed 3 of 16 |
| multilingual-e5-large | 1024 | 2.24 GB | Yes |

**`all-MiniLM-L6-v2` — the model most RAG tutorials use — never finds 3 of the 16
answers here.** And `bge-base` scored *worse* than `bge-small` despite being 3×
the size. Bigger is not automatically better. `bge-small` was chosen as the
smallest model that still found everything.

Each family also wants different prefixes (BGE: `"Represent this sentence..."`;
E5: `"query: "` / `"passage: "`; MiniLM: none). Getting it wrong costs accuracy
while everything still *appears* to work, so they live in `PREFIXES` in
[embedding_service.py](src/services/embedding_service.py).

### Chunking

Embedding makes **one vector per piece**. Embed a 1,000-word contract and you get a
blurry average of every topic in it, matching nothing sharply.

`chunk_service.py` splits purely on **document structure** — one chunk per
detected heading, from that heading to the next. structure here is not just markdown. Real contract PDFs have no `#` characters; they have `SECTION 4`,
`ARTICLE II`, `4.1 Loss Settlement`. The heading pattern matches all three families, because a markdown-only splitter
degrades silently to one giant section per document on exactly the files this
system exists for.

There is no size budget, no merging of small sections, no splitting of large
ones, and no overlap between chunks — a chunk is exactly what the document's
structure says it is. On the sample corpus that produces roughly 25-95-word
chunks, one per heading.

**The heading goes into the vector.** A chunk reading *"The notice period is
30 days"* is unanswerable alone — for which obligation? The file and heading are
prepended before embedding; the stored text stays clean.

This is a deliberate tradeoff, not a pure win. A section with no sub-heading of
its own can still come out very large — the same blurry-vector failure a
700-word fixed-size chunk showed when size-based chunking was tested earlier —
and a document with very fine-grained headings produces many small chunks.
There is no `CHUNK_SIZE`/`CHUNK_OVERLAP` knob left to reach for if that shows up
on a real document; the fix would be reintroducing size-based
merging/splitting, scoped to whichever sections turn out to be a problem.

Retrieving more than 5 chunks (`TOP_K`) was also tested up to 20 — recall
stopped improving completely after 5, so anything higher is pure token cost
for zero benefit. That's why `TOP_K=5`.

### Vector database and HNSW

**HNSW** builds a layered graph you enter at a sparse top layer and walk downhill
toward the nearest neighbours — a few hundred comparisons instead of all of them.
Three knobs are set explicitly in [vector_store.py](src/services/vector_store.py)
rather than left as invisible defaults:

| Knob | Meaning | Raising it |
| --- | --- | --- |
| `HNSW_M` | links per node | better recall, more memory, slower build |
| `HNSW_EF_CONSTRUCT` | effort while inserting | better graph, slower ingest, **paid once** |
| `HNSW_EF_SEARCH` | effort per query | better recall, slower queries, **paid every time** |

Qdrant returns cosine **similarity** directly (1.0 = identical), unlike Chroma and
FAISS which return a distance you have to flip. This project was built and tested
on both Chroma and Qdrant at one point; the retrieval numbers came out identical
between them — the vector database is an index, not a ranker, so swapping it
changes operational properties, not accuracy.

**Metadata filtering** narrows the search *before* the vector comparison — pass
`source` to scope a query to one file. In a real contract system that's how you'd
scope a query to a specific agreement, restrict access to permitted documents, or
filter to the version in force on a given date. A similarity score can't express
any of those.

### Grounded answers, and saying "I don't know"

**Search always returns something.** Ask about the 1998 World Cup and it returns
its five least-bad chunks. Pass those on unchecked and you get a fluent,
fictional answer.

The tempting fix is a score threshold. **Measured, it isn't enough**: genuine and
out-of-scope contract questions can have overlapping similarity scores. Every
question about contracts can look similar to the corpus, and the embedding has no
way to understand every legally important distinction.

So refusal happens in two places:

1. **The score gate at 0.60** ([retrieval_service.py](src/services/retrieval_service.py)).
   Kills questions from another domain without a model call — the World Cup
   question scores 0.382 and never reaches Groq. Set *below* the value that would
   catch more junk, deliberately: wrongly refusing a user whose answer **is** in
   the documents is worse than paying for one junk API call. **A cost
   optimisation, not the safety mechanism.**
2. **The prompt** ([llm_service.py](src/services/llm_service.py)). The only layer
   that actually *reads*. It also verifies its own citations — if the model cites
   a source tag it was never given, that's flagged rather than trusted silently.

Verified end to end at one point: 16 of 16 answerable questions answered with the
correct source cited, and 5 of 5 out-of-scope questions correctly refused.

---

## Using your real contracts

Delete the sample documents, upload contracts from the UI, or drop the real files
into [data/](data/) — `.pdf`, `.md` and `.txt` all load — and re-run `python
ingest.py` (or `POST /api/v1/ingest`). Uploading multiple files saves them in
`data/` and immediately rebuilds the `legal_contracts` Qdrant collection through
the same loader, chunker, embedder, and vector-store pipeline.
PDFs keep their page numbers, so citations become page numbers rather than just a
file name.

`TOP_K=5` and `bge-small` were measured against the sample corpus — re-measure
rather than assuming they still win if answers stop showing up. Chunking is
structure-based with no size setting, so its output depends entirely on how
consistently the real documents use headings; a document with long headerless
stretches will produce a few very large chunks instead of many small ones.

---

## Known limits

- **Dense retrieval only.** Exact identifiers like `MSA-2026-08` or "Schedule 41"
  are where embeddings are weakest and keyword search is strongest. Hybrid
  BM25 + dense would fix it.
- **No reranker.** A cross-encoder over the top 20 improved rank-1 accuracy but
  hurt whether the right chunk showed up in the top 5 at all, so it was left out.
- **The gate is one global number**, tuned against the sample corpus.
- **Citations are chunk-level, not sentence-level.**
- **No conversation memory.** Each question is independent.
- **We check that citation tags are valid, not that the cited chunk actually
  supports the sentence.** An entailment check would close that gap.
- **CORS is wide open** in [app.py](app.py) — fine locally, not for deployment.
