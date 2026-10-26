from fastapi import APIRouter, HTTPException

from src.schemas.diagnosticsSchemas import EvaluationRequest, InspectionRequest
from src.services.evaluation_service import compare_before_after
from src.services.shared import rag_service

router = APIRouter(prefix="/api/v1", tags=["Retrieval diagnostics"])


def _require_index():
    if rag_service.chunk_count() == 0:
        raise HTTPException(status_code=503, detail="The index is empty. POST /api/v1/ingest first.")


@router.post("/inspect")
async def inspect(request: InspectionRequest):
    """Expose what retrieval returned separately from what generation cited."""
    _require_index()
    try:
        retrieval = rag_service.search(
            request.question,
            top_k=request.top_k,
            min_score=request.min_score,
            source=request.source,
            mode=request.mode,
            query_rewrite=request.query_rewrite,
            hyde=request.hyde,
            rerank=request.rerank,
            mmr=request.mmr,
        )
        generation = None
        generation_error = None
        if request.include_answer:
            try:
                result = rag_service.ask(
                    request.question,
                    top_k=request.top_k,
                    min_score=request.min_score,
                    source=request.source,
                    mode=request.mode,
                    query_rewrite=request.query_rewrite,
                    hyde=request.hyde,
                    rerank=request.rerank,
                    mmr=request.mmr,
                )
                generation = {
                    "answer": result["answer"],
                    "cited": result["sources"],
                    "refused": result["refused"],
                    "refused_by": result["refused_by"],
                    "invalid_citations": result["invalid_citations"],
                    "model": result["model"],
                }
            except RuntimeError as error:
                generation_error = str(error)
        return {
            "question": request.question,
            "retrieval": retrieval,
            "generation": generation,
            "generation_error": generation_error,
        }
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.post("/evaluate")
async def evaluate(request: EvaluationRequest):
    """Compare baseline vector retrieval with a selected Week-4 strategy."""
    _require_index()
    try:
        return compare_before_after(
            rag_service,
            request.cases,
            request.top_k,
            request.before_mode,
            request.after_mode,
            request.options.model_dump(exclude_none=True),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
