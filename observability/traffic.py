"""
Background traffic for the support drill: three weeks of what the four
lawyers and two paralegals would have asked, written into the request log so
the drill has a realistic haystack -- one bad answer among thousands, not one
among the eval runner's thirty.

Honesty line: these records are SYNTHETIC. Their questions come from
templates, their answers are the CORRECT operative clause for that account
(read from the amendment-chain resolver), and their tokens, cost and latency
are sampled from the real requests already in the log for the same path. They
are marked synthetic in logs/haystack_manifest.json -- deliberately NOT inside
the records, so a finder cannot filter them out and pretend the drill was
hard. Every real request (eval runs, demos, the planted answer) stays exactly
as the system wrote it.

    python -m observability.traffic --days 18 --per-day 110
"""

from __future__ import annotations
import argparse
import json
import random
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

from capstone.knowledge import Knowledge
from capstone.prompts import prompt_id
from observability import store
from observability.classify import input_type
from observability.tracing import new_id

USERS = [("counsel.amara", "counsel", 0.24), ("counsel.jonas", "counsel", 0.22), ("counsel.priya", "counsel", 0.2),
         ("counsel.hugo", "counsel", 0.14), ("paralegal.isla", "counsel", 0.12), ("paralegal.tara", "counsel", 0.08)]

TOPICS = {
    "13.2": ["How much notice does {n} need to give to terminate for convenience?",
             "What's the termination for convenience notice period with {n}?",
             "Can {n} walk away from the MSA early, and with how much notice?",
             "Termination notice for {n}?",
             "If we want to end the {n} agreement for convenience, how long is the notice?"],
    "13.3": ["How long does {n} get to cure a material breach before we can terminate?",
             "Can we terminate {n} immediately if they go insolvent?"],
    "11.3": ["What's the liability cap with {n}?", "What does clause 11.3 say for {n} today?",
             "Aggregate liability limit in the {n} MSA?", "How much can {n} claim from us at most?"],
    "12.3": ["Within how many days must {n} notify us of an indemnity claim?"],
    "12.1": ["Does our IP indemnity to {n} cover their Affiliates?"],
    "5.2": ["What are the payment terms with {n}?", "How many days does {n} have to pay our invoices?"],
    "14.1": ["What law governs the {n} MSA?", "Governing law and venue for {n}?"],
    "7.2": ["How long do the confidentiality obligations last with {n}?"],
    "10.1": ["What insurance do we have to carry under the {n} contract?"],
}
TOPIC_WEIGHTS = {"13.2": 0.17, "13.3": 0.05, "11.3": 0.22, "12.3": 0.07, "12.1": 0.08, "5.2": 0.12, "14.1": 0.13,
                 "7.2": 0.08, "10.1": 0.08}


def _short(name):
    for suffix in (" Pte. Ltd.", " Ltd", " Inc.", " LLC", " GmbH", " Corp."):
        if name.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _sample_profiles():
    """Token / cost / latency profiles from the REAL requests already logged, per path."""
    rows = store.query("SELECT input_tokens, output_tokens, cached_tokens, cost_usd, latency_ms, n_tool_calls "
                       "FROM requests WHERE input_tokens > 0 AND user = 'eval-runner'")
    if len(rows) < 10:
        raise SystemExit("Need at least 10 real logged requests to sample from -- run the eval suite first.")
    return rows


