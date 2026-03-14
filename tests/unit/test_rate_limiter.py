"""Tests for the sliding window rate limiter."""

from human_memory.middleware.rate_limiter import SlidingWindowRateLimiter


class TestSlidingWindowRateLimiter:
    def test_allows_within_limit(self):
        limiter = SlidingWindowRateLimiter()
        for _ in range(60):
            assert limiter.check("ns_test", "store") is None

    def test_blocks_over_limit(self):
        limiter = SlidingWindowRateLimiter()
        for _ in range(60):
            limiter.check("ns_test", "store")

        retry_after = limiter.check("ns_test", "store")
        assert retry_after is not None
        assert retry_after >= 1

    def test_different_namespaces_independent(self):
        limiter = SlidingWindowRateLimiter()
        for _ in range(60):
            limiter.check("ns_a", "store")

        # ns_a is full, but ns_b should be fine
        assert limiter.check("ns_b", "store") is None

    def test_different_operations_independent(self):
        limiter = SlidingWindowRateLimiter()
        for _ in range(60):
            limiter.check("ns_test", "store")

        # store is full, but retrieve should be fine
        assert limiter.check("ns_test", "retrieve") is None
