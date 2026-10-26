"""
Unified entry point for the whole Rag project -- one process, one port,
every week's functionality reachable from a single landing page.

Ties together three previously-separate pieces:
  - Weeks 1-4: the RAG chat service (src/api/*, src/static/index.html).
    Its routers are included directly, unmodified, at their existing
    /api/v1/... prefixes -- so its frontend JS (which calls those
    absolute paths) keeps working exactly as it did standalone.
  - Weeks 5-6: the evals/error-analysis reports (evals/*.md, evals/results/*.json).
    These had no UI before this file -- a small read-only dashboard is
    added here (new /api/evals/* endpoints + portal/evals.html).
  - Weeks 7-8: the agent-loop showcase (agent_loops/web/app.py). Mounted
    as a real ASGI sub-application at /agent-loops -- its own routes,
    static files, and demo/live-mode logic are untouched; only its
    frontend's fetch() calls were changed from absolute to relative paths
    so they still resolve correctly once served under a prefix.

Run from the Rag/ directory:
    python -m uvicorn app:app --reload --port 8000
Then open http://127.0.0.1:8000
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from src.api.chat import router as chat_router
from src.api.ingest import router as ingest_router
from src.api.diagnostics import router as diagnostics_router
from src.api.weeks9_10 import router as weeks9_10_router
from src.api.weeks11_12 import router as weeks11_12_router
from agent_loops.web.app import app as agent_loops_app

PROJECT_ROOT = Path(__file__).resolve().parent
PORTAL_DIR = PROJECT_ROOT / "portal"
SRC_STATIC_DIR = PROJECT_ROOT / "src" / "static"
EVALS_DIR = PROJECT_ROOT / "evals"

app = FastAPI(title="Legal Contracts Platform -- Weeks 1-12")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Weeks 1-4: RAG chat service --------------------------------------
# Routers are already prefixed with /api/v1/... internally, so including
# them here (instead of re-mounting the whole src app) keeps the existing
# frontend's absolute fetch("/api/v1/...") calls working unchanged.
app.include_router(chat_router)
app.include_router(ingest_router)
app.include_router(diagnostics_router)
app.include_router(weeks9_10_router)
app.include_router(weeks11_12_router)


@app.get("/chat")
def chat_page():
    return FileResponse(str(SRC_STATIC_DIR / "index.html"))


# --- Weeks 5-6: evals / error-analysis dashboard -----------------------
_EVAL_REPORTS = {
    "error_analysis": ("Error Analysis (Week 5)", EVALS_DIR / "error_analysis.md"),
    "judge_validation": ("Judge Validation (Week 6)", EVALS_DIR / "judge_validation.md"),
    "results_summary": ("Results Summary (Week 6)", EVALS_DIR / "results_summary.md"),
}


@app.get("/evals")
def evals_page():
    return FileResponse(str(PORTAL_DIR / "evals.html"))


@app.get("/api/evals/reports")
def list_eval_reports():
    return [
        {"id": key, "title": title, "available": path.exists()}
        for key, (title, path) in _EVAL_REPORTS.items()
    ]


@app.get("/api/evals/reports/{report_id}")
def get_eval_report(report_id: str):
    entry = _EVAL_REPORTS.get(report_id)
    if entry is None:
        raise HTTPException(404, f"Unknown report '{report_id}'")
    title, path = entry
    if not path.exists():
        raise HTTPException(404, f"Report file not found: {path.name}")
    return JSONResponse({"id": report_id, "title": title, "markdown": path.read_text(encoding="utf-8")})


@app.get("/api/evals/results")
def get_eval_results():
    """Every JSON result file under evals/results/, keyed by filename --
    each holds the {"summary": {...per problem_type...}, "rows": [...]}
    shape run_evals.py writes."""
    import json

    results_dir = EVALS_DIR / "results"
    if not results_dir.exists():
        return {}
    out = {}
    for f in sorted(results_dir.glob("*.json")):
        out[f.stem] = json.loads(f.read_text(encoding="utf-8"))
    return out


@app.get("/week9")
def week9_page():
    return FileResponse(str(PORTAL_DIR / "week9.html"))


@app.get("/week10")
def week10_page():
    return FileResponse(str(PORTAL_DIR / "week10.html"))


@app.get("/week11")
def week11_page():
    return FileResponse(str(PORTAL_DIR / "week11.html"))


@app.get("/week12")
def week12_page():
    return FileResponse(str(PORTAL_DIR / "week12.html"))


@app.get("/evidence")
def evidence_page():
    return FileResponse(str(PORTAL_DIR / "evidence.html"))


@app.get("/api/evals/agent-scenarios")
def get_agent_scenarios():
    """The chat scenario eval (evals/run_agent_scenarios.py): every arm's
    graded rows, read fresh from disk."""
    import json

    from evals.agent_scenarios import SCENARIOS

    results_dir = EVALS_DIR / "agent_results"
    arms = {}
    for arm in ("fixed", "v1", "agent"):
        path = results_dir / f"{arm}.json"
        if path.exists():
            arms[arm] = json.loads(path.read_text(encoding="utf-8"))
    return {
        "scenarios": [
            {"id": s.id, "category": s.category, "question": s.question, "needed_steps": s.needed_steps,
             "expects": s.expects, "required_evidence": s.required_evidence}
            for s in SCENARIOS
        ],
        "arms": arms,
    }


# --- Weeks 7-8: agent-loop showcase -------------------------------------
# Mounted as a real sub-application -- its own routes, static mount, and
# demo/live logic run completely unmodified underneath this prefix.
app.mount("/agent-loops", agent_loops_app)


# --- Landing page --------------------------------------------------------
@app.get("/")
def landing_page():
    return FileResponse(str(PORTAL_DIR / "index.html"))


@app.get("/api/platform-status")
def platform_status():
    import os

    return {
        "rag_ingested": (PROJECT_ROOT / ".qdrant").exists(),
        "evals_available": all(p.exists() for _, p in _EVAL_REPORTS.values()),
        "agent_loops_live": bool(os.environ.get("GROQ_API_KEY")),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=False)
