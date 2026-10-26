"""
Week 9 in the chat: tools discovered over MCP, used by the same chat agent.

The chat agent's own tools read the indexed PDFs. The contract-repository
records (contract ids, effective dates, amendment chains) live behind the MCP
gateway instead. This module discovers them with tools/list -- nothing is
hard-coded -- and adapts each one to the Tool interface the agent already uses.

One gateway connection is kept per token (opening one spawns the servers, ~1-2 s),
so a chat question does not pay that cost each time.
"""

from __future__ import annotations
import atexit
import json
import threading
from pathlib import Path

from tools.base import Tool
from week9.mcp_tool_registry import MCPToolRegistry

from src.agent.tools import EvidenceLog

_W9 = Path(__file__).resolve().parents[2] / "agent_loops" / "week9"
GATEWAY_CONFIGS = {"full": _W9 / "mcp_config_gateway_full.json", "scoped": _W9 / "mcp_config_gateway_scoped.json"}
_REPOSITORY_TAG = "[server: contract-repository]"

_registries: dict[str, MCPToolRegistry] = {}
_lock = threading.Lock()


def gateway(token: str) -> MCPToolRegistry:
    with _lock:
        if token not in _registries:
            _registries[token] = MCPToolRegistry(GATEWAY_CONFIGS[token], timeout=60)
        return _registries[token]


@atexit.register
def _close_all() -> None:
    for registry in _registries.values():
        registry.close()


class McpTool(Tool):
    """One discovered MCP tool. A successful result becomes a numbered source the
    model can cite; an error (e.g. a gateway denial) goes back as-is, so the model
    can recover from it."""

    def __init__(self, registry: MCPToolRegistry, schema: dict, evidence: EvidenceLog):
        self._registry = registry
        self._schema = schema
        self._evidence = evidence

    @property
    def name(self) -> str:
        return self._schema["name"]

    @property
    def schema(self) -> dict:
        return self._schema

    def execute(self, **kwargs) -> dict:
        output = self._registry.execute(self.name, kwargs)
        if "error" in output or output.get("found") is False:
            return output
        args = ", ".join(f"{k}={v}" for k, v in kwargs.items())
        hit = {"source": "contract-repository (MCP)", "heading": f"{self.name}({args})", "page": "live record",
               "text": json.dumps(output)}
        number, _ = self._evidence.add(f"mcp:{self.name}:{json.dumps(kwargs, sort_keys=True)}", hit)
        return {"source": self._evidence.render([number])}


def repository_tools(token: str, evidence: EvidenceLog) -> list[McpTool]:
    """The contract-repository tools behind the gateway, discovered with tools/list."""
    registry = gateway(token)
    return [McpTool(registry, s, evidence) for s in registry.schemas() if s["description"].startswith(_REPOSITORY_TAG)]
