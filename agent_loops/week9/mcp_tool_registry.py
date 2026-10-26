"""
Week 9 Task Set F, requirement 1 & 2: an MCP-CLIENT-backed tool registry.

This is the piece that makes "add server two with nothing but config"
literally true. `MCPToolRegistry` takes a path to a JSON config listing
one or more MCP servers; it spawns EVERY server listed, discovers its
tools via the real `tools/list` RPC (never a hardcoded tool name), and
exposes the union as `.schemas()` / `.execute()` -- the exact same shape
`tools/base.py`'s ToolRegistry already exposes.

Because reviewers/agent_reviewer.py's AgentReviewer only ever calls
`self._tools.schemas()` and `self._tools.execute(name, input)` (Python
duck typing, no import of ToolRegistry's concrete type), this class is a
drop-in substitute -- AgentReviewer runs against real MCP servers with
ZERO changes to reviewers/agent_reviewer.py. Adding server two means
editing mcp_config_server1_and_2.json, not this file: see agent_diff.txt
for the git-diff proof.

The MCP SDK is async; AgentReviewer is sync. This class bridges that by
running a dedicated background thread with its own asyncio event loop
for the lifetime of the registry (opened in __init__, closed in close()),
and marshals every call across that boundary with
asyncio.run_coroutine_threadsafe -- the standard pattern for giving a
long-lived async resource a synchronous face.
"""

from __future__ import annotations
import asyncio
import json
import threading
import time
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import get_default_environment, stdio_client

PROJECT_ROOT = Path(__file__).resolve().parents[1]  # agent_loops/


class MCPToolRegistry:
    """Note on the async/sync bridge: every server connection (stdio_client
    + ClientSession) is an async context manager, and anyio requires the
    SAME asyncio Task to enter and exit one -- so all of them are opened
    AND held open by one long-lived task (`_main`), which blocks on an
    asyncio.Event until `close()` signals it. Individual `call_tool()`
    calls don't have that constraint and can be dispatched from any task
    via `run_coroutine_threadsafe`, which is what `execute()` does."""

    def __init__(self, config_path: str | Path, timeout: float = 30.0):
        self._config_path = Path(config_path)
        self._timeout = timeout
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()

        self._sessions: dict[str, ClientSession] = {}   # tool_name -> owning session
        self._tool_defs: dict[str, object] = {}          # tool_name -> mcp.types.Tool
        self._server_of: dict[str, str] = {}              # tool_name -> server name (for logging/audit)
        self._shutdown: asyncio.Event | None = None
        self._ready = threading.Event()
        self._closed = threading.Event()

        startup = asyncio.run_coroutine_threadsafe(self._main(), self._loop)
        deadline = time.monotonic() + self._timeout
        while not self._ready.wait(timeout=0.2):
            if startup.done():  # startup failed: raise the real error (bad config path, server crash), not a timeout
                startup.result()
                raise RuntimeError("MCP startup ended before any server became ready")
            if time.monotonic() > deadline:
                raise TimeoutError("MCP servers did not become ready in time")

    def _run(self, coro):
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result(timeout=self._timeout)

    async def _main(self) -> None:
        self._shutdown = asyncio.Event()
        async with AsyncExitStack() as stack:
            config = json.loads(self._config_path.read_text(encoding="utf-8"))
            for server_cfg in config["servers"]:
                if "url" in server_cfg:
                    # Streamable HTTP (Week 12: one long-running server, many clients), e.g.
                    # {"name": "contract-review", "url": "http://127.0.0.1:8790/mcp", "headers": {...}}
                    import httpx2
                    from mcp.client.streamable_http import streamable_http_client
                    http = await stack.enter_async_context(httpx2.AsyncClient(headers=server_cfg.get("headers", {}), timeout=self._timeout))
                    read, write, *_ = await stack.enter_async_context(streamable_http_client(server_cfg["url"], http_client=http))
                else:
                    params = StdioServerParameters(
                        command=server_cfg["command"],
                        args=server_cfg["args"],
                        cwd=str(PROJECT_ROOT),
                        # optional per-server env from config (e.g. the gateway's scoped token)
                        env={**get_default_environment(), **server_cfg.get("env", {})},
                    )
                    read, write = await stack.enter_async_context(stdio_client(params))
                session = await stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                listed = await session.list_tools()
                for tool in listed.tools:
                    self._sessions[tool.name] = session
                    self._tool_defs[tool.name] = tool
                    self._server_of[tool.name] = server_cfg["name"]
            self._ready.set()
            await self._shutdown.wait()
        self._closed.set()

    def schemas(self) -> list[dict]:
        """This project's own tool-schema format, matching tools/base.py's
        ToolRegistry.schemas() shape exactly -- real MCP input schemas
        discovered via tools/list, not hand-written."""
        return [
            {
                "name": tool.name,
                "description": tool.description or "",
                "input_schema": tool.input_schema,
            }
            for tool in self._tool_defs.values()
        ]

    def execute(self, name: str, tool_input: dict, meta: dict | None = None):
        """`meta` travels as the MCP request's _meta (e.g. a W3C traceparent), so the
        server can log its span under the caller's trace id."""
        if name not in self._sessions:
            return {"error": f"Unknown tool '{name}'"}
        return self._run(self._call(name, tool_input, meta))

    async def _call(self, name: str, tool_input: dict, meta: dict | None = None):
        session = self._sessions[name]
        result = await session.call_tool(name, tool_input, meta=meta) if meta else await session.call_tool(name, tool_input)
        if result.is_error:  # a tool-level error is meant for the model: pass its text through as-is
            text = " ".join(getattr(b, "text", "") for b in result.content)
            return {"error": text or "tool reported an error"}
        if result.structured_content is not None:
            return result.structured_content
        for block in result.content:
            if getattr(block, "type", None) == "text":
                try:
                    return json.loads(block.text)
                except json.JSONDecodeError:
                    return {"text": block.text}
        return {"error": "empty tool result"}

    def names(self) -> list[str]:
        return list(self._tool_defs.keys())

    def server_of(self, tool_name: str) -> str | None:
        return self._server_of.get(tool_name)

    def close(self) -> None:
        if self._shutdown is not None:
            self._loop.call_soon_threadsafe(self._shutdown.set)
            self._closed.wait(timeout=self._timeout)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
