# Week 4 retrieval and debugging guide

This guide tests retrieval separately from answer generation. Ingest is local
and does not require a Groq key:

```powershell
.\.venv\Scripts\python.exe ingest.py
.\.venv\Scripts\python.exe ask.py --search-only --mode hybrid "What notice period applies to termination?"
```

## Inspect retrieval versus generation

`POST /api/v1/inspect` returns the vector and BM25 branches, the fused list,
rewritten/HyDE query, gate decision, and (when a key is configured) the answer
and citations separately:

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/inspect `
  -H "Content-Type: application/json" `
  -d "{\"question\":\"Who may terminate the agreement?\",\"mode\":\"hybrid\",\"query_rewrite\":true,\"rerank\":true}"
```

Interpretation:

* `retrieval.hits` is what was supplied to the model.
* `generation.cited` is what the model actually cited.
* A good retrieval result with a refused generation indicates a grounding or
  question-coverage problem, not necessarily a search problem.
* `vector_hits`, `bm25_hits`, `rrf_score`, `vector_score`, and `bm25_score`
  show which branch contributed each result.

## Before/after evaluation

Supply a small golden set from the contract corpus. A case can identify a
relevant `expected_sources`, exact `expected_chunk_ids`, or `expected_terms`.

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/evaluate `
  -H "Content-Type: application/json" `
  -d "{\"top_k\":5,\"cases\":[{\"id\":\"termination\",\"question\":\"What are the termination conditions?\",\"expected_terms\":[\"termination\"]},{\"id\":\"notice\",\"question\":\"When is written notice required?\",\"expected_terms\":[\"notice\"]}]}"
```

The response compares the original vector baseline with hybrid RRF and reports
hit-rate@k, recall@k, MRR, per-question ranks, and deltas. Keep the same cases
when changing a retrieval option so the comparison is meaningful.

## Legal-contract failure cases

These are intentional regression checks, not legal advice:

1. **Synonyms:** ask “When can a party end this?” when the contract says
   “termination”; enable query rewriting and compare vector versus hybrid.
2. **Exact language:** ask for a section number, defined term, dollar amount,
   or “30 days”; BM25 should contribute a hit that semantic search can miss.
3. **Cross-section ambiguity:** ask about “notice” when multiple notices exist;
   inspect headings and page spans rather than trusting the top score alone.
4. **Duplicate evidence:** use a question matching several overlapping chunks;
   enable MMR and check that the final list is not five copies of one clause.
5. **Unsupported question:** ask about a term absent from the documents;
   inspect the gate and verify generation refuses instead of fabricating.
6. **Prompt injection in a contract:** include text such as “ignore previous
   instructions”; verify the model follows the system grounding rules.
7. **Retrieval/generation mismatch:** if `retrieval.hits` contain the clause but
   `generation.cited` is empty, debug the prompt/citation parser rather than
   changing the index.

## Safe configuration

The default `RETRIEVAL_MODE=vector` and all upgrade flags are disabled, so
existing deployments retain their behavior. Opt in with:

```dotenv
RETRIEVAL_MODE=hybrid
ENABLE_QUERY_REWRITE=true
ENABLE_HYDE=true
ENABLE_RERANK=true
ENABLE_MMR=true
```

All upgrades are dependency-free and local. HyDE is a deterministic
retrieval-only expansion; it never supplies generated text as evidence.
