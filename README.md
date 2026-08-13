# LP RAG Pipeline Upgrades

This repository contains an upgraded Retrieval-Augmented Generation (RAG) pipeline prototype with the following features:

- Hybrid retrieval (semantic + BM25) with per-request toggle
- Metadata storage at ingest (file description, filename, page, OCR flag, language, timestamps, entities)
- Hugging Face-based reranker (toggleable)
- OCR integration (PyMuPDF + Tesseract) with per-page decision logic and force-ocr option
- Multiple embedding model support (select per-request); Qdrant collections named per-model for migration
- LLM summarization wrapper with retry/backoff (OpenAI supported; fallback to local summarizer)
- API endpoints for upload and query with toggles
- Unit tests for toggles and core flows

See plan.md and docs/EXAMPLES.md for usage and examples.
