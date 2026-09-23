from pydantic import BaseModel


class ChatRequest(BaseModel):
    question: str
    mode: str | None = None
    top_k: int | None = None
    query_rewrite: bool | None = None
    hyde: bool | None = None
    rerank: bool | None = None
    mmr: bool | None = None


class Source(BaseModel):
    source: str
    heading: str
    page: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]


class AgentChatResponse(BaseModel):
    """Week 7/8's agent-loop pattern applied to chat -- same shape as
    ChatResponse plus the trace fields that prove the loop actually
    looped (or didn't need to)."""
    answer: str
    sources: list[Source]
    tool_call_sequence: list[str]
    steps_taken: int
    stopped_reason: str
    cost_usd: float
