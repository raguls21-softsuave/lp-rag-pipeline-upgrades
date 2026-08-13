from typing import List, Dict, Any, Optional
from src.rag.text_embeddings import TextEmbeddings
from src.rag.qdrant import QdrantService
from src.rag.metadata_store import MetadataStore
from src.rag.bm25_retriever import BM25Retriever
from src.rag.reranker import Reranker
import logging
import uuid
import time

logger = logging.getLogger(__name__)


class RetrievalService:
    def __init__(self, embedding_model: Optional[str] = None, hf_api_key: Optional[str] = None):
        self.embedding_model = embedding_model
        self.embedder = TextEmbeddings(model_name=embedding_model)
        self.qdrant = QdrantService()
        self.meta = MetadataStore()
        self.bm25 = BM25Retriever()
        self.reranker = Reranker(hf_api_key=hf_api_key)
        # build BM25 index from current metadata
        self._build_bm25_index()

    def _build_bm25_index(self):
        chunks = self.meta.get_all_chunks()
        # documents for BM25 are dicts with id and text
        docs = [{"id": c["id"], "text": c["text"]} for c in chunks]
        self.bm25.build(docs)

    def add_chunks_to_store(self, doc_id: str, filename: str, chunks: List[str], page_numbers: List[int], ocr_flags: List[bool], entities_list: List[List[Dict[str, Any]]], embedding_model: Optional[str] = None):
        """Save chunks to metadata store and Qdrant. Returns count inserted."""
        md_list = []
        for i, text in enumerate(chunks):
            chunk_id = str(uuid.uuid4())
            page_no = page_numbers[i] if i < len(page_numbers) else 0
            ocr_flag = ocr_flags[i] if i < len(ocr_flags) else False
            entities = entities_list[i] if i < len(entities_list) else []
            self.meta.save_chunk(chunk_id, doc_id, page_no, text, ocr_flag=ocr_flag, entities=entities, embedding_model=embedding_model)
            md = {"doc_id": doc_id, "filename": filename, "page_number": page_no}
            md_list.append(md)
        # embeddings
        embeddings = self.embedder.embed_chunks(chunks)
        coll = self.qdrant.create_collection(dim=self.embedder.get_embedding_dim(), embedding_model=embedding_model)
        inserted = self.qdrant.insert_data(collection_name=coll, embeddings=embeddings, texts=chunks, metadatas=md_list)
        # rebuild bm25 index to include new chunks
        self._build_bm25_index()
        return inserted

    def retrieve(self, query: str, top_k: int = 5, hybrid: bool = False, rerank: bool = False, rerank_model: Optional[str] = None) -> List[Dict[str, Any]]:
        """Run retrieval pipeline and return list of hits with provenance and scores.
        Each hit: {id, doc_id, filename, page_number, snippet, text, score, retrieval_method, reranked(bool)}
        """
        # semantic retrieval
        q_emb = self.embedder.embed_chunks([query])[0].tolist()
        coll = self.qdrant._collection_for_model(QdrantService.COLLECTION_NAME, self.embedding_model)
        sem_hits = self.qdrant.search(query_embedding=q_emb, collection_name=coll, top_k=top_k * 2)
        # sem_hits: list of {id, score, payload}
        formatted_sem = []
        for h in sem_hits:
            payload = h.get("payload", {})
            formatted_sem.append({
                "id": h.get("id"),
                "doc_id": payload.get("doc_id"),
                "filename": payload.get("filename"),
                "page_number": payload.get("page_number"),
                "snippet": payload.get("text", "")[:300],
                "text": payload.get("text", ""),
                "score": h.get("score", 0.0),
                "retrieval_method": "semantic",
            })

        results = formatted_sem

        if hybrid:
            bm = self.bm25.retrieve(query, top_k=top_k * 2)
            formatted_bm = []
            for b in bm:
                chunk_meta = self.meta.get_chunk_by_id(b.get("id")) or {}
                formatted_bm.append({
                    "id": b.get("id"),
                    "doc_id": chunk_meta.get("doc_id"),
                    "filename": None,
                    "page_number": chunk_meta.get("page_number"),
                    "snippet": chunk_meta.get("snippet"),
                    "text": chunk_meta.get("text"),
                    "score": b.get("score", 0.0),
                    "retrieval_method": "bm25",
                })
            # merge sem and bm25 by id (keep highest score)
            combined = {r["id"]: r for r in results}
            for b in formatted_bm:
                if b["id"] in combined:
                    # take max score and mark methods concatenated
                    existing = combined[b["id"]]
                    existing["score"] = max(existing["score"], b["score"])
                    existing["retrieval_method"] = existing["retrieval_method"] + ",bm25"
                else:
                    combined[b["id"]] = b
            results = list(combined.values())

        # sort by score desc
        results.sort(key=lambda x: x.get("score", 0.0), reverse=True)

        # apply reranker if requested
        if rerank:
            # feed top_k to reranker
            top_docs = [ {"id": r.get("id"), "text": r.get("text"), "score": r.get("score", 0.0)} for r in results[:top_k] ]
            reranked = self.reranker.rerank(query, top_docs, top_k=top_k if top_k else len(top_docs))
            # replace top_k in results with reranked order
            new_top = []
            for r in reranked:
                # find original metadata
                orig = next((x for x in results if x.get("id") == r.get("id")), {})
                merged = dict(orig)
                merged["score"] = r.get("new_score", r.get("score", 0.0))
                merged["reranked"] = r.get("reranked", True)
                new_top.append(merged)
            results = new_top + results[top_k:]
        else:
            for r in results:
                r["reranked"] = False

        # attach provenance fields (ensure filename present): if missing, try metadata
        for r in results:
            if not r.get("filename"):
                if r.get("doc_id"):
                    doc = self.meta.get_chunk_by_id(r.get("id"))
                    if doc:
                        r["filename"] = doc.get("doc_id")
        return results

    def summarize(self, retrieved: List[Dict[str, Any]], query: str, llm_provider: Optional[str] = None, retry: int = 3) -> str:
        """Create a prompt including citations and call an LLM to summarize. This implementation uses a fallback simple summarizer when no external LLM is configured."""
        # build context with citations
        context_parts = []
        citations = []
        for i, r in enumerate(retrieved[:5]):
            context_parts.append(f"Source {i+1} (file={r.get('filename')}, page={r.get('page_number')}): {r.get('snippet')}")
            citations.append({"id": r.get("id"), "filename": r.get("filename"), "page": r.get("page_number"), "snippet": r.get("snippet")})
        prompt = f"User query: {query}\n\nContext:\n" + "\n\n".join(context_parts)

        # if OpenAI key provided in env, try to call OpenAI; otherwise return the joined snippets
        try:
            from openai import OpenAI
            from src.config.config import Settings
            settings = Settings()
            if getattr(settings, "OpenAI_api", None):
                client = OpenAI(api_key=settings.OpenAI_api)
                for attempt in range(retry):
                    try:
                        resp = client.chat.completions.create(
                            model=settings.OpenAI_Model,
                            messages=[{"role": "user", "content": prompt}],
                            max_tokens=512,
                        )
                        return resp.choices[0].message.content
                    except Exception as e:
                        time.sleep(2 ** attempt)
                        continue
        except Exception:
            pass

        # fallback summarizer: join bullets
        bullets = []
        for r in retrieved[:5]:
            bullets.append(f"- {r.get('snippet')[:300]} (source: {r.get('filename')} page {r.get('page_number')})")
        return "\n".join(bullets)

