import os
import tempfile
import pytest
from src.rag.retrieval import RetrievalService
from src.rag.metadata_store import MetadataStore
from src.rag.ocr_processor import OCRProcessor
from src.rag.text_embeddings import TextEmbeddings


def test_metadata_store_and_chunks():
    db_path = os.path.join(os.getcwd(), "data", "test_metadata.db")
    if os.path.exists(db_path):
        os.remove(db_path)
    meta = MetadataStore(db_path=db_path)
    doc_id = "doc-test"
    meta.save_document(doc_id, "file.pdf", description="test doc", language="en", ocr_done=False)
    chunk_id = "chunk-1"
    meta.save_chunk(chunk_id, doc_id, 1, "This is a test chunk.", ocr_flag=False, entities=[{"text":"Test"}], embedding_model="m1")
    chunks = meta.get_all_chunks()
    assert len(chunks) == 1
    got = meta.get_chunk_by_id(chunk_id)
    assert got is not None
    assert got["doc_id"] == doc_id


def test_text_embeddings_hash_fallback():
    te = TextEmbeddings(model_name="non-existent-model-for-test")
    chunks = ["hello world", "another chunk"]
    arr = te.embed_chunks(chunks)
    assert arr.shape[0] == 2
    assert arr.shape[1] == 768


def test_ocr_processor_fallback():
    o = OCRProcessor()
    # when pytesseract isn't available, ocr_page returns empty string even if page is None
    res = o.ocr_page(None)
    assert res == ""


class FakeQdrant:
    def __init__(self):
        self.points = []

    def create_collection(self, *args, **kwargs):
        return "documents"

    def upsert(self, *args, **kwargs):
        return None

    def insert_data(self, *args, **kwargs):
        return None

    def _collection_for_model(self, base, embedding_model):
        return base

    def search(self, *args, **kwargs):
        # return two fake hits
        return [
            {"id": "c1", "score": 0.9, "payload": {"text": "chunk one", "doc_id": "d1", "filename": "f1.pdf", "page_number": 1}},
            {"id": "c2", "score": 0.8, "payload": {"text": "chunk two", "doc_id": "d1", "filename": "f1.pdf", "page_number": 2}},
        ]


def test_retrieval_hybrid_and_rerank(monkeypatch):
    # prepare retrieval service but patch qdrant and reranker
    r = RetrievalService(embedding_model=None)
    fake = FakeQdrant()
    monkeypatch.setattr(r, 'qdrant', fake)

    # prepare metadata with two chunks
    doc_id = "doc1"
    r.meta.save_document(doc_id, "f1.pdf")
    r.meta.save_chunk("c1", doc_id, 1, "chunk one text")
    r.meta.save_chunk("c2", doc_id, 2, "chunk two text")
    r._build_bm25_index()

    # monkeypatch reranker to invert order
    def fake_rerank(query, docs, top_k=5):
        res = []
        for d in reversed(docs):
            res.append({"id": d["id"], "new_score": d.get("score", 0.0) + 0.1, "reranked": True})
        return res

    monkeypatch.setattr(r, 'reranker', type('X', (), {'rerank': staticmethod(fake_rerank)})())

    sem_only = r.retrieve("test query", top_k=2, hybrid=False, rerank=False)
    assert len(sem_only) >= 1
    assert all(s.get('retrieval_method') == 'semantic' for s in sem_only)

    hybrid = r.retrieve("test query", top_k=2, hybrid=True, rerank=False)
    assert any('bm25' in (s.get('retrieval_method') or '') for s in hybrid)

    reranked = r.retrieve("test query", top_k=2, hybrid=True, rerank=True)
    assert reranked[0].get('reranked') is True


def test_summarize_fallback():
    r = RetrievalService()
    items = [
        {"id": "c1", "filename": "f.pdf", "page_number": 1, "snippet": "Important info A"},
        {"id": "c2", "filename": "f.pdf", "page_number": 2, "snippet": "Important info B"},
    ]
    summary = r.summarize(items, "What is important?")
    assert "Important info A" in summary or "Important info B" in summary
