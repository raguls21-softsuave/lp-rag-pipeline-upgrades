import re

from fastapi import APIRouter, HTTPException
from groq import RateLimitError

from src.agent.chat_agent import build_chat_agent, fixed_path_steps
from src.schemas.chatSchemas import AgentChatRequest, ChatRequest, ChatResponse, McpChatRequest
from src.services.shared import rag_service

router = APIRouter(
    prefix="/api/v1/chat",
    tags=["Chat"]
)

# Groq's published price for openai/gpt-oss-120b, per million tokens (input, output).
_PRICE_PER_MTOK = (0.15, 0.60)

GREETING_RE = re.compile(
    r"^(?:hi|hello|hey|hiya|good morning|good afternoon|good evening)"
    r"(?:[!,. ]*(?:there|cw|assistant))?[!. ]*$",
    re.IGNORECASE,
)
THANKS_RE = re.compile(r"^(?:thanks|thank you|thx|ok thanks|great thanks)[!. ]*$", re.IGNORECASE)
CAPABILITIES_RE = re.compile(
    r"\b(?:what can you do|how can you help|help me|capabilities|features|"
    r"who are you|what are you)\b",
    re.IGNORECASE,
)
CONTRACT_TERMS_RE = re.compile(
    r"\b(?:agreement|contract|clause|party|parties|term|termination|"
    r"confidential|indemnif|liabilit|warrant|obligation|breach|notice|"
    r"payment|fee|renew|expire|governing law|jurisdiction|schedule|"
    r"appendix|exhibit|amendment|effective date|intellectual property|"
    r"dispute|assignment|force majeure|non[- ]disclosure|supplier|article|annex)\b",
    re.IGNORECASE,
)

GREETING_MESSAGE = (
    "Hello! I'm your legal contracts assistant. Ask me about a clause, "
    "obligation, deadline, party, or other detail in the uploaded contracts."
)
THANKS_MESSAGE = "You're welcome. Ask me anything about the uploaded contracts."
CAPABILITIES_MESSAGE = (
    "I can search your uploaded PDF, Markdown, and text contracts, answer only "
    "from those documents, and show the file, section, and page supporting each answer."
)
OUT_OF_SCOPE_MESSAGE = (
    "I'm here to help with the uploaded legal contracts. I can't help with "
    "unrelated general questions, but you can ask about a clause, obligation, "
    "deadline, party, or term in the documents."
)


def _pre_filter(question: str) -> str | None:
    """Answer small talk and obvious off-topic prompts before any model or
    retrieval call is spent on them. Applies to BOTH paths."""
    if GREETING_RE.fullmatch(question):
        return GREETING_MESSAGE
    if THANKS_RE.fullmatch(question):
        return THANKS_MESSAGE
    if CAPABILITIES_RE.search(question) and not CONTRACT_TERMS_RE.search(question):
        return CAPABILITIES_MESSAGE
    unrelated_markers = (
        "weather", "recipe", "sports", "football", "movie", "song",
        "joke", "homework", "programming", "python code", "translate",
        "stock price", "news", "medical advice", "diagnose",
    )
    lowered = question.casefold()
    if any(marker in lowered for marker in unrelated_markers) and not CONTRACT_TERMS_RE.search(question):
        return OUT_OF_SCOPE_MESSAGE
    return None


def _validated(question: str) -> str:
    question = question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Please enter a question.")
    if len(question) > 2000:
        raise HTTPException(status_code=422, detail="Questions must be 2,000 characters or fewer.")
    return question


def _require_index():
    if rag_service.chunk_count() == 0:
        raise HTTPException(status_code=503, detail="The index is empty. POST /api/v1/ingest first.")


def _pre_filter_response(message: str) -> dict:
    return {
        "answer": message, "sources": [], "path": "pre-filter",
        "steps": [{"step": 1, "kind": "pre_filter", "thought": "Small talk / off-topic rule matched: "
                   "answered without any retrieval or model call.", "detail": message}],
    }


def _sources(hits: list[dict]) -> list[dict]:
    return [{"source": h["source"], "heading": h["heading"], "page": h["page"]} for h in hits]


def _rate_limited(error: RateLimitError) -> HTTPException:
    return HTTPException(status_code=429, detail=f"Groq rate limit reached -- {str(error)[:240]}")


