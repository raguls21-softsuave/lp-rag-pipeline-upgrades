"""
Log schema v2 backfill: compute citation_status for every request logged
before the field existed, so the field that closed the drill gap also covers
last Thursday's traffic, not just requests from today on.

The JSONL log stays append-only and untouched; the computed statuses go to
logs/citation_status_backfill.jsonl and into the index (store.rebuild()
re-applies them), so the backfill is reproducible and reversible.

    python -m observability.backfill
"""

from __future__ import annotations
import json

from capstone.assistant import citation_status
from observability import store

BACKFILL = store.LOG_DIR / "citation_status_backfill.jsonl"


def main():
    if BACKFILL.exists():
        BACKFILL.unlink()
    done = 0
    superseded = 0
    db = store._connect()
    try:
        with BACKFILL.open("a", encoding="utf-8") as out:
            for line in store.REQUESTS.open(encoding="utf-8"):
                rec = json.loads(line)
                # recompute for every record, including ones written with an earlier v2 that read
                # only [S#] citations: the text-reference rule must apply to all of them
                status = citation_status(rec.get("account"), rec.get("cited") or [], rec["ts"], rec.get("answer"))
                flag = int(any(s["status"] == "superseded" for s in status))
                db.execute("UPDATE requests SET citation_status = ?, superseded_citation = ? WHERE trace_id = ?",
                           (json.dumps(status), flag, rec["trace_id"]))
                out.write(json.dumps({"trace_id": rec["trace_id"], "citation_status": status}) + "\n")
                done += 1
                superseded += flag
        db.commit()
    finally:
        db.close()
    print(f"backfilled citation_status on {done} requests; {superseded} cite a clause that was already superseded")


if __name__ == "__main__":
    main()
