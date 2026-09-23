"""
Week 7/8's agent-loop pattern, applied to the RAG chatbot itself.

rag_service.ask() is a FIXED sequence: one retrieval call, one generation
call, always -- the "fixed reviewer" idea from Week 7, applied to Q&A.
This module is the AGENT version of the same task: the model gets a
search_documents tool and can choose to call it more than once (e.g. the
first search misses, so it tries a different phrasing) before answering,
or answer immediately if the first search was enough -- think, search,
read results, decide, repeat, exactly like agent_loops/reviewers/agent_reviewer.py.

It does not reimplement that loop. It imports the SAME infrastructure
Week 7/8 already built and tested (GroqLLMClient, StepAndCostBudget,
Tool/ToolRegistry) and points it at the RAG chatbot's own retrieval
instead of the contract-review tools -- proof the architecture
generalizes past the domain it was first built for, not a parallel copy
of it.
"""

from __future__ import annotations
import sys
from pathlib import Path

_AGENT_LOOPS_ROOT = Path(__file__).resolve().parents[2] / "agent_loops"
if str(_AGENT_LOOPS_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_LOOPS_ROOT))

from agent_loops.llm.groq_client import GroqLLMClient  # noqa: E402
from agent_loops.policies.budget import StepAndCostBudget  # noqa: E402
from agent_loops.tools.base import Tool, ToolRegistry  # noqa: E402

from src.services.llm_service import CITATION_RE, REFUSAL_MESSAGE  # noqa: E402
from src.services.retrieval_service import RetrievalService  # noqa: E402

SYSTEM_PROMPT = f"""You are a legal contract documentation assistant. You
have one tool, search_documents(query), which searches the uploaded
contract library. Call it before answering. If the first results don't
support a full answer, call it again with a differently-worded query --
up to 2 searches total, then answer with what you have.

Rules:
1. Answer ONLY from the sources returned by search_documents. If nothing
   found supports the answer, reply exactly: "{REFUSAL_MESSAGE}"
2. Cite every fact with the [S#] tag shown next to that source. Never
   invent a tag you were not given.
3. Quote figures, limits, deductibles and deadlines exactly as they
   appear. Do not round or estimate them.
4. Be brief -- two or three sentences is usually right.
5. Never provide legal advice or predict an outcome."""


class SearchDocumentsTool(Tool):
    """Wraps the exact same RetrievalService the fixed-sequence chat
    uses -- the agent version gets the choice of calling it more than
    once, not a bigger or different index."""

    def __init__(self, retriever: RetrievalService):
        self._retriever = retriever
        self._all_hits: list[dict] = []  # accumulates across the whole run; numbering never resets

    @property
    def name(self) -> str:
        return "search_documents"

    @property
    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": (
                "Search the legal contract library for passages relevant to a query. "
                "Returns numbered source snippets [S#] -- cite these exact numbers in "
                "your final answer. Safe to call a second time with a refined query if "
                "the first results don't fully answer the question."
            ),
            "input_schema": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        }

    def execute(self, query: str) -> dict:
        result = self._retriever.retrieve(query)
        self._all_hits.extend(result["hits"])
        # Always restate the FULL accumulated list (not just this call's
        # results) so the model can cite anything found so far regardless
        # of which turn it decides to stop and answer on.
        sources = "\n\n".join(
            f"[S{i}] file: {h['source']} | section: {h['heading']} | {h['page']}\n{h['text']}"
            for i, h in enumerate(self._all_hits, start=1)
        )
        return {
            "sources": sources,
            "new_hits_this_call": len(result["hits"]),
            "total_sources_so_far": len(self._all_hits),
        }

    @property
    def all_hits(self) -> list[dict]:
        return self._all_hits


def ask_with_agent_loop(
    question: str,
    retriever: RetrievalService | None = None,
    max_steps: int = 4,
    max_cost_usd: float = 0.05,
) -> dict:
    """Same return shape as rag_service.ask() (answer/refused/sources/
    retrieved/invalid_citations/usage), plus tool_call_sequence and
    steps_taken/stopped_reason so a caller can tell this apart from the
    fixed-sequence version and see the loop actually looped.

    `retriever` should be the app's ALREADY-CONSTRUCTED shared instance
    (src.services.shared.rag_service.retriever) whenever one exists --
    Qdrant's embedded local mode allows only one client per storage
    folder per process, so building a second RetrievalService() here
    while the shared one is already open raises "Storage folder .qdrant
    is already accessed by another instance". Only construct a fresh one
    (the `or RetrievalService()` fallback) for standalone/test usage
    where no shared instance exists yet."""
    llm = GroqLLMClient()
    tool = SearchDocumentsTool(retriever or RetrievalService())
    registry = ToolRegistry([tool])
    budget = StepAndCostBudget(max_steps=max_steps, max_cost_usd=max_cost_usd)

    messages = [{"role": "user", "content": question}]
    tool_call_sequence: list[str] = []
    total_input_tokens = total_output_tokens = 0
    total_cost = 0.0
    final_text = ""
    stopped_reason = "completed"

    step = 1
    while True:
        stop, reason = budget.should_stop(step, total_cost)
        if stop:
            stopped_reason = reason
            break

        response = llm.send(messages=messages, system=SYSTEM_PROMPT, tools=registry.schemas(), max_tokens=500)
        total_input_tokens += response.usage.input_tokens
        total_output_tokens += response.usage.output_tokens
        total_cost += llm.cost_usd(response.usage.input_tokens, response.usage.output_tokens)

        if response.stop_reason != "tool_use":
            final_text = response.text
            break

        messages.append(llm.build_assistant_message(response))
        executed = []
        for call in response.tool_calls:
            output = registry.execute(call.name, call.input)
            tool_call_sequence.append(call.name)
            executed.append((call, output))
        messages.extend(llm.build_tool_results_message(executed))
        step += 1

    # Citation verification -- identical rule to llm_service.generate_answer:
    # never trust a [S#] tag without checking it's actually in range.
    cited: list[int] = []
    invalid: list[str] = []
    cleaned = final_text.replace("​", "")
    for tag in CITATION_RE.findall(cleaned):
        number = int(tag)
        if 1 <= number <= len(tool.all_hits):
            if number not in cited:
                cited.append(number)
        else:
            invalid.append(f"[S{tag}]")

    refused = REFUSAL_MESSAGE.lower() in final_text.lower() or final_text.lower().startswith("i don't know")
    cited_hits = [tool.all_hits[n - 1] for n in cited]

    return {
        "question": question,
        "answer": final_text or REFUSAL_MESSAGE,
        "refused": refused,
        "sources": cited_hits,
        "retrieved": tool.all_hits,
        "invalid_citations": invalid,
        "tool_call_sequence": tool_call_sequence,
        "steps_taken": step,
        "stopped_reason": stopped_reason,
        "usage": {"input_tokens": total_input_tokens, "output_tokens": total_output_tokens},
        "cost_usd": total_cost,
    }
