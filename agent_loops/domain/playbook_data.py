"""
Domain data: the company playbook and past-contract precedents.

This is pure data -- no I/O, no LLM, no framework. Tools (in tools/) take
this data through their constructor rather than importing it directly, so
the tool classes don't know or care whether the data came from a Python
dict, a database, or an API (Dependency Inversion again: tools depend on
"some source of playbook data", not on this module specifically).
"""

PLAYBOOK: dict[str, dict] = {
    "liability_cap": {
        "standard_text": "Each party's total liability shall not exceed the "
                          "total fees paid under this Agreement in the "
                          "preceding 12 months.",
        "acceptable_numeric_range": "capped at 12 months' fees (not uncapped)",
    },
    "indemnification": {
        "standard_text": "Each party shall indemnify the other only for "
                          "third-party claims arising from its own gross "
                          "negligence or willful misconduct.",
        "acceptable_numeric_range": None,
    },
    "termination": {
        "standard_text": "Either party may terminate for convenience with "
                          "30 days' written notice; for cause, immediately "
                          "upon material breach uncured after 15 days.",
        "acceptable_numeric_range": "30 days notice (convenience) / 15 day cure",
    },
    "governing_law": {
        "standard_text": "This Agreement is governed by the laws of the "
                          "State of Delaware, without regard to conflict of "
                          "law principles.",
        "acceptable_numeric_range": None,
    },
    "confidentiality": {
        "standard_text": "Confidential information must be protected for "
                          "5 years post-termination using at least "
                          "reasonable care.",
        "acceptable_numeric_range": "5 year survival",
    },
}

PAST_CONTRACTS: list[dict] = [
    {
        "clause_text": "Vendor shall maintain insurance coverage of at "
                        "least $2,000,000 per occurrence.",
        "past_resolution": "Accepted as-is in 8 of the last 10 deals; "
                            "legal considers $1M-$2M per-occurrence normal "
                            "for vendors of this size.",
    },
    {
        "clause_text": "Either party may assign this Agreement without "
                        "the other's consent.",
        "past_resolution": "Historically rejected -- legal always pushes "
                            "back to require written consent for "
                            "assignment, except assignment to an acquirer.",
    },
    {
        "clause_text": "Disputes shall be resolved by binding arbitration "
                        "in a single arbitrator's discretion.",
        "past_resolution": "Accepted only if arbitration is seated in "
                            "Delaware and under AAA commercial rules; "
                            "otherwise redlined.",
    },
]

# The fixed, hardcoded checklist used by the non-agentic reviewer. Living
# here (not inside the reviewer) means both reviewers can reference the
# same clause-type vocabulary without importing each other.
FIXED_CLAUSE_CHECKLIST: list[str] = [
    "liability_cap",
    "termination",
    "governing_law",
    "indemnification",
    "confidentiality",
]
