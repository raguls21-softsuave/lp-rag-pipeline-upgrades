"""
Week 9 Task Set F -- "server one": the clause-search MCP server.

Wraps the existing contract-review tools (tools/contract_tools.py) as MCP
tools over stdio. This is deliberately a thin wrapper, not a rewrite --
the actual lookup/redline/flag logic still lives in tools/contract_tools.py
and domain/playbook_data.py; this file only exposes it over the MCP wire
protocol.

Per the Week-9 "common mistakes" list: this server does NOT call an LLM
itself (it exposes a capability; the host runs the model), and it does
NOT expose the defined-terms schedule as a tool (that would be resources,
app-attached context, not a model-invoked action -- out of scope here
since this track has no defined-terms schedule, but the principle is why
every tool below is an ACTION, not a context dump).

Run standalone for manual testing:
    python -m week9.servers.clause_search_server
Or spawned by an MCP client over stdio (see week9/mcp_config*.json).
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mcp.server.mcpserver import MCPServer

from domain.playbook_data import PLAYBOOK, PAST_CONTRACTS
from tools.contract_tools import (
    GetPlaybookClauseTool,
    SearchSimilarContractsTool,
    DraftRedlineTool,
    ListRequiredClauseTypesTool,
    FlagMissingClauseTool,
)

mcp = MCPServer(name="clause-search")

_playbook_tool = GetPlaybookClauseTool(PLAYBOOK)
_search_tool = SearchSimilarContractsTool(PAST_CONTRACTS)
_redline_tool = DraftRedlineTool()
_list_tool = ListRequiredClauseTypesTool(PLAYBOOK)
_flag_tool = FlagMissingClauseTool()


@mcp.tool()
def get_playbook_clause(clause_type: str) -> dict:
    """Look up this company's standard/approved language for a given
    clause type. ALWAYS call this before flagging any clause as
    non-standard. Valid clause_type values: liability_cap,
    indemnification, termination, governing_law, confidentiality."""
    return _playbook_tool.execute(clause_type=clause_type)


@mcp.tool()
def search_similar_contracts(clause_text: str) -> dict:
    """Search past reviewed contracts for how a similar clause was
    handled before. Use this ONLY when get_playbook_clause returned
    found=false."""
    return _search_tool.execute(clause_text=clause_text)


@mcp.tool()
def draft_redline(original_clause: str, standard_reference: str) -> dict:
    """Generate suggested replacement language for a clause confirmed
    non-standard. Suggestion only -- never modifies a real document."""
    return _redline_tool.execute(original_clause=original_clause, standard_reference=standard_reference)


@mcp.tool()
def list_required_clause_types() -> dict:
    """Returns the full list of clause types this company requires every
    contract to address, each with a one-line description."""
    return _list_tool.execute()


@mcp.tool()
def flag_missing_clause(clause_type: str, note: str) -> dict:
    """Report that a required clause type is entirely absent from the
    contract."""
    return _flag_tool.execute(clause_type=clause_type, note=note)


if __name__ == "__main__":
    mcp.run()
