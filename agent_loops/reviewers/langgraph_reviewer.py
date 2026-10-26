"""
The same agent loop as AgentReviewer, rebuilt on LangGraph instead of a
hand-rolled while loop -- this is the "why build it by hand instead of
using a framework" question from the Week 7 brief, answered by showing
both side by side rather than just asserting one is simpler.

AgentReviewer (reviewers/agent_reviewer.py) is ~90 lines you can read start
to finish: the while loop, the budget check, the tool dispatch are all
right there. This file gets the same behavior from two prebuilt LangGraph
nodes (`ToolNode`, `tools_condition`) wired into a two-node graph -- less
code, but the step-by-step mechanics are now inside the framework instead
of in front of you. Once you've read AgentReviewer, this file should read
as "the same loop, delegated" rather than as magic.

Deliberately NOT routed through the project's LLMClient abstraction --
this file uses langchain-groq's ChatGroq directly, which is the idiomatic
way to use LangGraph. That's the honest contrast: AgentReviewer is
dependency-inverted against our own interface; this file is
dependency-inverted against LangGraph's own conventions instead. Both are
valid; they're just different architectural choices, which is the whole
point of showing both.

Still satisfies the same ContractReviewer interface as AgentReviewer and
FixedReviewer (Liskov Substitution) -- evaluation/race.py and main.py can
run this as a third competitor without any special-casing.
"""

from __future__ import annotations
import json
import os
import time
from typing import Annotated, TypedDict

from langchain_groq import ChatGroq
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

from domain.models import RunResult, StepLog
from policies.redline_policy import BoundedRedlinePolicy, RedlinePolicy
from reviewers.prompts import SYSTEM_PROMPT
from reviewers.base import ContractReviewer
from tools.base import ToolRegistry

MODEL = "openai/gpt-oss-120b"
# Groq pricing for this model (matches llm/groq_client.py): $0.15 / M input
# tokens, $0.60 / M output tokens.
_PRICE_PER_MTOK_INPUT = 0.15
_PRICE_PER_MTOK_OUTPUT = 0.60


class _GraphState(TypedDict):
    messages: Annotated[list, add_messages]


def _build_langchain_tools(registry: ToolRegistry, redline_policy: RedlinePolicy, redline_counter: dict):
    """Wraps the project's existing Tool objects (tools/contract_tools.py)
    as LangChain tools. The redline guardrail is enforced right here too --
    a framework doesn't get to skip the guardrail just because it hides
    the loop; it's re-applied at the same boundary (the tool call itself),
    consistent with AgentReviewer's `_execute_redline`."""

    @tool
    def get_playbook_clause(clause_type: str) -> dict:
        """Look up this company's standard/approved language for a given
        clause type. ALWAYS call this before flagging any clause as
        non-standard -- never rely on general knowledge of what a 'normal'
        contract clause looks like. Valid clause_type values: liability_cap,
        indemnification, termination, governing_law, confidentiality."""
        return registry.execute("get_playbook_clause", {"clause_type": clause_type})

    @tool
    def search_similar_contracts(clause_text: str) -> dict:
        """Search past reviewed contracts for how a similar clause was
        handled before. Use this ONLY when get_playbook_clause returned
        found=False."""
        return registry.execute("search_similar_contracts", {"clause_text": clause_text})

    @tool
    def draft_redline(original_clause: str, standard_reference: str) -> dict:
        """Generate suggested replacement language for a clause you have
        confirmed is non-standard. Only call this AFTER calling
        get_playbook_clause or search_similar_contracts for this same
        clause. Suggestion only -- never modifies a real document."""
        output = registry.execute(
            "draft_redline",
            {"original_clause": original_clause, "standard_reference": standard_reference},
        )
        suggestion = output.get("suggestion", "")
        allowed, reason = redline_policy.check(suggestion, redline_counter["accepted"])
        if not allowed:
            return {"suggestion_rejected": True, "reason": reason}
        redline_counter["accepted"] += 1
        return output

    @tool
    def list_required_clause_types() -> dict:
        """Returns the full list of clause types this company requires
        every contract to address. Call this once, early, so you have a
        complete checklist -- not just the clauses that happen to be
        present in this contract."""
        return registry.execute("list_required_clause_types", {})

    @tool
    def flag_missing_clause(clause_type: str, note: str) -> dict:
        """Report that a required clause type is entirely absent from the
        contract -- not present in any form. Only call this after
        list_required_clause_types and after confirming, by reading the
        whole contract, that the clause type truly never appears."""
        return registry.execute("flag_missing_clause", {"clause_type": clause_type, "note": note})

    return [
        get_playbook_clause,
        search_similar_contracts,
        draft_redline,
        list_required_clause_types,
        flag_missing_clause,
    ]


