"""Small, reproducible retrieval evaluation harness (no external test data)."""

from src.services.rag_service import RAGService


def _as_set(value) -> set[str]:
    if value is None:
        return set()
    return {str(item).casefold() for item in (value if isinstance(value, list) else [value])}


def _is_relevant(hit: dict, case: dict) -> bool:
    expected_ids = _as_set(case.get("expected_chunk_ids"))
    expected_sources = _as_set(case.get("expected_sources"))
    raw_terms = case.get("expected_terms", [])
    if isinstance(raw_terms, str):
        raw_terms = [raw_terms]
    expected_terms = [str(term).casefold() for term in raw_terms]
    if expected_ids and str(hit.get("chunk_id", "")).casefold() in expected_ids:
        return True
    if expected_sources and str(hit.get("source", "")).casefold() in expected_sources:
        return True
    text = f"{hit.get('heading', '')} {hit.get('text', '')}".casefold()
    return bool(expected_terms) and all(term in text for term in expected_terms)


def evaluate_cases(
    rag_service: RAGService,
    cases: list[dict],
    top_k: int,
    mode: str,
    options: dict | None = None,
) -> dict:
    """Calculate hit-rate@k, recall@k, and MRR for supplied golden cases."""
    options = options or {}
    rows = []
    hit_count = 0
    recall_total = 0.0
    reciprocal_total = 0.0
    for case in cases:
        retrieval = rag_service.search(
            case["question"],
            top_k=top_k,
            source=case.get("source"),
            mode=mode,
            **{key: value for key, value in options.items()
               if key in {"query_rewrite", "hyde", "rerank", "mmr"}},
        )
        hits = retrieval["hits"]
        relevant = [index + 1 for index, hit in enumerate(hits) if _is_relevant(hit, case)]
        expected_count = len(_as_set(case.get("expected_chunk_ids") or case.get("expected_sources")))
        if not expected_count and case.get("expected_terms"):
            expected_count = 1
        matched = len(set(relevant))
        hit = bool(relevant)
        recall = min(matched / expected_count, 1.0) if expected_count else float(hit)
        mrr = 1 / relevant[0] if relevant else 0.0
        hit_count += int(hit)
        recall_total += recall
        reciprocal_total += mrr
        rows.append({
            "id": case.get("id"),
            "question": case["question"],
            "relevant_ranks": relevant,
            "hit_rate": hit,
            "recall": recall,
            "mrr": mrr,
            "retrieved": hits,
        })
    total = len(rows)
    metrics = {
        "mode": mode,
        "top_k": top_k,
        "cases": total,
        "hit_rate_at_k": hit_count / total if total else 0.0,
        "recall_at_k": recall_total / total if total else 0.0,
        "mrr": reciprocal_total / total if total else 0.0,
        "rows": rows,
    }
    metrics["hit-rate@k"] = metrics["hit_rate_at_k"]
    metrics["recall@k"] = metrics["recall_at_k"]
    metrics["MRR"] = metrics["mrr"]
    return metrics


def compare_before_after(
    rag_service: RAGService,
    cases: list[dict],
    top_k: int,
    before_mode: str = "vector",
    after_mode: str = "hybrid",
    options: dict | None = None,
) -> dict:
    before = evaluate_cases(rag_service, cases, top_k, before_mode)
    after = evaluate_cases(rag_service, cases, top_k, after_mode, options)
    return {
        "before": before,
        "after": after,
        "delta": {
            key: after[key] - before[key]
            for key in ("hit_rate_at_k", "recall_at_k", "mrr")
        },
    }
