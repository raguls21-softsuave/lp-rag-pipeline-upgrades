"""
Read and demo endpoints for Week 9 (MCP) and Week 10 (multi-agent race).

Everything shown comes from the recorded evidence files under
agent_loops/week9 and agent_loops/week10 -- these endpoints parse them, they do
not re-derive numbers. The only live calls are MCP discovery and MCP tool calls,
which never touch the model, so they cost no tokens. Configs and tools are
allow-listed: the browser picks a name, never a path.
"""

from __future__ import annotations
import json
import re
import subprocess
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from week9.mcp_tool_registry import MCPToolRegistry

RAG_ROOT = Path(__file__).resolve().parents[2]
W9 = RAG_ROOT / "agent_loops" / "week9"
W10 = RAG_ROOT / "agent_loops" / "week10"

MCP_CONFIGS = {
    "server1": ("Server 1 only (clause-search)", "mcp_config_server1.json"),
    "server1_and_2": ("Server 1 + 2 (adds contract-repository)", "mcp_config_server1_and_2.json"),
    "gateway_full": ("Gateway, full token", "mcp_config_gateway_full.json"),
    "gateway_scoped": ("Gateway, scoped renewal token", "mcp_config_gateway_scoped.json"),
}

router = APIRouter(prefix="/api", tags=["Weeks 9-10"])


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=RAG_ROOT, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _tool_lines(text: str) -> list[dict]:
    return [{"name": m.group(1), "server": m.group(2)}
            for m in re.finditer(r"^\s*-\s+(\S+)\s+\(server:\s*([^)]+)\)", text, re.MULTILINE)]


def _wire_messages() -> list[dict]:
    raw = _json(W9 / "wire.json", [])
    notes = _read(W9 / "wire_annotated.md")
    sections = re.split(r"^## Message (\d+)[^\n]*\n", notes, flags=re.MULTILINE)
    annotations = {int(sections[i]): sections[i + 1] for i in range(1, len(sections) - 1, 2)}
    messages = []
    for n, msg in enumerate(raw, start=1):
        try:
            body = json.loads(msg["raw"])
        except ValueError:
            body = {"raw": msg["raw"]}
        note = annotations.get(n, "")
        note = re.sub(r"```json.*?```", "", note, flags=re.DOTALL).strip()
        messages.append({"n": n, "direction": msg["direction"],
                         "method": body.get("method") or ("response to #" + str(body.get("id"))),
                         "json": body, "annotation": note})
    return messages


def _agent_trace(text: str) -> dict:
    result = text.split("=== RESULT ===", 1)[-1] if "=== RESULT ===" in text else ""
    answer = re.search(r"final_answer:\s*(.*)", result)
    cost = re.search(r"cost_usd:\s*([\d.]+)", result)
    return {"calls": _tool_lines(result), "answer": answer.group(1).strip() if answer else "",
            "cost_usd": float(cost.group(1)) if cost else None}


@router.get("/w9/summary")
def week9_summary():
    commits = []
    for cid in ("82cbc64", "7e2f67f"):
        line = _git("log", "-1", "--format=%h|%s|%ad", "--date=short", cid).strip()
        if line:
            h, s, d = line.split("|", 2)
            commits.append({"id": h, "subject": s, "date": d})
    stat = _git("diff", "82cbc64", "7e2f67f", "--stat").strip()
    audit = [json.loads(line) for line in _read(W9 / "gateway" / "audit.log").splitlines() if line.strip()]
    policies = _json(W9 / "gateway" / "tokens.json", {}).get("tokens", {})
    return {
        "commits": commits,
        "diff_stat": stat,
        "config_diff": _read(W9 / "config_diff.txt"),
        "agent_diff_bytes": len(_read(W9 / "agent_diff.txt")),
        "tools_before": _tool_lines(_read(W9 / "tool_count_before.txt")),
        "tools_after": _tool_lines(_read(W9 / "tool_count_after.txt")),
        "wire": _wire_messages(),
        "error_before_after_md": _read(W9 / "error_before_after.md"),
        "risk_note_md": _read(W9 / "risk_note.md"),
        "cross_server": _agent_trace(_read(W9 / "cross_server_query.txt")),
        "scoped_denial": _agent_trace(_read(W9 / "gateway" / "scoped_denial_transcript.txt")),
        "audit": audit[-30:],
        "policies": [{"token": k, "caller": v["caller"], "allow": v.get("allow", []), "deny": v.get("deny", [])}
                     for k, v in policies.items()],
        "configs": [{"id": k, "label": v[0]} for k, v in MCP_CONFIGS.items()],
    }


def _config_path(config_id: str) -> Path:
    if config_id not in MCP_CONFIGS:
        raise HTTPException(400, f"Unknown config '{config_id}'")
    return W9 / MCP_CONFIGS[config_id][1]


class DiscoverRequest(BaseModel):
    config: str


@router.post("/w9/discover")
def week9_discover(req: DiscoverRequest):
    """Live tools/list against the chosen config -- no model involved."""
    start = time.time()
    registry = MCPToolRegistry(_config_path(req.config), timeout=60)
    try:
        tools = [{"name": s["name"], "server": registry.server_of(s["name"]),
                  "description": s["description"], "input_schema": s["input_schema"]} for s in registry.schemas()]
    finally:
        registry.close()
    return {"config": req.config, "tools": tools, "seconds": round(time.time() - start, 2)}


class CallRequest(BaseModel):
    config: str
    tool: str
    arguments: dict = {}


@router.post("/w9/call")
def week9_call(req: CallRequest):
    """Live tools/call through MCP -- no model involved. Through the gateway the
    call is policy-checked and audited exactly as it is for the agent."""
    audit_path = W9 / "gateway" / "audit.log"
    before = len(_read(audit_path).splitlines())
    start = time.time()
    registry = MCPToolRegistry(_config_path(req.config), timeout=60)
    try:
        if req.tool not in registry.names():
            raise HTTPException(400, f"'{req.tool}' was not discovered on this config")
        result = registry.execute(req.tool, req.arguments)
    finally:
        registry.close()
    new_audit = [json.loads(line) for line in _read(audit_path).splitlines()[before:] if line.strip()]
    return {"result": result, "audit": new_audit, "seconds": round(time.time() - start, 2)}


@router.get("/w10/summary")
def week10_summary():
    from agent_loops.week10.case_selection import select_cases

    runs = _json(W10 / "results" / "runs.json", {})
    for run in runs.values():  # the page needs answers and evidence titles, not full passage text
        run["retrieved"] = [{"source": h["source"], "heading": h["heading"], "page": h.get("page", "")} for h in run["retrieved"]]
        run["sources"] = [{"source": h["source"], "heading": h["heading"]} for h in run["sources"]]
    return {
        "cases": [{"id": c["id"], "question": c["question"], "problem_type": c.get("problem_type"),
                   "expects": c["expects"], "expected_terms": c.get("expected_terms", [])} for c in select_cases()],
        "summary": _json(W10 / "results" / "summary.json", {}),
        "runs": runs,
        "grades": _json(W10 / "results" / "grades.json", {}),
        "failure": _json(W10 / "results" / "failure.json", {}),
        "verdict_md": _read(W10 / "verdict.md"),
        "agent_card": _json(W10 / "agent_card.json", {}),
        "a2a_md": _read(W10 / "a2a_lifecycle.md"),
    }