class LangGraphReviewer(ContractReviewer):
    def __init__(
        self,
        tools: ToolRegistry,
        max_steps: int = 14,
        redline_policy: RedlinePolicy | None = None,
        system_prompt: str = SYSTEM_PROMPT,
        api_key: str | None = None,
        model: str = MODEL,
    ):
        self._redline_policy = redline_policy or BoundedRedlinePolicy()
        self._redline_counter = {"accepted": 0}
        self._max_steps = max_steps
        lc_tools = _build_langchain_tools(tools, self._redline_policy, self._redline_counter)

        llm = ChatGroq(
            model_name=model,
            groq_api_key=api_key or os.environ.get("GROQ_API_KEY"),
            max_retries=3,
        ).bind_tools(lc_tools)

        def call_model(state: _GraphState) -> dict:
            response = llm.invoke([SystemMessage(content=system_prompt)] + state["messages"])
            return {"messages": [response]}

        # The graph itself: two nodes, one conditional edge. This is the
        # part that replaces AgentReviewer's `while True:` loop -- the
        # `tools_condition` prebuilt checks whether the last AIMessage
        # requested a tool call and routes to "tools" if so, else to END.
        graph = StateGraph(_GraphState)
        graph.add_node("agent", call_model)
        graph.add_node("tools", ToolNode(lc_tools))
        graph.set_entry_point("agent")
        graph.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})
        graph.add_edge("tools", "agent")
        self._app = graph.compile()

    def run(self, contract_id: str, contract_text: str, verbose: bool = False) -> RunResult:
        result = RunResult(contract_id=contract_id)
        start = time.time()
        self._redline_counter["accepted"] = 0

        initial_state = {
            "messages": [HumanMessage(content=f"Review the following contract:\n\n{contract_text}")]
        }
        # LangGraph's own step cap, standing in for AgentReviewer's
        # StepAndCostBudget -- each "step" here is an agent-then-tools
        # round trip, so two graph nodes per step plus one final answer.
        recursion_limit = self._max_steps * 2 + 1

        # stream() instead of invoke(): hitting the cap must still leave the
        # partial trace (every step taken so far) visible, exactly like
        # AgentReviewer's budget stop does -- invoke() would discard it.
        last_state = initial_state
        try:
            for state in self._app.stream(initial_state, config={"recursion_limit": recursion_limit},
                                          stream_mode="values"):
                last_state = state
            result.stopped_reason = "completed"
        except GraphRecursionError:
            result.stopped_reason = "max_steps"

        self._collect(last_state["messages"], result)
        if result.stopped_reason == "max_steps":
            result.steps.append(StepLog(len(result.steps) + 1, "stopped_budget", "max_steps exceeded"))
        result.elapsed_seconds = time.time() - start
        return result

    @staticmethod
    def _collect(messages: list, result: RunResult) -> None:
        """Rebuilds the same RunResult shape AgentReviewer produces from
        LangGraph's message history: AIMessage = think + act, ToolMessage =
        observe."""
        steps_by_call_id: dict[str, StepLog] = {}
        for msg in messages:
            if isinstance(msg, AIMessage):
                usage = getattr(msg, "usage_metadata", None) or {}
                in_tok = usage.get("input_tokens", 0) or 0
                out_tok = usage.get("output_tokens", 0) or 0
                result.total_input_tokens += in_tok
                result.total_output_tokens += out_tok
                result.total_cost_usd += (
                    in_tok / 1_000_000 * _PRICE_PER_MTOK_INPUT + out_tok / 1_000_000 * _PRICE_PER_MTOK_OUTPUT
                )
                thought = msg.additional_kwargs.get("reasoning_content") or msg.additional_kwargs.get("reasoning") or ""
                content = msg.content if isinstance(msg.content, str) else str(msg.content)
                for i, call in enumerate(msg.tool_calls or []):
                    result.tool_call_sequence.append(call["name"])
                    step = StepLog(len(result.steps) + 1, "tool_call", "", tool_name=call["name"],
                                   tool_input=call["args"], thought=(thought or content) if i == 0 else "")
                    result.steps.append(step)
                    steps_by_call_id[call["id"]] = step
                if not msg.tool_calls and content:
                    result.final_answer = content
                    result.steps.append(StepLog(len(result.steps) + 1, "final_answer", content, thought=thought))
            elif isinstance(msg, ToolMessage):
                content_str = str(msg.content)
                step = steps_by_call_id.get(msg.tool_call_id)
                if step is not None:
                    step.detail = content_str
                    try:
                        step.observation = json.loads(content_str)
                    except ValueError:
                        step.observation = {"raw": content_str}
                if msg.name == "draft_redline" and "REDLINE SUGGESTED" in content_str:
                    result.redlines.append(content_str)
                elif msg.name == "flag_missing_clause" and "MISSING CLAUSE" in content_str:
                    result.missing_clauses.append(content_str)
