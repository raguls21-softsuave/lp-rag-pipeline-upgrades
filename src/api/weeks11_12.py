"""
Endpoints for Week 11 (observability + the support drill) and Week 12 (the
integrated Contract Review Assistant).

Live calls: /api/capstone/ask runs the real assistant (model + MCP, costs
tokens, writes a real log line); /api/capstone/mcp/discover is a tools/list
against the contract-review server (no model, no tokens). Everything else
reads recorded files -- eval results, the request log, reports -- and does
not re-derive numbers. File access is allow-listed by name, never by path.
"""

from __future__ import annotations
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

RAG_ROOT = Path(__file__).resolve().parents[2]
CAP = RAG_ROOT / "capstone"
RESULTS = CAP / "evals" / "results"
REPORTS = CAP / "reports"
DOCS = CAP / "docs"
W11 = RAG_ROOT / "week11"
DATA = RAG_ROOT / "data_capstone"

router = APIRouter(tags=["Weeks 11-12"])


def _json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _md(folder):
    return {p.stem: p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.md"))} if folder.exists() else {}


class AskRequest(BaseModel):
    question: str
    path: str = "agent"
    prompt: str | None = None
    retrieval: str = "r3"
    role: str = "counsel"
    user: str = "counsel.web"


@router.post("/api/capstone/ask")
def capstone_ask(req: AskRequest):
    from capstone.assistant import ContractAssistant
    from capstone.prompts import PROMPTS

    if req.path not in ("agent", "fixed", "auto") or req.role not in ("counsel", "sales") or req.retrieval not in ("r1", "r2", "r3"):
        raise HTTPException(400, "path must be agent|fixed|auto, role counsel|sales, retrieval r1|r2|r3")
    prompt = req.prompt or ("f4" if req.path == "fixed" else "v1")
    # auto: the router picks the path per question; the agent half uses `prompt`, the fixed half uses f4
    if prompt not in PROMPTS or (prompt.startswith("f") != (req.path == "fixed")):
        raise HTTPException(400, "prompt must be v1|v2 for the agent, f1-f4 for the fixed path")
    if not req.question.strip() or len(req.question) > 800:
        raise HTTPException(400, "question must be 1-800 characters")
    r = ContractAssistant(prompt_version=prompt, retrieval_version=req.retrieval, path=req.path).ask(
        req.question, user=req.user[:40], role=req.role)
    r.pop("evidence", None)
    return r


@router.get("/api/capstone/accounts")
def capstone_accounts():
    manifest = _json(DATA / "manifest.json", {"documents": []})
    accounts = {}
    for d in manifest["documents"]:
        if d["account"]:
            a = accounts.setdefault(d["account"], {"account": d["account"], "counterparty": d["counterparty"], "documents": []})
            a["documents"].append({"title": d["title"], "type": d["doc_type"], "effective_date": d["effective_date"],
                                   "scanned": d["scanned"], "file": d["file"]})
    return sorted(accounts.values(), key=lambda a: a["account"])


@router.get("/capstone/doc/{name}")
def capstone_doc(name: str):
    manifest = _json(DATA / "manifest.json", {"documents": []})
    allowed = {d["file"] for d in manifest["documents"] if not d["privileged"]}
    if name not in allowed:
        raise HTTPException(404, "unknown or privileged document")
    return FileResponse(str(DATA / name), media_type="application/pdf")


@router.get("/capstone/architecture.svg")
def capstone_architecture():
    return FileResponse(str(DOCS / "architecture.svg"), media_type="image/svg+xml")


@router.get("/api/capstone/summary")
def capstone_summary():
    runs = {}
    for f in sorted(RESULTS.glob("*.json")):
        data = _json(f)
        if not isinstance(data, dict) or "rows" not in data:  # judge_check, the termination probe: not suite runs
            continue
        runs[f.stem] = {k: data.get(k) for k in ("label", "prompt", "retrieval", "judge_model", "summary", "updated", "regrades")}
    return {"runs": runs, "ocr": _json(REPORTS / "ocr_report.json"), "resolver": _json(REPORTS / "resolver_check.json"),
            "judge_check": _json(RESULTS / "judge_check.json"), "reports": _md(REPORTS), "docs": _md(DOCS),
            "manifest_counts": _counts()}


def _counts():
    manifest = _json(DATA / "manifest.json", {"documents": []})["documents"]
    from collections import Counter
    return {"documents": len(manifest), "scanned": sum(d["scanned"] for d in manifest),
            "by_type": dict(Counter(d["doc_type"] for d in manifest)),
            "accounts": len({d["account"] for d in manifest if d["account"]})}


@router.get("/api/capstone/results/{label}")
def capstone_results(label: str):
    if label not in {f.stem for f in RESULTS.glob("*.json")} or label in ("judge_check", "termination_probe"):
        raise HTTPException(404, "unknown run")
    data = _json(RESULTS / f"{label}.json")
    for row in data.get("rows", []):
        row["evidence"] = [{k: e.get(k) for k in ("doc_title", "clause", "effective_date", "status", "file", "page", "text")}
                           for e in row.get("evidence", [])]
    return data


@router.post("/api/capstone/mcp/discover")
def capstone_discover():
    import time
    from capstone.assistant import registry
    t0 = time.perf_counter()
    reg = registry("counsel")
    return {"server": "contract-review", "transport": "streamable-http", "url": "http://127.0.0.1:8790/mcp",
            "tools": reg.schemas(), "ms": round((time.perf_counter() - t0) * 1000)}


# --- Week 11 ------------------------------------------------------------------------------
@router.get("/api/week11/search")
def week11_search(text: str = "", day: str = "", user: str = "", prompt: str = "", input_type: str = "",
                  account: str = "", superseded: bool = False, cost_outlier: bool = False, include_eval: bool = False,
                  week_ago: int = 0):
    from observability.find import search
    try:
        rows, total = search(text or None, day or None, week_ago, None, user or None, prompt or None, input_type or None,
                             account or None, superseded, cost_outlier, () if include_eval else ("eval-runner",), limit=200)
    except Exception as error:  # an FTS syntax error is the user's query, not a server fault
        raise HTTPException(400, f"search failed: {error}")
    return {"total": total, "rows": rows}


@router.get("/api/week11/trace/{trace_id}")
def week11_trace(trace_id: str):
    from observability.find import trace_summary
    from observability.store import get_trace
    record = get_trace(trace_id)
    if record is None:
        raise HTTPException(404, "no such trace")
    return trace_summary(record)


@router.get("/api/week11/summary")
def week11_summary():
    from observability import store
    drills = []
    log = store.LOG_DIR / "drills.jsonl"
    if log.exists():
        drills = [json.loads(line) for line in log.open(encoding="utf-8") if line.strip()]
    stats = store.query("SELECT COUNT(*) AS n, MIN(ts) AS first, MAX(ts) AS last, SUM(cost_usd) AS cost FROM requests")[0]
    by_user = store.query("SELECT user, COUNT(*) AS n FROM requests GROUP BY user ORDER BY n DESC")
    manifest = _json(store.LOG_DIR / "haystack_manifest.json", {"synthetic_trace_ids": []})
    return {"drills": drills, "log": {**stats, "synthetic": len(manifest["synthetic_trace_ids"]), "by_user": by_user},
            "docs": _md(W11), "texts": {p.stem: p.read_text(encoding="utf-8") for p in sorted(W11.glob("*.txt"))} if W11.exists() else {},
            "eval_case": _json(W11 / "eval_case_termination_get_out.json", []),
            "files": sorted(p.name for p in W11.glob("*")) if W11.exists() else []}
