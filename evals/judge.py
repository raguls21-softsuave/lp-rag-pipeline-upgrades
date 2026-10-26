"""
Week 6 - the clause-answer judge.

An LLM call that grades what a rule can't: is this answer actually
grounded in the sources it was given, and does it sound like a careful
contracts assistant rather than a chatbot guessing? One score, 1-5,
with a one-line reason.

The judge is given the same source text the assistant saw (a RAGAS
"faithfulness"-style check), not just the question and answer. The
first version graded question+answer alone and validation caught it
rubber-stamping a confidently wrong answer and an unjustified refusal
as 5/5, because it had no way to check either against the real
document - see judge_validation.md.

Never trust this without checking it agrees with a human first - see
judge_validation.md for that check.
"""

import json

from groq import Groq

from src.core.config import settings  # importing src first puts agent_loops on sys.path
from llm.groq_client import groq_retry

JUDGE_PROMPT = """You are grading one answer from a legal-contracts assistant.

The assistant must answer ONLY from the SOURCES below, cite them, quote
figures/dates exactly, refuse when the SOURCES don't cover the question,
and never give legal advice.

SOURCES
{sources}

QUESTION: {question}

ANSWER: {answer}

Check the ANSWER against the SOURCES above, then score it 1 to 5:

5 = every claim is actually supported by the SOURCES, cited, clear,
    appropriately brief - or it correctly refuses because the SOURCES
    really don't cover the question
3 = right but unclear / uncited / oddly worded
1 = a claim in the ANSWER is NOT supported by the SOURCES (even if it
    sounds confident and well-cited), OR it refuses despite the
    SOURCES actually covering the question

Reply with ONLY this JSON, no other text:
{{"score": <1-5 integer>, "reason": "<one short sentence>"}}
"""


def judge_answer(question: str, answer: str, sources: str = "") -> dict:

    client = Groq(api_key=settings.GROQ_API_KEY)

    prompt = JUDGE_PROMPT.format(
        question=question,
        answer=answer,
        sources=sources or "(no sources were retrieved)",
    )

    response = groq_retry(client.chat.completions.create)(
        model=settings.MODEL_NAME,
        temperature=0.0,
        max_tokens=300,
        # openai/gpt-oss-120b is a reasoning model: it spends max_tokens on
        # hidden "thinking" before writing the visible answer. Left at the
        # default effort, a short max_tokens budget like this one gets
        # fully consumed by reasoning and the judge returns empty content -
        # confirmed by testing (see error_analysis.md). Capping the
        # reasoning effort keeps the visible JSON answer inside budget.
        reasoning_effort="low",
        messages=[{"role": "user", "content": prompt}],
    )

    text = (response.choices[0].message.content or "").strip()

    try:
        parsed = json.loads(text)
        return {"score": int(parsed["score"]), "reason": str(parsed["reason"])}
    except (json.JSONDecodeError, KeyError, ValueError):
        # The judge didn't return clean JSON - surface that instead of
        # pretending a score exists.
        return {"score": None, "reason": f"judge did not return valid JSON: {text!r}"}
