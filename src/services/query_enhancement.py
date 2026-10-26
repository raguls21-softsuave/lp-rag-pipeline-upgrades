"""Offline query enhancement helpers.

These deliberately avoid another model or network dependency. They provide a
safe baseline for query rewriting and HyDE and can be replaced by a hosted
rewriter later without changing the retrieval API.
"""

import re

LEGAL_SYNONYMS = {
    "end": "termination expiry",
    "ends": "termination expiry",
    "finish": "termination expiry",
    "pay": "payment fee premium",
    "paid": "payment fee premium",
    "cancel": "termination cancellation",
    "cancelled": "termination cancellation",
    "deadline": "notice period deadline",
    "responsible": "obligation duty responsible party",
    "must": "obligation requirement shall",
    "laws": "governing law jurisdiction",
}


def rewrite_query(question: str) -> str:
    """Expand common plain-language terms while retaining the user's words."""
    words = re.findall(r"\S+", question.strip())
    expansions = [LEGAL_SYNONYMS[word.casefold().strip("?!.,:;")] for word in words
                  if word.casefold().strip("?!.,:;") in LEGAL_SYNONYMS]
    suffix = " ".join(expansions)
    return f"{question.strip()} {suffix}".strip() if suffix else question.strip()


def generate_hyde(question: str) -> str:
    """Create a hypothetical contract-style passage for semantic search.

    This is a deterministic HyDE fallback: it never invents an answer for the
    user, it only adds retrieval-oriented legal vocabulary to the embedding.
    """
    rewritten = rewrite_query(question)
    return (
        f"A legal contract provision addressing {rewritten} may specify the "
        "parties, obligations, conditions, notice period, effective date, "
        "payment, exceptions, and remedies."
    )
