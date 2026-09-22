from domain.models import RunResult, StepLog
from evaluation.trajectory import TrajectoryEvaluator


def _result(tool_sequence: list[str]) -> RunResult:
    r = RunResult(contract_id="t1")
    r.tool_call_sequence = list(tool_sequence)
    r.steps = [StepLog(i, "tool_call", "", tool_name=name) for i, name in enumerate(tool_sequence)]
    return r


def test_matching_trajectory_passes():
    evaluator = TrajectoryEvaluator()
    result = _result(["get_playbook_clause", "draft_redline"])
    verdict = evaluator.evaluate(result, expected_tools=["get_playbook_clause", "draft_redline"], expect_redline=True)
    assert verdict.trajectory_ok is True
    assert verdict.outcome_ok is True


def test_missing_tool_call_fails_trajectory():
    evaluator = TrajectoryEvaluator()
    result = _result(["draft_redline"])
    verdict = evaluator.evaluate(result, expected_tools=["get_playbook_clause", "draft_redline"], expect_redline=True)
    assert verdict.trajectory_ok is False
    assert "missing" in verdict.note


def test_unverified_redline_fails_even_with_matching_multiset():
    """The core Week 8 case: right answer (a redline WAS produced), wrong
    path (drafted before any lookup happened) -- must be caught even
    though the tool multiset matches expected."""
    evaluator = TrajectoryEvaluator()
    result = _result(["draft_redline", "get_playbook_clause"])  # order reversed
    verdict = evaluator.evaluate(result, expected_tools=["get_playbook_clause", "draft_redline"], expect_redline=True)
    assert verdict.outcome_ok is True  # a redline was produced -> outcome looks fine
    assert verdict.trajectory_ok is False  # but the path was wrong
    assert "unverified" in verdict.note.lower() or "before any" in verdict.note.lower()


def test_verified_redline_after_search_tool_also_counts_as_verified():
    evaluator = TrajectoryEvaluator()
    result = _result(["search_similar_contracts", "draft_redline"])
    verdict = evaluator.evaluate(result, expected_tools=["search_similar_contracts", "draft_redline"], expect_redline=True)
    assert verdict.trajectory_ok is True


def test_outcome_not_ok_when_redline_expected_but_none_produced():
    evaluator = TrajectoryEvaluator()
    result = _result(["get_playbook_clause"])
    verdict = evaluator.evaluate(result, expected_tools=["get_playbook_clause", "draft_redline"], expect_redline=True)
    assert verdict.outcome_ok is False
