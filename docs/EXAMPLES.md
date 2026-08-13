1. Sample dataset and example API calls
2. 
3. 1) Upload a PDF (force OCR off, default embedding model):
4. 
5. curl -X POST "http://localhost:8008/rag/chat/upload-single" \
6.   -F "file=@sample.pdf" \
7.   -F "description=Sample doc"
8. 
9. Response:
10. {
11.   "filename": "sample.pdf",
12.   "total_chunks": 12,
13.   "inserted_points": 12,
14.   "doc_id": "..."
15. }
16. 
17. 2) Query semantic-only:
18. 
19. curl -X POST "http://localhost:8008/rag/chat/query" -H "Content-Type: application/json" -d \
20. '{"question": "What is the main topic?", "hybrid": false, "top_k": 5}'
21. 
22. 3) Query hybrid (semantic + BM25) with reranker on:
23. 
24. curl -X POST "http://localhost:8008/rag/chat/query" -H "Content-Type: application/json" -d \
25. '{"question": "Summarize chapter 1", "hybrid": true, "rerank": true, "top_k": 5}'
26. 
27. Notes:
28. - To select embedding model per-request set the `embedding_model` field in the query JSON (must match a supported sentence-transformers model id).
29. - To force OCR during upload use query parameter `?force_ocr=true` on the upload endpoint.
30. - The reranker uses Hugging Face Inference API. Set HF_API_KEY in your environment (.env) to enable reranking.
31. 