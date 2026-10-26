"""
Week 10 Task Set F: the orchestrator arm -- a LangGraph graph, not one big prompt.

    plan --+--> clause_worker ---------+--> synthesize
           +--> defined_terms_worker --+

  plan                  LLM. Splits the question into a clause sub-question and the
                        defined terms the answer turns on (validated against the
                        real definitions list -- invented terms are dropped).
  clause_worker         retrieval for the sub-question + one LLM call that extracts
                        ONLY the relevant sentences, tagged [S#]. Narrow prompt, no
                        other tools (Week 10 common mistake #4).
  defined_terms_worker  reads the Definitions article (context the app attaches,
                        Week 9's resources lesson) + one LLM call returning the
                        requested definitions verbatim. Retried once on failure.
  synthesize            the SAME LLMService.generate_answer() the Week 6 pipeline
                        uses (same prompt, citation and refusal rules), fed the
                        workers' extracts instead of whole chunks.

The two workers run in parallel (LangGraph fan-out / fan-in). Every hand-off is
logged with its payload size and the EXACT billed tokens of the LLM call it
triggered -- the input for the context re-send multiplier.

Context strategy (common mistakes #3 and #5): no hop re-sends the full corpus or
the conversation; each worker gets its sub-task plus its own evidence, and the
synthesizer gets extracts, not documents.
"""

from __future__ import annotations
import json
import operator
import re
import sys
import time
from pathlib import Path
from typing import Annotated, TypedDict

RAG_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAG_ROOT))

import src  # noqa: E402,F401  (puts agent_loops on sys.path)
from langgraph.graph import END, START, StateGraph  # noqa: E402
from llm.groq_client import groq_retry  # noqa: E402

from src.agent.tools import SectionIndex  # noqa: E402
from src.core.config import settings  # noqa: E402
from src.services.llm_service import LLMService, REFUSAL_MESSAGE  # noqa: E402
from src.services.retrieval_service import RetrievalService  # noqa: E402

PRICE_PER_MTOK = (0.15, 0.60)  # openai/gpt-oss-120b, $ per million tokens (input, output)
_TERM_RE = re.compile(r"^\s*•\s*([^:\n]+):", re.MULTILINE)
_TAG_RE = re.compile(r"\[S(\d+)\]")

PLAN_PROMPT = """You plan how to answer a question about a contract library.
Return ONLY JSON: {{"sub_question": "<what the clause search must find>", "defined_terms": [<terms>]}}
"defined_terms" = capitalised terms from this list whose exact meaning the answer depends on
(use [] if none): {terms}

Question: {question}"""

EXTRACT_PROMPT = """You are a clause-retrieval worker. From the numbered passages, copy ONLY the
sentences that help answer the sub-question, each prefixed with its tag, e.g. "[S2] <sentence>".
Copy wording exactly. If nothing is relevant, reply exactly NONE.

Sub-question: {sub_question}

{passages}"""

TERMS_PROMPT = """You are a defined-terms worker. Quote the definition of each requested term exactly
as written in the Definitions article below. Format: "<Term>: <definition>". If a term is not
defined there, write "<Term>: not defined".

Requested terms: {terms}

Definitions article:
{article}"""


class WorkerFailure(Exception):
    """Simulated HTTP 500 from a worker (requirement 4)."""


class _State(TypedDict, total=False):
    question: str
    plan: dict
    clause: dict
    terms: dict
    result: dict
    handoffs: Annotated[list, operator.add]


