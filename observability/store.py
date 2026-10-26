"""
Where request logs live, and how they are searched.

Source of truth: append-only JSONL, one line per request (logs/requests.jsonl)
and one line per MCP-server span (logs/mcp_server_spans.jsonl, written by the
contract-review server process). The SQLite file (logs/index.db) is derived
data: an index over those lines so the support drill can slice by time, user,
prompt version, input type and cost, and full-text search BOTH the question
and the answer (the complaint usually describes the output, not the input).
Delete index.db and run `python -m observability.store --rebuild` to recreate
it from the JSONL.

Log schema history (what each version added is the point of the Week 11
bonus -- the field whose absence made the drill slow):
  v1  question, answer, user, role, prompt/retrieval version, input type,
      counterparty, cited clause refs, retrieved context ids, tokens, cost,
      latency, spans
  v2  citation_status: for every clause the ANSWER cites, whether that text
      was in force for that account when the request ran, decided by the
      amendment-chain resolver at write time ("superseded_citation" = 1 when
      any cited clause had already been replaced)
"""

from __future__ import annotations
import argparse
import json
import sqlite3
import threading
from pathlib import Path

RAG_ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = RAG_ROOT / "logs"
REQUESTS = LOG_DIR / "requests.jsonl"
SERVER_SPANS = LOG_DIR / "mcp_server_spans.jsonl"
INDEX = LOG_DIR / "index.db"

LOG_SCHEMA_VERSION = 2

_lock = threading.Lock()

_COLUMNS = ["trace_id", "ts", "ts_iso", "weekday", "user", "role", "prompt_version", "retrieval_version",
            "input_type", "account", "counterparty", "model", "input_tokens", "output_tokens", "cached_tokens",
            "cost_usd", "latency_ms", "refused", "referred_to_counsel", "guard_fired", "n_tool_calls",
            "cited_refs", "context_ids", "question", "answer", "schema_version", "superseded_citation",
            "citation_status"]


def _connect():
    LOG_DIR.mkdir(exist_ok=True)
    db = sqlite3.connect(INDEX, timeout=15)
    db.execute(f"CREATE TABLE IF NOT EXISTS requests ({', '.join(c + (' PRIMARY KEY' if c == 'trace_id' else '') for c in _COLUMNS)})")
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS requests_fts USING fts5(trace_id UNINDEXED, question, answer, cited_refs)")
    db.execute("CREATE TABLE IF NOT EXISTS server_spans (trace_id, span_json)")
    db.execute("CREATE INDEX IF NOT EXISTS ix_ts ON requests(ts)")
    db.execute("CREATE INDEX IF NOT EXISTS ix_span_trace ON server_spans(trace_id)")
    return db


def _row(record):
    cited = record.get("cited") or []
    status = record.get("citation_status")
    values = {
        **{c: record.get(c) for c in _COLUMNS},
        "cited_refs": " ".join(f"{c.get('clause') or ''} {c.get('doc_title') or ''}".strip() for c in cited),
        "context_ids": " ".join(record.get("context_ids") or []),
        "citation_status": json.dumps(status) if status is not None else None,
        "superseded_citation": (int(any(s.get("status") == "superseded" for s in status)) if status is not None else None),
        "refused": int(bool(record.get("refused"))),
        "referred_to_counsel": int(bool(record.get("referred_to_counsel"))),
        "guard_fired": int(bool(record.get("guard_fired"))),
    }
    return [values[c] for c in _COLUMNS]


def _index(db, record):
    db.execute(f"INSERT OR REPLACE INTO requests VALUES ({', '.join('?' for _ in _COLUMNS)})", _row(record))
    db.execute("DELETE FROM requests_fts WHERE trace_id = ?", (record["trace_id"],))
    db.execute("INSERT INTO requests_fts VALUES (?, ?, ?, ?)",
               (record["trace_id"], record.get("question") or "", record.get("answer") or "", _row(record)[_COLUMNS.index("cited_refs")]))


