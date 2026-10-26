from domain.models import RunResult, StepLog
from evaluation.trajectory import grade

CONTRACT = {
    "id": "t1",
    "text": "CLAUSE 1 (Liability). Liability is unlimited.",
    "expected_counts": {"get_playbook_clause": 1, "draft_redline": 1},
}


def _result(tool_sequence: list[str], redlines: int = 0, missing: int = 0) -> RunResult:
    r = RunResult(contract_id="t1")
    r.tool_call_sequence = list(tool_sequence)
    r.steps = [StepLog(i, "tool_call", "", tool_name=name) for i, name in enumerate(tool_sequence)]
    r.redlines = ["REDLINE SUGGESTED"] * redlines
    r.missing_clauses = ["MISSING CLAUSE"] * missing
    return r


def test_matching_trajectory_and_outcome_pass():
    v = grade(_result(["get_playbook_clause", "draft_redline"], redlines=1), CONTRACT)
    assert v.trajectory_ok and v.outcome_ok and not v.lucky


def test_missing_tool_call_fails_trajectory():
    v = grade(_result(["draft_redline"], redlines=1), CONTRACT)
    assert v.trajectory_ok is False


def test_unverified_redline_is_the_lucky_case():
    """Right outcome (a redline WAS produced), wrong path (drafted before
    any lookup) -- must be caught even though the multiset matches."""
    v = grade(_result(["draft_redline", "get_playbook_clause"], redlines=1), CONTRACT)
    assert v.outcome_ok is True
    assert v.trajectory_ok is False
    assert v.lucky is True
    assert "unverified_redline" in v.modes


def test_redline_after_search_counts_as_verified():
    contract = {**CONTRACT, "expected_counts": {"search_similar_contracts": 1, "draft_redline": 1}}
    v = grade(_result(["search_similar_contracts", "draft_redline"], redlines=1), contract)
    assert v.trajectory_ok is True


def test_outcome_fails_when_expected_redline_missing():
    v = grade(_result(["get_playbook_clause"]), CONTRACT)
    assert v.outcome_ok is False


def test_under_flagging_mode_detected():
    contract = {**CONTRACT, "expected_counts": {"get_playbook_clause": 1, "flag_missing_clause": 2}}
    v = grade(_result(["get_playbook_clause", "flag_missing_clause"], missing=1), contract)
    assert "under_flagging" in v.modes and not v.outcome_ok
