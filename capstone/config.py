"""Shared settings for the capstone processes (kept import-light: no index, no model)."""

MCP_HOST, MCP_PORT, MCP_PATH = "127.0.0.1", 8790, "/mcp"
MCP_URL = f"http://{MCP_HOST}:{MCP_PORT}{MCP_PATH}"
