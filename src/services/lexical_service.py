"""Small dependency-free BM25 implementation for contract keyword search."""

import math
import re
from collections import Counter

TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)?")
STOP_WORDS = {
    "a", "an", "and", "are", "be", "by", "for", "from", "how", "in",
    "is", "it", "of", "on", "or", "the", "to", "was", "what", "when",
    "which", "who", "with",
}


def tokenize(text: str) -> list[str]:
    """Tokenize legal text without stemming away section numbers or amounts."""
    return [
        token.casefold()
        for token in TOKEN_RE.findall(text or "")
        if token.casefold() not in STOP_WORDS
    ]


class BM25:
    """Okapi BM25 over a small in-process collection of chunk payloads."""

    def __init__(self, documents: list[dict], k1: float = 1.5, b: float = 0.75):
        self.documents = documents
        self.k1 = k1
        self.b = b
        self.tokens = [
            tokenize(f"{doc.get('source', '')} {doc.get('heading', '')} {doc.get('text', '')}")
            for doc in documents
        ]
        self.lengths = [len(tokens) for tokens in self.tokens]
        self.average_length = sum(self.lengths) / len(self.lengths) if self.lengths else 0.0
        frequencies = Counter(token for tokens in self.tokens for token in set(tokens))
        self.idf = {
            token: math.log(1 + (len(self.tokens) - count + 0.5) / (count + 0.5))
            for token, count in frequencies.items()
        }

    def search(self, query: str, top_k: int, source: str | None = None) -> list[dict]:
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        scored: list[tuple[float, dict]] = []
        for index, (doc, tokens) in enumerate(zip(self.documents, self.tokens)):
            if source and doc.get("source") != source:
                continue
            counts = Counter(tokens)
            score = 0.0
            for token in query_tokens:
                if token not in counts:
                    continue
                frequency = counts[token]
                denominator = frequency + self.k1 * (
                    1 - self.b + self.b * len(tokens) / max(self.average_length, 1)
                )
                score += self.idf.get(token, 0.0) * (
                    frequency * (self.k1 + 1) / denominator
                )
            if score > 0:
                scored.append((score, {**doc, "score": float(score), "bm25_score": float(score)}))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [doc for _, doc in scored[:max(top_k, 0)]]


def normalized_bm25(score: float) -> float:
    """Map an unbounded BM25 score to a stable [0, 1) gate-friendly score."""
    return score / (score + 1.0) if score > 0 else 0.0