def write_request(record):
    with _lock:
        LOG_DIR.mkdir(exist_ok=True)
        with REQUESTS.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        db = _connect()
        try:
            _index(db, record)
            db.commit()
        finally:
            db.close()


def write_server_span(span):
    """Called from the MCP server process; SQLite's own file lock serialises writers."""
    LOG_DIR.mkdir(exist_ok=True)
    with _lock:
        with SERVER_SPANS.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(span) + "\n")
        db = _connect()
        try:
            db.execute("INSERT INTO server_spans VALUES (?, ?)", (span["trace_id"], json.dumps(span)))
            db.commit()
        finally:
            db.close()


def get_trace(trace_id):
    """The request record with the MCP server's spans for the same trace id merged in."""
    db = _connect()
    try:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT * FROM requests WHERE trace_id = ? OR trace_id LIKE ?", (trace_id, trace_id + "%")).fetchall()
        if not rows:
            # an external MCP client's trace: no assistant record, only the server's own spans
            spans = [json.loads(r["span_json"]) for r in db.execute(
                "SELECT span_json FROM server_spans WHERE trace_id = ? OR trace_id LIKE ?", (trace_id, trace_id + "%"))]
            if not spans:
                return None
            first = min(spans, key=lambda s: s["start"])
            return {"trace_id": first["trace_id"], "ts_iso": None, "user": first["attrs"].get("mcp.client"), "path": "external MCP client",
                    "prompt_version": None, "retrieval_version": None, "model": None, "input_type": None, "counterparty": None,
                    "question": None, "answer": None, "cited": [], "context_ids": [], "citation_status": None,
                    "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "cost_usd": 0, "latency_ms": None,
                    "spans": [], "server_spans": spans}
        full_id = rows[0]["trace_id"]
        server = [json.loads(r["span_json"]) for r in db.execute("SELECT span_json FROM server_spans WHERE trace_id = ?", (full_id,))]
    finally:
        db.close()
    record = None
    with REQUESTS.open(encoding="utf-8") as fh:
        for line in fh:
            if full_id in line:
                candidate = json.loads(line)
                if candidate["trace_id"] == full_id:
                    record = candidate
    if record is None:
        return None
    if record.get("citation_status") is None and rows[0]["citation_status"]:
        record["citation_status"] = json.loads(rows[0]["citation_status"])  # schema v2 backfill (index-side)
    record["server_spans"] = server
    return record


def query(sql, params=()):
    db = _connect()
    try:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(sql, params).fetchall()]
    finally:
        db.close()


def rebuild():
    if INDEX.exists():
        INDEX.unlink()
    db = _connect()
    n = s = 0
    try:
        if REQUESTS.exists():
            for line in REQUESTS.open(encoding="utf-8"):
                if line.strip():
                    _index(db, json.loads(line))
                    n += 1
        backfill = LOG_DIR / "citation_status_backfill.jsonl"
        if backfill.exists():  # schema v2 statuses computed after the fact (observability/backfill.py)
            for line in backfill.open(encoding="utf-8"):
                b = json.loads(line)
                flag = int(any(x["status"] == "superseded" for x in b["citation_status"]))
                db.execute("UPDATE requests SET citation_status = ?, superseded_citation = ? WHERE trace_id = ?",
                           (json.dumps(b["citation_status"]), flag, b["trace_id"]))
        if SERVER_SPANS.exists():
            for line in SERVER_SPANS.open(encoding="utf-8"):
                if line.strip():
                    span = json.loads(line)
                    db.execute("INSERT INTO server_spans VALUES (?, ?)", (span["trace_id"], line.strip()))
                    s += 1
        db.commit()
    finally:
        db.close()
    return n, s


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild", action="store_true")
    if parser.parse_args().rebuild:
        print("indexed %d requests, %d server spans" % rebuild())
