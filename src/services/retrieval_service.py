"""Retrieval strategies and transparent diagnostics for the legal RAG system."""

import math
from collections import defaultdict

from src.core.config import settings
from src.services.chunk_service import page_label
from src.services.embedding_service import EmbeddingService
from src.services.lexical_service import normalized_bm25
from src.services.query_enhancement import generate_hyde, rewrite_query
from src.services.vector_store import VectorStore


def reciprocal_rank_fusion(
    ranked_lists: list[list[dict]], rrf_k: int = 60
) -> list[dict]:
    """Fuse ranked result lists while retaining branch scores for inspection."""
    fused: dict[str, dict] = {}
    contributions: defaultdict[str, list[dict]] = defaultdict(list)
    for ranked in ranked_lists:
        for rank, hit in enumerate(ranked, start=1):
            key = hit.get("chunk_id") or f"{hit.get('source')}::{hit.get('heading')}"
            item = fused.setdefault(key, {**hit, "score": 0.0})
            item["score"] += 1.0 / (rrf_k + rank)
            contributions[key].append(hit)
            if "vector_score" in hit:
                item["vector_score"] = max(item.get("vector_score", 0.0), hit["vector_score"])
            if "bm25_score" in hit:
                item["bm25_score"] = max(item.get("bm25_score", 0.0), hit["bm25_score"])
    for key, item in fused.items():
        item["rrf_score"] = item["score"]
        item["branches"] = [
            {"rank": rank, "score": branch.get("score", 0.0)}
            for rank, branch in enumerate(contributions[key], start=1)
        ]
    return sorted(fused.values(), key=lambda hit: hit["score"], reverse=True)


def _cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


class RetrievalService:
    """Retrieve by vector, BM25, or hybrid RRF with optional local upgrades."""

    def __init__(
        self,
        embedding_service: EmbeddingService | None = None,
        vector_store: VectorStore | None = None,
    ):
        self.embedding_service = embedding_service or EmbeddingService()
        self.vector_store = vector_store or VectorStore(
            embedding_service=self.embedding_service
        )

    def _format_hit(self, result: dict) -> dict:
        page_start = result.get("page_start", 1)
        page_end = result.get("page_end", page_start)
        return {
            **result,
            "text": result.get("text", ""),
            "source": result.get("source", "unknown"),
            "heading": result.get("heading", ""),
            "page_start": page_start,
            "page_end": page_end,
            "page": page_label(page_start, page_end),
            "score": float(result.get("score", 0.0)),
        }

    def retrieve(
        self,
        question: str,
        top_k: int | None = None,
        min_score: float | None = None,
        source: str | None = None,
        mode: str | None = None,
        query_rewrite: bool | None = None,
        hyde: bool | None = None,
        rerank: bool | None = None,
        mmr: bool | None = None,
    ) -> dict:
        top_k = settings.TOP_K if top_k is None else max(1, min(top_k, 100))
        min_score = settings.MIN_SCORE if min_score is None else min_score
        mode = (mode or settings.RETRIEVAL_MODE).lower()
        if mode not in {"vector", "bm25", "hybrid"}:
            raise ValueError("mode must be vector, bm25, or hybrid")
        query_rewrite = settings.ENABLE_QUERY_REWRITE if query_rewrite is None else query_rewrite
        hyde = settings.ENABLE_HYDE if hyde is None else hyde
        rerank = settings.ENABLE_RERANK if rerank is None else rerank
        mmr = settings.ENABLE_MMR if mmr is None else mmr

        rewritten = rewrite_query(question) if query_rewrite else question
        embedding_query = generate_hyde(rewritten) if hyde else rewritten
        candidate_k = max(top_k, settings.RETRIEVAL_CANDIDATES)
        vector_hits: list[dict] = []
        bm25_hits: list[dict] = []
        if mode in {"vector", "hybrid"}:
            query_embedding = self.embedding_service.generate_query_embedding(embedding_query)
            vector_hits = self.vector_store.search(
                query_embedding=query_embedding,
                top_k=candidate_k,
                source=source,
            )
            vector_hits = [{**hit, "vector_score": hit["score"]} for hit in vector_hits]
        if mode in {"bm25", "hybrid"}:
            bm25_hits = self.vector_store.keyword_search(rewritten, candidate_k, source=source)

        if mode == "vector":
            candidates = vector_hits
        elif mode == "bm25":
            candidates = bm25_hits
        else:
            candidates = reciprocal_rank_fusion([vector_hits, bm25_hits], settings.RRF_K)

        if rerank and candidates:
            query_terms = set(rewrite_query(question).casefold().split())
            for hit in candidates:
                text_terms = set(f"{hit.get('heading', '')} {hit.get('text', '')}".casefold().split())
                overlap = len(query_terms & text_terms) / max(len(query_terms), 1)
                base = hit.get("vector_score", normalized_bm25(hit.get("bm25_score", hit["score"])))
                hit["rerank_score"] = 0.75 * base + 0.25 * overlap
            candidates.sort(key=lambda hit: hit["rerank_score"], reverse=True)

        if mmr and len(candidates) > top_k:
            candidates = self._mmr_select(candidates, question, top_k)
        else:
            candidates = candidates[:top_k]

        hits = [self._format_hit(hit) for hit in candidates]
        best = hits[0] if hits else None
        # Hybrid scores are rank scores, not cosine scores. Use the vector
        # evidence (or bounded BM25 evidence) for the existing safety gate.
        gate_score = (
            float(best.get("vector_score", 0.0)) if best and "vector_score" in best
            else normalized_bm25(float(best.get("bm25_score", 0.0))) if best else 0.0
        )
        return {
            "question": question,
            "rewritten_query": rewritten if rewritten != question else None,
            "embedding_query": embedding_query if embedding_query != rewritten else None,
            "mode": mode,
            "options": {
                "query_rewrite": query_rewrite,
                "hyde": hyde,
                "rerank": rerank,
                "mmr": mmr,
            },
            "vector_hits": [self._format_hit(hit) for hit in vector_hits[:top_k]],
            "bm25_hits": [self._format_hit(hit) for hit in bm25_hits[:top_k]],
            "hits": hits,
            "best_score": float(best.get("score", 0.0)) if best else 0.0,
            "gate_score": gate_score,
            "passes_gate": bool(hits) and gate_score >= min_score,
            "min_score": min_score,
        }

    def _mmr_select(self, candidates: list[dict], question: str, top_k: int) -> list[dict]:
        """Select relevant but non-duplicate chunks using cosine similarity."""
        texts = [f"{hit.get('heading', '')}\n{hit.get('text', '')}" for hit in candidates]
        vectors = self.embedding_service.generate_embeddings(texts)
        query_vector = self.embedding_service.generate_query_embedding(question)
        selected: list[int] = []
        remaining = set(range(len(candidates)))
        while remaining and len(selected) < top_k:
            best_index = max(
                remaining,
                key=lambda index: (
                    settings.MMR_LAMBDA * _cosine(query_vector, vectors[index])
                    - (1 - settings.MMR_LAMBDA) * max(
                        (_cosine(vectors[index], vectors[other]) for other in selected),
                        default=0.0,
                    )
                ),
            )
            selected.append(best_index)
            remaining.remove(best_index)
        return [candidates[index] for index in selected]
