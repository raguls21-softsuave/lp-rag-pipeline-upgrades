from domain.playbook_data import PLAYBOOK, PAST_CONTRACTS
from policies.budget import StepAndCostBudget
from policies.redline_policy import BoundedRedlinePolicy
from reviewers.agent_reviewer import AgentReviewer
from tools.base import ToolRegistry
from tools.contract_tools import (
    GetPlaybookClauseTool,
    SearchSimilarContractsTool,
    DraftRedlineTool,
    ListRequiredClauseTypesTool,
    FlagMissingClauseTool,
)

from tests.fakes import FakeLLMClient, tool_use_response, final_answer_response


def _registry() -> ToolRegistry:
    return ToolRegistry([
        GetPlaybookClauseTool(PLAYBOOK),
        SearchSimilarContractsTool(PAST_CONTRACTS),
        DraftRedlineTool(),
        ListRequiredClauseTypesTool(PLAYBOOK),
        FlagMissingClauseTool(),
    ])


def test_completes_a_simple_lookup_then_final_answer():
    llm = FakeLLMClient([
        tool_use_response("get_playbook_clause", {"clause_type": "liability_cap"}, text="checking liability"),
        final_answer_response("No issues found."),
    ])
    agent = AgentReviewer(llm=llm, tools=_registry(), budget=StepAndCostBudget(max_steps=8, max_cost_usd=1.0))

    result = agent.run("t1", "some contract text")

    assert result.tool_call_sequence == ["get_playbook_clause"]
    assert result.final_answer == "No issues found."
    assert result.stopped_reason == "completed"
    assert result.total_cost_usd > 0


def test_stops_on_step_budget_instead_of_looping_forever():
    # Always returns a tool_use response -- would loop forever without a budget.
    llm = FakeLLMClient([
        tool_use_response("get_playbook_clause", {"clause_type": "liability_cap"}),
    ])
    agent = AgentReviewer(llm=llm, tools=_registry(), budget=StepAndCostBudget(max_steps=3, max_cost_usd=100.0))

    result = agent.run("t1", "some contract text")

    assert result.stopped_reason == "max_steps"
    assert result.final_answer == ""  # never reached a final answer


def test_stops_on_cost_budget():
    llm = FakeLLMClient(
        [tool_use_response("get_playbook_clause", {"clause_type": "liability_cap"})],
        flat_cost_per_call=1.0,
    )
    agent = AgentReviewer(llm=llm, tools=_registry(), budget=StepAndCostBudget(max_steps=100, max_cost_usd=0.5))

    result = agent.run("t1", "some contract text")

    assert result.stopped_reason == "max_cost"


def test_accepted_redline_is_recorded():
    llm = FakeLLMClient([
        tool_use_response("get_playbook_clause", {"clause_type": "liability_cap"}, call_id="c1"),
        tool_use_response(
            "draft_redline",
            {"original_clause": "unlimited liability", "standard_reference": "capped liability"},
            call_id="c2",
        ),
        final_answer_response("Flagged the liability clause."),
    ])
    agent = AgentReviewer(
        llm=llm, tools=_registry(),
        budget=StepAndCostBudget(max_steps=8, max_cost_usd=1.0),
        redline_policy=BoundedRedlinePolicy(max_redlines_per_run=5, max_suggestion_chars=5000),
    )

    result = agent.run("t1", "some contract text")

    assert result.tool_call_sequence == ["get_playbook_clause", "draft_redline"]
    assert len(result.redlines) == 1
    assert "REDLINE SUGGESTED" in result.redlines[0]


def test_oversized_redline_is_rejected_not_recorded():
    llm = FakeLLMClient([
        tool_use_response("get_playbook_clause", {"clause_type": "liability_cap"}, call_id="c1"),
        tool_use_response(
            "draft_redline",
            {"original_clause": "unlimited liability", "standard_reference": "capped liability"},
            call_id="c2",
        ),
        final_answer_response("done"),
    ])
    agent = AgentReviewer(
        llm=llm, tools=_registry(),
        budget=StepAndCostBudget(max_steps=8, max_cost_usd=1.0),
        # Absurdly small limit -> guaranteed rejection regardless of exact wording.
        redline_policy=BoundedRedlinePolicy(max_redlines_per_run=5, max_suggestion_chars=1),
    )

    result = agent.run("t1", "some contract text")

    assert "draft_redline" in result.tool_call_sequence  # the call was still made
    assert len(result.redlines) == 0  # but rejected before being accepted


def test_redline_rate_limit_stops_after_max_per_run():
    llm = FakeLLMClient([
        tool_use_response("draft_redline", {"original_clause": "a", "standard_reference": "b"}, call_id="c1"),
        tool_use_response("draft_redline", {"original_clause": "a", "standard_reference": "b"}, call_id="c2"),
        tool_use_response("draft_redline", {"original_clause": "a", "standard_reference": "b"}, call_id="c3"),
        final_answer_response("done"),
    ])
    agent = AgentReviewer(
        llm=llm, tools=_registry(),
        budget=StepAndCostBudget(max_steps=8, max_cost_usd=1.0),
        redline_policy=BoundedRedlinePolicy(max_redlines_per_run=2, max_suggestion_chars=5000),
    )

    result = agent.run("t1", "some contract text")

    assert len(result.redlines) == 2  # only the first two accepted, third rejected


def test_missing_clause_flag_is_recorded_separately_from_redlines():
    llm = FakeLLMClient([
        tool_use_response("list_required_clause_types", {}, call_id="c1"),
        tool_use_response(
            "flag_missing_clause",
            {"clause_type": "confidentiality", "note": "no NDA language anywhere"},
            call_id="c2",
        ),
        final_answer_response("Confidentiality clause is missing entirely."),
    ])
    agent = AgentReviewer(llm=llm, tools=_registry(), budget=StepAndCostBudget(max_steps=8, max_cost_usd=1.0))

    result = agent.run("t1", "some contract text")

    assert result.tool_call_sequence == ["list_required_clause_types", "flag_missing_clause"]
    assert len(result.missing_clauses) == 1
    assert "confidentiality" in result.missing_clauses[0]
    assert len(result.redlines) == 0  # a missing clause is not a redline
