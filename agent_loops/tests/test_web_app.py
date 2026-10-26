from fastapi.testclient import TestClient

import web.app as web_app
from domain.models import RunResult, StepLog
from sample_contracts import CONTRACTS_BY_ID

client = TestClient(web_app.app)


def test_contracts_endpoint_serves_the_single_source_of_truth():
    contracts = client.get("/api/contracts").json()
    assert len(contracts) == 20
    by_id = {c["id"]: c for c in contracts}
    assert by_id["missing_confidentiality_09"]["expected_counts"]["flag_missing_clause"] == 1
    assert sum(c["in_week8_eval"] for c in contracts) == 10


def test_exactly_two_pipelines_agent_and_fixed():
    ids = [r["id"] for r in client.get("/api/reviewers").json()]
    assert ids == ["agent", "fixed"]


def test_replaying_a_run_that_was_never_recorded_is_a_clear_404(tmp_path, monkeypatch):
    monkeypatch.setattr(web_app, "_RECORDINGS_DIR", tmp_path)
    response = client.post("/api/run", json={"contract_id": "clean_01", "reviewer": "fixed", "source": "recorded"})
    assert response.status_code == 404


def test_serialized_run_carries_the_shared_graders_verdict():
    contract = CONTRACTS_BY_ID["bad_liability_02"]
    result = RunResult(contract_id=contract["id"])
    result.tool_call_sequence = ["draft_redline", "get_playbook_clause"]  # redline before any lookup
    result.steps = [StepLog(1, "tool_call", "", tool_name=t, thought="t", observation={}) for t in result.tool_call_sequence]
    result.redlines = ["REDLINE SUGGESTED"]
    result.missing_clauses = ["MISSING CLAUSE"] * 3

    payload = web_app._serialize(result, "agent", contract)

    assert payload["verdict"]["outcome_ok"] is True
    assert payload["verdict"]["trajectory_ok"] is False
    assert payload["verdict"]["lucky"] is True
    assert payload["steps"][0]["thought"] == "t"
