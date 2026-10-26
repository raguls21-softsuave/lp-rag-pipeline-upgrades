"""
Input type, decided by rules (free, deterministic), logged on every request
so the support drill can slice by it. The order matters: an advice request
that also names a clause is still an advice request.
"""

import re

_RULES = [
    ("advice_request", re.compile(r"\b(standard|acceptable|market|normal|typical|safe to|ok to|okay to|should (we|i)|"
                                  r"can we (accept|sign|agree)|recommend|reasonable|favou?rable|good deal|push back)\b", re.I)),
    ("comparison", re.compile(r"\b(compare|comparison|differ|difference|versus|vs\.?|both|between .+ and)\b", re.I)),
    ("summary", re.compile(r"\b(summari[sz]e|summary|overview|walk me through)\b", re.I)),
    ("defined_term", re.compile(r"\b(Affiliate|Losses|Fees|Deliverables|Control|Business Day|Confidential Information|"
                                r"definition|defined term|what does .+ mean)\b")),
    ("chain_lookup", re.compile(r"\b(amend\w*|supersed\w*|in force|operative|current version|precedence|override)\b", re.I)),
    ("clause_lookup", re.compile(r"\b(clause|cap|liabilit\w*|indemn\w*|terminat\w*|notice|governing law|jurisdiction|venue|"
                                 r"payment|invoice|confidential\w*|insurance|warrant\w*|sow|statement of work|msa)\b", re.I)),
]


def input_type(question):
    for name, pattern in _RULES:
        if pattern.search(question or ""):
            return name
    return "other"
