"""
Domain layer: plain data structures with no dependency on the LLM SDK,
tool implementations, or any framework. Every other layer depends on
this one; this layer depends on nothing (Dependency Inversion: the
"stable" core that outer layers point inward at).
"""

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class StepLog:
    """One think -> act -> observe step. `thought` is the model's reasoning
    for the turn that chose this action; `observation` is the tool's raw
    output dict (`detail` keeps the string form the eval harness parses)."""
    step: int
    kind: str  # "tool_call" | "final_answer" | "stopped_budget" | "check"
    detail: str
    tool_name: str | None = None
    tool_input: dict | None = None
    thought: str = ""
    observation: dict | None = None


@dataclass
class RunResult:
    """The one result shape both the agent and the fixed workflow return.
    Because both reviewers produce this same shape, eval/race code can
    treat them interchangeably (Liskov Substitution)."""
    contract_id: str
    steps: list[StepLog] = field(default_factory=list)
    tool_call_sequence: list[str] = field(default_factory=list)
    final_answer: str = ""
    redlines: list[str] = field(default_factory=list)
    missing_clauses: list[str] = field(default_factory=list)
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cost_usd: float = 0.0
    elapsed_seconds: float = 0.0
    stopped_reason: str = "completed"  # "completed" | "max_steps" | "max_cost"


@dataclass
class LLMUsage:
    input_tokens: int
    output_tokens: int


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class LLMResponse:
    """Vendor-neutral response shape. GroqLLMClient maps the raw SDK
    response into this; the agent loop never sees the provider SDK's own
    types, so swapping providers only touches llm/groq_client.py.

    `raw` carries the provider's own content blocks so the *same* client
    can turn a response back into the next request's assistant message
    (message-history formatting is provider-specific and stays inside the
    client, not in the reviewer). Reviewers only ever pass `raw` through
    opaquely -- they never inspect it.
    """
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str  # "tool_use" | "end_turn" | ...
    usage: LLMUsage
    raw: object = None
    reasoning: str = ""
