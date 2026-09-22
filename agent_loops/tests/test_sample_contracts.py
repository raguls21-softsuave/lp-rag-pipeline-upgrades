from sample_contracts import CONTRACTS


def test_all_contract_ids_are_unique():
    ids = [c["id"] for c in CONTRACTS]
    assert len(ids) == len(set(ids))


def test_every_contract_has_the_required_fields():
    for c in CONTRACTS:
        assert c["id"]
        assert c["text"].strip()
        assert isinstance(c["expected_tools"], list) and c["expected_tools"]
        assert isinstance(c["expect_redline"], bool)


def test_enough_contracts_for_a_real_p99():
    # A percentile needs a real sample size -- see item 8's fix in main.py.
    assert len(CONTRACTS) >= 10


def test_all_four_named_failure_modes_are_represented():
    failure_modes = {c.get("failure_mode") for c in CONTRACTS}
    for expected in {"loops", "wrong_tool", "made_up_inputs", "giving_up_quietly", "prompt_injection"}:
        assert expected in failure_modes, f"missing a test contract for failure mode '{expected}'"
