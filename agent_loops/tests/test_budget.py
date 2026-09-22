from policies.budget import StepAndCostBudget


def test_allows_when_under_both_budgets():
    budget = StepAndCostBudget(max_steps=5, max_cost_usd=1.0)
    stop, reason = budget.should_stop(step=1, cost_usd=0.10)
    assert stop is False
    assert reason == ""


def test_stops_on_max_steps():
    budget = StepAndCostBudget(max_steps=3, max_cost_usd=100.0)
    stop, reason = budget.should_stop(step=4, cost_usd=0.0)
    assert stop is True
    assert reason == "max_steps"


def test_stops_on_max_cost_even_within_step_budget():
    budget = StepAndCostBudget(max_steps=100, max_cost_usd=0.05)
    stop, reason = budget.should_stop(step=1, cost_usd=0.05)
    assert stop is True
    assert reason == "max_cost"


def test_cost_check_takes_priority_when_both_exceeded():
    budget = StepAndCostBudget(max_steps=1, max_cost_usd=0.01)
    stop, reason = budget.should_stop(step=5, cost_usd=5.0)
    assert stop is True
    assert reason == "max_cost"
