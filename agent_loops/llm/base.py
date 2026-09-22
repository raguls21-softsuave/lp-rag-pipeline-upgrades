"""
LLM client interface. Reviewers depend on this abstraction, not on the
Anthropic SDK. Swap providers (OpenAI, a local model, a mock for tests)
by writing a new class that implements `send()` -- agent_reviewer.py and
fixed_reviewer.py never change (Dependency Inversion + Open/Closed).
"""

from __future__ import annotations
from abc import ABC, abstractmethod

from domain.models import LLMResponse, ToolCall


class LLMClient(ABC):
    @abstractmethod
    def send(
        self,
        messages: list[dict],
        system: str | None = None,
        tools: list[dict] | None = None,
        max_tokens: int = 1024,
    ) -> LLMResponse: ...

    @abstractmethod
    def build_assistant_message(self, response: LLMResponse) -> dict:
        """Turn a response back into the message-history entry a follow-up
        `send()` call expects. Provider-specific formatting stays here,
        not in the reviewer."""

    @abstractmethod
    def build_tool_results_message(
        self, results: list[tuple[ToolCall, dict]]
    ) -> list[dict]:
        """Wrap executed-tool outputs into the message-history entries a
        follow-up `send()` call expects. Always a LIST of messages, even
        when a provider only ever needs one (Anthropic packs every tool
        result into a single message; OpenAI-compatible APIs, including
        Groq, want one message per tool result) -- callers always
        `messages.extend(...)` the result, never `.append(...)`."""

    @abstractmethod
    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        """Each provider/model has its own pricing -- keep that knowledge
        inside the client, not in the reviewers that consume it."""
