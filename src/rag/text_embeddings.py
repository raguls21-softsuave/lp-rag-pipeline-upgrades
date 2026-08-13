# text_embeddings.py
"""
Embedding manager with support for multiple sentence-transformer models and normalization.
Provides a backward-compatible TextEmbeddings API used by the rest of the codebase.
"""
import os
from typing import List, Optional
import numpy as np

try:
    from sentence_transformers import SentenceTransformer
    SBERT_AVAILABLE = True
except Exception:
    SentenceTransformer = None
    SBERT_AVAILABLE = False

DEFAULT_MODEL = os.environ.get("DEFAULT_EMBEDDING_MODEL", "sentence-transformers/all-mpnet-base-v2")


class TextEmbeddings:
    def __init__(self, model_name: Optional[str] = None):
        """Initialize embedding model. If sentence-transformers is not available, falls back to a deterministic hash-based encoder for testing."""
        self.model_name = model_name or DEFAULT_MODEL
        self.model = None
        if SBERT_AVAILABLE:
            try:
                self.model = SentenceTransformer(self.model_name)
            except Exception:
                # model download/initialization failed; fall back to None
                self.model = None

    def chunk_text(self, text: str, chunk_size: int = 700, overlap: int = 200) -> List[str]:
        chunks = []
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            chunks.append(text[start:end])
            start += chunk_size - overlap
        return chunks

    def _hash_encode(self, chunks: List[str]):
        # deterministic, low-quality embeddings used when SBERT isn't available (useful for tests)
        vectors = []
        for c in chunks:
            h = abs(hash(c))
            vec = [(h >> (i % 32)) & 0xFF for i in range(768)]
            vectors.append(np.array(vec, dtype=float))
        return np.vstack(vectors)

    def embed_chunks(self, chunks: List[str]) -> "np.ndarray":
        """Return normalized numpy array for chunk embeddings.
        The returned shape is (n_chunks, dim).
        """
        if self.model is not None:
            arr = self.model.encode(chunks, convert_to_numpy=True)
        else:
            arr = self._hash_encode(chunks)

        arr = np.asarray(arr, dtype=float)
        # normalize vectors to unit length to make cosine search compatible across models
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        arr = arr / norms
        return arr

    def get_embedding_dim(self) -> int:
        # return expected vector dimension
        if self.model is not None:
            # many SBERT models expose get_sentence_embedding_dimension
            try:
                return self.model.get_sentence_embedding_dimension()
            except Exception:
                return 768
        return 768


# Migration strategy note (not enforced programmatically):
# - Collections created in Qdrant are named per-embedding-model (e.g. documents_all-mpnet-base-v2). When changing model,
#   create a new collection for that model and optionally re-ingest or re-embed existing chunks.
# - This module provides model_name to calling code so collection naming can be consistent.
