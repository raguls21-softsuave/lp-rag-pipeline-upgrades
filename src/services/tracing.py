"""
Optional Langfuse tracing.

Every call to RAGService.ask() gets logged as one Langfuse trace: the
question, what was retrieved, and what was answered - the same "trace"
the Week 5 error analysis reads by hand, just also viewable in
Langfuse's UI. Disabled by default; set LANGFUSE_PUBLIC_KEY and
LANGFUSE_SECRET_KEY in .env to turn it on.

A tracing failure (bad key, network hiccup, Langfuse being down) must
never break a real chat request, so every call here is best-effort.
"""

from src.core.config import settings

_client = None
_checked = False


def _get_client():
    """Build the Langfuse client once, or return None if not configured."""

    global _client, _checked

    if _checked:
        return _client

    _checked = True

    if settings.LANGFUSE_PUBLIC_KEY and settings.LANGFUSE_SECRET_KEY:
        from langfuse import Langfuse

        _client = Langfuse(
            public_key=settings.LANGFUSE_PUBLIC_KEY,
            secret_key=settings.LANGFUSE_SECRET_KEY,
            host=settings.LANGFUSE_HOST,
        )

    return _client


def log_trace(question: str, result: dict) -> None:
    """Send one ask() result to Langfuse. No-op if tracing isn't configured."""

    client = _get_client()

    if client is None:
        return

    try:
        client.trace(
            name="rag-ask",
            input=question,
            output=result["answer"],
            tags=["refused"] if result["refused"] else ["answered"],
            metadata={
                "refused_by": result["refused_by"],
                "retrieved": [
                    {"source": hit["source"], "heading": hit["heading"], "page": hit["page"], "score": hit["score"]}
                    for hit in result["retrieved"]
                ],
                "cited_sources": [
                    {"source": hit["source"], "heading": hit["heading"], "page": hit["page"]}
                    for hit in result["sources"]
                ],
                "invalid_citations": result["invalid_citations"],
                "gate_score": result["retrieval"]["gate_score"],
                "passes_gate": result["retrieval"]["passes_gate"],
                "model": result["model"],
            },
        )
    except Exception:
        # Tracing is a side channel. A user's question must still get
        # answered even if Langfuse is unreachable or misconfigured.
        pass
