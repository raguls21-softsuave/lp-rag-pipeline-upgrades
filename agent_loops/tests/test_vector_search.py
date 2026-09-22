from tools.vector_search import VectorIndex

DOCS = [
    {"id": "insurance", "clause_text": "Vendor shall maintain insurance coverage of at least $2,000,000 per occurrence."},
    {"id": "assignment", "clause_text": "Either party may assign this Agreement without the other's consent."},
    {"id": "arbitration", "clause_text": "Disputes shall be resolved by binding arbitration in a single arbitrator's discretion."},
]


def test_ranks_the_most_similar_document_first():
    index = VectorIndex(DOCS, text_field="clause_text")
    results = index.search("Vendor must carry insurance of $2,000,000 per occurrence", top_k=1)
    assert results[0].document["id"] == "insurance"
    assert results[0].score > 0


def test_unrelated_query_scores_low_against_everything():
    index = VectorIndex(DOCS, text_field="clause_text")
    results = index.search("photosynthesis and chlorophyll in plant cells", top_k=1)
    assert results[0].score < 0.1


def test_top_k_respects_requested_count():
    index = VectorIndex(DOCS, text_field="clause_text")
    results = index.search("insurance assignment arbitration", top_k=2)
    assert len(results) == 2
