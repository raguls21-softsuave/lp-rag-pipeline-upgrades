"""
Week 10 Task Set F, requirement 1: the SAME 10 Week-6 eval cases for both
arms -- no new cases written. `evals/dataset.json` has 20 cases across 4
problem types; this file selects a fixed 10-case subset, stratified so
every problem type from Week 6 is still represented (not just the easy
ones), and the selection is deterministic (first N per type in file
order) so it never has to be re-decided or tuned per run.
"""

from __future__ import annotations
import json
from pathlib import Path

RAG_ROOT = Path(__file__).resolve().parents[2]  # agent_loops/week10 -> agent_loops -> Rag
DATASET_PATH = RAG_ROOT / "evals" / "dataset.json"

# How many of each problem_type to take, in the order they appear in
# dataset.json, for a stratified 10-case subset of the real 20-case set.
_QUOTA = {
    "broken_citation_format": 4,
    "baseline_ok": 4,
    "annex_chunk_swallowed": 1,
    "over_broad_refusal": 1,
}
assert sum(_QUOTA.values()) == 10


def select_cases() -> list[dict]:
    all_cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    taken: dict[str, int] = {}
    selected = []
    for case in all_cases:
        ptype = case.get("problem_type", "uncategorized")
        if taken.get(ptype, 0) < _QUOTA.get(ptype, 0):
            selected.append(case)
            taken[ptype] = taken.get(ptype, 0) + 1
    assert len(selected) == 10, f"expected 10 cases, got {len(selected)} (taken={taken})"
    return selected


if __name__ == "__main__":
    for c in select_cases():
        print(c["id"], c["problem_type"], "-", c["question"])
