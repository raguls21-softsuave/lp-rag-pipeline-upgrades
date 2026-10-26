"""
The PII line. These are executed commercial contracts: signatory names,
email addresses, phone numbers and bank details appear in the notice and
payment clauses. None of that is needed to answer a contract question, so it
is masked in two places:

  - in every MCP tool result before it leaves the contract-review server
    (a client we do not control never receives it), and
  - in everything written to the request log (the log is read at 3am by
    whoever is on support, not only by counsel).

Masking is pattern-based. It is deliberately over-eager on names in
signature and notice lines; a missed name elsewhere in free text is the
known gap (no NER model), written down in the capstone's weaknesses.
"""

import re

_PATTERNS = [
    (re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+"), "[EMAIL]"),
    (re.compile(r"\+\d{1,3}(?:[ -]?\d{2,4}){2,4}"), "[PHONE]"),
    (re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,5}(?: ?[A-Z0-9]{1,4})?\b"), "[IBAN]"),
    # "SIGNED for X by Firstname Lastname" / "Customer notices: Firstname Lastname,"
    (re.compile(r"(\bby |notices: |contact: )([A-Z][a-z]+(?: [A-Z][a-z'A-Z]+){1,2})"), r"\1[NAME]"),
]


def redact(text):
    if not text:
        return text
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text
