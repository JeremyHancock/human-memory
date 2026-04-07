"""Per-namespace sliding window rate limiter (Step 7)."""

import time
from collections import defaultdict
from threading import Lock

from fastapi import HTTPException

from human_memory.config import settings


class SlidingWindowRateLimiter:
    """In-memory sliding window rate limiter keyed by (namespace_id, operation)."""

    def __init__(self):
        self._windows: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def _get_limit(self, operation: str) -> int:
        limits = {
            "store": settings.RATE_LIMIT_STORE,
            "retrieve": settings.RATE_LIMIT_RETRIEVE,
            "list": settings.RATE_LIMIT_LIST,
            "search": settings.RATE_LIMIT_SEARCH,
        }
        return limits.get(operation, 60)

    def check(self, namespace_id: str, operation: str, cost: int = 1) -> dict:
        """Check rate limit. Returns dict with limit, remaining, and retry_after (None if allowed).

        Args:
            cost: Number of units this request costs (e.g., number of keys in a batch).
        """
        key = f"{namespace_id}:{operation}"
        limit = self._get_limit(operation)
        now = time.monotonic()
        window = 60.0  # 1 minute window

        with self._lock:
            # Prune expired entries
            timestamps = self._windows[key]
            cutoff = now - window
            self._windows[key] = [t for t in timestamps if t > cutoff]
            timestamps = self._windows[key]

            if len(timestamps) + cost > limit:
                # Calculate retry-after
                if timestamps:
                    oldest = timestamps[0]
                    retry_after = int(oldest + window - now) + 1
                else:
                    retry_after = 1
                return {
                    "limit": limit,
                    "remaining": max(0, limit - len(timestamps)),
                    "retry_after": max(1, retry_after),
                }

            # Allow request — append cost timestamps
            for _ in range(cost):
                timestamps.append(now)
            return {
                "limit": limit,
                "remaining": limit - len(timestamps),
                "retry_after": None,
            }


# Module-level singleton
rate_limiter = SlidingWindowRateLimiter()


def check_rate_limit(namespace_id: str, operation: str, cost: int = 1) -> dict:
    """Check rate limit and raise 429 if exceeded. Returns limit info for headers."""
    info = rate_limiter.check(namespace_id, operation, cost=cost)
    if info["retry_after"] is not None:
        raise HTTPException(
            status_code=429,
            detail={
                "error": "rate_limited",
                "detail": f"Rate limit exceeded for {operation}",
                "retry_after": info["retry_after"],
            },
            headers={"Retry-After": str(info["retry_after"])},
        )
    return info
