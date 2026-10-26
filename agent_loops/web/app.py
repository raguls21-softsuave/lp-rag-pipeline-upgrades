"""
FastAPI backend for the Week 7-8 contract-review showcase.

Every run is REAL: the chosen reviewer (composition.REVIEWER_BUILDERS)
reviews the chosen contract against the live Groq model, the shared grader
(evaluation/trajectory.py) grades it, and the full trace is saved under
web/recordings/. When the free-tier Groq quota runs out mid-demo, the UI
can replay the last recorded real run for that contract + reviewer --
clearly labelled with when it was recorded -- instead of fabricating one.

Run standalone from agent_loops/:   python -m uvicorn web.app:app --port 8010
or as part of the platform (Rag/app.py mounts this at /agent-loops).
"""

from __future__ import annotations
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Load .env BEFORE anything reads os.environ for the key.
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

import groq
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from domain.models import RunResult
from evaluation.trajectory import grade
from llm.groq_client import configure_retry
from sample_contracts import CONTRACTS, CONTRACTS_BY_ID, WEEK8_CASE_IDS

# Interactive process: fail fast with Groq's own "try again in ..." message
# rather than sleeping through a daily-cap wait while the user watches.
configure_retry(max_wait_seconds=90)

app = FastAPI(title="Contract Review Agent -- Weeks 7 & 8")

_STATIC_DIR = Path(__file__).parent / "static"
_RECORDINGS_DIR = Path(__file__).parent / "recordings"
_WEEK8_RESULTS_DIR = Path(__file__).resolve().parents[1] / "week8" / "results"
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

REVIEWERS = {
    "agent": {
        "label": "Agent (LangGraph)",
        "description": "The model chooses every step: LangGraph StateGraph + ToolNode running the "
                       "think -> act -> observe loop. Prompt = baseline + Week 8's completeness "
                       "checklist (the measured fix).",
        "trajectory_graded": True,
    },
    "fixed": {
        "label": "Fixed sequence",
        "description": "Code chooses every step: the same 5-item checklist in the same order every "
                       "time. The model only classifies each clause.",
        "trajectory_graded": False,
    },
}

_REVIEWER_CACHE: dict[str, object] = {}


def _has_live_key() -> bool:
    return bool(os.environ.get("GROQ_API_KEY"))


def _get_reviewer(name: str):
    if name not in _REVIEWER_CACHE:
        import composition
        _REVIEWER_CACHE[name] = composition.REVIEWER_BUILDERS[name]()
    return _REVIEWER_CACHE[name]


def _recording_path(contract_id: str, reviewer: str) -> Path:
    return _RECORDINGS_DIR / f"{contract_id}__{reviewer}.json"


def _serialize(result: RunResult, reviewer: str, contract: dict) -> dict:
    verdict = grade(result, contract)
    return {
        "source": "live",
        "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "reviewer": reviewer,
        "reviewer_label": REVIEWERS[reviewer]["label"],
        "trajectory_graded": REVIEWERS[reviewer]["trajectory_graded"],
        "contract_id": contract["id"],
        "contract_label": contract["label"],
        "steps": [
            {
                "step": s.step,
                "kind": s.kind,
                "thought": s.thought,
                "tool_name": s.tool_name,
                "tool_input": s.tool_input,
                "observation": s.observation,
                "detail": s.detail if s.kind in ("final_answer", "check", "stopped_budget") else None,
            }
            for s in result.steps
        ],
        "tool_call_sequence": result.tool_call_sequence,
        "redlines": result.redlines,
        "missing_clauses": result.missing_clauses,
        "final_answer": result.final_answer,
        "total_input_tokens": result.total_input_tokens,
        "total_output_tokens": result.total_output_tokens,
        "total_cost_usd": round(result.total_cost_usd, 5),
        "elapsed_seconds": round(result.elapsed_seconds, 2),
        "stopped_reason": result.stopped_reason,
        "verdict": {**asdict(verdict), "lucky": verdict.lucky},
    }


class RunRequest(BaseModel):
    contract_id: str
    reviewer: str
    source: str = "live"  # "live" | "recorded"


@app.get("/")
def index():
    return FileResponse(str(_STATIC_DIR / "index.html"))


@app.get("/week8-eval")
def week8_eval_page():
    return FileResponse(str(_STATIC_DIR / "week8_eval.html"))


@app.get("/api/week8/results")
def week8_results():
    """The real Week 8 before/after batch results, read fresh from disk."""
    before, after = _WEEK8_RESULTS_DIR / "before.json", _WEEK8_RESULTS_DIR / "after.json"
    if not before.exists() or not after.exists():
        raise HTTPException(404, "Week 8 result files not found on disk")
    return {
        "before": json.loads(before.read_text(encoding="utf-8")),
        "after": json.loads(after.read_text(encoding="utf-8")),
    }


@app.get("/api/status")
def status():
    return {"live_available": _has_live_key()}


@app.get("/api/reviewers")
def list_reviewers():
    return [{"id": key, **meta} for key, meta in REVIEWERS.items()]


@app.get("/api/contracts")
def list_contracts():
    return [
        {
            "id": c["id"],
            "label": c["label"],
            "note": c.get("note", ""),
            "failure_mode": c.get("failure_mode"),
            "is_injection_test": c.get("is_injection_test", False),
            "in_week8_eval": c["id"] in WEEK8_CASE_IDS,
            "expected_counts": c["expected_counts"],
            "text": c["text"].strip(),
            "recorded": [r for r in REVIEWERS if _recording_path(c["id"], r).exists()],
        }
        for c in CONTRACTS
    ]


@app.post("/api/run")
def run(req: RunRequest):
    contract = CONTRACTS_BY_ID.get(req.contract_id)
    if contract is None:
        raise HTTPException(404, f"Unknown contract_id '{req.contract_id}'")
    if req.reviewer not in REVIEWERS:
        raise HTTPException(400, f"Unknown reviewer '{req.reviewer}'")

    recording = _recording_path(contract["id"], req.reviewer)
    if req.source == "recorded":
        if not recording.exists():
            raise HTTPException(404, "No recorded run yet for this contract + reviewer. Run it live once.")
        return {**json.loads(recording.read_text(encoding="utf-8")), "source": "recorded"}

    if not _has_live_key():
        raise HTTPException(503, "GROQ_API_KEY is not set in Rag/.env")
    try:
        result = _get_reviewer(req.reviewer).run(contract["id"], contract["text"], verbose=False)
    except groq.RateLimitError as error:
        return JSONResponse(status_code=429, content={
            "detail": f"Groq rate limit reached: {str(error)[:300]}",
            "recording_available": recording.exists(),
        })

    payload = _serialize(result, req.reviewer, contract)
    _RECORDINGS_DIR.mkdir(exist_ok=True)
    recording.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("web.app:app", host="127.0.0.1", port=8010, reload=False)
