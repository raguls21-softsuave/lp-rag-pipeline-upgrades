"""
Week 9 Task Set F, requirement 5: BEFORE and AFTER versions of
get_playbook_clause's error path, for a controlled comparison.

BEFORE is exactly what tools/contract_tools.py's GetPlaybookClauseTool
already returns on an unrecognized clause_type -- a real message, already
somewhat helpful, but generic: it names no valid alternative.

AFTER rewrites both the tool's DOCSTRING (which is also its MCP
`description` -- literally the prompt the model reads to decide whether
and how to call this tool) and its error path: it lists the real valid
clause types and offers a fuzzy "did you mean" suggestion, following the
brief's own example pattern (name what's actually true, point at the
fix) instead of a bare failure.
"""

from __future__ import annotations
import difflib

PLAYBOOK_KEYS = ["liability_cap", "indemnification", "termination", "governing_law", "confidentiality"]


class BeforeGetPlaybookClause:
    """Look up this company's standard/approved language for a given
    clause type. ALWAYS call this before flagging any clause as
    non-standard -- never rely on general knowledge of what a 'normal'
    clause looks like. Valid clause_type values: liability_cap,
    indemnification, termination, governing_law, confidentiality."""

    name = "get_playbook_clause"

    def execute(self, clause_type: str) -> dict:
        ct = clause_type.strip().lower().replace(" ", "_")
        if ct not in PLAYBOOK_KEYS:
            return {
                "found": False,
                "message": f"No playbook entry for '{clause_type}'. "
                           f"Try search_similar_contracts instead.",
            }
        return {"found": True, "standard_text": f"(standard text for {ct})"}


class AfterGetPlaybookClause:
    """Look up this company's standard/approved clause-type language.
    Valid clause_type values, EXACTLY as written (case/spacing normalized
    automatically): liability_cap, indemnification, termination,
    governing_law, confidentiality -- there are no others. If a
    clause_type you try is rejected, the error names the closest real
    match; use it, don't guess again. If the clause genuinely isn't one
    of these five (e.g. insurance, assignment, force majeure), do not
    retry this tool -- call search_similar_contracts instead."""

    name = "get_playbook_clause"

    def execute(self, clause_type: str) -> dict:
        ct = clause_type.strip().lower().replace(" ", "_")
        if ct not in PLAYBOOK_KEYS:
            suggestions = difflib.get_close_matches(ct, PLAYBOOK_KEYS, n=1, cutoff=0.4)
            if suggestions:
                hint = f"Closest real match: '{suggestions[0]}' -- use that instead, do not retry '{clause_type}'."
            else:
                hint = (f"'{clause_type}' is not close to any real clause type -- this is likely "
                        f"outside our standard playbook entirely; call search_similar_contracts instead.")
            return {
                "found": False,
                "error": f"'{clause_type}' is not a recognized clause_type. "
                         f"Valid values: {', '.join(PLAYBOOK_KEYS)}. {hint}",
            }
        return {"found": True, "standard_text": f"(standard text for {ct})"}
