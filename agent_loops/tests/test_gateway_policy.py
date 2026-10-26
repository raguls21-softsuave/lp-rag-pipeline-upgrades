from week9.gateway.gateway_server import POLICIES, _allowed


def test_full_token_may_call_everything():
    policy = POLICIES["demo-token-full"]
    assert _allowed(policy, "contract-repository", "get_amendment_chain")
    assert _allowed(policy, "clause-search", "draft_redline")


def test_scoped_token_denies_amendment_chain_but_keeps_base_lookup():
    policy = POLICIES["demo-token-renewal"]
    assert not _allowed(policy, "contract-repository", "get_amendment_chain")
    assert _allowed(policy, "contract-repository", "lookup_contract")
    assert _allowed(policy, "clause-search", "get_playbook_clause")  # server wildcard


def test_unknown_token_gets_nothing():
    assert not _allowed({"caller": "unknown", "allow": []}, "clause-search", "get_playbook_clause")
