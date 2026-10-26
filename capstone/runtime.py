"""
Makes sure the contract-review MCP server is up before anything talks to it.
Every caller (CLI, web app, eval suite) goes through ensure_mcp_server(), so
there is one command to run and nothing to start by hand. If another process
already serves the port (a server you started yourself), it is reused.
"""

from __future__ import annotations
import socket
import subprocess
import sys
import time
from pathlib import Path

from capstone.config import MCP_HOST as HOST, MCP_PORT as PORT

RAG_ROOT = Path(__file__).resolve().parents[1]
LOG = RAG_ROOT / "logs" / "mcp_server.log"
_process = None


def port_open(host=HOST, port=PORT):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def ensure_mcp_server(timeout=90):
    global _process
    if port_open():
        return "already running"
    LOG.parent.mkdir(exist_ok=True)
    out = LOG.open("a", encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    _process = subprocess.Popen([sys.executable, "-m", "capstone.mcp_server"], cwd=str(RAG_ROOT), stdout=out,
                                stderr=subprocess.STDOUT, creationflags=flags)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if port_open():
            return f"started (pid {_process.pid})"
        if _process.poll() is not None:
            raise RuntimeError(f"contract-review MCP server exited with code {_process.returncode}; see {LOG}")
        time.sleep(0.5)
    raise TimeoutError(f"contract-review MCP server did not open {HOST}:{PORT} within {timeout}s; see {LOG}")


def stop_mcp_server():
    if _process is not None and _process.poll() is None:
        _process.terminate()
