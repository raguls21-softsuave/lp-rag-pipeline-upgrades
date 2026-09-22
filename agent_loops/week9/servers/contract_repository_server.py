"""
Week 9 Task Set F -- "server two": the contract-repository MCP server.

Simulates the knowledge team's server: lookup by contract id, its
effective date, and its amendment chain. Third-party in spirit (a
separate server, separate process, separate trust boundary) even though
it's synthetic data here -- see week9/RISK_NOTE.md for the supply-chain
analysis this server is meant to prompt.

Error paths are deliberately recoverable, not "Error: not found" --
per the Week-9 "common mistakes" list, the model needs to be able to
tell "wrong contract id" apart from "that clause number predates this
amendment" apart from "the repository has no data for this id at all".

Run standalone for manual testing:
    python -m week9.servers.contract_repository_server
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

mcp = MCPServer(name="contract-repository")

# Synthetic repository data. MSA-2021-0142 matches the exact example used
# in the Week 9 brief's own recoverable-error illustration.
_REPOSITORY: dict[str, dict] = {
    "MSA-2021-0142": {
        "effective_date": "2021-03-01",
        "clause_count": 11,
        "amendments": [
            {"amendment_id": "Amendment 1", "effective_date": "2022-01-15",
             "summary": "Updated payment terms (clause 6) from net-30 to net-45."},
            {"amendment_id": "Amendment 2", "effective_date": "2023-06-01",
             "summary": "Added clause 12 (data processing addendum reference); "
                        "clauses now run 1-12 as of this date."},
        ],
    },
    "NDA-2020-0087": {
        "effective_date": "2020-07-20",
        "clause_count": 8,
        "amendments": [],
    },
    "SLA-2022-0311": {
        "effective_date": "2022-11-05",
        "clause_count": 14,
        "amendments": [
            {"amendment_id": "Amendment 1", "effective_date": "2024-02-10",
             "summary": "Revised uptime commitment (clause 9) from 99.5% to 99.9%."},
        ],
    },
}


def _closest_ids(bad_id: str, limit: int = 2) -> list[str]:
    """Cheap fuzzy suggestion so a typo'd id gets a recoverable hint
    instead of a bare not-found."""
    import difflib
    return difflib.get_close_matches(bad_id, _REPOSITORY.keys(), n=limit, cutoff=0.3)


@mcp.tool()
def lookup_contract(contract_id: str) -> dict:
    """Look up a contract's basic record by its contract id (e.g.
    'MSA-2021-0142'). Returns effective_date, current clause_count, and
    the number of amendments on file. Use get_amendment_chain for the
    full amendment history."""
    record = _REPOSITORY.get(contract_id)
    if record is None:
        suggestions = _closest_ids(contract_id)
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
        return {
            "found": False,
            "error": f"no contract with id '{contract_id}' in the repository.{hint} "
                     f"Valid ids: {sorted(_REPOSITORY.keys())}",
        }
    return {
        "found": True,
        "contract_id": contract_id,
        "effective_date": record["effective_date"],
        "clause_count": record["clause_count"],
        "amendment_count": len(record["amendments"]),
    }


@mcp.tool()
def get_effective_date(contract_id: str) -> dict:
    """Get a contract's original effective date. This is the BASE
    contract's date -- it does not account for amendments; call
    get_amendment_chain separately to check whether a later amendment
    supersedes a specific clause as of a given date."""
    record = _REPOSITORY.get(contract_id)
    if record is None:
        suggestions = _closest_ids(contract_id)
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
        return {"found": False, "error": f"no contract with id '{contract_id}'.{hint}"}
    return {"found": True, "contract_id": contract_id, "effective_date": record["effective_date"]}


@mcp.tool()
def get_amendment_chain(contract_id: str) -> dict:
    """Get the full amendment history for a contract, in effective-date
    order. A clause reference that only makes sense under a later
    amendment (e.g. 'clause 12' on MSA-2021-0142, added by Amendment 2
    effective 2023-06-01) will not exist in the base contract -- check
    this chain BEFORE concluding a clause number is invalid; a clause
    that predates the amendment that introduced it is a date problem,
    not a missing-clause problem."""
    record = _REPOSITORY.get(contract_id)
    if record is None:
        suggestions = _closest_ids(contract_id)
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
        return {"found": False, "error": f"no contract with id '{contract_id}'.{hint}"}
    if not record["amendments"]:
        return {
            "found": True,
            "contract_id": contract_id,
            "amendments": [],
            "note": f"No amendments on file. This contract has run unamended since "
                    f"{record['effective_date']} ({record['clause_count']} clauses).",
        }
    return {"found": True, "contract_id": contract_id, "amendments": record["amendments"]}


if __name__ == "__main__":
    mcp.run()
