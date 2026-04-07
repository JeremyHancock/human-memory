"""Tests for the sliding window rate limiter."""

from human_memory.middleware.rate_limiter import SlidingWindowRateLimiter


class TestSlidingWindowRateLimiter:
    def test_allows_within_limit(self):
        limiter = SlidingWindowRateLimiter()
        for _ in range(60):
            info = limiter.check("ns_test", "store")
            assert info["retry_after"] is None

    def test_blocks_over_limit(self):
        limiter = SlidingWindowRateLimiter()
        for _ in range(60):
            limiter.check("ns_test", "store")

        info = limiter.check("ns_test", "store")
        assert info["retry_after"] is not None
        assert info["retry_after"] >= 1
        assert info["remaining"] == 0

    def test_different_namespaces_independent(self):
        limiter = SlidingWindowRateLimiter()
        for _ in range(60):
            limiter.check("ns_a", "store")

        # ns_a is full, but ns_b should be fine
        info = limiter.check("ns_b", "store")
        assert info["retry_after"] is None

    def test_different_operations_independent(self):
        limiter = SlidingWindowRateLimiter()
        for _ in range(60):
            limiter.check("ns_test", "store")

        # store is full, but retrieve should be fine
        info = limiter.check("ns_test", "retrieve")
        assert info["retry_after"] is None

    def test_returns_limit_and_remaining(self):
        limiter = SlidingWindowRateLimiter()
        info = limiter.check("ns_test", "store")
        assert info["limit"] == 60
        assert info["remaining"] == 59

        info = limiter.check("ns_test", "store")
        assert info["remaining"] == 58

    def test_cost_decrements_by_cost(self):
        """cost=5 should decrement remaining by 5."""
        limiter = SlidingWindowRateLimiter()
        info = limiter.check("ns_test", "retrieve", cost=5)
        assert info["retry_after"] is None
        assert info["remaining"] == 120 - 5  # retrieve limit is 120

    def test_cost_blocks_when_insufficient(self):
        """cost=N where N > remaining should reject with retry_after."""
        limiter = SlidingWindowRateLimiter()
        # Fill to 115 out of 120
        for _ in range(115):
            limiter.check("ns_test", "retrieve")
        # Remaining is 5, cost=10 should be blocked
        info = limiter.check("ns_test", "retrieve", cost=10)
        assert info["retry_after"] is not None
        assert info["remaining"] >= 0

    def test_cost_default_preserves_existing_behavior(self):
        """cost=1 (default) should work exactly like the old behavior."""
        limiter = SlidingWindowRateLimiter()
        info = limiter.check("ns_test", "store")
        assert info["remaining"] == 59
        info = limiter.check("ns_test", "store")
        assert info["remaining"] == 58
