from policies.redline_policy import BoundedRedlinePolicy


def test_allows_short_suggestion_under_limit():
    policy = BoundedRedlinePolicy(max_redlines_per_run=5, max_suggestion_chars=100)
    allowed, reason = policy.check("short suggestion", redlines_so_far=0)
    assert allowed is True
    assert reason == ""


def test_rejects_when_redline_count_reached():
    policy = BoundedRedlinePolicy(max_redlines_per_run=2, max_suggestion_chars=1000)
    allowed, reason = policy.check("fine", redlines_so_far=2)
    assert allowed is False
    assert "max_redlines_per_run" in reason


def test_rejects_oversized_suggestion():
    policy = BoundedRedlinePolicy(max_redlines_per_run=10, max_suggestion_chars=20)
    allowed, reason = policy.check("x" * 21, redlines_so_far=0)
    assert allowed is False
    assert "length" in reason


def test_accepts_suggestion_exactly_at_char_limit():
    policy = BoundedRedlinePolicy(max_redlines_per_run=10, max_suggestion_chars=20)
    allowed, _ = policy.check("x" * 20, redlines_so_far=0)
    assert allowed is True
