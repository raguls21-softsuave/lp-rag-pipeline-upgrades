"""
Week 6 - the free checks.

Simple rule-based assertions. No model call, no judgment call - a
plain "did the trace do the right mechanical thing". Run these first
because they're free; only the questions a rule can't settle (tone,
"is this actually helpful") need the LLM judge in judge.py.
"""

import re



def check_refusal(trace: dict, case: dict) -> bool:
    """Did it refuse when it should, and answer when it should?"""

    should_refuse = case["expects"] == "refuse"
    return trace["refused"] == should_refuse


def check_expected_terms(trace: dict, case: dict) -> bool:
    """If specific facts are expected, do they appear in the answer?

    No terms to check just means this assertion doesn't apply.
    """

    terms = case.get("expected_terms") or []
    if not terms:
        return True
    answer = normalize_text(trace["answer"])
    return all(normalize_text(term) in answer for term in terms)


# gpt-oss writes typographic characters ("risk‑management", "4th of July") that a
# plain substring check misses; fold them so only WORDING is compared, never typography.
_FOLD = str.maketrans({
    **{c: "-" for c in "‐‑‒–—―−"},
    "‘": "'", "’": "'", "“": '"', "”": '"',
    " ": " ", " ": " ", " ": " ", "​": "",
})


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").translate(_FOLD)).strip().casefold()


def check_no_invalid_citations(trace: dict) -> bool:
    """The model must never cite a source tag it wasn't given."""

    return not trace["invalid_citations"]


def check_cited_when_answering(trace: dict, case: dict) -> bool:
    """An answer that isn't a refusal should point at a real source."""

    if case["expects"] != "answer" or trace["refused"]:
        return True
    return len(trace["cited_sources"]) > 0


CHECKS = {
    "refusal": check_refusal,
    "expected_terms": check_expected_terms,
    "no_invalid_citations": lambda trace, case: check_no_invalid_citations(trace),
    "cited_when_answering": check_cited_when_answering,
}


def run_checks(trace: dict, case: dict) -> dict:
    """Run every rule check on one trace, return name -> pass/fail."""

    return {name: check(trace, case) for name, check in CHECKS.items()}
