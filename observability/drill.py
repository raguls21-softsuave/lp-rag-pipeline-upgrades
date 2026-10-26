"""
The drill clock. The finder starts it when they hear the complaint and stops
it with the trace id they believe is the planted one; the sealed receipt says
whether they are right. Every run is appended to logs/drills.jsonl, which is
what drill.md quotes (mm:ss, the slice that found it, who timed it).

    python -m observability.drill start --finder "B. Finder" --timer "A. Squadmate" --receipt logs/plant_receipt_1.json
    python -m observability.drill found 4f1c2a9e0b77 --slice "time (Thu) + answer text 'terminat*'"
"""

from __future__ import annotations
import argparse
import json
import time
from datetime import datetime

from observability import store
from observability.plant import seal

STATE = store.LOG_DIR / "drill_clock.json"
LOG = store.LOG_DIR / "drills.jsonl"


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("--finder", required=True)
    s.add_argument("--timer", required=True, help="the squadmate holding the clock")
    s.add_argument("--receipt", required=True)
    s.add_argument("--complaint", default="a lawyer said it cited the wrong clause on termination, maybe Thursday")
    f = sub.add_parser("found")
    f.add_argument("trace_id")
    f.add_argument("--slice", required=True, help="which slice found it: time / user / prompt version / input type / cost outlier (+ text)")
    f.add_argument("--note", default="")
    a = p.parse_args()
    if a.cmd == "start":
        STATE.write_text(json.dumps({"start": time.time(), "finder": a.finder, "timer": a.timer, "receipt": a.receipt,
                                     "complaint": a.complaint}), encoding="utf-8")
        print(f"clock started {datetime.now():%H:%M:%S}. Complaint: \"{a.complaint}\"")
        return
    state = json.loads(STATE.read_text(encoding="utf-8"))
    elapsed = time.time() - state["start"]
    receipt = json.loads(open(state["receipt"], encoding="utf-8").read())
    rows = store.query("SELECT trace_id FROM requests WHERE trace_id LIKE ?", (a.trace_id + "%",))
    full = rows[0]["trace_id"] if len(rows) == 1 else a.trace_id
    correct = seal(full, receipt["salt"]) == receipt["sealed"]
    mmss = f"{int(elapsed // 60):02d}:{int(elapsed % 60):02d}"
    entry = {"finished": datetime.now().isoformat(timespec="seconds"), "time_to_find": mmss, "seconds": round(elapsed, 1),
             "correct": correct, "trace_id": full, "slice": a.slice, "finder": state["finder"], "timer": state["timer"],
             "planter": receipt["planter"], "receipt": state["receipt"], "complaint": state["complaint"], "note": a.note,
             "under_5_minutes": elapsed < 300}
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    STATE.unlink()
    print(f"time to find {mmss} -- {'CORRECT, that is the planted answer' if correct else 'NOT the planted answer'}")


if __name__ == "__main__":
    main()
