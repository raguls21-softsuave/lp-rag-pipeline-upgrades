"""
Test doubles. FakeLLMClient implements the real LLMClient interface with
scripted responses, so AgentReviewer/FixedReviewer can be tested without
any network call or API key -- this is the entire payoff of routing them
through an LLMClient abstraction instead of the Anthropic SDK directly.
"""

from __future__ import annotations

from domain.models import LLMResponse, LLMUsage, ToolCall
from llm.base import LLMClient


class FakeLLMClient(LLMClient):
    """Returns responses from a scripted list, one per `send()` call, in
    order. Once the list is exhausted, keeps returning the last response
    (so a test doesn't need to guess the exact call count when it's
    really testing a stop condition cutting the loop short)."""

    def __init__(self, responses: list[LLMResponse], flat_cost_per_call: float = 0.01):
        self._responses = responses
        self._call_count = 0
        self._flat_cost = flat_cost_per_call

    def send(self, messages, system=None, tools=None, max_tokens=1024) -> LLMResponse:
        idx = min(self._call_count, len(self._responses) - 1)
        self._call_count += 1
        return self._responses[idx]

    def build_assistant_message(self, response: LLMResponse) -> dict:
        return {"role": "assistant", "content": response.text}

    def build_tool_results_message(self, results) -> list[dict]:
        return [{"role": "user", "content": [
            {"tool": call.name, "output": output} for call, output in results
        ]}]

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        return self._flat_cost

    @property
    def call_count(self) -> int:
        return self._call_count


def tool_use_response(name: str, tool_input: dict, call_id: str = "call_1", text: str = "") -> LLMResponse:
    return LLMResponse(
        text=text,
        tool_calls=[ToolCall(id=call_id, name=name, input=tool_input)],
        stop_reason="tool_use",
        usage=LLMUsage(input_tokens=10, output_tokens=10),
    )


def final_answer_response(text: str) -> LLMResponse:
    return LLMResponse(
        text=text,
        tool_calls=[],
        stop_reason="end_turn",
        usage=LLMUsage(input_tokens=10, output_tokens=10),
    )
