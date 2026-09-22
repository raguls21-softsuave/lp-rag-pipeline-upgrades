"""
Composition root: the one place in the project that imports every
concrete class and wires them together. Every other module depends on
interfaces (LLMClient, ToolRegistry, ContractReviewer, BudgetPolicy,
RedlinePolicy); only this file knows the concrete AnthropicLLMClient, the
concrete tool classes, and how they're assembled.

To point the whole project at a different LLM provider, a different
playbook data source, or different budgets, this is the only file you
edit -- nothing under domain/, tools/, llm/, policies/, reviewers/, or
evaluation/ needs to change.
"""

from __future__ import annotations
import os

from dotenv import load_dotenv

from domain.playbook_data import PLAYBOOK, PAST_CONTRACTS, FIXED_CLAUSE_CHECKLIST
from llm.anthropic_client import AnthropicLLMClient
from llm.base import LLMClient
from policies.budget import StepAndCostBudget
from policies.redline_policy import BoundedRedlinePolicy
from reviewers.agent_reviewer import AgentReviewer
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
    """`provider` is "anthropic" or "groq"; None auto-selects whichever
    key is actually set (Anthropic preferred if both are present). This
    is the second file (after llm/groq_client.py) that knows Groq exists
    -- reviewers still only ever see the LLMClient interface."""
    provider = provider or ("anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "groq")
    if provider == "anthropic":
        return AnthropicLLMClient()
    if provider == "groq":
        from llm.groq_client import GroqLLMClient
        return GroqLLMClient()
    raise ValueError(f"Unknown provider '{provider}'")


def build_tool_registry() -> ToolRegistry:
    """Shared by every reviewer that needs the real contract tools
    (AgentReviewer, FixedReviewer's playbook lookup, LangGraphReviewer) --
    one place builds the registry, so PLAYBOOK/PAST_CONTRACTS wiring never
    has to be repeated."""
    return ToolRegistry([
        GetPlaybookClauseTool(PLAYBOOK),
        SearchSimilarContractsTool(PAST_CONTRACTS),
        DraftRedlineTool(),
        ListRequiredClauseTypesTool(PLAYBOOK),
        FlagMissingClauseTool(),
    ])


def build_agent_reviewer(
    max_steps: int = 8,
    max_cost_usd: float = 0.50,
    max_redlines_per_run: int = 10,
    provider: str | None = None,
) -> AgentReviewer:
    llm = build_llm_client(provider)
    registry = build_tool_registry()
    budget = StepAndCostBudget(max_steps=max_steps, max_cost_usd=max_cost_usd)
    redline_policy = BoundedRedlinePolicy(max_redlines_per_run=max_redlines_per_run)
    return AgentReviewer(llm=llm, tools=registry, budget=budget, redline_policy=redline_policy)


def build_fixed_reviewer(provider: str | None = None) -> FixedReviewer:
    llm = build_llm_client(provider)
    playbook_tool = GetPlaybookClauseTool(PLAYBOOK)
    redline_tool = DraftRedlineTool()
    return FixedReviewer(
        llm=llm,
        checklist=FIXED_CLAUSE_CHECKLIST,
        playbook_lookup=playbook_tool,
        redline_drafter=redline_tool,
    )


def build_langgraph_reviewer(max_steps: int = 8, max_redlines_per_run: int = 10):
    """Lazy-imports LangGraphReviewer so a bare `pip install -r
    requirements.txt` without the langgraph extras (or an older install)
    doesn't break `import composition` for the two reviewers that don't
    need it."""
    from reviewers.langgraph_reviewer import LangGraphReviewer

    registry = build_tool_registry()
    redline_policy = BoundedRedlinePolicy(max_redlines_per_run=max_redlines_per_run)
    return LangGraphReviewer(tools=registry, max_steps=max_steps, redline_policy=redline_policy)
