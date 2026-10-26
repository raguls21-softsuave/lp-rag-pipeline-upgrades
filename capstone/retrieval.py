"""
Counterparty-scoped clause search: the Week 3-4 retrieval pipeline with a
scope filter.

Sixty executed MSAs share one template, so an unscoped "termination notice"
search returns sixty near-identical clause 13.2 chunks and the top hit is
whichever account happens to embed closest -- a confident citation from the
wrong contract. Every search here is therefore scoped: the account's own
documents plus the shared reference documents (Schedule 1, the law table),
and the privileged playbook only for a caller whose token allows it.

Pieces reused unchanged: EmbeddingService (bge-small), Qdrant, BM25,
reciprocal_rank_fusion. Hybrid, because clause numbers ("11.3") are exactly
what BM25 matches and embeddings blur.

Retrieval versions (logged on every request as retrieval_version):
  r1  plain scoped hybrid search
  r2  amendment-aware: a hit whose clause a later amendment replaced is
      marked SUPERSEDED, and the replacing amendment's text is added to the
      results -- the Week 11 retrieval-layer fix (first attempt)
  r3  r2 without the duplicate passage it could add; also marks an amendment
      hit IN FORCE -- the version shipped after the suite caught r2/f2's regression
"""

from __future__ import annotations

from qdrant_client import QdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchAny, MatchValue

from capstone.ingest import COLLECTION, QDRANT_DIR
from src.services.embedding_service import EmbeddingService
from src.services.lexical_service import BM25
from src.services.retrieval_service import reciprocal_rank_fusion

SHARED_TYPES = ["SCHEDULE", "TABLE"]


class ScopedRetriever:
    def __init__(self, knowledge, client=None):
        self.knowledge = knowledge
        self.embedder = EmbeddingService()
        self.client = client or QdrantClient(path=str(QDRANT_DIR))
        self._bm25 = {}

    def _scope(self, account, privileged):
        types = SHARED_TYPES + (["PLAYBOOK"] if privileged else [])
        return [c for c in self.knowledge.chunks if c["account"] == account or (c["account"] is None and c["doc_type"] in types)]

    def _bm25_for(self, account, privileged):
        key = (account, privileged)
        if key not in self._bm25:
            self._bm25[key] = BM25(self._scope(account, privileged))
        return self._bm25[key]

    def search(self, account, query, top_k=4, privileged=False, retrieval_version="r1"):
        types = SHARED_TYPES + (["PLAYBOOK"] if privileged else [])
        scope = Filter(should=[
            FieldCondition(key="account", match=MatchValue(value=account)),
            Filter(must=[FieldCondition(key="doc_type", match=MatchAny(any=types))]),
        ])
        response = self.client.query_points(
            collection_name=COLLECTION, query=self.embedder.generate_query_embedding(query), limit=12,
            query_filter=scope, with_payload=True)
        vector = [{**p.payload, "score": float(p.score), "vector_score": float(p.score)} for p in response.points
                  if p.payload.get("account") in (account, None)]
        lexical = self._bm25_for(account, privileged).search(query, 12)
        fused = reciprocal_rank_fusion([vector, lexical])[:top_k]

        passages = []
        for hit in fused:
            doc = self.knowledge.by_file[hit["source"]]
            ref = self.knowledge.ref(doc, clause=hit.get("clause"), text=hit["text"], chunk_id=hit["chunk_id"],
                                     page=hit.get("page_start"))
            ref["heading"] = hit["heading"]
            passages.append(ref)

        if retrieval_version in ("r2", "r3"):
            replaced = self.knowledge.superseded_clauses(account)
            seen = {p["chunk_id"] for p in passages}
            if retrieval_version == "r3":
                # r3 = r2 without its duplicate: r2 appended the replacing amendment even when that same
                # amendment chunk was already a hit, so the model saw it twice (suite case lol_unlimited_C024)
                seen |= {(p["file"], p["clause"]) for p in passages}
                for p in passages:
                    if p["doc_type"] == "AMENDMENT" and p["clause"] in replaced:
                        p["status"] = "in_force"
            for p in list(passages):
                if p["doc_type"] == "MSA" and p["clause"] in replaced:
                    title, effective = replaced[p["clause"]]
                    p["status"] = "superseded"
                    p["superseded_by"] = f"{title} (effective {effective})"
                    chain = self.knowledge.resolve_chain(account, p["clause"])
                    for link in chain.get("chain", []):
                        if link["status"] == "in_force" and link["doc_type"] == "AMENDMENT" and (link["file"], link["clause"]) not in seen:
                            seen.add((link["file"], link["clause"]))
                            link["heading"] = f"{link['doc_title']} replacing clause {link['clause']}"
                            passages.append(link)
        return passages
