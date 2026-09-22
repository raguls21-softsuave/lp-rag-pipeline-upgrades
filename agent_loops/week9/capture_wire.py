"""
Week 9 Task Set F, requirement 4: capture the RAW JSON-RPC exchange
against the new server (contract-repository) -- initialize, tools/list,
tools/call -- and save it verbatim to wire.json.

Deliberately bypasses the mcp SDK's ClientSession here (which parses
everything into Python objects before you ever see it) and instead
speaks newline-delimited JSON-RPC 2.0 directly over the subprocess's
stdin/stdout pipes, so what lands in wire.json is the literal bytes on
the wire, not an SDK's interpretation of them.
"""

from __future__ import annotations
import json
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PYTHON = "D:/Personal/Learning_stuffs/RAG_SS/Rag/.venv/Scripts/python.exe"

wire_log: list[dict] = []


def send(proc: subprocess.Popen, message: dict) -> None:
    raw = json.dumps(message)
    proc.stdin.write(raw + "\n")
    proc.stdin.flush()
    wire_log.append({"direction": "client -> server", "raw": raw})


def recv(proc: subprocess.Popen) -> dict | None:
    line = proc.stdout.readline()
    if not line:
        return None
    line = line.strip()
    wire_log.append({"direction": "server -> client", "raw": line})
    return json.loads(line)


def main() -> int:
    proc = subprocess.Popen(
        [PYTHON, "-m", "week9.servers.contract_repository_server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        cwd=str(PROJECT_ROOT),
    )
    try:
        # 1. initialize
        send(proc, {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "week9-wire-capture", "version": "0.1"},
            },
        })
        init_response = recv(proc)
        print("initialize response:", json.dumps(init_response, indent=2))

        # 2. initialized notification (no response expected -- part of the handshake)
        send(proc, {"jsonrpc": "2.0", "method": "notifications/initialized"})

        # 3. tools/list
        send(proc, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        tools_response = recv(proc)
        print("tools/list response:", json.dumps(tools_response, indent=2))

        # 4. tools/call -- a real call, real data, real (recoverable) error included
        send(proc, {
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "get_amendment_chain", "arguments": {"contract_id": "MSA-2021-0142"}},
        })
        call_response = recv(proc)
        print("tools/call response:", json.dumps(call_response, indent=2))

    finally:
        proc.stdin.close()
        proc.terminate()
        stderr_tail = proc.stderr.read()
        if stderr_tail.strip():
            print("server stderr (diagnostic only, not part of the wire protocol):", stderr_tail, file=sys.stderr)

    out_path = Path(__file__).parent / "wire.json"
    out_path.write_text(json.dumps(wire_log, indent=2), encoding="utf-8")
    print(f"\nSaved {len(wire_log)} raw messages to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
