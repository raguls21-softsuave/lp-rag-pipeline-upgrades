"""
Week 5 - collect traces.

Runs every question in dataset.json through the real RAG pipeline and
saves a complete trace for each one: the question, what was retrieved,
and what the model answered. A trace has enough detail to replay the
answer later without re-running anything.

    python evals/collect_traces.py
"""

import json
from pathlib import Path

from src.services.shared import rag_service

EVALS_DIR = Path(__file__).parent
DATASET_PATH = EVALS_DIR / "dataset.json"
TRACES_PATH = EVALS_DIR / "traces.json"


def build_trace(case: dict) -> dict:

    result = rag_service.ask(case["question"])

    return {
        "id": case["id"],
        "question": case["question"],
        "retrieved": [
            {
                "source": hit["source"],
                "heading": hit["heading"],
                "page": hit["page"],
                "score": round(hit["score"], 3),
            }
            for hit in result["retrieved"]
        ],
        "gate_score": round(result["retrieval"]["gate_score"], 3),
        "passes_gate": result["retrieval"]["passes_gate"],
        "answer": result["answer"],
        "refused": result["refused"],
        "refused_by": result["refused_by"],
        "cited_sources": [
            {"source": hit["source"], "heading": hit["heading"], "page": hit["page"]}
            for hit in result["sources"]
        ],
        "invalid_citations": result["invalid_citations"],
        "model": result["model"],
    }


def main() -> int:

    if rag_service.chunk_count() == 0:
        print("The index is empty. Run: python ingest.py")
        return 1

    cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))

    traces = []
    for case in cases:
        print(f"[{case['id']}] {case['question']}")
        traces.append(build_trace(case))

    TRACES_PATH.write_text(json.dumps(traces, indent=2), encoding="utf-8")
    print(f"\nSaved {len(traces)} traces to {TRACES_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