class Orchestrator:
    def __init__(self, retriever: RetrievalService, fail_defined_terms: bool = False):
        self.retriever = retriever
        self.llm = LLMService()
        self.fail_defined_terms = fail_defined_terms
        definitions = SectionIndex(retriever.vector_store.all_chunks()).find("Article 1")
        self.definitions_text = definitions["text"] if definitions else ""
        self.defined_terms = [t.strip() for t in _TERM_RE.findall(self.definitions_text)]

        graph = StateGraph(_State)
        graph.add_node("plan", self._plan)
        graph.add_node("clause_worker", self._clause_worker)
        graph.add_node("defined_terms_worker", self._defined_terms_worker)
        graph.add_node("synthesize", self._synthesize)
        graph.add_edge(START, "plan")
        graph.add_edge("plan", "clause_worker")
        graph.add_edge("plan", "defined_terms_worker")
        graph.add_edge(["clause_worker", "defined_terms_worker"], "synthesize")
        graph.add_edge("synthesize", END)
        self._app = graph.compile()

    # --- LLM helper ---------------------------------------------------------
    @groq_retry
    def _call(self, prompt: str, max_tokens: int = 700) -> tuple[str, dict]:
        response = self.llm.client.chat.completions.create(
            model=settings.MODEL_NAME, temperature=0.0, max_tokens=max_tokens, reasoning_effort="low",
            messages=[{"role": "user", "content": prompt}],
        )
        usage = {"input_tokens": response.usage.prompt_tokens, "output_tokens": response.usage.completion_tokens}
        return (response.choices[0].message.content or "").strip(), usage

    @staticmethod
    def _handoff(name: str, payload: str, usage: dict | None, status: str = "ok", **extra) -> dict:
        usage = usage or {"input_tokens": 0, "output_tokens": 0}
        return {"handoff": name, "payload_chars": len(payload), "status": status, **usage,
                "tokens": usage["input_tokens"] + usage["output_tokens"], **extra}

    # --- nodes -------------------------------------------------------------
    def _plan(self, state: _State) -> dict:
        prompt = PLAN_PROMPT.format(terms=", ".join(self.defined_terms), question=state["question"])
        text, usage = self._call(prompt, max_tokens=500)
        try:
            plan = json.loads(text[text.index("{"): text.rindex("}") + 1])
        except ValueError:
            plan = {}
        requested = [t for t in plan.get("defined_terms", []) if isinstance(t, str)]
        valid = [t for t in self.defined_terms if any(t.lower() == r.strip().lower() for r in requested)]
        plan = {"sub_question": plan.get("sub_question") or state["question"], "defined_terms": valid,
                "dropped_terms": [r for r in requested if r not in valid]}
        return {"plan": plan, "handoffs": [self._handoff("user -> orchestrator.plan", prompt, usage)]}

    def _clause_worker(self, state: _State) -> dict:
        sub_question = state["plan"]["sub_question"]
        hits = self.retriever.retrieve(sub_question)["hits"]
        if not hits:
            return {"clause": {"hits": [], "extract": "NONE"},
                    "handoffs": [self._handoff("orchestrator -> clause_worker", sub_question, None, status="no_hits")]}
        passages = "\n\n".join(f"[S{i}] {h['heading']} ({h['page']})\n{h['text']}" for i, h in enumerate(hits, 1))
        prompt = EXTRACT_PROMPT.format(sub_question=sub_question, passages=passages)
        extract, usage = self._call(prompt, max_tokens=900)
        return {"clause": {"hits": hits, "extract": extract},
                "handoffs": [self._handoff("orchestrator -> clause_worker", prompt, usage)]}

    def _defined_terms_worker(self, state: _State) -> dict:
        terms = state["plan"]["defined_terms"]
        if not terms:
            return {"terms": {"status": "skipped", "text": ""},
                    "handoffs": [self._handoff("orchestrator -> defined_terms_worker", "", None, status="skipped: no terms needed")]}
        prompt = TERMS_PROMPT.format(terms=", ".join(terms), article=self.definitions_text)
        handoffs = []
        for attempt in (1, 2):  # orchestrator policy: one retry, then degrade
            try:
                if self.fail_defined_terms:
                    raise WorkerFailure("HTTP 500 Internal Server Error (injected)")
                text, usage = self._call(prompt, max_tokens=700)
                handoffs.append(self._handoff("orchestrator -> defined_terms_worker", prompt, usage, attempt=attempt))
                return {"terms": {"status": "ok", "text": text, "terms": terms}, "handoffs": handoffs}
            except WorkerFailure as error:
                handoffs.append(self._handoff("orchestrator -> defined_terms_worker", prompt, None,
                                              status=f"failed: {error}", attempt=attempt))
                time.sleep(1)
        return {"terms": {"status": "failed", "text": "", "terms": terms}, "handoffs": handoffs}

    def _synthesize(self, state: _State) -> dict:
        clause, terms = state["clause"], state["terms"]
        hits = clause["hits"]
        by_tag: dict[int, list[str]] = {}
        for line in clause["extract"].splitlines():
            tags = _TAG_RE.findall(line)
            if tags:
                by_tag.setdefault(int(tags[0]), []).append(_TAG_RE.sub("", line).strip())
        # Only passages the worker found relevant go forward, as extracts (not whole chunks).
        evidence = [{**hits[n - 1], "text": " ".join(lines)} for n, lines in sorted(by_tag.items()) if 1 <= n <= len(hits)]
        if terms["status"] == "ok":
            evidence.append({"source": "defined-terms worker", "heading": "Article 1 Definitions",
                             "page": "p.4", "text": terms["text"]})
        question = state["question"]
        if terms["status"] == "failed":
            question += ("\n\n(Orchestrator note: the defined-terms lookup FAILED for: "
                         f"{', '.join(terms['terms'])}. Do not interpret those terms; say the definition "
                         "could not be checked if the answer depends on it.)")
        if not evidence:
            return {"result": {"answer": REFUSAL_MESSAGE, "refused": True, "cited": [], "invalid_citations": [],
                               "evidence": [], "usage": {"input_tokens": 0, "output_tokens": 0}},
                    "handoffs": [self._handoff("workers -> synthesizer", "", None, status="no evidence: refused")]}
        payload = "\n\n".join(f"[S{i}] {e['heading']}\n{e['text']}" for i, e in enumerate(evidence, 1)) + question
        result = self.llm.generate_answer(question, evidence)
        return {"result": {**result, "evidence": evidence},
                "handoffs": [self._handoff("workers -> synthesizer", payload, result["usage"])]}

    # --- run ---------------------------------------------------------------
    def run(self, question: str) -> dict:
        start = time.time()
        state = self._app.invoke({"question": question, "handoffs": []})
        result, handoffs = state["result"], state["handoffs"]
        evidence = result["evidence"]
        usage = {"input_tokens": sum(h["input_tokens"] for h in handoffs),
                 "output_tokens": sum(h["output_tokens"] for h in handoffs)}
        terms = state["terms"]
        return {
            "question": question,
            "answer": result["answer"],
            "refused": result["refused"],
            "sources": [evidence[n - 1] for n in result["cited"] if 1 <= n <= len(evidence)],
            # the judge grades against the FULL original passages the workers drew from
            "retrieved": state["clause"]["hits"] + ([{"source": "defined-terms worker", "heading": "Article 1 Definitions",
                                                      "page": "p.4", "text": self.definitions_text}]
                                                    if terms["status"] == "ok" else []),
            "invalid_citations": result["invalid_citations"],
            "usage": usage,
            "cost_usd": usage["input_tokens"] / 1e6 * PRICE_PER_MTOK[0] + usage["output_tokens"] / 1e6 * PRICE_PER_MTOK[1],
            "elapsed_seconds": time.time() - start,
            "handoffs": handoffs,
            "plan": state["plan"],
            "defined_terms_status": terms["status"],
            "unchecked_terms_used": _terms_used(result["answer"], terms.get("terms", [])) if terms["status"] == "failed" else [],
        }


def _terms_used(answer: str, terms: list[str]) -> list[str]:
    """Defined terms that appear in the answer although their definition was never looked up."""
    return [t for t in terms if re.search(rf"\b{re.escape(t)}\b", answer)]
