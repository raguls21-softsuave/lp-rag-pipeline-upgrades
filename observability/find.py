"""
The support-drill finder: search the request log by any slice the brief names
-- time, user, prompt version, input type, cost outlier -- plus full-text over
the question AND the answer AND the cited clause refs (the complaint usually
describes the output: "it cited the wrong clause", not what was asked).

    python -m observability.find --text termination --day Thu
    python -m observability.find --text "terminat*" --day Thu --user counsel.priya
    python -m observability.find --prompt v1 --input-type clause_lookup --cost-outlier
    python -m observability.find --superseded            # log schema v2: cited a clause already replaced
    python -m observability.find --show 3c22169b6007      # the full trace: spans, tokens, cost, context ids

Times are local. --day takes Mon..Fri (the most recent such day unless --week-ago N).
"""

from __future__ import annotations
import argparse
import json
import statistics
from datetime import datetime, timedelta

from observability import store

_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _day_window(day, weeks_ago=0):
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    target = _DAYS.index(day[:3].title())
    delta = (today.weekday() - target) % 7 or 7
    start = today - timedelta(days=delta + 7 * weeks_ago)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def search(text=None, day=None, weeks_ago=0, since=None, user=None, prompt=None, input_type=None,
           account=None, superseded=False, cost_outlier=False, exclude_users=("eval-runner",), limit=60):
    where, params = [], []
    if text:
        where.append("r.trace_id IN (SELECT trace_id FROM requests_fts WHERE requests_fts MATCH ?)")
        params.append(text)
    if day:
        lo, hi = _day_window(day, weeks_ago)
        where.append("r.ts >= ? AND r.ts < ?")
        params += [lo, hi]
    if since:
        where.append("r.ts >= ?")
        params.append(datetime.fromisoformat(since).timestamp())
    if user:
        where.append("r.user = ?")
        params.append(user)
    if prompt:
        where.append("r.prompt_version LIKE ?")
        params.append(prompt + "%")
    if input_type:
        where.append("r.input_type = ?")
        params.append(input_type)
    if account:
        where.append("r.account = ?")
        params.append(account)
    if superseded:
        where.append("r.superseded_citation = 1")
    if exclude_users:
        where.append(f"r.user NOT IN ({', '.join('?' for _ in exclude_users)})")
        params += list(exclude_users)
    sql = ("SELECT r.trace_id, r.ts, r.user, r.input_type, r.prompt_version, r.account, r.cost_usd, r.latency_ms, "
           "r.cited_refs, r.superseded_citation, r.question, r.answer FROM requests r")
    if where:
        sql += " WHERE " + " AND ".join(f"({w})" for w in where)
    sql += " ORDER BY r.ts"
    rows = store.query(sql, tuple(params))
    if cost_outlier and len(rows) > 3:
        costs = [r["cost_usd"] or 0 for r in rows]
        mean, sd = statistics.mean(costs), statistics.pstdev(costs) or 1e-12
        rows = [dict(r, cost_z=round(((r["cost_usd"] or 0) - mean) / sd, 1)) for r in rows]
        rows = [r for r in rows if r["cost_z"] >= 2]
    return rows[:limit], len(rows)


def show(trace_id):
    record = store.get_trace(trace_id)
    if record is None:
        print(f"no trace {trace_id}")
        return None
    print(json.dumps(trace_summary(record), indent=1))
    return record


def trace_summary(record):
    """What the brief asks to paste: per-span latency, tokens, cost; prompt version; context ids."""
    spans = sorted(record.get("spans", []) + record.get("server_spans", []), key=lambda s: s["start"])
    t0 = spans[0]["start"] if spans else 0
    return {
        "trace_id": record["trace_id"], "ts": record["ts_iso"], "user": record["user"], "path": record.get("path"),
        "prompt_version": record["prompt_version"], "retrieval_version": record["retrieval_version"],
        "model": record["model"], "input_type": record["input_type"], "counterparty": record["counterparty"],
        "question": record["question"], "answer": record["answer"], "cited": record["cited"],
        "retrieved_context_ids": record["context_ids"], "citation_status": record.get("citation_status"),
        "totals": {k: record[k] for k in ("input_tokens", "output_tokens", "cached_tokens", "cost_usd", "latency_ms")},
        "cost_by_stage": record.get("cost_by_stage"),
        "spans": [{"name": s["name"], "kind": s["kind"], "span_id": s["span_id"], "parent_id": s["parent_id"],
                   "offset_ms": round((s["start"] - t0) * 1000, 1), "latency_ms": s["duration_ms"], "status": s["status"],
                   "input_tokens": s["attrs"].get("gen_ai.usage.input_tokens"),
                   "output_tokens": s["attrs"].get("gen_ai.usage.output_tokens"),
                   "cached_tokens": s["attrs"].get("gen_ai.usage.cached_tokens"), "cost_usd": s["attrs"].get("cost_usd"),
                   "tool": s["attrs"].get("gen_ai.tool.name"), "process": "mcp-server" if s["kind"] == "mcp_server" else "assistant"}
                  for s in spans],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--text", help="FTS5 query over question, answer and cited refs, e.g. 'terminat*' or '\"13.2\"'")
    p.add_argument("--day", help="Mon..Fri")
    p.add_argument("--week-ago", type=int, default=0)
    p.add_argument("--since")
    p.add_argument("--user")
    p.add_argument("--prompt", help="prompt version prefix, e.g. v1 or f1")
    p.add_argument("--input-type")
    p.add_argument("--account")
    p.add_argument("--superseded", action="store_true", help="schema v2: answers citing a clause already replaced")
    p.add_argument("--cost-outlier", action="store_true", help="only requests >= 2 sd above the slice's mean cost")
    p.add_argument("--include-eval", action="store_true", help="include eval-runner traffic")
    p.add_argument("--show", help="print one trace by id (prefix ok)")
    p.add_argument("--full", action="store_true", help="print the full answer for each hit")
    a = p.parse_args()
    if a.show:
        show(a.show)
        return
    rows, total = search(a.text, a.day, a.week_ago, a.since, a.user, a.prompt, a.input_type, a.account, a.superseded,
                         a.cost_outlier, () if a.include_eval else ("eval-runner",))
    print(f"{total} matching requests" + (f" (showing {len(rows)})" if total > len(rows) else "") +
          "   [! = answer relied on a clause already superseded for that account (log schema v2); "
          "--text searches question, answer AND cited clause refs]")
    for r in rows:
        when = datetime.fromtimestamp(r["ts"]).strftime("%a %m-%d %H:%M")
        sup = {None: " ", 0: " ", 1: "!"}[r["superseded_citation"]]
        print(f"{sup} {r['trace_id'][:12]}  {when}  {r['user']:15} {r['input_type'] or '':14} {r['prompt_version'][:11]:11} "
              f"${r['cost_usd'] or 0:.5f}  cites[{(r['cited_refs'] or '')[:46]}]  {r['question'][:70]}")
        if a.full:
            print("      ANSWER:", r["answer"])


if __name__ == "__main__":
    main()
