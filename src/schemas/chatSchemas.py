from typing import Any, Literal

from pydantic import BaseModel


class ChatRequest(BaseModel):
    question: str
    mode: str | None = None
    top_k: int | None = None
    query_rewrite: bool | None = None
    hyde: bool | None = None
    rerank: bool | None = None
    mmr: bool | None = None


class AgentChatRequest(BaseModel):
    question: str


class McpChatRequest(BaseModel):
    question: str
    token: Literal["full", "scoped"] = "full"


class Source(BaseModel):
    source: str
    heading: str
    page: str


class Step(BaseModel):
    step: int
    kind: str
    tool_name: str | None = None
    tool_input: dict[str, Any] | None = None
    thought: str | None = None
    observation: dict[str, Any] | None = None
    detail: str | None = None


class ChatResponse(BaseModel):
    """Same shape for the fixed path and the agent, so the UI renders both
    step-by-step the same way."""
    answer: str
    sources: list[Source]
    path: str  # "fixed" | "agent" | "agent-mcp" | "squad" | "pre-filter"
    refused: bool = False
    steps: list[Step] = []
    tool_call_sequence: list[str] = []
    stopped_reason: str = "completed"
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
