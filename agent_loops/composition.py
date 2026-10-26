"""
Composition root: the one place in the project that imports every
concrete class and wires them together. Every other module depends on
interfaces (LLMClient, ToolRegistry, ContractReviewer, BudgetPolicy,
RedlinePolicy); only this file knows the concrete GroqLLMClient, the
concrete tool classes, and how they're assembled.

To point the whole project at a different playbook data source or
different budgets, this is the only file you edit -- nothing under
domain/, tools/, llm/, policies/, reviewers/, or evaluation/ needs to
change.
"""

from __future__ import annotations

from dotenv import load_dotenv

from domain.playbook_data import PLAYBOOK, PAST_CONTRACTS, FIXED_CLAUSE_CHECKLIST
from llm.base import LLMClient
from policies.redline_policy import BoundedRedlinePolicy
from reviewers.prompts import PROMPTS
from reviewers.fixed_reviewer import FixedReviewer
from tools.base import ToolRegistry
from tools.contract_tools import (
    GetPlaybookClauseTool,
    SearchSimilarContractsTool,
    DraftRedlineTool,
    ListRequiredClauseTypesTool,
    FlagMissingClauseTool,
)

# Loads a .env file at the project root if present (item 2). Safe to call
# even if no .env exists -- it's a no-op then, and an already-set
# environment variable is left alone.
load_dotenv()


def build_llm_client(provider: str | None = None) -> LLMClient:
    """Groq is the only supported provider. `provider` is accepted for
    call-site compatibility but only "groq" (or None) is valid --
    reviewers still only ever see the LLMClient interface."""
    provider = provider or "groq"
    if provider != "groq":
        raise ValueError(f"Unknown provider '{provider}'")
    from llm.groq_client import GroqLLMClient
    return GroqLLMClient()


def build_tool_registry() -> ToolRegistry:
    """Shared by every reviewer that needs the real contract tools
    (the LangGraph agent and FixedReviewer's playbook lookup) --
    one place builds the registry, so PLAYBOOK/PAST_CONTRACTS wiring never
    has to be repeated."""
    return ToolRegistry([
        GetPlaybookClauseTool(PLAYBOOK),
        SearchSimilarContractsTool(PAST_CONTRACTS),
        DraftRedlineTool(),
        ListRequiredClauseTypesTool(PLAYBOOK),
        FlagMissingClauseTool(),
    ])


# The step budget Week 8 measured with, so a live UI run and the recorded
# eval numbers are directly comparable.
MAX_STEPS = 14


def build_fixed_reviewer(provider: str | None = None) -> FixedReviewer:
    return FixedReviewer(
        llm=build_llm_client(provider),
        checklist=FIXED_CLAUSE_CHECKLIST,
        playbook_lookup=GetPlaybookClauseTool(PLAYBOOK),
        redline_drafter=DraftRedlineTool(),
        missing_flagger=FlagMissingClauseTool(),
    )


def build_agent(prompt: str = "mitigated", max_steps: int = MAX_STEPS, max_redlines_per_run: int = 10):
    """The platform's agent: LangGraph StateGraph + ToolNode. `prompt` is
    "mitigated" (Week 8's measured-better prompt, the default) or "baseline"
    (the Week 8 before). Lazy import so `import composition` works without
    langgraph installed."""
    from reviewers.langgraph_reviewer import LangGraphReviewer

    return LangGraphReviewer(
        tools=build_tool_registry(),
        max_steps=max_steps,
        redline_policy=BoundedRedlinePolicy(max_redlines_per_run=max_redlines_per_run),
        system_prompt=PROMPTS[prompt],
    )


# The two pipelines: the model chooses the steps (agent) or code does (fixed).
REVIEWER_BUILDERS = {
    "agent": build_agent,
    "fixed": build_fixed_reviewer,
}
