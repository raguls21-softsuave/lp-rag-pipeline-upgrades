"""Offline tests for the chat agent's MCP-tool adapter (no servers, no model)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src  # noqa: E402,F401  (puts agent_loops on sys.path)
from src.agent.mcp_tools import McpTool  # noqa: E402
from src.agent.tools import EvidenceLog  # noqa: E402


class FakeRegistry:
    def __init__(self, result):
        self.result, self.calls = result, []

    def execute(self, name, args):
        self.calls.append((name, args))
        return self.result


SCHEMA = {"name": "get_amendment_chain", "description": "[server: contract-repository] amendments",
          "input_schema": {"type": "object", "properties": {"contract_id": {"type": "string"}}}}


def test_a_successful_record_becomes_a_citable_source():
    evidence = EvidenceLog()
    out = McpTool(FakeRegistry({"found": True, "amendments": [{"amendment_id": "Amendment 2"}]}), SCHEMA, evidence) \
        .execute(contract_id="MSA-2021-0142")
    assert out["source"].startswith("[S1] file: contract-repository (MCP)")
    assert evidence.items[0]["heading"] == "get_amendment_chain(contract_id=MSA-2021-0142)"


def test_a_gateway_denial_reaches_the_model_unchanged_and_is_not_evidence():
    evidence = EvidenceLog()
    denial = {"error": "Access denied ... do not retry this tool."}
    out = McpTool(FakeRegistry(denial), SCHEMA, evidence).execute(contract_id="MSA-2021-0142")
    assert out == denial
    assert evidence.items == []
