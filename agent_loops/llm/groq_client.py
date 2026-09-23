"""
A second LLMClient implementation, backed by Groq instead of Anthropic.

Why this exists: Weeks 8/9/10's practicals need REAL measured numbers from
a REAL model (the rubrics explicitly zero-score fabricated/demo numbers).
No Anthropic key is available in this environment, but a working Groq key
already is (it's what powers the Rag chat service). Because AgentReviewer
was built against the LLMClient *interface*, not the Anthropic SDK
directly, swapping the backend for these experiments means writing this
one file -- nothing in reviewers/, tools/, or policies/ changes. This is
exactly the payoff the project's own Dependency Inversion section claims;
this file is the proof.

Groq's chat.completions API is OpenAI-compatible: tool calls and tool
results use OpenAI's message shape, not Anthropic's -- so this class's
message-building methods differ from AnthropicLLMClient's, but the
external LLMClient contract is identical.

Pricing (openai/gpt-oss-120b, sourced from
https://console.groq.com/docs/model/openai/gpt-oss-120b on 2026-09-22):
$0.15 / M input tokens, $0.60 / M output tokens.
"""

from __future__ import annotations
import json
import logging
import os

import groq
import re

from groq import Groq
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    before_sleep_log,
)

from domain.models import LLMResponse, LLMUsage, ToolCall
from llm.base import LLMClient

MODEL = "openai/gpt-oss-120b"
_PRICE_PER_MTOK_INPUT = 0.15
_PRICE_PER_MTOK_OUTPUT = 0.60

_logger = logging.getLogger(__name__)

# Rate limits (429) are the real, expected failure mode on Groq's free
# tier -- wait longer and retry more than AnthropicLLMClient does, since
# Groq's TPM cap (8000 on this key) is genuinely tight for a multi-step
# agent loop and each 429 is transient, not a real error.
_RETRYABLE_EXCEPTIONS = (groq.RateLimitError, groq.APIConnectionError, groq.InternalServerError)

# Groq's 429 body states its OWN suggested wait, e.g. "Please try again
# in 45.2ms." or "Please try again in 19m3.936s." -- and that number is
# categorically different depending on which limit tripped: a per-MINUTE
# cap (TPM) needs a few seconds; the per-DAY cap (TPD) needs many
# minutes. Blind exponential backoff (capped at ~45s) survives the first
# kind fine but reliably loses to the second -- it exhausts every retry
# attempt while still short of the real wait needed. Parsing Groq's own
# number and sleeping exactly that (plus a small buffer) survives both.
_WAIT_PATTERN = re.compile(r"try again in (?:(\d+)m)?([\d.]+)s")
_MAX_WAIT_SECONDS = 25 * 60  # refuse to sleep longer than this per attempt


def _wait_for_groq_retry(retry_state) -> float:
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    message = str(exc) if exc else ""
    match = _WAIT_PATTERN.search(message)
    if match:
        minutes = float(match.group(1) or 0)
        seconds = float(match.group(2))
        return min(minutes * 60 + seconds + 2, _MAX_WAIT_SECONDS)  # +2s buffer past Groq's own estimate
    return wait_exponential(multiplier=1, min=2, max=45)(retry_state)


def _to_openai_tool_schema(anthropic_schema: dict) -> dict:
    """AgentReviewer's ToolRegistry.schemas() returns Anthropic-format tool
    defs ({name, description, input_schema}). Groq/OpenAI wants
    {"type": "function", "function": {name, description, parameters}}."""
    return {
        "type": "function",
        "function": {
            "name": anthropic_schema["name"],
            "description": anthropic_schema["description"],
            "parameters": anthropic_schema["input_schema"],
        },
    }


class GroqLLMClient(LLMClient):
    def __init__(self, model: str = MODEL, api_key: str | None = None):
        self._model = model
        self._client = Groq(api_key=api_key or os.environ.get("GROQ_API_KEY"))

    @retry(
        retry=retry_if_exception_type(_RETRYABLE_EXCEPTIONS),
        stop=stop_after_attempt(8),  # each wait can now be minutes long, not seconds -- fewer attempts needed
        wait=_wait_for_groq_retry,
        before_sleep=before_sleep_log(_logger, logging.WARNING),
        reraise=True,
    )
    def _create(self, **kwargs):
        return self._client.chat.completions.create(**kwargs)

    def send(
        self,
        messages: list[dict],
        system: str | None = None,
        tools: list[dict] | None = None,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        full_messages = list(messages)
        if system:
            full_messages = [{"role": "system", "content": system}] + full_messages

        kwargs = {"model": self._model, "messages": full_messages, "max_tokens": max_tokens}
        if tools:
            kwargs["tools"] = [_to_openai_tool_schema(t) for t in tools]

        response = self._create(**kwargs)
        choice = response.choices[0]
        msg = choice.message

        tool_calls = [
            ToolCall(id=tc.id, name=tc.function.name, input=json.loads(tc.function.arguments))
            for tc in (msg.tool_calls or [])
        ]
        stop_reason = "tool_use" if tool_calls else "end_turn"

        return LLMResponse(
            text=msg.content or "",
            tool_calls=tool_calls,
            stop_reason=stop_reason,
            usage=LLMUsage(
                input_tokens=response.usage.prompt_tokens,
                output_tokens=response.usage.completion_tokens,
            ),
            raw=msg,
        )

    def build_assistant_message(self, response: LLMResponse) -> dict:
        msg: dict = {"role": "assistant", "content": response.text or None}
        if response.tool_calls:
            msg["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.name, "arguments": json.dumps(call.input)},
                }
                for call in response.tool_calls
            ]
        return msg

    def build_tool_results_message(self, results: list[tuple[ToolCall, dict]]) -> list[dict]:
        """Groq/OpenAI wants ONE tool_result message PER tool call, unlike
        Anthropic's single message holding every tool_result block --
        this is exactly why the interface contract returns a list."""
        return [
            {"role": "tool", "tool_call_id": call.id, "content": json.dumps(output)}
            for call, output in results
        ]

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        return (
            input_tokens / 1_000_000 * _PRICE_PER_MTOK_INPUT
            + output_tokens / 1_000_000 * _PRICE_PER_MTOK_OUTPUT
        )
