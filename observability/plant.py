"""
The squadmate's side of the support drill: plant ONE bad answer in the logs.

It copies a REAL bad answer (a real request whose answer cited the wrong
clause -- by default the termination case the eval suite caught), gives it a
new trace id, re-stamps it to a random time on the chosen weekday last week
and a random lawyer, and writes it into the log like any other request. The
spans and the MCP server's spans move with it, so the found trace is the
real trace of a real failure, just relocated.

The planted trace id is NOT printed. A sealed receipt (sha256 of the id + a
salt) is written instead, so `observability.drill found <id>` can confirm the
finder found the right one without the finder ever being able to read it.

    python -m observability.plant --planter "A. Squadmate" --source <real trace id> --day Thu
"""

from __future__ import annotations
import argparse
import hashlib
import json
import random
import secrets
from datetime import datetime, timezone

from observability import store
from observability.find import _day_window
from observability.tracing import new_id

LAWYERS = ["counsel.amara", "counsel.jonas", "counsel.priya", "counsel.hugo", "paralegal.isla"]


def seal(trace_id, salt):
    return hashlib.sha256(f"{salt}:{trace_id}".encode()).hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--planter", required=True, help="who planted it (goes in drill.md)")
    p.add_argument("--source", required=True, help="trace id of the REAL bad answer to plant")
    p.add_argument("--day", default="Thu")
    p.add_argument("--receipt", default=None)
    a = p.parse_args()
    rec = store.get_trace(a.source)
    if rec is None:
        raise SystemExit(f"no trace {a.source}")
    rng = random.SystemRandom()
    lo, hi = _day_window(a.day)
    ts = lo + rng.uniform(8.5 * 3600, 17.5 * 3600)
    shift = ts - rec["ts"]
    new = new_id(32)
    server = rec.pop("server_spans", [])
    rec.update({"trace_id": new, "ts": round(ts, 3), "ts_iso": datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds"),
                "weekday": datetime.fromtimestamp(ts).strftime("%a"), "user": rng.choice(LAWYERS), "tags": [],
                "session": None, "schema_version": 1})
    rec.pop("citation_status", None)  # planted as a pre-v2 record: the v2 field did not exist "on Thursday"
    for s in rec.get("spans", []):
        s["trace_id"], s["start"] = new, s["start"] + shift
    store.write_request(rec)
    for s in server:
        s["trace_id"], s["start"] = new, s["start"] + shift
        store.write_server_span(s)
    salt = secrets.token_hex(8)
    receipts = sorted(store.LOG_DIR.glob("plant_receipt_*.json"))
    path = a.receipt or str(store.LOG_DIR / f"plant_receipt_{len(receipts) + 1}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"sealed": seal(new, salt), "salt": salt, "planter": a.planter, "planted_at": datetime.now().isoformat(timespec="seconds"),
                   "day": a.day, "source_trace_was_real": True}, fh, indent=1)
    print(f"Planted one answer on {a.day} at a random time, as a random lawyer. Receipt: {path}")
    print("Give the finder the complaint ONLY, e.g.: \"a lawyer said it cited the wrong clause on termination, maybe Thursday\".")


if __name__ == "__main__":
    main()
