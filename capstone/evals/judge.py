"""
The Week 6 judge, unchanged prompt (evals/judge.py JUDGE_PROMPT, grounded:
it sees the same sources the assistant saw), with the model as a parameter so
it can be routed to a cheaper model ONLY if re-validation on the integrated
system's outputs says that model still agrees with hand labels (see
capstone/evals/judge_check.py -- the agreement number decides, not the price).
"""

from __future__ import annotations
import json

from groq import Groq

import src  # noqa: F401
from evals.judge import JUDGE_PROMPT
from llm.groq_client import groq_retry
from src.core.config import settings

from capstone.agent import Evidence
from observability.pricing import cost_usd

DEFAULT_JUDGE_MODEL = "openai/gpt-oss-120b"
_client = None


def sources_text(evidence_items):
    ev = Evidence()
    ev.items = list(evidence_items)
    return "\n".join(ev.line(n, max_text=900) for n in range(1, len(ev.items) + 1)) or "(no sources were retrieved)"


def judge(question, answer, evidence_items, model=DEFAULT_JUDGE_MODEL):
    global _client
    _client = _client or Groq(api_key=settings.GROQ_API_KEY)
    prompt = JUDGE_PROMPT.format(question=question, answer=answer, sources=sources_text(evidence_items))
    response = groq_retry(_client.chat.completions.create)(
        model=model, temperature=0.0, max_tokens=400,
        # gpt-oss reasons before answering (low effort keeps the JSON inside max_tokens); Qwen can skip it
        reasoning_effort="none" if model.startswith("qwen/") else "low",
        messages=[{"role": "user", "content": prompt}])
    text = (response.choices[0].message.content or "").strip()
    usage = response.usage
    cost = cost_usd(model, usage.prompt_tokens, usage.completion_tokens)
    try:
        start, end = text.index("{"), text.rindex("}") + 1
        parsed = json.loads(text[start:end])
        return {"score": int(parsed["score"]), "reason": str(parsed["reason"]), "model": model,
                "tokens": usage.prompt_tokens + usage.completion_tokens, "cost_usd": cost}
    except (ValueError, KeyError, json.JSONDecodeError):
        return {"score": None, "reason": f"judge did not return valid JSON: {text[:200]!r}", "model": model,
                "tokens": usage.prompt_tokens + usage.completion_tokens, "cost_usd": cost}
