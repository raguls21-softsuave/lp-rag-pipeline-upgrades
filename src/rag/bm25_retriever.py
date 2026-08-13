from typing import List, Dict
import re

try:
    from rank_bm25 import BM25Okapi
    RANK_BM25_AVAILABLE = True
except Exception:
    BM25Okapi = None
    RANK_BM25_AVAILABLE = False


def simple_tokenize(text: str):
    # simple whitespace + punctuation tokenizer
    return re.findall(r"\w+", text.lower())


class BM25Retriever:
    def __init__(self):
        self.corpus = []
        self.ids = []
        self.bm25 = None

    def build(self, documents: List[Dict]):
        """documents: list of dicts with keys 'id' and 'text'"""
        self.corpus = [simple_tokenize(d.get("text", "")) for d in documents]
        self.ids = [d.get("id") for d in documents]
        if RANK_BM25_AVAILABLE and self.corpus:
            self.bm25 = BM25Okapi(self.corpus)
        else:
            self.bm25 = None

    def retrieve(self, query: str, top_k: int = 5) -> List[Dict]:
        if not self.ids:
            return []
        tokens = simple_tokenize(query)
        if self.bm25:
            scores = self.bm25.get_scores(tokens)
        else:
            # fallback simple scoring: count token overlaps
            scores = [sum(1 for t in tokens if t in doc_tokens) for doc_tokens in self.corpus]
        scored = list(zip(self.ids, scores))
        scored.sort(key=lambda x: x[1], reverse=True)
        results = []
        for idx, score in scored[:top_k]:
            # find document text
            # we don't have direct mapping here; assume documents provided in build order
            try:
                pos = self.ids.index(idx)
                text = " ".join(self.corpus[pos])
            except ValueError:
                text = ""
            results.append({"id": idx, "text": text, "score": float(score), "method": "bm25"})
        return results
