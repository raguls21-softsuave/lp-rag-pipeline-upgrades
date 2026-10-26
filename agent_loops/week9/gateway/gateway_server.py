"""
Week 9 bonus: one MCP gateway in front of every server.

The agent connects to ONE front door (this process). The gateway connects, as an
MCP client, to every downstream server in gateway_config.json, discovers their
tools with tools/list, and re-exposes them. On every tools/call it:

  1. resolves the caller's token (MCP_GATEWAY_TOKEN, set in the agent's MCP config)
     to a policy in tokens.json,
  2. denies tools the token is not scoped for -- returned to the model as a
     RECOVERABLE tool error that says what IS allowed, not a bare failure,
  3. forwards allowed calls to the server that owns the tool,
  4. writes exactly one JSON audit line: time, caller, tool, server, contract_id,
     decision, latency, error flag.

It also refuses to start if two servers expose the same tool name (tool
shadowing). No model runs here: the gateway only routes and enforces.

    python -m week9.gateway.gateway_server     (spawned by an MCP client over stdio)
"""

from __future__ import annotations
import json
import os
import sys
import time
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import get_default_environment, stdio_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

HERE = Path(__file__).parent
AGENT_LOOPS = HERE.parents[1]
CONFIG = json.loads((HERE / "gateway_config.json").read_text(encoding="utf-8"))
POLICIES = json.loads((HERE / "tokens.json").read_text(encoding="utf-8"))["tokens"]
AUDIT_LOG = HERE / "audit.log"


def _policy() -> dict:
    token = os.environ.get("MCP_GATEWAY_TOKEN", "")
    return POLICIES.get(token, {"caller": "unknown (no valid token)", "allow": []})


def _allowed(policy: dict, server: str, tool: str) -> bool:
    qualified = f"{server}.{tool}"
    if qualified in policy.get("deny", []):
        return False
    allow = policy.get("allow", [])
    return "*" in allow or qualified in allow or f"{server}.*" in allow


def _audit(**fields) -> None:
    with AUDIT_LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **fields}) + "\n")


@asynccontextmanager
async def lifespan(_server: Server):
    """Opens one client session per downstream server and builds the routing
    table. Runs in the server's own task, so the sessions are entered and
    exited in the same task (an anyio requirement)."""
    async with AsyncExitStack() as stack:
        routes: dict[str, tuple[str, ClientSession, types.Tool]] = {}
        for cfg in CONFIG["servers"]:
            params = StdioServerParameters(command=cfg["command"], args=cfg["args"], cwd=str(AGENT_LOOPS),
                                           env=get_default_environment())
            read, write = await stack.enter_async_context(stdio_client(params))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            for tool in (await session.list_tools()).tools:
                if tool.name in routes:
                    raise RuntimeError(f"tool name collision: '{tool.name}' exposed by both "
                                       f"'{routes[tool.name][0]}' and '{cfg['name']}' -- refusing to shadow")
                routes[tool.name] = (cfg["name"], session, tool)
        yield {"routes": routes}


async def on_list_tools(ctx, _params) -> types.ListToolsResult:
    routes = ctx.lifespan_context["routes"]
    return types.ListToolsResult(tools=[
        tool.model_copy(update={"description": f"[server: {server}] {tool.description or ''}"})
        for server, _session, tool in routes.values()
    ])


async def on_call_tool(ctx, params: types.CallToolRequestParams) -> types.CallToolResult:
    routes = ctx.lifespan_context["routes"]
    policy = _policy()
    arguments = params.arguments or {}
    start = time.time()
    entry = {"caller": policy["caller"], "tool": params.name, "contract_id": arguments.get("contract_id")}

    if params.name not in routes:
        _audit(**entry, server=None, decision="unknown_tool", latency_ms=0, is_error=True)
        return _error(f"No tool named '{params.name}' behind this gateway. Available: {sorted(routes)}.")

    server, session, _tool = routes[params.name]
    if not _allowed(policy, server, params.name):
        permitted = sorted(name for name, (srv, _s, _t) in routes.items() if _allowed(policy, srv, name))
        _audit(**entry, server=server, decision="denied", latency_ms=0, is_error=True)
        return _error(f"Access denied: the token for '{policy['caller']}' is not scoped for {server}.{params.name}. "
                      f"This is a permission decision, not an outage -- do not retry this tool. "
                      f"Tools this token may use: {permitted}. If the answer needs this tool, say it could "
                      f"not be checked with the current access.")

    result = await session.call_tool(params.name, arguments)
    _audit(**entry, server=server, decision="allowed", latency_ms=round((time.time() - start) * 1000),
           is_error=bool(result.is_error))
    return result


def _error(text: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=True)


server = Server("contract-gateway", lifespan=lifespan, on_list_tools=on_list_tools, on_call_tool=on_call_tool)


async def main() -> None:
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    sys.exit(anyio.run(main))
