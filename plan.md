1. Plan: Implement hybrid retrieval RAG pipeline upgrades
2. 
3. Goals
4. 1) Hybrid retrieval (semantic + BM25/entity-like) with runtime per-request toggles
5. 2) Store rich metadata at ingest (file desc, filename, page, text, OCR flag, language, timestamps, entities)
6. 3) Add reranker step via Hugging Face Inference API with toggle
7. 4. OCR integration (Tesseract via pytesseract + PyMuPDF image extraction), per-page force OCR
8. 5) Multiple embedding models selectable per-run with migration strategy
9. 6) LLM summarizers with retry/backoff and failover order
10. 7) Logging/telemetry and unit/integration tests + sample data and curl examples
11. 
12. High-level approach
13. - Extend ingestion to store document + chunk metadata in SQLite (data/metadata.db). Store chunk text, page numbers, ocr flag, detected entities, timestamps, original filename. Use a metadata store module.
14. - Replace/extend current TextEmbeddings to support selecting different sentence-transformer models; normalize vectors.
15. - Keep Qdrant for ANN; create collections per-embedding-model (collection name suffix). Update QdrantService to return full provenance (id, payload, score, vector).
16. - Add BM25 retriever that builds a BM25 index from stored chunks on demand.
17. - Implement a RetrievalService that can run semantic retrieval and BM25 retrieval and merge results (hybrid toggle). Provide per-request flags for hybrid, rerank, embedding model, top_k, rerank_model.
18. - Add Reranker module that calls Hugging Face Inference API (model configurable via request) to reorder top-K results.
19. - Add OCR processor: detect if page has no or low text via PyMuPDF; if so or if force_ocr flag, extract page image and run pytesseract; store OCR result in metadata and chunks and set ocr flag.
20. - Summarizer: wrapper to call LLMs with retry/backoff and failover order; include citations (doc ids + snippets) in prompt.
21. - Logging: use Python logging and record toggle usage and counts.
22. - Tests: write pytest tests with mocks for external services (Qdrant, HF, OpenAI, pytesseract) to validate logic without external network calls.
23. 
24. Files to add/modify
25. - add: src/rag/metadata_store.py (new)
26. - edit: src/rag/text_embeddings.py (support multiple models + normalization)
27. - edit: src/rag/qdrant.py (return provenance, collection per model)
28. - add: src/rag/bm25_retriever.py
29. - add: src/rag/reranker.py
30. - add: src/rag/ocr_processor.py
31. - edit: src/rag/retrieval.py (hybrid pipeline, reranker integration, citations)
32. - edit: src/routes/chat_routes.py (new query flags, upload with metadata + force_ocr)
33. - edit: src/models/chat_schemas.py (add fields to ChatRequest for toggles)
34. - edit: src/config/config.py (add settings: DEFAULT_EMBEDDING_MODEL, HF_API_KEY, etc.)
35. - add: tests/test_retrieval.py (unit tests covering toggles)
36. - add: docs/EXAMPLES.md (curl examples + sample dataset info)
37. 
38. Testing plan
39. - Unit tests will mock QdrantService.search, TextEmbeddings.embed_chunks, Reranker.rerank, OCR calls to validate logic without external network calls.
40. - Targeted tests: retrieval toggles (hybrid on/off), reranker toggle, embedding selection, OCR decisioning, metadata storage, and citation output.
41. 
42. Assumptions / Open Questions
43. - Use SQLite for metadata storage located at data/metadata.db. Is SQLite acceptable? Assuming yes.
44. - Hugging Face and OpenAI API keys will be provided through .env; tests will mock calls.
45. - Tesseract must be installed on host for pytesseract to work; code will gracefully skip OCR if not present and record in metadata.
46. - Qdrant is used as ANN backend and is reachable at localhost:6333 during runtime; tests will mock.
47. 
48. Next steps
49. 1. Implement metadata store and OCR modules.
50. 2. Implement BM25 and reranker modules.
51. 3. Refactor embeddings and qdrant service to support model selection and metadata in payloads.
52. 4. Extend retrieval flow and routes.
53. 5. Add tests and docs.
54. 
55. 