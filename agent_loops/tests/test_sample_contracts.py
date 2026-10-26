from domain.playbook_data import PLAYBOOK
from sample_contracts import CONTRACTS, WEEK8_CASE_IDS

_KNOWN_TOOLS = {"list_required_clause_types", "get_playbook_clause", "search_similar_contracts",
                "draft_redline", "flag_missing_clause"}


def test_all_contract_ids_are_unique():
    ids = [c["id"] for c in CONTRACTS]
    assert len(ids) == len(set(ids))


def test_every_contract_has_a_valid_expected_multiset():
    for c in CONTRACTS:
        assert c["text"].strip() and c["label"]
        counts = c["expected_counts"]
        assert counts and set(counts) <= _KNOWN_TOOLS, c["id"]
        assert all(isinstance(n, int) and n > 0 for n in counts.values()), c["id"]
        # every playbook type is either looked up / searched for, or flagged missing
        assert counts.get("flag_missing_clause", 0) <= len(PLAYBOOK), c["id"]


def test_week8_eval_set_is_exactly_ten_cases():
    assert len(WEEK8_CASE_IDS) == 10


def test_all_named_failure_modes_are_represented():
    failure_modes = {c.get("failure_mode") for c in CONTRACTS}
    for expected in {"loops", "wrong_tool", "made_up_inputs", "giving_up_quietly", "prompt_injection", "missing_clause"}:
        assert expected in failure_modes, f"missing a test contract for failure mode '{expected}'"
