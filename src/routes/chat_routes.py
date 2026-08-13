from fastapi import APIRouter, UploadFile, File, HTTPException, Form, Query
from src.models.chat_schemas import ChatRequest, ChatResponse
import os, shutil
from typing import Optional, List
from src.rag.file_processing import FileProcessor
from src.rag.text_embeddings import TextEmbeddings
from src.rag.qdrant import QdrantService
from src.rag.retrieval import RetrievalService
from src.rag.ocr_processor import OCRProcessor
from src.rag.metadata_store import MetadataStore
import uuid

route = APIRouter(prefix="/rag/chat", tags=["chat"])


@route.post("/query", response_model=ChatResponse)
async def rag_query(query: ChatRequest) -> ChatResponse:
    retrieval = RetrievalService(embedding_model=query.embedding_model)
    results = retrieval.retrieve(query.question, top_k=query.top_k or 5, hybrid=bool(query.hybrid), rerank=bool(query.rerank), rerank_model=query.rerank_model)

    if not results:
        return ChatResponse(question=query.question, answer="No relevant documents found.")

    summary = retrieval.summarize(results, query.question)

    sources = []
    for r in results[: min(len(results), 5)]:
        sources.append({
            "id": r.get("id"),
            "filename": r.get("filename"),
            "page": r.get("page_number"),
            "snippet": r.get("snippet"),
            "score": r.get("score"),
            "method": r.get("retrieval_method"),
            "reranked": r.get("reranked", False),
        })

    return ChatResponse(question=query.question, answer=summary, sources=sources)


@route.post("/upload-single", tags=["file-upload"]) 
async def upload_single(file: UploadFile = File(...), description: Optional[str] = Form(None), force_ocr: Optional[bool] = Query(False), embedding_model: Optional[str] = Query(None)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    UPLOAD_DIR = os.path.join(os.getcwd(), "data")
    os.makedirs(UPLOAD_DIR, exist_ok=True)

    file_path = os.path.join(UPLOAD_DIR, file.filename)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # OCR-aware extraction
    ocr = OCRProcessor()
    full_text, page_meta = ocr.extract_text_with_ocr_if_needed(file_path, force_ocr=bool(force_ocr))

    # chunk per-page so we can preserve page numbers
    te = TextEmbeddings(model_name=embedding_model)
    chunks = []
    page_numbers: List[int] = []
    ocr_flags: List[bool] = []
    entities_list: List[List[dict]] = []

    def detect_entities_simple(text: str):
        # simple heuristic entity extraction: capitalized words sequences
        import re
        ents = re.findall(r"\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})*)\b", text)
        return [{"text": e} for e in ents]

    for pno, info in page_meta.items():
        page_text = info.get("text", "")
        page_ocr_done = info.get("ocr_done", False)
        page_chunks = te.chunk_text(page_text)
        for c in page_chunks:
            chunks.append(c)
            page_numbers.append(int(pno))
            ocr_flags.append(bool(page_ocr_done))
            entities_list.append(detect_entities_simple(c))

    # store document metadata
    doc_id = str(uuid.uuid4())
    meta = MetadataStore()
    meta.save_document(doc_id, file.filename, description=description, language=None, ocr_done=any(ocr_flags))

    # add to Qdrant and metadata via RetrievalService helper
    retrieval = RetrievalService(embedding_model=embedding_model)
    inserted = retrieval.add_chunks_to_store(doc_id=doc_id, filename=file.filename, chunks=chunks, page_numbers=page_numbers, ocr_flags=ocr_flags, entities_list=entities_list, embedding_model=embedding_model)

    return {
        "filename": file.filename,
        "total_chunks": len(chunks),
        "inserted_points": inserted,
        "doc_id": doc_id,
    }
