import re
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from src.core.config import DATA_DIR
from src.schemas.ingestSchemas import IngestRequest, IngestResponse
from src.services.shared import rag_service

router = APIRouter(
    prefix="/api/v1",
    tags=["Ingest"]
)

MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def _safe_filename(filename: str | None) -> str:
    """Keep uploaded files inside data/ while retaining readable names."""
    name = Path(filename or "").name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    if not name or Path(name).suffix.lower() not in {".md", ".markdown", ".txt", ".pdf"}:
        raise HTTPException(
            status_code=400,
            detail="Only .md, .markdown, .txt and .pdf files are supported.",
        )
    return name


@router.post("/ingest", response_model=IngestResponse)
async def ingest(request: IngestRequest | None = None):
    """
    Rebuild the index from the documents in the data folder, using
    the requested chunking strategy (defaults to heading-based).
    """

    strategy = request.strategy if request else "heading"

    try:
        return rag_service.ingest(strategy=strategy)
    except FileNotFoundError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.post("/upload", response_model=IngestResponse)
async def upload_and_ingest(
    files: list[UploadFile] = File(...),
    strategy: str = Form("heading"),
):
    """Save multiple legal documents, then rebuild the complete RAG index."""
    if strategy not in {"heading", "fixed_size"}:
        raise HTTPException(status_code=422, detail="strategy must be heading or fixed_size")
    if not files:
        raise HTTPException(status_code=400, detail="Select at least one document.")

    prepared: list[tuple[str, bytes]] = []
    names: set[str] = set()
    for upload in files:
        name = _safe_filename(upload.filename)
        if name in names:
            raise HTTPException(status_code=400, detail=f"Duplicate filename: {name}")
        content = await upload.read()
        if not content:
            raise HTTPException(status_code=400, detail=f"{name} is empty.")
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail=f"{name} exceeds the 25 MB limit.")
        names.add(name)
        prepared.append((name, content))

    for name, content in prepared:
        (DATA_DIR / name).write_bytes(content)

    try:
        return rag_service.ingest(strategy=strategy)
    except FileNotFoundError as error:
        raise HTTPException(status_code=400, detail=str(error))
