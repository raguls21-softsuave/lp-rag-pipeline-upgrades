import re

from fastapi import APIRouter, HTTPException

from src.schemas.chatSchemas import ChatRequest, ChatResponse, AgentChatResponse
from src.services.shared import rag_service
from src.services.rag_agent_service import ask_with_agent_loop

router = APIRouter(
    prefix="/api/v1/chat",
    tags=["Chat"]
)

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
    r"dispute|assignment|force majeure|non[- ]disclosure)\b",
    re.IGNORECASE,
)

GREETING_MESSAGE = (
    "Hello! I’m your legal contracts assistant. Ask me about a clause, "
    "obligation, deadline, party, or other detail in the uploaded contracts."
)
THANKS_MESSAGE = "You’re welcome. Ask me anything about the uploaded contracts."
CAPABILITIES_MESSAGE = (
    "I can search your uploaded PDF, Markdown, and text contracts, answer only "
    "from those documents, and show the file, section, and page supporting each answer."
)
OUT_OF_SCOPE_MESSAGE = (
    "I’m here to help with the uploaded legal contracts. I can’t help with "
    "unrelated general questions, but you can ask about a clause, obligation, "
    "deadline, party, or term in the documents."
)


def _conversation_response(question: str) -> str | None:
    """Handle simple conversation before retrieval wastes an embedding/model call."""
    if GREETING_RE.fullmatch(question):
        return GREETING_MESSAGE
    if THANKS_RE.fullmatch(question):
        return THANKS_MESSAGE
    if CAPABILITIES_RE.search(question) and not CONTRACT_TERMS_RE.search(question):
        return CAPABILITIES_MESSAGE
    return None


def _looks_unrelated(question: str) -> bool:
    """Reject obvious non-contract prompts; semantic retrieval handles the rest."""
    unrelated_markers = (
        "weather", "recipe", "sports", "football", "movie", "song",
        "joke", "homework", "programming", "python code", "translate",
        "stock price", "news", "medical advice", "diagnose",
    )
    lowered = question.casefold()
    return any(marker in lowered for marker in unrelated_markers) and not CONTRACT_TERMS_RE.search(question)


def require_index():

    if rag_service.chunk_count() == 0:
        raise HTTPException(
            status_code=503,
            detail="The index is empty. POST /api/v1/ingest first."
        )


@router.post("/", response_model=ChatResponse)
async def chat(request: ChatRequest):

    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Please enter a question.")
    if len(question) > 2000:
        raise HTTPException(status_code=422, detail="Questions must be 2,000 characters or fewer.")

    conversational = _conversation_response(question)
    if conversational:
        return {"answer": conversational, "sources": []}
    if _looks_unrelated(question):
        return {"answer": OUT_OF_SCOPE_MESSAGE, "sources": []}

    require_index()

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

    return {
        "answer": result["answer"],
        "sources": [
            {
                "source": hit["source"],
                "heading": hit["heading"],
                "page": hit["page"],
            }
            for hit in result["sources"]
        ],
    }


@router.post("/agent", response_model=AgentChatResponse)
async def chat_agent(request: ChatRequest):
    """Week 7/8's agent loop, applied to this same chatbot: the model may
    search more than once before answering, instead of always exactly
    one retrieve-then-generate call. See src/services/rag_agent_service.py."""

    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Please enter a question.")
    if len(question) > 2000:
        raise HTTPException(status_code=422, detail="Questions must be 2,000 characters or fewer.")

    require_index()

    result = ask_with_agent_loop(question, retriever=rag_service.retriever)

    return {
        "answer": result["answer"],
        "sources": [
            {"source": hit["source"], "heading": hit["heading"], "page": hit["page"]}
            for hit in result["sources"]
        ],
        "tool_call_sequence": result["tool_call_sequence"],
        "steps_taken": result["steps_taken"],
        "stopped_reason": result["stopped_reason"],
        "cost_usd": round(result["cost_usd"], 5),
    }
