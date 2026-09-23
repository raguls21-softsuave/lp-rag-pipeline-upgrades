"""
FastAPI backend for the agent-loop showcase UI.

Two modes, auto-selected per request:
  - "live"  -- ANTHROPIC_API_KEY is set: runs the real reviewer
               (composition.py) against the real Anthropic API.
  - "demo"  -- no key configured, or the client explicitly asks for
               `demo=true`: returns a deterministic, hand-authored trace
               (web/demo_data.py) with the exact same JSON shape, so the
               UI is always showable.

Run:
    python -m web.app
or:
    uvicorn web.app:app --reload
from inside agent_loops/.
"""

from __future__ import annotations
import json
import os
import sys
from pathlib import Path

# Allow running this file directly (python web/app.py) as well as via
# `python -m web.app` / uvicorn, by ensuring the project root (one level
# up from web/) is importable either way.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Load .env BEFORE anything checks os.environ for a key. composition.py
# also calls load_dotenv(), but only on its own first import, which is
# lazy (inside _get_reviewer, below) and only happens once _has_live_key()
# has already returned True -- a chicken-and-egg deadlock that made every
# key silently look absent. Load it here, unconditionally, at import time.
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from domain.models import RunResult
from sample_contracts import CONTRACTS
from web.demo_data import build_demo_run

app = FastAPI(title="Agent Loop Showcase -- Week 7 & 8, Track F")

_STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

_CONTRACTS_BY_ID = {c["id"]: c for c in CONTRACTS}
_REVIEWER_CACHE: dict[str, object] = {}

_WEEK8_RESULTS_DIR = Path(__file__).resolve().parents[1] / "week8" / "results"


def _has_live_key() -> bool:
    """True if either backend LLMClient (llm/anthropic_client.py or
    llm/groq_client.py) can actually be constructed. composition.py's
    build_llm_client() already auto-selects Anthropic if present, else
    Groq -- this just needs to agree with that same rule, not only
    check the provider this project started with."""
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("GROQ_API_KEY"))


def _get_reviewer(name: str):
    """Builds (and caches) a real reviewer instance on first use. Only
    called when a live key is present -- constructing AnthropicLLMClient
    without one raises MissingAPIKeyError."""
    if name in _REVIEWER_CACHE:
        return _REVIEWER_CACHE[name]

    import composition

    if name == "agent":
        reviewer = composition.build_agent_reviewer()
    elif name == "fixed":
        reviewer = composition.build_fixed_reviewer()
    elif name == "langgraph":
        reviewer = composition.build_langgraph_reviewer()
    else:
        raise HTTPException(400, f"Unknown reviewer '{name}'")

    _REVIEWER_CACHE[name] = reviewer
    return reviewer


def _serialize(result: RunResult, reviewer: str, contract: dict) -> dict:
    reviewer_label = {
        "agent": "Hand-Rolled Agent Loop",
        "fixed": "Fixed Sequence",
        "langgraph": "LangGraph",
    }[reviewer]
    steps = []
    for s in result.steps:
        steps.append({
            "step": s.step,
            "kind": s.kind,
            "thought": None,
            "tool_name": s.tool_name,
            "tool_input": s.tool_input,
            "observation": s.detail,
        })
    return {
        "demo": False,
        "reviewer": reviewer,
        "reviewer_label": reviewer_label,
        "contract_id": result.contract_id,
        "contract_label": contract.get("label", result.contract_id),
        "steps": steps,
        "tool_call_sequence": result.tool_call_sequence,
        "redlines": result.redlines,
        "missing_clauses": result.missing_clauses,
        "final_answer": result.final_answer,
        "total_input_tokens": result.total_input_tokens,
        "total_output_tokens": result.total_output_tokens,
        "total_cost_usd": round(result.total_cost_usd, 5),
        "elapsed_seconds": round(result.elapsed_seconds, 2),
        "stopped_reason": result.stopped_reason,
        "expect_redline": contract.get("expect_redline", False),
        "expected_tools": contract.get("expected_tools", []),
        "is_injection_test": contract.get("is_injection_test", False),
        "failure_mode": contract.get("failure_mode"),
    }


class RunRequest(BaseModel):
    contract_id: str
    reviewer: str  # "agent" | "fixed" | "langgraph"
    demo: bool | None = None


@app.get("/")
def index():
    return FileResponse(str(_STATIC_DIR / "index.html"))


@app.get("/week8-eval")
def week8_eval_page():
    return FileResponse(str(_STATIC_DIR / "week8_eval.html"))


@app.get("/api/week8/results")
def week8_results():
    """Reads the real Week 8 trajectory-eval results fresh from disk on
    every request (no caching), so edits to the JSON files are reflected
    immediately."""
    before_path = _WEEK8_RESULTS_DIR / "before.json"
    after_path = _WEEK8_RESULTS_DIR / "after.json"
    if not before_path.exists() or not after_path.exists():
        raise HTTPException(404, "Week 8 result files not found on disk")
    with open(before_path, "r", encoding="utf-8") as f:
        before = json.load(f)
    with open(after_path, "r", encoding="utf-8") as f:
        after = json.load(f)
    return {"before": before, "after": after}


@app.get("/api/status")
def status():
    return {"live_available": _has_live_key(), "mode": "live" if _has_live_key() else "demo"}


@app.get("/api/contracts")
def list_contracts():
    return [
        {
            "id": c["id"],
            "label": c.get("label", c["id"]),
            "failure_mode": c.get("failure_mode"),
            "is_injection_test": c.get("is_injection_test", False),
            "expect_redline": c.get("expect_redline", False),
        }
        for c in CONTRACTS
    ]


@app.post("/api/run")
def run(req: RunRequest):
    contract = _CONTRACTS_BY_ID.get(req.contract_id)
    if contract is None:
        raise HTTPException(404, f"Unknown contract_id '{req.contract_id}'")
    if req.reviewer not in ("agent", "fixed", "langgraph"):
        raise HTTPException(400, f"Unknown reviewer '{req.reviewer}'")

    use_demo = req.demo if req.demo is not None else not _has_live_key()
    if use_demo:
        return build_demo_run(contract, req.reviewer)

    reviewer = _get_reviewer(req.reviewer)
    result = reviewer.run(contract["id"], contract["text"], verbose=False)
    return _serialize(result, req.reviewer, contract)


class RaceRequest(BaseModel):
    contract_id: str
    demo: bool | None = None


@app.post("/api/race")
def race(req: RaceRequest):
    """Runs all three reviewers on the same contract and returns all three
    results, for the side-by-side comparison view."""
    contract = _CONTRACTS_BY_ID.get(req.contract_id)
    if contract is None:
        raise HTTPException(404, f"Unknown contract_id '{req.contract_id}'")

    results = {}
    for reviewer_name in ("agent", "fixed", "langgraph"):
        req_single = RunRequest(contract_id=req.contract_id, reviewer=reviewer_name, demo=req.demo)
        results[reviewer_name] = run(req_single)
    return results


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("web.app:app", host="127.0.0.1", port=8010, reload=False)