@router.post("/", response_model=ChatResponse)
async def chat(request: ChatRequest):
    """The FIXED path: retrieve -> gate -> one generation -> verify citations."""
    question = _validated(request.question)
    if (message := _pre_filter(question)) is not None:
        return _pre_filter_response(message)
    _require_index()

    try:
        result = rag_service.ask(
            question,
            top_k=request.top_k,
            mode=request.mode,
            query_rewrite=request.query_rewrite,
            hyde=request.hyde,
            rerank=request.rerank,
            mmr=request.mmr,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    except RateLimitError as error:
        raise _rate_limited(error)

    usage = result["usage"]
    steps = fixed_path_steps(result)
    return {
        "answer": result["answer"],
        "sources": _sources(result["sources"]),
        "path": "fixed",
        "refused": result["refused"],
        "steps": steps,
        "tool_call_sequence": [s["tool_name"] for s in steps if s["tool_name"]],
        "cost_usd": round(usage["input_tokens"] / 1e6 * _PRICE_PER_MTOK[0] + usage["output_tokens"] / 1e6 * _PRICE_PER_MTOK[1], 5),
        "input_tokens": usage["input_tokens"],
        "output_tokens": usage["output_tokens"],
    }


@router.post("/agent", response_model=ChatResponse)
async def chat_agent(request: AgentChatRequest):
    """The AGENT path: a LangGraph agent chooses its own tool calls (see src/agent/)."""
    question = _validated(request.question)
    if (message := _pre_filter(question)) is not None:
        return _pre_filter_response(message)
    _require_index()

    try:
        result = build_chat_agent(rag_service.retriever).ask(question)
    except RateLimitError as error:
        raise _rate_limited(error)

    return {
        "answer": result["answer"],
        "sources": _sources(result["sources"]),
        "path": "agent",
        "refused": result["refused"],
        "steps": result["steps"],
        "tool_call_sequence": result["tool_call_sequence"],
        "stopped_reason": result["stopped_reason"],
        "cost_usd": round(result["cost_usd"], 5),
        "input_tokens": result["usage"]["input_tokens"],
        "output_tokens": result["usage"]["output_tokens"],
    }


def _agent_response(result: dict, path: str) -> dict:
    return {
        "answer": result["answer"],
        "sources": _sources(result["sources"]),
        "path": path,
        "refused": result["refused"],
        "steps": result["steps"],
        "tool_call_sequence": result["tool_call_sequence"],
        "stopped_reason": result["stopped_reason"],
        "cost_usd": round(result["cost_usd"], 5),
        "input_tokens": result["usage"]["input_tokens"],
        "output_tokens": result["usage"]["output_tokens"],
    }


@router.post("/agent-mcp", response_model=ChatResponse)
async def chat_agent_mcp(request: McpChatRequest):
    """Week 9 in the chat: the same agent, plus the contract-repository tools it
    DISCOVERS over the MCP gateway. `token` picks the gateway access: "full", or
    "scoped" (amendment chain denied -- the denial reaches the model as a
    recoverable message and is audited)."""
    question = _validated(request.question)
    if (message := _pre_filter(question)) is not None:
        return _pre_filter_response(message)
    _require_index()
    try:
        result = build_chat_agent(rag_service.retriever, mcp_token=request.token).ask(question)
    except RateLimitError as error:
        raise _rate_limited(error)
    return _agent_response(result, "agent-mcp")


_squad = None


def _squad_steps(out: dict) -> list[dict]:
    plan = out["plan"]
    steps = []
    for n, h in enumerate(out["handoffs"], start=1):
        name = h["handoff"]
        thought = ""
        if name.endswith("plan"):
            thought = f"Plan: sub-question = {plan['sub_question']!r}; defined terms = {plan['defined_terms'] or 'none'}"
        elif "clause_worker" in name or "defined_terms_worker" in name:
            thought = "Runs in parallel with the other worker; gets only its own narrow task and evidence."
        steps.append({
            "step": n, "kind": "handoff", "tool_name": name,
            "tool_input": {"payload_chars": h["payload_chars"], **({"attempt": h["attempt"]} if "attempt" in h else {})},
            "thought": thought,
            "observation": {"tokens": h["tokens"], "input_tokens": h["input_tokens"],
                            "output_tokens": h["output_tokens"], "status": h["status"]},
        })
    steps.append({"step": len(steps) + 1, "kind": "final_answer", "tool_name": None, "tool_input": None, "thought": "",
                  "observation": {"defined_terms": out["defined_terms_status"],
                                  "unchecked_terms_used": out["unchecked_terms_used"]},
                  "detail": out["answer"]})
    return steps


@router.post("/squad", response_model=ChatResponse)
async def chat_squad(request: AgentChatRequest):
    """Week 10 in the chat: the orchestrator -- plan, then a clause worker and a
    defined-terms worker in parallel, then synthesis. Every hand-off is a step
    with its exact billed tokens."""
    global _squad
    question = _validated(request.question)
    if (message := _pre_filter(question)) is not None:
        return _pre_filter_response(message)
    _require_index()
    if _squad is None:
        from agent_loops.week10.orchestrator import Orchestrator
        _squad = Orchestrator(rag_service.retriever)
    try:
        out = _squad.run(question)
    except RateLimitError as error:
        raise _rate_limited(error)
    return {
        "answer": out["answer"],
        "sources": _sources(out["sources"]),
        "path": "squad",
        "refused": out["refused"],
        "steps": _squad_steps(out),
        "tool_call_sequence": [h["handoff"] for h in out["handoffs"]],
        "cost_usd": round(out["cost_usd"], 5),
        "input_tokens": out["usage"]["input_tokens"],
        "output_tokens": out["usage"]["output_tokens"],
    }
