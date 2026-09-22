"""
Week 9 Task Set F, requirement 5: before/after transcript.

Controlled comparison: the SAME failing tool call (get_playbook_clause
called with clause_type="indemnity_cap", a plausible near-miss for
"indemnification") is injected into an identical conversation history in
both conditions -- only the TOOL'S RESPONSE differs (before_after_tool.py's
BEforeGetPlaybookClause vs AfterGetPlaybookClause). The model is then
asked to continue exactly once in each condition, and both continuations
are saved verbatim to error_before_after.md. This isolates the effect of
the docstring/error rewrite from any other variable.
"""

from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[3] / ".env")

from llm.groq_client import GroqLLMClient
from week9.docstring_rewrite.before_after_tool import BeforeGetPlaybookClause, AfterGetPlaybookClause  # noqa: E402

SYSTEM = ("You are a contract review assistant. You have one tool available: "
          "get_playbook_clause(clause_type). Use it to check whether a clause is standard.")

TOOL_SCHEMA = {
    "name": "get_playbook_clause",
    "description": "placeholder",  # overwritten per condition below
    "input_schema": {
        "type": "object",
        "properties": {"clause_type": {"type": "string"}},
        "required": ["clause_type"],
    },
}


def run_condition(label: str, tool, description: str) -> str:
    llm = GroqLLMClient()
    schema = dict(TOOL_SCHEMA, description=description)

    # The identical prior turn: user asks about an indemnification clause,
    # assistant (scripted, not model-generated, to keep this reproducible)
    # calls get_playbook_clause with a plausible near-miss.
    call_id = "call_1"
    messages = [
        {"role": "user", "content": "Check whether our indemnification clause is standard."},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": call_id, "type": "function",
                "function": {"name": "get_playbook_clause", "arguments": '{"clause_type": "indemnity_cap"}'},
            }],
        },
    ]
    tool_output = tool.execute(clause_type="indemnity_cap")
    import json
    messages.append({"role": "tool", "tool_call_id": call_id, "content": json.dumps(tool_output)})

    response = llm.send(messages=messages, system=SYSTEM, tools=[schema], max_tokens=400)

    lines = [
        f"### {label}",
        "",
        f"**Tool description (the prompt):**",
        f"> {description}",
        "",
        f"**Injected failing call:** `get_playbook_clause(clause_type=\"indemnity_cap\")`",
        "",
        f"**Tool's response:** `{json.dumps(tool_output)}`",
        "",
        "**Model's next action:**",
    ]
    if response.tool_calls:
        for tc in response.tool_calls:
            lines.append(f"- Called `{tc.name}({tc.input})`")
        if response.text:
            lines.append(f"- Reasoning: {response.text}")
    else:
        lines.append(f"- Final text (no further tool call): {response.text}")
    lines.append(f"\n(cost: ${llm.cost_usd(response.usage.input_tokens, response.usage.output_tokens):.6f}, "
                  f"tokens in/out: {response.usage.input_tokens}/{response.usage.output_tokens})")
    return "\n".join(lines)


def main() -> int:
    before_tool = BeforeGetPlaybookClause()
    after_tool = AfterGetPlaybookClause()

    before_md = run_condition("BEFORE (original docstring + generic error)", before_tool, BeforeGetPlaybookClause.__doc__)
    after_md = run_condition("AFTER (rewritten docstring-as-prompt + recoverable error)", after_tool, AfterGetPlaybookClause.__doc__)

    out = "\n\n---\n\n".join([before_md, after_md])
    out_path = Path(__file__).parent.parent / "error_before_after.md"
    header = ("# Week 9 -- docstring-as-prompt rewrite, before/after transcript\n\n"
              "Same injected failing call (`get_playbook_clause(clause_type=\"indemnity_cap\")`), "
              "same preceding conversation, in both conditions -- only the tool's own "
              "docstring/description and error message differ. This isolates what the "
              "rewrite actually changed about the model's next action.\n\n")
    out_path.write_text(header + out, encoding="utf-8")
    print(out)
    print(f"\nSaved to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
