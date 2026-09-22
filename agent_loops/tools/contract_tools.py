"""
Concrete tools for the Legal Contracts track. This is the only file
(along with domain/playbook_data.py) that is topic-specific -- swapping
tracks means writing a new module like this one, nothing else in the
project changes.

Each tool takes its data source through the constructor rather than
importing domain/playbook_data.py directly, so it depends on "a dict
shaped like a playbook", not on that specific module (Dependency
Inversion) -- makes each tool trivially unit-testable with fake data.
"""

from __future__ import annotations

from tools.base import Tool
from tools.vector_search import VectorIndex


class GetPlaybookClauseTool(Tool):
    """Ground the agent in real policy instead of letting it guess what
    'standard' language looks like."""

    def __init__(self, playbook: dict[str, dict]):
        self._playbook = playbook

    @property
    def name(self) -> str:
        return "get_playbook_clause"

    @property
    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": (
                "Look up this company's standard/approved language for a "
                "given clause type. ALWAYS call this before flagging any "
                "clause as non-standard -- never rely on general knowledge "
                "of what a 'normal' contract clause looks like. Valid "
                "clause_type values: " + ", ".join(sorted(self._playbook)) + "."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "clause_type": {
                        "type": "string",
                        "description": "One of: " + ", ".join(sorted(self._playbook)),
                    }
                },
                "required": ["clause_type"],
            },
        }

    def execute(self, clause_type: str) -> dict:
        entry = self._playbook.get(clause_type.strip().lower().replace(" ", "_"))
        if entry is None:
            return {
                "found": False,
                "message": f"No playbook entry for '{clause_type}'. "
                           f"Try search_similar_contracts instead.",
            }
        return {"found": True, **entry}


class SearchSimilarContractsTool(Tool):
    """Fallback for clause types the playbook doesn't cover. Backed by a
    TF-IDF vector index (see tools/vector_search.py) rather than raw
    keyword overlap, so a query like 'aggregate liability shall not
    exceed' still finds a precedent phrased 'total liability shall not
    exceed' -- overlapping/rare terms are weighted, common ones aren't."""

    _MIN_SIMILARITY = 0.05  # below this, treat it as "nothing relevant found"

    def __init__(self, past_contracts: list[dict]):
        self._past_contracts = past_contracts
        self._index = VectorIndex(past_contracts, text_field="clause_text")

    @property
    def name(self) -> str:
        return "search_similar_contracts"

    @property
    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": (
                "Search past reviewed contracts for how a similar clause "
                "was handled before. Use this ONLY when get_playbook_clause "
                "returned found=False, i.e. the clause type isn't in the "
                "standard playbook (e.g. insurance requirements, "
                "assignment, arbitration)."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "clause_text": {
                        "type": "string",
                        "description": "The exact clause text from the "
                                        "contract being reviewed.",
                    }
                },
                "required": ["clause_text"],
            },
        }

    def execute(self, clause_text: str) -> dict:
        results = self._index.search(clause_text, top_k=1)
        if not results or results[0].score < self._MIN_SIMILARITY:
            return {"found": False, "message": "No similar past clause found."}
        top = results[0]
        return {"found": True, "similarity": round(top.score, 3), **top.document}


class DraftRedlineTool(Tool):
    """Suggestion-only -- never writes to a real document. This is the
    'least privilege' story for Week 8's tool-sandboxing question: even a
    tricked agent can only ever produce text here, not apply it."""

    @property
    def name(self) -> str:
        return "draft_redline"

    @property
    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": (
                "Generate suggested replacement language for a clause you "
                "have confirmed is non-standard. Only call this AFTER "
                "calling get_playbook_clause or search_similar_contracts "
                "for this same clause -- never draft a redline against a "
                "clause you have not looked up. This produces a suggestion "
                "only; it does not modify any real document."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "original_clause": {"type": "string"},
                    "standard_reference": {
                        "type": "string",
                        "description": "The standard_text or past_resolution "
                                        "returned by the lookup tool.",
                    },
                },
                "required": ["original_clause", "standard_reference"],
            },
        }

    def execute(self, original_clause: str, standard_reference: str) -> dict:
        return {
            "suggestion": (
                f"REDLINE SUGGESTED.\n"
                f"Original: {original_clause}\n"
                f"Suggested replacement (based on standard: {standard_reference}):\n"
                f"  \"{standard_reference}\"\n"
                f"(This is a suggestion only -- a human must approve before "
                f"it is applied to the real contract.)"
            )
        }


class ListRequiredClauseTypesTool(Tool):
    """The simplest tool in the project: no lookup, no search, no
    generation -- it just returns the playbook's own list of clause types.
    Its purpose is entirely about giving the agent a checklist to verify
    completeness against, not just correctness. Without this tool, the
    agent can only judge clauses that are actually present in the
    contract; it has no way to notice one that's missing entirely."""

    def __init__(self, playbook: dict[str, dict]):
        self._playbook = playbook

    @property
    def name(self) -> str:
        return "list_required_clause_types"

    @property
    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": (
                "Returns the full list of clause types this company "
                "requires every contract to address, each with a one-line "
                "description. Call this once, early, so you can check the "
                "contract against a complete checklist -- not just judge "
                "the clauses that happen to be present, but also notice "
                "any required clause type that never appears at all."
            ),
            "input_schema": {"type": "object", "properties": {}},
        }

    def execute(self) -> dict:
        return {
            "required_clause_types": [
                {"clause_type": name, "summary": entry["standard_text"][:80] + "..."}
                for name, entry in self._playbook.items()
            ]
        }


class FlagMissingClauseTool(Tool):
    """The counterpart to draft_redline for the opposite problem: a
    non-standard clause needs a REPLACEMENT, but an absent clause needs
    something ADDED -- there's nothing to redline against, so it gets its
    own tool rather than overloading draft_redline with a special case.

    Deliberately simple: it does no lookup and calls no other tool, it
    just formats a structured finding. Low-risk by construction -- it
    can't leak or fabricate contract text the way draft_redline could,
    since it never touches clause content, only a clause TYPE name."""

    @property
    def name(self) -> str:
        return "flag_missing_clause"

    @property
    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": (
                "Report that a required clause type is entirely absent "
                "from the contract -- not present in any form, not just "
                "non-standard. Only call this after list_required_clause_types "
                "and after confirming (by reading the whole contract) that "
                "the clause type truly never appears."
            ),
            "input_schema": {
                "type": "object",
                "properties": {
                    "clause_type": {"type": "string"},
                    "note": {
                        "type": "string",
                        "description": "One sentence on why this is a problem "
                                        "worth flagging.",
                    },
                },
                "required": ["clause_type", "note"],
            },
        }

    def execute(self, clause_type: str, note: str) -> dict:
        return {
            "missing_clause_flagged": (
                f"MISSING CLAUSE: '{clause_type}' does not appear anywhere "
                f"in this contract. {note} A clause should be ADDED, not "
                f"redlined -- there is no existing text to replace."
            )
        }
