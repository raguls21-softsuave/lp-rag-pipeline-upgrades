from src.core.config import DATA_DIR, settings
from src.services.chunk_service import CHUNK_STRATEGIES
from src.services.document_loader import load_directory
from src.services.llm_service import LLMService, REFUSAL_MESSAGE
from src.services.retrieval_service import RetrievalService
from src.services.tracing import log_trace


class RAGService:
    """
    Service that orchestrates retrieval and generation.
    """

    def __init__(self):

        self.retriever = RetrievalService()
        self.llm = LLMService()

    def ask(self, question: str, **retrieval_options) -> dict:
        """
        Retrieve chunks, then generate an answer citing only what it
        actually used. `sources` is what the answer cited; `retrieved`
        is everything the model was shown - the two are not the same,
        and returning only the second would hide a fabricated citation.

        retrieval_options: top_k, min_score, source, mode, query_rewrite,
        hyde, rerank, mmr - passed straight through to
        RetrievalService.retrieve(), which documents what each one does
        and what it defaults to.
        """

        retrieval = self.retriever.retrieve(question, **retrieval_options)

        if not retrieval["passes_gate"]:
            outcome = {
                "question": question,
                "answer": REFUSAL_MESSAGE,
                "refused": True,
                "refused_by": "gate",
                "sources": [],
                "retrieved": retrieval["hits"],
                "retrieval": retrieval,
                "invalid_citations": [],
                "model": "(no model call)",
                "usage": {"input_tokens": 0, "output_tokens": 0},
            }
            log_trace(question, outcome)
            return outcome

        result = self.llm.generate_answer(question, retrieval["hits"])

        cited_hits = [
            retrieval["hits"][number - 1]
            for number in result["cited"]
            if 1 <= number <= len(retrieval["hits"])
        ]

        outcome = {
            "question": question,
            "answer": result["answer"],
            "refused": result["refused"],
            "refused_by": "model" if result["refused"] else None,
            "sources": cited_hits,
            "retrieved": retrieval["hits"],
            "retrieval": retrieval,
            "invalid_citations": result["invalid_citations"],
            "model": settings.MODEL_NAME,
            "usage": result["usage"],
        }
        log_trace(question, outcome)
        return outcome

    def search(self, question: str, **retrieval_options) -> dict:
        """Retrieval only, no generation. Same retrieval_options as ask()."""

        return self.retriever.retrieve(question, **retrieval_options)

    def ingest(self, strategy: str = "heading") -> dict:
        """
        Rebuild the index from everything in the data folder, using
        the named chunking strategy (see CHUNK_STRATEGIES).
        """

        if strategy not in CHUNK_STRATEGIES:
            raise ValueError(
                f"Unknown chunking strategy '{strategy}'. "
                f"Choose from: {', '.join(CHUNK_STRATEGIES)}"
            )

        documents = load_directory(DATA_DIR)

        if not documents:
            raise FileNotFoundError(
                f"No .md, .txt or .pdf files found in {DATA_DIR}"
            )

        chunks = CHUNK_STRATEGIES[strategy](documents)

        self.retriever.vector_store.rebuild_index(chunks)

        return {
            "strategy": strategy,
            "documents": len(documents),
            "words": sum(document["word_count"] for document in documents),
            "chunks": len(chunks),
            "per_document": [
                {
                    "source": document["source"],
                    "pages": len(document["pages"]),
                    "words": document["word_count"],
                    "chunks": sum(
                        1 for chunk in chunks
                        if chunk["source"] == document["source"]
                    ),
                }
                for document in documents
            ],
        }

    def chunk_count(self) -> int:

        return self.retriever.vector_store.count()
