"""
The only file in the project that imports the `anthropic` SDK. Everything
above this layer (reviewers, tools, evaluation) talks to `LLMClient`, so
this file could be deleted and replaced with an OpenAI/local-model client
without touching any other module.
"""

from __future__ import annotations
import logging
import os

import anthropic
from anthropic import Anthropic
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    before_sleep_log,
)

from domain.models import LLMResponse, LLMUsage, ToolCall
from llm.base import LLMClient

MODEL = "claude-sonnet-5"

# USD per million tokens. Update if pricing changes; this is the only
# place price knowledge lives.
_PRICE_PER_MTOK_INPUT = 3.00
_PRICE_PER_MTOK_OUTPUT = 15.00

_logger = logging.getLogger(__name__)

# Retry only on transient failures (rate limits, connection issues, 5xx).
# Auth errors, bad requests, etc. fail immediately -- retrying those just
# wastes the budget for no chance of success.
_RETRYABLE_EXCEPTIONS = (
    anthropic.APIConnectionError,
    anthropic.RateLimitError,
    anthropic.InternalServerError,
)


class MissingAPIKeyError(RuntimeError):
    """Raised at construction time instead of letting the first API call
    fail with an opaque SDK error."""


class AnthropicLLMClient(LLMClient):
    def __init__(self, model: str = MODEL, api_key: str | None = None):
        resolved_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not resolved_key:
            raise MissingAPIKeyError(
                "ANTHROPIC_API_KEY is not set. Set it in your environment or "
                "in a .env file at the project root (see requirements.txt / "
                "README.md setup section)."
            )
        self._model = model
        self._client = Anthropic(api_key=resolved_key)

    @retry(
        retry=retry_if_exception_type(_RETRYABLE_EXCEPTIONS),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        before_sleep=before_sleep_log(_logger, logging.WARNING),
        reraise=True,
    )
    def _create(self, **kwargs):
        return self._client.messages.create(**kwargs)

    def send(
        self,
        messages: list[dict],
        system: str | None = None,
        tools: list[dict] | None = None,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        kwargs = {"model": self._model, "max_tokens": max_tokens, "messages": messages}
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = tools

        response = self._create(**kwargs)

        text = "\n".join(b.text for b in response.content if b.type == "text")
        tool_calls = [
            ToolCall(id=b.id, name=b.name, input=b.input)
            for b in response.content if b.type == "tool_use"
        ]
        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            stop_reason=response.stop_reason,
            usage=LLMUsage(
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
            ),
            raw=response.content,
        )

    def build_assistant_message(self, response: LLMResponse) -> dict:
        return {"role": "assistant", "content": response.raw}

    def build_tool_results_message(
        self, results: list[tuple[ToolCall, dict]]
    ) -> list[dict]:
        import json
        content = [
            {
                "type": "tool_result",
                "tool_use_id": call.id,
                "content": json.dumps(output),
            }
            for call, output in results
        ]
        return [{"role": "user", "content": content}]

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        return (
            input_tokens / 1_000_000 * _PRICE_PER_MTOK_INPUT
            + output_tokens / 1_000_000 * _PRICE_PER_MTOK_OUTPUT
        )
