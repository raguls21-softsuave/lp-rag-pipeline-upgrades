"""
The LLMClient implementation, backed by Groq. This is the project's only
supported provider.

Why this exists: Weeks 8/9/10's practicals need REAL measured numbers from
a REAL model (the rubrics explicitly zero-score fabricated/demo numbers).
Because AgentReviewer was built against the LLMClient *interface*, not any
provider SDK directly, this one file is all that's needed to run the whole
project against a real model -- nothing in reviewers/, tools/, or
policies/ changes. This is exactly the payoff the project's own Dependency
Inversion section claims; this file is the proof.

Groq's chat.completions API is OpenAI-compatible: tool calls and tool
results use OpenAI's message shape.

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
# tier -- Groq's TPM cap (8000 on this key) is genuinely tight for a
# multi-step agent loop and each 429 is transient, not a real error.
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

# Process-wide: batch scripts (evals) keep the default and sit out even a
# daily-cap wait; the interactive web app calls configure_retry() once at
# startup so a user never stares at a 20-minute sleep -- it fails fast with
# Groq's own "try again in ..." message instead.
_retry_config = {"max_wait_seconds": 25 * 60}


def configure_retry(max_wait_seconds: float) -> None:
    _retry_config["max_wait_seconds"] = max_wait_seconds


def _requested_wait(retry_state) -> float | None:
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    match = _WAIT_PATTERN.search(str(exc) if exc else "")
    if not match:
        return None
    return float(match.group(1) or 0) * 60 + float(match.group(2)) + 2  # +2s past Groq's own estimate


def _wait_for_groq_retry(retry_state) -> float:
    requested = _requested_wait(retry_state)
    if requested is not None:
        return requested
    return wait_exponential(multiplier=1, min=2, max=45)(retry_state)


def _stop_groq_retry(retry_state) -> bool:
    requested = _requested_wait(retry_state) or 0
    return stop_after_attempt(8)(retry_state) or requested > _retry_config["max_wait_seconds"]


# The one retry policy for every Groq call in the project (agent loops, the
# RAG chat's LLMService, the Week 6 judge) -- import this, don't copy it.
groq_retry = retry(
    retry=retry_if_exception_type(_RETRYABLE_EXCEPTIONS),
    stop=_stop_groq_retry,
    wait=_wait_for_groq_retry,
    before_sleep=before_sleep_log(_logger, logging.WARNING),
    reraise=True,
)


def _to_openai_tool_schema(native_schema: dict) -> dict:
    """AgentReviewer's ToolRegistry.schemas() returns this project's own
    tool-def shape ({name, description, input_schema}). Groq/OpenAI wants
    {"type": "function", "function": {name, description, parameters}}."""
    return {
        "type": "function",
        "function": {
            "name": native_schema["name"],
            "description": native_schema["description"],
            "parameters": native_schema["input_schema"],
        },
    }


class RequestTooLargeError(Exception):
    """HTTP 413: one request exceeds the per-minute token cap (8000 on the
    free tier) on its own -- no retry can fix it; the context must shrink."""


class GroqLLMClient(LLMClient):
    def __init__(self, model: str = MODEL, api_key: str | None = None):
        self._model = model
        self._client = Groq(api_key=api_key or os.environ.get("GROQ_API_KEY"))

    @groq_retry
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

        try:
            response = self._create(**kwargs)
        except groq.APIStatusError as error:
            if error.status_code == 413:
                raise RequestTooLargeError(str(error)) from error
            raise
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
            reasoning=getattr(msg, "reasoning", None) or "",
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
        """Groq/OpenAI wants ONE tool_result message PER tool call -- this
        is exactly why the interface contract returns a list rather than
        a single message."""
        return [
            {"role": "tool", "tool_call_id": call.id, "content": json.dumps(output)}
            for call, output in results
        ]

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        return (
            input_tokens / 1_000_000 * _PRICE_PER_MTOK_INPUT
            + output_tokens / 1_000_000 * _PRICE_PER_MTOK_OUTPUT
        )