def answer_for(k, acct_id, clause):
    chain = k.resolve_chain(acct_id, clause)
    link = next((c for c in reversed(chain.get("chain", [])) if c["status"] == "in_force"), None)
    if not link:
        return None, []
    text = link["text"]
    snippet = text if len(text) < 230 else text[:230].rsplit(" ", 1)[0] + " ..."
    title = chain.get("clause_title") or ""
    ans = (f"Under clause {clause} ({title}) of {link['doc_title']} (effective {link['effective_date']}), the operative "
           f"text reads: \"{snippet}\" [S2].")
    cited = [{"n": 2, "doc_title": link["doc_title"], "doc_type": link["doc_type"], "clause": clause,
              "effective_date": link["effective_date"], "page": link["page"], "file": link["file"], "status": "in_force"}]
    sup = [c for c in chain.get("chain", []) if c["status"] == "superseded"]
    if sup and random.random() < 0.6:
        s = sup[-1]
        ans += f" It replaced clause {clause} of {s['doc_title']} (effective {s['effective_date']}) [S1]."
        cited.insert(0, {"n": 1, "doc_title": s["doc_title"], "doc_type": s["doc_type"], "clause": clause,
                         "effective_date": s["effective_date"], "page": s["page"], "file": s["file"], "status": "superseded"})
    return ans, cited


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=18)
    parser.add_argument("--per-day", type=int, default=110)
    parser.add_argument("--end", default=None, help="last day (YYYY-MM-DD), default yesterday")
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args()
    random.seed(args.seed)
    k = Knowledge()
    profiles = _sample_profiles()
    accounts = list(k.accounts)
    end = datetime.strptime(args.end, "%Y-%m-%d") if args.end else (datetime.now() - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=args.days - 1)
    topics, weights = zip(*TOPIC_WEIGHTS.items())
    written = []
    day = start
    while day <= end:
        if day.weekday() < 5:
            n = int(random.gauss(args.per_day, args.per_day * 0.12))
            for _ in range(max(n, 0)):
                ts = day + timedelta(hours=random.choice([8, 9, 9, 10, 10, 11, 11, 12, 13, 14, 14, 15, 15, 16, 16, 17, 18]),
                                     minutes=random.randint(0, 59), seconds=random.randint(0, 59))
                user, role, _ = random.choices(USERS, weights=[u[2] for u in USERS])[0]
                acct = random.choice(accounts)
                clause = random.choices(topics, weights=weights)[0]
                name = _short(k.accounts[acct]["counterparty"])
                question = random.choice(TOPICS[clause]).format(n=name)
                answer, cited = answer_for(k, acct, clause)
                if answer is None:
                    continue
                prof = random.choice(profiles)
                path = "agent" if random.random() < 0.72 else "fixed"
                pv = prompt_id("v1" if path == "agent" else "f1")
                trace_id = new_id(32)
                lat = max(400.0, random.gauss(prof["latency_ms"] or 2500, (prof["latency_ms"] or 2500) * 0.25))
                record = {
                    "trace_id": trace_id, "ts": ts.timestamp(), "ts_iso": datetime.fromtimestamp(ts.timestamp(), timezone.utc).isoformat(timespec="seconds"),
                    "weekday": ts.strftime("%a"), "user": user, "role": role, "session": None, "tags": [], "path": path,
                    "prompt_version": pv, "retrieval_version": "r1", "input_type": input_type(question), "account": acct,
                    "counterparty": k.accounts[acct]["counterparty"], "model": "openai/gpt-oss-120b",
                    "input_tokens": prof["input_tokens"], "output_tokens": prof["output_tokens"], "cached_tokens": prof["cached_tokens"],
                    "cost_usd": prof["cost_usd"], "latency_ms": round(lat, 1), "refused": False, "referred_to_counsel": False,
                    "guard_fired": False, "n_tool_calls": prof["n_tool_calls"], "stopped_reason": "completed",
                    "question": question, "answer": answer, "invalid_citations": [], "cited": cited,
                    "context_ids": [c["chunk_id"] for c in k.chunks if c["account"] == acct and c.get("clause") == clause][:3],
                    "tool_sequence": ["lookup_counterparty", "resolve_amendment_chain"] if path == "agent" else ["search_clauses"],
                    "schema_version": 1, "spans": [],
                }
                store.write_request(record)
                written.append(trace_id)
        day += timedelta(days=1)
    manifest = store.LOG_DIR / "haystack_manifest.json"
    old = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {"synthetic_trace_ids": []}
    old["synthetic_trace_ids"] += written
    old["note"] = ("Synthetic background traffic for the support drill (observability/traffic.py). Answers are the correct "
                   "operative clause; tokens/cost/latency sampled from real logged requests. Not used by any metric.")
    manifest.write_text(json.dumps(old), encoding="utf-8")
    print(f"wrote {len(written)} synthetic requests from {start.date()} to {end.date()} "
          f"(mean {statistics.mean(r['input_tokens'] for r in profiles):.0f} input tokens per sampled profile)")


if __name__ == "__main__":
    main()
