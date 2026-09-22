"""
A minimal TF-IDF + cosine-similarity vector search, in pure Python (no
numpy/sklearn/embedding-API dependency) -- this is what turns
`search_similar_contracts` from naive keyword overlap into an actual
instance of the "vector memory" technique named in the Week 7 topic list.

For a production system you'd swap this for real embeddings (OpenAI/
Anthropic/local sentence-transformers) behind the same `VectorIndex`
interface -- callers (SearchSimilarContractsTool) never see the
difference, since they only depend on `search(query, top_k)`.
"""

from __future__ import annotations
import math
import re
from collections import Counter
from dataclasses import dataclass

_TOKEN_RE = re.compile(r"[a-zA-Z']+")


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


@dataclass
class ScoredDocument:
    document: dict
    score: float


class VectorIndex:
    """Builds a TF-IDF vector per document at construction time and scores
    queries against them with cosine similarity. Small/simple by design --
    this is meant to be a legible teaching implementation of "vector
    memory", not a production vector store."""

    def __init__(self, documents: list[dict], text_field: str):
        self._documents = documents
        self._text_field = text_field
        self._doc_tokens = [_tokenize(d[text_field]) for d in documents]
        self._df = self._document_frequencies(self._doc_tokens)
        self._doc_vectors = [
            self._tfidf_vector(tokens) for tokens in self._doc_tokens
        ]

    @staticmethod
    def _document_frequencies(doc_tokens: list[list[str]]) -> Counter:
        df: Counter = Counter()
        for tokens in doc_tokens:
            df.update(set(tokens))
        return df

    def _idf(self, term: str) -> float:
        n_docs = len(self._documents)
        # +1 smoothing so a term appearing in every doc still gets a
        # small positive weight instead of exactly zero.
        return math.log((1 + n_docs) / (1 + self._df.get(term, 0))) + 1

    def _tfidf_vector(self, tokens: list[str]) -> dict[str, float]:
        counts = Counter(tokens)
        total = sum(counts.values()) or 1
        return {term: (count / total) * self._idf(term) for term, count in counts.items()}

    @staticmethod
    def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
        shared = set(a) & set(b)
        dot = sum(a[t] * b[t] for t in shared)
        norm_a = math.sqrt(sum(v * v for v in a.values()))
        norm_b = math.sqrt(sum(v * v for v in b.values()))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)

    def search(self, query: str, top_k: int = 1) -> list[ScoredDocument]:
        query_vector = self._tfidf_vector(_tokenize(query))
        scored = [
            ScoredDocument(document=doc, score=self._cosine(query_vector, vec))
            for doc, vec in zip(self._documents, self._doc_vectors)
        ]
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:top_k]
